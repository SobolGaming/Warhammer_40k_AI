"""Death Hex offers one eligible Psyker and target pair per owner's Shooting phase."""

from dataclasses import replace

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
    continue_mortal_wound_application,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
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
from warhammer40k_core.engine.profile_modifiers import profile_with_delta
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_characteristic_applies
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import shooting_terrain_areas_for_state
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_factory import UnitInstance

from .stock_allies import StockAbility

_RULE = StockAbility("sorcerer-in-terminator-armour", "death-hex")
_SOURCE = _RULE.source + ":death-hex"
_HOOK = _RULE.ability + ":shooting-start"
_KIND = "shadow_legion_death_hex"


def binding() -> ShootingPhaseStartHookBinding:
    return ShootingPhaseStartHookBinding(
        hook_id=_HOOK, source_id=_SOURCE, candidate_handler=_candidates, result_handler=_apply
    )


def modifier() -> WeaponProfileModifierBinding:
    return WeaponProfileModifierBinding(
        modifier_id=_RULE.ability + ":ap", source_id=_SOURCE, handler=_profile
    )


def _profile(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if _SOURCE in profile.source_ids or not any(
        e.source_rule_id == _SOURCE
        and context.target_unit_instance_id in e.target_unit_instance_ids
        for e in context.state.persisting_effects
    ):
        return profile
    if not rule_ir_weapon_characteristic_applies(
        characteristic=Characteristic.ARMOR_PENETRATION, profile=profile
    ):
        return profile
    return replace(
        profile,
        armor_penetration=profile_with_delta(profile.armor_penetration, -1, source_id=_SOURCE),
        source_ids=tuple(sorted((*profile.source_ids, _SOURCE))),
    )


def _pairs(
    state: GameState, unit: UnitInstance, player: str, common: dict[str, JsonValue]
) -> tuple[DecisionOption, ...]:
    board = state.battlefield_state
    if board is None:
        return ()
    root = rules_unit_view_by_id(
        state=state, unit_instance_id=unit.unit_instance_id
    ).unit_instance_id
    if _RULE.component(state, player, root) != unit.unit_instance_id:
        return ()
    active = active_ability_model_ids_for_unit(state=state, unit=unit)
    casters = {
        m.model_instance_id
        for m in unit.alive_own_models()
        if m.model_instance_id in active and "PSYKER" in m.keywords
    }
    if not casters:
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    options: list[DecisionOption] = []
    for observer in placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=root):
        if observer.model_id not in casters:
            continue
        for enemy in placed_alive_rules_unit_views(state=state):
            target = enemy.unit_instance_id
            if enemy.owner_player_id == player:
                continue
            members = placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=target
            )
            if not target_in_range_model_ids(
                attacker_models=(observer,), target_models=members, range_inches=12
            ):
                continue
            if not unit_has_line_of_sight_to_target(
                state=state,
                scenario=scenario,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                observing_unit=unit,
                observer_model_instance_id=observer.model_id,
                target_unit_id=target,
                terrain_features=board.terrain_features,
                terrain_areas=shooting_terrain_areas_for_state(state),
                placed_alive_models_only=True,
            ):
                continue
            options.append(
                DecisionOption(
                    f"hex:{observer.model_id}:{target}",
                    f"Death Hex from {observer.model_id} on {target}",
                    {
                        **common,
                        "source_unit_instance_id": unit.unit_instance_id,
                        "source_rules_unit_instance_id": root,
                        "source_model_instance_id": observer.model_id,
                        "target_unit_instance_id": target,
                    },
                )
            )
    return tuple(options)


def _template(state: GameState, request_id: str) -> DecisionRequest | None:
    player = state.active_player_id
    if player is None or state.current_battle_phase is not BattlePhase.SHOOTING:
        return None
    army = state.army_definition_for_player(player)
    if army is None:
        return None
    common: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.SHOOTING.value,
        "active_player_id": player,
        "player_id": player,
        "hook_id": _HOOK,
        "source_rule_id": _SOURCE,
    }
    choices = tuple(
        option
        for unit in army.units
        if unit.datasheet_id == _RULE.sheet
        for option in _pairs(state, unit, player, common)
    )
    if not choices:
        return None
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=player,
        payload=common,
        options=(DecisionOption("decline", "Decline Death Hex", common), *choices),
    )


def _candidates(context: ShootingPhaseStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    template = _template(state, "template:" + _HOOK)
    if template is None or any(
        r.request.payload == template.payload for r in context.decisions.records
    ):
        return ()
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=_HOOK + ":" + str(state.active_player_id),
            source_rule_id=_SOURCE,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=state.next_decision_request_id,
        ),
    )


def _text(data: dict[str, JsonValue], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise GameLifecycleError("Death Hex requires " + key)
    return value


def _apply(context: ShootingPhaseStartResultContext) -> bool | LifecycleStatus:
    req = context.request
    if not isinstance(req.payload, dict) or req.payload.get("hook_id") != _HOOK:
        return False
    state = context.state
    if req != _template(state, req.request_id):
        raise GameLifecycleError("Death Hex requires a current visible target in Psyker range.")
    context.result.validate_for_request(req)
    if context.result.selected_option_id == "decline":
        return True
    choice = context.result.payload
    if not isinstance(choice, dict):
        raise GameLifecycleError("Death Hex requires a selected pair.")
    player = _text(choice, "player_id")
    model = _text(choice, "source_model_instance_id")
    target = _text(choice, "target_unit_instance_id")
    root = _text(choice, "source_rules_unit_instance_id")
    dice = DiceRollManager(state.private_rng_seed, event_log=context.decisions.event_log)
    roll = dice.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason="Death Hex",
            roll_type=_KIND,
            actor_id=model,
        )
    )
    data: dict[str, JsonValue] = {
        **choice,
        "request_id": req.request_id,
        "result_id": context.result.result_id,
        "d6": roll.current_total,
        "roll_id": roll.original_result.roll_id,
    }
    if roll.current_total >= 2:
        effect = PersistingEffect(
            effect_id=_HOOK + ":" + context.result.result_id,
            source_rule_id=_SOURCE,
            owner_player_id=player,
            target_unit_instance_ids=(target,),
            started_battle_round=state.battle_round,
            started_phase=BattlePhase.SHOOTING,
            expiration=EffectExpiration.start_phase(
                battle_round=state.battle_round + 1, phase=BattlePhase.MOVEMENT, player_id=player
            ),
            effect_payload={**data, "effect_kind": _KIND, "armor_penetration_bonus": 1},
        )
        state.record_persisting_effect(effect)
        context.decisions.event_log.append(
            _KIND + "_resolved",
            {**data, "persisting_effect": validate_json_value(effect.to_payload())},
        )
        return True
    amount = dice.roll_d3(
        reason="Death Hex mortal wounds", roll_type=_KIND + "_d3", actor_id=model
    ).value
    data["mortal_wounds"] = amount
    progress = MortalWoundApplicationProgress.start(
        application_id=_KIND + ":" + context.result.result_id,
        source_rule_id=_SOURCE,
        source_context={
            "source_kind": _KIND,
            "phase": BattlePhase.SHOOTING.value,
            "resolution": data,
        },
        target_unit_instance_id=root,
        defender_player_id=player,
        mortal_wounds=amount,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=player,
            source_rules_unit_instance_id=root,
            source_model_instance_id=model,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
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


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=_HOOK + ":damage",
        source_id=_SOURCE,
        source_kind=_KIND,
        handler=_resume,
        completion_handler=_complete,
    )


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
        raise GameLifecycleError("Death Hex damage is incomplete.")
    return _complete(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _complete(context: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    source = context.progress.source_context
    if not isinstance(source, dict) or not isinstance(data := source.get("resolution"), dict):
        raise GameLifecycleError("Missing Death Hex resolution.")
    context.decisions.event_log.append(
        _KIND + "_resolved",
        {**data, "mortal_wound_application": validate_json_value(context.application.to_payload())},
    )
    return None
