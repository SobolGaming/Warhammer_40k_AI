from __future__ import annotations

from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine import command_bodyguard_revival as revival
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.healing import (
    SELECT_HEALING_MODEL_DECISION_TYPE,
    HealingEffect,
    apply_recorded_healing_model_decision,
    healing_effect_from_request,
    invalid_healing_model_decision_status,
)
from warhammer40k_core.engine.healing_revival import (
    SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE,
    apply_recorded_healing_revival_placement_decision,
    healing_effect_from_revival_request,
    invalid_healing_revival_placement_status,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus

HEALING_DECISION_TYPES = frozenset(
    (
        revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE,
        SELECT_HEALING_MODEL_DECISION_TYPE,
        SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE,
    )
)
PARAMETERIZED_HEALING_DECISION_TYPES = frozenset((SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE,))


def healing_source_rule_id_for_request(request: DecisionRequest) -> str | None:
    """Return stable source ownership for any supported healing continuation."""

    if type(request) is not DecisionRequest:
        raise GameLifecycleError("Healing continuation source routing requires a request.")
    if request.decision_type == revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE:
        if not isinstance(request.payload, dict) or not isinstance(
            request.payload.get("source_rule_id"), str
        ):
            raise GameLifecycleError("Bodyguard return requires a source.")
        return str(request.payload["source_rule_id"])
    if request.decision_type == SELECT_HEALING_MODEL_DECISION_TYPE:
        return healing_effect_from_request(request=request).source_rule_id
    if request.decision_type == SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE:
        return healing_effect_from_revival_request(request=request).source_rule_id
    return None


def invalid_healing_decision_status(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
    ruleset_descriptor: RulesetDescriptor,
) -> LifecycleStatus | None:
    if request.decision_type == revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE:
        from warhammer40k_core.engine.decision_request import DecisionError

        try:
            result.validate_for_request(request)
            if revival.current_offer(state, decisions, request) is not None:
                return None
        except DecisionError:
            return LifecycleStatus.invalid(
                stage=state.stage, message="Invalid Bodyguard return choice."
            )
        return LifecycleStatus.invalid(
            stage=state.stage, message="Bodyguard return is no longer available."
        )
    if request.decision_type == SELECT_HEALING_MODEL_DECISION_TYPE:
        return invalid_healing_model_decision_status(
            state=state,
            decisions=decisions,
            request=request,
            result=result,
        )
    if request.decision_type == SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE:
        return invalid_healing_revival_placement_status(
            state=state,
            decisions=decisions,
            request=request,
            result=result,
            ruleset_descriptor=ruleset_descriptor,
        )
    raise GameLifecycleError("Unsupported healing decision type.")


def apply_recorded_healing_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    request: DecisionRequest,
    result: DecisionResult,
) -> tuple[HealingEffect | revival.RevivalOffer, DecisionRequest | None]:
    if request.decision_type == revival.SELECT_BODYGUARD_RETURN_DECISION_TYPE:
        return revival.apply_return(state, decisions, request, result)
    if request.decision_type == SELECT_HEALING_MODEL_DECISION_TYPE:
        effect = healing_effect_from_request(request=request)
        return apply_recorded_healing_model_decision(
            state=state,
            decisions=decisions,
            ruleset_descriptor=ruleset_descriptor,
            request=request,
            result=result,
            effect=effect,
        )
    if request.decision_type == SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE:
        effect = healing_effect_from_revival_request(request=request)
        return apply_recorded_healing_revival_placement_decision(
            state=state,
            decisions=decisions,
            ruleset_descriptor=ruleset_descriptor,
            request=request,
            result=result,
            effect=effect,
        )
    raise GameLifecycleError("Unsupported healing decision type.")


__all__ = (
    "HEALING_DECISION_TYPES",
    "PARAMETERIZED_HEALING_DECISION_TYPES",
    "apply_recorded_healing_decision",
    "healing_source_rule_id_for_request",
    "invalid_healing_decision_status",
)
