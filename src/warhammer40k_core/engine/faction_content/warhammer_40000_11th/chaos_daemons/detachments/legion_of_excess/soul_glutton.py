"""A surviving bearer can heal at Fight phase end after destroying an enemy model."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.decision import DiceRollManager
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.fight_phase_end_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_END_OPTION_DECISION_TYPE,
    FightPhaseEndHookBinding,
    FightPhaseEndRequestContext,
    FightPhaseEndResultContext,
)
from warhammer40k_core.engine.healing import HealingEffect, resolve_healing_until_blocked
from warhammer40k_core.engine.healing_geometry import healing_opposing_player_id
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_owner_player_id, rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.SOUL_GLUTTON_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:fight-end"
_EVENT = "soul_glutton_fight_end_resolved"
_USE = "soul-glutton:use"
_DECLINE = "soul-glutton:decline"


def fight_end_binding() -> FightPhaseEndHookBinding:
    return FightPhaseEndHookBinding(
        hook_id=_HOOK_ID,
        source_id=_SOURCE_ID,
        candidate_handler=_candidates,
        result_handler=_apply,
    )


def _candidates(context: FightPhaseEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        timing_candidate_for_request(
            template=request,
            participant_id=request.request_id,
            source_rule_id=_SOURCE_ID,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=context.state.next_decision_request_id,
        )
        for request in _eligible_requests(context)
    )


def _eligible_requests(context: FightPhaseEndRequestContext) -> tuple[DecisionRequest, ...]:
    state = context.state
    battlefield = state.battlefield_state
    if state.active_player_id is None or battlefield is None:
        return ()
    common: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "active_player_id": state.active_player_id,
        "phase": BattlePhase.FIGHT.value,
        "source_rule_id": _SOURCE_ID,
        "hook_id": _HOOK_ID,
    }
    scope = ("game_id", "battle_round", "active_player_id", "phase")
    prior = tuple(
        event
        for event in context.decisions.event_log.records
        if event.event_type in {"model_destroyed", _EVENT}
        and isinstance(event_payload := event.payload, dict)
        and all(event_payload.get(field) == common[field] for field in scope)
    )
    requests: list[DecisionRequest] = []
    for army in state.army_definitions:
        if source.LEGION_OF_EXCESS not in army.detachment_selection.detachment_ids:
            continue
        for assignment in army.enhancement_assignments:
            if assignment.enhancement_id != source.SOUL_GLUTTON_ENHANCEMENT_ID:
                continue
            bearer = enhancement_bearer_model(army, assignment=assignment)
            unit = enhancement_bearer_unit(army, assignment=assignment)
            if (
                not bearer.is_alive
                or bearer.model_instance_id not in battlefield.placed_model_ids()
                or not {"MONSTER", "SLAANESH"}.issubset(bearer.keywords)
                or source.LEGIONES_DAEMONICA not in bearer.faction_keywords
            ):
                continue
            if any(
                event.event_type == _EVENT
                and isinstance(event.payload, dict)
                and event.payload.get("source_model_instance_id") == bearer.model_instance_id
                for event in prior
            ):
                continue
            destroyed = tuple(
                event.event_id
                for event in prior
                if event.event_type == "model_destroyed"
                and isinstance(payload := event.payload, dict)
                and payload.get("attacking_model_instance_id") == bearer.model_instance_id
                and payload.get("destroying_player_id") == army.player_id
                and isinstance(provenance := payload.get("destruction_provenance"), dict)
                and provenance.get("destruction_source_kind") == DestructionSourceKind.ATTACK.value
                and isinstance(target := payload.get("target_unit_instance_id"), str)
                and rules_unit_owner_player_id(state=state, unit_instance_id=target)
                != army.player_id
            )
            if not destroyed:
                continue
            payload = {
                **common,
                "player_id": army.player_id,
                "source_unit_instance_id": unit.unit_instance_id,
                "source_model_instance_id": bearer.model_instance_id,
                "destroyed_model_event_ids": list(destroyed),
            }
            requests.append(
                DecisionRequest(
                    request_id=f"{_HOOK_ID}:{bearer.model_instance_id}",
                    decision_type=SELECT_FACTION_RULE_FIGHT_PHASE_END_OPTION_DECISION_TYPE,
                    actor_id=army.player_id,
                    payload=validate_json_value(payload),
                    options=(
                        DecisionOption(
                            option_id=_DECLINE,
                            label="Do not use Soul Glutton",
                            payload=validate_json_value({**payload, "use_ability": False}),
                        ),
                        DecisionOption(
                            option_id=_USE,
                            label="Use Soul Glutton",
                            payload=validate_json_value({**payload, "use_ability": True}),
                        ),
                    ),
                )
            )
    return tuple(requests)


def _apply(context: FightPhaseEndResultContext) -> bool:
    request = context.request
    if not isinstance(request.payload, dict) or request.payload.get("hook_id") != _HOOK_ID:
        return False
    selection = context.result.payload
    expected = _eligible_requests(
        FightPhaseEndRequestContext(state=context.state, decisions=context.decisions)
    )
    if (
        not isinstance(selection, dict)
        or not isinstance(model_id := selection.get("source_model_instance_id"), str)
        or not isinstance(unit_id := selection.get("source_unit_instance_id"), str)
        or not any(
            replace(template, request_id=request.request_id) == request for template in expected
        )
    ):
        raise GameLifecycleError(
            "Soul Glutton lost its bearer or Fight phase destruction evidence."
        )
    wounds_restored = 0
    die: JsonValue = None
    if context.result.selected_option_id == _USE:
        state = context.state
        unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        result = DiceRollManager(
            state.private_rng_seed, event_log=context.decisions.event_log
        ).roll_d3(reason="Soul Glutton", roll_type="soul_glutton_healing", actor_id=model_id)
        die = validate_json_value(result.to_payload())
        effect = HealingEffect(
            effect_id=f"{context.result.result_id}:soul-glutton",
            target_unit_instance_id=unit.unit_instance_id,
            amount=result.value,
            opposing_player_id=healing_opposing_player_id(
                state=state, player_id=unit.owner_player_id
            ),
            source_rule_id=_SOURCE_ID,
            source_context={"healing_model_instance_id": model_id},
        )
        updated, pending = resolve_healing_until_blocked(
            state=state,
            decisions=context.decisions,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            effect=effect,
        )
        if pending is not None:
            raise GameLifecycleError("Soul Glutton must heal its bearer directly.")
        wounds_restored = sum(
            (step.final_wounds_remaining or 0) - (step.starting_wounds_remaining or 0)
            for step in updated.resolved_steps
        )
    context.decisions.event_log.append(
        _EVENT,
        {
            **selection,
            "request_id": context.request.request_id,
            "result_id": context.result.result_id,
            "d3_result": die,
            "wounds_restored": wounds_restored,
        },
    )
    return True
