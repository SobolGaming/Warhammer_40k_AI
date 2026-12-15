"""Select one unused Idol at the start of the active player's Command phase."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm, RollModifier
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.command_phase_start_candidates import command_army_rule_candidate
from warhammer40k_core.engine.command_phase_start_hooks import (
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartRequestContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import (
    payload_int,
    payload_object,
    payload_string,
    payload_string_tuple,
)
from warhammer40k_core.engine.faction_rule_states import FactionRuleState
from warhammer40k_core.engine.movement_budget_modifiers import MovementBudgetModifierContext
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, SetupStep
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AdvanceRollModifierBinding,
    AdvanceRollModifierContext,
    ChargeRollModifierBinding,
    ChargeRollModifierContext,
    HitRollModifierBinding,
    HitRollModifierContext,
    MovementBudgetModifierBinding,
    SaveOptionModifierBinding,
    SaveOptionModifierContext,
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.save_modifier_operations import (
    save_options_with_invulnerable_characteristic,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_proximity import rules_unit_within_friendly_keyworded_models
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:rule"
HOOK = source.IDOLS
DECLINE = "decline"
KIND = "select_idol_of_khorne"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        command_phase_start_hook_bindings=(
            CommandPhaseStartHookBinding(
                hook_id=HOOK,
                source_id=HOOK,
                candidate_handler=candidates,
                request_handler=request_for,
                result_handler=apply_result,
            ),
        ),
        hit_roll_modifier_bindings=(HitRollModifierBinding(f"{HOOK}:hit", HOOK, _attack),),
        wound_roll_modifier_bindings=(
            WoundRollModifierBinding(f"{HOOK}:wound", HOOK, _attack, gathering_handler=_attack),
        ),
        movement_budget_modifier_bindings=(
            MovementBudgetModifierBinding(f"{HOOK}:move", HOOK, _movement),
        ),
        advance_roll_modifier_bindings=(
            AdvanceRollModifierBinding(f"{HOOK}:advance", HOOK, _roll),
        ),
        charge_roll_modifier_bindings=(ChargeRollModifierBinding(f"{HOOK}:charge", HOOK, _roll),),
        save_option_modifier_bindings=(
            SaveOptionModifierBinding(
                f"{HOOK}:save",
                HOOK,
                _save,
                gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
            ),
        ),
    )


def candidates(context: CommandPhaseStartEffectContext) -> tuple[TimingRuleCandidate, ...]:
    return command_army_rule_candidate(
        context,
        request_handler=request_for,
        source_rule_id=HOOK,
        hook_id=HOOK,
        requirement=SequencingRequirement.OPTIONAL,
    )


def available_idols(state: GameState, actor: str, battle_round: int) -> tuple[tuple[str, str], ...]:
    """Read one player's issued choices without consuming a new request ID."""
    spent: set[str] = set()
    rounds: set[int] = set()
    for record in state.faction_rule_states_for_player(player_id=actor, state_kind=KIND):
        data = payload_object(record.payload)
        issued = payload_int(data, "battle_round")
        if (
            record.source_rule_id != HOOK
            or record.faction_id != source.FACTION
            or data.get("player_id") != actor
            or data.get("hook_id") != HOOK
            or issued < 1
            or issued > battle_round
            or issued in rounds
        ):
            raise GameLifecycleError("Idol selection source or round drifted.")
        rounds.add(issued)
        option_id = payload_string(data, "idol")
        if option_id != DECLINE:
            if option_id not in dict(source.OPTIONS) or option_id in spent:
                raise GameLifecycleError("Invalid retained Idol selection.")
            spent.add(option_id)
    if battle_round in rounds:
        return ()
    return tuple(item for item in source.OPTIONS if item[0] not in spent)


def request_for(context: CommandPhaseStartRequestContext) -> DecisionRequest | None:
    state = context.state
    actor = context.active_player_id
    army = next(
        (
            army
            for army in state.army_definitions
            if army.player_id == actor
            and army.detachment_selection.faction_id == source.FACTION
            and source.DETACHMENT in army.detachment_selection.detachment_ids
        ),
        None,
    )
    if army is None:
        return None
    choices = available_idols(state, actor, state.battle_round)
    if not choices:
        return None
    emitters = sorted(
        unit.unit_instance_id
        for unit in army.units
        if "WORLD EATERS" in unit.faction_keywords
        and {"MONSTER", "TITANIC"}.intersection(unit.keywords)
    )
    common = {
        "hook_id": HOOK,
        "source_rule_id": HOOK,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.COMMAND.value,
        "player_id": actor,
        "active_player_id": actor,
        "faction_id": source.FACTION,
        "selection_kind": KIND,
        "eligible_target_unit_instance_ids": emitters,
    }
    return DecisionRequest(
        request_id=context.issue_request_id(),
        actor_id=actor,
        decision_type=SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
        payload=validate_json_value(common),
        options=tuple(
            DecisionOption(
                option_id=f"{HOOK}:{key}",
                label=label,
                payload=validate_json_value({**common, "submission_kind": KIND, "idol": key}),
            )
            for key, label in (*choices, (DECLINE, "Do not select an Idol"))
        ),
    )


def apply_result(context: CommandPhaseStartResultContext) -> bool:
    request = context.request
    if payload_object(request.payload).get("hook_id") != HOOK:
        return False
    result = context.result
    state = context.state
    actor = context.active_player_id
    expected = request_for(
        CommandPhaseStartRequestContext(
            state, context.decisions, actor, authoritative_request_id=request.request_id
        )
    )
    if (
        expected != request
        or result.actor_id != actor
        or result.request_id != request.request_id
        or result.decision_type != request.decision_type
        or not any(
            o.option_id == result.selected_option_id and o.payload == result.payload
            for o in request.options
        )
    ):
        raise GameLifecycleError("Idol selection is stale or does not match the issued option.")
    data = payload_object(result.payload)
    record = FactionRuleState(
        state_id=f"{HOOK}:{actor}:{state.battle_round}",
        player_id=actor,
        faction_id=source.FACTION,
        source_rule_id=HOOK,
        state_kind=KIND,
        setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
        request_id=request.request_id,
        result_id=result.result_id,
        payload=data,
    )

    emitters = payload_string_tuple(data, key="eligible_target_unit_instance_ids")
    effect = None
    if emitters and data["idol"] != DECLINE:
        effect = PersistingEffect(
            effect_id=f"{record.state_id}:active",
            source_rule_id=HOOK,
            owner_player_id=actor,
            target_unit_instance_ids=emitters,
            started_battle_round=state.battle_round,
            started_phase=BattlePhaseKind.COMMAND,
            expiration=EffectExpiration.start_phase(
                battle_round=state.battle_round + 1, phase=BattlePhaseKind.COMMAND, player_id=actor
            ),
            effect_payload={**data, "effect_kind": HOOK},
        )
    state.record_faction_rule_state(record)
    if effect is not None:
        state.record_persisting_effect(effect)
    context.decisions.event_log.append(
        "idol_selected",
        validate_json_value(
            {
                "faction_rule_state": record.to_payload(),
                "persisting_effect": None if effect is None else effect.to_payload(),
            }
        ),
    )
    return True


def active(state: GameState, unit_id: str, idol: str) -> bool:
    if state.battlefield_state is None:
        return False
    effects = tuple(
        e for e in state.persisting_effects if e.source_rule_id in (HOOK, source.BRAZEN.source_id)
    )
    if not effects:
        return False
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if not set(source.CULTISTS).intersection(view.keywords):
        return False
    army = state.army_definition_for_player(view.owner_player_id)
    if army is None:
        raise GameLifecycleError("Idol recipient has no army.")
    assigned = frozenset(assigned_enhancement_bearer_model_ids(army, enhancement_id=source.CHOSEN))
    modes: dict[str, str] = {}
    for source_id in (HOOK, source.BRAZEN.source_id):
        for effect in effects:
            if (
                effect.source_rule_id == source_id
                and effect.owner_player_id == view.owner_player_id
            ):
                key = payload_string(payload_object(effect.effect_payload), "idol")
                modes.update(dict.fromkeys(effect.target_unit_instance_ids, key))
    emitters = frozenset(
        model.model_instance_id
        for unit in army.units
        if modes.get(unit.unit_instance_id) == idol
        for model in unit.own_models
    )
    return any(
        models
        and rules_unit_within_friendly_keyworded_models(
            state=state,
            source_unit_instance_id=unit_id,
            required_keyword_sequence=("WORLD EATERS", keyword),
            max_range_inches=radius + extra,
            candidate_model_ids=models,
        )
        for models, extra in ((emitters - assigned, 0), (emitters & assigned, 3))
        for keyword, radius in (("MONSTER", 6), ("TITANIC", 9))
    )


def _attack(
    context: HitRollModifierContext | WoundRollModifierContext | WoundGatheringContext,
) -> int:
    return int(active(context.state, context.attacking_unit_instance_id, source.RAGE))


def _movement(context: MovementBudgetModifierContext) -> tuple[ModifierTerm, ...]:
    if active(context.state, context.unit_instance_id, source.WRATH):
        return (ModifierTerm(ModifierOperation.ADD, 1),)
    return ()


def _roll(
    context: AdvanceRollModifierContext | ChargeRollModifierContext,
) -> tuple[RollModifier, ...]:
    current = context.current_roll_modifiers
    modifier_id = f"{HOOK}:roll:{context.unit_instance_id}"
    if any(m.modifier_id == modifier_id for m in current) or not active(
        context.state, context.unit_instance_id, source.WRATH
    ):
        return current
    return (*current, RollModifier(modifier_id=modifier_id, source_id=HOOK, operand=1))


def _save(context: SaveOptionModifierContext) -> tuple[SaveOption, ...]:
    if not active(context.state, context.target_unit_instance_id, source.BLOOD):
        return context.save_options
    return save_options_with_invulnerable_characteristic(
        context.save_options, target_number=4, source_id=HOOK, only_if_better=True
    )
