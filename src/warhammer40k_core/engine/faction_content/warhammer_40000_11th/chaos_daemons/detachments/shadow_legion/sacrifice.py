"""Malign Sacrifice resolves the enemy damage before destroying the chosen Disciple."""

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
    unit_owner_player_id,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    FightPhaseStartHookBinding,
    FightPhaseStartRequestContext,
    FightPhaseStartResultContext,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import resolve_mortal_wound_decision
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import (
    scenario_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.rule_model_destruction import destroy_model_with_rule_reactions
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_factory import UnitInstance

from .stock_allies import StockAbility

_RULE = StockAbility("dark-apostle", "malign-sacrifice")
_HOOK = _RULE.ability + ":fight-start"
_SOURCE = _RULE.source + ":malign-sacrifice"
_KIND = "shadow_legion_malign_sacrifice"
_DISCIPLES = frozenset(_RULE.sheet + ":dark-disciple-" + key for key in ("a", "b"))


def binding() -> FightPhaseStartHookBinding:
    return FightPhaseStartHookBinding(
        hook_id=_HOOK, source_id=_SOURCE, candidate_handler=_candidates, result_handler=_apply
    )


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=_HOOK + ":damage",
        source_id=_SOURCE,
        source_kind=_KIND,
        handler=_resume,
        completion_handler=_complete,
    )


def _template(state: GameState, unit: UnitInstance, request_id: str) -> DecisionRequest | None:
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id)
    actor = view.owner_player_id
    root = view.unit_instance_id
    if _RULE.component(state, actor, root) != unit.unit_instance_id:
        return None
    active = active_ability_model_ids_for_unit(state=state, unit=unit)
    disciples = tuple(
        m
        for m in unit.alive_own_models()
        if m.model_profile_id in _DISCIPLES and m.model_instance_id in active
    )
    if not disciples:
        return None
    targets = scenario_physically_engaged_enemy_rules_unit_ids(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_instance_id=root,
    )
    if not targets:
        return None
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "phase": BattlePhase.FIGHT.value,
        "battle_round": state.battle_round,
        "active_player_id": state.active_player_id,
        "actor_may_be_non_active": True,
        "hook_id": _HOOK,
        "source_rule_id": _SOURCE,
        "player_id": actor,
        "source_unit_instance_id": unit.unit_instance_id,
        "source_rules_unit_instance_id": root,
    }
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=actor,
        payload=payload,
        options=(
            DecisionOption("decline", "Decline Malign Sacrifice", {**payload, "activate": False}),
            *(
                DecisionOption(
                    f"sacrifice:{m.model_instance_id}:{target}",
                    f"Sacrifice {m.model_instance_id} against {target}",
                    {
                        **payload,
                        "activate": True,
                        "disciple_id": m.model_instance_id,
                        "target_unit_instance_id": target,
                    },
                )
                for m in disciples
                for target in targets
            ),
        ),
    )


def _candidates(context: FightPhaseStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    candidates: list[TimingRuleCandidate] = []
    for army in state.army_definitions:
        for unit in army.units:
            if unit.datasheet_id != _RULE.sheet:
                continue
            if any(
                isinstance(p := r.request.payload, dict)
                and p.get("hook_id") == _HOOK
                and p.get("source_unit_instance_id") == unit.unit_instance_id
                and p.get("battle_round") == state.battle_round
                and p.get("active_player_id") == state.active_player_id
                for r in context.decisions.records
            ):
                continue
            request = _template(state, unit, "template:" + _HOOK)
            if request is not None:
                candidates.append(
                    timing_candidate_for_request(
                        template=request,
                        participant_id=_HOOK + ":" + unit.unit_instance_id,
                        source_rule_id=_SOURCE,
                        requirement=SequencingRequirement.OPTIONAL,
                        next_request_id=state.next_decision_request_id,
                    )
                )
    return tuple(candidates)


def _text(data: dict[str, JsonValue], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError("Malign Sacrifice requires " + key)
    return value


def _apply(context: FightPhaseStartResultContext) -> bool | LifecycleStatus:
    payload = context.request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != _HOOK:
        return False
    state = context.state
    unit = state.army_definition_for_player(_text(payload, "player_id"))
    if unit is None or context.request != _template(
        state,
        unit.unit_by_id(_text(payload, "source_unit_instance_id")),
        context.request.request_id,
    ):
        raise GameLifecycleError("Malign Sacrifice requires the current Disciple and engagement.")
    context.result.validate_for_request(context.request)
    choice = context.result.payload
    if not isinstance(choice, dict):
        raise GameLifecycleError("Malign Sacrifice requires a decision.")
    if not choice["activate"]:
        context.decisions.event_log.append(_KIND + "_declined", choice)
        return True
    actor = _text(choice, "player_id")
    root = _text(choice, "source_rules_unit_instance_id")
    target = _text(choice, "target_unit_instance_id")
    # The elected Disciple is owed even on a 1. Keep that liability through
    # enemy allocation and prevention, then let rule destruction consume it.
    state.record_persisting_effect(
        PersistingEffect(
            effect_id=f"{_HOOK}:{context.result.result_id}",
            source_rule_id=_SOURCE,
            owner_player_id=actor,
            target_unit_instance_ids=(root,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.FIGHT,
            expiration=EffectExpiration.end_phase(
                battle_round=state.battle_round,
                phase=BattlePhase.FIGHT,
                player_id=_text(choice, "active_player_id"),
            ),
            effect_payload={
                "effect_kind": _KIND,
                "disciple_id": _text(choice, "disciple_id"),
                "source_decision_result_id": context.result.result_id,
            },
        )
    )
    dice = DiceRollManager(state.private_rng_seed, event_log=context.decisions.event_log)
    roll = dice.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason="Malign Sacrifice",
            roll_type=_KIND,
            actor_id=root,
        )
    )
    amount = 0 if roll.current_total == 1 else 1
    data: dict[str, JsonValue] = {
        **choice,
        "request_id": context.request.request_id,
        "result_id": context.result.result_id,
        "d6": roll.current_total,
    }
    if roll.current_total == 6:
        amount = dice.roll_d3(
            reason="Malign Sacrifice mortal wounds", roll_type=_KIND + "_d3", actor_id=target
        ).value
    data["mortal_wounds"] = amount
    if not amount:
        return _destroy(state, context.decisions, data) or True
    progress = MortalWoundApplicationProgress.start(
        application_id=_KIND + ":" + context.result.result_id,
        source_rule_id=_SOURCE,
        source_context={"source_kind": _KIND, "phase": BattlePhase.FIGHT.value, "resolution": data},
        target_unit_instance_id=target,
        defender_player_id=unit_owner_player_id(state=state, unit_instance_id=target),
        mortal_wounds=amount,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=actor,
            source_rules_unit_instance_id=root,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.FIGHT,
            source_step=_KIND,
        ),
    )
    routed = continue_mortal_wound_application(
        state=state,
        decisions=context.decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=dice,
    )
    return _route(state, context.decisions, routed) or True


def _resume(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    routed = resolve_mortal_wound_decision(
        state=context.state,
        decisions=context.decisions,
        request=context.request,
        result=context.result,
        next_request_id=context.state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    return _route(context.state, context.decisions, routed)


def _route(
    state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> LifecycleStatus | None:
    if routed.request is not None:
        decisions.request_decision(routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Malign Sacrifice damage is incomplete.")
    return _complete(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _complete(context: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    source = context.progress.source_context
    if not isinstance(source, dict) or not isinstance(data := source.get("resolution"), dict):
        raise GameLifecycleError("Missing Malign Sacrifice resolution.")
    return _destroy(
        context.state,
        context.decisions,
        {**data, "mortal_wound_application": validate_json_value(context.application.to_payload())},
    )


def _destroy(
    state: GameState, decisions: DecisionController, data: dict[str, JsonValue]
) -> LifecycleStatus | None:
    root = _text(data, "source_rules_unit_instance_id")
    model = _text(data, "disciple_id")
    return destroy_model_with_rule_reactions(
        state=state,
        decisions=decisions,
        model_instance_id=model,
        rules_unit_instance_id=root,
        destroying_player_id=_text(data, "player_id"),
        source_rule_id=_SOURCE,
        source_effect_ids=(_HOOK + ":" + _text(data, "result_id"),),
        source_phase=BattlePhase.FIGHT,
        source_step=_KIND,
        source_result_id=_text(data, "result_id"),
        completion_event_type=_KIND + "_resolved",
        completion_event_payload={**data, "model_instance_id": model},
        source_rules_unit_instance_id=root,
        source_model_instance_id=None,
    ).status
