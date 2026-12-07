"""Cankerblight replaces one owner's Daemonic Terror damage on the failed test."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battle_shock_historical_authority import (
    historical_battle_shock_authority_context,
)
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockCompletedOutcomeAuthorityContext,
    BattleShockHookBinding,
    BattleShockOutcomeContext,
    BattleShockPendingOutcomeAuthority,
    BattleShockPendingOutcomeAuthorityContext,
)
from warhammer40k_core.engine.battle_shock_outcome_sequencing import outcome_candidate
from warhammer40k_core.engine.battle_shock_resolution_authority import (
    parse_battle_shock_resolution_authority,
)
from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
    BattleShockRuleChoice,
    BattleShockRuleChoiceContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.model_destruction_cause_authority import (
    ModelDestructionCauseKind,
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from .enhancement_targeting import Bearer, historical_bearers, live_bearers, within_range

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate

_SOURCE_ID = source.CANKERBLIGHT_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:replacement"
_RANGE = 6.0
_USE = f"{_HOOK_ID}:use"
_DECLINE = f"{_HOOK_ID}:decline"
_RESOLVED = "cankerblight_resolved"


@dataclass(frozen=True, slots=True)
class _Targets:
    bearer: Bearer
    models: tuple[str, ...]


def battle_shock_binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK_ID,
        source_id=_SOURCE_ID,
        outcome_handler=_offer,
        outcome_candidate_handler=_candidates,
        rule_choice=BattleShockRuleChoice(_validate_choice, _apply_choice),
        pending_outcome_authority_validator=_validate_pending_outcome,
        completed_outcome_authority_validator=_validate_completed_outcomes,
    )


def _targets(context: BattleShockOutcomeContext, owner: str) -> _Targets | None:
    outcome = context.result
    if outcome.passed or owner == outcome.request.player_id:
        return None
    target = rules_unit_view_by_id(
        state=context.state, unit_instance_id=outcome.request.unit_instance_id
    )
    if {"MONSTER", "VEHICLE"}.intersection(target.keywords):
        return None
    bearers = live_bearers(context.state, owner, source.CANKERBLIGHT_ENHANCEMENT_ID)
    if not bearers:
        return None
    models = placed_alive_geometry_models_for_rules_unit(
        state=context.state, unit_instance_id=target.unit_instance_id
    )
    eligible = tuple(bearer for bearer in bearers if within_range(bearer, models, _RANGE))
    if not eligible:
        return None
    (bearer,) = eligible
    return _Targets(bearer, tuple(sorted(model.model_id for model in models)))


def _prior_use(decisions: DecisionController, result_id: str, owner: str) -> DecisionRecord | None:
    uses = tuple(
        row
        for row in decisions.records
        if row.request.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        and isinstance(payload := row.request.payload, dict)
        and payload.get(CHOICE_HOOK_ID_FIELD) == _HOOK_ID
        and payload.get("battle_shock_result_id") == result_id
        and payload.get("enhancement_owner_id") == owner
        and payload.get("step") == "use"
    )
    if len(uses) > 1:
        raise GameLifecycleError("Cankerblight has more than one choice for this failed test.")
    return uses[0] if uses else None


def defers_or_replaces_terror(context: BattleShockOutcomeContext, owner: str) -> bool:
    army = context.state.army_definition_for_player(owner)
    if army is None or not any(
        assignment.enhancement_id == source.CANKERBLIGHT_ENHANCEMENT_ID
        for assignment in army.enhancement_assignments
    ):
        return False
    prior = _prior_use(context.decisions, context.result.result_id, owner)
    if prior is not None:
        return prior.result.selected_option_id == _USE
    return _targets(context, owner) is not None


def _resolved_event_index(decisions: DecisionController, result_id: str) -> int:
    found = tuple(
        index
        for index, event in enumerate(decisions.event_log.records)
        if event.event_type == "battle_shock_test_resolved"
        and isinstance(event.payload, dict)
        and isinstance(row := event.payload.get("battle_shock_result"), dict)
        and row.get("result_id") == result_id
    )
    if len(found) != 1:
        raise GameLifecycleError("Cankerblight requires one real resolved Battle-shock test.")
    return found[0]


def _request_for(
    *,
    context: BattleShockOutcomeContext,
    targets: _Targets,
    request_id: str,
) -> DecisionRequest | None:
    state, decisions, result = context.state, context.decisions, context.result
    owner = targets.bearer.player_id
    prior = _prior_use(decisions, result.result_id, owner)
    if prior is not None and prior.result.selected_option_id != _USE:
        return None
    event = decisions.event_log.records[_resolved_event_index(decisions, result.result_id)]
    common: dict[str, JsonValue] = {
        CHOICE_HOOK_ID_FIELD: _HOOK_ID,
        "source_rule_id": _SOURCE_ID,
        "game_id": state.game_id,
        "active_player_id": context.active_player_id,
        "battle_round": result.request.battle_round,
        "phase": context.phase.value,
        "enhancement_owner_id": owner,
        "tested_player_id": result.request.player_id,
        "actor_may_be_non_active": True,
        "target_unit_instance_id": result.request.unit_instance_id,
        "bearer_model_instance_id": targets.bearer.model_id,
        "bearer_unit_instance_id": targets.bearer.unit_id,
        "battle_shock_result_id": result.result_id,
        "battle_shock_resolved_event_id": event.event_id,
        "step": "use" if prior is None else "select-model",
    }
    options: tuple[DecisionOption, ...]
    if prior is None:
        actor = owner
        options = (
            DecisionOption(option_id=_USE, label="Use Cankerblight", payload=common),
            DecisionOption(option_id=_DECLINE, label="Decline Cankerblight", payload=common),
        )
    else:
        actor = result.request.player_id
        common["accepted_use_result_id"] = prior.result.result_id
        options = tuple(
            DecisionOption(
                option_id=f"{_HOOK_ID}:destroy:{model_id}",
                label=f"Select {model_id} to destroy",
                payload={**common, "selected_model_instance_id": model_id},
            )
            for model_id in targets.models
        )
    return DecisionRequest(
        request_id=request_id,
        actor_id=actor,
        decision_type=SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
        payload={**common, "player_id": actor},
        options=options,
    )


def _candidates(context: BattleShockOutcomeContext) -> tuple[TimingRuleCandidate, ...]:
    if context.result.passed:
        return ()
    eligible = tuple(
        targets
        for owner in context.state.player_ids
        if _prior_use(context.decisions, context.result.result_id, owner) is None
        and (targets := _targets(context, owner)) is not None
    )
    return tuple(
        outcome_candidate(
            context,
            source_rule_id=_SOURCE_ID,
            owner_player_id=targets.bearer.player_id,
            occurrence_id=_HOOK_ID,
            activate=partial(_queue, context, targets),
        )
        for targets in eligible
    )


def _offer(context: BattleShockOutcomeContext) -> LifecycleStatus | None:
    candidates = _candidates(context)
    if not candidates:
        return None
    (candidate,) = candidates
    status = candidate.activate()
    if status is not None and not isinstance(status, LifecycleStatus):
        raise GameLifecycleError("Cankerblight activation returned an invalid status.")
    return status


def _queue(context: BattleShockOutcomeContext, targets: _Targets) -> LifecycleStatus:
    request = _request_for(
        context=context, targets=targets, request_id=context.state.next_decision_request_id()
    )
    if request is None:
        raise GameLifecycleError("Cankerblight option lost its source occurrence.")
    context.decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(stage=context.state.stage, decision_request=request)


def _authority(
    context: BattleShockRuleChoiceContext,
) -> tuple[BattleShockOutcomeContext, _Targets, int]:
    payload, state, decisions = context.request.payload, context.state, context.decisions
    if (
        not isinstance(payload, dict)
        or not isinstance(result_id := payload.get("battle_shock_result_id"), str)
        or not isinstance(owner := payload.get("enhancement_owner_id"), str)
    ):
        raise GameLifecycleError("Cankerblight lacks its owner or failed test identity.")
    index = _resolved_event_index(decisions, result_id)
    event = decisions.event_log.records[index]
    row = event.payload
    if (
        not isinstance(row, dict)
        or not isinstance(raw := row.get("battle_shock_result"), dict)
        or not isinstance(active := row.get("active_player_id"), str)
        or not isinstance(phase := row.get("phase"), str)
        or not isinstance(auto_passed := row.get("auto_passed"), bool)
        or row.get("game_id") != state.game_id
        or row.get("battle_round") != state.battle_round
        or active != state.active_player_id
        or state.current_battle_phase is not BattlePhase(phase)
        or payload.get("battle_shock_resolved_event_id") != event.event_id
    ):
        raise GameLifecycleError("Cankerblight failed test occurrence drifted.")
    result = BattleShockResult.from_payload(cast(BattleShockResultPayload, raw))
    outcome = BattleShockOutcomeContext(
        state=state,
        decisions=decisions,
        dice_manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
        result=result,
        active_player_id=active,
        phase=BattlePhase(phase),
        auto_passed=auto_passed,
        phase_start_battle_shocked_unit_ids=(),
    )
    targets = _targets(outcome, owner)
    if targets is None:
        raise GameLifecycleError("Cankerblight is outside range or has no eligible model.")
    return outcome, targets, index


def _validate_choice(context: BattleShockRuleChoiceContext) -> None:
    outcome, targets, _ = _authority(context)
    if (
        _request_for(context=outcome, targets=targets, request_id=context.request.request_id)
        != context.request
    ):
        raise GameLifecycleError("Cankerblight available choices drifted.")
    prior = _prior_use(context.decisions, outcome.result.result_id, targets.bearer.player_id)
    if (
        prior is not None
        and _liability(outcome, targets, prior.result.result_id)
        not in context.state.persisting_effects
    ):
        raise GameLifecycleError("Cankerblight model selection lacks its accepted liability.")


def _validate_pending_outcome(
    context: BattleShockPendingOutcomeAuthorityContext,
) -> BattleShockPendingOutcomeAuthority | None:
    request = context.request
    if (
        request.decision_type != SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        or not isinstance(request.payload, dict)
        or request.payload.get(CHOICE_HOOK_ID_FIELD) != _HOOK_ID
    ):
        return None
    choice = BattleShockRuleChoiceContext(context.state, context.decisions, request)
    _validate_choice(choice)
    outcome, _, index = _authority(choice)
    return BattleShockPendingOutcomeAuthority(outcome.result, index)


def _apply_choice(
    context: BattleShockRuleChoiceContext, result: DecisionResult
) -> LifecycleStatus | None:
    if result.selected_option_id == _DECLINE:
        return None
    outcome, targets, _ = _authority(context)
    if result.selected_option_id == _USE:
        liability = _liability(outcome, targets, result.result_id)
        context.state.record_persisting_effect(liability)
        context.decisions.event_log.append(
            "cankerblight_accepted",
            {"effect": validate_json_value(liability.to_payload())},
        )
        return _queue(outcome, targets)
    selection = result.payload
    if (
        not isinstance(selection, dict)
        or not isinstance(model_id := selection.get("selected_model_instance_id"), str)
        or model_id not in targets.models
        or result.actor_id != outcome.result.request.player_id
    ):
        raise GameLifecycleError("Cankerblight destroyed model choice drifted.")
    destroyed = destroy_model_with_rule_reactions(
        state=context.state,
        decisions=context.decisions,
        model_instance_id=model_id,
        rules_unit_instance_id=outcome.result.request.unit_instance_id,
        destroying_player_id=targets.bearer.player_id,
        source_rule_id=_SOURCE_ID,
        source_effect_ids=(f"{_HOOK_ID}:{outcome.result.result_id}",),
        source_phase=outcome.phase,
        source_step="cankerblight",
        source_result_id=result.result_id,
        source_rules_unit_instance_id=targets.bearer.unit_id,
        source_model_instance_id=targets.bearer.model_id,
        completion_event_type=_RESOLVED,
        completion_event_payload=selection,
    )
    return destroyed.status


def _liability(
    context: BattleShockOutcomeContext, targets: _Targets, source_result_id: str
) -> PersistingEffect:
    result = context.result
    return PersistingEffect(
        effect_id=f"{_HOOK_ID}:{result.result_id}",
        source_rule_id=_SOURCE_ID,
        owner_player_id=targets.bearer.player_id,
        target_unit_instance_ids=(result.request.unit_instance_id,),
        started_battle_round=result.request.battle_round,
        started_phase=context.phase,
        expiration=EffectExpiration.end_phase(
            battle_round=result.request.battle_round,
            phase=context.phase,
            player_id=context.active_player_id,
        ),
        effect_payload={
            "battle_shock_result_id": result.result_id,
            "source_decision_result_id": source_result_id,
            "bearer_model_instance_id": targets.bearer.model_id,
        },
    )


def _validate_completed_outcomes(context: BattleShockCompletedOutcomeAuthorityContext) -> None:
    state, decisions = context.state, context.decisions
    events = decisions.event_log.records
    records = decisions.records
    seen: set[str] = set()
    for index, event in enumerate(events):
        if event.event_type != _RESOLVED:
            continue
        row = event.payload
        if (
            not isinstance(row, dict)
            or not isinstance(result_id := row.get("battle_shock_result_id"), str)
            or not isinstance(owner := row.get("enhancement_owner_id"), str)
            or not isinstance(model_id := row.get("selected_model_instance_id"), str)
            or not isinstance(casualty_id := row.get("model_destroyed_event_id"), str)
            or result_id in seen
        ):
            raise GameLifecycleError("Cankerblight resolution lacks one exact failed-test cause.")
        seen.add(result_id)
        prior = _prior_use(decisions, result_id, owner)
        if prior is None or prior.result.selected_option_id != _USE:
            raise GameLifecycleError("Cankerblight resolution lacks its owner's acceptance.")
        selection = {key: value for key, value in row.items() if key != "model_destroyed_event_id"}
        model_choices = tuple(
            record
            for record in records
            if record.request.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
            and record.result.payload == selection
        )
        casualties = tuple(
            casualty for casualty in events[:index] if casualty.event_id == casualty_id
        )
        if len(model_choices) != 1 or len(casualties) != 1:
            raise GameLifecycleError("Cankerblight resolution lacks model-selection evidence.")
        (selected,) = model_choices
        (casualty,) = casualties
        validate_mutation_decision_closure(
            event_records=events,
            decision_records=records,
            mutation_index=index,
            request_id=prior.request.request_id,
            result_id=prior.result.result_id,
        )
        validate_mutation_decision_closure(
            event_records=events,
            decision_records=records,
            mutation_index=events.index(casualty),
            request_id=selected.request.request_id,
            result_id=selected.result.result_id,
        )
        cause = consumed_model_destruction_cause_authority_for_event(state=state, event=casualty)
        result_index = _resolved_event_index(decisions, result_id)
        resolved_event = events[result_index]
        resolved = resolved_event.payload
        if not isinstance(resolved, dict) or not isinstance(
            raw := resolved.get("battle_shock_result"), dict
        ):
            raise GameLifecycleError("Cankerblight failed result evidence is invalid.")
        result = BattleShockResult.from_payload(cast(BattleShockResultPayload, raw))
        authority = parse_battle_shock_resolution_authority(
            event_records=events,
            decision_records=records,
            resolved_index=result_index,
            resolved_payload=resolved,
            result=result,
        )
        historical = historical_battle_shock_authority_context(
            state=state,
            event_records=events,
            decision_records=records,
            boundary_event_index=result_index,
            request=result.request,
            active_player_id=authority.active_player_id,
            phase=authority.phase,
            phase_start_battle_shocked_unit_ids=authority.phase_start_battle_shocked_unit_ids,
        )
        target = historical.rules_unit(result.request.unit_instance_id)
        geometry = historical.geometry_models(target.unit_instance_id)
        if (
            result.passed
            or owner == result.request.player_id
            or selected.result.actor_id != result.request.player_id
            or selected.result.selected_option_id != f"{_HOOK_ID}:destroy:{model_id}"
            or row.get("accepted_use_result_id") != prior.result.result_id
            or row.get("battle_shock_resolved_event_id") != resolved_event.event_id
            or cause.model_instance_id != model_id
            or cause.rules_unit_instance_id != target.unit_instance_id
            or cause.cause_kind is not ModelDestructionCauseKind.RULE_EFFECT
            or cause.producer_id != selected.result.result_id
            or {"MONSTER", "VEHICLE"}.intersection(target.keywords)
            or model_id not in {model.model_id for model in geometry}
            or not any(
                bearer.model_id == row.get("bearer_model_instance_id")
                and within_range(bearer, geometry, _RANGE)
                for bearer in historical_bearers(
                    historical, owner, source.CANKERBLIGHT_ENHANCEMENT_ID
                )
            )
            or any(
                effect.event_type == "chaos_daemons_daemonic_terror_mortal_wounds_applied"
                and isinstance(effect.payload, dict)
                and effect.payload.get("battle_shock_result_id") == result_id
                and effect.payload.get("player_id") == owner
                for effect in events
            )
        ):
            raise GameLifecycleError("Cankerblight failed-test destruction authority drifted.")
