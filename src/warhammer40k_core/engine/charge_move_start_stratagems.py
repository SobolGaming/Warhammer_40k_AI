"""Finite Stratagem opportunities at the start of an ordinary Charge move."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.stratagems_model import (
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_requests import (
    create_stratagem_use_decision_request,
    request_phase_stratagem_opportunity,
    stratagem_decline_option,
    stratagem_use_options_from_index,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.phases.charge import ChargePhaseHandler
    from warhammer40k_core.engine.phases.fight import FightPhaseHandler

CHARGE_MOVE_UNIT_IDS_KEY = "charge_move_unit_instance_ids"


def _charge_move_start_context(state: GameState) -> StratagemEligibilityContext | None:
    charge = state.charge_phase_state
    if (
        state.current_battle_phase is not BattlePhase.CHARGE
        or charge is None
        or charge.interruption is not None
        or charge.active_player_id != state.active_player_id
        or charge.battle_round != state.battle_round
        or charge.target_selection is None
    ):
        return None
    distance = charge.move_pending_distance_state()
    if distance is None:
        return None
    selection = charge.target_selection
    action_id = distance.roll_result.request.request_id
    return StratagemEligibilityContext.from_state(
        state=state,
        player_id=charge.active_player_id,
        trigger_kind=TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE,
        timing_window_id=f"charge-move-start:{action_id}",
        trigger_payload={
            "charge_move_action_id": action_id,
            CHARGE_MOVE_UNIT_IDS_KEY: [selection.unit_instance_id],
            "charge_target_selection_result_id": selection.result_id,
            "charge_target_unit_instance_ids": list(selection.target_ids),
        },
    )


def request_charge_move_start_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    handler: ChargePhaseHandler,
) -> LifecycleStatus | None:
    records = tuple(
        record
        for record in handler.stratagem_index.records_for(TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE)
        if record.definition.timing.phase is BattlePhase.CHARGE and not record.disabled
    )
    context = _charge_move_start_context(state) if records else None
    if context is None:
        return None
    return request_phase_stratagem_opportunity(
        state=state,
        decisions=decisions,
        cost_modifiers=handler.stratagem_cost_modifier_registry,
        context=context,
        records=records,
        status="move_start",
    )


def is_phase_move_start_stratagem_request(
    request: DecisionRequest, *, phase: BattlePhase = BattlePhase.CHARGE
) -> bool:
    if request.decision_type != STRATAGEM_DECISION_TYPE or not isinstance(request.payload, dict):
        return False
    context = request.payload.get("stratagem_context")
    return (
        isinstance(context, dict)
        and context.get("phase") == phase.value
        and context.get("trigger_kind") == TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE.value
    )


def validate_charge_move_start_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    handler: ChargePhaseHandler,
) -> None:
    validate_move_start_options(
        state=state,
        decisions=decisions,
        request=request,
        handler=handler,
        context=_charge_move_start_context(state),
        label="Charge",
    )


def validate_move_start_options(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    handler: ChargePhaseHandler | FightPhaseHandler,
    context: StratagemEligibilityContext | None,
    label: str,
) -> None:
    if (
        context is None
        or request.actor_id != context.player_id
        or stratagem_window_context_from_request(request) != context
        or sum(
            event.event_type == "decision_requested" and event.payload == request.to_payload()
            for event in decisions.event_log.records
        )
        != 1
    ):
        raise GameLifecycleError(f"{label} move-start Stratagem context drift.")
    options = stratagem_use_options_from_index(
        state=state,
        index=handler.stratagem_index,
        context=context,
        stratagem_cost_modifier_registry=handler.stratagem_cost_modifier_registry,
    )
    if not options or request != create_stratagem_use_decision_request(
        state=state,
        context=context,
        request_id=request.request_id,
        options=(*options, stratagem_decline_option()),
    ):
        raise GameLifecycleError(f"{label} move-start Stratagem option drift.")
