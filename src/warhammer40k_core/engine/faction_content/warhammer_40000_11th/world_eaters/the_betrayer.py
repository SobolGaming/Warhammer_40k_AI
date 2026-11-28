"""Resolve the September source's mandatory Leadership test through Core rules."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import partial
from typing import cast

from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.modified_dice import ModifiedRollResult, UnmodifiedRollResult
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.boundary_sequencing import boundary_context
from warhammer40k_core.engine.catalog_selected_target_test_modifiers import (
    LEADERSHIP_TEST_ROLL_TYPE,
    selected_target_test_roll_modifiers,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.nonattack_modifier_evaluation import evaluate_leadership_modifiers
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import (
    scenario_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_units import rules_unit_views_for_state
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import (
    SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
    TurnEndHookBinding,
    TurnEndRequestContext,
    TurnEndResultContext,
)
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

HOOK_ID = "world-eaters:the-betrayer"
TEST_EVENT = "world_eaters_the_betrayer_leadership_tested"
LOSS_EVENT = "world_eaters_the_betrayer_bodyguard_destroyed"


@dataclass(frozen=True, slots=True)
class _Liability:
    unit_id: str
    player_id: str
    leader_model_id: str
    bodyguard_model_ids: tuple[str, ...]


def _has_rule(unit: UnitInstance) -> bool:
    return any(
        item.ability_id == source.THE_BETRAYER_ABILITY_ID
        and item.source_id == source.THE_BETRAYER_SOURCE_ID
        and item.support is CatalogAbilitySupport.DESCRIPTOR_ONLY
        for item in unit.datasheet_abilities
    )


def bindings(
    armies: tuple[ArmyDefinition, ...],
    ability_indexes: Mapping[str, AbilityCatalogIndex],
) -> tuple[TurnEndHookBinding, ...]:
    if not any(_has_rule(unit) for army in armies for unit in army.units):
        return ()
    return (
        TurnEndHookBinding(
            hook_id=HOOK_ID,
            source_id=source.THE_BETRAYER_SOURCE_ID,
            candidate_handler=partial(_candidates, ability_indexes),
            result_handler=_apply,
            trigger_kind=TimingTriggerKind.END_PHASE,
        ),
    )


def _liabilities(state: GameState) -> tuple[_Liability, ...]:
    board = state.battlefield_state
    active = state.active_player_id
    if active is None or board is None or state.current_battle_phase is not BattlePhase.CHARGE:
        return ()
    placed = set(board.placed_model_ids())
    liabilities: list[_Liability] = []
    for view in rules_unit_views_for_state(state=state):
        if view.owner_player_id != active or not view.is_attached_rules_unit:
            continue
        leaders = tuple(
            model.model_instance_id
            for component in view.living_components
            if component.role == "leader" and _has_rule(component.unit)
            for model in component.unit.alive_own_models()
            if model.model_instance_id in placed
        )
        if not leaders:
            continue
        guards = tuple(
            sorted(
                model.model_instance_id
                for component in view.living_components
                if component.role == "bodyguard"
                for model in component.unit.alive_own_models()
                if model.model_instance_id in placed
            )
        )
        if not guards or scenario_physically_engaged_enemy_rules_unit_ids(
            scenario=battlefield_scenario_for_state(state=state),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            unit_instance_id=view.unit_instance_id,
        ):
            continue
        liabilities.extend(
            _Liability(view.unit_instance_id, active, leader, guards) for leader in leaders
        )
    return tuple(liabilities)


def _effect_id(state: GameState, liability: _Liability) -> str:
    return f"{HOOK_ID}:round-{state.battle_round}:{liability.leader_model_id}"


def _request_template(state: GameState, liability: _Liability) -> DecisionRequest:
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.CHARGE.value,
        "active_player_id": liability.player_id,
        "player_id": liability.player_id,
        "hook_id": HOOK_ID,
        "source_rule_id": source.THE_BETRAYER_SOURCE_ID,
        "source_model_instance_id": liability.leader_model_id,
        "rules_unit_instance_id": liability.unit_id,
        "effect_id": _effect_id(state, liability),
    }
    return DecisionRequest(
        request_id="timing-request-template",
        decision_type=SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
        actor_id=liability.player_id,
        payload=payload,
        options=tuple(
            DecisionOption(
                option_id=f"destroy-model:{model_id}",
                label=f"Destroy Bodyguard {model_id}",
                payload={**payload, "selected_model_instance_id": model_id},
            )
            for model_id in liability.bodyguard_model_ids
        ),
    )


def _candidates(
    ability_indexes: Mapping[str, AbilityCatalogIndex], context: TurnEndRequestContext
) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    candidates: list[TimingRuleCandidate] = []
    window_id = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window.window_id
    effect_ids = {item.effect_id for item in state.persisting_effects}
    tested_ids = {
        cast(str, event.payload["effect_id"])
        for event in context.decisions.event_log.records
        if event.event_type == TEST_EVENT
        and isinstance(event.payload, dict)
        and isinstance(event.payload.get("effect_id"), str)
    }
    for liability in _liabilities(state):
        effect_id = _effect_id(state, liability)
        has_pending_loss = effect_id in effect_ids
        if effect_id in tested_ids and not has_pending_loss:
            continue
        template = _request_template(state, liability) if has_pending_loss else None
        candidates.append(
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=f"{window_id}:{effect_id}",
                    player_id=liability.player_id,
                    source_rule_id=source.THE_BETRAYER_SOURCE_ID,
                    requirement=SequencingRequirement.MANDATORY,
                    payload={"source_model_instance_id": liability.leader_model_id},
                ),
                activate=partial(
                    _activate, context, ability_indexes[liability.player_id], liability, template
                ),
                request_template=template,
            )
        )
    return tuple(candidates)


def _activate(
    context: TurnEndRequestContext,
    ability_index: AbilityCatalogIndex,
    liability: _Liability,
    template: DecisionRequest | None,
) -> DecisionRequest | LifecycleStatus | None:
    state = context.state
    if template is not None:
        return replace(template, request_id=state.next_decision_request_id())
    effect_id = _effect_id(state, liability)
    evaluation = evaluate_leadership_modifiers(
        state=state,
        decisions=context.decisions,
        unit_instance_id=liability.unit_id,
        occurrence_id=effect_id,
        ability_index=ability_index,
        runtime_modifier_registry=context.runtime_modifier_registry,
        roll_modifiers=selected_target_test_roll_modifiers(
            state=state,
            unit_instance_id=liability.unit_id,
            roll_type=LEADERSHIP_TEST_ROLL_TYPE,
        ),
        source_context={
            "continuation": "phase",
            "source_rule_id": source.THE_BETRAYER_SOURCE_ID,
            "source_model_instance_id": liability.leader_model_id,
        },
    )
    if evaluation.pending_status is not None:
        return evaluation.pending_status
    roll = DiceRollManager(state.private_rng_seed, event_log=context.decisions.event_log).roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=source.THE_BETRAYER_LEADERSHIP_DICE, sides=6),
            reason=f"The Betrayer Leadership test for {liability.unit_id}",
            roll_type="world_eaters.the_betrayer_leadership",
            actor_id=liability.player_id,
        )
    )
    modified = ModifiedRollResult.from_unmodified(
        UnmodifiedRollResult.from_state(roll), modifiers=evaluation.roll_modifiers
    )
    target = evaluation.leadership_target
    passed = modified.final_value >= target
    request = _request_template(state, liability)
    data = cast(dict[str, JsonValue], request.payload)
    context.decisions.event_log.append(
        TEST_EVENT,
        {
            **data,
            "target": target,
            "roll": cast(JsonValue, modified.to_payload()),
            "passed": passed,
        },
    )
    if passed:
        return None
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=effect_id,
            source_rule_id=source.THE_BETRAYER_SOURCE_ID,
            owner_player_id=liability.player_id,
            target_unit_instance_ids=(liability.unit_id,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhaseKind.CHARGE,
            expiration=EffectExpiration.end_phase(
                battle_round=state.battle_round,
                phase=BattlePhaseKind.CHARGE,
                player_id=liability.player_id,
            ),
            effect_payload={"effect_kind": HOOK_ID},
        )
    )
    return replace(request, request_id=state.next_decision_request_id())


def _apply(context: TurnEndResultContext) -> bool:
    data = context.request.payload
    if not isinstance(data, dict) or data.get("hook_id") != HOOK_ID:
        return False
    state = context.state
    liability = next(
        (
            item
            for item in _liabilities(state)
            if item.leader_model_id == data["source_model_instance_id"]
        ),
        None,
    )
    if (
        liability is None
        or replace(_request_template(state, liability), request_id=context.request.request_id)
        != context.request
    ):
        raise GameLifecycleError("The Betrayer requires the original living Bodyguard choices.")
    context.result.validate_for_request(context.request)
    option = context.request.option_by_id(context.result.selected_option_id)
    assert isinstance(option.payload, dict)
    model_id = option.payload["selected_model_instance_id"]
    assert isinstance(model_id, str)
    destroy_model_with_rule_reactions(
        state=state,
        decisions=context.decisions,
        model_instance_id=model_id,
        rules_unit_instance_id=liability.unit_id,
        destroying_player_id=liability.player_id,
        source_rule_id=source.THE_BETRAYER_SOURCE_ID,
        source_effect_ids=(_effect_id(state, liability),),
        source_phase=BattlePhase.CHARGE,
        source_step="charge_phase_end",
        source_result_id=context.result.result_id,
        completion_event_type=LOSS_EVENT,
        completion_event_payload={
            **data,
            "model_instance_id": model_id,
            "request_id": context.request.request_id,
            "result_id": context.result.result_id,
        },
        source_rules_unit_instance_id=liability.unit_id,
        source_model_instance_id=liability.leader_model_id,
    )
    return True
