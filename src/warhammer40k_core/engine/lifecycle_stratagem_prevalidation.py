from __future__ import annotations

# This extracted validator shares the lifecycle's configured engine owners.
# pyright: reportPrivateUsage=false
from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_allocation_reaction import (
    is_attack_allocation_stratagem_request,
    validate_attack_allocation_stratagem_request,
)
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.charge_move_start_stratagems import (
    is_phase_move_start_stratagem_request,
    validate_charge_move_start_stratagem,
    validate_move_start_options,
)
from warhammer40k_core.engine.command_shock_radius import (
    RADIUS,
    is_radius_window,
    validate_radius_window,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.mortal_wound_stratagems import (
    is_mortal_wound_stratagem_request,
    validate_mortal_wound_stratagem_request,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.sequencing_submission_authority import (
    validate_loaded_timing_batch_authority,
)
from warhammer40k_core.engine.shooting_surge_distance import SURGE_PARTICIPANT_KEY
from warhammer40k_core.engine.stratagem_timing_candidates import (
    validate_pending_timing_stratagem_request,
)
from warhammer40k_core.engine.stratagems import (
    STRATAGEM_DECISION_TYPE,
    StratagemCatalogIndex,
    invalid_stratagem_use_status,
    is_stratagem_window_decline_result,
    stratagem_window_decline_allowed,
)
from warhammer40k_core.engine.stratagems_requests import (
    create_stratagem_use_decision_request,
    stratagem_decline_option,
    stratagem_use_options_from_index,
    stratagem_window_context_from_request,
    stratagem_window_declined_for_context,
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


def _validate_committed_deep_strike_request(
    lifecycle: GameLifecycle, request: DecisionRequest
) -> None:
    if request.decision_type != STRATAGEM_DECISION_TYPE:
        return
    from warhammer40k_core.engine.phases.movement_reinforcements import (
        INGRESS_WINDOW_PREFIX,
        committed_deep_strike_context,
        current_ingress_commitment,
        ingress_commitment_records,
    )

    state = lifecycle._require_state()
    context = stratagem_window_context_from_request(request)
    is_ingress_window = bool(
        context.timing_window_id and context.timing_window_id.startswith(INGRESS_WINDOW_PREFIX)
    )
    commitment = current_ingress_commitment(state=state, decisions=lifecycle.decision_controller)
    if commitment is None or commitment[2] is not BattlefieldPlacementKind.DEEP_STRIKE:
        if is_ingress_window:
            raise GameLifecycleError("Deep Strike Stratagem request lacks ingress commitment.")
        return

    result, reserve, _ = commitment
    expected_context = committed_deep_strike_context(
        state=state, unit_instance_id=reserve.unit_instance_id, result_id=result.result_id
    )
    if context != expected_context:
        raise GameLifecycleError("Deep Strike Stratagem request is bound to a different ingress.")
    if stratagem_window_declined_for_context(
        decisions=lifecycle.decision_controller, context=expected_context
    ):
        raise GameLifecycleError("Deep Strike Stratagem window is closed.")
    bundle = lifecycle._require_runtime_content_bundle()
    options = stratagem_use_options_from_index(
        state=state,
        index=StratagemCatalogIndex.from_records(
            ingress_commitment_records(
                state=state,
                index=bundle.stratagem_indexes_by_player_id[expected_context.player_id],
            )
        ),
        context=expected_context,
        stratagem_cost_modifier_registry=bundle.stratagem_cost_modifier_registry,
    )
    expected_request = create_stratagem_use_decision_request(
        state=state,
        context=expected_context,
        options=(*options, stratagem_decline_option()),
        request_id=request.request_id,
    )
    if not options or request != expected_request:
        raise GameLifecycleError("Deep Strike Stratagem request options disagree with authority.")


def validate_loaded_stratagem_request(lifecycle: GameLifecycle, request: DecisionRequest) -> None:
    _validate_committed_deep_strike_request(lifecycle, request)
    if is_phase_move_start_stratagem_request(request, phase=BattlePhase.FIGHT):
        from warhammer40k_core.engine.phases.fight import consolidation_start_context

        state = lifecycle._require_state()
        validate_move_start_options(
            state=state,
            decisions=lifecycle.decision_controller,
            request=request,
            handler=lifecycle._fight_phase_handler,
            context=consolidation_start_context(state),
            label="Consolidation",
        )
    if is_phase_move_start_stratagem_request(request):
        validate_charge_move_start_stratagem(
            state=lifecycle._require_state(),
            decisions=lifecycle.decision_controller,
            request=request,
            handler=lifecycle._charge_phase_handler,
        )
    bundle = lifecycle._require_runtime_content_bundle()
    if is_radius_window(request):
        from warhammer40k_core.engine.timing_windows import TimingTriggerKind

        if request.actor_id is None:
            raise GameLifecycleError("Command radius window lacks an actor.")
        radii = {
            value
            for row in bundle.stratagem_indexes_by_player_id[request.actor_id].records_for(
                TimingTriggerKind.DURING_PHASE
            )
            if isinstance(effect := row.definition.effect_payload, dict)
            and type(value := effect.get(RADIUS)) is int
        }
        if len(radii) != 1:
            raise GameLifecycleError("Command radius window lacks a loaded radius.")
        validate_radius_window(
            lifecycle._require_state(),
            request,
            lifecycle.decision_controller.event_log.records,
            lifecycle.decision_controller.records,
            next(iter(radii)),
        )
    if is_attack_allocation_stratagem_request(request):
        if request.actor_id is None:
            raise GameLifecycleError("Attack allocation requires its defending player.")
        validate_attack_allocation_stratagem_request(
            state=lifecycle._require_state(),
            decisions=lifecycle.decision_controller,
            request=request,
            index=bundle.stratagem_indexes_by_player_id[request.actor_id],
            costs=bundle.stratagem_cost_modifier_registry,
        )
    batch = validate_pending_timing_stratagem_request(
        decisions=lifecycle.decision_controller,
        request=request,
        stratagem_indexes_by_player_id=bundle.stratagem_indexes_by_player_id,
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
    if request is None:
        return
    if is_mortal_wound_stratagem_request(request):
        validate_mortal_wound_stratagem_request(
            state=lifecycle._require_state(),
            decisions=lifecycle.decision_controller,
            request=request,
        )
    if (
        is_phase_move_start_stratagem_request(request)
        or is_phase_move_start_stratagem_request(request, phase=BattlePhase.FIGHT)
        or is_radius_window(request)
        or is_attack_allocation_stratagem_request(request)
        or is_mortal_wound_stratagem_request(request)
        or (isinstance(request.payload, dict) and SURGE_PARTICIPANT_KEY in request.payload)
    ):
        validate_loaded_stratagem_request(lifecycle, request)
    else:
        _validate_committed_deep_strike_request(lifecycle, request)
