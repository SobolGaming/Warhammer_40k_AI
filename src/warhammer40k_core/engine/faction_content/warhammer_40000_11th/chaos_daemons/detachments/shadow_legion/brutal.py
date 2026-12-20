"""Brutal Example pays for Overwatch with a selected living Bodyguard."""

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_views_for_state
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
    StratagemCostChoiceHookBinding,
    StratagemCostChoiceRequestContext,
    StratagemCostChoiceResultContext,
    source_result_payload_for_cost_choice,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierBinding,
    StratagemCostModifierContext,
)
from warhammer40k_core.engine.stratagems import (
    CORE_FIRE_OVERWATCH_HANDLER_ID,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemUseRecord,
)

from .stock_allies import StockAbility

_RULE = StockAbility("traitor-enforcer", "brutal-example")
_ID = _RULE.ability
_DECLINE = "decline_discount"


def modifier() -> StratagemCostModifierBinding:
    return StratagemCostModifierBinding(
        _ID, _RULE.source, _cost, repeat_target=_repeat, after_use=_pay
    )


def choice() -> StratagemCostChoiceHookBinding:
    return StratagemCostChoiceHookBinding(_ID, _RULE.source, _request, _accept)


def _bearer(state: GameState, view: RulesUnitView) -> str | None:
    if not view.is_attached_rules_unit or not view.bodyguard_model_ids(view.alive_models()):
        return None
    component = next(
        (
            c.unit
            for c in view.rules_present_components
            if c.role == "leader" and c.unit.datasheet_id == _RULE.sheet
        ),
        None,
    )
    if (
        component is None
        or _RULE.component(state, view.owner_player_id, view.unit_instance_id)
        != component.unit_instance_id
    ):
        return None
    active = active_ability_model_ids_for_unit(state=state, unit=component)
    return next(
        (
            m.model_instance_id
            for m in component.own_models
            if m.is_alive
            and m.model_profile_id == _RULE.sheet + ":traitor-enforcer"
            and m.model_instance_id in active
        ),
        None,
    )


def _eligible(
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target: StratagemTargetBinding | None,
) -> RulesUnitView | None:
    if (
        definition.handler_id != CORE_FIRE_OVERWATCH_HANDLER_ID
        or context.phase is not BattlePhase.MOVEMENT
        or context.player_id == context.active_player_id
    ):
        return None
    used = {
        use.target_binding.target_unit_instance_id
        for use in state.stratagem_use_records_for_player(context.player_id)
        if use.battle_round == context.battle_round
        and use.active_player_id == context.active_player_id
        and use.phase is context.phase
    }
    return next(
        (
            view
            for view in rules_unit_views_for_state(state=state)
            if view.owner_player_id == context.player_id
            and (target is None or target.target_unit_instance_id == view.unit_instance_id)
            and view.unit_instance_id not in used
            and _bearer(state, view) is not None
        ),
        None,
    )


def _repeat(
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target: StratagemTargetBinding | None,
) -> bool:
    # The core permission to target a unit only once still applies.
    return _eligible(state, definition, context, target) is not None


def _answer(decisions: DecisionController | None, rid: str | None) -> DecisionResult | None:
    if decisions is None or rid is None:
        return None
    return next(
        (
            record.result
            for record in reversed(decisions.records)
            if record.request.decision_type == SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE
            and isinstance(record.request.payload, dict)
            and record.request.payload.get("hook_id") == _ID
            and record.request.payload.get("source_decision_result_id") == rid
        ),
        None,
    )


def _cost(context: StratagemCostModifierContext) -> ModifierTerm | None:
    if context.target_binding is None or not _eligible(
        context.state, context.definition, context.eligibility_context, context.target_binding
    ):
        return None
    if not context.preview_optional_discounts:
        answer = _answer(context.decisions, context.source_decision_result_id)
        if answer is None or answer.selected_option_id == _DECLINE:
            return None
    return ModifierTerm(ModifierOperation.SET, 0)


def _request(context: StratagemCostChoiceRequestContext) -> DecisionRequest | None:
    view = _eligible(
        context.state, context.definition, context.eligibility_context, context.target_binding
    )
    if view is None or _answer(context.decisions, context.source_result.result_id) is not None:
        return None
    options = [
        DecisionOption(
            "destroy:" + model,
            "Brutal Example (0CP): destroy " + model,
            {"bodyguard_model_id": model},
        )
        for model in view.bodyguard_model_ids(view.alive_models())
    ]
    # After another unit fired, the ordinary paid use is no longer legal.
    repeat = any(
        use.handler_id == CORE_FIRE_OVERWATCH_HANDLER_ID
        and use.battle_round == context.state.battle_round
        and use.active_player_id == context.state.active_player_id
        for use in context.state.stratagem_use_records_for_player(view.owner_player_id)
    )
    if not repeat and (
        context.discount_decline_is_affordable is None or context.discount_decline_is_affordable()
    ):
        options.append(
            DecisionOption(
                _DECLINE, "Decline Brutal Example and pay normally", {"bodyguard_model_id": None}
            )
        )
    return DecisionRequest(
        request_id=context.state.next_decision_request_id(),
        decision_type=SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
        actor_id=view.owner_player_id,
        payload={
            "hook_id": _ID,
            "source_rule_id": _RULE.source,
            "stratagem_id": context.definition.stratagem_id,
            "target_unit_instance_id": view.unit_instance_id,
            "source_decision_request_id": context.source_request.request_id,
            "source_decision_result_id": context.source_result.result_id,
            "source_decision_result": source_result_payload_for_cost_choice(context.source_result),
        },
        options=tuple(options),
    )


def _accept(context: StratagemCostChoiceResultContext) -> bool:
    payload = context.request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != _ID:
        return False
    view = _eligible(
        context.state, context.definition, context.eligibility_context, context.target_binding
    )
    if view is None or view.owner_player_id != context.result.actor_id:
        raise GameLifecycleError("Brutal Example requires the attached Enforcer.")
    context.result.validate_for_request(context.request)
    if context.result.selected_option_id != _DECLINE and context.result.selected_option_id not in {
        "destroy:" + m for m in view.bodyguard_model_ids(view.alive_models())
    }:
        raise GameLifecycleError("Brutal Example requires a living Bodyguard.")
    return True


def _pay(state: GameState, decisions: DecisionController, use: StratagemUseRecord) -> None:
    answer = _answer(decisions, use.result_id)
    if answer is None or not isinstance(answer.payload, dict):
        raise GameLifecycleError("Missing Brutal Example payment.")
    chosen = answer.payload["bodyguard_model_id"]
    view = next(
        v
        for v in rules_unit_views_for_state(state=state)
        if v.unit_instance_id == use.target_binding.target_unit_instance_id
    )
    bearer = _bearer(state, view)
    if (
        bearer is None
        or not isinstance(chosen, str)
        or chosen not in view.bodyguard_model_ids(view.alive_models())
    ):
        raise GameLifecycleError("Brutal Example target is no longer present.")
    if use.active_player_id is None:
        raise GameLifecycleError("Brutal Example needs a Movement turn.")
    # Destruction consumes this liability. Do not record one on an ordinary use.
    liability_id = _ID + ":" + answer.result_id
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=liability_id,
            source_rule_id=_RULE.source,
            owner_player_id=view.owner_player_id,
            target_unit_instance_ids=(view.unit_instance_id,),
            started_battle_round=use.battle_round,
            started_phase=BattlePhase.MOVEMENT,
            expiration=EffectExpiration.end_phase(
                battle_round=use.battle_round,
                phase=BattlePhase.MOVEMENT,
                player_id=use.active_player_id,
            ),
            effect_payload={
                "effect_kind": _ID,
                "model_instance_id": chosen,
                "source_decision_result_id": answer.result_id,
                "stratagem_use_id": use.use_id,
            },
        )
    )
    destroyed = destroy_model_with_rule_reactions(
        state=state,
        decisions=decisions,
        model_instance_id=chosen,
        rules_unit_instance_id=view.unit_instance_id,
        destroying_player_id=view.owner_player_id,
        source_rule_id=_RULE.source,
        source_effect_ids=(liability_id,),
        source_phase=BattlePhase.MOVEMENT,
        source_step=_ID,
        source_result_id=answer.result_id,
        completion_event_type="shadow_legion_brutal_example_resolved",
        completion_event_payload={
            "model_instance_id": chosen,
            "enforcer_model_instance_id": bearer,
            "stratagem_use_id": use.use_id,
            "ability_id": _ID,
        },
        source_rules_unit_instance_id=view.unit_instance_id,
        source_model_instance_id=bearer,
    )
    if destroyed.status is not None:
        raise GameLifecycleError(
            "Brutal Example destruction requires a continuation before Overwatch."
        )
