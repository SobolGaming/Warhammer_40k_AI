"""Melee targets already selected during the current Fight phase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import rules_unit_effect_applications
from warhammer40k_core.engine.rules_units import (
    rules_unit_identities_share_lineage,
    rules_unit_identity_history_contains,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.event_log import EventRecord, JsonValue
    from warhammer40k_core.engine.fight_activation_abilities import FightActivationAbilityContext
    from warhammer40k_core.engine.game_state import GameState

FORBIDDEN_MELEE_TARGETS_KEY = "forbidden_melee_target_unit_instance_ids"


def earlier_melee_target_ids(context: FightActivationAbilityContext) -> tuple[str, ...]:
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


def current_melee_targets_after_activation_restrictions(
    *,
    state: GameState | None,
    unit_instance_id: str,
    target_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if state is None or not target_ids:
        return target_ids
    fight = state.fight_phase_state
    if fight is None or fight.active_activation is None:
        return target_ids
    activation_id = fight.active_activation.result_id
    if not any(
        isinstance(payload := effect.effect_payload, dict)
        and payload.get("effect_kind") == FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND
        and payload.get("activation_result_id") == activation_id
        for effect in state.persisting_effects
    ):
        return target_ids
    excluded: set[str] = set()
    for application in rules_unit_effect_applications(state, unit_instance_id):
        payload = application.effect.effect_payload
        if (
            not isinstance(payload, dict)
            or payload.get("effect_kind") != FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND
            or payload.get("activation_result_id") != activation_id
        ):
            continue
        replay = payload.get("replay_payload")
        if not isinstance(replay, dict):
            raise GameLifecycleError("Melee target restriction lacks activation evidence.")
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


def _target_ids(value: JsonValue) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise GameLifecycleError("Melee target history requires target unit IDs.")
    return tuple(item for item in value if isinstance(item, str))
