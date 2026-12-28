from __future__ import annotations

from dataclasses import dataclass

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.core.validation import canonical_keyword_token
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import REROLL_PERMISSION_TEMPLATE_ID

ALLOCATED_ATTACK_DAMAGE_MODIFIER_TEMPLATE_ID = (
    "phase17c:allocated-attack-damage-characteristic-modifier"
)
CHARACTERISTIC_SET_TEMPLATE_ID = "phase17c:characteristic-set"
CONDITIONAL_OBJECTIVE_HIT_REROLL_TEMPLATE_ID = "phase17c:conditional-objective-hit-reroll"
CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID = "phase17n:conditional-objective-wound-reroll"
PASSIVE_MODEL_CHARACTERISTIC_SET_TEMPLATE_ID = "phase17c:passive-model-characteristic-set"
FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_TEMPLATE_ID = "phase17c:first-failed-save-damage-replacement"
CONDITIONAL_MODEL_FIGHT_ON_DEATH_TEMPLATE_ID = "phase17c:conditional-model-fight-on-death"
CONDITIONAL_RANGED_INVULNERABLE_SAVE_TEMPLATE_ID = "phase17c:conditional-ranged-invulnerable-save"
CONDITIONAL_MELEE_INVULNERABLE_SAVE_TEMPLATE_ID = "phase17c:conditional-melee-invulnerable-save"
CONDITIONAL_RANGED_ATTACK_FULL_REROLLS_TEMPLATE_ID = (
    "phase17l:conditional-ranged-attack-full-rerolls"
)
CONDITIONAL_TARGET_KEYWORD_ATTACK_REROLLS_TEMPLATE_ID = (
    "phase17k:conditional-target-keyword-attack-rerolls"
)
OPTIONAL_NORMAL_MOVE_GRANT_TEMPLATE_ID = (
    "phase17l:optional-normal-move-characteristic-set-and-phase-end-risk"
)
OPTIONAL_PRE_NORMAL_MOVE_RANDOM_MODIFIERS_TEMPLATE_ID = (
    "phase17p:optional-pre-normal-move-random-characteristic-modifiers"
)
CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_TEMPLATE_ID = (
    "phase17p:charged-melee-weapon-characteristic-aura"
)
CONDITIONAL_LEADING_BODYGUARD_ABILITY_GRANT_TEMPLATE_ID = (
    "phase17m:conditional-leading-bodyguard-ability-grant"
)
CONDITIONAL_NOT_LEADING_SELF_ABILITY_GRANT_TEMPLATE_ID = (
    "phase17k:conditional-not-leading-self-ability-grant"
)
AGILE_MANOEUVRE_ROLL_REROLL_TEMPLATE_ID = "phase17m:agile-manoeuvre-roll-reroll"
FACTION_RESOURCE_REFUND_ROLL_TEMPLATE_ID = "phase17m:faction-resource-refund-roll"
EXACT_DATASHEET_RUNTIME_TEMPLATE_IDS = frozenset(
    {
        ALLOCATED_ATTACK_DAMAGE_MODIFIER_TEMPLATE_ID,
        CONDITIONAL_OBJECTIVE_HIT_REROLL_TEMPLATE_ID,
        CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID,
        PASSIVE_MODEL_CHARACTERISTIC_SET_TEMPLATE_ID,
        FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_TEMPLATE_ID,
        CONDITIONAL_MODEL_FIGHT_ON_DEATH_TEMPLATE_ID,
        CONDITIONAL_RANGED_INVULNERABLE_SAVE_TEMPLATE_ID,
        CONDITIONAL_MELEE_INVULNERABLE_SAVE_TEMPLATE_ID,
        CONDITIONAL_RANGED_ATTACK_FULL_REROLLS_TEMPLATE_ID,
        CONDITIONAL_TARGET_KEYWORD_ATTACK_REROLLS_TEMPLATE_ID,
        OPTIONAL_NORMAL_MOVE_GRANT_TEMPLATE_ID,
        OPTIONAL_PRE_NORMAL_MOVE_RANDOM_MODIFIERS_TEMPLATE_ID,
        CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_TEMPLATE_ID,
        CONDITIONAL_LEADING_BODYGUARD_ABILITY_GRANT_TEMPLATE_ID,
        CONDITIONAL_NOT_LEADING_SELF_ABILITY_GRANT_TEMPLATE_ID,
        AGILE_MANOEUVRE_ROLL_REROLL_TEMPLATE_ID,
        FACTION_RESOURCE_REFUND_ROLL_TEMPLATE_ID,
    }
)


@dataclass(frozen=True, slots=True)
class CatalogInvulnerableSaveDescriptor:
    target_number: int
    target_kind: RuleTargetKind

    requires_equipped_bearer: bool

    @property
    def requires_source_leading(self) -> bool:
        return self.target_kind is RuleTargetKind.SELECTED_UNIT


@dataclass(frozen=True, slots=True)
class CatalogAllocatedAttackDamageModifierDescriptor:
    delta: int
    target_kind: RuleTargetKind


@dataclass(frozen=True, slots=True)
class CatalogPassiveHitRerollDescriptor:
    attack_kind: str | None
    roll_type: str
    reroll_unmodified_value: int
    full_reroll_if_target_within_objective_range: bool
    mandatory_on_one: bool


@dataclass(frozen=True, slots=True)
class CatalogFirstFailedSaveDamageReplacementDescriptor:
    replacement_damage: int


@dataclass(frozen=True, slots=True)
class CatalogConditionalProximityEffectsDescriptor:
    distance_inches: float
    required_keyword_sequence: tuple[str, ...]
    characteristic: Characteristic
    characteristic_value: int
    hit_roll_delta: int | None
    weapon_characteristic_deltas: tuple[tuple[Characteristic, int], ...] = ()


@dataclass(frozen=True, slots=True)
class CatalogFightOnDeathDescriptor:
    trigger_roll_threshold: int
    trigger_roll_type: str
    requires_destroyed_by_melee_attack: bool
    requires_not_fought_this_phase: bool


@dataclass(frozen=True, slots=True)
class CatalogConditionalInvulnerableSaveDescriptor:
    target_number: int
    attack_kind: str


@dataclass(frozen=True, slots=True)
class CatalogConditionalAttackRerollDescriptor:
    attack_kind: str | None
    phase: str | None
    required_target_keywords: tuple[str, ...]
    roll_types: tuple[str, ...]
    source_scope: str


@dataclass(frozen=True, slots=True)
class CatalogMovementActionGrantDescriptor:
    movement_action: str
    movement_characteristic: int
    charge_forbidden: bool
    phase_end_roll_success_value: int
    mortal_wounds_per_success: int


@dataclass(frozen=True, slots=True)
class CatalogRandomMovementAttackBoostDescriptor:
    movement_action: str
    movement_bonus_expression: DiceExpression
    attacks_delta: int
    weapon_names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CatalogChargedMeleeWeaponCharacteristicAuraDescriptor:
    characteristic: Characteristic
    delta: int
    distance_inches: float
    required_keyword: str


@dataclass(frozen=True, slots=True)
class CatalogConditionalLeaderAbilityGrantDescriptor:
    ability: str
    required_bodyguard_keyword: str
    distance_inches: float | None = None


@dataclass(frozen=True, slots=True)
class CatalogConditionalNotLeadingAbilityGrantDescriptor:
    ability: str


@dataclass(frozen=True, slots=True)
class CatalogConditionalLeadingRollRerollDescriptor:
    roll_type: str


@dataclass(frozen=True, slots=True)
class CatalogFactionResourceRefundRollDescriptor:
    resource_kind: str
    amount: int
    roll_expression: str
    success_threshold: int


CatalogDatasheetRuntimeDescriptor = (
    CatalogInvulnerableSaveDescriptor
    | CatalogAllocatedAttackDamageModifierDescriptor
    | CatalogPassiveHitRerollDescriptor
    | CatalogFirstFailedSaveDamageReplacementDescriptor
    | CatalogConditionalProximityEffectsDescriptor
    | CatalogFightOnDeathDescriptor
    | CatalogConditionalInvulnerableSaveDescriptor
    | CatalogConditionalAttackRerollDescriptor
    | CatalogMovementActionGrantDescriptor
    | CatalogRandomMovementAttackBoostDescriptor
    | CatalogChargedMeleeWeaponCharacteristicAuraDescriptor
    | CatalogConditionalLeaderAbilityGrantDescriptor
    | CatalogConditionalNotLeadingAbilityGrantDescriptor
    | CatalogConditionalLeadingRollRerollDescriptor
    | CatalogFactionResourceRefundRollDescriptor
)


def clause_uses_exact_datasheet_runtime_template(clause: RuleClause) -> bool:
    return (
        clause.template_id in EXACT_DATASHEET_RUNTIME_TEMPLATE_IDS
        or _uses_model_keyword_rerolls(clause)
    )


def _uses_model_keyword_rerolls(clause: RuleClause) -> bool:
    # Keep the phase17c quarry and movement templates outside this exact shape.
    if clause.template_id != REROLL_PERMISSION_TEMPLATE_ID:
        return False
    trigger = parameter_payload(clause.trigger.parameters) if clause.trigger else {}
    return trigger in (_MODEL_MELEE_TRIGGER, _MODEL_PAIRED_TRIGGER, _MODEL_MELEE_WOUND_TRIGGER) or (
        clause.target is not None
        and clause.target.kind is RuleTargetKind.THIS_MODEL
        and any(
            c.kind is RuleConditionKind.TARGET_CONSTRAINT
            and parameter_payload(c.parameters) == _MODEL_MELEE_CONSTRAINT
            for c in clause.conditions
        )
        and any(c.kind is RuleConditionKind.KEYWORD_GATE for c in clause.conditions)
        and len(clause.effects) == 2
    )


_MODEL_PAIRED_TRIGGER = {
    "actor": "this_model",
    "roll_types": ("hit", "wound"),
    "timing_window": "attack_sequence.roll",
}
_MODEL_MELEE_WOUND_TRIGGER = {
    "actor": "this_model",
    "attack_kind": "melee",
    "roll_type": "wound",
    "timing_window": "attack_sequence.wound",
}
_MODEL_ATTACK_CONSTRAINT = {
    "relationship": "this_model_makes_attack",
    "gate_subject": "attack_target",
}
_MODEL_MELEE_TRIGGER = {**_MODEL_PAIRED_TRIGGER, "attack_kind": "melee"}
_MODEL_MELEE_CONSTRAINT = {**_MODEL_ATTACK_CONSTRAINT, "attack_kind": "melee"}


def exact_datasheet_runtime_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogDatasheetRuntimeDescriptor | None:
    invulnerable_save = invulnerable_save_descriptor_for_clause(clause)
    if invulnerable_save is not None:
        return invulnerable_save
    allocated_damage = allocated_attack_damage_modifier_descriptor_for_clause(clause)
    if allocated_damage is not None:
        return allocated_damage
    if clause.template_id in {
        CONDITIONAL_OBJECTIVE_HIT_REROLL_TEMPLATE_ID,
        CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID,
    }:
        return passive_hit_reroll_descriptor_for_clause(clause)
    if clause.template_id == PASSIVE_MODEL_CHARACTERISTIC_SET_TEMPLATE_ID:
        return invulnerable_save_descriptor_for_clause(clause)
    if clause.template_id == FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_TEMPLATE_ID:
        return first_failed_save_damage_replacement_descriptor_for_clause(clause)
    if clause.template_id == CONDITIONAL_MODEL_FIGHT_ON_DEATH_TEMPLATE_ID:
        return fight_on_death_descriptor_for_clause(clause)
    if clause.template_id in {
        CONDITIONAL_RANGED_INVULNERABLE_SAVE_TEMPLATE_ID,
        CONDITIONAL_MELEE_INVULNERABLE_SAVE_TEMPLATE_ID,
    }:
        return conditional_invulnerable_save_descriptor_for_clause(clause)
    if _uses_model_keyword_rerolls(clause) or clause.template_id in {
        CONDITIONAL_RANGED_ATTACK_FULL_REROLLS_TEMPLATE_ID,
        CONDITIONAL_TARGET_KEYWORD_ATTACK_REROLLS_TEMPLATE_ID,
    }:
        return conditional_attack_reroll_descriptor_for_clause(clause)
    if clause.template_id == OPTIONAL_NORMAL_MOVE_GRANT_TEMPLATE_ID:
        return movement_action_grant_descriptor_for_clause(clause)
    if clause.template_id == OPTIONAL_PRE_NORMAL_MOVE_RANDOM_MODIFIERS_TEMPLATE_ID:
        return random_movement_attack_boost_descriptor_for_clause(clause)
    if clause.template_id == CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_TEMPLATE_ID:
        return charged_melee_weapon_characteristic_aura_descriptor_for_clause(clause)
    if clause.template_id == CONDITIONAL_LEADING_BODYGUARD_ABILITY_GRANT_TEMPLATE_ID:
        return conditional_leader_ability_grant_descriptor_for_clause(clause)
    if clause.template_id == CONDITIONAL_NOT_LEADING_SELF_ABILITY_GRANT_TEMPLATE_ID:
        return conditional_not_leading_ability_grant_descriptor_for_clause(clause)
    if clause.template_id == AGILE_MANOEUVRE_ROLL_REROLL_TEMPLATE_ID:
        return conditional_leading_roll_reroll_descriptor_for_clause(clause)
    if clause.template_id == FACTION_RESOURCE_REFUND_ROLL_TEMPLATE_ID:
        return faction_resource_refund_roll_descriptor_for_clause(clause)
    proximity = conditional_proximity_effects_descriptor_for_clause(clause)
    if proximity is not None:
        return proximity
    return None


def conditional_leader_ability_grant_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalLeaderAbilityGrantDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != CONDITIONAL_LEADING_BODYGUARD_ABILITY_GRANT_TEMPLATE_ID
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or len(clause.conditions) != 2
        or len(clause.effects) != 1
    ):
        return None
    relationship_conditions = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.TARGET_CONSTRAINT
    )
    keyword_conditions = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.KEYWORD_GATE
    )
    if len(relationship_conditions) != 1 or len(keyword_conditions) != 1:
        return None
    relationship = parameter_payload(relationship_conditions[0].parameters)
    keyword_gate = parameter_payload(keyword_conditions[0].parameters)
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    ability = parameters.get("ability")
    required_keyword = keyword_gate.get("required_keyword")
    distance = parameters.get("distance_inches")
    if (
        relationship != {"relationship": "this_model_leading_unit"}
        or keyword_gate.get("gate_subject") != "bodyguard_unit"
        or set(keyword_gate) != {"gate_subject", "required_keyword"}
        or type(required_keyword) is not str
        or not required_keyword
        or effect.kind is not RuleEffectKind.GRANT_ABILITY
        or type(ability) is not str
        or ability not in {"fights_first", "infiltrators", "scouts", "stealth"}
        or parameters.get("target_scope") != "this_model"
    ):
        return None
    if ability == "scouts":
        if not isinstance(distance, int | float) or type(distance) is bool or distance <= 0:
            return None
        if set(parameters) != {"ability", "distance_inches", "target_scope"}:
            return None
        distance_inches: float | None = float(distance)
    else:
        if set(parameters) != {"ability", "target_scope"}:
            return None
        distance_inches = None
    return CatalogConditionalLeaderAbilityGrantDescriptor(
        ability=ability,
        required_bodyguard_keyword=canonical_keyword_token(required_keyword),
        distance_inches=distance_inches,
    )


def conditional_not_leading_ability_grant_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalNotLeadingAbilityGrantDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != CONDITIONAL_NOT_LEADING_SELF_ABILITY_GRANT_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {
            "edge": "start",
            "phase": "fight",
            "timing_window": "start_fight_phase",
        }
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"endpoint": "phase", "phase": "fight"}
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return None
    condition = clause.conditions[0]
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    if (
        condition.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(condition.parameters)
        != {"relationship": "this_model_not_leading_unit"}
        or effect.kind is not RuleEffectKind.GRANT_ABILITY
        or parameters != {"ability": "fights_first", "target_scope": "this_model"}
    ):
        return None
    return CatalogConditionalNotLeadingAbilityGrantDescriptor(ability="fights_first")


def conditional_leading_roll_reroll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalLeadingRollRerollDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != AGILE_MANOEUVRE_ROLL_REROLL_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or len(clause.effects) != 1
        or not _clause_has_leading_relationship(clause)
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    effect = clause.effects[0]
    effect_parameters = parameter_payload(effect.parameters)
    roll_type = trigger.get("roll_type")
    if (
        trigger.get("edge") != "after"
        or trigger.get("subject") != "selected_unit"
        or roll_type != "agile_manoeuvre_roll"
        or effect.kind is not RuleEffectKind.REROLL_PERMISSION
        or effect_parameters != {"roll_type": roll_type, "selection": "whole_roll"}
    ):
        return None
    return CatalogConditionalLeadingRollRerollDescriptor(roll_type="agile_manoeuvre_roll")


def faction_resource_refund_roll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogFactionResourceRefundRollDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != FACTION_RESOURCE_REFUND_ROLL_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or parameter_payload(clause.target.parameters)
        != {"relationship": "this_model_leading_unit"}
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.IMMEDIATE
        or clause.duration.parameters
        or len(clause.conditions) != 2
        or len(clause.effects) != 1
    ):
        return None
    relationship = clause.conditions[0]
    dice_gate = clause.conditions[1]
    if (
        relationship.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(relationship.parameters) != {"relationship": "this_model_leading_unit"}
        or dice_gate.kind is not RuleConditionKind.DICE_ROLL_GATE
        or parameter_payload(dice_gate.parameters)
        != {"comparison": "greater_than_or_equal", "threshold": 3}
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    if (
        trigger
        != {
            "edge": "after",
            "resource_kind": "battle_focus_token",
            "timing_window": "faction_resource_spent",
        }
        or effect.kind is not RuleEffectKind.MODIFY_FACTION_RESOURCE
        or parameters
        != {
            "amount": 1,
            "operation": "gain",
            "resource_kind": "battle_focus_token",
            "roll_expression": "D6",
            "success_threshold": 3,
        }
    ):
        return None
    return CatalogFactionResourceRefundRollDescriptor(
        resource_kind="battle_focus_token",
        amount=1,
        roll_expression="D6",
        success_threshold=3,
    )


@dataclass(frozen=True, slots=True)
class CatalogProtectionDescriptor:
    target: RuleTargetKind
    threshold: int
    psychic_only: bool
    mortal_wounds: bool = False
    requires_bearer: bool = False
    fight_kill_threshold: int | None = None


def catalog_protection_descriptor(clause: RuleClause) -> CatalogProtectionDescriptor | None:
    """Recognize exact scope combinations, never an unrestricted subset of a grant."""
    if (
        not clause.is_supported
        or clause.template_id != "phase17c:grant-ability"
        or clause.trigger is not None
        or clause.duration is not None
        or clause.target is None
        or clause.target.parameters
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.GRANT_ABILITY
    ):
        return None
    params = parameter_payload(clause.effects[0].parameters)
    threshold = params.get("threshold")
    if type(threshold) is not int or not 2 <= threshold <= 6:
        return None
    base = {"ability": "Feel No Pain", "threshold": threshold}
    psychic = {**base, "attack_condition": "psychic_attack"}
    target = clause.target.kind
    if target is RuleTargetKind.SELECTED_UNIT:
        if len(clause.conditions) != 1 or not _clause_has_leading_relationship(clause):
            return None
        replacement_key = "after_enemy_unit_destroyed_in_fight_until_battle_end"
        replacement = params.get(replacement_key)
        if (
            type(replacement) is int
            and 2 <= replacement <= 6
            and params == {**base, replacement_key: replacement}
        ):
            return CatalogProtectionDescriptor(
                target, threshold, psychic_only=False, fight_kill_threshold=replacement
            )
        if params in (base, psychic):
            return CatalogProtectionDescriptor(target, threshold, psychic_only=params == psychic)
    elif not clause.conditions:
        if target is RuleTargetKind.THIS_MODEL and params == psychic:
            return CatalogProtectionDescriptor(target, threshold, psychic_only=True)
        if target is RuleTargetKind.THIS_MODEL and params == {**psychic, "mortal_wounds": True}:
            return CatalogProtectionDescriptor(
                target, threshold, psychic_only=True, mortal_wounds=True, requires_bearer=True
            )
        if target is RuleTargetKind.THIS_MODEL and params == base:
            return CatalogProtectionDescriptor(
                target, threshold, psychic_only=False, requires_bearer=True
            )
        requires_bearer = params.get("requires_bearer") is True
        if requires_bearer:
            if target is not RuleTargetKind.THIS_UNIT:
                return None
            base["requires_bearer"] = True
            psychic["requires_bearer"] = True
        if target in (RuleTargetKind.THIS_UNIT, RuleTargetKind.THIS_MODEL) and params == {
            **base,
            "attack_condition": "mortal_only",
            "mortal_wounds": True,
        }:
            return CatalogProtectionDescriptor(
                target,
                threshold,
                psychic_only=False,
                mortal_wounds=True,
                requires_bearer=requires_bearer,
            )
        if target is RuleTargetKind.THIS_UNIT and params == {**psychic, "mortal_wounds": True}:
            return CatalogProtectionDescriptor(
                target,
                threshold,
                psychic_only=True,
                mortal_wounds=True,
                requires_bearer=requires_bearer,
            )
    return None


def _clause_has_leading_relationship(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters) == {"relationship": "this_model_leading_unit"}
        for condition in clause.conditions
    )


def movement_action_grant_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogMovementActionGrantDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != OPTIONAL_NORMAL_MOVE_GRANT_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.conditions
        or clause.duration is None
        or len(clause.effects) != 3
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    duration = parameter_payload(clause.duration.parameters)
    movement_effect, charge_effect, mortal_effect = clause.effects
    movement_parameters = parameter_payload(movement_effect.parameters)
    charge_parameters = parameter_payload(charge_effect.parameters)
    mortal_parameters = parameter_payload(mortal_effect.parameters)
    if (
        trigger
        != {
            "action": "normal_move",
            "owner": "active_player",
            "optional": True,
            "phase": "movement",
            "subject": "this_unit",
            "timing_window": "selected_to_make_movement_action",
        }
        or clause.duration.kind.value != "until_timing_endpoint"
        or duration != {"endpoint": "turn"}
        or movement_effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
        or movement_parameters
        != {
            "characteristic": "movement",
            "target_scope": "models_in_this_unit",
            "value": 24,
        }
        or charge_effect.kind is not RuleEffectKind.GRANT_ABILITY
        or charge_parameters != {"ability": "charge_forbidden", "target_scope": "this_unit"}
        or mortal_effect.kind is not RuleEffectKind.INFLICT_MORTAL_WOUNDS
        or mortal_parameters
        != {
            "damage_kind": "mortal_wounds",
            "mortal_wounds_expression": "1",
            "roll_count_scope": "each_model_in_this_unit_at_phase_end",
            "roll_expression": "D6",
            "success_values": ("1",),
            "target_scope": "this_unit",
            "timing_window": "end_of_phase",
        }
    ):
        return None
    return CatalogMovementActionGrantDescriptor(
        movement_action="normal_move",
        movement_characteristic=24,
        charge_forbidden=True,
        phase_end_roll_success_value=1,
        mortal_wounds_per_success=1,
    )


def random_movement_attack_boost_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogRandomMovementAttackBoostDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != OPTIONAL_PRE_NORMAL_MOVE_RANDOM_MODIFIERS_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters) != {"endpoint": "turn"}
        or len(clause.conditions) != 1
        or len(clause.effects) != 2
    ):
        return None
    if parameter_payload(clause.trigger.parameters) != {
        "action": "normal_move",
        "owner": "active_player",
        "optional": True,
        "phase": "movement",
        "subject": "this_model",
        "timing_window": "before_normal_move",
    }:
        return None
    frequency = clause.conditions[0]
    if frequency.kind is not RuleConditionKind.FREQUENCY_LIMIT or parameter_payload(
        frequency.parameters
    ) != {
        "activation_kind": "optional_ability_use",
        "max_uses": 1,
        "scope": "battle",
        "usage_subject": "this_model",
    }:
        return None
    movement_effect, attacks_effect = clause.effects
    movement_parameters = parameter_payload(movement_effect.parameters)
    attacks_parameters = parameter_payload(attacks_effect.parameters)
    weapon_names = attacks_parameters.get("weapon_names")
    if (
        movement_effect.kind is not RuleEffectKind.MODIFY_MOVE_DISTANCE
        or movement_parameters
        != {
            "characteristic": "movement",
            "operation": "add",
            "roll_expression": "2D6",
            "target_scope": "this_model",
        }
        or attacks_effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC
        or attacks_parameters.get("characteristic") != Characteristic.ATTACKS.value
        or attacks_parameters.get("delta") != 3
        or attacks_parameters.get("target_scope") != "this_model"
        or set(attacks_parameters)
        != {
            "characteristic",
            "delta",
            "target_scope",
            "weapon_names",
        }
        or type(weapon_names) is not tuple
        or not weapon_names
        or not all(type(name) is str and name for name in weapon_names)
    ):
        return None
    return CatalogRandomMovementAttackBoostDescriptor(
        movement_action="normal_move",
        movement_bonus_expression=DiceExpression(quantity=2, sides=6),
        attacks_delta=3,
        weapon_names=weapon_names,
    )


def charged_melee_weapon_characteristic_aura_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogChargedMeleeWeaponCharacteristicAuraDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != CHARGED_MELEE_WEAPON_CHARACTERISTIC_AURA_TEMPLATE_ID
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.AURA_UNITS
        or parameter_payload(clause.target.parameters)
        != {"allegiance": "friendly", "include_source_unit": True}
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or tuple(condition.kind for condition in clause.conditions)
        != (
            RuleConditionKind.AURA,
            RuleConditionKind.DISTANCE_PREDICATE,
            RuleConditionKind.KEYWORD_GATE,
        )
        or len(clause.effects) != 1
    ):
        return None
    aura_condition, distance_condition, keyword_condition = clause.conditions
    effect = clause.effects[0]
    distance_parameters = parameter_payload(distance_condition.parameters)
    keyword_parameters = parameter_payload(keyword_condition.parameters)
    effect_parameters = parameter_payload(effect.parameters)
    if (
        aura_condition.parameters
        or distance_parameters
        != {
            "distance_inches": 6,
            "object_kind": "unit",
            "object_reference": "this_model",
            "predicate": "within",
        }
        or keyword_parameters != {"required_keyword": "SLAANESH"}
        or effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC
        or effect_parameters
        != {
            "characteristic": Characteristic.ARMOR_PENETRATION.value,
            "delta": -1,
            "requires_charge_move_this_turn": True,
            "target_scope": "aura_units",
            "weapon_scope": "melee",
        }
    ):
        return None
    return CatalogChargedMeleeWeaponCharacteristicAuraDescriptor(
        characteristic=Characteristic.ARMOR_PENETRATION,
        delta=-1,
        distance_inches=6.0,
        required_keyword="SLAANESH",
    )


def conditional_attack_reroll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalAttackRerollDescriptor | None:
    if clause.template_id == REROLL_PERMISSION_TEMPLATE_ID:
        return _model_keyword_rerolls(clause)
    if clause.template_id == CONDITIONAL_TARGET_KEYWORD_ATTACK_REROLLS_TEMPLATE_ID:
        return _conditional_target_keyword_attack_reroll_descriptor_for_clause(clause)
    if (
        not clause.is_supported
        or clause.template_id != CONDITIONAL_RANGED_ATTACK_FULL_REROLLS_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 3
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    roll_types = trigger.get("roll_types")
    condition = clause.conditions[0]
    condition_parameters = parameter_payload(condition.parameters)
    required_keywords = condition_parameters.get("required_keywords")
    if (
        trigger.get("attack_kind") != "ranged"
        or trigger.get("owner") != "active_player"
        or trigger.get("phase") != "shooting"
        or trigger.get("subject") != "this_unit"
        or roll_types != ("hit", "wound", "damage")
        or condition.kind is not RuleConditionKind.KEYWORD_GATE
        or condition_parameters.get("gate_subject") != "target_unit"
        or condition_parameters.get("keyword_match") != "any"
        or required_keywords != ("MONSTER", "VEHICLE")
    ):
        return None
    effect_roll_types: list[str] = []
    for effect in clause.effects:
        parameters = parameter_payload(effect.parameters)
        roll_type = parameters.get("roll_type")
        if (
            effect.kind is not RuleEffectKind.REROLL_PERMISSION
            or parameters.get("selection") != "whole_roll"
            or roll_type not in {"hit_roll", "wound_roll", "damage_roll"}
            or set(parameters) != {"roll_type", "selection"}
        ):
            return None
        effect_roll_types.append(str(roll_type))
    if tuple(effect_roll_types) != ("hit_roll", "wound_roll", "damage_roll"):
        return None
    return CatalogConditionalAttackRerollDescriptor(
        attack_kind="ranged",
        phase="shooting",
        required_target_keywords=("MONSTER", "VEHICLE"),
        roll_types=tuple(effect_roll_types),
        source_scope="this_unit",
    )


def _model_keyword_rerolls(
    clause: RuleClause,
) -> CatalogConditionalAttackRerollDescriptor | None:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 2
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    melee = trigger != _MODEL_PAIRED_TRIGGER
    if trigger == _MODEL_MELEE_WOUND_TRIGGER:
        keywords: tuple[str, ...] = ("CHARACTER", "MONSTER")
        rolls: tuple[str, ...] = ("wound",)
    elif trigger in (_MODEL_MELEE_TRIGGER, _MODEL_PAIRED_TRIGGER):
        keywords = ("CHARACTER",)
        rolls = ("hit", "wound")
    else:
        return None
    keyword, constraint = clause.conditions
    if (
        keyword.kind is not RuleConditionKind.KEYWORD_GATE
        or parameter_payload(keyword.parameters)
        != {"gate_subject": "attack_target", "required_keyword_any": keywords}
        or constraint.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(constraint.parameters)
        != (_MODEL_MELEE_CONSTRAINT if melee else _MODEL_ATTACK_CONSTRAINT)
        or len(clause.effects) != len(rolls)
        or any(
            effect.kind is not RuleEffectKind.REROLL_PERMISSION
            or parameter_payload(effect.parameters) != {"roll_type": roll}
            for effect, roll in zip(clause.effects, rolls, strict=True)
        )
    ):
        return None
    return CatalogConditionalAttackRerollDescriptor(
        attack_kind="melee" if melee else None,
        phase=None,
        required_target_keywords=keywords,
        roll_types=tuple(f"{roll}_roll" for roll in rolls),
        source_scope="this_model",
    )


def _conditional_target_keyword_attack_reroll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalAttackRerollDescriptor | None:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters)
        != {
            "actor": "this_model",
            "roll_types": ("hit", "wound"),
            "timing_window": "attack_sequence",
        }
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 2
    ):
        return None
    condition = clause.conditions[0]
    if condition.kind is not RuleConditionKind.KEYWORD_GATE:
        return None
    condition_parameters = parameter_payload(condition.parameters)
    required_keywords = condition_parameters.get("required_keyword_any")
    if (
        condition_parameters.get("gate_subject") != "attack_target"
        or set(condition_parameters) != {"gate_subject", "required_keyword_any"}
        or type(required_keywords) is not tuple
        or not required_keywords
        or not all(type(keyword) is str and keyword for keyword in required_keywords)
    ):
        return None
    effect_roll_types: list[str] = []
    for effect in clause.effects:
        parameters = parameter_payload(effect.parameters)
        roll_type = parameters.get("roll_type")
        if (
            effect.kind is not RuleEffectKind.REROLL_PERMISSION
            or parameters.get("selection") != "whole_roll"
            or roll_type not in {"hit_roll", "wound_roll"}
            or set(parameters) != {"roll_type", "selection"}
        ):
            return None
        effect_roll_types.append(str(roll_type))
    if tuple(effect_roll_types) != ("hit_roll", "wound_roll"):
        return None
    return CatalogConditionalAttackRerollDescriptor(
        attack_kind=None,
        phase=None,
        required_target_keywords=tuple(
            canonical_keyword_token(keyword) for keyword in required_keywords
        ),
        roll_types=tuple(effect_roll_types),
        source_scope="this_model",
    )


def conditional_proximity_effects_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalProximityEffectsDescriptor | None:
    descriptor = _unit_proximity_roll_descriptor_for_clause(clause)
    if descriptor is not None:
        return descriptor
    return _model_proximity_weapon_descriptor_for_clause(clause)


def _unit_proximity_roll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalProximityEffectsDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != "phase17c:characteristic-set"
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters) != {"roll_type": "hit"}
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 2
    ):
        return None
    condition = clause.conditions[0]
    condition_parameters = parameter_payload(condition.parameters)
    required_keywords = condition_parameters.get("required_keyword_sequence")
    distance = condition_parameters.get("distance_inches")
    if (
        condition.kind is not RuleConditionKind.DISTANCE_PREDICATE
        or condition_parameters.get("predicate") != "within"
        or condition_parameters.get("negated") is not False
        or condition_parameters.get("object_allegiance") != "friendly"
        or condition_parameters.get("object_kind") != "model"
        or condition_parameters.get("object_quantity") != "one_or_more"
        or condition_parameters.get("subject") != "this_unit"
        or not isinstance(distance, int | float)
        or type(distance) is bool
        or distance <= 0
        or not isinstance(required_keywords, tuple)
        or not required_keywords
        or not all(type(keyword) is str and bool(keyword) for keyword in required_keywords)
    ):
        return None
    characteristic_effect, hit_effect = clause.effects
    characteristic_parameters = parameter_payload(characteristic_effect.parameters)
    hit_parameters = parameter_payload(hit_effect.parameters)
    raw_value = characteristic_parameters.get("value")
    hit_roll_delta = hit_parameters.get("delta")
    if (
        characteristic_effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
        or characteristic_parameters.get("characteristic") != Characteristic.LEADERSHIP.value
        or type(raw_value) is not str
        or not raw_value.endswith("+")
        or not raw_value[:-1].isdigit()
        or hit_effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL
        or hit_parameters.get("roll_type") != "hit"
        or type(hit_roll_delta) is not int
    ):
        return None
    value = int(raw_value[:-1])
    if not 2 <= value <= 8:
        return None
    return CatalogConditionalProximityEffectsDescriptor(
        distance_inches=float(distance),
        required_keyword_sequence=required_keywords,
        characteristic=Characteristic.LEADERSHIP,
        characteristic_value=value,
        hit_roll_delta=hit_roll_delta,
    )


def _model_proximity_weapon_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalProximityEffectsDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != "phase17c:characteristic-set"
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 3
    ):
        return None
    condition = clause.conditions[0]
    condition_parameters = parameter_payload(condition.parameters)
    required_keywords = condition_parameters.get("required_keyword_sequence")
    distance = condition_parameters.get("distance_inches")
    if (
        condition.kind is not RuleConditionKind.DISTANCE_PREDICATE
        or condition_parameters.get("predicate") != "within"
        or condition_parameters.get("negated") is not False
        or condition_parameters.get("object_allegiance") != "friendly"
        or condition_parameters.get("object_kind") != "model"
        or condition_parameters.get("object_quantity") != "one_or_more"
        or condition_parameters.get("subject") != "this_model"
        or not isinstance(distance, int | float)
        or type(distance) is bool
        or distance <= 0
        or not isinstance(required_keywords, tuple)
        or not required_keywords
        or not all(type(keyword) is str and bool(keyword) for keyword in required_keywords)
    ):
        return None
    weapon_deltas: list[tuple[Characteristic, int]] = []
    characteristic_value: int | None = None
    for effect in clause.effects:
        parameters = parameter_payload(effect.parameters)
        if effect.kind is RuleEffectKind.MODIFY_CHARACTERISTIC:
            characteristic_token = parameters.get("characteristic")
            delta = parameters.get("delta")
            if (
                parameters.get("target_scope") != "weapons_equipped_by_this_model"
                or characteristic_token
                not in {
                    Characteristic.BALLISTIC_SKILL.value,
                    Characteristic.WEAPON_SKILL.value,
                }
                or type(delta) is not int
                or delta == 0
            ):
                return None
            weapon_deltas.append((Characteristic(str(characteristic_token)), delta))
            continue
        raw_value = parameters.get("value")
        if (
            effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
            or parameters.get("characteristic") != Characteristic.LEADERSHIP.value
            or type(raw_value) is not str
            or not raw_value.endswith("+")
            or not raw_value[:-1].isdigit()
        ):
            return None
        characteristic_value = int(raw_value[:-1])
    if (
        characteristic_value is None
        or not 2 <= characteristic_value <= 8
        or tuple(characteristic for characteristic, _delta in weapon_deltas)
        != (Characteristic.BALLISTIC_SKILL, Characteristic.WEAPON_SKILL)
    ):
        return None
    return CatalogConditionalProximityEffectsDescriptor(
        distance_inches=float(distance),
        required_keyword_sequence=required_keywords,
        characteristic=Characteristic.LEADERSHIP,
        characteristic_value=characteristic_value,
        hit_roll_delta=None,
        weapon_characteristic_deltas=tuple(weapon_deltas),
    )


def fight_on_death_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogFightOnDeathDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != CONDITIONAL_MODEL_FIGHT_ON_DEATH_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.MODEL_DESTROYED
        or parameter_payload(clause.trigger.parameters)
        != {
            "destroyed_target": "this_model",
            "timing_window": "after_attacking_unit_finished_attacks",
        }
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 2
        or len(clause.effects) != 1
    ):
        return None
    conditions = {
        tuple(sorted(parameter_payload(condition.parameters).items()))
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.TARGET_CONSTRAINT
    }
    if conditions != {
        (
            ("attack_kind", "melee"),
            ("gate_subject", "destroyed_model"),
            ("relationship", "destroyed_by_attack"),
        ),
        (
            ("gate_subject", "destroyed_model"),
            ("relationship", "has_not_fought_this_phase"),
        ),
    }:
        return None
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    threshold = parameters.get("trigger_roll_threshold")
    roll_type = parameters.get("trigger_roll_type")
    if (
        effect.kind is not RuleEffectKind.GRANT_ABILITY
        or parameters.get("ability") != "fight_on_death"
        or parameters.get("optional") is not True
        or type(threshold) is not int
        or not 2 <= threshold <= 6
        or type(roll_type) is not str
        or not roll_type
    ):
        return None
    return CatalogFightOnDeathDescriptor(
        trigger_roll_threshold=threshold,
        trigger_roll_type=roll_type,
        requires_destroyed_by_melee_attack=True,
        requires_not_fought_this_phase=True,
    )


def conditional_invulnerable_save_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogConditionalInvulnerableSaveDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id
        not in {
            CONDITIONAL_RANGED_INVULNERABLE_SAVE_TEMPLATE_ID,
            CONDITIONAL_MELEE_INVULNERABLE_SAVE_TEMPLATE_ID,
        }
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return None
    condition = clause.conditions[0]
    attack_kind = (
        "melee"
        if clause.template_id == CONDITIONAL_MELEE_INVULNERABLE_SAVE_TEMPLATE_ID
        else "ranged"
    )
    if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT or parameter_payload(
        condition.parameters
    ) != {"attack_kind": attack_kind, "gate_subject": "incoming_attack"}:
        return None
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    value = parameters.get("value")
    if (
        effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
        or parameters.get("characteristic") != Characteristic.INVULNERABLE_SAVE.value
        or type(value) is not int
        or not 2 <= value <= 6
    ):
        return None
    return CatalogConditionalInvulnerableSaveDescriptor(
        target_number=value,
        attack_kind=attack_kind,
    )


def invulnerable_save_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogInvulnerableSaveDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id
        not in {
            PASSIVE_MODEL_CHARACTERISTIC_SET_TEMPLATE_ID,
            CHARACTERISTIC_SET_TEMPLATE_ID,
        }
        or clause.trigger is not None
        or clause.target is None
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.effects) != 1
    ):
        return None
    requires_bearer = False
    if clause.target.kind is RuleTargetKind.SELECTED_UNIT:
        if (
            clause.template_id != CHARACTERISTIC_SET_TEMPLATE_ID
            or len(clause.conditions) != 1
            or clause.conditions[0].kind is not RuleConditionKind.TARGET_CONSTRAINT
        ):
            return None
        condition = parameter_payload(clause.conditions[0].parameters)
        requires_bearer = condition == {"relationship": "bearer_leading_unit"}
        if not requires_bearer and condition != {"relationship": "this_model_leading_unit"}:
            return None
    elif clause.conditions or clause.target.kind not in {
        RuleTargetKind.THIS_MODEL,
        RuleTargetKind.THIS_UNIT,
    }:
        return None
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    value = parameters.get("value")
    if (
        effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
        or set(parameters) != {"characteristic", "value"}
        or parameters.get("characteristic") != Characteristic.INVULNERABLE_SAVE.value
        or type(value) is not int
        or not 2 <= value <= 6
    ):
        return None
    return CatalogInvulnerableSaveDescriptor(
        requires_equipped_bearer=requires_bearer,
        target_number=value,
        target_kind=clause.target.kind,
    )


def allocated_attack_damage_modifier_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogAllocatedAttackDamageModifierDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != ALLOCATED_ATTACK_DAMAGE_MODIFIER_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {
            "edge": "during",
            "subject": "incoming_attack",
            "timing_window": "attack_allocated",
        }
        or clause.target is None
        or clause.target.kind not in {RuleTargetKind.THIS_MODEL, RuleTargetKind.THIS_UNIT}
        or clause.target.parameters
        or clause.duration is not None
        or clause.conditions
        or len(clause.effects) != 1
    ):
        return None
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    delta = parameters.get("delta")
    if (
        effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC
        or parameters.get("characteristic") != Characteristic.DAMAGE.value
        or set(parameters) != {"characteristic", "delta"}
        or type(delta) is not int
        or delta >= 0
    ):
        return None
    return CatalogAllocatedAttackDamageModifierDescriptor(
        delta=delta, target_kind=clause.target.kind
    )


def passive_hit_reroll_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogPassiveHitRerollDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id
        not in {
            CONDITIONAL_OBJECTIVE_HIT_REROLL_TEMPLATE_ID,
            CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID,
        }
        or clause.trigger is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is not None
        or clause.conditions
        or len(clause.effects) != 1
    ):
        return None
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    reroll_value = parameters.get("reroll_unmodified_value")
    objective_upgrade = parameters.get("full_reroll_if_target_within_objective_range")
    expected_keys = {
        "full_reroll_if_target_within_objective_range",
        "reroll_unmodified_value",
        "roll_type",
    }
    attack_kind = parameters.get("attack_kind")
    mandatory_on_one = parameters.get("mandatory_on_one") is True
    if mandatory_on_one:
        if objective_upgrade is not True or reroll_value != 1:
            return None
        expected_keys.add("mandatory_on_one")
    elif clause.template_id == CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID:
        expected_keys.add("attack_kind")
    if (
        effect.kind is not RuleEffectKind.REROLL_PERMISSION
        or set(parameters) != expected_keys
        or parameters.get("roll_type") not in {"hit", "wound"}
        or (
            clause.template_id == CONDITIONAL_OBJECTIVE_HIT_REROLL_TEMPLATE_ID
            and parameters.get("roll_type") != "hit"
        )
        or (
            clause.template_id == CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID
            and parameters.get("roll_type") != "wound"
        )
        or (
            clause.template_id == CONDITIONAL_OBJECTIVE_WOUND_REROLL_TEMPLATE_ID
            and not mandatory_on_one
            and attack_kind != "melee"
        )
        or type(reroll_value) is not int
        or not 1 <= reroll_value <= 6
        or type(objective_upgrade) is not bool
    ):
        return None
    return CatalogPassiveHitRerollDescriptor(
        attack_kind=None if attack_kind is None else str(attack_kind),
        roll_type=str(parameters["roll_type"]),
        reroll_unmodified_value=reroll_value,
        full_reroll_if_target_within_objective_range=objective_upgrade,
        mandatory_on_one=mandatory_on_one,
    )


def first_failed_save_damage_replacement_descriptor_for_clause(
    clause: RuleClause,
) -> CatalogFirstFailedSaveDamageReplacementDescriptor | None:
    if (
        not clause.is_supported
        or clause.template_id != FIRST_FAILED_SAVE_DAMAGE_REPLACEMENT_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.effects) != 1
        or len(clause.conditions) != 1
    ):
        return None
    trigger = parameter_payload(clause.trigger.parameters)
    condition = clause.conditions[0]
    frequency = parameter_payload(condition.parameters)
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    if (
        trigger
        != {
            "outcome": "failed",
            "roll_type": "attack_sequence.save",
            "timing_window": "after_failed_saving_throw",
        }
        or condition.kind is not RuleConditionKind.FREQUENCY_LIMIT
        or frequency
        != {
            "activation_kind": "automatic_first_occurrence",
            "max_uses": 1,
            "scope": "turn",
            "usage_subject": "bearers_unit",
        }
        or effect.kind is not RuleEffectKind.SET_CHARACTERISTIC
        or parameters
        != {
            "attack_role": "defender",
            "characteristic": Characteristic.DAMAGE.value,
            "value": 0,
        }
    ):
        return None
    return CatalogFirstFailedSaveDamageReplacementDescriptor(replacement_damage=0)
