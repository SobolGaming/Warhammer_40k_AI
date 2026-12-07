"""Attack rerolls follow the active host, including retained and out-of-phase attacks."""

from __future__ import annotations

# This dispatch adapter accesses lifecycle-owned authorities, like the other dispatch adapters.
# pyright: reportPrivateUsage=false
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import DiceRollResult, DiceRollResultPayload, DiceRollState
from warhammer40k_core.engine.attack_sequence_dice_rerolls import (
    _source_backed_attack_context_id_matches_active_pool,
    apply_source_backed_attack_dice_reroll_decision,
    build_source_backed_wound_reroll_request,
)
from warhammer40k_core.engine.attack_sequence_model import (
    HitRoll,
    HitRollPayload,
    attack_sequence_wound_roll_spec,
)
from warhammer40k_core.engine.decision import DICE_REROLL_COMPONENTS_DECISION_TYPE
from warhammer40k_core.engine.decision_dispatch import DecisionDispatchHandler
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DICE_REROLL_DECISION_TYPE
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
from warhammer40k_core.engine.paid_advance_reroll import (
    is_paid_advance_reroll_request,
    paid_advance_reroll_authority,
)
from warhammer40k_core.engine.paid_attack_reroll_windows import (
    is_paid_attack_reroll_request,
    paid_attack_reroll_authority,
)
from warhammer40k_core.engine.paid_hazardous_reroll import (
    is_paid_hazardous_reroll_request,
    paid_hazardous_decline_result,
    paid_hazardous_reroll_authority,
)
from warhammer40k_core.engine.paid_hit_failure_window import (
    apply_paid_hit_failure,
    is_paid_hit_failure_request,
    validate_pending_paid_hit_failure,
)
from warhammer40k_core.engine.paid_rerolls import apply_paid_reroll, validate_pending_paid_reroll
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_state import AttackSequence
    from warhammer40k_core.engine.lifecycle import GameLifecycle


def attack_reroll_dispatch_handler(
    lifecycle: GameLifecycle, *, decision_type: str = DICE_REROLL_DECISION_TYPE
) -> DecisionDispatchHandler:
    def validate(request: DecisionRequest, result: DecisionResult) -> LifecycleStatus | None:
        if (
            request.decision_type != DICE_REROLL_COMPONENTS_DECISION_TYPE
            and not _is_attack_reroll(lifecycle, request)
            and not is_paid_advance_reroll_request(request)
        ):
            return lifecycle._pre_validate_movement_phase_decision(request, result)
        try:
            result.validate_for_request(request)
            _validate_reroll_request(lifecycle, request, result)
        except (GameLifecycleError, DecisionError, KeyError, ValueError) as exc:
            return LifecycleStatus.invalid(
                stage=lifecycle._require_state().stage,
                message=str(exc),
                payload={"invalid_reason": "attack_reroll_context_drift"},
            )
        return None

    def apply(record: DecisionRecord, result: DecisionResult) -> LifecycleStatus:
        if is_paid_hazardous_reroll_request(record.request):
            state = lifecycle._require_state()
            decisions = lifecycle.decision_controller
            offer = paid_hazardous_reroll_authority(
                state=state, decisions=decisions, request=record.request
            )
            resolves_reaction = lifecycle._result_resolves_active_reaction_frame(result)
            apply_paid_reroll(state=state, decisions=decisions, offer=offer, record=record)
            if resolves_reaction and state.out_of_phase_shooting_state is not None:
                handled = lifecycle._continue_or_resolve_out_of_phase_reaction(
                    result=result, status=None
                )
                if handled is not None:
                    return handled
            status = lifecycle.advance_until_decision_or_terminal()
            if resolves_reaction and state.fight_phase_state is not None:
                lifecycle._continue_or_resolve_fight_reaction(result=result, status=status)
            return status
        if not _is_attack_reroll(lifecycle, record.request):
            return lifecycle._apply_movement_phase_decision(record, result)
        state = lifecycle._require_state()
        sequence = active_attack_sequence_for_state(state)
        if sequence is None:
            raise GameLifecycleError("Attack reroll lost its active host.")
        resolves_reaction = lifecycle._result_resolves_active_reaction_frame(result)
        if is_paid_hit_failure_request(record.request):
            apply_paid_hit_failure(
                state=state, decisions=lifecycle.decision_controller, record=record
            )
        elif is_paid_attack_reroll_request(record.request):
            decisions = lifecycle.decision_controller
            offer = paid_attack_reroll_authority(
                state=state, decisions=decisions, request=record.request
            )
            apply_paid_reroll(state=state, decisions=decisions, offer=offer, record=record)
        else:
            apply_source_backed_attack_dice_reroll_decision(
                state=state,
                result=result,
                decisions=lifecycle.decision_controller,
                attack_sequence=sequence,
                expected_phase=sequence.source_phase,
                phase_label=sequence.source_phase.value,
                runtime_modifier_registry=lifecycle._require_runtime_content_bundle().runtime_modifier_registry,
            )
        if resolves_reaction and sequence.source_phase is BattlePhase.SHOOTING:
            handled = lifecycle._continue_or_resolve_out_of_phase_reaction(
                result=result, status=None
            )
            if handled is not None:
                return handled
        status = lifecycle.advance_until_decision_or_terminal()
        if resolves_reaction and sequence.source_phase is BattlePhase.FIGHT:
            lifecycle._continue_or_resolve_fight_reaction(result=result, status=status)
        return status

    return DecisionDispatchHandler(
        decision_type=decision_type, pre_validator=validate, applier=apply
    )


def validate_pending_attack_rerolls(lifecycle: GameLifecycle) -> None:
    for request in lifecycle.decision_controller.queue.pending_requests:
        if request.decision_type == DICE_REROLL_COMPONENTS_DECISION_TYPE:
            _validate_reroll_request(lifecycle, request, paid_hazardous_decline_result(request))
        elif (
            is_paid_hit_failure_request(request)
            or is_paid_attack_reroll_request(request)
            or is_paid_advance_reroll_request(request)
        ):
            _validate_reroll_request(
                lifecycle,
                request,
                DecisionResult.for_request(
                    result_id="validate-restored-paid-reroll",
                    request=request,
                    selected_option_id="decline",
                ),
            )
        elif _is_attack_reroll(lifecycle, request):
            validate_wound_reroll_request(lifecycle, request)


def _validate_reroll_request(
    lifecycle: GameLifecycle, request: DecisionRequest, result: DecisionResult
) -> None:
    state = lifecycle._require_state()
    decisions = lifecycle.decision_controller
    if is_paid_hit_failure_request(request):
        validate_pending_paid_hit_failure(
            state=state, decisions=decisions, request=request, result=result
        )
    elif is_paid_attack_reroll_request(request):
        offer = paid_attack_reroll_authority(state=state, decisions=decisions, request=request)
        validate_pending_paid_reroll(state=state, decisions=decisions, offer=offer, result=result)
    elif is_paid_advance_reroll_request(request):
        offer = paid_advance_reroll_authority(state=state, decisions=decisions, request=request)
        validate_pending_paid_reroll(state=state, decisions=decisions, offer=offer, result=result)
    elif request.decision_type == DICE_REROLL_COMPONENTS_DECISION_TYPE:
        offer = paid_hazardous_reroll_authority(state=state, decisions=decisions, request=request)
        validate_pending_paid_reroll(state=state, decisions=decisions, offer=offer, result=result)
    else:
        validate_wound_reroll_request(lifecycle, request)


def _is_attack_reroll(lifecycle: GameLifecycle, request: DecisionRequest) -> bool:
    if request.decision_type != DICE_REROLL_DECISION_TYPE:
        return False
    if (
        is_paid_hit_failure_request(request)
        or is_paid_attack_reroll_request(request)
        or _issued_after_physical_wound(lifecycle, request)
    ):
        return True
    # A drifted pending payload cannot reclassify the originally issued choice.
    payloads = (
        request.payload,
        *(
            event.payload["payload"]
            for event in lifecycle.decision_controller.event_log.records
            if event.event_type == "decision_requested"
            and isinstance(event.payload, dict)
            and event.payload.get("request_id") == request.request_id
            and "payload" in event.payload
        ),
    )
    return any(
        isinstance(payload, dict)
        and ("attack_context" in payload or payload.get("roll_type") == "attack_sequence.wound")
        for payload in payloads
    )


def _issued_after_physical_wound(lifecycle: GameLifecycle, request: DecisionRequest) -> bool:
    """The original physical roll also binds routing when both wire copies drift."""
    last_roll_type: JsonValue = None
    for event in lifecycle.decision_controller.event_log.records:
        if not isinstance(event.payload, dict):
            continue
        if event.event_type == "dice_rolled":
            spec = event.payload.get("spec")
            if isinstance(spec, dict):
                last_roll_type = spec.get("roll_type")
        if (
            event.event_type == "decision_requested"
            and event.payload.get("request_id") == request.request_id
        ):
            return last_roll_type == "attack_sequence.wound"
    return False


def validate_wound_reroll_request(lifecycle: GameLifecycle, request: DecisionRequest) -> None:
    payload = request.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Attack reroll requires an object payload.")
    issued = tuple(
        event.payload
        for event in lifecycle.decision_controller.event_log.records
        if event.event_type == "decision_requested"
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == request.request_id
    )
    if len(issued) != 1 or canonical_json(issued[0]) != canonical_json(request.to_payload()):
        raise GameLifecycleError("Wound reroll request differs from its issued authority.")
    if payload.get("roll_type") != "attack_sequence.wound" and not _issued_after_physical_wound(
        lifecycle, request
    ):
        return
    state = lifecycle._require_state()
    decisions = lifecycle.decision_controller
    sequence = active_attack_sequence_for_state(state)
    if sequence is None:
        raise GameLifecycleError("Wound reroll requires an active attack host.")
    context = payload.get("attack_context")
    if not isinstance(context, dict) or type(context.get("attack_context_id")) is not str:
        raise GameLifecycleError("Wound reroll requires its attack context.")
    context_id = cast(str, context["attack_context_id"])
    if not _source_backed_attack_context_id_matches_active_pool(
        attack_sequence=sequence, attack_context_id=context_id
    ):
        raise GameLifecycleError("Wound reroll attack context drift.")
    if (
        sequence.current_gathered_group is not None
        and sequence.current_gathered_group.native_snapshots
    ):
        from warhammer40k_core.engine.gathered_dice_occurrence import unresolved_dice_occurrence

        occurrence = unresolved_dice_occurrence(
            sequence=sequence, events=decisions.event_log.records
        )
        if occurrence.step != "wound" or occurrence.sequence.attack_context_id() != context_id:
            raise GameLifecycleError("Wound reroll native physical occurrence drift.")
        physical = occurrence.physical
        pool = occurrence.sequence.current_pool()
    else:
        physical = _unresolved_gathered_wound(sequence=sequence, events=decisions.event_log.records)
        pool = sequence.current_pool()
    if physical.spec != attack_sequence_wound_roll_spec(
        weapon_profile_id=pool.weapon_profile_id,
        attack_context_id=context_id,
        attacker_player_id=sequence.attacker_player_id,
    ):
        raise GameLifecycleError("Wound reroll physical attack identity drift.")
    roll = latest_roll_state(decisions=decisions, roll_id=physical.roll_id)
    if roll != DiceRollState.from_result(physical) or any(
        event.event_type == "attack_sequence_step"
        and isinstance(event.payload, dict)
        and event.payload.get("step") == "wound"
        and event.payload.get("attack_context_id") == context_id
        for event in decisions.event_log.records
    ):
        raise GameLifecycleError("Wound reroll no longer owns an unresolved physical die.")
    expected = build_source_backed_wound_reroll_request(
        state=state,
        decisions=decisions,
        roll_state=roll,
        pool=pool,
        attacking_unit_instance_id=sequence.attacking_unit_instance_id,
        attacker_model_instance_id=pool.attacker_model_instance_id,
        attacker_keywords=rules_unit_view_by_id(
            state=state, unit_instance_id=sequence.attacking_unit_instance_id
        ).keywords,
        attack_context_id=context_id,
        source_phase=sequence.source_phase,
        runtime_modifier_registry=lifecycle._require_runtime_content_bundle().runtime_modifier_registry,
        request_id=request.request_id,
    )
    if expected is None or canonical_json(expected.to_payload()) != canonical_json(
        request.to_payload()
    ):
        raise GameLifecycleError("Wound reroll request differs from current source authority.")


def _unresolved_gathered_wound(
    *, sequence: AttackSequence, events: tuple[EventRecord, ...]
) -> DiceRollResult:
    """Bind the first unfinished Wound to its physical Hit and generated-hit lineage."""
    pool = sequence.current_pool()
    hits = [
        event.payload
        for event in events
        if event.event_type == "attack_sequence_step"
        and isinstance(event.payload, dict)
        and event.payload.get("step") == "hit"
        and event.payload.get("sequence_id") == sequence.sequence_id
        and event.payload.get("pool_index") == sequence.pool_index
    ]
    if tuple(row.get("attack_index") for row in hits) != tuple(range(pool.attacks)):
        raise GameLifecycleError("Wound reroll requires a complete gathered Hit step.")
    specs: dict[str, str] = {}
    for index, row in enumerate(hits):
        raw_hit = row.get("payload")
        if not isinstance(raw_hit, dict):
            raise GameLifecycleError("Wound reroll requires typed Hit evidence.")
        hit = HitRoll.from_payload(cast(HitRollPayload, raw_hit))
        current = replace(sequence, attack_index=index)
        if row.get("attack_context_id") != current.attack_context_id():
            raise GameLifecycleError("Wound reroll original Hit identity drift.")
        if not hit.successful:
            continue
        for generated in range(hit.generated_hits):
            if generated:
                current = current.advanced_after_generated_hit(hit)
            context_id = current.attack_context_id()
            spec = attack_sequence_wound_roll_spec(
                weapon_profile_id=pool.weapon_profile_id,
                attack_context_id=context_id,
                attacker_player_id=sequence.attacker_player_id,
            )
            specs[canonical_json(spec.to_payload())] = context_id
    completed = {
        cast(str, event.payload.get("attack_context_id"))
        for event in events
        if event.event_type == "attack_sequence_step"
        and isinstance(event.payload, dict)
        and event.payload.get("step") == "wound"
        and event.payload.get("sequence_id") == sequence.sequence_id
        and event.payload.get("pool_index") == sequence.pool_index
    }
    for event in events:
        if event.event_type != "dice_rolled" or not isinstance(event.payload, dict):
            continue
        physical = DiceRollResult.from_payload(cast(DiceRollResultPayload, event.payload))
        pending_context_id = specs.get(canonical_json(physical.spec.to_payload()))
        if pending_context_id is not None and pending_context_id not in completed:
            return physical
    raise GameLifecycleError("Wound reroll has no unresolved gathered physical die.")
