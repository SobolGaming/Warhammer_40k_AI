from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.model_destruction_cause_authority import (
    ModelDestructionCauseKind,
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.model_destruction_primary_events import (
    record_primary_destruction_occurrences,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rule_trigger_state import (
    RuleTrigger,
    RuleTriggerHistory,
    RuleTriggerKind,
    complete_rule_trigger,
    observe_rule_trigger,
    release_rule_trigger,
    rule_trigger_history,
)
from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
from warhammer40k_core.engine.sequencing import SequencingConflictContext
from warhammer40k_core.engine.timing_batch_runtime import timing_batches_for_context
from warhammer40k_core.engine.timing_rule_candidates import (
    TimingRuleCandidate,
    resolve_timing_rule_candidates,
)
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    UnitDestroyedContext,
    UnitDestroyedHookRegistry,
    model_destroyed_events_for_lifecycle_phase,
    physical_component_destruction_completion_events_for_phase,
    unit_destruction_completion_events_for_phase,
)
from warhammer40k_core.engine.unit_destruction_sequencing import (
    model_destruction_timing_context,
    unit_destruction_timing_context,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_completion_hooks import (
        AttackSequenceCompletedContext,
    )


OCCURRENCE_RECORDED_EVENT = "model_destruction_occurrence_recorded"


def observe_model_destruction(
    *, state: GameState, decisions: DecisionController, event: EventRecord
) -> RuleTrigger:
    consumed_model_destruction_cause_authority_for_event(state=state, event=event)
    phase = state.current_battle_phase
    active = state.effective_active_player_id()
    if phase is None or active is None or state.active_player_id is None:
        raise GameLifecycleError("Model destruction requires its current phase and players.")
    if not decisions.event_log.records or decisions.event_log.records[-1] != event:
        raise GameLifecycleError("Model destruction must be observed at its source event.")
    return observe_rule_trigger(
        decisions=decisions,
        kind=RuleTriggerKind.MODEL_DESTRUCTION,
        context={
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "phase": phase.value,
            "turn_player_id": state.active_player_id,
            "active_player_id": active,
            "trigger_event_id": event.event_id,
        },
    )


def destruction_source_event(
    *, state: GameState, decisions: DecisionController, trigger: RuleTrigger
) -> EventRecord:
    if trigger.kind is not RuleTriggerKind.MODEL_DESTRUCTION or not isinstance(
        trigger.context, dict
    ):
        raise GameLifecycleError("Destruction requires a typed model-destruction trigger.")
    context = trigger.context
    if set(context) != {
        "game_id",
        "battle_round",
        "phase",
        "turn_player_id",
        "active_player_id",
        "trigger_event_id",
    }:
        raise GameLifecycleError("Model destruction trigger schema drift.")
    events = tuple(
        event
        for event in decisions.event_log.records
        if event.event_id == context["trigger_event_id"]
    )
    if len(events) != 1 or not isinstance(events[0].payload, dict):
        raise GameLifecycleError("Model destruction requires its unique source event.")
    event = events[0]
    payload = cast(dict[str, JsonValue], event.payload)
    consumed_model_destruction_cause_authority_for_event(state=state, event=event)
    if (
        context["game_id"] != state.game_id
        or payload.get("game_id") != context["game_id"]
        or payload.get("battle_round") != context["battle_round"]
        or payload.get("active_player_id") != context["turn_player_id"]
        or context["active_player_id"] not in state.player_ids
        or context["phase"] not in tuple(phase.value for phase in BattlePhase)
    ):
        raise GameLifecycleError("Model destruction trigger source identity drift.")
    source_index = decisions.event_log.records.index(event)
    following = decisions.event_log.records[source_index + 1 : source_index + 2]
    if (
        len(following) != 1
        or following[0].event_type != "rule_trigger_observed"
        or following[0].payload != trigger.to_payload()
    ):
        raise GameLifecycleError("Model destruction trigger lost its exact observation boundary.")
    return event


def _destroyed_unit_context(
    *, state: GameState, decisions: DecisionController, trigger: RuleTrigger, event: EventRecord
) -> UnitDestroyedContext | None:
    if not isinstance(trigger.context, dict):
        raise GameLifecycleError("Model destruction context must be an object.")
    phase = BattlePhase(cast(str, trigger.context["phase"]))
    if (
        phase is not state.current_battle_phase
        or trigger.context["battle_round"] != state.battle_round
    ):
        raise GameLifecycleError("Unresolved model destruction escaped its source phase.")
    completions = tuple(
        payload
        for event_id, payload in unit_destruction_completion_events_for_phase(
            state=state, event_log=decisions.event_log, completed_phase=phase
        )
        if event_id == event.event_id
    )
    if not completions:
        return None
    if len(completions) != 1:
        raise GameLifecycleError("Model destruction has ambiguous logical completion.")
    payload = completions[0]
    unit_id = payload["target_unit_instance_id"]
    destroyer = payload["destroying_player_id"]
    if type(unit_id) is not str or type(destroyer) is not str:
        raise GameLifecycleError("Unit destruction requires typed unit and player identities.")
    owners = {
        view.owner_player_id
        for view in rules_unit_views_from_armies(armies=tuple(state.army_definitions))
        if view.unit_instance_id == unit_id
    } | {
        record.player_id
        for record in state.starting_attached_unit_records
        if record.attached_unit_instance_id == unit_id
    }
    if len(owners) != 1:
        raise GameLifecycleError("Destroyed logical unit requires exactly one owner.")
    owner = next(iter(owners))
    return UnitDestroyedContext(
        state=state,
        decisions=decisions,
        completed_phase=phase,
        model_destroyed_event_id=event.event_id,
        model_destroyed_payload=payload,
        destroying_player_id=destroyer,
        destroyed_unit_instance_id=unit_id,
        destroyed_player_id=owner,
        allows_self_destruction=destroyer == owner,
        sequencing_active_player_id=cast(str, state.effective_active_player_id()),
    )


def record_model_destruction_occurrences(
    *, state: GameState, decisions: DecisionController, registry: UnitDestroyedHookRegistry
) -> RuleTriggerHistory | None:
    """Return the validated history only when no occurrence handlers ran."""
    history = rule_trigger_history(decisions)
    unchanged: RuleTriggerHistory | None = history
    recorded = recorded_model_destruction_occurrences(decisions)
    for trigger in history.observed:
        if trigger.kind is not RuleTriggerKind.MODEL_DESTRUCTION or trigger.trigger_id in recorded:
            continue
        event = destruction_source_event(state=state, decisions=decisions, trigger=trigger)
        context = _destroyed_unit_context(
            state=state, decisions=decisions, trigger=trigger, event=event
        )
        phase = state.current_battle_phase
        if phase is None:
            raise GameLifecycleError("Model destruction occurrence requires its source phase.")
        record_primary_destruction_occurrences(
            state=state,
            decisions=decisions,
            model_destroyed_events=tuple(
                item
                for item in model_destroyed_events_for_lifecycle_phase(
                    state=state, event_log=decisions.event_log, completed_phase=phase
                )
                if item[1] == event.event_id
            ),
            physical_component_completion_events=tuple(
                item
                for item in physical_component_destruction_completion_events_for_phase(
                    state=state, event_log=decisions.event_log, completed_phase=phase
                )
                if item[0] == event.event_id
            ),
            completion_events=tuple(
                item
                for item in unit_destruction_completion_events_for_phase(
                    state=state, event_log=decisions.event_log, completed_phase=phase
                )
                if item[0] == event.event_id
            ),
        )
        unchanged = None
        registry.record_model_occurrence(
            ModelDestroyedContext(
                state=state,
                decisions=decisions,
                phase=phase,
                event=event,
            )
        )
        if context is not None:
            registry.record_occurrence(context)
        decisions.event_log.append(OCCURRENCE_RECORDED_EVENT, {"trigger_id": trigger.trigger_id})
    return unchanged


def model_destruction_sequencing_authority(
    *, state: GameState, decisions: DecisionController, trigger: RuleTrigger
) -> tuple[ModelDestroyedContext, UnitDestroyedContext | None, SequencingConflictContext]:
    event = destruction_source_event(state=state, decisions=decisions, trigger=trigger)
    unit = _destroyed_unit_context(state=state, decisions=decisions, trigger=trigger, event=event)
    phase = state.current_battle_phase
    if phase is None:
        raise GameLifecycleError("Model destruction requires its source phase.")
    model = ModelDestroyedContext(
        state=state,
        decisions=decisions,
        phase=phase,
        event=event,
    )
    timing = (
        model_destruction_timing_context(model)
        if unit is None
        else unit_destruction_timing_context(unit)
    )
    return model, unit, timing


def _attack_sequence_for_casualty(state: GameState, event: EventRecord) -> str | None:
    cause = consumed_model_destruction_cause_authority_for_event(state=state, event=event)
    if cause.cause_kind is not ModelDestructionCauseKind.ATTACK_DAMAGE:
        return None
    # The attack producer also owns collateral deaths from its nested Deadly Demise.
    sequence_id = cause.producer_context.get("sequence_id")
    if type(sequence_id) is not str:
        raise GameLifecycleError("Attack destruction cause lost its sequence identity.")
    return sequence_id


def model_destroyed_during_attacks(context: ModelDestroyedContext) -> bool:
    sequence_id = _attack_sequence_for_casualty(context.state, context.event)
    if sequence_id is None:
        return False
    for event in context.decisions.event_log.records:
        if event == context.event:
            return True
        if (
            event.event_type == "attack_sequence_completed"
            and isinstance(event.payload, dict)
            and event.payload.get("sequence_id") == sequence_id
        ):
            return False
    raise GameLifecycleError("Model destruction is absent from the attack history.")


def attack_sequence_casualties(
    context: AttackSequenceCompletedContext,
) -> tuple[ModelDestroyedContext, ...]:
    if context.completed_model_instance_ids is not None:
        return ()
    phase = context.state.current_battle_phase
    if phase is None:
        raise GameLifecycleError("Attack casualties require the current phase.")
    sequence_id = context.attack_sequence.sequence_id
    consumed = {
        event.event_id: event
        for cause in context.state.model_destruction_cause_authorities
        if cause.cause_kind is ModelDestructionCauseKind.ATTACK_DAMAGE
        and cause.producer_context.get("sequence_id") == sequence_id
        and (event := cause.model_destroyed_event) is not None
    }
    if not consumed:
        return ()
    casualties: list[ModelDestroyedContext] = []
    for event in context.decisions.event_log.records:
        if event.event_id == context.attack_sequence_completed_event_id:
            return tuple(casualties)
        if consumed.get(event.event_id) == event:
            casualties.append(
                ModelDestroyedContext(
                    state=context.state, decisions=context.decisions, phase=phase, event=event
                )
            )
    raise GameLifecycleError("Attack casualties require their exact completion boundary.")


def destruction_candidates(
    registry: UnitDestroyedHookRegistry,
    model: ModelDestroyedContext,
    unit: UnitDestroyedContext | None,
) -> tuple[TimingRuleCandidate, ...]:
    unit_candidates = () if unit is None else registry.candidates_for(unit)
    return (*unit_candidates, *registry.model_candidates_for(model))


def resolve_model_destruction_trigger(
    *,
    state: GameState,
    decisions: DecisionController,
    trigger: RuleTrigger,
    registry: UnitDestroyedHookRegistry,
) -> LifecycleStatus | None:
    if not release_rule_trigger(decisions=decisions, trigger=trigger):
        from warhammer40k_core.engine.rule_trigger_state import unreleased_rule_trigger_status

        return unreleased_rule_trigger_status(
            decisions=decisions, trigger=trigger, stage=state.stage
        )
    model, unit, timing = model_destruction_sequencing_authority(
        state=state, decisions=decisions, trigger=trigger
    )
    outcome = resolve_timing_rule_candidates(
        decisions=decisions,
        context=timing,
        discover=partial(destruction_candidates, registry, model, unit),
        next_request_id=state.next_decision_request_id,
    )
    if isinstance(outcome, DecisionRequest):
        decisions.request_decision(outcome)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage,
            decision_request=outcome,
            payload={
                "phase_body_status": (
                    "model_destroyed_rule_pending"
                    if unit is None
                    else "unit_destroyed_rule_pending"
                )
            },
        )
    if outcome is None:
        complete_rule_trigger(decisions=decisions, trigger=trigger)
        return None

    from warhammer40k_core.engine.phase import LifecycleStatusKind

    if outcome.status_kind is LifecycleStatusKind.ADVANCED:
        batches = timing_batches_for_context(decisions, timing)
        if batches and batches[-1].current_batch_complete:
            complete_rule_trigger(decisions=decisions, trigger=trigger)
    return outcome


def advance_model_destruction_triggers(
    *, state: GameState, decisions: DecisionController, registry: UnitDestroyedHookRegistry
) -> LifecycleStatus | None:
    history = record_model_destruction_occurrences(
        state=state, decisions=decisions, registry=registry
    )
    if decisions.queue.pending_requests:
        return None
    while ready := (history if history is not None else rule_trigger_history(decisions)).ready():
        history = None
        if ready[0].kind is not RuleTriggerKind.MODEL_DESTRUCTION:
            return None
        status = resolve_model_destruction_trigger(
            state=state,
            decisions=decisions,
            trigger=ready[0],
            registry=registry,
        )
        if status is not None:
            return status
    return None


def recorded_model_destruction_occurrences(decisions: DecisionController) -> tuple[str, ...]:
    observed: set[str] = set()
    recorded: list[str] = []
    for event in decisions.event_log.records:
        if event.event_type == "rule_trigger_observed":
            if not isinstance(event.payload, dict):
                raise GameLifecycleError("Trigger observation must have an object payload.")
            if event.payload.get("kind") == RuleTriggerKind.MODEL_DESTRUCTION.value:
                identifier = event.payload.get("trigger_id")
                if type(identifier) is not str:
                    raise GameLifecycleError("Model occurrence lacks trigger identity.")
                observed.add(identifier)
        elif event.event_type == OCCURRENCE_RECORDED_EVENT:
            if not isinstance(event.payload, dict) or set(event.payload) != {"trigger_id"}:
                raise GameLifecycleError("Model occurrence record schema drift.")
            identifier = event.payload["trigger_id"]
            if type(identifier) is not str or identifier not in observed or identifier in recorded:
                raise GameLifecycleError("Model occurrence record requires a unique prior trigger.")
            recorded.append(identifier)
    return tuple(recorded)


def validate_model_destruction_observations(
    *, state: GameState, decisions: DecisionController
) -> RuleTriggerHistory:
    history = rule_trigger_history(decisions)
    triggers = tuple(
        trigger for trigger in history.observed if trigger.kind is RuleTriggerKind.MODEL_DESTRUCTION
    )
    observed_events = tuple(
        destruction_source_event(state=state, decisions=decisions, trigger=trigger).event_id
        for trigger in triggers
    )
    actual_events = tuple(
        event.event_id
        for event in decisions.event_log.records
        if event.event_type == "model_destroyed"
    )
    if observed_events != actual_events:
        raise GameLifecycleError(
            "Model destruction source events require exact trigger observations."
        )
    recorded_model_destruction_occurrences(decisions)
    return history
