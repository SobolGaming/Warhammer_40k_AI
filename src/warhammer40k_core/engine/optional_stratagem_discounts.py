"""Accepted optional reductions for one engine-issued Stratagem use."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
    source_result_payload_for_cost_choice,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
        StratagemCostChoiceRequestContext,
        StratagemCostChoiceResultContext,
    )

_USE_DISCOUNT = "use_discount"
_DECLINE_DISCOUNT = "decline_discount"


def recorded_stratagem_discount_choice(
    *,
    decisions: DecisionController | None,
    hook_id: str,
    source_result_id: str | None,
) -> bool | None:
    if decisions is None or source_result_id is None:
        return None
    for record in reversed(decisions.records):
        if (
            record.request.decision_type != SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE
            or not isinstance(payload := record.request.payload, dict)
            or payload.get("hook_id") != hook_id
            or payload.get("source_decision_result_id") != source_result_id
        ):
            continue
        return record.result.selected_option_id == _USE_DISCOUNT
    return None


def optional_stratagem_discount_request(
    *,
    context: StratagemCostChoiceRequestContext,
    hook_id: str,
    source_id: str,
) -> DecisionRequest | None:
    if (
        recorded_stratagem_discount_choice(
            decisions=context.decisions,
            hook_id=hook_id,
            source_result_id=context.source_result.result_id,
        )
        is not None
    ):
        return None
    options = [DecisionOption(_USE_DISCOUNT, "Use Stratagem discount", {"use_ability": True})]
    may_decline = context.discount_decline_is_affordable
    if may_decline is None or may_decline():
        options.append(
            DecisionOption(_DECLINE_DISCOUNT, "Decline Stratagem discount", {"use_ability": False})
        )
    return DecisionRequest(
        request_id=context.state.next_decision_request_id(),
        decision_type=SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
        actor_id=context.eligibility_context.player_id,
        payload={
            "hook_id": hook_id,
            "source_rule_id": source_id,
            "stratagem_id": context.definition.stratagem_id,
            "target_unit_instance_id": context.target_binding.target_unit_instance_id,
            "source_decision_request_id": context.source_request.request_id,
            "source_decision_result_id": context.source_result.result_id,
            "source_decision_result": source_result_payload_for_cost_choice(context.source_result),
        },
        options=tuple(options),
    )


def validate_optional_stratagem_discount_result(
    *,
    context: StratagemCostChoiceResultContext,
    hook_id: str,
    source_id: str,
) -> bool:
    payload = context.request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != hook_id:
        return False
    if (
        payload.get("source_rule_id") != source_id
        or payload.get("stratagem_id") != context.definition.stratagem_id
        or payload.get("source_decision_request_id") != context.source_request.request_id
        or payload.get("source_decision_result_id") != context.source_result.result_id
        or payload.get("target_unit_instance_id") != context.target_binding.target_unit_instance_id
        or context.result.actor_id != context.eligibility_context.player_id
        or context.result.selected_option_id not in {_USE_DISCOUNT, _DECLINE_DISCOUNT}
    ):
        raise GameLifecycleError("Optional Stratagem discount choice source drift.")
    return True
