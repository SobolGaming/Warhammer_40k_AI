"""A paid reroll for independent tests at an attack's Hazardous completion."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import (
    DiceRollSpec,
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.decision import DICE_REROLL_COMPONENTS_DECISION_TYPE
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.paid_attack_reroll_windows import paid_reroll_policy_for_unit
from warhammer40k_core.engine.paid_rerolls import PaidReroll, build_paid_reroll_request
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_state import AttackSequence
    from warhammer40k_core.engine.game_state import GameState

_HAZARDOUS_REROLL_OPENED = "paid_hazardous_reroll_opened"
_PREFIX = "paid-hazardous-reroll:"


def is_paid_hazardous_reroll_request(request: DecisionRequest) -> bool:
    return request.decision_type == DICE_REROLL_COMPONENTS_DECISION_TYPE and (
        request.request_id.startswith(_PREFIX)
    )


def retained_paid_hazardous_roll(
    *, decisions: DecisionController, sequence: AttackSequence, spec: DiceRollSpec
) -> DiceRollState | None:
    opened = tuple(
        event.payload
        for event in decisions.event_log.records
        if event.event_type == _HAZARDOUS_REROLL_OPENED
        and isinstance(event.payload, dict)
        and event.payload.get("sequence_id") == sequence.sequence_id
    )
    if not opened:
        return None
    if len(opened) != 1 or not isinstance(roll_id := opened[0].get("roll_id"), str):
        raise GameLifecycleError("Paid Hazardous reroll must retain exactly one physical roll.")
    if not any(
        record.request.request_id == opened[0].get("request_id") for record in decisions.records
    ):
        raise GameLifecycleError("Paid Hazardous reroll cannot resume before its choice resolves.")
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    if roll.original_result.spec != spec:
        raise GameLifecycleError("Paid Hazardous physical roll specification drifted.")
    return roll


def request_paid_hazardous_reroll(
    *,
    state: GameState,
    decisions: DecisionController,
    sequence: AttackSequence,
    roll: DiceRollState,
) -> LifecycleStatus | None:
    offer = _offer(state=state, sequence=sequence, roll=roll)
    if offer is None:
        return None
    request = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    if request is None:
        return None
    decisions.request_decision(request)
    decisions.event_log.append(
        _HAZARDOUS_REROLL_OPENED,
        {
            "request_id": request.request_id,
            "sequence_id": sequence.sequence_id,
            "roll_id": offer.roll_id,
        },
    )
    return LifecycleStatus.waiting_for_decision(stage=state.stage, decision_request=request)


def paid_hazardous_reroll_authority(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> PaidReroll:
    from warhammer40k_core.engine.attack_sequence_hazardous import hazardous_roll_spec_for_sequence
    from warhammer40k_core.engine.hazardous_completion import selected_hazardous_completion_sequence

    if not is_paid_hazardous_reroll_request(request):
        raise DecisionError("Unsupported grouped reroll request.")
    sources = tuple(
        event.payload
        for event in decisions.event_log.records
        if event.event_type == _HAZARDOUS_REROLL_OPENED
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == request.request_id
    )
    if (
        len(sources) != 1
        or not isinstance(sequence_id := sources[0].get("sequence_id"), str)
        or not isinstance(roll_id := sources[0].get("roll_id"), str)
    ):
        raise DecisionError("Paid Hazardous reroll lost its unique issued occurrence.")
    sequence = selected_hazardous_completion_sequence(
        event_records=decisions.event_log.records, sequence_id=sequence_id
    )
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    if roll.original_result.spec != hazardous_roll_spec_for_sequence(sequence):
        raise DecisionError("Paid Hazardous reroll does not own its physical roll.")
    offer = _offer(state=state, sequence=sequence, roll=roll)
    if offer is None or request.request_id != offer.request_id:
        raise DecisionError("Paid Hazardous reroll is no longer eligible.")
    return offer


def paid_hazardous_decline_result(request: DecisionRequest) -> DecisionResult:
    return DecisionResult(
        result_id="validate-restored-paid-reroll",
        request_id=request.request_id,
        decision_type=request.decision_type,
        actor_id=request.actor_id,
        selected_option_id=request.options[0].option_id,
        payload={"submission_kind": "dice_reroll_components", "selected_indices": []},
    )


def _offer(*, state: GameState, sequence: AttackSequence, roll: DiceRollState) -> PaidReroll | None:
    spec = roll.original_result.spec
    unit_id = sequence.attacking_unit_instance_id
    payer = sequence.attacker_player_id
    if (
        spec.roll_type != "hazardous_test"
        or spec.actor_id != unit_id
        or spec.reroll_forbidden_rule_ids
        or roll.rerolls
        or roll.result_override is not None
    ):
        return None
    policy = paid_reroll_policy_for_unit(
        state=state, actor=payer, unit_id=unit_id, roll_class="hazardous"
    )
    if policy is None:
        return None
    source_id, resource = policy
    return PaidReroll(
        permission=RerollPermission(
            source_id=source_id,
            timing_window=f"{_PREFIX}{sequence.sequence_id}",
            owning_player_id=payer,
            eligible_roll_type=spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.COMPONENT_SELECTION,
            allowed_component_selections=tuple(
                (index,) for index in range(len(roll.current_values))
            ),
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
        physical_actor_id=unit_id,
        select_components_independently=True,
        context_payload={"sequence_id": sequence.sequence_id, "unit_instance_id": unit_id},
    )
