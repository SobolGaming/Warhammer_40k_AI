from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.engine import catalog_fight_start_battle_shock_support as fight_start_shock
from warhammer40k_core.engine import catalog_leading_wounds
from warhammer40k_core.engine.catalog_self_hit_thresholds import charged_melee_self_threshold
from warhammer40k_core.engine.mission_action_battle_shock import (
    ACTION_BATTLE_SHOCK_CONSUMER_ID,
    clause_grants_action_battle_shock_permission,
    effect_grants_action_battle_shock_permission,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRPayload,
    RuleTargetKind,
    parameter_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.rules_units import RulesUnitView

CATALOG_IR_CRITICAL_HIT_THRESHOLD_CONSUMER_ID = "catalog-ir:critical-hit-threshold"
CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID = "catalog-ir:hit-roll-reroll"
CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID = "catalog-ir:wound-roll-reroll"
CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID = "catalog-ir:shadow-of-chaos-aura"
CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID = "catalog-ir:shadow-form-choice"
CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID = (
    "catalog-ir:shooting-target-range-restriction"
)
CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID = "catalog-ir:battle-shock-forced-test"
CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID = "catalog-ir:battle-shock-failed-heal"
CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID = "catalog-ir:battle-shock-reroll"
CATALOG_IR_FORTIFICATION_COVER_CONSUMER_ID = "catalog-ir:fortification-cover"
CATALOG_IR_FORTIFICATION_TARGET_PERMISSION_CONSUMER_ID = (
    "catalog-ir:fortification-target-permission"
)
CATALOG_IR_FORTIFICATION_DESPERATE_ESCAPE_CONSUMER_ID = "catalog-ir:fortification-desperate-escape"

_RULE_EFFECT_SPEC_ERROR = "Catalog contextual status consumer requires RuleEffectSpec values."
_HIT_REROLL_ROLL_TYPES = frozenset({"hit", "hit_roll", "attack_sequence_hit"})
_WOUND_REROLL_ROLL_TYPES = frozenset({"wound", "wound_roll", "attack_sequence_wound"})
_BATTLE_SHOCK_REROLL_ROLL_TYPES = frozenset(
    {"battle_shock", "battle_shock_roll", "battle_shock_test"}
)


def registered_hook_ids() -> tuple[str, ...]:
    return (
        ACTION_BATTLE_SHOCK_CONSUMER_ID,
        fight_start_shock.CONSUMER_ID,
        catalog_leading_wounds.CONSUMER_ID,
        CATALOG_IR_CRITICAL_HIT_THRESHOLD_CONSUMER_ID,
        CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID,
        CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID,
        CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID,
        CATALOG_IR_FORTIFICATION_COVER_CONSUMER_ID,
        CATALOG_IR_FORTIFICATION_DESPERATE_ESCAPE_CONSUMER_ID,
        CATALOG_IR_FORTIFICATION_TARGET_PERMISSION_CONSUMER_ID,
        CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID,
        CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID,
        CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID,
    )


def consumer_ids_for_clause(clause: RuleClause) -> tuple[str, ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog contextual status consumer requires RuleClause values.")
    consumer_ids: set[str] = set()
    if catalog_leading_wounds.leading_threshold(clause) is not None:
        consumer_ids.add(catalog_leading_wounds.CONSUMER_ID)
    if clause_grants_action_battle_shock_permission(clause):
        consumer_ids.add(ACTION_BATTLE_SHOCK_CONSUMER_ID)
    if (
        clause.target is not None
        and clause.target.kind
        in {
            RuleTargetKind.FRIENDLY_UNIT,
            RuleTargetKind.SELECTED_UNIT,
            RuleTargetKind.THIS_MODEL,
            RuleTargetKind.THIS_UNIT,
        }
        and any(_effect_is_critical_hit_threshold(effect) for effect in clause.effects)
        and (
            clause.target.kind not in {RuleTargetKind.THIS_MODEL, RuleTargetKind.THIS_UNIT}
            or charged_melee_self_threshold(clause) is not None
        )
    ):
        consumer_ids.add(CATALOG_IR_CRITICAL_HIT_THRESHOLD_CONSUMER_ID)
    if _clause_targets_shadow_of_chaos_aura(clause):
        consumer_ids.add(CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID)
    if _clause_is_shadow_form_choice(clause):
        consumer_ids.add(CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID)
    if _clause_is_shooting_target_range_restriction(clause):
        consumer_ids.add(CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID)
    if _clause_is_battle_shock_forced_test(clause):
        consumer_ids.add(CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID)
    if fight_start_shock.below_half_strength_delta(clause) is not None:
        consumer_ids.add(fight_start_shock.CONSUMER_ID)
    if _clause_is_battle_shock_failed_heal(clause):
        consumer_ids.add(CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID)
    if _clause_is_battle_shock_reroll(clause):
        consumer_ids.add(CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID)
    if _clause_is_fortification_cover(clause):
        consumer_ids.add(CATALOG_IR_FORTIFICATION_COVER_CONSUMER_ID)
    if _clause_is_fortification_target_permission(clause):
        consumer_ids.add(CATALOG_IR_FORTIFICATION_TARGET_PERMISSION_CONSUMER_ID)
    if _clause_is_fortification_desperate_escape(clause):
        consumer_ids.add(CATALOG_IR_FORTIFICATION_DESPERATE_ESCAPE_CONSUMER_ID)
    consumer_ids.update(aura_attack_roll_reroll_consumer_ids_for_clause(clause))
    return tuple(sorted(consumer_ids))


def hook_ids_for_effect(effect: RuleEffectSpec) -> tuple[str, ...]:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect_grants_action_battle_shock_permission(effect):
        return (ACTION_BATTLE_SHOCK_CONSUMER_ID,)
    if _effect_is_critical_hit_threshold(effect):
        return (CATALOG_IR_CRITICAL_HIT_THRESHOLD_CONSUMER_ID,)
    if _effect_is_shadow_of_chaos_status(effect):
        return (CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID,)
    if _effect_is_shadow_form_choice(effect):
        return (CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID,)
    if _effect_is_shooting_target_range_restriction(effect):
        return (CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID,)
    if _effect_is_battle_shock_forced_test(effect):
        return (CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID,)
    if _effect_is_battle_shock_failed_heal(effect):
        return (CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID,)
    if _effect_is_battle_shock_reroll(effect):
        return (CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID,)
    if _effect_is_fortification_cover(effect):
        return (CATALOG_IR_FORTIFICATION_COVER_CONSUMER_ID,)
    if _effect_is_fortification_target_permission(effect):
        return (CATALOG_IR_FORTIFICATION_TARGET_PERMISSION_CONSUMER_ID,)
    if _effect_is_fortification_desperate_escape(effect):
        return (CATALOG_IR_FORTIFICATION_DESPERATE_ESCAPE_CONSUMER_ID,)
    return ()


def rules_unit_has_fortification_consumer(rules_unit: RulesUnitView, consumer_id: str) -> bool:
    return all(
        "FORTIFICATION" in component.unit.keywords
        and any(
            consumer_id in hook_ids_for_effect(effect)
            for descriptor in component.unit.datasheet_abilities
            if descriptor.support is CatalogAbilitySupport.GENERIC_RULE_IR
            for clause in RuleIR.from_payload(
                cast(RuleIRPayload, descriptor.rule_ir_payload)
            ).clauses
            for effect in clause.effects
        )
        for component in rules_unit.components
    )


def aura_attack_roll_reroll_consumer_ids_for_clause(clause: RuleClause) -> tuple[str, ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog contextual status consumer requires RuleClause values.")
    if clause.target is None or clause.target.kind is not RuleTargetKind.AURA_UNITS:
        return ()
    consumer_ids = {
        consumer_id
        for effect in clause.effects
        if (consumer_id := _attack_roll_reroll_consumer_id_for_effect(effect)) is not None
    }
    return tuple(sorted(consumer_ids))


def _clause_targets_shadow_of_chaos_aura(clause: RuleClause) -> bool:
    return (
        clause.target is not None
        and clause.target.kind is RuleTargetKind.AURA_UNITS
        and any(condition.kind is RuleConditionKind.AURA for condition in clause.conditions)
        and any(_effect_is_shadow_of_chaos_status(effect) for effect in clause.effects)
    )


def _effect_is_shadow_of_chaos_status(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status") == "within_shadow_of_chaos"
        and parameters.get("rules_context") == "shadow_of_chaos"
        and parameters.get("owner") == "your_army"
    )


def _clause_is_shadow_form_choice(clause: RuleClause) -> bool:
    return (
        clause.target is not None
        and clause.target.kind is RuleTargetKind.THIS_UNIT
        and any(_effect_is_shadow_form_choice(effect) for effect in clause.effects)
    )


def _effect_is_shadow_form_choice(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    selectable_source_ids = parameters.get("selectable_source_ids")
    return (
        parameters.get("status") == "catalog_shadow_form_selection"
        and parameters.get("rules_context") == "shadow_form"
        and type(selectable_source_ids) is tuple
        and all(type(source_id) is str for source_id in selectable_source_ids)
        and bool(selectable_source_ids)
    )


def _clause_is_shooting_target_range_restriction(clause: RuleClause) -> bool:
    return any(_effect_is_shooting_target_range_restriction(effect) for effect in clause.effects)


def _effect_is_shooting_target_range_restriction(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    max_range = parameters.get("targeting_max_range_inches")
    return (
        parameters.get("status") == "shooting_target_range_restriction"
        and isinstance(max_range, int | float)
        and type(max_range) is not bool
        and float(max_range) > 0.0
    )


def _clause_is_battle_shock_forced_test(clause: RuleClause) -> bool:
    return any(_effect_is_battle_shock_forced_test(effect) for effect in clause.effects)


def _effect_is_battle_shock_forced_test(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status") == "battle_shock_forced_below_starting_strength"
        and parameters.get("rules_context") == "battle_shock"
        and parameters.get("force_battle_shock_below_starting_strength") is True
    )


def _clause_is_battle_shock_failed_heal(clause: RuleClause) -> bool:
    return any(_effect_is_battle_shock_failed_heal(effect) for effect in clause.effects)


def _effect_is_battle_shock_failed_heal(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.RESTORE_LOST_WOUNDS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("amount") == "D3"
        and parameters.get("trigger") == "target_failed_battle_shock"
        and parameters.get("source_reference") == "aura_source"
    )


def _clause_is_battle_shock_reroll(clause: RuleClause) -> bool:
    return any(_effect_is_battle_shock_reroll(effect) for effect in clause.effects)


def _effect_is_battle_shock_reroll(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.REROLL_PERMISSION:
        return False
    parameters = parameter_payload(effect.parameters)
    roll_type = parameters.get("roll_type")
    return type(roll_type) is str and _lookup_token(roll_type) in _BATTLE_SHOCK_REROLL_ROLL_TYPES


def _clause_is_fortification_cover(clause: RuleClause) -> bool:
    return any(_effect_is_fortification_cover(effect) for effect in clause.effects)


def _effect_is_fortification_cover(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status") == "benefit_of_cover"
        and parameters.get("rules_context") == "ranged_attack_allocation"
        and parameters.get("source_reference") == "this_fortification"
    )


def _clause_is_fortification_target_permission(clause: RuleClause) -> bool:
    return any(_effect_is_fortification_target_permission(effect) for effect in clause.effects)


def _effect_is_fortification_target_permission(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status") == "fortification_engagement_ranged_target_permission"
        and parameters.get("rules_context") == "shooting_target_selection"
        and parameters.get("source_reference") == "friendly_fortifications"
        and parameters.get("hit_roll_modifier") == -1
        and parameters.get("excluded_weapon_keyword") == "PISTOL"
    )


def _clause_is_fortification_desperate_escape(clause: RuleClause) -> bool:
    return any(_effect_is_fortification_desperate_escape(effect) for effect in clause.effects)


def _effect_is_fortification_desperate_escape(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("status")
        == "fortification_engagement_battle_shocked_desperate_escape_exception"
        and parameters.get("rules_context") == "fall_back_desperate_escape"
        and parameters.get("source_reference") == "enemy_fortifications"
        and parameters.get("overflight_exception") is True
    )


def _attack_roll_reroll_consumer_id_for_effect(effect: RuleEffectSpec) -> str | None:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError(_RULE_EFFECT_SPEC_ERROR)
    if effect.kind is not RuleEffectKind.REROLL_PERMISSION:
        return None
    parameters = parameter_payload(effect.parameters)
    if parameters.get("target_reference") == "tracked_target":
        return None
    if parameters.get("attack_role") != "attacker":
        return None
    roll_type = parameters.get("roll_type")
    if type(roll_type) is not str:
        return None
    token = _lookup_token(roll_type)
    if token in _HIT_REROLL_ROLL_TYPES:
        return CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID
    if token in _WOUND_REROLL_ROLL_TYPES:
        return CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID
    return None


def _lookup_token(value: str) -> str:
    return "_".join(value.casefold().replace(".", "_").replace("-", "_").split())


def _effect_is_critical_hit_threshold(effect: RuleEffectSpec) -> bool:
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    threshold = parameters.get("critical_threshold")
    return (
        parameters.get("status") == "critical_hit_threshold"
        and parameters.get("roll_type") == "hit"
        and parameters.get("attack_role") == "attacker"
        and type(threshold) is int
        and 2 <= threshold <= 6
    )
