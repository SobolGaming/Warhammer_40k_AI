from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_completion_sequencing import attack_completion_timing_context
from warhammer40k_core.engine.attack_completion_triggers import attack_context_for_trigger
from warhammer40k_core.engine.cult_ambush import SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_dispatch import DecisionDispatchHandler
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.model_destruction_triggers import (
    attack_sequence_casualties,
    destruction_candidates,
    model_destruction_sequencing_authority,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rule_trigger_state import RuleTriggerKind, rule_trigger_history
from warhammer40k_core.engine.timing_batch_runtime import timing_batches_for_context
from warhammer40k_core.engine.timing_request_candidates import selected_timing_request_is_current
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.tracked_targets import SELECT_TRACKED_TARGET_DECISION_TYPE
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    ModelDestroyedResultHandler,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle


SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE = "select_model_destroyed_rule_option"


def _destruction_request_authority(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    runtime_bundle_provider: Callable[[], RuntimeContentBundle],
    check_template: bool = True,
) -> tuple[ModelDestroyedContext, ModelDestroyedResultHandler] | None:
    payload = request.payload
    stratagem_context = payload.get("stratagem_context") if isinstance(payload, dict) else None
    stratagem_trigger = (
        stratagem_context.get("trigger_kind") if isinstance(stratagem_context, dict) else None
    )
    destruction_stratagem = request.decision_type == "use_stratagem" and stratagem_trigger in (
        TimingTriggerKind.AFTER_UNIT_DESTROYED.value,
        TimingTriggerKind.AFTER_MODEL_DESTROYED.value,
    )
    if not destruction_stratagem and request.decision_type not in (
        SELECT_CULT_AMBUSH_RESURGENCE_DECISION_TYPE,
        SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
        SELECT_TRACKED_TARGET_DECISION_TYPE,
    ):
        return None
    history = rule_trigger_history(decisions)
    if request.decision_type == SELECT_TRACKED_TARGET_DECISION_TYPE:
        payload = request.payload
        selected_death_batch = any(
            batch.selected_participant_id is not None
            and batch.context.timing_window.descriptor.trigger_kind
            is TimingTriggerKind.AFTER_UNIT_DESTROYED
            for batch in history.batches
        )
        if not selected_death_batch and (
            not isinstance(payload, dict)
            or (
                payload.get("replacement") is not True
                and "destroyed_trigger_event_id" not in payload
            )
        ):
            return None
    allows_attack_completion = (
        request.decision_type == SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE
        or stratagem_trigger == TimingTriggerKind.AFTER_MODEL_DESTROYED.value
    )
    triggers = tuple(
        trigger
        for trigger in history.ready()
        if trigger.trigger_id in history.released
        and (
            trigger.kind is RuleTriggerKind.MODEL_DESTRUCTION
            or (allows_attack_completion and trigger.kind is RuleTriggerKind.ATTACK_COMPLETION)
        )
    )
    if len(triggers) != 1:
        raise GameLifecycleError("Destruction choice requires one released source occurrence.")
    (trigger,) = triggers
    bundle = runtime_bundle_provider()
    registry = bundle.unit_destroyed_hook_registry
    if trigger.kind is RuleTriggerKind.ATTACK_COMPLETION:
        attack = attack_context_for_trigger(
            state=state,
            decisions=decisions,
            trigger=trigger,
            runtime_modifiers=bundle.runtime_modifier_registry,
        )
        binding = (
            stratagem_context.get("trigger_payload")
            if destruction_stratagem and isinstance(stratagem_context, dict)
            else payload
        )
        event_id = binding.get("model_destroyed_event_id") if isinstance(binding, dict) else None
        model = next(
            (
                item
                for item in attack_sequence_casualties(attack)
                if item.event.event_id == event_id
            ),
            None,
        )
        if model is None:
            raise GameLifecycleError("Destruction choice lost its attack sequence casualty.")
        timing = attack_completion_timing_context(attack)
        candidates = (
            registry.model_candidates_for(model, after_attack_sequence=True)
            if check_template
            else ()
        )
    else:
        model, unit, timing = model_destruction_sequencing_authority(
            state=state, decisions=decisions, trigger=trigger
        )
        candidates = destruction_candidates(registry, model, unit) if check_template else ()
    if check_template and not selected_timing_request_is_current(
        decisions=decisions, context=timing, request=request, candidates=candidates
    ):
        raise GameLifecycleError("Destruction choice source template drift.")
    if request.decision_type != SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE:
        return None
    batches = timing_batches_for_context(decisions, timing)
    if not batches or batches[-1].selected_participant_id is None:
        raise GameLifecycleError("Model-destruction choice lacks its selected timing participant.")
    batch = batches[-1]
    participant = next(
        item for item in batch.participants if item.participant_id == batch.selected_participant_id
    )
    handlers = tuple(
        binding.model_result_handler
        for binding in registry.all_bindings()
        if binding.source_id == participant.source_rule_id
        and binding.model_result_handler is not None
    )
    if len(handlers) != 1:
        raise GameLifecycleError(
            "Model-destruction choice requires one bound native result handler."
        )
    return model, handlers[0]


def validate_destruction_request_authority(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    runtime_bundle_provider: Callable[[], RuntimeContentBundle],
) -> None:
    _destruction_request_authority(
        state=state,
        decisions=decisions,
        request=request,
        runtime_bundle_provider=runtime_bundle_provider,
    )


def model_destroyed_rule_dispatch_handler(
    *,
    state_provider: Callable[[], GameState],
    decisions: DecisionController,
    runtime_bundle_provider: Callable[[], RuntimeContentBundle],
    advance: Callable[[], LifecycleStatus],
) -> DecisionDispatchHandler:
    def validate(request: DecisionRequest, result: DecisionResult) -> LifecycleStatus | None:
        try:
            result.validate_for_request(request)
        except DecisionError as error:
            return LifecycleStatus.invalid(
                stage=state_provider().stage,
                message=str(error),
                payload={"invalid_reason": "invalid_model_destroyed_rule_option"},
            )
        return None

    def apply(record: DecisionRecord, _result: DecisionResult) -> LifecycleStatus:
        authority = _destruction_request_authority(
            state=state_provider(),
            decisions=decisions,
            request=record.request,
            runtime_bundle_provider=runtime_bundle_provider,
            check_template=False,
        )
        if authority is None:
            raise GameLifecycleError("Accepted model-destruction choice lost its authority.")
        context, handler = authority
        handler(context, record)
        return advance()

    return DecisionDispatchHandler(
        decision_type=SELECT_MODEL_DESTROYED_RULE_OPTION_DECISION_TYPE,
        pre_validator=validate,
        applier=apply,
    )


def invalid_destruction_request_status(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    runtime_bundle_provider: Callable[[], RuntimeContentBundle],
) -> LifecycleStatus | None:
    try:
        validate_destruction_request_authority(
            state=state,
            decisions=decisions,
            request=request,
            runtime_bundle_provider=runtime_bundle_provider,
        )
    except GameLifecycleError as error:
        return LifecycleStatus.invalid(
            stage=state.stage,
            message=str(error),
            payload={"invalid_reason": "unit_destruction_source_authority_drift"},
        )
    return None
