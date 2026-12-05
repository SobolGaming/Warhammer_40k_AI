from __future__ import annotations

# This extracted validator shares the lifecycle's configured engine owners.
# pyright: reportPrivateUsage=false
from typing import TYPE_CHECKING

from warhammer40k_core.engine.charge_move_start_stratagems import (
    is_charge_move_start_stratagem_request,
    validate_charge_move_start_stratagem,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.mortal_wound_stratagems import (
    is_mortal_wound_stratagem_request,
    validate_mortal_wound_stratagem_request,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.sequencing_submission_authority import (
    validate_loaded_timing_batch_authority,
)
from warhammer40k_core.engine.shooting_surge_distance import SURGE_PARTICIPANT_KEY
from warhammer40k_core.engine.stratagem_timing_candidates import (
    validate_pending_timing_stratagem_request,
)
from warhammer40k_core.engine.stratagems import (
    invalid_stratagem_use_status,
    is_stratagem_window_decline_result,
    stratagem_window_decline_allowed,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.lifecycle import GameLifecycle


def prevalidate_stratagem_decision(
    lifecycle: GameLifecycle, request: DecisionRequest, result: DecisionResult
) -> LifecycleStatus | None:
    state = lifecycle._require_state()
    result.validate_for_request(request)
    from warhammer40k_core.engine.charge_roll_dispatch import invalid_charge_reroll

    charge_status = invalid_charge_reroll(lifecycle, request, result)
    if charge_status is not None:
        return charge_status
    if lifecycle._result_resolves_active_reaction_frame(result):
        lifecycle.reaction_queue.validate_result(result)
    try:
        if is_mortal_wound_stratagem_request(request):
            validate_mortal_wound_stratagem_request(
                state=state, decisions=lifecycle.decision_controller, request=request
            )
            invalid = lifecycle._pre_validate_attack_sequence_decision(request, result)
            if invalid is not None:
                return invalid
        validate_loaded_stratagem_request(lifecycle, request)
    except (
        DecisionError,
        GameLifecycleError,
    ):
        return LifecycleStatus.invalid(
            stage=state.stage,
            message="Stratagem timing request is no longer authoritative.",
            payload={"invalid_reason": "stratagem_timing_authority_drift"},
        )
    if is_stratagem_window_decline_result(result):
        if not stratagem_window_decline_allowed(request=request, result=result):
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Stratagem window decline is not allowed for this request.",
                payload={"invalid_reason": "decline_not_allowed"},
            )
        return None
    return invalid_stratagem_use_status(
        state=state,
        request=request,
        result=result,
        decisions=lifecycle.decision_controller,
        stratagem_cost_modifier_registry=lifecycle._require_runtime_content_bundle().stratagem_cost_modifier_registry,
        preview_optional_discounts=True,
    )


def validate_loaded_stratagem_request(lifecycle: GameLifecycle, request: DecisionRequest) -> None:
    if is_charge_move_start_stratagem_request(request):
        validate_charge_move_start_stratagem(
            state=lifecycle._require_state(),
            decisions=lifecycle.decision_controller,
            request=request,
            handler=lifecycle._charge_phase_handler,
        )
    batch = validate_pending_timing_stratagem_request(
        decisions=lifecycle.decision_controller, request=request
    )
    if batch is not None:
        nested_surge = (
            isinstance(request.payload, dict) and SURGE_PARTICIPANT_KEY in request.payload
        )
        validate_loaded_timing_batch_authority(
            state=lifecycle._require_state(),
            decisions=lifecycle.decision_controller,
            batch=batch,
            config=lifecycle._require_config(),
            reaction_queue=lifecycle.reaction_queue,
            runtime_bundle_provider=lifecycle._require_runtime_content_bundle,
            shooting_handler_provider=lambda: lifecycle._shooting_phase_handler,
            selected_request=request if nested_surge else None,
        )


def validate_restored_stratagem_timing(lifecycle: GameLifecycle) -> None:
    request = lifecycle._pending_decision_request()
    if request is not None and (
        is_charge_move_start_stratagem_request(request)
        or (isinstance(request.payload, dict) and SURGE_PARTICIPANT_KEY in request.payload)
    ):
        validate_loaded_stratagem_request(lifecycle, request)
