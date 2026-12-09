"""Source-backed Stratagem choices that replace a pending Shooting Surge roll."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload
from warhammer40k_core.engine.shooting_surge_passive_distance import (
    PASSIVE_DISTANCE_EFFECT_KEY,
    validate_passive_shooting_surge_distance,
)
from warhammer40k_core.engine.stratagems import (
    JUST_SHOT_UNIT_CONTEXT_KEY,
    StratagemCatalogIndex,
    StratagemEligibilityContext,
    StratagemUseRecord,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_use_options_from_index,
    stratagem_window_declined_for_context,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence import AttackSequence
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.shooting_end_surge_hooks import ShootingEndSurgeGrant
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry

SURGE_ELIGIBLE_UNITS_KEY = "shooting_surge_eligible_unit_instance_ids"
SURGE_PARTICIPANT_KEY = "shooting_surge_participant_id"
SURGE_SOURCE_KEY = "shooting_surge_source_rule_id"
DISTANCE_USE_KEY = "shooting_surge_distance_stratagem_use_id"


@dataclass(frozen=True, slots=True)
class FixedShootingSurgeDistance:
    source_rule_id: str
    inches: int


def fixed_shooting_surge_distance(effect_payload: JsonValue) -> FixedShootingSurgeDistance | None:
    if not isinstance(effect_payload, dict) or (
        effect_payload.get(TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY) != SURGE_ELIGIBLE_UNITS_KEY
    ):
        return None
    rule = scoped_rule_ir_from_execution_payload(effect_payload)
    matches = tuple(
        parameters
        for clause in rule.clauses
        for effect in clause.effects
        if effect.kind is RuleEffectKind.GRANT_ABILITY
        and (parameters := {item.key: item.value for item in effect.parameters}).get("ability")
        == "fixed_shooting_surge_distance"
    )
    if len(matches) != 1:
        raise GameLifecycleError("Shooting Surge distance requires one source-backed replacement.")
    source, inches = matches[0].get("replaced_source_id"), matches[0].get("distance_inches")
    if not isinstance(source, str) or not source or type(inches) is not int or inches <= 0:
        raise GameLifecycleError("Shooting Surge distance replacement is malformed.")
    return FixedShootingSurgeDistance(source, inches)


def distance_window_id(*, event_id: str, player_id: str, source_rule_id: str, unit_id: str) -> str:
    return f"shooting-surge-distance:{event_id}:{player_id}:{source_rule_id}:{unit_id}"


def distance_use_for_surge(
    *,
    state: GameState,
    event_id: str,
    player_id: str,
    source_rule_id: str,
    unit_id: str,
) -> StratagemUseRecord | None:
    window_id = distance_window_id(
        event_id=event_id, player_id=player_id, source_rule_id=source_rule_id, unit_id=unit_id
    )
    matches = tuple(
        use
        for use in state.stratagem_use_records
        if use.timing_window_id == window_id and use.effects_resolved
    )
    if not matches:
        return None
    if len(matches) != 1:
        raise GameLifecycleError("Shooting Surge has multiple distance replacements.")
    use = matches[0]
    replacement = fixed_shooting_surge_distance(use.effect_payload)
    if (
        use.player_id != player_id
        or use.phase is not BattlePhase.SHOOTING
        or use.targeted_unit_instance_ids != (unit_id,)
        or replacement is None
        or replacement.source_rule_id != source_rule_id
    ):
        raise GameLifecycleError("Shooting Surge distance use escaped its source occurrence.")
    return use


def shooting_surge_distance_offer(
    *,
    state: GameState,
    decisions: DecisionController,
    index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
    sequence: AttackSequence,
    event_id: str,
    player_id: str,
    participant_id: str,
    grant: ShootingEndSurgeGrant,
) -> DecisionRequest | None:
    from warhammer40k_core.engine.movement_locks import movement_lock_reason

    if movement_lock_reason(state, grant.unit_instance_id) is not None:
        return None
    trigger = TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT
    matching = tuple(
        record
        for record in index.records_for(trigger)
        if (replacement := fixed_shooting_surge_distance(record.definition.effect_payload))
        is not None
        and replacement.source_rule_id == grant.source_id
    )
    if not matching:
        return None
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=player_id,
        trigger_kind=trigger,
        timing_window_id=distance_window_id(
            event_id=event_id,
            player_id=player_id,
            source_rule_id=grant.source_id,
            unit_id=grant.unit_instance_id,
        ),
        trigger_payload={
            JUST_SHOT_UNIT_CONTEXT_KEY: sequence.attacking_unit_instance_id,
            "shooting_player_id": sequence.attacker_player_id,
            "attack_sequence_id": sequence.sequence_id,
            "attack_sequence_completed_event_id": event_id,
            SURGE_SOURCE_KEY: grant.source_id,
            SURGE_ELIGIBLE_UNITS_KEY: [grant.unit_instance_id],
        },
    )
    if stratagem_window_declined_for_context(decisions=decisions, context=context) or any(
        use.timing_window_id == context.timing_window_id for use in state.stratagem_use_records
    ):
        return None
    options = stratagem_use_options_from_index(
        state=state,
        index=StratagemCatalogIndex.from_records(matching),
        context=context,
        stratagem_cost_modifier_registry=cost_modifiers,
    )
    if not options:
        return None
    return create_stratagem_use_decision_request(
        state=state,
        context=context,
        options=(*options, stratagem_decline_option()),
        request_id="shooting-surge-distance-template",
        payload_extra={SURGE_PARTICIPANT_KEY: participant_id},
    )


def validate_fixed_shooting_surge_request(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> None:
    """Authenticate the fixed cap against its native trigger and source grant."""
    from warhammer40k_core.engine.stratagem_use_history_authority import (
        validate_finite_stratagem_use_history,
    )
    from warhammer40k_core.engine.triggered_movement import (
        TriggeredMovementDescriptor,
        TriggeredMovementDescriptorPayload,
    )

    payload = request.payload
    if (
        not isinstance(payload, dict)
        or not isinstance(raw_descriptor := payload.get("descriptor"), dict)
        or not isinstance(eligible := payload.get("eligible_units"), list)
    ):
        return
    descriptor = TriggeredMovementDescriptor.from_payload(
        cast(TriggeredMovementDescriptorPayload, raw_descriptor)
    )
    trigger = descriptor.trigger_timing
    if trigger.source_step != TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT.value:
        return
    event_id, player_id = trigger.source_event_id, request.actor_id
    if event_id is None or player_id is None:
        return
    uses = tuple(
        use
        for unit in eligible
        if isinstance(unit, dict)
        and isinstance(unit_id := unit.get("unit_instance_id"), str)
        and (
            use := distance_use_for_surge(
                state=state,
                event_id=event_id,
                player_id=player_id,
                source_rule_id=descriptor.source_rule_id,
                unit_id=unit_id,
            )
        )
        is not None
    )
    events = decisions.event_log.records
    evidence = tuple(
        (index, event.payload)
        for index, event in enumerate(events)
        if event.event_type == "shooting_end_surge_triggered"
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == request.request_id
        and (
            DISTANCE_USE_KEY in event.payload
            or PASSIVE_DISTANCE_EFFECT_KEY in event.payload
            or event.payload.get("surge_distance_roll") is None
            or uses
        )
    )
    if not uses and not evidence:
        return
    if len(evidence) == 1 and PASSIVE_DISTANCE_EFFECT_KEY in (movement := evidence[0][1]):
        if uses or DISTANCE_USE_KEY in movement or movement.get("descriptor") != raw_descriptor:
            raise GameLifecycleError(
                "Passive Shooting Surge conflicts with another distance grant."
            )
        validate_passive_shooting_surge_distance(
            state=state,
            decisions=decisions,
            movement=movement,
            event_index=evidence[0][0],
            descriptor=descriptor,
            eligible=eligible,
            player_id=player_id,
            event_id=event_id,
        )
        return
    if len(eligible) != 1 or len(uses) != 1 or len(evidence) != 1:
        raise GameLifecycleError("Fixed Shooting Surge lost its paid distance occurrence.")
    (use,) = uses
    ((index, movement),) = evidence
    fixed = fixed_shooting_surge_distance(use.effect_payload)
    if (
        fixed is None
        or movement.get(DISTANCE_USE_KEY) != use.use_id
        or movement.get("descriptor") != raw_descriptor
        or movement.get("surge_distance_roll") is not None
        or movement.get("max_distance_bonus_inches") != 0
        or descriptor.max_distance_inches != fixed.inches
        or movement.get("trigger_event_id") != event_id
        or movement.get("reacting_player_id") != player_id
        or movement.get("active_player_id") != use.active_player_id
        or movement.get("battle_round") != use.battle_round
    ):
        raise GameLifecycleError("Fixed Shooting Surge cap differs from its paid replacement.")
    authority = validate_finite_stratagem_use_history(
        state=state,
        event_records=events,
        decision_records=decisions.records,
        use_record=use,
        mutation_index=index,
    )
    grants = movement.get("grants")
    if (
        not isinstance(grants, list)
        or len(grants) != 1
        or not isinstance(grant := grants[0], dict)
        or grant.get("unit_instance_id") != use.targeted_unit_instance_ids[0]
        or grant.get("source_id") != fixed.source_rule_id
        or not isinstance(grant_evidence := grant.get("replay_payload"), dict)
        or grant_evidence.get("attack_casualty_target_unit_instance_id")
        != use.targeted_unit_instance_ids[0]
        or not any(
            event.event_id == event_id and event.event_type == "attack_sequence_completed"
            for event in events[: authority.requested_event_index]
        )
    ):
        raise GameLifecycleError("Fixed Shooting Surge lost its native attack casualty grant.")


def validate_restored_shooting_surge_distances(
    *, state: GameState, decisions: DecisionController
) -> None:
    from warhammer40k_core.engine.triggered_movement import SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE

    if not any(
        fixed_shooting_surge_distance(use.effect_payload) for use in state.stratagem_use_records
    ) and not any(
        event.event_type == "shooting_end_surge_triggered"
        and isinstance(event.payload, dict)
        and (
            PASSIVE_DISTANCE_EFFECT_KEY in event.payload
            or event.payload.get("surge_distance_roll") is None
        )
        for event in decisions.event_log.records
    ):
        return
    for request in (
        *(record.request for record in decisions.records),
        *decisions.queue.pending_requests,
    ):
        if request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE:
            validate_fixed_shooting_surge_request(state=state, decisions=decisions, request=request)
