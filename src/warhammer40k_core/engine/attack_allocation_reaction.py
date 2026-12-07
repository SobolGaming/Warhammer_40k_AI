"""Authoritative model allocation window for optional paid attack reactions."""

from __future__ import annotations

# This boundary shares the grouped attack allocation owner's live geometry.
# pyright: reportPrivateUsage=false
from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.stratagems import (
    STRATAGEM_DECISION_TYPE,
    StratagemEligibilityContext,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_use_options_from_index,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_model import SaveDieEntryPayload
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex

ATTACK_ALLOCATED_TARGET_IDS_KEY = "attack_allocated_unit_ids"


def offer_attack_allocation_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    index: StratagemCatalogIndex | None,
    costs: StratagemCostModifierRegistry | None,
    model_id: str,
    save_die: SaveDieEntryPayload,
) -> LifecycleStatus | None:
    if index is None or not index.records_for(TimingTriggerKind.ATTACK_ALLOCATED):
        return None
    context = _context(state, model_id=model_id, save_die=save_die)
    if any(
        is_attack_allocation_stratagem_request(record.request)
        and stratagem_window_context_from_request(record.request) == context
        for record in decisions.records
    ):
        return None
    request = _request(state, context=context, index=index, costs=costs)
    if request is None:
        return None
    decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=request,
        payload={"phase_body_status": "attack_allocation_stratagem_pending"},
    )


def is_attack_allocation_stratagem_request(request: DecisionRequest) -> bool:
    data = request.payload
    return (
        request.decision_type == STRATAGEM_DECISION_TYPE
        and isinstance(data, dict)
        and isinstance(context := data.get("stratagem_context"), dict)
        and context.get("trigger_kind") == TimingTriggerKind.ATTACK_ALLOCATED
    )


def current_attack_allocation(
    state: GameState, decisions: DecisionController
) -> tuple[str, SaveDieEntryPayload]:
    """Recover the exact model and ordered die without trusting a submitted witness."""
    from warhammer40k_core.engine.attack_damage_modifier_selection import (
        retained_damage_allocation_model,
    )
    from warhammer40k_core.engine.attack_sequence_geometry_targets import (
        _current_allocation_group_for_order,
        _legal_model_ids_for_allocation_group_damage,
    )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state

    sequence = active_attack_sequence_for_state(state)
    pending = None if sequence is None else sequence.pending_grouped_damage
    if pending is None or pending.next_index >= len(pending.sorted_save_dice):
        raise GameLifecycleError("Attack allocation reaction requires pending grouped damage.")
    die = pending.sorted_save_dice[pending.next_index]
    group = _current_allocation_group_for_order(
        state=state, allocation_groups=pending.ordered_allocation_groups()
    )
    if group is None:
        raise GameLifecycleError("Attack allocation reaction requires a living target group.")
    legal_models = _legal_model_ids_for_allocation_group_damage(state=state, allocation_group=group)
    model_id = retained_damage_allocation_model(
        decisions=decisions,
        attack_context_id=die["attack_context"]["attack_context_id"],
        save_die=validate_json_value(die),
    )
    if model_id is None and len(legal_models) == 1:
        (model_id,) = legal_models
    if model_id is None or model_id not in legal_models:
        raise GameLifecycleError("Attack allocation reaction lost its exact allocated model.")
    return model_id, die


def validate_attack_allocation_stratagem_request(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    index: StratagemCatalogIndex,
    costs: StratagemCostModifierRegistry,
) -> None:
    model_id, die = current_attack_allocation(state, decisions)
    if (
        _request(
            state,
            context=_context(state, model_id=model_id, save_die=die),
            index=index,
            costs=costs,
            request_id=request.request_id,
        )
        != request
    ):
        raise GameLifecycleError("Attack allocation Stratagem no longer matches its live choice.")


def _context(
    state: GameState, *, model_id: str, save_die: SaveDieEntryPayload
) -> StratagemEligibilityContext:
    attack = save_die["attack_context"]
    attack_id = attack["attack_context_id"]
    return StratagemEligibilityContext.from_state(
        state=state,
        player_id=attack["defender_player_id"],
        trigger_kind=TimingTriggerKind.ATTACK_ALLOCATED,
        timing_window_id=f"{attack_id}:allocated:{model_id}",
        trigger_payload={
            ATTACK_ALLOCATED_TARGET_IDS_KEY: [attack["target_unit_instance_id"]],
            "attack_context_id": attack_id,
            "allocated_model_instance_id": model_id,
            "roll_id": save_die["roll_state"]["original_result"]["roll_id"],
        },
    )


def _request(
    state: GameState,
    *,
    context: StratagemEligibilityContext,
    index: StratagemCatalogIndex,
    costs: StratagemCostModifierRegistry | None,
    request_id: str | None = None,
) -> DecisionRequest | None:
    options = stratagem_use_options_from_index(
        state=state, context=context, index=index, stratagem_cost_modifier_registry=costs
    )
    if not options:
        return None
    return create_stratagem_use_decision_request(
        state=state,
        context=context,
        options=(*options, stratagem_decline_option()),
        request_id=request_id,
    )
