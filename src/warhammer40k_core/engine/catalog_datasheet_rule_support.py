from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.validation import canonical_keyword_token
from warhammer40k_core.core.weapon_profiles import WeaponProfileError, weapon_keyword_from_token
from warhammer40k_core.engine.catalog_cover_support import (
    LEADING_COVER_CONSUMER_ID,
    LEADING_COVER_TEMPLATE_ID,
    clause_is_leading_cover,
)
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    allocated_attack_damage_modifier_descriptor_for_clause,
    catalog_protection_descriptor,
    charged_melee_weapon_characteristic_aura_descriptor_for_clause,
    clause_uses_exact_datasheet_runtime_template,
    conditional_attack_reroll_descriptor_for_clause,
    conditional_invulnerable_save_descriptor_for_clause,
    conditional_leader_ability_grant_descriptor_for_clause,
    conditional_leading_roll_reroll_descriptor_for_clause,
    conditional_not_leading_ability_grant_descriptor_for_clause,
    conditional_proximity_effects_descriptor_for_clause,
    exact_datasheet_runtime_descriptor_for_clause,
    faction_resource_refund_roll_descriptor_for_clause,
    fight_on_death_descriptor_for_clause,
    first_failed_save_damage_replacement_descriptor_for_clause,
    invulnerable_save_descriptor_for_clause,
    movement_action_grant_descriptor_for_clause,
    passive_hit_reroll_descriptor_for_clause,
    random_movement_attack_boost_descriptor_for_clause,
)
from warhammer40k_core.engine.catalog_datasheet_rule_extensions import (
    PHASE_END_SELF_HEALING_TEMPLATE_ID,
    charge_after_movement_actions_descriptor_for_clause,
    clause_is_phase_end_self_healing,
    clause_uses_exact_extended_datasheet_template,
    command_restoration_descriptor_for_clause,
    conditional_fight_move_for_clause,
    conditional_leading_charge_after_movement_action_descriptor_for_clause,
    conditional_leading_fixed_advance_descriptor_for_clause,
    conditional_leading_weapon_range_descriptor_for_clause,
    extended_datasheet_descriptor_for_clause,
    movement_target_pair_descriptor_for_clause,
)
from warhammer40k_core.engine.catalog_model_materialization_support import (
    CATALOG_IR_MODEL_MATERIALIZATION_CONSUMER_ID,
)
from warhammer40k_core.engine.catalog_model_materialization_support import (
    consumer_ids_for_effect_kind as model_materialization_consumer_ids_for_effect_kind,
)
from warhammer40k_core.engine.catalog_nested_attack_reroll_support import (
    nested_attack_reroll_clause_has_invalid_shape,
    nested_attack_reroll_clause_is_supported,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    requires_allocated_model_for_reroll,
)
from warhammer40k_core.engine.catalog_sticky_objective_support import (
    CATALOG_IR_COMMAND_END_STICKY_OBJECTIVE_CONSUMER_ID,
)
from warhammer40k_core.engine.catalog_sticky_objective_support import (
    clause_has_invalid_exact_shape as sticky_objective_clause_has_invalid_exact_shape,
)
from warhammer40k_core.engine.catalog_sticky_objective_support import (
    consumer_ids_for_clause as sticky_objective_consumer_ids_for_clause,
)
from warhammer40k_core.engine.catalog_tracked_target_selection_descriptors import (
    clause_has_invalid_exact_tracked_target_selection_shape,
)
from warhammer40k_core.engine.catalog_tracked_target_weapon_grants import (
    clause_has_invalid_exact_tracked_target_weapon_grant_shape,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.retained_attack_grants import (
    RETAINED_ATTACK_CONSUMER_ID,
    retained_attack_descriptor_for_clause,
)
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import CHARACTERISTIC_MODIFIER_TEMPLATE_ID

CATALOG_IR_MUSTERING_SELECTION_CONSUMER_ID = "army-mustering:required-datasheet-option"
CATALOG_IR_CONDITIONAL_LONE_OPERATIVE_CONSUMER_ID = "catalog-ir:conditional-ability:lone-operative"
CATALOG_IR_STEALTH_AURA_CONSUMER_ID = "catalog-ir:aura-ability:stealth"
CATALOG_IR_GRANTED_STEALTH_CONSUMER_ID = "catalog-ir:granted-ability:stealth"
CATALOG_IR_PASSIVE_SELF_STEALTH_CONSUMER_ID = "catalog-ir:passive-self-ability:stealth"
CATALOG_IR_PASSIVE_SELF_DEFENSIVE_HIT_MODIFIER_CONSUMER_ID = (
    "catalog-ir:passive-self-defensive-hit-roll-modifier"
)
CATALOG_IR_FIGHT_SELECTED_WEAPON_ABILITY_CHOICE_CONSUMER_ID = (
    "catalog-ir:fight-selected-weapon-ability-choice"
)
CATALOG_IR_FIGHT_SELECTED_CRITICAL_WOUND_CONSUMER_ID = (
    "catalog-ir:fight-selected-critical-wound-threshold"
)
CATALOG_IR_FIGHT_END_FAILED_ACTIVATION_MODEL_DESTRUCTION_CONSUMER_ID = (
    "catalog-ir:fight-end-failed-activation-model-destruction"
)
CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID = "catalog-ir:weapon-keyword-grant"
CATALOG_IR_LEADING_UNIT_WOUND_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:wound-roll-modifier"
CATALOG_IR_LEADING_UNIT_HIT_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:hit-roll-modifier"
CATALOG_IR_FIGHT_ACTIVATION_MOVEMENT_DISTANCE_CONSUMER_ID = (
    "catalog-ir:fight-activation-movement-distance"
)
CATALOG_IR_INVULNERABLE_SAVE_CHARACTERISTIC_QUERY_CONSUMER_ID = (
    "catalog-ir:invulnerable-save-characteristic-query"
)
CATALOG_IR_ALLOCATED_ATTACK_DAMAGE_MODIFIER_CONSUMER_ID = (
    "catalog-ir:damage-characteristic-modifier"
)
CATALOG_IR_PASSIVE_HIT_REROLL_CONSUMER_ID = "catalog-ir:passive-hit-reroll"
CATALOG_IR_FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_CONSUMER_ID = (
    "catalog-ir:first-failed-save-damage-replacement"
)
CATALOG_IR_FIGHT_ON_DEATH_SOURCE_CONSUMER_ID = "catalog-ir:fight-on-death-source"
CATALOG_IR_LEADERSHIP_CHARACTERISTIC_QUERY_CONSUMER_ID = (
    "catalog-ir:leadership-characteristic-query"
)
CATALOG_IR_BALLISTIC_SKILL_CHARACTERISTIC_MODIFIER_CONSUMER_ID = (
    "catalog-ir:ballistic-skill-characteristic-modifier"
)
CATALOG_IR_WEAPON_SKILL_CHARACTERISTIC_MODIFIER_CONSUMER_ID = (
    "catalog-ir:weapon-skill-characteristic-modifier"
)
CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID = "catalog-ir:hit-roll-reroll"
CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID = "catalog-ir:wound-roll-reroll"
CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:damage-roll-reroll"
CATALOG_IR_MOVEMENT_ACTION_GRANT_CONSUMER_ID = "catalog-ir:movement-action-grant"
CATALOG_IR_CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_CONSUMER_ID = (
    "catalog-ir:charged-melee-weapon-characteristic-aura"
)
CATALOG_IR_AGILE_MANOEUVRE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:agile-manoeuvre-roll-reroll"
CATALOG_IR_FACTION_RESOURCE_REFUND_ROLL_CONSUMER_ID = "catalog-ir:faction-resource-refund-roll"
CATALOG_IR_FIXED_ADVANCE_CONSUMER_ID = "catalog-ir:conditional-leading-fixed-advance"
CATALOG_IR_WEAPON_RANGE_MODIFIER_CONSUMER_ID = (
    "catalog-ir:conditional-leading-weapon-range-modifier"
)
CATALOG_IR_CHARGE_AFTER_MOVEMENT_ACTION_CONSUMER_ID = (
    "catalog-ir:conditional-leading-charge-after-movement-action"
)
CATALOG_IR_CONDITIONAL_NOT_LEADING_FIGHTS_FIRST_CONSUMER_ID = (
    "catalog-ir:conditional-not-leading-ability:fights-first"
)
CATALOG_IR_MOVEMENT_TARGET_PAIR_CONSUMER_ID = "catalog-ir:movement-friendly-enemy-target-pair"
CATALOG_IR_COMMAND_RESTORATION_CONSUMER_ID = "catalog-ir:command-restoration"
CATALOG_IR_PHASE_END_SELF_HEALING_CONSUMER_ID = "catalog-ir:phase-end-self-healing"
CATALOG_IR_CLAUSE_WIDE_COMPOUND_CONSUMER_IDS = (
    CATALOG_IR_COMMAND_RESTORATION_CONSUMER_ID,
    CATALOG_IR_FIXED_ADVANCE_CONSUMER_ID,
    CATALOG_IR_CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_CONSUMER_ID,
    CATALOG_IR_MOVEMENT_ACTION_GRANT_CONSUMER_ID,
    CATALOG_IR_MOVEMENT_TARGET_PAIR_CONSUMER_ID,
)
CATALOG_IR_CONDITIONAL_LEADER_ABILITY_CONSUMER_IDS = MappingProxyType(
    {
        "fights_first": "catalog-ir:conditional-leading-ability:fights-first",
        "infiltrators": "catalog-ir:conditional-leading-ability:infiltrators",
        "scouts": "catalog-ir:conditional-leading-ability:scouts",
        "stealth": "catalog-ir:conditional-leading-ability:stealth",
    }
)


def consumer_ids_for_effect(effect: RuleEffectSpec) -> tuple[str, ...]:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Datasheet RuleIR support requires RuleEffectSpec.")
    parameters = parameter_payload(effect.parameters)
    if consumer_ids := model_materialization_consumer_ids_for_effect_kind(effect.kind):
        return consumer_ids
    if effect.kind is RuleEffectKind.REROLL_PERMISSION and parameters == {
        "roll_type": "agile_manoeuvre_roll",
        "selection": "whole_roll",
    }:
        return (CATALOG_IR_AGILE_MANOEUVRE_ROLL_REROLL_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.MODIFY_FACTION_RESOURCE and parameters == {
        "amount": 1,
        "operation": "gain",
        "resource_kind": "battle_focus_token",
        "roll_expression": "D6",
        "success_threshold": 3,
    }:
        return (CATALOG_IR_FACTION_RESOURCE_REFUND_ROLL_CONSUMER_ID,)
    return ()


def clause_has_invalid_exact_datasheet_runtime_shape(clause: RuleClause) -> bool:
    return (
        (
            clause_uses_exact_datasheet_runtime_template(clause)
            and exact_datasheet_runtime_descriptor_for_clause(clause) is None
        )
        or (
            clause_uses_exact_extended_datasheet_template(clause)
            and extended_datasheet_descriptor_for_clause(clause) is None
        )
        or (
            clause.template_id == PHASE_END_SELF_HEALING_TEMPLATE_ID
            and not clause_is_phase_end_self_healing(clause)
        )
        or clause_has_invalid_exact_tracked_target_weapon_grant_shape(clause)
        or clause_has_invalid_exact_tracked_target_selection_shape(clause)
        or sticky_objective_clause_has_invalid_exact_shape(clause)
        or requires_allocated_model_for_reroll(clause)
        or nested_attack_reroll_clause_has_invalid_shape(clause)
        or (clause.template_id == LEADING_COVER_TEMPLATE_ID and not clause_is_leading_cover(clause))
    )


def consumer_ids_for_clause(clause: RuleClause) -> tuple[str, ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Datasheet RuleIR support requires RuleClause.")
    consumer_ids: set[str] = set()
    if catalog_protection_descriptor(clause) is not None:
        consumer_ids.add("catalog-ir:feel-no-pain-source")
    if clause_is_leading_cover(clause):
        consumer_ids.add(LEADING_COVER_CONSUMER_ID)
    if nested_attack_reroll_clause_is_supported(clause):
        consumer_ids.add(CATALOG_IR_PASSIVE_HIT_REROLL_CONSUMER_ID)
    for effect in clause.effects:
        consumer_ids.update(consumer_ids_for_effect(effect))
    consumer_ids.update(sticky_objective_consumer_ids_for_clause(clause))
    if retained_attack_descriptor_for_clause(clause) is not None:
        consumer_ids.add(RETAINED_ATTACK_CONSUMER_ID)
    from warhammer40k_core.engine.catalog_attack_roll_auras import attack_roll_aura

    aura = attack_roll_aura(clause)
    if aura is not None:
        consumer_ids.add(f"catalog-ir:aura-{aura.roll_type}-roll-modifier")
    from warhammer40k_core.engine.formation_core_ability_grants import (
        formation_core_ability_grant,
    )

    if formation_core_ability_grant(clause) is not None:
        consumer_ids.add("catalog-ir:formation-core-ability-grant")
    from warhammer40k_core.engine.while_leading_rule_effects import while_leading_effect_kind

    leading_effect = while_leading_effect_kind(clause)
    if leading_effect is not None:
        consumer_ids.add(f"catalog-ir:while-leading:{leading_effect.value}")
    if clause_is_mustering_selection(clause):
        consumer_ids.add(CATALOG_IR_MUSTERING_SELECTION_CONSUMER_ID)
    if clause_is_conditional_lone_operative(clause):
        consumer_ids.add(CATALOG_IR_CONDITIONAL_LONE_OPERATIVE_CONSUMER_ID)
    if clause_is_stealth_aura(clause):
        consumer_ids.add(CATALOG_IR_STEALTH_AURA_CONSUMER_ID)
    if clause_is_passive_self_stealth(clause):
        consumer_ids.add(CATALOG_IR_PASSIVE_SELF_STEALTH_CONSUMER_ID)
    if clause_is_passive_self_defensive_hit_roll_modifier(clause):
        consumer_ids.add(CATALOG_IR_PASSIVE_SELF_DEFENSIVE_HIT_MODIFIER_CONSUMER_ID)
    if clause_is_passive_characteristic_modifier(clause):
        characteristic = Characteristic(
            _required_string(parameter_payload(clause.effects[0].parameters), "characteristic")
        )
        consumer_ids.add(f"catalog-ir:{characteristic.value}-characteristic-modifier")
    if clause_is_completed_charge_weapon_characteristic_modifier(clause):
        weapon_characteristic = _required_string(
            parameter_payload(clause.effects[0].parameters), "characteristic"
        )
        consumer_ids.add(f"catalog-ir:{weapon_characteristic}-characteristic-modifier")
    if clause_is_passive_invulnerable_save_set(clause):
        consumer_ids.add(CATALOG_IR_INVULNERABLE_SAVE_CHARACTERISTIC_QUERY_CONSUMER_ID)
    if allocated_attack_damage_modifier_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_ALLOCATED_ATTACK_DAMAGE_MODIFIER_CONSUMER_ID)
    from warhammer40k_core.engine.catalog_scoped_attack_rerolls import scoped_attack_reroll

    passive_attack_reroll = passive_hit_reroll_descriptor_for_clause(
        clause
    ) or scoped_attack_reroll(clause)
    if passive_attack_reroll is not None:
        consumer_ids.add(
            CATALOG_IR_PASSIVE_HIT_REROLL_CONSUMER_ID
            if passive_attack_reroll.roll_type == "hit"
            else CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID
        )
    conditional_attack_rerolls = conditional_attack_reroll_descriptor_for_clause(clause)
    if conditional_attack_rerolls is not None:
        consumer_by_roll_type = {
            "hit_roll": CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID,
            "wound_roll": CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID,
            "damage_roll": CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID,
        }
        consumer_ids.update(
            consumer_by_roll_type[roll_type] for roll_type in conditional_attack_rerolls.roll_types
        )
    if (
        movement_action_grant_descriptor_for_clause(clause) is not None
        or random_movement_attack_boost_descriptor_for_clause(clause) is not None
    ):
        consumer_ids.add(CATALOG_IR_MOVEMENT_ACTION_GRANT_CONSUMER_ID)
    if charged_melee_weapon_characteristic_aura_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_CONSUMER_ID)
    conditional_leader_grant = conditional_leader_ability_grant_descriptor_for_clause(clause)
    if conditional_leader_grant is not None:
        consumer_ids.add(
            CATALOG_IR_CONDITIONAL_LEADER_ABILITY_CONSUMER_IDS[conditional_leader_grant.ability]
        )
    conditional_not_leading_grant = conditional_not_leading_ability_grant_descriptor_for_clause(
        clause
    )
    if conditional_not_leading_grant is not None:
        if conditional_not_leading_grant.ability != "fights_first":
            raise GameLifecycleError("Conditional not-leading ability consumer drifted.")
        consumer_ids.add(CATALOG_IR_CONDITIONAL_NOT_LEADING_FIGHTS_FIRST_CONSUMER_ID)
    if conditional_leading_roll_reroll_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_AGILE_MANOEUVRE_ROLL_REROLL_CONSUMER_ID)
    if faction_resource_refund_roll_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_FACTION_RESOURCE_REFUND_ROLL_CONSUMER_ID)
    if conditional_leading_fixed_advance_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_FIXED_ADVANCE_CONSUMER_ID)
    if conditional_leading_weapon_range_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_WEAPON_RANGE_MODIFIER_CONSUMER_ID)
    if conditional_leading_charge_after_movement_action_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_CHARGE_AFTER_MOVEMENT_ACTION_CONSUMER_ID)
    if movement_target_pair_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_MOVEMENT_TARGET_PAIR_CONSUMER_ID)
    if clause_is_phase_end_self_healing(clause):
        consumer_ids.add(CATALOG_IR_PHASE_END_SELF_HEALING_CONSUMER_ID)
    if command_restoration_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_COMMAND_RESTORATION_CONSUMER_ID)
    if charge_after_movement_actions_descriptor_for_clause(clause) is not None:
        for effect in clause.effects:
            ability = parameter_payload(effect.parameters).get("ability")
            if ability == "can_advance_and_charge":
                consumer_ids.add("catalog-ir:can-advance-and-charge")
            elif ability == "can_fall_back_and_charge":
                consumer_ids.add("catalog-ir:can-fallback-and-charge")
    if clause_is_first_failed_save_damage_replacement(clause):
        consumer_ids.add(CATALOG_IR_FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_CONSUMER_ID)
    if conditional_invulnerable_save_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_INVULNERABLE_SAVE_CHARACTERISTIC_QUERY_CONSUMER_ID)
    proximity_descriptor = conditional_proximity_effects_descriptor_for_clause(clause)
    if proximity_descriptor is not None:
        consumer_ids.add(CATALOG_IR_LEADERSHIP_CHARACTERISTIC_QUERY_CONSUMER_ID)
        if proximity_descriptor.hit_roll_delta is not None:
            consumer_ids.add(CATALOG_IR_LEADING_UNIT_HIT_ROLL_MODIFIER_CONSUMER_ID)
        for characteristic, _delta in proximity_descriptor.weapon_characteristic_deltas:
            token = characteristic.value.replace("_", "-")
            consumer_ids.add(f"catalog-ir:{token}-characteristic-modifier")
    if fight_on_death_descriptor_for_clause(clause) is not None:
        consumer_ids.add(CATALOG_IR_FIGHT_ON_DEATH_SOURCE_CONSUMER_ID)
    if clause_is_fight_selected_weapon_ability_choice(clause):
        consumer_ids.add(CATALOG_IR_FIGHT_SELECTED_WEAPON_ABILITY_CHOICE_CONSUMER_ID)
        consumer_ids.add(CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID)
        for effect in clause.effects:
            ability = weapon_keyword_from_token(
                _required_string(parameter_payload(effect.parameters), "weapon_ability")
            )
            token = ability.value.lower().replace("_", "-").replace(" ", "-")
            consumer_ids.add(f"catalog-ir:weapon-keyword-grant:{token}")
    if clause_is_fight_selected_critical_wound_threshold(clause):
        consumer_ids.add(CATALOG_IR_FIGHT_SELECTED_CRITICAL_WOUND_CONSUMER_ID)
    if clause_is_fight_end_failed_activation_model_destruction(clause):
        consumer_ids.add(CATALOG_IR_FIGHT_END_FAILED_ACTIVATION_MODEL_DESTRUCTION_CONSUMER_ID)
    if clause_is_charge_end_weapon_ability_grant(clause):
        consumer_ids.add(CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID)
        for effect in clause.effects:
            ability = weapon_keyword_from_token(
                _required_string(parameter_payload(effect.parameters), "weapon_ability")
            )
            token = ability.value.lower().replace("_", "-").replace(" ", "-")
            consumer_ids.add(f"catalog-ir:weapon-keyword-grant:{token}")
    if clause_is_half_range_weapon_ability_grant(clause):
        consumer_ids.add(CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID)
        ability = weapon_keyword_from_token(
            _required_string(
                parameter_payload(clause.effects[0].parameters),
                "weapon_ability",
            )
        )
        token = ability.value.lower().replace("_", "-").replace(" ", "-")
        consumer_ids.add(f"catalog-ir:weapon-keyword-grant:{token}")
    if clause_is_leading_unit_wound_roll_modifier(clause):
        consumer_ids.add(CATALOG_IR_LEADING_UNIT_WOUND_ROLL_MODIFIER_CONSUMER_ID)
    if clause_is_defensive_strength_toughness_wound_modifier(clause):
        consumer_ids.add(CATALOG_IR_LEADING_UNIT_WOUND_ROLL_MODIFIER_CONSUMER_ID)
    if clause_is_leading_unit_hit_roll_modifier(clause):
        consumer_ids.add(CATALOG_IR_LEADING_UNIT_HIT_ROLL_MODIFIER_CONSUMER_ID)
    if attack_target_keyword_weapon_damage_keywords(clause):
        consumer_ids.add(CATALOG_IR_ALLOCATED_ATTACK_DAMAGE_MODIFIER_CONSUMER_ID)
    if (
        clause_is_consolidation_move_distance_modifier(clause)
        or conditional_fight_move_for_clause(clause) is not None
    ):
        consumer_ids.add(CATALOG_IR_FIGHT_ACTIVATION_MOVEMENT_DISTANCE_CONSUMER_ID)
    return tuple(sorted(consumer_ids))


def registered_consumer_ids() -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                LEADING_COVER_CONSUMER_ID,
                CATALOG_IR_MUSTERING_SELECTION_CONSUMER_ID,
                RETAINED_ATTACK_CONSUMER_ID,
                CATALOG_IR_CONDITIONAL_LONE_OPERATIVE_CONSUMER_ID,
                CATALOG_IR_STEALTH_AURA_CONSUMER_ID,
                CATALOG_IR_GRANTED_STEALTH_CONSUMER_ID,
                CATALOG_IR_FIGHT_SELECTED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
                CATALOG_IR_FIGHT_SELECTED_CRITICAL_WOUND_CONSUMER_ID,
                CATALOG_IR_FIGHT_END_FAILED_ACTIVATION_MODEL_DESTRUCTION_CONSUMER_ID,
                CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
                CATALOG_IR_LEADING_UNIT_WOUND_ROLL_MODIFIER_CONSUMER_ID,
                CATALOG_IR_LEADING_UNIT_HIT_ROLL_MODIFIER_CONSUMER_ID,
                "catalog-ir:formation-core-ability-grant",
                "catalog-ir:aura-hit-roll-modifier",
                "catalog-ir:aura-wound-roll-modifier",
                CATALOG_IR_FIGHT_ACTIVATION_MOVEMENT_DISTANCE_CONSUMER_ID,
                CATALOG_IR_INVULNERABLE_SAVE_CHARACTERISTIC_QUERY_CONSUMER_ID,
                CATALOG_IR_ALLOCATED_ATTACK_DAMAGE_MODIFIER_CONSUMER_ID,
                CATALOG_IR_PASSIVE_HIT_REROLL_CONSUMER_ID,
                CATALOG_IR_FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_CONSUMER_ID,
                CATALOG_IR_FIGHT_ON_DEATH_SOURCE_CONSUMER_ID,
                CATALOG_IR_LEADERSHIP_CHARACTERISTIC_QUERY_CONSUMER_ID,
                CATALOG_IR_BALLISTIC_SKILL_CHARACTERISTIC_MODIFIER_CONSUMER_ID,
                CATALOG_IR_WEAPON_SKILL_CHARACTERISTIC_MODIFIER_CONSUMER_ID,
                CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID,
                CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID,
                CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID,
                CATALOG_IR_MOVEMENT_ACTION_GRANT_CONSUMER_ID,
                CATALOG_IR_CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_CONSUMER_ID,
                CATALOG_IR_AGILE_MANOEUVRE_ROLL_REROLL_CONSUMER_ID,
                CATALOG_IR_FACTION_RESOURCE_REFUND_ROLL_CONSUMER_ID,
                CATALOG_IR_FIXED_ADVANCE_CONSUMER_ID,
                CATALOG_IR_WEAPON_RANGE_MODIFIER_CONSUMER_ID,
                CATALOG_IR_CHARGE_AFTER_MOVEMENT_ACTION_CONSUMER_ID,
                CATALOG_IR_MOVEMENT_TARGET_PAIR_CONSUMER_ID,
                CATALOG_IR_COMMAND_RESTORATION_CONSUMER_ID,
                CATALOG_IR_PHASE_END_SELF_HEALING_CONSUMER_ID,
                CATALOG_IR_CONDITIONAL_NOT_LEADING_FIGHTS_FIRST_CONSUMER_ID,
                CATALOG_IR_COMMAND_END_STICKY_OBJECTIVE_CONSUMER_ID,
                CATALOG_IR_MODEL_MATERIALIZATION_CONSUMER_ID,
                *CATALOG_IR_CONDITIONAL_LEADER_ABILITY_CONSUMER_IDS.values(),
            }
        )
    )


def clause_is_mustering_selection(clause: RuleClause) -> bool:
    if not clause.is_supported or clause.trigger is None or clause.target is None:
        return False
    if clause.trigger.kind is not RuleTriggerKind.SETUP:
        return False
    if parameter_payload(clause.trigger.parameters).get("timing_window") != "army_mustering":
        return False
    if clause.target.kind is not RuleTargetKind.THIS_MODEL or len(clause.effects) != 1:
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.MUSTERING_SELECTION:
        return False
    parameters = parameter_payload(effect.parameters)
    options = parameters.get("selection_option_ids")
    return (
        parameters.get("required") is True
        and type(options) is tuple
        and bool(options)
        and all(type(option) is str and bool(option) for option in options)
    )


def clause_is_passive_characteristic_modifier(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or len(clause.effects) != 1
    ):
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC:
        return False
    parameters = parameter_payload(effect.parameters)
    try:
        characteristic = Characteristic(_required_string(parameters, "characteristic"))
    except ValueError:
        return False
    if characteristic not in {
        Characteristic.ATTACKS,
        Characteristic.MOVEMENT,
        Characteristic.STRENGTH,
        Characteristic.TOUGHNESS,
    }:
        return False
    if type(parameters.get("delta")) is not int:
        return False
    return any(
        condition.kind is RuleConditionKind.KEYWORD_GATE
        and type(parameter_payload(condition.parameters).get("required_keyword")) is str
        for condition in clause.conditions
    )


def attack_target_keyword_weapon_damage_keywords(clause: RuleClause) -> tuple[str, ...]:
    """Recognize a source-unit damage modifier gated by the attacked unit's keywords."""
    if (
        not clause.is_supported
        or clause.template_id != CHARACTERISTIC_MODIFIER_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {"subject": "this_unit", "timing_window": "attack_sequence"}
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"end": "phase_end"}
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return ()
    (condition,) = clause.conditions
    (effect,) = clause.effects
    gate = parameter_payload(condition.parameters)
    parameters = parameter_payload(effect.parameters)
    keywords = gate.get("required_keyword_any")
    if (
        condition.kind is not RuleConditionKind.KEYWORD_GATE
        or set(gate) != {"gate_subject", "required_keyword_any"}
        or gate.get("gate_subject") != "attack_target"
        or type(keywords) is not tuple
        or not all(type(keyword) is str and keyword for keyword in keywords)
        or effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC
        or set(parameters) != {"characteristic", "delta", "weapon_scope"}
        or parameters.get("characteristic") != Characteristic.DAMAGE.value
        or type(parameters.get("delta")) is not int
        or parameters.get("weapon_scope") not in {"melee", "ranged", "all"}
    ):
        return ()
    return tuple(canonical_keyword_token(keyword) for keyword in keywords)


def clause_is_completed_charge_weapon_characteristic_modifier(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.template_id != CHARACTERISTIC_MODIFIER_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {
            "edge": "after",
            "phase": "charge",
            "subject": "this_unit",
            "timing_window": "charge_move_end",
        }
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"endpoint": "turn", "boundary": "end"}
        or clause.conditions
        or len(clause.effects) != 1
    ):
        return False
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    return (
        effect.kind is RuleEffectKind.MODIFY_CHARACTERISTIC
        and set(parameters) == {"characteristic", "delta", "weapon_scope"}
        and parameters["weapon_scope"] == "melee"
        and parameters["characteristic"]
        in {
            Characteristic.ATTACKS.value,
            Characteristic.STRENGTH.value,
            Characteristic.DAMAGE.value,
            Characteristic.ARMOR_PENETRATION.value,
        }
        and type(parameters["delta"]) is int
        and parameters["delta"] != 0
    )


def clause_is_passive_invulnerable_save_set(clause: RuleClause) -> bool:
    return invulnerable_save_descriptor_for_clause(clause) is not None


def clause_is_passive_hit_reroll(clause: RuleClause) -> bool:
    return passive_hit_reroll_descriptor_for_clause(clause) is not None


def clause_is_first_failed_save_damage_replacement(clause: RuleClause) -> bool:
    return first_failed_save_damage_replacement_descriptor_for_clause(clause) is not None


def clause_is_conditional_lone_operative(clause: RuleClause) -> bool:
    if not _is_while_condition_ability_grant(clause, ability="lone_operative"):
        return False
    return any(
        condition.kind is RuleConditionKind.DISTANCE_PREDICATE
        and parameter_payload(condition.parameters).get("predicate") == "within"
        and parameter_payload(condition.parameters).get("object_kind") == "unit"
        and type(parameter_payload(condition.parameters).get("distance_inches")) in {int, float}
        and parameter_payload(condition.parameters).get("allegiance") == "friendly"
        and type(parameter_payload(condition.parameters).get("required_keyword_sequence")) is tuple
        for condition in clause.conditions
    )


def clause_is_stealth_aura(clause: RuleClause) -> bool:
    if not _is_while_condition_ability_grant(clause, ability="stealth"):
        return False
    return (
        clause.template_id is not None
        and clause.target is not None
        and clause.target.kind is RuleTargetKind.AURA_UNITS
        and parameter_payload(clause.target.parameters).get("allegiance") == "friendly"
        and any(condition.kind is RuleConditionKind.AURA for condition in clause.conditions)
    )


def clause_is_granted_stealth_effect(clause: RuleClause) -> bool:
    conditional = conditional_leader_ability_grant_descriptor_for_clause(clause)
    if conditional is not None:
        return conditional.ability == "stealth"
    return (
        clause.is_supported
        and clause.target is not None
        and clause.target.kind in {RuleTargetKind.SELECTED_TARGET, RuleTargetKind.SELECTED_UNIT}
        and clause.duration is not None
        and len(clause.effects) == 1
        and clause.effects[0].kind is RuleEffectKind.GRANT_ABILITY
        and parameter_payload(clause.effects[0].parameters).get("ability") == "stealth"
    )


def clause_is_passive_self_stealth(clause: RuleClause) -> bool:
    return (
        clause.is_supported
        and clause.template_id == "phase17p:passive-self-ability-grant"
        and clause.trigger is None
        and not clause.conditions
        and clause.target is not None
        and clause.target.kind is RuleTargetKind.THIS_UNIT
        and not clause.target.parameters
        and clause.duration is not None
        and clause.duration.kind is RuleDurationKind.WHILE_CONDITION_TRUE
        and not clause.duration.parameters
        and len(clause.effects) == 1
        and clause.effects[0].kind is RuleEffectKind.GRANT_ABILITY
        and parameter_payload(clause.effects[0].parameters)
        == {
            "ability": "stealth",
            "target_scope": "this_unit",
        }
    )


def clause_is_passive_self_defensive_hit_roll_modifier(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.template_id != "phase17p:passive-self-defensive-hit-roll-modifier"
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters)
        != {
            "attack_kind": "melee",
            "attack_role": "target",
            "roll_type": "hit",
            "timing_window": "attack_sequence.hit",
        }
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or len(clause.effects) != 1
    ):
        return False
    return clause.effects[0].kind is RuleEffectKind.MODIFY_DICE_ROLL and parameter_payload(
        clause.effects[0].parameters
    ) == {
        "attack_role": "target",
        "delta": -1,
        "roll_type": "hit",
        "weapon_scope": "melee",
    }


def clause_is_fight_selected_weapon_ability_choice(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or len(clause.effects) < 2
    ):
        return False
    trigger = parameter_payload(clause.trigger.parameters)
    duration = parameter_payload(clause.duration.parameters)
    if trigger.get("phase") != "fight" or trigger.get("timing_window") != "selected_to_fight":
        return False
    if duration.get("endpoint") != "phase" or duration.get("boundary") != "end":
        return False
    groups: set[str] = set()
    option_ids: set[str] = set()
    for effect in clause.effects:
        if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
            return False
        parameters = parameter_payload(effect.parameters)
        if parameters.get("selection_kind") != "select_one":
            return False
        group_id = parameters.get("selection_group_id")
        option_id = parameters.get("selection_option_id")
        if type(group_id) is not str or type(option_id) is not str:
            return False
        groups.add(group_id)
        option_ids.add(option_id)
        try:
            weapon_keyword_from_token(_required_string(parameters, "weapon_ability"))
        except WeaponProfileError:
            return False
    return len(groups) == 1 and len(option_ids) == len(clause.effects)


def clause_is_fight_selected_critical_wound_threshold(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED
        or parameter_payload(clause.trigger.parameters)
        != {
            "optional": True,
            "phase": "fight",
            "timing_window": "selected_to_fight",
        }
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"boundary": "end", "endpoint": "phase"}
        or len(clause.effects) != 1
    ):
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    threshold = parameters.get("critical_threshold")
    return (
        set(parameters)
        == {
            "attack_role",
            "critical_threshold",
            "roll_type",
            "status",
        }
        and parameters.get("attack_role") == "attacker"
        and type(threshold) is int
        and 2 <= threshold <= 6
        and parameters.get("roll_type") == "wound"
        and parameters.get("status") == "critical_wound_threshold"
    )


def clause_is_fight_end_failed_activation_model_destruction(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters) != {"edge": "end", "phase": "fight"}
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.IMMEDIATE
        or clause.duration.parameters
        or len(clause.effects) != 1
    ):
        return False
    constraints = {
        parameter_payload(condition.parameters).get("constraint")
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.TARGET_CONSTRAINT
    }
    if (
        constraints
        != {
            "source_effect_activated_this_phase",
            "no_enemy_model_destroyed_by_this_unit_attacks_this_phase",
        }
        or len(clause.conditions) != 2
    ):
        return False
    effect = clause.effects[0]
    return effect.kind is RuleEffectKind.DESTROY_MODEL and parameter_payload(effect.parameters) == {
        "destroy_count": 1,
        "selection_policy": "controlling_player",
        "target_scope": "one_model_in_this_unit",
    }


def clause_is_leading_unit_wound_roll_modifier(clause: RuleClause) -> bool:
    return _clause_is_leading_unit_roll_modifier(clause, roll_tokens={"wound", "wound_roll"})


def clause_is_defensive_strength_toughness_wound_modifier(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.template_id != "phase17p:defensive-strength-toughness-wound-modifier"
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters)
        != {
            "attack_kind": "ranged",
            "attack_role": "target",
            "timing_window": "attack_sequence.wound",
        }
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or len(clause.effects) != 1
    ):
        return False
    effect = clause.effects[0]
    return effect.kind is RuleEffectKind.MODIFY_DICE_ROLL and parameter_payload(
        effect.parameters
    ) == {
        "attack_role": "target",
        "delta": -1,
        "roll_type": "wound",
        "target_constraint": "attack_strength_greater_than_target_toughness",
        "weapon_scope": "ranged",
    }


def clause_is_leading_unit_hit_roll_modifier(clause: RuleClause) -> bool:
    return _clause_is_leading_unit_roll_modifier(clause, roll_tokens={"hit", "hit_roll"})


def _clause_is_leading_unit_roll_modifier(
    clause: RuleClause,
    *,
    roll_tokens: set[str],
) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or len(clause.effects) != 1
    ):
        return False
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    if trigger_parameters.get("roll_type") not in roll_tokens:
        return False
    if not any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship") == "this_model_leading_unit"
        for condition in clause.conditions
    ):
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("roll_type") in roll_tokens
        and parameters.get("attack_role") == "attacker"
        and type(parameters.get("delta")) is int
    )


def clause_is_consolidation_move_distance_modifier(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or len(clause.effects) != 1
    ):
        return False
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    if (
        trigger_parameters.get("edge") != "during"
        or trigger_parameters.get("phase") != "fight"
        or trigger_parameters.get("timing_window") != "consolidate_move"
        or trigger_parameters.get("subject") != "this_unit"
        or trigger_parameters.get("movement_mode") != "consolidate"
    ):
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.MODIFY_MOVE_DISTANCE:
        return False
    parameters = parameter_payload(effect.parameters)
    distance = parameters.get("distance_inches")
    replaced = parameters.get("replaced_distance_inches")
    return (
        parameters.get("movement_mode") == "consolidate"
        and parameters.get("operation") == "set_maximum"
        and _is_positive_number(distance)
        and _is_positive_number(replaced)
    )


def clause_is_charge_end_weapon_ability_grant(clause: RuleClause) -> bool:
    if clause.template_id != "charge-end:model-weapon-ability":
        return clause_is_charge_end_leading_unit_weapon_ability_grant(clause)
    if (
        not clause.is_supported
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {"edge": "after", "subject": "this_model", "timing_window": "charge_move_end"}
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"boundary": "end", "endpoint": "turn"}
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.GRANT_WEAPON_ABILITY
    ):
        return False
    parameters = parameter_payload(clause.effects[0].parameters)
    ids = parameters.get("weapon_profile_ids")
    ability = parameters.get("weapon_ability")
    if (
        set(parameters) != {"weapon_profile_ids", "weapon_ability"}
        or not isinstance(ids, tuple)
        or not ids
        or not all(type(key) is str and key.strip() for key in ids)
        or len(set(ids)) != len(ids)
        or type(ability) is not str
    ):
        return False
    try:
        weapon_keyword_from_token(ability)
    except WeaponProfileError:
        return False
    return True


def clause_is_charge_end_leading_unit_weapon_ability_grant(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or len(clause.effects) != 1
    ):
        return False
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    duration_parameters = parameter_payload(clause.duration.parameters)
    if (
        trigger_parameters.get("edge") != "after"
        or trigger_parameters.get("phase") != "charge"
        or trigger_parameters.get("timing_window") != "charge_move_end"
        or trigger_parameters.get("subject") != "that_unit"
        or duration_parameters.get("endpoint") != "turn"
        or duration_parameters.get("boundary", "end") != "end"
    ):
        return False
    if not any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship") == "this_model_leading_unit"
        for condition in clause.conditions
    ):
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return False
    parameters = parameter_payload(effect.parameters)
    if parameters.get("target_scope") != "models_in_selected_unit":
        return False
    if not (
        type(parameters.get("weapon_name")) is str
        or type(parameters.get("weapon_names")) is tuple
        or parameters.get("weapon_scope") in {"all", "melee", "ranged"}
    ):
        return False
    try:
        weapon_keyword_from_token(_required_string(parameters, "weapon_ability"))
    except WeaponProfileError:
        return False
    return True


def clause_is_half_range_weapon_ability_grant(clause: RuleClause) -> bool:
    if (
        not clause.is_supported
        or clause.template_id != "phase17p:half-range-weapon-ability-grant"
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return False
    condition = clause.conditions[0]
    if condition.kind is not RuleConditionKind.DISTANCE_PREDICATE or parameter_payload(
        condition.parameters
    ) != {
        "predicate": "within_half_range",
        "range_reference": "weapon_range",
        "subject": "target_unit",
    }:
        return False
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return False
    parameters = parameter_payload(effect.parameters)
    if (
        parameters.get("attack_role") != "attacker"
        or parameters.get("weapon_scope") != "ranged"
        or parameters.get("weapon_ability_value") != 1
    ):
        return False
    try:
        return (
            weapon_keyword_from_token(_required_string(parameters, "weapon_ability")).value
            == "Sustained Hits"
        )
    except WeaponProfileError:
        return False


def _is_while_condition_ability_grant(clause: RuleClause, *, ability: str) -> bool:
    if (
        not clause.is_supported
        or clause.trigger is not None
        or clause.target is None
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or len(clause.effects) != 1
    ):
        return False
    effect = clause.effects[0]
    return (
        effect.kind is RuleEffectKind.GRANT_ABILITY
        and parameter_payload(effect.parameters).get("ability") == ability
    )


def _required_string(parameters: Mapping[str, object], key: str) -> str:
    value = parameters.get(key)
    if type(value) is not str or not value:
        raise GameLifecycleError(f"Datasheet RuleIR {key} must be a non-empty string.")
    return value


def _is_positive_number(value: object) -> bool:
    if type(value) is int:
        return value > 0
    if type(value) is float:
        return value > 0
    return False
