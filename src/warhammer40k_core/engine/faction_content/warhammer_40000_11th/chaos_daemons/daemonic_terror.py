"""Daemonic Terror uses the shared casualty owner whenever a model can react."""

from typing import cast

from warhammer40k_core.core.dice import D3RollResult, DiceExpression, DiceRollSpec
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battle_shock_hooks import BattleShockCompletedOutcomeAuthorityContext
from warhammer40k_core.engine.battle_shock_outcome_history import outcome_activation_index
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import (
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    COMPLETED,
    EVIDENCE_KEY,
    STARTED,
    first_rule_damage_request,
    progress_from_destruction_start,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
    validate_rule_mortal_wound_progress,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    is_mortal_wound_resolution_request,
    mortal_wound_resolution_progress,
    resolve_mortal_wound_decision,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.rules_units import RulesUnitView

PENDING_EVENT_TYPE = "chaos_daemons_daemonic_terror_mortal_wounds_pending"


def needs_reactions(
    state: GameState, target: RulesUnitView, progress: MortalWoundApplicationProgress
) -> bool:
    """Use the destruction path only when the packet can kill a reaction source."""
    # A pending allocation may already have applied some wounds. Reconstruct
    # the same opening threshold used before the first wound was allocated.
    for model in target.own_models:
        opening_wounds = model.current_wounds + sum(
            hit.wounds_lost
            for hit in progress.applications
            if hit.model_instance_id == model.model_instance_id
        )
        if (
            0 < opening_wounds <= progress.mortal_wounds
            and state.destruction_reaction_sources_for_model(
                model_instance_id=model.model_instance_id
            )
        ):
            return True
    return False


def _source(progress: MortalWoundApplicationProgress) -> dict[str, JsonValue]:
    from .army_rule import DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND

    source_context = progress.source_context
    if not isinstance(source_context, dict):
        raise GameLifecycleError("Daemonic Terror mortal wound source context is invalid.")
    if source_context.get("source_kind") != DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND:
        raise GameLifecycleError("Daemonic Terror mortal wound source kind drifted.")
    return source_context


def apply_daemonic_terror_mortal_wound_decision(
    context: MortalWoundFeelNoPainContinuationContext,
) -> LifecycleStatus | None:
    if type(context) is not MortalWoundFeelNoPainContinuationContext:
        raise GameLifecycleError("Daemonic Terror mortal wound continuation requires context.")
    progress = mortal_wound_resolution_progress(context.request)
    resolver = (
        resolve_rule_mortal_wound_decision
        if EVIDENCE_KEY in _source(progress)
        else resolve_mortal_wound_decision
    )
    routed = resolver(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return resolve_routed(
        state=context.state,
        decisions=context.decisions,
        routed=routed,
        result_id=context.result.result_id,
    )


def complete_terror(ctx: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    return resolve_routed(
        state=ctx.state,
        decisions=ctx.decisions,
        routed=MortalWoundRoutingResult(progress=ctx.progress, application=ctx.application),
        result_id=None,
    )


def resolve_routed(
    *,
    state: GameState,
    decisions: DecisionController,
    routed: MortalWoundRoutingResult,
    result_id: str | None,
) -> LifecycleStatus | None:
    from .army_rule import DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND

    source_context = _source(routed.progress)
    resolution_payload = source_context.get("resolution_payload")
    if not isinstance(resolution_payload, dict):
        raise GameLifecycleError("Daemonic Terror resolution payload is invalid.")
    phase = BattlePhase(cast(str, resolution_payload.get("phase")))
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
        decisions.event_log.append(
            PENDING_EVENT_TYPE,
            validate_json_value(
                {
                    **resolution_payload,
                    "decision_request_id": routed.request.request_id,
                    "remaining_mortal_wounds": routed.progress.remaining_mortal_wounds,
                }
            ),
        )
        return LifecycleStatus.waiting_for_decision(
            stage=GameLifecycleStage.BATTLE,
            decision_request=routed.request,
            payload={
                "phase": phase.value,
                "decision_type": routed.request.decision_type,
                "source_rule_id": routed.progress.source_rule_id,
                "source_kind": DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND,
                "target_unit_instance_id": routed.progress.target_unit_instance_id,
                "remaining_mortal_wounds": routed.progress.remaining_mortal_wounds,
            },
        )
    if routed.application is None:
        raise GameLifecycleError("Daemonic Terror mortal wound routing did not complete.")
    if EVIDENCE_KEY in source_context:
        handoff = decisions.event_log.records[-1]
        if handoff.event_type != COMPLETED or handoff.payload != {
            "application_id": routed.progress.application_id
        }:
            raise GameLifecycleError("Daemonic Terror destruction handoff drifted.")
    applied_payload: dict[str, JsonValue] = {
        **resolution_payload,
        "mortal_wound_application": validate_json_value(routed.application.to_payload()),
    }
    if result_id is not None:
        applied_payload["decision_result_id"] = result_id
    decisions.event_log.append(
        "chaos_daemons_daemonic_terror_mortal_wounds_applied",
        validate_json_value(applied_payload),
    )
    return None


def validate_completed_terror(context: BattleShockCompletedOutcomeAuthorityContext) -> None:
    """Bind the final Terror report to the exact damage and its destruction handoff."""
    from .army_rule import DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND

    events = context.decisions.event_log.records
    packets: dict[str, tuple[int, MortalWoundApplicationProgress]] = {}
    for index, event in enumerate(events):
        if event.event_type == STARTED:
            progress = progress_from_destruction_start(event)
            source = progress.source_context
            if (
                isinstance(source, dict)
                and source.get("source_kind") == DAEMONIC_TERROR_MORTAL_WOUNDS_SOURCE_KIND
            ):
                if progress.application_id in packets:
                    raise GameLifecycleError("Daemonic Terror damage started twice.")
                packets[progress.application_id] = (index, progress)
        elif event.event_type == COMPLETED and isinstance(event.payload, dict):
            key = event.payload.get("application_id")
            if type(key) is str and key in packets:
                _validate_handoff(context, index, *packets.pop(key))


def _validate_handoff(
    context: BattleShockCompletedOutcomeAuthorityContext,
    index: int,
    start: int,
    progress: MortalWoundApplicationProgress,
) -> None:
    events = context.decisions.event_log.records
    evidence = validate_rule_mortal_wound_progress(progress)
    source = _source(progress)
    resolution = source.get("resolution_payload")
    if not isinstance(resolution, dict) or index + 1 >= len(events):
        raise GameLifecycleError("Daemonic Terror lacks completed damage.")
    expected: dict[str, JsonValue] = {
        **resolution,
        "mortal_wound_application": validate_json_value(progress.to_application().to_payload()),
    }
    result_id = resolution.get("battle_shock_result_id")
    matches = tuple(
        i
        for i, ev in enumerate(events)
        if ev.event_type == "chaos_daemons_daemonic_terror_mortal_wounds_applied"
        and isinstance(ev.payload, dict)
        and ev.payload.get("battle_shock_result_id") == result_id
        and ev.payload.get("target_unit_instance_id") == progress.target_unit_instance_id
        and ev.payload.get("player_id") == evidence.destroying_player_id
    )
    if (
        matches != (index + 1,)
        or resolution.get("player_id") != evidence.destroying_player_id
        or resolution.get("source_rule_id") != progress.source_rule_id
        or progress.application_id
        != f"{result_id}:daemonic-terror:{progress.target_unit_instance_id}"
    ):
        raise GameLifecycleError("Daemonic Terror completed damage authority drifted.")
    result_payload = source.get("battle_shock_result")
    if not isinstance(result_payload, dict):
        raise GameLifecycleError("Daemonic Terror lacks its recorded Battle-shock result.")
    result = BattleShockResult.from_payload(cast(BattleShockResultPayload, result_payload))
    resolved_index, _ = resolved_test(events, start, result)
    rolled = damage_roll(
        events,
        resolved_index,
        start,
        result,
        progress.source_rule_id,
        evidence.destroying_player_id,
    )
    if (
        result.passed
        or result.result_id != result_id
        or result.request.unit_instance_id != progress.target_unit_instance_id
        or rolled.value != progress.mortal_wounds
        or canonical_json(rolled.to_payload()) != canonical_json(resolution.get("d3_result"))
    ):
        raise GameLifecycleError("Daemonic Terror completed roll authority drifted.")
    report = events[index + 1].payload
    if any(ev.event_type == "decision_requested" for ev in events[start + 1 : index]):
        marker_index, request_id = first_rule_damage_request(events[:index], progress)
        validate_marker(
            events, marker_index, request_id, resolution, progress.remaining_mortal_wounds
        )
    else:
        answers = tuple(
            record.result.result_id
            for record in context.decisions.records
            if is_mortal_wound_resolution_request(record.request)
            and mortal_wound_resolution_progress(record.request).application_id
            == progress.application_id
        )
        if answers:
            expected["decision_result_id"] = answers[-1]
    if canonical_json(report) != canonical_json(expected):
        raise GameLifecycleError("Daemonic Terror completed damage authority drifted.")


def resolved_test(
    events: tuple[EventRecord, ...], request_event_index: int, result: BattleShockResult
) -> tuple[int, EventRecord]:
    resolved_matches = tuple(
        (index, event)
        for index, event in enumerate(events[:request_event_index])
        if event.event_type == "battle_shock_test_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("battle_shock_result") == result.to_payload()
    )
    if len(resolved_matches) != 1:
        raise GameLifecycleError("Daemonic Terror Battle-shock result authority drifted.")
    return resolved_matches[0]


def damage_roll(
    events: tuple[EventRecord, ...],
    resolved_index: int,
    request_event_index: int,
    result: BattleShockResult,
    source_rule_id: str,
    daemon_player_id: str,
) -> D3RollResult:
    activation_index = outcome_activation_index(
        events=events,
        result_id=result.result_id,
        source_rule_id=source_rule_id,
        owner_player_id=daemon_player_id,
        resolved_index=resolved_index,
        boundary_index=request_event_index,
    )
    spec = DiceRollSpec(
        expression=DiceExpression(quantity=1, sides=6),
        reason="Daemonic Terror mortal wounds",
        roll_type="chaos_daemons.daemonic_terror_mortal_wounds_d3",
        actor_id=result.request.unit_instance_id,
    )
    from warhammer40k_core.engine.dice_roll_history import recorded_rng_d6

    exact: list[int] = []
    for index in range(activation_index + 1, request_event_index):
        event = events[index]
        if event.event_type != "dice_rolled":
            continue
        if not isinstance(event.payload, dict):
            raise GameLifecycleError("Daemonic Terror physical roll must be an object.")
        if event.payload.get("spec") == spec.to_payload():
            exact.append(index)
    if len(exact) != 1:
        raise GameLifecycleError("Daemonic Terror D3 authority drifted.")
    return D3RollResult.from_source_d6_result(
        recorded_rng_d6(
            events=events, source_index=exact[0], source_spec=spec, label="Daemonic Terror"
        )
    )


def validate_marker(
    events: tuple[EventRecord, ...],
    marker_index: int,
    marker_request_id: str,
    resolution_payload: dict[str, JsonValue],
    remaining: int,
) -> None:
    expected_marker = validate_json_value(
        {
            **resolution_payload,
            "decision_request_id": marker_request_id,
            "remaining_mortal_wounds": remaining,
        }
    )
    markers = tuple(
        (index, event)
        for index, event in enumerate(events)
        if event.event_type == PENDING_EVENT_TYPE
        and isinstance(event.payload, dict)
        and event.payload.get("decision_request_id") == marker_request_id
    )
    if (
        len(markers) != 1
        or markers[0][0] <= marker_index
        or any(
            e.event_type == "decision_recorded" for e in events[marker_index + 1 : markers[0][0]]
        )
        or canonical_json(markers[0][1].payload) != canonical_json(expected_marker)
    ):
        raise GameLifecycleError("Daemonic Terror pending marker authority drifted.")
