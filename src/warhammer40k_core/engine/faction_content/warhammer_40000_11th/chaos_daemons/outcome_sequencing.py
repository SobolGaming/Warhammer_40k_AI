# pyright: reportPrivateUsage=false
from __future__ import annotations

from functools import partial
from typing import cast

from warhammer40k_core.core.dice import D3RollResult
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockCompletedOutcomeAuthorityContext,
    BattleShockCompletedOutcomeAuthorityValidator,
    BattleShockOutcomeContext,
)
from warhammer40k_core.engine.battle_shock_outcome_history import outcome_activation_index
from warhammer40k_core.engine.battle_shock_outcome_sequencing import (
    outcome_candidate,
    outcome_recorded,
)
from warhammer40k_core.engine.decision_request import DecisionRequest, DecisionRequestPayload
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.healing import (
    SELECT_HEALING_MODEL_DECISION_TYPE,
    HealingEffect,
    HealingStepKind,
    healing_effect_from_request,
)
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate

from . import army_rule as rules


def candidates(
    context: BattleShockOutcomeContext,
    *,
    hook_id: str,
    source_rule_id: str,
    battleline_revival_enabled: bool,
) -> tuple[TimingRuleCandidate, ...]:
    target = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.result.request.unit_instance_id
    )
    found: list[TimingRuleCandidate] = []
    for army in rules._chaos_daemons_armies(context.state):
        if army.player_id == context.result.request.player_id:
            if not rules._daemonic_manifestation_outcome_applies(
                context=context,
                daemon_player_id=army.player_id,
                target_rules_unit=target,
            ):
                continue
            # Either healing route can pause for a choice. Rediscovery after
            # that choice must not roll a second D3 for the same test.
            effect_ids = (
                f"{hook_id}:daemonic-manifestation:{context.result.result_id}",
                f"{hook_id}:daemonic-manifestation-battleline:{context.result.result_id}",
            )
            if any(
                event.event_type == "healing_resolved"
                and isinstance(event.payload, dict)
                and isinstance(event.payload.get("effect"), dict)
                and cast(dict[str, JsonValue], event.payload["effect"]).get("effect_id")
                in effect_ids
                for event in context.decisions.event_log.records
            ):
                continue
            activate = partial(
                rules._resolve_daemonic_manifestation,
                context=context,
                daemon_player_id=army.player_id,
                target_rules_unit=target,
                hook_id=hook_id,
                source_rule_id=source_rule_id,
                battleline_revival_enabled=battleline_revival_enabled,
            )
        else:
            if not rules._daemonic_terror_outcome_applies(
                context=context,
                daemon_army=army,
                target_rules_unit=target,
            ) or outcome_recorded(
                context,
                event_types=("chaos_daemons_daemonic_terror_mortal_wounds_applied",),
                owner_player_id=army.player_id,
                source_rule_id=source_rule_id,
            ):
                continue
            activate = partial(
                rules._resolve_daemonic_terror,
                context=context,
                daemon_army=army,
                target_rules_unit=target,
                source_rule_id=source_rule_id,
            )
        found.append(
            outcome_candidate(
                context,
                source_rule_id=source_rule_id,
                owner_player_id=army.player_id,
                occurrence_id=hook_id,
                activate=activate,
            )
        )
    return tuple(found)


def completed_for(
    hook_id: str, source_rule_id: str
) -> BattleShockCompletedOutcomeAuthorityValidator:
    return partial(_validate_completed, hook_id=hook_id, source_rule_id=source_rule_id)


def _validate_completed(
    context: BattleShockCompletedOutcomeAuthorityContext, *, hook_id: str, source_rule_id: str
) -> None:
    from . import daemonic_terror

    daemonic_terror.validate_completed_terror(context)
    events = context.decisions.event_log.records
    # The report follows the first healing request or an automatic completion.
    # Answering the request later completes the effect without a second report.
    reported: set[str] = set()
    expected: set[int] = set()
    completions: set[int] = set()
    for index, event in enumerate(events):
        if event.event_type in {
            "chaos_daemons_daemonic_manifestation_healing_resolved",
            "chaos_daemons_daemonic_manifestation_revival_pending",
        }:
            if index not in expected:
                raise GameLifecycleError(
                    "Daemonic Manifestation report lacks its healing occurrence."
                )
            continue
        if index in completions:
            continue
        effect = _model_effect(event, hook_id)
        if effect is None:
            continue
        source = effect.get("source_context")
        result_id = source.get("battle_shock_result_id") if isinstance(source, dict) else None
        if not isinstance(result_id, str) or result_id in reported:
            raise GameLifecycleError("Daemonic Manifestation healing occurrence drifted.")
        reported.add(result_id)
        expected.add(index + 1)
        completion = _validate_report(context, index, effect, result_id, hook_id, source_rule_id)
        if completion is not None:
            completions.add(completion)


def _model_effect(event: EventRecord, hook_id: str) -> dict[str, JsonValue] | None:
    data = event.payload
    if not isinstance(data, dict):
        return None
    if (
        event.event_type == "decision_requested"
        and data.get("decision_type") == SELECT_HEALING_MODEL_DECISION_TYPE
    ):
        payload = data.get("payload")
        effect = payload.get("effect") if isinstance(payload, dict) else None
    elif event.event_type == "healing_resolved":
        effect = data.get("effect")
    else:
        return None
    if not isinstance(effect, dict):
        return None
    if (
        event.event_type == "decision_requested"
        and effect.get("resolved_steps") == []
        and isinstance(effect.get("effect_id"), str)
        and cast(str, effect["effect_id"]).startswith(
            hook_id + ":daemonic-manifestation-battleline:"
        )
    ):
        return effect
    source = effect.get("source_context")
    identifier = effect.get("effect_id")
    if not (
        (isinstance(source, dict) and source.get("effect_kind") == "daemonic_manifestation")
        or (
            isinstance(identifier, str)
            and identifier.startswith(hook_id + ":daemonic-manifestation:")
        )
    ):
        return None
    return effect


def _validate_report(
    context: BattleShockCompletedOutcomeAuthorityContext,
    index: int,
    effect: dict[str, JsonValue],
    result_id: str,
    hook_id: str,
    source_rule_id: str,
) -> int | None:
    from . import battle_shock_outcome_authority as authority
    from . import manifestation_healing as healing

    events = context.decisions.event_log.records
    matches = [
        (i, e.payload)
        for i, e in enumerate(events[:index])
        if e.event_type == "battle_shock_test_resolved"
        and isinstance(e.payload, dict)
        and isinstance(e.payload.get("battle_shock_result"), dict)
        and cast(dict[str, JsonValue], e.payload["battle_shock_result"]).get("result_id")
        == result_id
    ]
    if len(matches) != 1 or index + 1 >= len(events):
        raise GameLifecycleError("Daemonic Manifestation lacks its test or report.")
    resolved, payload = matches[0]
    result = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, payload["battle_shock_result"])
    )
    phase = payload.get("phase")
    report = events[index + 1]
    if not result.passed or not isinstance(phase, str):
        raise GameLifecycleError("Daemonic Manifestation lacks a passing test or its report.")
    request = result.request
    activation = outcome_activation_index(
        events=events,
        result_id=result_id,
        source_rule_id=source_rule_id,
        owner_player_id=request.player_id,
        resolved_index=resolved,
        boundary_index=index,
    )
    roll = authority._exact_manifestation_d3(
        events=events,
        resolved_index=activation,
        request_event_index=index,
        unit_instance_id=request.unit_instance_id,
    )
    if effect.get("effect_id") == f"{hook_id}:daemonic-manifestation-battleline:{result_id}":
        _validate_revival(context, index, result, roll, phase, hook_id, source_rule_id)
        return None
    if report.event_type != "chaos_daemons_daemonic_manifestation_healing_resolved":
        raise GameLifecycleError("Daemonic Manifestation lacks a healing report.")
    expected = healing.model_effect(
        state=context.state,
        result_id=result_id,
        daemon_player_id=request.player_id,
        target_id=request.unit_instance_id,
        hook_id=hook_id,
        source_rule_id=source_rule_id,
        d3_result=roll,
    )
    if events[index].event_type == "healing_resolved":
        for step in events[index - roll.value : index]:
            if step.event_type != "healing_step_resolved":
                raise GameLifecycleError("Daemonic Manifestation lacks an automatic healing step.")
            expected = expected.with_step(
                authority._healing_step_from_event(event=step, effect=expected)
            )
    data = healing.healing_report(
        game_id=request.game_id,
        battle_round=request.battle_round,
        phase=phase,
        result_id=result_id,
        d3_result=roll,
        effect=expected,
    )
    if canonical_json(effect) != canonical_json(expected.to_payload()) or canonical_json(
        report.payload
    ) != canonical_json(data):
        raise GameLifecycleError("Daemonic Manifestation healing report authority drifted.")

    if events[index].event_type == "decision_requested":
        return _selected_completion(context, index, expected)
    _check_completion(events[index], expected)
    return None


def _check_completion(event: EventRecord, effect: HealingEffect) -> None:
    if event.event_type != "healing_resolved" or canonical_json(event.payload) != canonical_json(
        {"effect": effect.to_payload(), "completed": True}
    ):
        raise GameLifecycleError("Daemonic Manifestation healing completion drifted.")


def _selected_completion(
    context: BattleShockCompletedOutcomeAuthorityContext, index: int, effect: HealingEffect
) -> int | None:
    from . import battle_shock_outcome_authority as authority

    events = context.decisions.event_log.records
    issued = events[index].payload
    if not isinstance(issued, dict) or not isinstance(issued.get("request_id"), str):
        raise GameLifecycleError("Daemonic Manifestation healing request missing.")
    request_id = cast(str, issued["request_id"])
    steps = [
        i
        for i, event in enumerate(events)
        if event.event_type == "healing_step_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("effect_id") == effect.effect_id
    ]
    if any(r.request_id == request_id for r in context.decisions.queue.pending_requests):
        if steps or any(r.request.request_id == request_id for r in context.decisions.records):
            raise GameLifecycleError("Daemonic Manifestation pending heal was already applied.")
        return None
    if len(steps) != effect.amount or steps[0] <= index + 1 or steps[-1] + 1 >= len(events):
        raise GameLifecycleError("Daemonic Manifestation lacks its chosen healing steps.")
    first = authority._healing_step_from_event(event=events[steps[0]], effect=effect)
    if (
        first.request_id != request_id
        or first.result_id is None
        or first.step_kind is not HealingStepKind.HEAL_WOUND
    ):
        raise GameLifecycleError("Daemonic Manifestation healing choice drifted.")
    record = validate_mutation_decision_closure(
        event_records=events,
        decision_records=context.decisions.records,
        mutation_index=steps[0],
        request_id=request_id,
        result_id=first.result_id,
    )
    selected = record.request.option_by_id(record.result.selected_option_id).payload
    if (
        record.request.actor_id != effect.selection_actor_player_id
        or not isinstance(selected, dict)
        or selected.get("model_instance_id") != first.model_instance_id
        or selected.get("selection_kind") != first.step_kind.value
        or canonical_json(selected) != canonical_json(record.result.payload)
    ):
        raise GameLifecycleError("Daemonic Manifestation healing recipient drifted.")
    effect = effect.with_step(first)
    for i in steps[1:]:
        step = authority._healing_step_from_event(event=events[i], effect=effect)
        if step.request_id is not None or step.result_id is not None:
            raise GameLifecycleError("Daemonic Manifestation healing repeated its choice.")
        effect = effect.with_step(step)
    completion = steps[-1] + 1
    _check_completion(events[completion], effect)
    return completion


def _validate_revival(
    context: BattleShockCompletedOutcomeAuthorityContext,
    index: int,
    result: BattleShockResult,
    roll: D3RollResult,
    phase: str,
    hook_id: str,
    source_rule_id: str,
) -> None:
    """Keep the original inventory after returns, casualties or detachment."""
    from . import battle_shock_outcome_authority as authority
    from . import manifestation_healing as healing

    events = context.decisions.event_log.records
    request = result.request
    issued = DecisionRequest.from_payload(cast(DecisionRequestPayload, events[index].payload))
    effect = healing_effect_from_request(request=issued)
    source = effect.source_context
    if not isinstance(source, dict):
        raise GameLifecycleError("Daemonic Manifestation lacks revival source.")
    destroyed = source.get("eligible_revival_model_ids")
    if (
        not isinstance(destroyed, list)
        or not destroyed
        or not all(isinstance(mid, str) for mid in destroyed)
        or effect.source_rule_id != source_rule_id
        or source.get("hook_id") != hook_id
        or source.get("effect_kind") != "daemonic_manifestation_battleline_revival"
        or source.get("player_id") != request.player_id
        or source.get("unit_instance_id") != request.unit_instance_id
        or canonical_json(source.get("d3_result")) != canonical_json(roll.to_payload())
        or effect.amount != roll.value
        or effect.target_unit_instance_id != request.unit_instance_id
        or issued.actor_id != request.player_id
        or effect.selection_actor_player_id != request.player_id
    ):
        raise GameLifecycleError("Daemonic Manifestation revival owner drifted.")
    expected = healing.revival_report(
        game_id=request.game_id,
        battle_round=request.battle_round,
        phase=phase,
        result_id=result.result_id,
        d3_result=roll,
        effect=effect,
        destroyed_ids=tuple(cast(list[str], destroyed)),
        request_id=issued.request_id,
    )
    marker = events[index + 1]
    if (
        marker.event_type != "chaos_daemons_daemonic_manifestation_revival_pending"
        or canonical_json(marker.payload) != canonical_json(expected)
    ):
        raise GameLifecycleError("Daemonic Manifestation pending evidence drifted.")
    # Placement can emit objective-control events, so join by effect, not adjacency.
    complete = False
    for event in events[index + 2 :]:
        data = event.payload
        if not isinstance(data, dict):
            continue
        if (
            event.event_type == "healing_step_resolved"
            and data.get("effect_id") == effect.effect_id
        ):
            effect = effect.with_step(
                authority._healing_step_from_event(event=event, effect=effect)
            )
        elif event.event_type == "healing_resolved":
            final = data.get("effect")
            if isinstance(final, dict) and final.get("effect_id") == effect.effect_id:
                if complete or not effect.is_complete():
                    raise GameLifecycleError("Daemonic Manifestation revival completion drifted.")
                _check_completion(event, effect)
                complete = True
    if complete:
        return
    for pending in context.decisions.queue.pending_requests:
        if (
            isinstance(pending.payload, dict)
            and canonical_json(pending.payload.get("effect")) == canonical_json(effect.to_payload())
            and not effect.is_complete()
        ):
            return
    raise GameLifecycleError("Daemonic Manifestation lacks revival completion.")
