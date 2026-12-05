"""Attack targets already selected during the current Fight phase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
from warhammer40k_core.engine.rules_units import (
    rules_unit_identities_share_lineage,
    rules_unit_identity_history_contains,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.event_log import EventRecord, JsonValue
    from warhammer40k_core.engine.fight_activation_abilities import FightActivationAbilityContext
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.phases.shooting_model import OutOfPhaseShootingState

FORBIDDEN_MELEE_TARGETS_KEY = "forbidden_melee_target_unit_instance_ids"


def earlier_fight_phase_attack_target_ids(
    context: FightActivationAbilityContext,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.fight_resolution import melee_declaration_proposal_from_payload

    phase_events: list[EventRecord] = []
    for event in reversed(context.events):
        if event.event_type == "fight_phase_started":
            break
        phase_events.append(event)

    target_ids: set[str] = set()
    other_sequence_ids: set[str] = set()
    for event in reversed(phase_events):
        payload = event.payload
        if not isinstance(payload, dict):
            continue
        if event.event_type == "melee_declaration_accepted":
            request = payload.get("proposal_request")
            if (
                not isinstance(request, dict)
                or request.get("battle_round") != context.battle_round
                or request.get("active_player_id") != context.active_player_id
            ):
                continue
            proposal = melee_declaration_proposal_from_payload(payload["proposal"])
            if rules_unit_identities_share_lineage(
                state=context.state,
                first_unit_instance_id=context.unit_instance_id,
                second_unit_instance_id=proposal.unit_instance_id,
            ):
                continue
            sequence_id = payload.get("attack_sequence_id")
            if not isinstance(sequence_id, str):
                raise GameLifecycleError("Accepted melee declaration has no sequence identity.")
            other_sequence_ids.add(sequence_id)
            target_ids.update(
                target.target_unit_instance_id
                for weapon in proposal.declarations
                for target in weapon.target_allocations
            )
        elif event.event_type == "out_of_phase_shooting_declaration_accepted":
            history = payload.get("ranged_attack_history_record")
            if (
                not isinstance(history, dict)
                or history.get("phase") != BattlePhase.FIGHT.value
                or history.get("battle_round") != context.battle_round
                or history.get("active_player_id") != context.active_player_id
            ):
                continue
            attacker = history.get("unit_instance_id")
            sequence_id = payload.get("attack_sequence_id")
            pools = payload.get("attack_pools")
            if not isinstance(attacker, str) or not isinstance(sequence_id, str):
                raise GameLifecycleError("Accepted out-of-phase attacks lack source identity.")
            if rules_unit_identities_share_lineage(
                state=context.state,
                first_unit_instance_id=context.unit_instance_id,
                second_unit_instance_id=attacker,
            ):
                continue
            if not isinstance(pools, list):
                raise GameLifecycleError("Accepted out-of-phase attacks lack attack pools.")
            other_sequence_ids.add(sequence_id)
            for pool in pools:
                if not isinstance(pool, dict) or not isinstance(
                    target := pool.get("target_unit_instance_id"), str
                ):
                    raise GameLifecycleError("Accepted out-of-phase attack lacks a target.")
                target_ids.add(target)
        elif event.event_type == "target_replacement_resolved":
            replacement_context = payload.get("context")
            if not isinstance(replacement_context, dict):
                continue
            action_id = replacement_context.get("action_id")
            if isinstance(action_id, str) and action_id in other_sequence_ids:
                replacements = payload.get("replacement_target_ids")
                if replacements is not None:
                    target_ids.update(_target_ids(replacements))
    return tuple(sorted(target_ids))


def current_fight_attack_targets_after_activation_restrictions(
    *,
    state: GameState | None,
    unit_instance_id: str,
    target_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if state is None or not target_ids:
        return target_ids
    if state.current_battle_phase is not BattlePhase.FIGHT:
        return target_ids
    if not any(
        isinstance(payload := effect.effect_payload, dict)
        and payload.get("effect_kind") == FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND
        for effect in state.persisting_effects
    ):
        return target_ids
    excluded: set[str] = set()
    for application in rules_unit_effect_applications(state, unit_instance_id):
        payload = application.effect.effect_payload
        if (
            not isinstance(payload, dict)
            or payload.get("effect_kind") != FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND
        ):
            continue
        replay = payload.get("replay_payload")
        if not isinstance(replay, dict):
            raise GameLifecycleError("Fight attack target restriction lacks activation evidence.")
        excluded.update(_target_ids(replay.get(FORBIDDEN_MELEE_TARGETS_KEY)))
    if not excluded:
        return target_ids
    history = tuple(sorted(excluded))
    return tuple(
        target_id
        for target_id in target_ids
        if not rules_unit_identity_history_contains(
            state=state, identity_ids=history, unit_instance_id=target_id
        )
    )


def retained_fight_shooting_target_ids(
    *,
    state: GameState,
    out_of_phase_state: OutOfPhaseShootingState | None,
    target_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if (
        not target_ids
        or out_of_phase_state is None
        or out_of_phase_state.parent_phase is not BattlePhase.FIGHT
        or state.current_battle_phase is not BattlePhase.FIGHT
    ):
        return target_ids
    from warhammer40k_core.engine.retained_shooting import current_retained_shooter

    if current_retained_shooter(state=state) is None:
        return target_ids
    return current_fight_attack_targets_after_activation_restrictions(
        state=state,
        unit_instance_id=out_of_phase_state.selected_unit_instance_id,
        target_ids=target_ids,
    )


def _target_ids(value: JsonValue) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GameLifecycleError("Fight attack history requires target unit IDs.")
    return tuple(item for item in value if isinstance(item, str))
