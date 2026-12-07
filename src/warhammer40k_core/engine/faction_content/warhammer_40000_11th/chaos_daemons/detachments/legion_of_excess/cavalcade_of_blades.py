"""Resolve the completed charge's eligible models against its chosen enemy."""

from dataclasses import replace

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.stratagems_model import (
    CHARGE_COMPLETED_UNIT_TARGET_POLICY_ID,
    ENGAGED_ENEMY_UNIT_CONTEXT_KEY,
    ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.CAVALCADE_OF_BLADES_SOURCE_ID
_SOURCE_KIND = "cavalcade_of_blades"
_HANDLER_ID = f"{_SOURCE_ID}:mortal-wounds"
_EVENT = "cavalcade_of_blades_resolved"


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.LEGION_OF_EXCESS
        and row.definition.stratagem_id == source.CAVALCADE_OF_BLADES_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "CAVALCADE OF BLADES"
        or definition.command_point_cost != 1
        or definition.timing.phase is not BattlePhase.CHARGE
        or definition.timing.trigger_kind is not TimingTriggerKind.AFTER_UNIT_ENDS_CHARGE_MOVE
    ):
        raise GameLifecycleError("Cavalcade of Blades source record drifted.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CHARGE_COMPLETED_UNIT_TARGET_POLICY_ID,
                required_keywords=("SLAANESH",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            handler_id=_HANDLER_ID,
            effect_payload={
                "requires_own_turn": True,
                "effect_selection_kind": ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND,
            },
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply, validator=_validate)


def continuation_binding() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=f"{_SOURCE_ID}:continuation",
        source_id=_SOURCE_ID,
        source_kind=_SOURCE_KIND,
        handler=_resume,
        completion_handler=_complete,
    )


def _targets(
    context: StratagemHandlerContext,
) -> tuple[RulesUnitView, RulesUnitView, tuple[str, ...]]:
    state = context.state
    use = context.use_record
    source_id = use.target_binding.target_unit_instance_id
    choice = use.effect_selection
    trigger = context.eligibility_context.trigger_payload
    if (
        source_id is None
        or not isinstance(trigger, dict)
        or not isinstance(event_id := trigger.get("trigger_event_id"), str)
        or trigger.get("triggering_unit_instance_id") != source_id
        or not isinstance(choice, dict)
        or not isinstance(enemy_id := choice.get(ENGAGED_ENEMY_UNIT_CONTEXT_KEY), str)
        or use.phase is not BattlePhase.CHARGE
        or use.active_player_id != use.player_id
    ):
        raise GameLifecycleError("Cavalcade of Blades requires its Charge and enemy selection.")
    event = next(
        (event for event in context.decisions.event_log.records if event.event_id == event_id), None
    )
    if (
        event is None
        or event.event_type != "charge_move_completed"
        or not isinstance(event.payload, dict)
        or event.payload.get("unit_instance_id") != source_id
        or event.payload.get("game_id") != state.game_id
        or event.payload.get("battle_round") != use.battle_round
        or event.payload.get("active_player_id") != use.player_id
    ):
        raise GameLifecycleError("Cavalcade of Blades Charge occurrence drifted.")
    unit = rules_unit_view_by_id(state=state, unit_instance_id=source_id)
    enemy = rules_unit_view_by_id(state=state, unit_instance_id=enemy_id)
    if (
        unit.owner_player_id != use.player_id
        or enemy.owner_player_id == use.player_id
        or unit.unit_instance_id != source_id
        or enemy.unit_instance_id != enemy_id
        or "SLAANESH" not in unit.keywords
        or source.LEGIONES_DAEMONICA not in unit.faction_keywords
    ):
        raise GameLifecycleError(
            "Cavalcade of Blades requires its charging Slaanesh unit and enemy."
        )
    source_models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=source_id
    )
    enemy_models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=enemy_id
    )
    engaged = tuple(
        model.model_id
        for model in source_models
        if geometry_models_are_physically_engaged(
            first_models=(model,),
            second_models=enemy_models,
            ruleset_descriptor=context.ruleset_descriptor,
        )
    )
    if not engaged:
        raise GameLifecycleError("Cavalcade of Blades requires an enemy within Engagement Range.")
    return unit, enemy, engaged


def _validate(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    try:
        _targets(context)
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(handler_id=_HANDLER_ID, reason=str(exc))
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    unit, enemy, engaged = _targets(context)
    state, decisions, use = context.state, context.decisions, context.use_record
    dice = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    count = 6 if "MONSTER" in unit.keywords else len(engaged)
    roll = dice.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=count, sides=6),
            reason=f"Cavalcade of Blades for {use.use_id}",
            roll_type="stratagem.cavalcade_of_blades",
            actor_id=use.player_id,
        )
    )
    wounds = sum(value >= 4 for value in roll.current_values)
    evidence: dict[str, JsonValue] = {
        "source_kind": _SOURCE_KIND,
        "stratagem_use": validate_json_value(use.to_payload()),
        "enemy_unit_instance_id": enemy.unit_instance_id,
        "engaged_model_instance_ids": list(engaged),
        "roll": validate_json_value(roll.to_payload()),
        "mortal_wounds": wounds,
    }
    if wounds == 0:
        decisions.event_log.append(_EVENT, {**evidence, "application": None})
        return StratagemHandlerExecutionResult.applied(
            handler_id=_HANDLER_ID, replay_payload=evidence
        )
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{use.use_id}:{_SOURCE_KIND}",
        source_rule_id=_SOURCE_ID,
        source_context=evidence,
        target_unit_instance_id=enemy.unit_instance_id,
        defender_player_id=enemy.owner_player_id,
        mortal_wounds=wounds,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=use.player_id,
            source_rules_unit_instance_id=unit.unit_instance_id,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.CHARGE,
            source_step="stratagem_mortal_wounds",
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=dice,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
    elif routed.application is not None:
        _complete(
            MortalWoundApplicationCompletionContext(
                state, decisions, routed.progress, routed.application
            )
        )
    else:
        raise GameLifecycleError("Cavalcade of Blades requires a resolved or pending application.")
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID, replay_payload=evidence)


def _resume(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    state, decisions = context.state, context.decisions
    routed = resolve_rule_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=context.request,
        result=context.result,
        next_request_id=state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Cavalcade of Blades mortal wounds did not finish routing.")
    return _complete(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _complete(context: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    evidence = context.progress.source_context
    if not isinstance(evidence, dict) or evidence.get("source_kind") != _SOURCE_KIND:
        raise GameLifecycleError("Cavalcade of Blades mortal wound evidence drifted.")
    context.decisions.event_log.append(
        _EVENT, {**evidence, "application": validate_json_value(context.application.to_payload())}
    )
    return None
