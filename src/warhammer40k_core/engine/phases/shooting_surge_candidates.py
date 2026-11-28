from __future__ import annotations

from functools import partial

from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.attack_sequence import AttackSequence
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.destruction_provenance import (
    DestructionAttackKind,
    DestructionSourceKind,
)
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.phases import shooting_reactions as reactions
from warhammer40k_core.engine.reaction_windows import (
    ReactionWindow as TriggeredReactionWindow,
)
from warhammer40k_core.engine.reaction_windows import (
    ReactionWindowKind,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.shooting_end_surge_hooks import (
    ShootingEndSurgeContext,
    ShootingEndSurgeGrant,
    ShootingEndSurgeHookRegistry,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.triggered_movement import (
    TriggeredMovementDescriptor,
)
from warhammer40k_core.engine.triggered_movement_selection import (
    triggered_movement_unit_selection_request,
)


def surge_candidates(
    *,
    state: GameState,
    decisions: DecisionController,
    registry: ShootingEndSurgeHookRegistry,
    completed_sequence: AttackSequence,
    completed_event_id: str,
) -> tuple[TimingRuleCandidate, ...]:
    if state.current_battle_phase is not BattlePhase.SHOOTING:
        return ()
    hit_target_ids = reactions._successful_hit_target_unit_ids_for_sequence(
        decisions=decisions, sequence=completed_sequence
    )
    casualty_target_ids = (
        _attack_casualty_target_ids(state=state, decisions=decisions, sequence=completed_sequence)
        if any(binding.requires_destroyed_model_evidence for binding in registry.all_bindings())
        else ()
    )
    if not hit_target_ids and not casualty_target_ids:
        return ()
    candidates: list[TimingRuleCandidate] = []
    for player_id in state.player_ids:
        if player_id == completed_sequence.attacker_player_id:
            continue
        context = ShootingEndSurgeContext(
            state=state,
            shooting_unit_instance_id=completed_sequence.attacking_unit_instance_id,
            shooting_player_id=completed_sequence.attacker_player_id,
            reacting_player_id=player_id,
            trigger_event_id=completed_event_id,
            hit_target_unit_instance_ids=hit_target_ids,
            casualty_target_unit_instance_ids=casualty_target_ids,
        )
        grouped: dict[tuple[str, str], list[ShootingEndSurgeGrant]] = {}
        for grant in registry.grants_for(context):
            unit_scope = grant.unit_instance_id if grant.independent_unit_reaction else ""
            grouped.setdefault((grant.source_id, unit_scope), []).append(grant)
        for (source_id, unit_scope), source_grants in sorted(grouped.items()):
            if _surge_source_requested(
                decisions, completed_event_id, player_id, source_id, unit_scope
            ):
                continue
            grants = tuple(source_grants)
            participant_id = f"shooting-end-surge:{player_id}:{source_id}"
            if unit_scope:
                participant_id = f"{participant_id}:{unit_scope}"
            candidates.append(
                TimingRuleCandidate(
                    participant=SequencingParticipant(
                        participant_id=participant_id,
                        source_rule_id=source_id,
                        player_id=player_id,
                        requirement=SequencingRequirement.OPTIONAL,
                        payload=validate_json_value(
                            {"source_hook_ids": sorted({grant.hook_id for grant in grants})}
                        ),
                    ),
                    activate=partial(
                        _activate,
                        state=state,
                        decisions=decisions,
                        completed_sequence=completed_sequence,
                        reacting_player_id=player_id,
                        completed_event_id=completed_event_id,
                        grants=grants,
                        hit_target_ids=hit_target_ids,
                    ),
                )
            )
    return tuple(candidates)


def _activate(
    *,
    state: GameState,
    decisions: DecisionController,
    completed_sequence: AttackSequence,
    reacting_player_id: str,
    completed_event_id: str,
    grants: tuple[ShootingEndSurgeGrant, ...],
    hit_target_ids: tuple[str, ...],
) -> LifecycleStatus:
    if len({grant.movement_kind for grant in grants}) != 1:
        raise GameLifecycleError("Shooting-end grants must share one movement kind.")
    shooting_player_id = completed_sequence.attacker_player_id
    max_distance_bonus_inches = reactions._shooting_end_surge_grant_distance_bonus(grants)
    roll_state = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
        reactions._shooting_end_surge_distance_roll_spec(
            source_rule_id=grants[0].source_id,
            player_id=reacting_player_id,
            shooting_unit_instance_id=completed_sequence.attacking_unit_instance_id,
            trigger_event_id=completed_event_id,
        )
    )
    descriptor = TriggeredMovementDescriptor(
        movement_kind=grants[0].movement_kind,
        source_rule_id=grants[0].source_id,
        trigger_timing=TriggeredReactionWindow(
            phase=BattlePhase.SHOOTING,
            window_kind=ReactionWindowKind.RULE_TRIGGER,
            source_step="just_after_enemy_unit_has_shot",
            source_event_id=completed_event_id,
        ),
        max_distance_inches=float(roll_state.current_total + max_distance_bonus_inches),
        movement_mode=MovementMode.NORMAL,
        allow_battle_shocked=False,
        allow_within_engagement_range=False,
        one_per_phase=True,
        optional=True,
    )
    request = triggered_movement_unit_selection_request(
        state=state,
        decisions=decisions,
        player_id=reacting_player_id,
        descriptor=descriptor,
        eligible_units=reactions._eligible_triggered_movement_units_from_shooting_grants(
            grants=grants, roll_state=roll_state, distance_bonus_inches=max_distance_bonus_inches
        ),
    )
    decisions.request_decision(request)
    decisions.event_log.append(
        "shooting_end_surge_triggered",
        validate_json_value(
            {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "active_player_id": state.active_player_id,
                "shooting_player_id": shooting_player_id,
                "reacting_player_id": reacting_player_id,
                "phase": BattlePhase.SHOOTING.value,
                "shooting_unit_instance_id": completed_sequence.attacking_unit_instance_id,
                "trigger_event_id": completed_event_id,
                "hit_target_unit_instance_ids": list(hit_target_ids),
                "surge_distance_roll": roll_state.to_payload(),
                "max_distance_bonus_inches": max_distance_bonus_inches,
                "descriptor": descriptor.to_payload(),
                "grants": [grant.to_payload() for grant in grants],
                "request_id": request.request_id,
                "phase_body_status": "shooting_end_surge_pending",
            }
        ),
    )
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload={
            "phase": BattlePhase.SHOOTING.value,
            "battle_round": state.battle_round,
            "active_player_id": state.active_player_id,
            "reacting_player_id": reacting_player_id,
            "shooting_unit_instance_id": completed_sequence.attacking_unit_instance_id,
            "decision_type": request.decision_type,
            "phase_body_status": "shooting_end_surge_pending",
        },
    )


def _attack_casualty_target_ids(
    *, state: GameState, decisions: DecisionController, sequence: AttackSequence
) -> tuple[str, ...]:
    target_ids: set[str] = set()
    for event in decisions.event_log.records:
        payload = event.payload
        if event.event_type != "model_destroyed" or not isinstance(payload, dict):
            continue
        if (
            payload.get("sequence_id") != sequence.sequence_id
            or payload.get("destroying_player_id") != sequence.attacker_player_id
        ):
            continue
        provenance = payload.get("destruction_provenance")
        if not isinstance(provenance, dict) or (
            provenance.get("destruction_source_kind") != DestructionSourceKind.ATTACK.value
            or provenance.get("attack_kind") != DestructionAttackKind.RANGED.value
        ):
            continue
        cause = consumed_model_destruction_cause_authority_for_event(state=state, event=event)
        target_ids.add(cause.rules_unit_instance_id)
    return tuple(sorted(target_ids))


def _surge_source_requested(
    decisions: DecisionController, event_id: str, player_id: str, source_id: str, unit_scope: str
) -> bool:
    for event in decisions.event_log.records:
        payload = event.payload
        if event.event_type != "shooting_end_surge_triggered" or not isinstance(payload, dict):
            continue
        descriptor = payload.get("descriptor")
        if (
            payload.get("trigger_event_id") == event_id
            and payload.get("reacting_player_id") == player_id
            and isinstance(descriptor, dict)
            and descriptor.get("source_rule_id") == source_id
        ):
            if not unit_scope:
                return True
            grants = payload.get("grants")
            if isinstance(grants, list) and any(
                isinstance(grant, dict) and grant.get("unit_instance_id") == unit_scope
                for grant in grants
            ):
                return True
    return False
