"""Source-backed paid rerolls at the physical Advance boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import (
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.advance_roll import AdvanceRollRequest, AdvanceRollRequestPayload
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.paid_attack_reroll_windows import paid_reroll_policy_for_unit
from warhammer40k_core.engine.paid_rerolls import PaidReroll, build_paid_reroll_request
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

_PREFIX = "paid-advance-reroll:"


def is_paid_advance_reroll_request(request: DecisionRequest) -> bool:
    return request.request_id.startswith(_PREFIX)


def request_paid_advance_reroll_if_available(
    *,
    state: GameState,
    decisions: DecisionController,
    roll: DiceRollState,
    context: dict[str, JsonValue],
) -> LifecycleStatus | None:
    offer = _derive_offer(state, roll, context)
    if offer is None:
        return None
    _validate_advance_history(decisions, roll, context)
    request = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    if request is None:
        return None
    decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=request,
        payload={
            "phase": BattlePhase.MOVEMENT.value,
            "phase_body_status": "advance_roll_reroll_pending",
            "battle_round": state.battle_round,
            "active_player_id": state.active_player_id,
            "unit_instance_id": context["unit_instance_id"],
        },
    )


def paid_advance_reroll_authority(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> PaidReroll:
    payload = request.payload
    context = payload.get("movement_context") if isinstance(payload, dict) else None
    roll_id = payload.get("roll_id") if isinstance(payload, dict) else None
    if not isinstance(context, dict) or not isinstance(roll_id, str):
        raise GameLifecycleError("Paid Advance reroll has no recorded movement and roll context.")
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    offer = _derive_offer(state, roll, context)
    if offer is None or request.request_id != offer.request_id:
        raise GameLifecycleError("Paid Advance reroll source or active movement selection drifted.")
    _validate_advance_history(decisions, roll, context)
    return offer


def _derive_offer(
    state: GameState, roll: DiceRollState, context: dict[str, JsonValue]
) -> PaidReroll | None:
    spec = roll.original_result.spec
    actor = state.active_player_id
    unit_id = context.get("unit_instance_id")
    movement = state.movement_phase_state
    if (
        actor is None
        or spec.actor_id != unit_id
        or spec.roll_type != "advance_roll"
        or spec.reroll_forbidden_rule_ids
        or not isinstance(unit_id, str)
        or roll.rerolls
        or roll.result_override is not None
        or roll.original_result.source == "fixed"
        or state.current_battle_phase is not BattlePhase.MOVEMENT
        or movement is None
        or movement.active_selection is None
        or movement.active_selection.unit_instance_id != unit_id
        or context.get("game_id") != state.game_id
        or context.get("battle_round") != state.battle_round
        or context.get("phase") != BattlePhase.MOVEMENT.value
        or context.get("movement_phase_action") != "advance"
    ):
        return None
    policy = paid_reroll_policy_for_unit(
        state=state, actor=actor, unit_id=unit_id, roll_class="advance"
    )
    if policy is None:
        return None
    source_id, resource = policy
    action_id = context.get("action_result_id")
    if not isinstance(action_id, str):
        raise GameLifecycleError("Paid Advance reroll has no recorded action result.")
    return PaidReroll(
        permission=RerollPermission(
            source_id=source_id,
            timing_window=f"{_PREFIX}{action_id}",
            owning_player_id=actor,
            eligible_roll_type=spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
        context_payload={"movement_context": context},
        physical_actor_id=unit_id,
    )


def _validate_advance_history(
    decisions: DecisionController, roll: DiceRollState, context: dict[str, JsonValue]
) -> None:
    payload = context.get("advance_roll_request")
    if not isinstance(payload, dict):
        raise GameLifecycleError("Paid Advance reroll lacks its original roll request.")
    advance = AdvanceRollRequest.from_payload(cast(AdvanceRollRequestPayload, payload))
    action_id = context.get("action_result_id")
    if (
        roll.original_result.spec != advance.spec
        or advance.request_id != f"{action_id}:advance-roll"
        or advance.unit_instance_id != context["unit_instance_id"]
        or context.get("advance_roll_state") != validate_json_value(roll.to_payload())
    ):
        raise GameLifecycleError("Paid Advance reroll differs from its original physical roll.")
    if (
        sum(
            event.event_type == "advance_roll_requested"
            and isinstance(event.payload, dict)
            and event.payload.get("advance_roll_request") == payload
            for event in decisions.event_log.records
        )
        != 1
    ):
        raise GameLifecycleError("Paid Advance reroll lacks a unique rolled Advance.")
    matching_actions = tuple(
        row.result
        for row in decisions.records
        if row.request.request_id == context.get("action_request_id")
        and row.result.result_id == action_id
        and row.result.decision_type == "select_movement_action"
        and row.result.actor_id == advance.player_id
    )
    if len(matching_actions) != 1:
        raise GameLifecycleError("Paid Advance reroll lacks its original movement action.")
    action = matching_actions[0]
    if (
        not isinstance(action.payload, dict)
        or action.payload.get("movement_phase_action") != "advance"
        or action.payload.get("unit_instance_id") != advance.unit_instance_id
        or action.payload.get("movement_mode") != context.get("movement_mode")
        or action.selected_option_id != context.get("action_selected_option_id")
    ):
        raise GameLifecycleError("Paid Advance reroll movement action changed.")
