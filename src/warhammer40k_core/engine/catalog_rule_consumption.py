from __future__ import annotations

from warhammer40k_core.core.keyword_membership import keyword_inventory_contains
from warhammer40k_core.engine.catalog_named_weapon_profiles import (
    equipped_named_weapon_profile_ids,
)
from warhammer40k_core.engine.catalog_named_weapon_profiles import (
    weapon_name_match_token as _weapon_name_match_token,
)
from warhammer40k_core.engine.core_ability_materialization import (
    DEADLY_DEMISE_RANGE_INCHES as DEADLY_DEMISE_RANGE_INCHES,
)
from warhammer40k_core.engine.core_ability_materialization import (
    DEADLY_DEMISE_TRIGGER_ROLL_THRESHOLD as DEADLY_DEMISE_TRIGGER_ROLL_THRESHOLD,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _deadly_demise_mortal_wounds_payload as _deadly_demise_mortal_wounds_payload,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _deadly_demise_source_for_model as _deadly_demise_source_for_model,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _deadly_demise_source_payload as _deadly_demise_source_payload,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _feel_no_pain_source_for_model as _feel_no_pain_source_for_model,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _record_model_destruction_reaction_source as _record_model_destruction_reaction_source,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _record_model_feel_no_pain_source as _record_model_feel_no_pain_source,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _record_static_persisting_effect as _record_static_persisting_effect,
)
from warhammer40k_core.engine.core_ability_materialization import (
    _static_ability_started_battle_round as _static_ability_started_battle_round,
)
from warhammer40k_core.engine.core_ability_materialization import (
    record_core_deadly_demise_sources_for_unit as record_core_deadly_demise_sources_for_unit,
)
from warhammer40k_core.engine.core_ability_materialization import (
    record_core_feel_no_pain_sources_for_unit as record_core_feel_no_pain_sources_for_unit,
)
from warhammer40k_core.engine.core_ability_materialization import (
    record_core_fights_first_sources_for_unit as record_core_fights_first_sources_for_unit,
)

__all__ = (
    "_owner_player_id_for_unit",
    "_string_identifier",
    "_validate_game_state",
    "_validate_unit",
)

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.dice import (
    DiceExpression,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind, RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
    WeaponProfileError,
    canonical_weapon_keyword_tokens,
    weapon_keyword_from_token,
)
from warhammer40k_core.engine import (
    catalog_advance_eligibility_classification as _advance_eligibility,
)
from warhammer40k_core.engine import catalog_attack_condition_classification as _attack_conditions
from warhammer40k_core.engine import catalog_charge_roll_modifiers as _charge_modifiers
from warhammer40k_core.engine import catalog_command_point_support as _command_points
from warhammer40k_core.engine import catalog_conditional_charge_support as _conditional_charge
from warhammer40k_core.engine import catalog_contextual_status_consumption as _contextual
from warhammer40k_core.engine import catalog_datasheet_rule_support as _datasheet
from warhammer40k_core.engine import catalog_modifier_ignore as _modifier_ignore
from warhammer40k_core.engine import catalog_movement_transit as _t
from warhammer40k_core.engine import catalog_once_per_battle_support as _frequency
from warhammer40k_core.engine import catalog_post_shoot_status_descriptors as _status
from warhammer40k_core.engine import catalog_prebattle_redeploy as _prebattle_redeploy
from warhammer40k_core.engine import (
    catalog_reserve_arrival_restriction_classification as _reserve_restriction,
)
from warhammer40k_core.engine import catalog_rule_extension_support as _extensions
from warhammer40k_core.engine import catalog_rule_selected_target_classification as _st
from warhammer40k_core.engine import catalog_start_battle_keyword_choice_support as _keyword_choice
from warhammer40k_core.engine import catalog_triggered_movement_support as _triggered_move
from warhammer40k_core.engine import catalog_unit_move_completed_battle_shock_support as _ucbs
from warhammer40k_core.engine import rules_units as _rules_units
from warhammer40k_core.engine import unit_split_permissions as _unit_split
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilitySourceKind,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.advance_eligibility_hooks import (
    AdvanceEligibilityContext,
    AdvanceEligibilityGrant,
    AdvanceEligibilityHookBinding,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.attack_sequence import AttackSequence, AttackSequencePayload
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    AttackSequenceCompletedContext,
    AttackSequenceCompletedHookBinding,
    successful_hit_target_unit_ids_for_sequence,
)
from warhammer40k_core.engine.battlefield_presence import (
    battlefield_scenario_for_state,
    rules_unit_has_present_model,
)
from warhammer40k_core.engine.battlefield_state import (
    PlacementError,
)
from warhammer40k_core.engine.catalog_model_scope import scoped_roll_model_ids_for_effect
from warhammer40k_core.engine.catalog_tracked_target_weapon_grants import (
    CatalogWeaponKeywordGrant as CatalogWeaponKeywordGrant,
)
from warhammer40k_core.engine.catalog_tracked_target_weapon_grants import (
    catalog_weapon_grant_source_index_and_rules_unit,
    clause_is_tracked_target_weapon_grant,
    profile_with_catalog_weapon_keyword_grant,
    tracked_target_weapon_grant_applies,
    tracked_target_weapon_grant_from_clause,
)
from warhammer40k_core.engine.damage_allocation import (
    FeelNoPainAttackCondition,
    FeelNoPainSource,
    feel_no_pain_attack_condition_from_token,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle_validation import (
    validate_identifier as _validate_identifier,
)
from warhammer40k_core.engine.fall_back_hooks import (
    FallBackEligibilityContext,
    FallBackEligibilityGrant,
    FallBackEligibilityHookBinding,
)
from warhammer40k_core.engine.move_crossing_rule import (
    MoveCrossingRule,
    crossed_enemy_rules_units,
    move_crossing_rule,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.physical_engagement import (
    scenario_rules_units_are_physically_engaged,
)
from warhammer40k_core.engine.rules_unit_geometry import (
    present_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance
from warhammer40k_core.engine.unit_move_completed_hooks import (
    MoveCompletedDamageTiers,
    UnitMoveCompletedContext,
)
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

_clause_is_supported_post_shoot_hit_target_status_denial = (
    _status.clause_is_post_shoot_hit_target_status_denial
)
_effect_is_supported_status_denial = _status.effect_is_status_denial

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.healing import HealingEffect

CatalogMovementTransitPermission = _t.CatalogMovementTransitPermission
_is_movement_transit = _t.clause_is_supported_movement_transit_permission
_movement_mode_token = _t.movement_mode_token
_movement_transit_permissions_from_clause = _t.movement_transit_permissions_from_clause
_clause_grants_advance_eligibility = _advance_eligibility.clause_grants_advance_eligibility

CATALOG_IR_CHARGE_ROLL_CONSUMER_ID = "catalog-ir:charge-roll-modifier"
CATALOG_IR_LEADERSHIP_QUERY_CONSUMER_ID = "catalog-ir:leadership-characteristic-query"
CATALOG_IR_HIT_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:hit-roll-modifier"
CATALOG_IR_MINIMUM_UNMODIFIED_HIT_SUCCESS_CONSUMER_ID = "catalog-ir:minimum-unmodified-hit-success"
CATALOG_IR_WOUND_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:wound-roll-modifier"
CATALOG_IR_SAVE_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:save-roll-modifier"
CATALOG_IR_INVULNERABLE_SAVE_ROLL_MODIFIER_CONSUMER_ID = (
    "catalog-ir:invulnerable-save-roll-modifier"
)
CATALOG_IR_DESPERATE_ESCAPE_ROLL_MODIFIER_CONSUMER_ID = "catalog-ir:desperate-escape-roll-modifier"
CATALOG_IR_FORCE_DESPERATE_ESCAPE_CONSUMER_ID = "catalog-ir:force-desperate-escape"
CATALOG_IR_ADVANCE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:advance-roll-reroll"
CATALOG_IR_CHARGE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:charge-roll-reroll"
CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID = _contextual.CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID
CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID = _contextual.CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID
CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID = _contextual.CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID
CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:damage-roll-reroll"
CATALOG_IR_DESTROYED_UNIT_RESTORE_LOST_WOUNDS_CONSUMER_ID = (
    "catalog-ir:destroyed-unit-restore-lost-wounds"
)
CATALOG_IR_TRACKED_TARGET_SELECTION_CONSUMER_ID = "catalog-ir:tracked-target-selection"
CATALOG_IR_TRACKED_TARGET_REROLL_CONSUMER_ID = "catalog-ir:tracked-target-reroll"
CATALOG_IR_TRACKED_TARGET_DESTROYED_RESELECT_CONSUMER_ID = (
    "catalog-ir:tracked-target-destroyed-reselect"
)
CATALOG_IR_FIRST_DEATH_RETURN_CONSUMER_ID = "catalog-ir:first-death-return"
CATALOG_IR_FIRST_DEATH_RETURN_PHASE_END_CONSUMER_ID = "catalog-ir:first-death-return-phase-end"
CATALOG_IR_FEEL_NO_PAIN_ROLL_CONSUMER_ID = "catalog-ir:feel-no-pain-roll"
CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID = "catalog-ir:feel-no-pain-source"
CATALOG_IR_CRITICAL_HIT_VALUE_MODIFIER_CONSUMER_ID = "catalog-ir:critical-hit-value-modifier"
CATALOG_IR_CRITICAL_WOUND_VALUE_MODIFIER_CONSUMER_ID = "catalog-ir:critical-wound-value-modifier"
CATALOG_IR_DICE_RESULT_OVERRIDE_CONSUMER_ID = "catalog-ir:dice-result-override"
CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID = "catalog-ir:weapon-keyword-grant"
CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID = "catalog-ir:named-weapon-ability-choice"
CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID = "catalog-ir:post-shoot-hit-target-status"
CATALOG_IR_SELECTED_TARGET_EFFECT_CONSUMER_ID = "catalog-ir:selected-target-effect"
CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID = "catalog-ir:once-per-battle-ability"
CATALOG_IR_POST_SHOOT_HIT_TARGET_EFFECT_CONSUMER_ID = "catalog-ir:post-shoot-hit-target-effect"
CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID = (
    _st.CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID
)
CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID = (
    _st.CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID
)
CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID = (
    _prebattle_redeploy.CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID
)
CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID = (
    "catalog-ir:unit-move-completed-mortal-wounds"
)
CATALOG_IR_MOVEMENT_TRANSIT_PERMISSION_CONSUMER_ID = "catalog-ir:movement-transit-permission"
CATALOG_IR_SETUP_REACTIVE_SHOOT_CHARGE_CONSUMER_ID = "catalog-ir:setup-reactive-shoot-charge"
CATALOG_IR_START_BATTLE_KEYWORD_CHOICE_CONSUMER_ID = (
    _keyword_choice.CATALOG_IR_START_BATTLE_KEYWORD_CHOICE_CONSUMER_ID
)
CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID = (
    _advance_eligibility.CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID
)
CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID = "catalog-ir:can-fallback-and-charge"
CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID = "catalog-ir:can-fallback-and-shoot"
CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID = (
    _advance_eligibility.CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID
)
CATALOG_IR_CAN_BE_PLACED_IN_RESERVES_CONSUMER_ID = "catalog-ir:can-be-placed-in-reserves"
CATALOG_IR_RESERVE_ARRIVAL_RESTRICTION_CONSUMER_ID = (
    _reserve_restriction.CATALOG_IR_RESERVE_ARRIVAL_RESTRICTION_CONSUMER_ID
)
CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID = (
    _contextual.CATALOG_IR_SHADOW_OF_CHAOS_AURA_CONSUMER_ID
)
CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID = _contextual.CATALOG_IR_SHADOW_FORM_CHOICE_CONSUMER_ID
CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID = (
    _contextual.CATALOG_IR_SHOOTING_TARGET_RANGE_RESTRICTION_CONSUMER_ID
)
CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID = (
    _contextual.CATALOG_IR_BATTLE_SHOCK_FORCED_TEST_CONSUMER_ID
)
CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID = (
    _contextual.CATALOG_IR_BATTLE_SHOCK_FAILED_HEAL_CONSUMER_ID
)
CATALOG_NAMED_WEAPON_ABILITY_CHOICE_EFFECT_KIND = "catalog_named_weapon_ability_choice"
CATALOG_NAMED_WEAPON_ABILITY_CHOICE_SELECTED_EVENT = "catalog_named_weapon_ability_choice_selected"
CATALOG_POST_SHOOT_HIT_TARGET_STATUS_EFFECT_KIND = "catalog_post_shoot_hit_target_status"
CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SELECTED_EVENT = (
    "catalog_post_shoot_hit_target_status_selected"
)
CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SELECTED_EVENT = (
    "catalog_unit_move_completed_mortal_wounds_target_selected"
)
CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_DECLINED_EVENT = (
    "catalog_unit_move_completed_mortal_wounds_declined"
)
CATALOG_STRATAGEM_TARGET_RESTRICTION_EFFECT_KIND = "catalog_stratagem_target_restriction"
SELECT_CATALOG_NAMED_WEAPON_ABILITY_CHOICE_SUBMISSION_KIND = (
    "select_catalog_named_weapon_ability_choice"
)
SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE = (
    "select_catalog_post_shoot_hit_target_status"
)
SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SUBMISSION_KIND = (
    "select_catalog_post_shoot_hit_target_status"
)
SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE = (
    "select_catalog_unit_move_completed_mortal_wounds_target"
)
SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SUBMISSION_KIND = (
    "select_catalog_unit_move_completed_mortal_wounds_target"
)
CORE_FIGHTS_FIRST_SOURCE_ID = "gw-11e-core-abilities:core:fights-first"
CORE_FIGHTS_FIRST_EFFECT_KIND = "fights_first"
_CATALOG_IR_ROLL_MODIFIER_CONSUMER_IDS: Mapping[str, str] = MappingProxyType(
    {
        "charge": CATALOG_IR_CHARGE_ROLL_CONSUMER_ID,
        "charge_roll": CATALOG_IR_CHARGE_ROLL_CONSUMER_ID,
        "hit": CATALOG_IR_HIT_ROLL_MODIFIER_CONSUMER_ID,
        "hit_roll": CATALOG_IR_HIT_ROLL_MODIFIER_CONSUMER_ID,
        "wound": CATALOG_IR_WOUND_ROLL_MODIFIER_CONSUMER_ID,
        "wound_roll": CATALOG_IR_WOUND_ROLL_MODIFIER_CONSUMER_ID,
        "save": CATALOG_IR_SAVE_ROLL_MODIFIER_CONSUMER_ID,
        "save_roll": CATALOG_IR_SAVE_ROLL_MODIFIER_CONSUMER_ID,
        "invulnerable_save": CATALOG_IR_INVULNERABLE_SAVE_ROLL_MODIFIER_CONSUMER_ID,
        "invulnerable_save_roll": CATALOG_IR_INVULNERABLE_SAVE_ROLL_MODIFIER_CONSUMER_ID,
        "feel_no_pain": CATALOG_IR_FEEL_NO_PAIN_ROLL_CONSUMER_ID,
        "feel_no_pain_roll": CATALOG_IR_FEEL_NO_PAIN_ROLL_CONSUMER_ID,
        "critical_hit": CATALOG_IR_CRITICAL_HIT_VALUE_MODIFIER_CONSUMER_ID,
        "critical_hit_value": CATALOG_IR_CRITICAL_HIT_VALUE_MODIFIER_CONSUMER_ID,
        "critical_wound": CATALOG_IR_CRITICAL_WOUND_VALUE_MODIFIER_CONSUMER_ID,
        "critical_wound_value": CATALOG_IR_CRITICAL_WOUND_VALUE_MODIFIER_CONSUMER_ID,
        "desperate_escape": CATALOG_IR_DESPERATE_ESCAPE_ROLL_MODIFIER_CONSUMER_ID,
        "desperate_escape_roll": CATALOG_IR_DESPERATE_ESCAPE_ROLL_MODIFIER_CONSUMER_ID,
    }
)
_CATALOG_IR_ROLL_REROLL_CONSUMER_IDS: Mapping[str, str] = MappingProxyType(
    {
        "advance": CATALOG_IR_ADVANCE_ROLL_REROLL_CONSUMER_ID,
        "advance_roll": CATALOG_IR_ADVANCE_ROLL_REROLL_CONSUMER_ID,
        "charge": CATALOG_IR_CHARGE_ROLL_REROLL_CONSUMER_ID,
        "charge_roll": CATALOG_IR_CHARGE_ROLL_REROLL_CONSUMER_ID,
        "battle_shock": CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID,
        "battle_shock_roll": CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID,
        "battle_shock_test": CATALOG_IR_BATTLE_SHOCK_REROLL_CONSUMER_ID,
        "hit": CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID,
        "hit_roll": CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID,
        "attack_sequence_hit": CATALOG_IR_HIT_ROLL_REROLL_CONSUMER_ID,
        "wound": CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID,
        "wound_roll": CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID,
        "attack_sequence_wound": CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID,
        "damage": CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID,
        "damage_roll": CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID,
        "attack_sequence_damage": CATALOG_IR_DAMAGE_ROLL_REROLL_CONSUMER_ID,
    }
)
_CATALOG_IR_RULE_EXCEPTION_CONSUMER_IDS: Mapping[str, str] = MappingProxyType(
    {
        "can_advance_and_charge": CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID,
        "can_fallback_and_charge": CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
        "can_fall_back_and_charge": CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
        "can_fallback_and_shoot": CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
        "can_fall_back_and_shoot": CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
        "can_advance_and_shoot_and_charge": (
            CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID
        ),
        "can_be_placed_in_reserves": CATALOG_IR_CAN_BE_PLACED_IN_RESERVES_CONSUMER_ID,
        "turn_end_reserves": CATALOG_IR_CAN_BE_PLACED_IN_RESERVES_CONSUMER_ID,
        "charge_forbidden": _datasheet.CATALOG_IR_MOVEMENT_ACTION_GRANT_CONSUMER_ID,
        "stealth": _datasheet.CATALOG_IR_GRANTED_STEALTH_CONSUMER_ID,
        "stratagem_target_restriction": (CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID),
    }
)
_CATALOG_IR_FALL_BACK_ELIGIBILITY_GRANT_CONSUMER_IDS: Mapping[str, str] = MappingProxyType(
    {
        "can_fallback_and_charge": CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
        "can_fall_back_and_charge": CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
        "can_fallback_and_shoot": CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
        "can_fall_back_and_shoot": CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
    }
)


@dataclass(frozen=True, slots=True)
class CatalogRuleIrHookDefinition:
    hook_id: str

    def __post_init__(self) -> None:
        if type(self.hook_id) is not str or not self.hook_id.strip():
            raise GameLifecycleError("Catalog IR hook definition hook_id must be a non-empty str.")
        if self.hook_id != self.hook_id.strip():
            raise GameLifecycleError("Catalog IR hook definition hook_id must be stripped.")


@dataclass(frozen=True, slots=True)
class CatalogAdvanceEligibilityRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_index_mapping(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        missing_ids = {army.player_id for army in armies} - set(indexes)
        if missing_ids:
            raise GameLifecycleError("Catalog advance eligibility missing player ability index.")
        object.__setattr__(self, "ability_indexes_by_player_id", MappingProxyType(dict(indexes)))
        object.__setattr__(self, "armies", armies)

    def bindings(self) -> tuple[AdvanceEligibilityHookBinding, ...]:
        bindings: list[AdvanceEligibilityHookBinding] = []
        if _has_advance_eligibility_records(
            self.ability_indexes_by_player_id,
            ability="can_advance_and_charge",
        ):
            bindings.append(
                AdvanceEligibilityHookBinding(
                    hook_id=CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID,
                    source_id=CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID,
                    handler=self.advance_and_charge_handler,
                )
            )
        if _has_advance_eligibility_records(
            self.ability_indexes_by_player_id,
            ability="can_advance_and_shoot_and_charge",
        ):
            bindings.append(
                AdvanceEligibilityHookBinding(
                    hook_id=CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID,
                    source_id=CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID,
                    handler=self.advance_shoot_and_charge_handler,
                )
            )
        return tuple(bindings)

    def advance_and_charge_handler(
        self,
        context: AdvanceEligibilityContext,
    ) -> AdvanceEligibilityGrant | None:
        return self._grant_for(
            context=context,
            ability="can_advance_and_charge",
            hook_id=CATALOG_IR_CAN_ADVANCE_AND_CHARGE_CONSUMER_ID,
            can_shoot=False,
            can_declare_charge=True,
        )

    def advance_shoot_and_charge_handler(
        self,
        context: AdvanceEligibilityContext,
    ) -> AdvanceEligibilityGrant | None:
        return self._grant_for(
            context=context,
            ability="can_advance_and_shoot_and_charge",
            hook_id=CATALOG_IR_CAN_ADVANCE_AND_SHOOT_AND_CHARGE_CONSUMER_ID,
            can_shoot=True,
            can_declare_charge=True,
        )

    def _grant_for(
        self,
        *,
        context: AdvanceEligibilityContext,
        ability: str,
        hook_id: str,
        can_shoot: bool,
        can_declare_charge: bool,
    ) -> AdvanceEligibilityGrant | None:
        if type(context) is not AdvanceEligibilityContext:
            raise GameLifecycleError("Catalog advance eligibility requires context.")
        matching_records = _matching_advance_eligibility_records(
            ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            armies=self.armies,
            context=context,
            ability=ability,
        )
        if not matching_records:
            return None
        return AdvanceEligibilityGrant(
            hook_id=hook_id,
            source_id=hook_id,
            can_shoot=can_shoot,
            can_declare_charge=can_declare_charge,
            replay_payload={
                "catalog_record_ids": [record.record_id for record in matching_records],
                "source_rule_ids": [record.definition.source_id for record in matching_records],
                "ability_ids": [record.definition.ability_id for record in matching_records],
                "ability": ability,
            },
        )


@dataclass(frozen=True, slots=True)
class CatalogFallBackEligibilityRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_index_mapping(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        missing_ids = {army.player_id for army in armies} - set(indexes)
        if missing_ids:
            raise GameLifecycleError("Catalog Fall Back eligibility missing player ability index.")
        object.__setattr__(self, "ability_indexes_by_player_id", MappingProxyType(dict(indexes)))
        object.__setattr__(self, "armies", armies)

    def bindings(self) -> tuple[FallBackEligibilityHookBinding, ...]:
        bindings: list[FallBackEligibilityHookBinding] = []
        if _has_fall_back_eligibility_records(
            self.ability_indexes_by_player_id,
            ability="can_fall_back_and_charge",
        ):
            bindings.append(
                FallBackEligibilityHookBinding(
                    hook_id=CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
                    source_id=CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
                    handler=self.fall_back_and_charge_handler,
                )
            )
        if _has_fall_back_eligibility_records(
            self.ability_indexes_by_player_id,
            ability="can_fall_back_and_shoot",
        ):
            bindings.append(
                FallBackEligibilityHookBinding(
                    hook_id=CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
                    source_id=CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
                    handler=self.fall_back_and_shoot_handler,
                )
            )
        return tuple(bindings)

    def fall_back_and_charge_handler(
        self,
        context: FallBackEligibilityContext,
    ) -> FallBackEligibilityGrant | None:
        return self._grant_for(
            context=context,
            ability="can_fall_back_and_charge",
            hook_id=CATALOG_IR_CAN_FALLBACK_AND_CHARGE_CONSUMER_ID,
            can_shoot=False,
            can_declare_charge=True,
        )

    def fall_back_and_shoot_handler(
        self,
        context: FallBackEligibilityContext,
    ) -> FallBackEligibilityGrant | None:
        return self._grant_for(
            context=context,
            ability="can_fall_back_and_shoot",
            hook_id=CATALOG_IR_CAN_FALLBACK_AND_SHOOT_CONSUMER_ID,
            can_shoot=True,
            can_declare_charge=False,
        )

    def _grant_for(
        self,
        *,
        context: FallBackEligibilityContext,
        ability: str,
        hook_id: str,
        can_shoot: bool,
        can_declare_charge: bool,
    ) -> FallBackEligibilityGrant | None:
        if type(context) is not FallBackEligibilityContext:
            raise GameLifecycleError("Catalog Fall Back eligibility requires context.")
        matching_records = _matching_fall_back_eligibility_records(
            ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            armies=self.armies,
            context=context,
            ability=ability,
        )
        if not matching_records:
            return None
        return FallBackEligibilityGrant(
            hook_id=hook_id,
            source_id=hook_id,
            can_shoot=can_shoot,
            can_declare_charge=can_declare_charge,
            replay_payload={
                "catalog_record_ids": [record.record_id for record in matching_records],
                "source_rule_ids": [record.definition.source_id for record in matching_records],
                "ability_ids": [record.definition.ability_id for record in matching_records],
                "ability": ability,
            },
        )


@dataclass(frozen=True, slots=True)
class CatalogNamedWeaponAbilityChoiceOption:
    option_id: str
    selection_option_id: str
    selection_option_index: int
    keyword: WeaponKeyword
    weapon_ability_value: int | str | None
    ability: AbilityDescriptor | None
    effect_index: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "option_id", _validate_identifier("option_id", self.option_id))
        object.__setattr__(
            self,
            "selection_option_id",
            _validate_identifier("selection_option_id", self.selection_option_id),
        )
        object.__setattr__(
            self,
            "selection_option_index",
            _validate_positive_int("selection_option_index", self.selection_option_index),
        )
        object.__setattr__(self, "keyword", _weapon_keyword_from_value(self.keyword))
        if self.weapon_ability_value is not None:
            _validate_weapon_ability_choice_value(self.weapon_ability_value)
        if self.ability is not None and type(self.ability) is not AbilityDescriptor:
            raise GameLifecycleError(
                "Catalog named weapon ability choice ability must be a descriptor."
            )
        if type(self.effect_index) is not int or self.effect_index < 0:
            raise GameLifecycleError(
                "Catalog named weapon ability choice effect_index must be non-negative."
            )

    @property
    def label(self) -> str:
        if self.weapon_ability_value is None:
            return self.keyword.value
        return f"{self.keyword.value} {self.weapon_ability_value}"


@dataclass(frozen=True, slots=True)
class CatalogNamedWeaponAbilityChoiceGroup:
    record: AbilityCatalogRecord
    unit: UnitInstance
    clause: RuleClause
    selection_group_id: str
    target_scope: str
    weapon_names: tuple[str, ...]
    target_model_instance_ids: tuple[str, ...]
    options: tuple[CatalogNamedWeaponAbilityChoiceOption, ...]

    def __post_init__(self) -> None:
        if type(self.record) is not AbilityCatalogRecord:
            raise GameLifecycleError(
                "Catalog named weapon ability choice requires an ability record."
            )
        _validate_unit(self.unit)
        if type(self.clause) is not RuleClause:
            raise GameLifecycleError("Catalog named weapon ability choice requires a rule clause.")
        object.__setattr__(
            self,
            "selection_group_id",
            _validate_identifier("selection_group_id", self.selection_group_id),
        )
        object.__setattr__(
            self,
            "target_scope",
            _validate_named_weapon_choice_target_scope(self.target_scope),
        )
        object.__setattr__(
            self,
            "weapon_names",
            _validate_named_weapon_names(self.weapon_names),
        )
        object.__setattr__(
            self,
            "target_model_instance_ids",
            _validate_current_model_instance_ids(self.target_model_instance_ids),
        )
        if type(self.options) is not tuple or not self.options:
            raise GameLifecycleError("Catalog named weapon ability choice requires finite options.")
        option_values = tuple(
            _validate_named_weapon_choice_option(option) for option in self.options
        )
        if len({option.option_id for option in option_values}) != len(option_values):
            raise GameLifecycleError(
                "Catalog named weapon ability choice options must not duplicate IDs."
            )
        group_ids = {option.selection_option_id for option in option_values}
        if len(group_ids) != len(option_values):
            raise GameLifecycleError(
                "Catalog named weapon ability choice selection options must be unique."
            )
        object.__setattr__(
            self,
            "options",
            tuple(sorted(option_values, key=lambda option: option.option_id)),
        )

    @property
    def sort_key(self) -> tuple[str, str, str, str]:
        return (
            self.unit.unit_instance_id,
            self.record.record_id,
            self.clause.clause_id,
            self.selection_group_id,
        )


@dataclass(frozen=True, slots=True)
class CatalogPostShootHitTargetStatusOption:
    option_id: str
    target_unit_instance_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "option_id", _validate_identifier("option_id", self.option_id))
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )


@dataclass(frozen=True, slots=True)
class CatalogPostShootHitTargetStatusGroup:
    record: AbilityCatalogRecord
    unit: UnitInstance
    clause: RuleClause
    effect_index: int
    status: str
    status_label: str
    target_scope: str
    source_model_instance_id: str | None
    attack_sequence: AttackSequence
    attack_sequence_completed_event_id: str
    options: tuple[CatalogPostShootHitTargetStatusOption, ...]

    def __post_init__(self) -> None:
        if type(self.record) is not AbilityCatalogRecord:
            raise GameLifecycleError("Catalog post-shoot status requires an ability record.")
        _validate_unit(self.unit)
        if type(self.clause) is not RuleClause:
            raise GameLifecycleError("Catalog post-shoot status requires a rule clause.")
        if type(self.effect_index) is not int or self.effect_index < 0:
            raise GameLifecycleError("Catalog post-shoot status effect_index must be non-negative.")
        object.__setattr__(self, "status", _validate_identifier("status", self.status))
        object.__setattr__(
            self,
            "status_label",
            _validate_non_empty_text("status_label", self.status_label),
        )
        object.__setattr__(
            self,
            "target_scope",
            _validate_identifier("target_scope", self.target_scope),
        )
        if self.source_model_instance_id is not None:
            object.__setattr__(
                self,
                "source_model_instance_id",
                _validate_identifier("source_model_instance_id", self.source_model_instance_id),
            )
        if type(self.attack_sequence) is not AttackSequence:
            raise GameLifecycleError("Catalog post-shoot status requires an AttackSequence.")
        object.__setattr__(
            self,
            "attack_sequence_completed_event_id",
            _validate_identifier(
                "attack_sequence_completed_event_id",
                self.attack_sequence_completed_event_id,
            ),
        )
        if type(self.options) is not tuple or not self.options:
            raise GameLifecycleError("Catalog post-shoot status requires finite options.")
        option_values = tuple(
            _validate_post_shoot_hit_target_status_option(option) for option in self.options
        )
        if len({option.option_id for option in option_values}) != len(option_values):
            raise GameLifecycleError("Catalog post-shoot status options must not duplicate IDs.")
        object.__setattr__(
            self,
            "options",
            tuple(sorted(option_values, key=lambda option: option.option_id)),
        )

    @property
    def sort_key(self) -> tuple[str, str, str, str]:
        return (
            self.unit.unit_instance_id,
            self.record.record_id,
            self.clause.clause_id,
            "" if self.source_model_instance_id is None else self.source_model_instance_id,
        )


@dataclass(frozen=True, slots=True)
class CatalogUnitMoveCompletedMortalWoundsTargetOption:
    option_id: str
    target_unit_instance_id: str
    target_player_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "option_id", _validate_identifier("option_id", self.option_id))
        object.__setattr__(
            self,
            "target_unit_instance_id",
            _validate_identifier("target_unit_instance_id", self.target_unit_instance_id),
        )
        object.__setattr__(
            self,
            "target_player_id",
            _validate_identifier("target_player_id", self.target_player_id),
        )


@dataclass(frozen=True, slots=True)
class CatalogUnitMoveCompletedMortalWoundsGroup:
    record: AbilityCatalogRecord
    source_unit: UnitInstance
    source_rules_unit_instance_id: str
    player_id: str
    clause: RuleClause
    effect_index: int
    roll_threshold: int
    mortal_wounds_expression: DiceExpression | int | MoveCompletedDamageTiers
    maximum_mortal_wounds: int | None
    optional: bool
    forbidden_stratagem_handler_ids: tuple[str, ...]
    target_range_inches: int | None
    target_requires_visibility: bool
    roll_model_instance_ids: tuple[str, ...]
    trigger_event_id: str
    movement_action: str
    options: tuple[CatalogUnitMoveCompletedMortalWoundsTargetOption, ...]
    engagement_range_source_model_id: str | None = None
    once_per_turn: bool = True
    crossing: MoveCrossingRule | None = None

    def __post_init__(self) -> None:
        if type(self.record) is not AbilityCatalogRecord:
            raise GameLifecycleError("Catalog move-completed mortal wounds requires a record.")
        _validate_unit(self.source_unit)
        object.__setattr__(
            self,
            "source_rules_unit_instance_id",
            _validate_identifier(
                "source_rules_unit_instance_id",
                self.source_rules_unit_instance_id,
            ),
        )
        object.__setattr__(self, "player_id", _validate_identifier("player_id", self.player_id))
        if type(self.clause) is not RuleClause:
            raise GameLifecycleError("Catalog move-completed mortal wounds requires a clause.")
        if type(self.effect_index) is not int or self.effect_index < 0:
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds effect_index must be non-negative."
            )
        if (
            type(self.roll_threshold) is not int
            or self.roll_threshold < 2
            or self.roll_threshold > 6
        ):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds roll_threshold must be 2-6."
            )
        if type(self.mortal_wounds_expression) not in {
            DiceExpression,
            int,
            MoveCompletedDamageTiers,
        } or (type(self.mortal_wounds_expression) is int and self.mortal_wounds_expression <= 0):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds requires a positive fixed or dice value."
            )
        if self.maximum_mortal_wounds is not None and (
            type(self.maximum_mortal_wounds) is not int or self.maximum_mortal_wounds <= 0
        ):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds maximum must be positive."
            )
        if type(self.optional) is not bool:
            raise GameLifecycleError("Catalog move-completed mortal wounds optional must be bool.")
        object.__setattr__(
            self,
            "forbidden_stratagem_handler_ids",
            _validate_identifier_tuple(
                "forbidden_stratagem_handler_ids", self.forbidden_stratagem_handler_ids
            ),
        )
        if self.target_range_inches is not None and (
            type(self.target_range_inches) is not int or self.target_range_inches <= 0
        ):
            raise GameLifecycleError("Catalog move-completed target range must be positive.")
        if type(self.target_requires_visibility) is not bool:
            raise GameLifecycleError("Catalog move-completed target visibility flag must be bool.")
        object.__setattr__(
            self,
            "roll_model_instance_ids",
            _validate_current_model_instance_ids(self.roll_model_instance_ids),
        )
        object.__setattr__(
            self,
            "trigger_event_id",
            _validate_identifier("trigger_event_id", self.trigger_event_id),
        )
        object.__setattr__(
            self,
            "movement_action",
            _validate_identifier("movement_action", self.movement_action),
        )
        if type(self.options) is not tuple or not self.options:
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds requires target options."
            )
        options = tuple(
            _validate_unit_move_completed_mortal_wounds_target_option(option)
            for option in self.options
        )
        if len({option.option_id for option in options}) != len(options):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds options must not duplicate IDs."
            )
        object.__setattr__(
            self,
            "options",
            tuple(sorted(options, key=lambda option: option.option_id)),
        )

    @property
    def source_rule_id(self) -> str:
        if self.crossing is not None:
            return _rule_ir_from_record(self.record).source_id
        return self.record.definition.source_id

    @property
    def sort_key(self) -> tuple[str, str, str, int, str]:
        return (
            self.source_rules_unit_instance_id,
            self.record.record_id,
            self.clause.clause_id,
            self.effect_index,
            self.trigger_event_id,
        )


@dataclass(frozen=True, slots=True)
class CatalogWeaponKeywordGrantRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_index_mapping(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        missing_ids = {army.player_id for army in armies} - set(indexes)
        if missing_ids:
            raise GameLifecycleError("Catalog weapon keyword grants missing player ability index.")
        object.__setattr__(self, "ability_indexes_by_player_id", MappingProxyType(dict(indexes)))
        object.__setattr__(self, "armies", armies)

    def bindings(self) -> tuple[WeaponProfileModifierBinding, ...]:
        if not (
            _has_catalog_weapon_keyword_grant_records(self.ability_indexes_by_player_id)
            or _has_catalog_named_weapon_ability_choice_records(self.ability_indexes_by_player_id)
        ):
            return ()
        return (
            WeaponProfileModifierBinding(
                modifier_id=CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
                source_id=CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
                handler=self.weapon_profile_modifier,
            ),
        )

    def weapon_profile_modifier(self, context: WeaponProfileModifierContext) -> WeaponProfile:
        if type(context) is not WeaponProfileModifierContext:
            raise GameLifecycleError("Catalog weapon keyword grant requires context.")
        index, rules_unit = catalog_weapon_grant_source_index_and_rules_unit(
            ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            armies=self.armies,
            context=context,
        )
        grants: list[CatalogWeaponKeywordGrant] = []
        for component in rules_unit.components:
            current_model_ids = active_ability_model_ids_for_unit(
                state=context.state, unit=component.unit
            )
            if not current_model_ids:
                continue
            grants.extend(
                catalog_weapon_keyword_grants_for_unit(
                    ability_index=index,
                    unit=component.unit,
                    current_model_instance_ids=current_model_ids,
                )
            )
        profile = context.weapon_profile
        for grant in grants:
            if not tracked_target_weapon_grant_applies(context=context, grant=grant):
                continue
            if not _weapon_scope_matches_profile(
                weapon_scope=grant.weapon_scope,
                profile=profile,
            ):
                continue
            profile = profile_with_catalog_weapon_keyword_grant(profile=profile, grant=grant)
        for grant in _selected_catalog_named_weapon_ability_grants(context):
            profile = profile_with_catalog_weapon_keyword_grant(profile=profile, grant=grant)
        return profile


@dataclass(frozen=True, slots=True)
class CatalogNamedWeaponAbilityChoiceRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_index_mapping(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        missing_ids = {army.player_id for army in armies} - set(indexes)
        if missing_ids:
            raise GameLifecycleError(
                "Catalog named weapon ability choices missing player ability index."
            )
        object.__setattr__(self, "ability_indexes_by_player_id", MappingProxyType(dict(indexes)))
        object.__setattr__(self, "armies", armies)

    def bindings(self) -> tuple[ShootingPhaseStartHookBinding, ...]:
        if not _has_catalog_named_weapon_ability_choice_records(self.ability_indexes_by_player_id):
            return ()
        return (
            ShootingPhaseStartHookBinding(
                hook_id=CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
                source_id=CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
                candidate_handler=self.candidates,
                result_handler=self.result_handler,
            ),
        )

    def candidates(
        self, context: ShootingPhaseStartRequestContext
    ) -> tuple[TimingRuleCandidate, ...]:
        from warhammer40k_core.engine.catalog_named_weapon_sequencing import candidates

        return candidates(self, context)

    def request_handler(
        self, context: ShootingPhaseStartRequestContext
    ) -> DecisionRequest | LifecycleStatus | None:
        from warhammer40k_core.engine.phase_start_sequencing import resolve_phase_start_candidates

        if type(context) is not ShootingPhaseStartRequestContext:
            raise GameLifecycleError("Catalog named weapon ability choice requires context.")
        return resolve_phase_start_candidates(
            state=context.state,
            decisions=context.decisions,
            discover=lambda: self.candidates(context),
        )

    def result_handler(
        self,
        context: ShootingPhaseStartResultContext,
    ) -> bool | LifecycleStatus:
        if type(context) is not ShootingPhaseStartResultContext:
            raise GameLifecycleError("Catalog named weapon ability choice requires context.")
        request_payload = _payload_object(context.request.payload)
        if request_payload.get("hook_id") != CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID:
            return False
        result_payload = _payload_object(context.result.payload)
        if (
            result_payload.get("submission_kind")
            != SELECT_CATALOG_NAMED_WEAPON_ABILITY_CHOICE_SUBMISSION_KIND
        ):
            return _catalog_named_weapon_ability_choice_invalid_status(
                state=context.state,
                actor_id=context.result.actor_id,
                invalid_reason="catalog_named_weapon_ability_choice_submission_kind_drift",
            )
        groups = _available_catalog_named_weapon_ability_choice_groups(
            ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            armies=self.armies,
            context=ShootingPhaseStartRequestContext(
                state=context.state,
                decisions=context.decisions,
                ruleset_descriptor=context.ruleset_descriptor,
                army_catalog=context.army_catalog,
                shooting_target_restriction_hooks=context.shooting_target_restriction_hooks,
            ),
        )
        matching_groups = tuple(
            group
            for group in groups
            if validate_json_value(
                _named_weapon_ability_choice_request_payload(state=context.state, group=group)
            )
            == context.request.payload
        )
        if not matching_groups:
            return _catalog_named_weapon_ability_choice_invalid_status(
                state=context.state,
                actor_id=context.result.actor_id,
                invalid_reason="catalog_named_weapon_ability_choice_unavailable",
            )
        if len(matching_groups) != 1:
            raise GameLifecycleError("Named weapon choice source identity is ambiguous.")
        group = matching_groups[0]
        option_by_id = {option.option_id: option for option in group.options}
        option = option_by_id.get(context.result.selected_option_id)
        if option is None:
            return _catalog_named_weapon_ability_choice_invalid_status(
                state=context.state,
                actor_id=context.result.actor_id,
                invalid_reason="catalog_named_weapon_ability_choice_option_drift",
            )
        expected_payload = _named_weapon_ability_choice_option_payload(
            state=context.state,
            group=group,
            option=option,
        )
        if result_payload != expected_payload:
            return _catalog_named_weapon_ability_choice_invalid_status(
                state=context.state,
                actor_id=context.result.actor_id,
                invalid_reason="catalog_named_weapon_ability_choice_payload_drift",
            )
        effect = _named_weapon_ability_choice_persisting_effect(
            state=context.state,
            army_catalog=context.army_catalog,
            result_id=context.result.result_id,
            group=group,
            option=option,
        )
        context.state.record_persisting_effect(effect)
        context.decisions.event_log.append(
            CATALOG_NAMED_WEAPON_ABILITY_CHOICE_SELECTED_EVENT,
            validate_json_value(
                {
                    "game_id": context.state.game_id,
                    "battle_round": context.state.battle_round,
                    "phase": BattlePhase.SHOOTING.value,
                    "active_player_id": context.state.active_player_id,
                    "request_id": context.request.request_id,
                    "result_id": context.result.result_id,
                    "selected_option_id": context.result.selected_option_id,
                    "persisting_effect_id": effect.effect_id,
                    "catalog_record_id": group.record.record_id,
                    "source_rule_id": group.record.definition.source_id,
                    "unit_instance_id": group.unit.unit_instance_id,
                    "selection_group_id": group.selection_group_id,
                    "selected_weapon_ability": option.keyword.value,
                    "weapon_names": list(group.weapon_names),
                    "target_model_instance_ids": list(group.target_model_instance_ids),
                }
            ),
        )
        return True


@dataclass(frozen=True, slots=True)
class CatalogPostShootHitTargetStatusRuntime:
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    armies: tuple[ArmyDefinition, ...]

    def __post_init__(self) -> None:
        indexes = _validate_ability_index_mapping(self.ability_indexes_by_player_id)
        armies = _validate_armies(self.armies)
        missing_ids = {army.player_id for army in armies} - set(indexes)
        if missing_ids:
            raise GameLifecycleError("Catalog post-shoot status missing player ability index.")
        object.__setattr__(self, "ability_indexes_by_player_id", MappingProxyType(dict(indexes)))
        object.__setattr__(self, "armies", armies)

    def bindings(self) -> tuple[AttackSequenceCompletedHookBinding, ...]:
        if not _has_catalog_post_shoot_hit_target_status_records(self.ability_indexes_by_player_id):
            return ()
        return (
            AttackSequenceCompletedHookBinding(
                hook_id=CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID,
                source_id=CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID,
                handler=self.request_handler,
                candidate_handler=self.candidates,
            ),
        )

    def request_handler(self, context: AttackSequenceCompletedContext) -> LifecycleStatus | None:
        from warhammer40k_core.engine.catalog_post_shoot_status_candidates import resolve

        return resolve(self, context)

    def candidates(
        self, context: AttackSequenceCompletedContext
    ) -> tuple[TimingRuleCandidate, ...]:
        from warhammer40k_core.engine.catalog_post_shoot_status_candidates import candidates

        return candidates(self, context)


def catalog_advance_eligibility_hook_bindings(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[AdvanceEligibilityHookBinding, ...]:
    return CatalogAdvanceEligibilityRuntime(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    ).bindings()


def catalog_fall_back_eligibility_hook_bindings(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[FallBackEligibilityHookBinding, ...]:
    return CatalogFallBackEligibilityRuntime(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    ).bindings()


def catalog_named_weapon_ability_choice_hook_bindings(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[ShootingPhaseStartHookBinding, ...]:
    return CatalogNamedWeaponAbilityChoiceRuntime(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    ).bindings()


def catalog_post_shoot_hit_target_status_hook_bindings(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[AttackSequenceCompletedHookBinding, ...]:
    return CatalogPostShootHitTargetStatusRuntime(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    ).bindings()


def catalog_weapon_profile_modifier_bindings(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[WeaponProfileModifierBinding, ...]:
    return CatalogWeaponKeywordGrantRuntime(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    ).bindings()


def catalog_rule_ir_registered_hook_definitions() -> tuple[CatalogRuleIrHookDefinition, ...]:
    hook_ids = {
        *_datasheet.registered_consumer_ids(),
        *_command_points.registered_consumer_ids(),
        *_CATALOG_IR_ROLL_MODIFIER_CONSUMER_IDS.values(),
        *_CATALOG_IR_ROLL_REROLL_CONSUMER_IDS.values(),
        *_CATALOG_IR_RULE_EXCEPTION_CONSUMER_IDS.values(),
        CATALOG_IR_DESTROYED_UNIT_RESTORE_LOST_WOUNDS_CONSUMER_ID,
        CATALOG_IR_TRACKED_TARGET_SELECTION_CONSUMER_ID,
        CATALOG_IR_TRACKED_TARGET_REROLL_CONSUMER_ID,
        CATALOG_IR_TRACKED_TARGET_DESTROYED_RESELECT_CONSUMER_ID,
        CATALOG_IR_FIRST_DEATH_RETURN_CONSUMER_ID,
        CATALOG_IR_FIRST_DEATH_RETURN_PHASE_END_CONSUMER_ID,
        CATALOG_IR_FORCE_DESPERATE_ESCAPE_CONSUMER_ID,
        CATALOG_IR_DICE_RESULT_OVERRIDE_CONSUMER_ID,
        CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID,
        *_contextual.registered_hook_ids(),
        CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
        CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
        CATALOG_IR_MINIMUM_UNMODIFIED_HIT_SUCCESS_CONSUMER_ID,
        CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID,
        CATALOG_IR_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID,
        CATALOG_IR_POST_SHOOT_HIT_TARGET_EFFECT_CONSUMER_ID,
        _st.CATALOG_IR_POST_FIGHT_HIT_TARGET_EFFECT_CONSUMER_ID,
        *_extensions.registered_consumer_ids(),
        *_conditional_charge.registered_consumer_ids(),
        CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID,
        _unit_split.UNIT_SPLIT_CONSUMER_ID,
        CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID,
        *_ucbs.registered_hook_ids(),
        CATALOG_IR_MOVEMENT_TRANSIT_PERMISSION_CONSUMER_ID,
        _modifier_ignore.CATALOG_IR_MODIFIER_IGNORE_PERMISSION_CONSUMER_ID,
        CATALOG_IR_SETUP_REACTIVE_SHOOT_CHARGE_CONSUMER_ID,
        CATALOG_IR_START_BATTLE_KEYWORD_CHOICE_CONSUMER_ID,
        *_triggered_move.registered_hook_ids(),
    }
    for characteristic in Characteristic:
        hook_ids.add(_catalog_ir_characteristic_query_consumer_id(characteristic))
        hook_ids.add(_catalog_ir_characteristic_modifier_consumer_id(characteristic))
    for keyword in canonical_weapon_keyword_tokens():
        hook_ids.add(_catalog_ir_weapon_keyword_grant_consumer_id(keyword))
    return tuple(CatalogRuleIrHookDefinition(hook_id=hook_id) for hook_id in sorted(hook_ids))


def catalog_rule_ir_registered_hook_ids() -> tuple[str, ...]:
    return tuple(definition.hook_id for definition in catalog_rule_ir_registered_hook_definitions())


def catalog_charge_roll_modifiers_for_unit(
    *,
    state: GameState,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[RollModifier, ...]:
    _charge_modifiers.validate_catalog_charge_roll_modifier_state(state)
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    sources: list[_charge_modifiers.CatalogChargeRollModifierSource] = []
    for record in _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
        trigger_kind=TimingTriggerKind.AFTER_DICE_ROLL,
    ):
        rule_ir = _scoped_rule_ir_from_record(record)
        sources.append(
            _charge_modifiers.CatalogChargeRollModifierSource(
                rule_ir=rule_ir,
                record_id=record.record_id,
                source_id=record.definition.source_id,
            )
        )
    return _charge_modifiers.catalog_charge_roll_modifiers_from_sources(
        state=state,
        sources=tuple(sources),
        charging_unit_instance_id=unit.unit_instance_id,
    )


def catalog_advance_roll_reroll_permission_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
) -> RerollPermission | None:
    return _catalog_roll_reroll_permission_for_unit(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        player_id=player_id,
        roll_type="advance_roll",
        timing_window="after_advance_roll",
    )


def catalog_charge_roll_reroll_permission_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
) -> RerollPermission | None:
    return _catalog_roll_reroll_permission_for_unit(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        player_id=player_id,
        roll_type="charge_roll",
        timing_window="after_charge_roll",
    )


def catalog_charge_roll_reroll_permissions_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
) -> tuple[RerollPermission, ...]:
    return _catalog_unit_roll_reroll_permissions(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        player_id=player_id,
        roll_type="charge_roll",
        timing_window="after_charge_roll",
    )


def catalog_enhancement_charge_roll_reroll_permissions(
    *,
    ability_index: AbilityCatalogIndex,
    living_enhancement_ids: frozenset[str],
    player_id: str,
) -> tuple[RerollPermission, ...]:
    records = tuple(
        record
        for record in ability_index.records_for(TimingTriggerKind.AFTER_DICE_ROLL)
        if record.source_kind is AbilitySourceKind.ENHANCEMENT
        and record.definition.ability_id in living_enhancement_ids
        and ability_record_is_active_generic_rule_ir(record)
    )
    return _catalog_roll_reroll_permissions(
        records=records,
        player_id=player_id,
        roll_type="charge_roll",
        timing_window="after_charge_roll",
    )


def catalog_wound_roll_reroll_permission_for_attack(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
    attack_kind: str,
    target_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
) -> RerollPermission | None:
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    _validate_this_model_source_id(unit=unit, current_model_instance_ids=current_ids)
    owning_player_id = _validate_identifier("player_id", player_id)
    resolved_attack_kind = _catalog_ir_lookup_token(
        _validate_identifier("attack_kind", attack_kind)
    )
    resolved_target_keywords = _validate_keyword_tokens(
        "target_keywords", target_keywords, name_keywords=name_keywords
    )
    permissions: list[RerollPermission] = []
    for record in _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
        trigger_kind=TimingTriggerKind.AFTER_DICE_ROLL,
    ):
        for clause in _clauses_from_record(record):
            if not clause.is_supported:
                continue
            if not _clause_is_melee_wound_reroll_against_target_keywords(
                clause=clause,
                attack_kind=resolved_attack_kind,
                target_keywords=resolved_target_keywords,
                name_keywords=name_keywords,
            ):
                continue
            for effect_index, effect in enumerate(clause.effects):
                if not _effect_is_roll_reroll_permission(effect, roll_type="wound_roll"):
                    continue
                permissions.append(
                    _catalog_roll_reroll_permission(
                        record=record,
                        clause=clause,
                        effect_index=effect_index,
                        player_id=owning_player_id,
                        roll_type="attack_sequence.wound",
                        timing_window="attack_sequence.wound",
                    )
                )
    if len(permissions) > 1:
        raise GameLifecycleError("Multiple catalog wound reroll permissions are available.")
    return permissions[0] if permissions else None


def catalog_restore_lost_wounds_after_destroying_unit(
    *,
    state: GameState,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
    destroyed_player_id: str,
    destroyed_unit_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
    healing_amount: int,
    source_event_id: str,
) -> tuple[HealingEffect, DecisionRequest | None] | None:
    _validate_game_state(state)
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Catalog restore lost wounds requires DecisionController.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Catalog restore lost wounds requires RulesetDescriptor.")
    _validate_ability_index(ability_index)
    _validate_unit(unit)

    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    source_model_id = _validate_this_model_source_id(
        unit=unit,
        current_model_instance_ids=current_ids,
    )
    owning_player_id = _validate_identifier("player_id", player_id)
    opposing_player_id = _validate_identifier("destroyed_player_id", destroyed_player_id)
    source_event = _validate_identifier("source_event_id", source_event_id)
    if opposing_player_id == owning_player_id:
        return None
    resolved_destroyed_keywords = _validate_keyword_tokens(
        "destroyed_unit_keywords",
        destroyed_unit_keywords,
        name_keywords=name_keywords,
    )
    amount = _validate_healing_amount(healing_amount)
    matches: list[tuple[AbilityCatalogRecord, RuleClause, int, RuleEffectSpec]] = []
    for record in _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
        trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED,
    ):
        for clause in _clauses_from_record(record):
            if not clause.is_supported:
                continue
            if not _clause_is_destroyed_enemy_keyword_restore_lost_wounds(
                clause=clause,
                destroyed_unit_keywords=resolved_destroyed_keywords,
                name_keywords=name_keywords,
            ):
                continue
            for effect_index, effect in enumerate(clause.effects):
                if effect.kind is RuleEffectKind.RESTORE_LOST_WOUNDS:
                    matches.append((record, clause, effect_index, effect))
    if len(matches) > 1:
        raise GameLifecycleError("Multiple catalog restore-lost-wounds effects are available.")
    if not matches:
        return None
    record, clause, effect_index, effect = matches[0]
    effect_parameters = parameter_payload(effect.parameters)
    if effect_parameters.get("amount") != "D6":
        raise GameLifecycleError("Catalog restore lost wounds requires a D6 amount.")
    from warhammer40k_core.engine.catalog_model_healing import catalog_model_missing_wounds

    missing_wounds = catalog_model_missing_wounds(
        unit=unit,
        source_model_id=source_model_id,
    )
    if missing_wounds == 0:
        return None
    amount = min(amount, missing_wounds)
    from warhammer40k_core.engine.catalog_model_healing import restore_catalog_model_wounds

    return restore_catalog_model_wounds(
        state=state,
        decisions=decisions,
        ruleset_descriptor=ruleset_descriptor,
        effect_id=f"{record.record_id}:{clause.clause_id}:effect-{effect_index:03d}:heal",
        unit=unit,
        model_id=source_model_id,
        amount=amount,
        opposing_player_id=opposing_player_id,
        source_rule_id=record.definition.source_id,
        source_context={
            "catalog_record_id": record.record_id,
            "clause_id": clause.clause_id,
            "source_event_id": source_event,
            "destroyed_unit_keywords": list(resolved_destroyed_keywords),
            "effect_kind": RuleEffectKind.RESTORE_LOST_WOUNDS.value,
            "source_model_instance_id": source_model_id,
        },
    )


def catalog_weapon_keyword_grants_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[CatalogWeaponKeywordGrant, ...]:
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    grants: list[CatalogWeaponKeywordGrant] = []
    for record in _unit_scoped_generic_records_for_all_timings(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
    ):
        rule_ir = _scoped_rule_ir_from_record(record)
        if not rule_ir.is_supported:
            continue
        for clause in rule_ir.clauses:
            if not _clause_targets_weapon_keyword_grant_unit(clause):
                continue
            for effect_index, effect in enumerate(clause.effects):
                grant = _catalog_weapon_keyword_grant_from_effect(
                    record=record,
                    unit=unit,
                    clause=clause,
                    effect_index=effect_index,
                    effect=effect,
                )
                if grant is None:
                    continue
                grants.append(grant)
    return tuple(sorted(grants, key=lambda grant: grant.source_id))


def _available_catalog_named_weapon_ability_choice_groups(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
    context: ShootingPhaseStartRequestContext,
) -> tuple[CatalogNamedWeaponAbilityChoiceGroup, ...]:
    if type(context) is not ShootingPhaseStartRequestContext:
        raise GameLifecycleError("Catalog named weapon ability choices require context.")
    active_player_id = _validate_identifier("active_player_id", context.state.active_player_id)
    army = _army_for_player(armies, player_id=active_player_id)
    index = ability_indexes_by_player_id.get(active_player_id)
    if index is None:
        raise GameLifecycleError("Catalog named weapon ability choice index is missing player.")
    groups: list[CatalogNamedWeaponAbilityChoiceGroup] = []
    for unit in army.units:
        current_model_ids = active_ability_model_ids_for_unit(
            state=context.state,
            unit=unit,
        )
        if not current_model_ids:
            continue
        for record in _unit_scoped_generic_records_for_all_timings(
            ability_index=index,
            unit=unit,
            current_model_instance_ids=current_model_ids,
        ):
            for clause in _clauses_from_record(record):
                group = _catalog_named_weapon_ability_choice_group_from_clause(
                    state=context.state,
                    army_catalog=context.army_catalog,
                    record=record,
                    unit=unit,
                    current_model_instance_ids=current_model_ids,
                    clause=clause,
                )
                if group is not None:
                    groups.append(group)
    return tuple(sorted(groups, key=lambda group: group.sort_key))


def _catalog_named_weapon_ability_choice_group_from_clause(
    *,
    state: GameState,
    army_catalog: ArmyCatalog,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    clause: RuleClause,
) -> CatalogNamedWeaponAbilityChoiceGroup | None:
    _validate_game_state(state)
    if type(army_catalog) is not ArmyCatalog:
        raise GameLifecycleError("Catalog named weapon ability choice requires an ArmyCatalog.")
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog named weapon ability choice requires an ability record.")
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog named weapon ability choice requires a rule clause.")
    if not _clause_is_named_weapon_ability_choice(clause):
        return None
    options: list[CatalogNamedWeaponAbilityChoiceOption] = []
    selection_group_id: str | None = None
    target_scope: str | None = None
    weapon_names: tuple[str, ...] | None = None
    for effect_index, effect in enumerate(clause.effects):
        option = _named_weapon_ability_choice_option_from_effect(
            record=record,
            unit=unit,
            clause=clause,
            effect_index=effect_index,
            effect=effect,
        )
        if option is None:
            return None
        parameters = parameter_payload(effect.parameters)
        effect_group_id = _required_string_parameter(parameters, key="selection_group_id")
        effect_target_scope = _validate_named_weapon_choice_target_scope(
            _required_string_parameter(parameters, key="target_scope")
        )
        effect_weapon_names = _weapon_names_from_parameters(parameters)
        if selection_group_id is None:
            selection_group_id = effect_group_id
            target_scope = effect_target_scope
            weapon_names = effect_weapon_names
        elif (
            selection_group_id != effect_group_id
            or target_scope != effect_target_scope
            or weapon_names != effect_weapon_names
        ):
            raise GameLifecycleError(
                "Catalog named weapon ability choice option group shape drift."
            )
        options.append(option)
    if selection_group_id is None or target_scope is None or weapon_names is None:
        return None
    target_model_ids = _named_weapon_ability_choice_target_model_ids(
        army_catalog=army_catalog,
        record=record,
        unit=unit,
        current_model_instance_ids=current_ids,
        target_scope=target_scope,
        weapon_names=weapon_names,
    )
    if not target_model_ids:
        return None
    if _catalog_named_weapon_ability_choice_group_resolved(
        state=state,
        unit_instance_id=unit.unit_instance_id,
        catalog_record_id=record.record_id,
        clause_id=clause.clause_id,
        selection_group_id=selection_group_id,
    ):
        return None
    return CatalogNamedWeaponAbilityChoiceGroup(
        record=record,
        unit=unit,
        clause=clause,
        selection_group_id=selection_group_id,
        target_scope=target_scope,
        weapon_names=weapon_names,
        target_model_instance_ids=target_model_ids,
        options=tuple(options),
    )


def available_catalog_post_shoot_hit_target_status_groups(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
    context: AttackSequenceCompletedContext,
) -> tuple[CatalogPostShootHitTargetStatusGroup, ...]:
    if type(context) is not AttackSequenceCompletedContext:
        raise GameLifecycleError("Catalog post-shoot status requires context.")
    if context.source_phase is not BattlePhase.SHOOTING:
        return ()
    player_id = _validate_identifier("player_id", context.attack_sequence.attacker_player_id)
    army = _army_for_player(armies, player_id=player_id)
    unit = _unit_in_army_by_id(
        army,
        unit_instance_id=context.attack_sequence.attacking_unit_instance_id,
    )
    index = ability_indexes_by_player_id.get(player_id)
    if index is None:
        raise GameLifecycleError("Catalog post-shoot status index is missing player.")
    current_model_ids = active_ability_model_ids_for_unit(
        state=context.state,
        unit=unit,
    )
    if not current_model_ids:
        return ()
    groups: list[CatalogPostShootHitTargetStatusGroup] = []
    for record in _unit_scoped_generic_records(
        ability_index=index,
        unit=unit,
        current_model_instance_ids=current_model_ids,
        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
    ):
        for clause in _clauses_from_record(record):
            groups.extend(
                _catalog_post_shoot_hit_target_status_groups_from_clause(
                    context=context,
                    record=record,
                    unit=unit,
                    current_model_instance_ids=current_model_ids,
                    clause=clause,
                )
            )
    return tuple(sorted(groups, key=lambda group: group.sort_key))


def _available_catalog_unit_move_completed_mortal_wounds_groups(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
    context: UnitMoveCompletedContext,
) -> tuple[CatalogUnitMoveCompletedMortalWoundsGroup, ...]:
    if type(context) is not UnitMoveCompletedContext:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires context.")
    if context.movement_action != "normal_move" and (
        context.completed_phase not in {BattlePhase.CHARGE, BattlePhase.MOVEMENT}
        or (
            context.completed_phase is BattlePhase.CHARGE
            and context.movement_action != "charge_move"
        )
        or context.movement_action not in {"set_up", "advance", "fall_back", "charge_move"}
    ):
        return ()
    source_rules_unit = rules_unit_view_by_id(
        state=context.state,
        unit_instance_id=context.triggering_unit_instance_id,
    )
    if source_rules_unit.owner_player_id != context.triggering_player_id:
        raise GameLifecycleError("Catalog move-completed mortal wounds source owner drifted.")
    index = ability_indexes_by_player_id.get(context.triggering_player_id)
    if index is None:
        raise GameLifecycleError("Catalog move-completed mortal wounds index is missing player.")
    accepted = _accepted_move_crossings(context=context)
    groups = [
        _accepted_move_crossing_group(
            context=context,
            army=_army_for_player(armies, player_id=context.triggering_player_id),
            index=index,
            key=key,
            accepted=crossing,
        )
        for key, crossing in accepted.items()
    ]
    source_roll_model_ids = _placed_alive_model_instance_ids_for_rules_unit(
        state=context.state,
        rules_unit_instance_id=source_rules_unit.unit_instance_id,
    )
    source_roll_model_id_set = frozenset(source_roll_model_ids)
    accepted_clauses = {(key[2], key[3]) for key in accepted}
    for component in source_rules_unit.components:
        component_model_ids = tuple(
            sorted(
                model.model_instance_id
                for model in component.unit.own_models
                if model.is_alive and model.model_instance_id in source_roll_model_id_set
            )
        )
        if not component_model_ids:
            continue
        for record in _unit_scoped_generic_records_for_all_timings(
            ability_index=index,
            unit=component.unit,
            current_model_instance_ids=component_model_ids,
        ):
            for clause in _clauses_from_record(record):
                if (record.record_id, clause.clause_id) in accepted_clauses and move_crossing_rule(
                    clause
                ) is not None:
                    continue
                group = _catalog_unit_move_completed_mortal_wounds_group_from_clause(
                    context=context,
                    record=record,
                    source_unit=component.unit,
                    source_rules_unit_instance_id=source_rules_unit.unit_instance_id,
                    roll_model_instance_ids=source_roll_model_ids,
                    clause=clause,
                )
                if group is not None and (
                    not group.once_per_turn
                    or not _catalog_move_completed_rule_used_this_turn(
                        decisions=_unit_move_completed_decisions(context),
                        state=context.state,
                        source_rule_id=group.source_rule_id,
                        source_rules_unit_instance_id=group.source_rules_unit_instance_id,
                        current_trigger_event_id=group.trigger_event_id,
                    )
                ):
                    groups.append(group)
    return tuple(sorted(groups, key=lambda group: group.sort_key))


def _catalog_unit_move_completed_mortal_wounds_group_from_clause(
    *,
    context: UnitMoveCompletedContext,
    record: AbilityCatalogRecord,
    source_unit: UnitInstance,
    source_rules_unit_instance_id: str,
    roll_model_instance_ids: tuple[str, ...],
    clause: RuleClause,
    accepted: _AcceptedMoveCrossing | None = None,
) -> CatalogUnitMoveCompletedMortalWoundsGroup | None:
    if type(context) is not UnitMoveCompletedContext:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires context.")
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires a record.")
    _validate_unit(source_unit)
    source_rules_unit_id = _validate_identifier(
        "source_rules_unit_instance_id",
        source_rules_unit_instance_id,
    )
    roll_model_ids = _validate_current_model_instance_ids(roll_model_instance_ids)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires a clause.")
    if not _clause_is_supported_unit_move_completed_mortal_wounds(clause):
        return None
    if clause.trigger is None:
        raise GameLifecycleError("Move-completed effect is missing its classified trigger.")
    timing_window = parameter_payload(clause.trigger.parameters)["timing_window"]
    crossing = move_crossing_rule(clause)
    if crossing is not None:
        if not crossing.matches(
            action=context.movement_action,
            phase=context.completed_phase,
            mover=context.triggering_player_id,
            turn_player=context.state.active_player_id,
        ):
            return None
    # A charge-move-end trigger follows the action, not the enclosing player's phase.
    elif (
        context.completed_phase not in {BattlePhase.CHARGE, BattlePhase.MOVEMENT}
        or ((timing_window == "charge_move_end") != (context.movement_action == "charge_move"))
        or (
            context.completed_phase is BattlePhase.CHARGE
            and context.movement_action != "charge_move"
        )
    ):
        return None
    supported_effects = tuple(
        (effect_index, effect)
        for effect_index, effect in enumerate(clause.effects)
        if crossing is not None or _effect_is_supported_unit_move_completed_mortal_wounds(effect)
    )
    if len(supported_effects) != 1:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds requires one supported effect."
        )
    effect_index, effect = supported_effects[0]
    parameters = parameter_payload(effect.parameters)
    source_model_id = None
    if accepted is not None:
        if crossing is None:
            raise GameLifecycleError("Accepted move crossing source no longer defines a crossing.")
        scoped_roll_model_ids = roll_model_ids
    else:
        scoped_roll_model_ids = scoped_roll_model_ids_for_effect(
            source_rules_unit=rules_unit_view_by_id(
                state=context.state,
                unit_instance_id=source_rules_unit_id,
            ),
            current_roll_model_instance_ids=roll_model_ids,
            effect_parameters=parameters,
        )
        if parameters.get("roll_count_scope") == "source_model":
            scoped_roll_model_ids = tuple(
                model.model_instance_id
                for model in source_unit.alive_own_models()
                if model.model_instance_id in scoped_roll_model_ids
            )
            if len(scoped_roll_model_ids) != 1:
                return None
            (source_model_id,) = scoped_roll_model_ids
        if crossing is not None and crossing.this_model:
            if record.source_kind is AbilitySourceKind.WARGEAR:
                current_component_ids = tuple(
                    model_id
                    for model_id in scoped_roll_model_ids
                    if model_id in source_unit.own_model_ids()
                )
                scoped_roll_model_ids = _record_current_wargear_bearer_model_ids(
                    record=record,
                    unit=source_unit,
                    current_model_instance_ids=current_component_ids,
                )
            else:
                component_ids = source_unit.own_model_ids()
                scoped_roll_model_ids = (
                    component_ids if set(component_ids).issubset(scoped_roll_model_ids) else ()
                )
            if len(scoped_roll_model_ids) != 1:
                return None
    if not scoped_roll_model_ids:
        return None
    target_candidates: tuple[tuple[str, str], ...]
    if accepted is not None:
        target_candidates = ((accepted.target_unit_id, accepted.target_player_id),)
    elif crossing is None:
        target_candidates = _unit_move_completed_mortal_wounds_target_candidates_for_clause(
            state=context.state,
            ruleset_descriptor=context.ruleset_descriptor,
            source_rules_unit_instance_id=source_rules_unit_id,
            clause=clause,
            source_model_id=source_model_id,
        )
    else:
        target_candidates = crossed_enemy_rules_units(
            state=context.state,
            decisions=_unit_move_completed_decisions(context),
            source_rules_unit_id=source_rules_unit_id,
            source_player_id=context.triggering_player_id,
            trigger_event_id=context.trigger_event_id,
            path_model_ids=scoped_roll_model_ids,
            excluded_keywords=crossing.excluded_keywords,
        )
    if not target_candidates:
        return None
    restriction_effect = next(
        (
            candidate
            for candidate in clause.effects
            if candidate.kind is RuleEffectKind.GRANT_ABILITY
            and parameter_payload(candidate.parameters).get("ability")
            == "stratagem_target_restriction"
        ),
        None,
    )
    restriction_parameters = (
        {} if restriction_effect is None else parameter_payload(restriction_effect.parameters)
    )
    forbidden_handler_ids = restriction_parameters.get("forbidden_stratagem_handler_ids", ())
    if not isinstance(forbidden_handler_ids, tuple) or not all(
        type(value) is str for value in forbidden_handler_ids
    ):
        raise GameLifecycleError("Catalog stratagem target restriction handler IDs are malformed.")
    return CatalogUnitMoveCompletedMortalWoundsGroup(
        record=record,
        source_unit=source_unit,
        source_rules_unit_instance_id=source_rules_unit_id,
        player_id=context.triggering_player_id,
        clause=clause,
        effect_index=effect_index,
        roll_threshold=(
            _int_parameter(parameters, key="success_threshold")
            if crossing is None
            else crossing.success_threshold
        ),
        mortal_wounds_expression=(
            MoveCompletedDamageTiers(
                tuple(_catalog_mortal_wounds_dice_expression(token) for token in tiers)
            )
            if (tiers := _move_completed_damage_tier_tokens(parameters)) is not None
            else _catalog_mortal_wounds_dice_expression(
                _string_parameter(parameters, key="mortal_wounds_expression")
            )
        ),
        engagement_range_source_model_id=source_model_id,
        once_per_turn=crossing is None and parameters.get("usage_limit") != "each_charge_move",
        maximum_mortal_wounds=_optional_positive_int_parameter(
            parameters, key="maximum_mortal_wounds"
        ),
        optional=_clause_is_optional_move_completed_ability(clause),
        forbidden_stratagem_handler_ids=tuple(forbidden_handler_ids),
        target_range_inches=_unit_move_completed_target_range_inches(clause),
        target_requires_visibility=_unit_move_completed_target_requires_visibility(clause),
        roll_model_instance_ids=scoped_roll_model_ids,
        crossing=crossing,
        trigger_event_id=context.trigger_event_id,
        movement_action=context.movement_action,
        options=tuple(
            CatalogUnitMoveCompletedMortalWoundsTargetOption(
                option_id=_unit_move_completed_mortal_wounds_target_option_id(
                    record=record,
                    source_rules_unit_instance_id=source_rules_unit_id,
                    clause=clause,
                    effect_index=effect_index,
                    target_unit_instance_id=target_unit_id,
                ),
                target_unit_instance_id=target_unit_id,
                target_player_id=target_player_id,
            )
            for target_unit_id, target_player_id in target_candidates
        ),
    )


def _catalog_post_shoot_hit_target_status_groups_from_clause(
    *,
    context: AttackSequenceCompletedContext,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    clause: RuleClause,
) -> tuple[CatalogPostShootHitTargetStatusGroup, ...]:
    _validate_game_state(context.state)
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog post-shoot status requires an ability record.")
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-shoot status requires a rule clause.")
    if not _clause_is_supported_post_shoot_hit_target_status_denial(clause):
        return ()
    if clause.trigger is None:
        raise GameLifecycleError("Catalog post-shoot status classification lost its trigger.")
    supported_effects = tuple(
        (effect_index, effect)
        for effect_index, effect in enumerate(clause.effects)
        if _effect_is_supported_status_denial(effect)
    )
    if len(supported_effects) != 1:
        raise GameLifecycleError("Catalog post-shoot status requires one supported effect.")
    effect_index, effect = supported_effects[0]
    parameters = parameter_payload(effect.parameters)
    status = _required_string_parameter(parameters, key="status")
    status_label = _required_string_parameter(parameters, key="status_label")
    target_scope = _required_string_parameter(parameters, key="target_scope")
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    weapon_names = _optional_named_weapon_names(trigger_parameters) or ()
    source_model_ids = _post_shoot_status_source_model_ids(
        record=record,
        unit=unit,
        current_model_instance_ids=current_ids,
        clause=clause,
        attack_sequence=context.attack_sequence,
    )
    groups: list[CatalogPostShootHitTargetStatusGroup] = []
    for source_model_id in source_model_ids:
        hit_target_ids = successful_hit_target_unit_ids_for_sequence(
            decisions=context.decisions,
            sequence=context.attack_sequence,
            attacker_model_instance_id=source_model_id,
            weapon_names=weapon_names,
        )
        options = tuple(
            CatalogPostShootHitTargetStatusOption(
                option_id=_post_shoot_hit_target_status_option_id(
                    record=record,
                    unit=unit,
                    clause=clause,
                    effect_index=effect_index,
                    status=status,
                    source_model_instance_id=source_model_id,
                    target_unit_instance_id=target_unit_id,
                ),
                target_unit_instance_id=target_unit_id,
            )
            for target_unit_id in hit_target_ids
            if _post_shoot_hit_target_status_target_is_eligible(
                state=context.state,
                attacker_player_id=context.attack_sequence.attacker_player_id,
                target_unit_instance_id=target_unit_id,
            )
        )
        if not options:
            continue
        groups.append(
            CatalogPostShootHitTargetStatusGroup(
                record=record,
                unit=unit,
                clause=clause,
                effect_index=effect_index,
                status=status,
                status_label=status_label,
                target_scope=target_scope,
                source_model_instance_id=source_model_id,
                attack_sequence=context.attack_sequence,
                attack_sequence_completed_event_id=context.attack_sequence_completed_event_id,
                options=options,
            )
        )
    return tuple(sorted(groups, key=lambda group: group.sort_key))


def _named_weapon_ability_choice_option_from_effect(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    clause: RuleClause,
    effect_index: int,
    effect: RuleEffectSpec,
) -> CatalogNamedWeaponAbilityChoiceOption | None:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog named weapon ability choice requires an ability record.")
    _validate_unit(unit)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog named weapon ability choice requires a rule clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError(
            "Catalog named weapon ability choice effect_index must be non-negative."
        )
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog named weapon ability choice requires a rule effect.")
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return None
    parameters = parameter_payload(effect.parameters)
    keyword = _weapon_keyword_from_parameters(parameters)
    if keyword is None:
        return None
    if not _weapon_ability_choice_has_supported_runtime_shape(parameters, keyword=keyword):
        return None
    selection_group_id = _required_string_parameter(parameters, key="selection_group_id")
    selection_option_id = _required_string_parameter(parameters, key="selection_option_id")
    return CatalogNamedWeaponAbilityChoiceOption(
        option_id=(
            f"{CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID}:"
            f"{unit.unit_instance_id}:{record.record_id}:{clause.clause_id}:"
            f"{selection_group_id}:{selection_option_id}"
        ),
        selection_option_id=selection_option_id,
        selection_option_index=_required_positive_int_parameter(
            parameters,
            key="selection_option_index",
        ),
        keyword=keyword,
        weapon_ability_value=_optional_weapon_ability_choice_value_parameter(parameters),
        ability=_weapon_ability_descriptor_for_grant(parameters=parameters, keyword=keyword),
        effect_index=effect_index,
    )


def _post_shoot_status_source_model_ids(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    clause: RuleClause,
    attack_sequence: AttackSequence,
) -> tuple[str | None, ...]:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog post-shoot status requires an ability record.")
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    if type(clause) is not RuleClause or clause.trigger is None:
        raise GameLifecycleError("Catalog post-shoot status requires a triggered clause.")
    if type(attack_sequence) is not AttackSequence:
        raise GameLifecycleError("Catalog post-shoot status requires an AttackSequence.")
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    subject = _required_string_parameter(trigger_parameters, key="subject")
    if subject == "this_unit":
        return (None,)
    if subject not in {"this_model", "bearer"}:
        raise GameLifecycleError("Catalog post-shoot status has unsupported subject.")
    candidate_ids = (
        _record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_ids,
        )
        if record.source_kind is AbilitySourceKind.WARGEAR
        else current_ids
    )
    shot_model_ids = {pool.attacker_model_instance_id for pool in attack_sequence.attack_pools}
    return tuple(model_id for model_id in candidate_ids if model_id in shot_model_ids)


def _post_shoot_hit_target_status_target_is_eligible(
    *,
    state: GameState,
    attacker_player_id: str,
    target_unit_instance_id: str,
) -> bool:
    attacker_id = _validate_identifier("attacker_player_id", attacker_player_id)
    target_id = _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    return target.owner_player_id != attacker_id and bool(target.alive_models())


def _unit_move_completed_mortal_wounds_target_candidates(
    *,
    state: GameState,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit_instance_id: str,
    source_model_id: str | None = None,
) -> tuple[tuple[str, str], ...]:
    from warhammer40k_core.engine.physical_engagement import (
        geometry_models_are_physically_engaged,
    )

    _validate_game_state(state)
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires ruleset.")
    source_rules_unit_id = _validate_identifier(
        "source_rules_unit_instance_id",
        source_rules_unit_instance_id,
    )
    source_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source_rules_unit_id,
    )
    if not rules_unit_has_present_model(state=state, rules_unit=source_rules_unit):
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    source_models = (
        tuple(
            model
            for model in present_geometry_models_for_rules_unit(
                state=state, unit_instance_id=source_rules_unit.unit_instance_id
            )
            if model.model_id == source_model_id
        )
        if source_model_id is not None
        else ()
    )
    if source_model_id is not None and not source_models:
        return ()
    candidates: list[tuple[str, str]] = []
    for target_rules_unit in _rules_unit_views_for_other_players(
        state=state,
        player_id=source_rules_unit.owner_player_id,
    ):
        if not rules_unit_has_present_model(state=state, rules_unit=target_rules_unit):
            continue
        if source_model_id is not None:
            engaged = geometry_models_are_physically_engaged(
                first_models=source_models,
                second_models=present_geometry_models_for_rules_unit(
                    state=state, unit_instance_id=target_rules_unit.unit_instance_id
                ),
                ruleset_descriptor=ruleset_descriptor,
            )
        else:
            engaged = scenario_rules_units_are_physically_engaged(
                scenario=scenario,
                ruleset_descriptor=ruleset_descriptor,
                first_unit_instance_id=source_rules_unit.unit_instance_id,
                second_unit_instance_id=target_rules_unit.unit_instance_id,
            )
        if engaged:
            candidates.append(
                (
                    target_rules_unit.unit_instance_id,
                    target_rules_unit.owner_player_id,
                )
            )
    return tuple(sorted(candidates))


def _unit_move_completed_mortal_wounds_target_candidates_for_clause(
    *,
    state: GameState,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit_instance_id: str,
    clause: RuleClause,
    source_model_id: str | None,
) -> tuple[tuple[str, str], ...]:
    range_inches = _unit_move_completed_target_range_inches(clause)
    if range_inches is None:
        return _unit_move_completed_mortal_wounds_target_candidates(
            state=state,
            ruleset_descriptor=ruleset_descriptor,
            source_rules_unit_instance_id=source_rules_unit_instance_id,
            source_model_id=source_model_id,
        )
    source_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source_rules_unit_instance_id,
    )
    candidate_ids = _visible_enemy_rules_unit_ids_for_source(
        state=state,
        ruleset_descriptor=ruleset_descriptor,
        source_unit_instance_id=source_rules_unit.unit_instance_id,
        range_inches=range_inches,
    )
    candidates: set[tuple[str, str]] = set()
    for candidate_id in candidate_ids:
        target = rules_unit_view_by_id(state=state, unit_instance_id=candidate_id)
        candidates.add((target.unit_instance_id, target.owner_player_id))
    return tuple(sorted(candidates))


def _visible_enemy_rules_unit_ids_for_source(
    *,
    state: GameState,
    ruleset_descriptor: RulesetDescriptor,
    source_unit_instance_id: str,
    range_inches: int,
) -> tuple[str, ...]:
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Visible enemy rules-unit query requires a RulesetDescriptor.")
    if type(range_inches) is not int or range_inches <= 0:
        raise GameLifecycleError("Visible enemy rules-unit range must be positive.")
    if state.battlefield_state is None:
        raise GameLifecycleError("Visible enemy rules-unit query requires battlefield state.")
    source_rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=source_unit_instance_id)
    source_models = present_geometry_models_for_rules_unit(
        state=state,
        unit_instance_id=source_rules_unit.unit_instance_id,
    )
    if not source_models:
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    candidate_ids: list[str] = []
    for target_rules_unit in _rules_unit_views_for_other_players(
        state=state,
        player_id=source_rules_unit.owner_player_id,
    ):
        target_models = present_geometry_models_for_rules_unit(
            state=state,
            unit_instance_id=target_rules_unit.unit_instance_id,
        )
        if not target_models or not any(
            source_model.range_to(target_model) <= range_inches
            for source_model in source_models
            for target_model in target_models
        ):
            continue
        visible = any(
            state.battlefield_state.unit_placement_or_none(component.unit.unit_instance_id)
            is not None
            and unit_has_line_of_sight_to_target(
                state=state,
                scenario=scenario,
                ruleset_descriptor=ruleset_descriptor,
                observing_unit=component.unit,
                target_unit_id=target_rules_unit.unit_instance_id,
                placed_alive_models_only=False,
                terrain_features=state.battlefield_state.terrain_features,
                terrain_areas=(
                    () if state.mission_setup is None else state.mission_setup.terrain_areas
                ),
            )
            for component in source_rules_unit.components
        )
        if visible:
            candidate_ids.append(target_rules_unit.unit_instance_id)
    return tuple(sorted(candidate_ids))


def _unit_move_completed_target_range_inches(clause: RuleClause) -> int | None:
    distance_conditions = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.DISTANCE_PREDICATE
        and parameter_payload(condition.parameters).get("predicate") == "within"
    )
    if not distance_conditions:
        return None
    if len(distance_conditions) != 1:
        raise GameLifecycleError("Catalog move-completed target range is ambiguous.")
    value = parameter_payload(distance_conditions[0].parameters).get("distance_inches")
    if type(value) is not int or value <= 0:
        raise GameLifecycleError("Catalog move-completed target range must be positive.")
    return value


def _unit_move_completed_target_requires_visibility(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.VISIBILITY_PREDICATE
        and parameter_payload(condition.parameters).get("predicate") == "visible_to"
        for condition in clause.conditions
    )


def _clause_is_optional_move_completed_ability(clause: RuleClause) -> bool:
    if clause.trigger is None:
        return False
    return parameter_payload(clause.trigger.parameters).get("optional") is True


def _unit_move_completed_mortal_wounds_target_is_eligible(
    *,
    state: GameState,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit_instance_id: str,
    target_unit_instance_id: str,
    target_player_id: str,
    target_range_inches: int | None = None,
    target_requires_visibility: bool = False,
    source_model_id: str | None = None,
) -> bool:
    target_unit_id = _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    target_player = _validate_identifier("target_player_id", target_player_id)
    if target_range_inches is not None:
        source = rules_unit_view_by_id(
            state=state,
            unit_instance_id=source_rules_unit_instance_id,
        )
        if target_requires_visibility is not True:
            raise GameLifecycleError("Ranged move-completed targets require visibility semantics.")
        if target_player == source.owner_player_id:
            return False
        return target_unit_id in _visible_enemy_rules_unit_ids_for_source(
            state=state,
            ruleset_descriptor=ruleset_descriptor,
            source_unit_instance_id=source.unit_instance_id,
            range_inches=target_range_inches,
        )
    return (
        target_unit_id,
        target_player,
    ) in _unit_move_completed_mortal_wounds_target_candidates(
        state=state,
        ruleset_descriptor=ruleset_descriptor,
        source_rules_unit_instance_id=source_rules_unit_instance_id,
        source_model_id=source_model_id,
    )


def _unit_move_completed_mortal_wounds_target_option_id(
    *,
    record: AbilityCatalogRecord,
    source_rules_unit_instance_id: str,
    clause: RuleClause,
    effect_index: int,
    target_unit_instance_id: str,
) -> str:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires a record.")
    source_rules_unit_id = _validate_identifier(
        "source_rules_unit_instance_id",
        source_rules_unit_instance_id,
    )
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires a clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds effect_index must be non-negative."
        )
    target_unit_id = _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    return (
        f"{CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID}:"
        f"{source_rules_unit_id}:{record.record_id}:{clause.clause_id}:"
        f"effect-{effect_index:03d}:target-{target_unit_id}"
    )


def _post_shoot_hit_target_status_option_id(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    clause: RuleClause,
    effect_index: int,
    status: str,
    source_model_instance_id: str | None,
    target_unit_instance_id: str,
) -> str:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog post-shoot status requires an ability record.")
    _validate_unit(unit)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-shoot status requires a rule clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError("Catalog post-shoot status effect_index must be non-negative.")
    source_token = (
        "unit"
        if source_model_instance_id is None
        else _validate_identifier("source_model_instance_id", source_model_instance_id)
    )
    target_token = _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    return (
        f"{CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID}:{unit.unit_instance_id}:"
        f"{record.record_id}:{clause.clause_id}:effect-{effect_index:03d}:"
        f"source-{source_token}:target-{target_token}:"
        f"{_validate_identifier('status', status)}"
    )


def _named_weapon_ability_choice_target_model_ids(
    *,
    army_catalog: ArmyCatalog,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    target_scope: str,
    weapon_names: tuple[str, ...],
) -> tuple[str, ...]:
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    target_scope = _validate_named_weapon_choice_target_scope(target_scope)
    names = _validate_named_weapon_names(weapon_names)
    if target_scope == "this_model" and record.source_kind is AbilitySourceKind.WARGEAR:
        candidate_ids = _record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_ids,
        )
    else:
        candidate_ids = current_ids
    if not candidate_ids:
        return ()
    target_ids = tuple(
        sorted(
            model.model_instance_id
            for model in unit.own_models
            if model.model_instance_id in candidate_ids
            and model.is_alive
            and _model_has_named_weapon(
                army_catalog=army_catalog,
                model=model,
                weapon_names=names,
            )
        )
    )
    if not target_ids:
        raise GameLifecycleError(
            "Catalog named weapon ability choice target models lack the named weapon."
        )
    return target_ids


def _model_has_named_weapon(
    *,
    army_catalog: ArmyCatalog,
    model: ModelInstance,
    weapon_names: tuple[str, ...],
) -> bool:
    return bool(
        equipped_named_weapon_profile_ids(
            army_catalog=army_catalog, model=model, weapon_names=weapon_names
        )
    )


def _current_placed_alive_model_instance_ids_for_unit(
    *,
    state: GameState,
    unit: UnitInstance,
) -> tuple[str, ...]:
    _validate_game_state(state)
    _validate_unit(unit)
    return tuple(
        model.model_instance_id
        for model in _rules_units.placed_alive_models_for_component_unit(
            state=state,
            unit_instance_id=unit.unit_instance_id,
        )
    )


def _placed_alive_model_instance_ids_for_rules_unit(
    *,
    state: GameState,
    rules_unit_instance_id: str,
) -> tuple[str, ...]:
    _validate_game_state(state)
    rules_unit_id = _validate_identifier("rules_unit_instance_id", rules_unit_instance_id)
    if state.battlefield_state is None:
        return ()
    placed_model_ids = frozenset(state.battlefield_state.placed_model_ids())
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=rules_unit_id)
    return tuple(
        sorted(
            model.model_instance_id
            for model in rules_unit.alive_models()
            if model.model_instance_id in placed_model_ids
        )
    )


def _rules_unit_views_for_other_players(
    *,
    state: GameState,
    player_id: str,
) -> tuple[RulesUnitView, ...]:
    _validate_game_state(state)
    owning_player_id = _validate_identifier("player_id", player_id)
    return tuple(
        view
        for view in rules_unit_views_for_state(state=state)
        if view.owner_player_id != owning_player_id
    )


def _catalog_named_weapon_ability_choice_group_resolved(
    *,
    state: GameState,
    unit_instance_id: str,
    catalog_record_id: str,
    clause_id: str,
    selection_group_id: str,
) -> bool:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    requested_record_id = _validate_identifier("catalog_record_id", catalog_record_id)
    requested_clause_id = _validate_identifier("clause_id", clause_id)
    requested_group_id = _validate_identifier("selection_group_id", selection_group_id)
    for effect in state.persisting_effects_for_unit(requested_unit_id):
        if not isinstance(effect.effect_payload, dict):
            continue
        payload = cast(dict[str, object], effect.effect_payload)
        if payload.get("effect_kind") != CATALOG_NAMED_WEAPON_ABILITY_CHOICE_EFFECT_KIND:
            continue
        if (
            payload.get("catalog_record_id") == requested_record_id
            and payload.get("clause_id") == requested_clause_id
            and payload.get("selection_group_id") == requested_group_id
        ):
            return True
    return False


def _named_weapon_ability_choice_request_payload(
    *,
    state: GameState,
    group: CatalogNamedWeaponAbilityChoiceGroup,
) -> dict[str, object]:
    return {
        **_named_weapon_ability_choice_base_payload(state=state, group=group),
        "available_named_weapon_ability_option_ids": [option.option_id for option in group.options],
        "available_named_weapon_ability_choices": [
            _named_weapon_ability_choice_selection_payload(option) for option in group.options
        ],
    }


def _named_weapon_ability_choice_option_payload(
    *,
    state: GameState,
    group: CatalogNamedWeaponAbilityChoiceGroup,
    option: CatalogNamedWeaponAbilityChoiceOption,
) -> dict[str, object]:
    return {
        **_named_weapon_ability_choice_base_payload(state=state, group=group),
        "selected_named_weapon_ability_choice": (
            _named_weapon_ability_choice_selection_payload(option)
        ),
    }


def _named_weapon_ability_choice_base_payload(
    *,
    state: GameState,
    group: CatalogNamedWeaponAbilityChoiceGroup,
) -> dict[str, object]:
    return {
        "submission_kind": SELECT_CATALOG_NAMED_WEAPON_ABILITY_CHOICE_SUBMISSION_KIND,
        "hook_id": CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.SHOOTING.value,
        "active_player_id": state.active_player_id,
        "catalog_record_id": group.record.record_id,
        "ability_id": group.record.definition.ability_id,
        "ability_name": group.record.definition.name,
        "source_rule_id": group.record.definition.source_id,
        "unit_instance_id": group.unit.unit_instance_id,
        "clause_id": group.clause.clause_id,
        "selection_group_id": group.selection_group_id,
        "target_scope": group.target_scope,
        "weapon_names": list(group.weapon_names),
        "target_model_instance_ids": list(group.target_model_instance_ids),
    }


def post_shoot_hit_target_status_request_payload(
    *,
    state: GameState,
    group: CatalogPostShootHitTargetStatusGroup,
) -> dict[str, object]:
    return {
        **_post_shoot_hit_target_status_base_payload(state=state, group=group),
        "available_target_unit_instance_ids": [
            option.target_unit_instance_id for option in group.options
        ],
        "available_post_shoot_hit_target_status_options": [
            _post_shoot_hit_target_status_selection_payload(option) for option in group.options
        ],
    }


def post_shoot_hit_target_status_option_payload(
    *,
    state: GameState,
    group: CatalogPostShootHitTargetStatusGroup,
    option: CatalogPostShootHitTargetStatusOption,
) -> dict[str, object]:
    return {
        **_post_shoot_hit_target_status_base_payload(state=state, group=group),
        "selected_post_shoot_hit_target_status": (
            _post_shoot_hit_target_status_selection_payload(option)
        ),
    }


def _post_shoot_hit_target_status_base_payload(
    *,
    state: GameState,
    group: CatalogPostShootHitTargetStatusGroup,
) -> dict[str, object]:
    return {
        "submission_kind": SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SUBMISSION_KIND,
        "hook_id": CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.SHOOTING.value,
        "active_player_id": state.active_player_id,
        "player_id": group.attack_sequence.attacker_player_id,
        "catalog_record_id": group.record.record_id,
        "ability_id": group.record.definition.ability_id,
        "ability_name": group.record.definition.name,
        "source_rule_id": group.record.definition.source_id,
        "rule_ir_hash": _rule_ir_from_record(group.record).ir_hash(),
        "unit_instance_id": group.unit.unit_instance_id,
        "source_model_instance_id": group.source_model_instance_id,
        "clause_id": group.clause.clause_id,
        "effect_index": group.effect_index,
        "status": group.status,
        "status_label": group.status_label,
        "operation": "deny",
        "target_scope": group.target_scope,
        "attack_sequence_id": group.attack_sequence.sequence_id,
        "attack_sequence_completed_event_id": group.attack_sequence_completed_event_id,
        "attack_sequence": group.attack_sequence.to_payload(),
    }


def _post_shoot_hit_target_status_selection_payload(
    option: CatalogPostShootHitTargetStatusOption,
) -> dict[str, object]:
    return {
        "option_id": option.option_id,
        "target_unit_instance_id": option.target_unit_instance_id,
    }


def post_shoot_hit_target_status_option_label(
    *,
    group: CatalogPostShootHitTargetStatusGroup,
    option: CatalogPostShootHitTargetStatusOption,
) -> str:
    return f"Deny {group.status_label} to {option.target_unit_instance_id}"


def _unit_move_completed_mortal_wounds_target_request_payload(
    *,
    state: GameState,
    phase: BattlePhase,
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
) -> dict[str, object]:
    return {
        **_unit_move_completed_mortal_wounds_target_base_payload(
            state=state, phase=phase, group=group
        ),
        "available_target_unit_instance_ids": [
            option.target_unit_instance_id for option in group.options
        ],
        "available_unit_move_completed_mortal_wounds_target_options": [
            _unit_move_completed_mortal_wounds_target_selection_payload(option)
            for option in group.options
        ],
    }


def _unit_move_completed_mortal_wounds_target_option_payload(
    *,
    state: GameState,
    phase: BattlePhase,
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
    option: CatalogUnitMoveCompletedMortalWoundsTargetOption,
) -> dict[str, object]:
    return {
        **_unit_move_completed_mortal_wounds_target_base_payload(
            state=state, phase=phase, group=group
        ),
        "selected_unit_move_completed_mortal_wounds_target": (
            _unit_move_completed_mortal_wounds_target_selection_payload(option)
        ),
    }


def _unit_move_completed_mortal_wounds_decline_payload(
    *,
    state: GameState,
    phase: BattlePhase,
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
) -> dict[str, object]:
    return {
        **_unit_move_completed_mortal_wounds_target_base_payload(
            state=state, phase=phase, group=group
        ),
        "declined_unit_move_completed_mortal_wounds": True,
    }


def _unit_move_completed_mortal_wounds_target_base_payload(
    *,
    state: GameState,
    phase: BattlePhase,
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
) -> dict[str, object]:
    crossing = group.crossing
    roll_count_scope = "each_model_in_this_unit"
    if group.engagement_range_source_model_id is not None:
        roll_count_scope = "source_model"
    if crossing is not None and crossing.fixed_roll_count is not None:
        roll_count_scope = "fixed"
    return {
        "submission_kind": (
            SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SUBMISSION_KIND
        ),
        "hook_id": CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": phase.value,
        "active_player_id": state.active_player_id,
        "player_id": group.player_id,
        "catalog_record_id": group.record.record_id,
        "ability_id": group.record.definition.ability_id,
        "ability_name": group.record.definition.name,
        "source_rule_id": group.source_rule_id,
        "source_rules_unit_instance_id": group.source_rules_unit_instance_id,
        "source_unit_instance_id": group.source_unit.unit_instance_id,
        "clause_id": group.clause.clause_id,
        "effect_index": group.effect_index,
        "roll_threshold": group.roll_threshold,
        "roll_expression": "D6",
        "roll_count_scope": roll_count_scope,
        **(
            {"engagement_range_source_model_id": group.engagement_range_source_model_id}
            if group.engagement_range_source_model_id is not None
            else {}
        ),
        **(
            {}
            if crossing is None
            else {
                "target_crossed_by_movement": True,
                "excluded_target_keywords": list(crossing.excluded_keywords),
                "roll_count": crossing.fixed_roll_count or len(group.roll_model_instance_ids),
            }
        ),
        "mortal_wounds_expression": _mortal_wounds_expression_token(group.mortal_wounds_expression),
        "maximum_mortal_wounds": group.maximum_mortal_wounds,
        "optional": group.optional,
        "forbidden_stratagem_handler_ids": list(group.forbidden_stratagem_handler_ids),
        "target_range_inches": group.target_range_inches,
        "target_requires_visibility": group.target_requires_visibility,
        "roll_model_instance_ids": list(group.roll_model_instance_ids),
        "trigger_event_id": group.trigger_event_id,
        "movement_action": group.movement_action,
    }


def _unit_move_completed_mortal_wounds_decline_option_id(
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
) -> str:
    return (
        f"{CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID}:decline:"
        f"{group.source_rules_unit_instance_id}:{group.record.record_id}:"
        f"{group.clause.clause_id}:effect-{group.effect_index:03d}:"
        f"{group.trigger_event_id}"
    )


def _unit_move_completed_mortal_wounds_target_selection_payload(
    option: CatalogUnitMoveCompletedMortalWoundsTargetOption,
) -> dict[str, object]:
    return {
        "option_id": option.option_id,
        "target_unit_instance_id": option.target_unit_instance_id,
        "target_player_id": option.target_player_id,
    }


def _unit_move_completed_mortal_wounds_target_option_label(
    option: CatalogUnitMoveCompletedMortalWoundsTargetOption,
) -> str:
    return f"Inflict mortal wounds on {option.target_unit_instance_id}"


def _unit_move_completed_mortal_wounds_effect_payload(
    *,
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
    option: CatalogUnitMoveCompletedMortalWoundsTargetOption,
    roll_model_instance_id: str | None,
    roll_index: int,
) -> JsonValue:
    roll_identity = (
        {"roll_index": roll_index}
        if roll_model_instance_id is None
        else {
            "roll_model_instance_id": _validate_identifier(
                "roll_model_instance_id", roll_model_instance_id
            )
        }
    )
    return validate_json_value(
        {
            "effect_kind": "catalog_unit_move_completed_mortal_wounds",
            "catalog_record_id": group.record.record_id,
            "ability_id": group.record.definition.ability_id,
            "ability_name": group.record.definition.name,
            "catalog_source_rule_id": group.source_rule_id,
            "player_id": group.player_id,
            "source_rules_unit_instance_id": group.source_rules_unit_instance_id,
            "source_unit_instance_id": group.source_unit.unit_instance_id,
            "clause_id": group.clause.clause_id,
            "effect_index": group.effect_index,
            **roll_identity,
            "roll_threshold": group.roll_threshold,
            "roll_expression": "D6",
            "mortal_wounds_expression": _mortal_wounds_expression_token(
                group.mortal_wounds_expression
            ),
            "maximum_mortal_wounds": group.maximum_mortal_wounds,
            "target_unit_instance_id": option.target_unit_instance_id,
            "target_player_id": option.target_player_id,
            "trigger_event_id": group.trigger_event_id,
            "movement_action": group.movement_action,
        }
    )


type _PostShootHitTargetStatusGroupKey = tuple[str, str, str, str, int, str, str, str]
type _UnitMoveCompletedMortalWoundsGroupKey = tuple[str, str, str, str, int, str]


def post_shoot_hit_target_status_group_key(
    group: CatalogPostShootHitTargetStatusGroup,
) -> _PostShootHitTargetStatusGroupKey:
    if type(group) is not CatalogPostShootHitTargetStatusGroup:
        raise GameLifecycleError("Catalog post-shoot status requires a group.")
    return (
        group.attack_sequence_completed_event_id,
        group.attack_sequence.sequence_id,
        group.record.record_id,
        group.clause.clause_id,
        group.effect_index,
        group.status,
        group.unit.unit_instance_id,
        "" if group.source_model_instance_id is None else group.source_model_instance_id,
    )


def resolved_post_shoot_hit_target_status_group_keys(
    decisions: DecisionController,
) -> frozenset[_PostShootHitTargetStatusGroupKey]:
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Catalog post-shoot status resolution lookup requires decisions.")
    keys: set[_PostShootHitTargetStatusGroupKey] = set()
    for event in decisions.event_log.records:
        if event.event_type != CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SELECTED_EVENT:
            continue
        payload = event.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError(
                "Catalog post-shoot status selected event payload must be an object."
            )
        payload_object = cast(dict[str, object], payload)
        source_model_id = payload_object.get("source_model_instance_id")
        if source_model_id is not None and type(source_model_id) is not str:
            raise GameLifecycleError(
                "Catalog post-shoot status selected event source_model_instance_id is invalid."
            )
        keys.add(
            (
                _payload_string(payload_object, key="attack_sequence_completed_event_id"),
                _payload_string(payload_object, key="attack_sequence_id"),
                _payload_string(payload_object, key="catalog_record_id"),
                _payload_string(payload_object, key="clause_id"),
                _payload_int(payload_object, key="effect_index"),
                _payload_string(payload_object, key="status"),
                _payload_string(payload_object, key="unit_instance_id"),
                "" if source_model_id is None else source_model_id,
            )
        )
    return frozenset(keys)


def _unit_move_completed_mortal_wounds_group_key(
    group: CatalogUnitMoveCompletedMortalWoundsGroup,
) -> _UnitMoveCompletedMortalWoundsGroupKey:
    if type(group) is not CatalogUnitMoveCompletedMortalWoundsGroup:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires a group.")
    return (
        group.trigger_event_id,
        group.source_rules_unit_instance_id,
        group.record.record_id,
        group.clause.clause_id,
        group.effect_index,
        group.movement_action,
    )


def _selected_unit_move_completed_mortal_wounds_group_keys(
    decisions: DecisionController,
) -> frozenset[_UnitMoveCompletedMortalWoundsGroupKey]:
    return frozenset(_selected_unit_move_completed_mortal_wounds_targets(decisions))


def _resolved_unit_move_completed_mortal_wounds_group_keys(
    decisions: DecisionController,
) -> frozenset[_UnitMoveCompletedMortalWoundsGroupKey]:
    resolved = set(_selected_unit_move_completed_mortal_wounds_group_keys(decisions))
    for event in decisions.event_log.records:
        if event.event_type != CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_DECLINED_EVENT:
            continue
        if not isinstance(event.payload, dict):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds declined payload must be an object."
            )
        payload = cast(dict[str, object], event.payload)
        resolved.add(
            (
                _payload_string(payload, key="trigger_event_id"),
                _payload_string(payload, key="source_rules_unit_instance_id"),
                _payload_string(payload, key="catalog_record_id"),
                _payload_string(payload, key="clause_id"),
                _payload_int(payload, key="effect_index"),
                _payload_string(payload, key="movement_action"),
            )
        )
    return frozenset(resolved)


def _catalog_move_completed_rule_used_this_turn(
    *,
    decisions: DecisionController,
    state: GameState,
    source_rule_id: str,
    source_rules_unit_instance_id: str,
    current_trigger_event_id: str,
) -> bool:
    requested_rule_id = _validate_identifier("source_rule_id", source_rule_id)
    requested_unit_id = _validate_identifier(
        "source_rules_unit_instance_id", source_rules_unit_instance_id
    )
    current_trigger_id = _validate_identifier("current_trigger_event_id", current_trigger_event_id)
    for event in decisions.event_log.records:
        if event.event_type != CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SELECTED_EVENT:
            continue
        if not isinstance(event.payload, dict):
            raise GameLifecycleError("Catalog move-completed selected payload must be an object.")
        payload = cast(dict[str, object], event.payload)
        if (
            payload.get("battle_round") == state.battle_round
            and payload.get("active_player_id") == state.active_player_id
            and payload.get("source_rule_id") == requested_rule_id
            and payload.get("source_rules_unit_instance_id") == requested_unit_id
            and payload.get("trigger_event_id") != current_trigger_id
        ):
            return True
    return False


@dataclass(frozen=True, slots=True)
class _AcceptedMoveCrossing:
    source_unit_id: str
    model_ids: tuple[str, ...]
    target_unit_id: str
    target_player_id: str


def _accepted_move_crossings(
    *, context: UnitMoveCompletedContext
) -> dict[_UnitMoveCompletedMortalWoundsGroupKey, _AcceptedMoveCrossing]:
    if context.movement_action != "normal_move":
        return {}
    ordinal = context.trigger_event_id.removeprefix("event-")
    if not context.trigger_event_id.startswith("event-") or not ordinal.isdecimal():
        raise GameLifecycleError("Move crossing requires a recorded movement occurrence.")
    decisions = _unit_move_completed_decisions(context)
    accepted: dict[_UnitMoveCompletedMortalWoundsGroupKey, _AcceptedMoveCrossing] = {}
    # Event IDs are one-based. The same number starts the suffix after this event.
    for event in decisions.event_log.records_since(int(ordinal)):
        if (
            event.event_type != CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SELECTED_EVENT
            or not isinstance(payload := event.payload, dict)
            or payload.get("trigger_event_id") != context.trigger_event_id
        ):
            continue
        key = _move_completed_target_event_key(payload)
        if key[1] != context.triggering_unit_instance_id or key[5] != context.movement_action:
            raise GameLifecycleError("Move crossing selection occurrence drifted.")
        crossing = _accepted_move_crossing_from_selection(decisions, key, payload)
        if crossing is not None:
            if key in accepted:
                raise GameLifecycleError(
                    "Move crossing occurrence has more than one accepted target."
                )
            accepted[key] = crossing
    return accepted


def _accepted_move_crossing_from_selection(
    decisions: DecisionController,
    key: _UnitMoveCompletedMortalWoundsGroupKey,
    event_payload: dict[str, JsonValue],
) -> _AcceptedMoveCrossing | None:
    request_id = _payload_string(event_payload, key="request_id")
    result_id = _payload_string(event_payload, key="result_id")
    accepted = tuple(
        row
        for row in decisions.records
        if row.request.request_id == request_id and row.result.result_id == result_id
    )
    if len(accepted) != 1:
        raise GameLifecycleError("Move crossing target lacks its accepted decision record.")
    (decision,) = accepted
    issued = _payload_object(decision.request.payload)
    if issued.get("target_crossed_by_movement") is not True:
        return None
    result = _payload_object(decision.result.payload)
    selected = _unit_move_completed_mortal_wounds_selected_payload(result)
    target_unit_id = _payload_string(selected, key="target_unit_instance_id")
    target_player_id = _payload_string(selected, key="target_player_id")
    if (
        decision.request.decision_type
        != SELECT_CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_DECISION_TYPE
        or _move_completed_target_event_key(issued) != key
        or issued.get("source_unit_instance_id") != event_payload.get("source_unit_instance_id")
        or decision.result.actor_id != event_payload.get("player_id")
        or decision.result.selected_option_id != event_payload.get("selected_option_id")
        or decision.request.option_by_id(decision.result.selected_option_id).payload != result
        or target_unit_id != event_payload.get("target_unit_instance_id")
        or target_player_id != event_payload.get("target_player_id")
    ):
        raise GameLifecycleError("Move crossing target differs from its accepted decision.")
    model_ids = _optional_payload_string_tuple(issued, key="roll_model_instance_ids")
    if not model_ids:
        raise GameLifecycleError("Move crossing target lacks its issued source model identities.")
    return _AcceptedMoveCrossing(
        source_unit_id=_payload_string(issued, key="source_unit_instance_id"),
        model_ids=_validate_current_model_instance_ids(model_ids),
        target_unit_id=target_unit_id,
        target_player_id=target_player_id,
    )


def _accepted_move_crossing_group(
    *,
    context: UnitMoveCompletedContext,
    army: ArmyDefinition,
    index: AbilityCatalogIndex,
    key: _UnitMoveCompletedMortalWoundsGroupKey,
    accepted: _AcceptedMoveCrossing,
) -> CatalogUnitMoveCompletedMortalWoundsGroup:
    # Use the accepted occurrence's physical component and issued models. A nested
    # destruction can remove every mover without ending its already-started effect.
    source = _unit_in_army_by_id(army, unit_instance_id=accepted.source_unit_id)
    records = tuple(
        record
        for record in _unit_scoped_generic_records_for_all_timings(
            ability_index=index,
            unit=source,
            current_model_instance_ids=accepted.model_ids,
        )
        if record.record_id == key[2]
    )
    if len(records) != 1:
        raise GameLifecycleError("Accepted move crossing source record drifted.")
    (record,) = records
    clauses = tuple(clause for clause in _clauses_from_record(record) if clause.clause_id == key[3])
    if len(clauses) != 1:
        raise GameLifecycleError("Accepted move crossing source clause drifted.")
    (clause,) = clauses
    group = _catalog_unit_move_completed_mortal_wounds_group_from_clause(
        context=context,
        record=record,
        source_unit=source,
        source_rules_unit_instance_id=key[1],
        roll_model_instance_ids=accepted.model_ids,
        clause=clause,
        accepted=accepted,
    )
    if group is None or _unit_move_completed_mortal_wounds_group_key(group) != key:
        raise GameLifecycleError("Accepted move crossing group identity drifted.")
    return group


def _move_completed_target_event_key(
    payload: Mapping[str, object],
) -> _UnitMoveCompletedMortalWoundsGroupKey:
    return (
        _payload_string(payload, key="trigger_event_id"),
        _payload_string(payload, key="source_rules_unit_instance_id"),
        _payload_string(payload, key="catalog_record_id"),
        _payload_string(payload, key="clause_id"),
        _payload_int(payload, key="effect_index"),
        _payload_string(payload, key="movement_action"),
    )


def _selected_unit_move_completed_mortal_wounds_targets(
    decisions: DecisionController,
) -> Mapping[
    _UnitMoveCompletedMortalWoundsGroupKey,
    CatalogUnitMoveCompletedMortalWoundsTargetOption,
]:
    if type(decisions) is not DecisionController:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds selected lookup requires decisions."
        )
    selected: dict[
        _UnitMoveCompletedMortalWoundsGroupKey,
        CatalogUnitMoveCompletedMortalWoundsTargetOption,
    ] = {}
    for event in decisions.event_log.records:
        if event.event_type != CATALOG_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_TARGET_SELECTED_EVENT:
            continue
        payload = event.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError(
                "Catalog move-completed mortal wounds selected event payload must be an object."
            )
        payload_object = cast(dict[str, object], payload)
        key = _move_completed_target_event_key(payload_object)
        if key in selected:
            raise GameLifecycleError("Move-completed occurrence has more than one accepted target.")
        selected[key] = CatalogUnitMoveCompletedMortalWoundsTargetOption(
            option_id=_payload_string(payload_object, key="selected_option_id"),
            target_unit_instance_id=_payload_string(
                payload_object,
                key="target_unit_instance_id",
            ),
            target_player_id=_payload_string(payload_object, key="target_player_id"),
        )
    return MappingProxyType(selected)


def _named_weapon_ability_choice_selection_payload(
    option: CatalogNamedWeaponAbilityChoiceOption,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "option_id": option.option_id,
        "selection_option_id": option.selection_option_id,
        "selection_option_index": option.selection_option_index,
        "selected_weapon_ability": option.keyword.value,
        "keyword": option.keyword.value,
        "ability_descriptor": None if option.ability is None else option.ability.to_payload(),
    }
    if option.weapon_ability_value is not None:
        payload["weapon_ability_value"] = option.weapon_ability_value
    return payload


def named_weapon_ability_choice_option_label(
    *,
    group: CatalogNamedWeaponAbilityChoiceGroup,
    option: CatalogNamedWeaponAbilityChoiceOption,
) -> str:
    weapon_label = ", ".join(group.weapon_names)
    return f"{option.label} for {weapon_label}"


def _named_weapon_ability_choice_persisting_effect(
    *,
    state: GameState,
    army_catalog: ArmyCatalog,
    result_id: str,
    group: CatalogNamedWeaponAbilityChoiceGroup,
    option: CatalogNamedWeaponAbilityChoiceOption,
) -> PersistingEffect:
    result = _validate_identifier("result_id", result_id)
    selected_payload = _named_weapon_ability_choice_selection_payload(option)
    payload = {
        **_named_weapon_ability_choice_option_payload(
            state=state,
            group=group,
            option=option,
        ),
        **selected_payload,
        "effect_kind": CATALOG_NAMED_WEAPON_ABILITY_CHOICE_EFFECT_KIND,
        "weapon_profile_ids_by_model": {
            model.model_instance_id: list(
                equipped_named_weapon_profile_ids(
                    army_catalog=army_catalog, model=model, weapon_names=group.weapon_names
                )
            )
            for model in group.unit.own_models
            if model.model_instance_id in group.target_model_instance_ids
        },
    }
    return PersistingEffect(
        effect_id=f"{result}:catalog-named-weapon-ability-choice",
        source_rule_id=group.record.definition.source_id,
        owner_player_id=_validate_identifier("active_player_id", state.active_player_id),
        target_unit_instance_ids=(group.unit.unit_instance_id,),
        started_battle_round=state.battle_round,
        started_phase=BattlePhaseKind.SHOOTING,
        expiration=EffectExpiration.end_phase(
            battle_round=state.battle_round,
            phase=BattlePhaseKind.SHOOTING,
            player_id=_validate_identifier("active_player_id", state.active_player_id),
        ),
        effect_payload=validate_json_value(payload),
    )


def invalid_catalog_post_shoot_hit_target_status_status(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    invalid_status = _catalog_post_shoot_hit_target_status_finite_invalid_status(
        state=state,
        request=request,
        result=result,
        invalid_reason="invalid_catalog_post_shoot_hit_target_status_result",
    )
    if invalid_status is not None:
        return invalid_status
    drift_reason = _catalog_post_shoot_hit_target_status_drift_reason(
        state=state,
        request=request,
        result=result,
    )
    if drift_reason is None:
        return None
    return _catalog_post_shoot_hit_target_status_invalid_status(
        state=state,
        actor_id=result.actor_id,
        invalid_reason=drift_reason,
    )


def apply_catalog_post_shoot_hit_target_status_result(
    *,
    state: GameState,
    decisions: DecisionController,
    result: DecisionResult,
) -> LifecycleStatus | None:
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Catalog post-shoot status apply requires decisions.")
    if type(result) is not DecisionResult:
        raise GameLifecycleError("Catalog post-shoot status apply requires DecisionResult.")
    record = decisions.record_for_result(result)
    invalid_status = invalid_catalog_post_shoot_hit_target_status_status(
        state=state,
        request=record.request,
        result=record.result,
    )
    if invalid_status is not None:
        return invalid_status
    payload = _payload_object(record.result.payload)
    _post_shoot_hit_target_status_attack_sequence_from_payload(payload)
    selected_payload = _post_shoot_hit_target_status_selected_payload(payload)
    effect = _post_shoot_hit_target_status_persisting_effect(
        state=state,
        result_id=record.result.result_id,
        payload=payload,
        selected_payload=selected_payload,
    )
    state.record_persisting_effect(effect)
    decisions.event_log.append(
        CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SELECTED_EVENT,
        validate_json_value(
            {
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "phase": BattlePhase.SHOOTING.value,
                "active_player_id": state.active_player_id,
                "player_id": record.result.actor_id,
                "request_id": record.request.request_id,
                "result_id": record.result.result_id,
                "selected_option_id": record.result.selected_option_id,
                "persisting_effect_id": effect.effect_id,
                "catalog_record_id": _payload_string(payload, key="catalog_record_id"),
                "source_rule_id": _payload_string(payload, key="source_rule_id"),
                "unit_instance_id": _payload_string(payload, key="unit_instance_id"),
                "source_model_instance_id": payload.get("source_model_instance_id"),
                "clause_id": _payload_string(payload, key="clause_id"),
                "effect_index": _payload_int(payload, key="effect_index"),
                "status": _payload_string(payload, key="status"),
                "target_unit_instance_id": _payload_string(
                    selected_payload,
                    key="target_unit_instance_id",
                ),
                "attack_sequence_id": _payload_string(payload, key="attack_sequence_id"),
                "attack_sequence_completed_event_id": _payload_string(
                    payload,
                    key="attack_sequence_completed_event_id",
                ),
            }
        ),
    )
    return None


def _post_shoot_hit_target_status_persisting_effect(
    *,
    state: GameState,
    result_id: str,
    payload: Mapping[str, object],
    selected_payload: Mapping[str, object],
) -> PersistingEffect:
    result = _validate_identifier("result_id", result_id)
    status = _payload_string(payload, key="status")
    target_unit_id = _payload_string(selected_payload, key="target_unit_instance_id")
    owner_player_id = _payload_string(payload, key="player_id")
    effect_payload = {
        "effect_kind": CATALOG_POST_SHOOT_HIT_TARGET_STATUS_EFFECT_KIND,
        "catalog_record_id": _payload_string(payload, key="catalog_record_id"),
        "ability_id": _payload_string(payload, key="ability_id"),
        "ability_name": _payload_string(payload, key="ability_name"),
        "source_rule_id": _payload_string(payload, key="source_rule_id"),
        "rule_ir_hash": _payload_string(payload, key="rule_ir_hash"),
        "unit_instance_id": _payload_string(payload, key="unit_instance_id"),
        "source_model_instance_id": payload.get("source_model_instance_id"),
        "clause_id": _payload_string(payload, key="clause_id"),
        "effect_index": _payload_int(payload, key="effect_index"),
        "status": status,
        "status_label": _payload_string(payload, key="status_label"),
        "operation": _payload_string(payload, key="operation"),
        "target_scope": _payload_string(payload, key="target_scope"),
        "target_unit_instance_id": target_unit_id,
        "attack_sequence_id": _payload_string(payload, key="attack_sequence_id"),
        "attack_sequence_completed_event_id": _payload_string(
            payload,
            key="attack_sequence_completed_event_id",
        ),
        "benefit_of_cover_denied": status == "benefit_of_cover",
    }
    return PersistingEffect(
        effect_id=f"{result}:catalog-post-shoot-hit-target-status:{target_unit_id}:{status}",
        source_rule_id=_payload_string(payload, key="source_rule_id"),
        owner_player_id=owner_player_id,
        target_unit_instance_ids=(target_unit_id,),
        started_battle_round=state.battle_round,
        started_phase=BattlePhaseKind.SHOOTING,
        expiration=EffectExpiration.end_phase(
            battle_round=state.battle_round,
            phase=BattlePhaseKind.SHOOTING,
            player_id=_validate_identifier("active_player_id", state.active_player_id),
        ),
        effect_payload=validate_json_value(effect_payload),
    )


def _selected_catalog_named_weapon_ability_grants(
    context: WeaponProfileModifierContext,
) -> tuple[CatalogWeaponKeywordGrant, ...]:
    if type(context) is not WeaponProfileModifierContext:
        raise GameLifecycleError("Catalog named weapon ability grants require context.")
    if context.source_phase is not BattlePhase.SHOOTING:
        return ()
    grants: list[CatalogWeaponKeywordGrant] = []
    for effect in context.state.persisting_effects_for_unit(context.attacking_unit_instance_id):
        if not isinstance(effect.effect_payload, dict):
            continue
        payload = cast(dict[str, object], effect.effect_payload)
        if payload.get("effect_kind") != CATALOG_NAMED_WEAPON_ABILITY_CHOICE_EFFECT_KIND:
            continue
        target_model_ids = _payload_string_tuple(payload, key="target_model_instance_ids")
        if context.attacker_model_instance_id not in target_model_ids:
            continue
        bindings = _payload_object(payload.get("weapon_profile_ids_by_model"))
        profile_ids = _payload_string_tuple(bindings, key=context.attacker_model_instance_id)
        if context.weapon_profile.profile_id not in profile_ids:
            continue
        keyword = _weapon_keyword_from_value(_payload_string(payload, key="keyword"))
        ability = _weapon_ability_descriptor_for_selected_choice_payload(
            payload=payload,
            keyword=keyword,
        )
        grants.append(
            CatalogWeaponKeywordGrant(
                source_id=f"{effect.effect_id}:{keyword.value}",
                keyword=keyword,
                weapon_scope="all",
                ability=ability,
            )
        )
    return tuple(sorted(grants, key=lambda grant: grant.source_id))


def _weapon_ability_descriptor_for_selected_choice_payload(
    *,
    payload: Mapping[str, object],
    keyword: WeaponKeyword,
) -> AbilityDescriptor | None:
    parameters: dict[str, object] = {"weapon_ability": keyword.value}
    if "weapon_ability_value" in payload:
        parameters["weapon_ability_value"] = payload["weapon_ability_value"]
    return _weapon_ability_descriptor_for_grant(parameters=parameters, keyword=keyword)


def _catalog_named_weapon_ability_choice_invalid_status(
    *,
    state: GameState,
    actor_id: str | None,
    invalid_reason: str,
) -> LifecycleStatus:
    return LifecycleStatus.invalid(
        stage=GameLifecycleStage.BATTLE,
        message="Catalog named weapon ability choice is no longer valid.",
        payload=validate_json_value(
            {
                "game_id": state.game_id,
                "player_id": actor_id,
                "battle_round": state.battle_round,
                "phase": BattlePhase.SHOOTING.value,
                "invalid_reason": _validate_identifier("invalid_reason", invalid_reason),
            }
        ),
    )


def _catalog_post_shoot_hit_target_status_invalid_status(
    *,
    state: GameState,
    actor_id: str | None,
    invalid_reason: str,
) -> LifecycleStatus:
    return LifecycleStatus.invalid(
        stage=GameLifecycleStage.BATTLE,
        message="Catalog post-shoot hit target status choice is no longer valid.",
        payload=validate_json_value(
            {
                "game_id": state.game_id,
                "player_id": actor_id,
                "battle_round": state.battle_round,
                "phase": (
                    None if state.current_battle_phase is None else state.current_battle_phase.value
                ),
                "invalid_reason": _validate_identifier("invalid_reason", invalid_reason),
            }
        ),
    )


def _catalog_post_shoot_hit_target_status_finite_invalid_status(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
    invalid_reason: str,
) -> LifecycleStatus | None:
    if result.request_id != request.request_id:
        return _catalog_post_shoot_hit_target_status_invalid_field_status(
            state=state,
            invalid_reason=invalid_reason,
            field="request_id",
        )
    if result.decision_type != request.decision_type:
        return _catalog_post_shoot_hit_target_status_invalid_field_status(
            state=state,
            invalid_reason=invalid_reason,
            field="decision_type",
        )
    if result.actor_id != request.actor_id:
        return _catalog_post_shoot_hit_target_status_invalid_field_status(
            state=state,
            invalid_reason=invalid_reason,
            field="actor_id",
        )
    selected_option = next(
        (option for option in request.options if option.option_id == result.selected_option_id),
        None,
    )
    if selected_option is None:
        return _catalog_post_shoot_hit_target_status_invalid_field_status(
            state=state,
            invalid_reason=invalid_reason,
            field="selected_option_id",
        )
    if result.payload != selected_option.payload:
        return _catalog_post_shoot_hit_target_status_invalid_field_status(
            state=state,
            invalid_reason=invalid_reason,
            field="payload",
        )
    return None


def _catalog_post_shoot_hit_target_status_invalid_field_status(
    *,
    state: GameState,
    invalid_reason: str,
    field: str,
) -> LifecycleStatus:
    return LifecycleStatus.invalid(
        stage=state.stage,
        message="Catalog post-shoot hit target status result is invalid.",
        payload=validate_json_value(
            {
                "invalid_reason": _validate_identifier("invalid_reason", invalid_reason),
                "field": _validate_identifier("field", field),
            }
        ),
    )


def _catalog_post_shoot_hit_target_status_drift_reason(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
) -> str | None:
    if request.decision_type != SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE:
        return "request_decision_type_drift"
    if result.decision_type != SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE:
        return "result_decision_type_drift"
    request_payload = _optional_payload_object(request.payload)
    if request_payload is None:
        return "request_payload_not_object"
    result_payload = _optional_payload_object(result.payload)
    if result_payload is None:
        return "payload_not_object"
    if result_payload.get("submission_kind") != (
        SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_SUBMISSION_KIND
    ):
        return "submission_kind_drift"
    if result_payload.get("hook_id") != CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID:
        return "hook_id_drift"
    if request_payload.get("hook_id") != CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID:
        return "request_hook_id_drift"
    if state.current_battle_phase is not BattlePhase.SHOOTING:
        return "phase_drift"
    if result_payload.get("game_id") != state.game_id:
        return "game_id_drift"
    if request_payload.get("game_id") != state.game_id:
        return "request_game_id_drift"
    if result_payload.get("battle_round") != state.battle_round:
        return "battle_round_drift"
    if request_payload.get("battle_round") != state.battle_round:
        return "request_battle_round_drift"
    if result_payload.get("phase") != BattlePhase.SHOOTING.value:
        return "payload_phase_drift"
    if request_payload.get("phase") != BattlePhase.SHOOTING.value:
        return "request_phase_drift"
    if result_payload.get("active_player_id") != state.active_player_id:
        return "active_player_drift"
    if request_payload.get("active_player_id") != state.active_player_id:
        return "request_active_player_drift"
    actor_id = _validate_identifier("actor_id", result.actor_id)
    if result_payload.get("player_id") != actor_id:
        return "actor_player_drift"
    selected_payload = result_payload.get("selected_post_shoot_hit_target_status")
    if not isinstance(selected_payload, dict):
        return "selected_payload_not_object"
    selected_payload_object = cast(dict[str, object], selected_payload)
    if selected_payload_object.get("option_id") != result.selected_option_id:
        return "selected_option_payload_drift"
    selected_target_id = selected_payload_object.get("target_unit_instance_id")
    if type(selected_target_id) is not str:
        return "selected_target_payload_drift"
    if not _post_shoot_hit_target_status_target_is_eligible(
        state=state,
        attacker_player_id=actor_id,
        target_unit_instance_id=selected_target_id,
    ):
        return "target_drift"
    attack_sequence = _post_shoot_hit_target_status_attack_sequence_from_payload(result_payload)
    if attack_sequence.source_phase is not BattlePhase.SHOOTING:
        return "attack_sequence_phase_drift"
    if attack_sequence.sequence_id != result_payload.get("attack_sequence_id"):
        return "attack_sequence_id_drift"
    if attack_sequence.attacker_player_id != actor_id:
        return "attack_sequence_attacker_drift"
    if attack_sequence.attacking_unit_instance_id != result_payload.get("unit_instance_id"):
        return "attack_sequence_unit_drift"
    return None


def _payload_object(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise GameLifecycleError("Catalog named weapon ability choice payload must be an object.")
    return cast(dict[str, object], payload)


def _optional_payload_object(payload: object) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    return cast(dict[str, object], payload)


def _payload_string(payload: Mapping[str, object], *, key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Catalog named weapon payload {key} must be a string.")
    return _validate_identifier(key, value)


def _payload_int(payload: Mapping[str, object], *, key: str) -> int:
    value = payload.get(key)
    if type(value) is not int:
        raise GameLifecycleError(f"Catalog named weapon payload {key} must be an integer.")
    return value


def _optional_payload_positive_int(payload: Mapping[str, object], *, key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    if type(value) is not int or value <= 0:
        raise GameLifecycleError(f"Catalog payload {key} must be positive when present.")
    return value


def _optional_payload_string_tuple(payload: Mapping[str, object], *, key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if value is None:
        return ()
    if type(value) is not list:
        raise GameLifecycleError(f"Catalog payload {key} must be a list.")
    return _validate_identifier_tuple(key, tuple(cast(list[object], value)))


def _post_shoot_hit_target_status_selected_payload(
    payload: Mapping[str, object],
) -> dict[str, object]:
    selected_payload = payload.get("selected_post_shoot_hit_target_status")
    if not isinstance(selected_payload, dict):
        raise GameLifecycleError("Catalog post-shoot status selected payload must be an object.")
    return cast(dict[str, object], selected_payload)


def _unit_move_completed_mortal_wounds_selected_payload(
    payload: Mapping[str, object],
) -> dict[str, object]:
    selected_payload = payload.get("selected_unit_move_completed_mortal_wounds_target")
    if not isinstance(selected_payload, dict):
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds selected payload must be an object."
        )
    return cast(dict[str, object], selected_payload)


def _post_shoot_hit_target_status_attack_sequence_from_payload(
    payload: Mapping[str, object],
) -> AttackSequence:
    attack_sequence_payload = payload.get("attack_sequence")
    if not isinstance(attack_sequence_payload, dict):
        raise GameLifecycleError("Catalog post-shoot status payload requires attack_sequence.")
    return AttackSequence.from_payload(cast(AttackSequencePayload, attack_sequence_payload))


def _payload_string_tuple(payload: Mapping[str, object], *, key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if type(value) is not list:
        raise GameLifecycleError(f"Catalog named weapon payload {key} must be a list.")
    items = cast(list[object], value)
    values: list[str] = []
    seen: set[str] = set()
    for item in items:
        if type(item) is not str:
            raise GameLifecycleError(f"Catalog named weapon payload {key} must contain strings.")
        resolved = _validate_identifier(key, item)
        if resolved in seen:
            raise GameLifecycleError(
                f"Catalog named weapon payload {key} must not duplicate values."
            )
        seen.add(resolved)
        values.append(resolved)
    if not values:
        raise GameLifecycleError(f"Catalog named weapon payload {key} must not be empty.")
    return tuple(values)


def _catalog_roll_reroll_permission_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
    roll_type: str,
    timing_window: str,
) -> RerollPermission | None:
    permissions = _catalog_unit_roll_reroll_permissions(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        player_id=player_id,
        roll_type=roll_type,
        timing_window=timing_window,
    )
    if len(permissions) > 1:
        raise GameLifecycleError("Multiple catalog roll reroll permissions are available.")
    return permissions[0] if permissions else None


def _catalog_unit_roll_reroll_permissions(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    player_id: str,
    roll_type: str,
    timing_window: str,
) -> tuple[RerollPermission, ...]:
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    return _catalog_roll_reroll_permissions(
        records=_unit_scoped_generic_records(
            ability_index=ability_index,
            unit=unit,
            current_model_instance_ids=current_ids,
            trigger_kind=TimingTriggerKind.AFTER_DICE_ROLL,
        ),
        player_id=_validate_identifier("player_id", player_id),
        roll_type=_validate_identifier("roll_type", roll_type),
        timing_window=_validate_identifier("timing_window", timing_window),
    )


def _catalog_roll_reroll_permissions(
    *,
    records: tuple[AbilityCatalogRecord, ...],
    player_id: str,
    roll_type: str,
    timing_window: str,
) -> tuple[RerollPermission, ...]:
    permissions: list[RerollPermission] = []
    for record in records:
        for clause in _clauses_from_record(record):
            if not _clause_targets_roll_reroll_unit(clause):
                continue
            for effect_index, effect in enumerate(clause.effects):
                if not _effect_is_roll_reroll_permission(
                    effect,
                    roll_type=roll_type,
                ):
                    continue
                permissions.append(
                    _catalog_roll_reroll_permission(
                        record=record,
                        clause=clause,
                        effect_index=effect_index,
                        player_id=player_id,
                        roll_type=roll_type,
                        timing_window=timing_window,
                    )
                )
    return tuple(permissions)


def catalog_leadership_characteristic_for_unit(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> int | None:
    from warhammer40k_core.engine.catalog_leadership_modifiers import (
        catalog_leadership_modifiers_for_unit,
    )

    modifiers = catalog_leadership_modifiers_for_unit(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
    )
    values = {modifier.operand for modifier in modifiers}
    if len(values) > 1:
        raise GameLifecycleError(
            "Catalog Leadership query found conflicting set-characteristic effects."
        )
    return next(iter(values)) if values else None


def record_catalog_feel_no_pain_sources_for_unit(
    *,
    state: GameState,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[tuple[str, FeelNoPainSource], ...]:
    _validate_game_state(state)
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    recorded_sources: list[tuple[str, FeelNoPainSource]] = []
    for record in _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
        trigger_kind=TimingTriggerKind.PASSIVE_QUERY,
    ):
        if record.source_kind is not AbilitySourceKind.WARGEAR:
            continue
        bearer_ids = _record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_ids,
        )
        if not bearer_ids:
            continue
        rule_ir = _scoped_rule_ir_from_record(record)
        for clause in rule_ir.clauses:
            if not _clause_targets_this_model(clause):
                continue
            for effect_index, effect in enumerate(clause.effects):
                if not _effect_is_feel_no_pain_grant(effect):
                    continue
                source = _feel_no_pain_source_from_effect(
                    record=record,
                    clause=clause,
                    effect_index=effect_index,
                    effect=effect,
                )
                for bearer_id in bearer_ids:
                    _record_model_feel_no_pain_source(
                        state=state,
                        model_instance_id=bearer_id,
                        source=source,
                    )
                    recorded_sources.append((bearer_id, source))
    return tuple(sorted(recorded_sources, key=lambda binding: (binding[0], binding[1].source_id)))


def catalog_rule_ir_consumers_for_rule(rule_ir: RuleIR) -> tuple[str, ...]:
    if type(rule_ir) is not RuleIR:
        raise GameLifecycleError("Catalog rule consumer classification requires RuleIR.")
    consumer_ids: set[str] = set()
    for clause in rule_ir.clauses:
        consumer_ids.update(catalog_rule_ir_consumers_for_clause(clause))
    consumer_ids.update(_st.selected_target_effect_consumer_ids_for_rule(rule_ir))
    return tuple(sorted(consumer_ids))


def catalog_rule_ir_consumers_for_clause(clause: RuleClause) -> tuple[str, ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer classification requires RuleClause.")
    if _frequency.clause_has_unconsumed_once_per_battle_activation(clause):
        return ()
    if _datasheet.clause_has_invalid_exact_datasheet_runtime_shape(clause):
        return ()
    if _keyword_choice.clause_has_invalid_exact_start_battle_keyword_choice_shape(clause):
        return ()
    consumer_ids = set(_command_points.command_point_consumer_ids_for_clause(clause))
    if _unit_split.clause_is_unit_split_permission(clause):
        consumer_ids.add(_unit_split.UNIT_SPLIT_CONSUMER_ID)
    consumer_ids.update(_advance_eligibility.consumer_ids_for_clause(clause))
    consumer_ids.update(_extensions.consumer_ids_for_clause(clause))
    consumer_ids.update(_conditional_charge.consumer_ids_for_clause(clause))
    consumer_ids.update(_datasheet.consumer_ids_for_clause(clause))
    if _modifier_ignore.clause_is_modifier_ignore_permission(clause):
        consumer_ids.add(_modifier_ignore.CATALOG_IR_MODIFIER_IGNORE_PERMISSION_CONSUMER_ID)
    if _keyword_choice.clause_is_start_battle_keyword_choice(clause):
        consumer_ids.add(CATALOG_IR_START_BATTLE_KEYWORD_CHOICE_CONSUMER_ID)
    if _frequency.clause_is_runtime_once_per_battle_activation(clause):
        consumer_ids.add(CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID)
    if _clause_targets_this_model(clause):
        for effect in clause.effects:
            if _effect_is_feel_no_pain_grant(effect):
                consumer_ids.add(CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID)
            if _clause_is_supported_this_model_attack_roll_modifier(clause, effect):
                modifier_consumer_id = _roll_modifier_consumer_id_for_effect(effect)
                if modifier_consumer_id is not None:
                    consumer_ids.add(modifier_consumer_id)
    consumer_ids.update(_contextual.consumer_ids_for_clause(clause))
    if _clause_targets_attacker_status_unit(clause):
        for effect in clause.effects:
            if _effect_is_minimum_unmodified_hit_success(effect):
                consumer_ids.add(CATALOG_IR_MINIMUM_UNMODIFIED_HIT_SUCCESS_CONSUMER_ID)
    if _clause_is_named_weapon_ability_choice(clause):
        for effect in clause.effects:
            consumer_ids.update(_weapon_keyword_grant_consumer_ids_for_effect(effect))
    if _clause_is_supported_post_shoot_hit_target_status_denial(clause):
        consumer_ids.add(CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID)
    if _clause_is_supported_unit_move_completed_mortal_wounds(clause):
        consumer_ids.add(CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID)
    consumer_ids.update(_ucbs.consumer_ids_for_clause(clause))
    if _is_movement_transit(clause):
        consumer_ids.add(CATALOG_IR_MOVEMENT_TRANSIT_PERMISSION_CONSUMER_ID)
    if _clause_is_supported_setup_reactive_shoot_charge(clause):
        consumer_ids.add(CATALOG_IR_SETUP_REACTIVE_SHOOT_CHARGE_CONSUMER_ID)
    if _reserve_restriction.clause_is_reserve_arrival_restriction(clause):
        consumer_ids.add(CATALOG_IR_RESERVE_ARRIVAL_RESTRICTION_CONSUMER_ID)
    if _prebattle_redeploy.clause_is_prebattle_redeploy_permission(clause):
        consumer_ids.add(CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID)
    consumer_ids.update(_triggered_move.consumer_ids_for_clause(clause))
    if _clause_is_structured_wound_reroll_clause(clause):
        consumer_ids.add(CATALOG_IR_WOUND_ROLL_REROLL_CONSUMER_ID)
    if _clause_is_structured_destroyed_unit_restore_clause(clause):
        consumer_ids.add(CATALOG_IR_DESTROYED_UNIT_RESTORE_LOST_WOUNDS_CONSUMER_ID)
    if _clause_is_supported_tracked_target_selection(clause):
        consumer_ids.add(CATALOG_IR_TRACKED_TARGET_SELECTION_CONSUMER_ID)
    if _clause_is_supported_tracked_target_reroll(clause):
        consumer_ids.add(CATALOG_IR_TRACKED_TARGET_REROLL_CONSUMER_ID)
    if _clause_is_supported_tracked_target_destroyed_reselect(clause):
        consumer_ids.add(CATALOG_IR_TRACKED_TARGET_DESTROYED_RESELECT_CONSUMER_ID)
    if _clause_is_supported_first_death_return(clause):
        consumer_ids.add(CATALOG_IR_FIRST_DEATH_RETURN_CONSUMER_ID)
    for effect in clause.effects:
        if effect.kind is RuleEffectKind.OVERRIDE_DICE_ROLL_RESULT:
            consumer_ids.add(CATALOG_IR_DICE_RESULT_OVERRIDE_CONSUMER_ID)
        elif effect.kind is RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS:
            consumer_ids.add(CATALOG_IR_FORCE_DESPERATE_ESCAPE_CONSUMER_ID)
        elif effect.kind is RuleEffectKind.MODIFY_DICE_ROLL:
            modifier_consumer_id = _roll_modifier_consumer_id_for_effect(effect)
            if modifier_consumer_id == CATALOG_IR_DESPERATE_ESCAPE_ROLL_MODIFIER_CONSUMER_ID:
                consumer_ids.add(modifier_consumer_id)
    if not _clause_targets_this_unit(clause):
        if _clause_targets_roll_reroll_unit(clause):
            for effect in clause.effects:
                reroll_consumer_id = _roll_reroll_consumer_id_for_effect(effect)
                if reroll_consumer_id is not None:
                    consumer_ids.add(reroll_consumer_id)
        if _clause_targets_weapon_keyword_grant_unit(clause):
            for effect in clause.effects:
                consumer_ids.update(_weapon_keyword_grant_consumer_ids_for_effect(effect))
        return tuple(sorted(consumer_ids))
    for effect in clause.effects:
        if _charge_modifiers.clause_effect_is_supported_charge_roll_modifier(clause, effect):
            consumer_ids.add(CATALOG_IR_CHARGE_ROLL_CONSUMER_ID)
        reroll_consumer_id = _roll_reroll_consumer_id_for_effect(effect)
        if reroll_consumer_id is not None:
            consumer_ids.add(reroll_consumer_id)
        consumer_ids.update(_weapon_keyword_grant_consumer_ids_for_effect(effect))
        if _effect_is_leadership_set(effect):
            consumer_ids.add(CATALOG_IR_LEADERSHIP_QUERY_CONSUMER_ID)
        if _effect_is_turn_end_reserve_permission(effect):
            consumer_ids.add(CATALOG_IR_CAN_BE_PLACED_IN_RESERVES_CONSUMER_ID)
        fall_back_consumer_id = _fall_back_eligibility_consumer_id_for_effect(effect)
        if fall_back_consumer_id is not None:
            consumer_ids.add(fall_back_consumer_id)
    return tuple(sorted(consumer_ids))


def catalog_rule_ir_clause_wide_consumer_ids(clause: RuleClause) -> tuple[str, ...]:
    """Return consumers that host every effect in one compound semantic clause."""
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog clause-wide classification requires RuleClause.")
    compound_consumer_ids = {
        CATALOG_IR_TRACKED_TARGET_REROLL_CONSUMER_ID,
        CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID,
        *_datasheet.CATALOG_IR_CLAUSE_WIDE_COMPOUND_CONSUMER_IDS,
    }
    if _frequency.clause_is_runtime_once_per_battle_with_default_execution_consumers(
        clause,
        consumer_ids_for_effect=catalog_rule_ir_consumer_ids_for_effect,
    ):
        compound_consumer_ids.add(CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID)
    return tuple(
        sorted(compound_consumer_ids.intersection(catalog_rule_ir_consumers_for_clause(clause)))
    )


def catalog_rule_ir_hook_ids_for_rule(rule_ir: RuleIR) -> tuple[str, ...]:
    if type(rule_ir) is not RuleIR:
        raise GameLifecycleError("Catalog rule consumer classification requires RuleIR.")
    hook_ids: set[str] = set()
    for clause in rule_ir.clauses:
        if _frequency.clause_has_unconsumed_once_per_battle_activation(clause):
            continue
        if _datasheet.clause_has_invalid_exact_datasheet_runtime_shape(clause):
            continue
        hook_ids.update(_catalog_ir_hook_ids_for_clause(clause))
        if _prebattle_redeploy.clause_is_prebattle_redeploy_permission(clause):
            continue
        for effect in clause.effects:
            if _charge_modifiers.clause_effect_is_supported_charge_roll_modifier(clause, effect):
                hook_ids.add(CATALOG_IR_CHARGE_ROLL_CONSUMER_ID)
            hook_ids.update(_catalog_ir_hook_ids_for_effect(effect))
    hook_ids.update(_st.selected_target_effect_consumer_ids_for_rule(rule_ir))
    return tuple(sorted(hook_ids))


def _catalog_ir_hook_ids_for_clause(clause: RuleClause) -> tuple[str, ...]:
    hook_ids = set(_command_points.command_point_consumer_ids_for_clause(clause))
    hook_ids.update(_extensions.consumer_ids_for_clause(clause))
    hook_ids.update(_conditional_charge.consumer_ids_for_clause(clause))
    hook_ids.update(_datasheet.consumer_ids_for_clause(clause))
    if _modifier_ignore.clause_is_modifier_ignore_permission(clause):
        hook_ids.add(_modifier_ignore.CATALOG_IR_MODIFIER_IGNORE_PERMISSION_CONSUMER_ID)
    if _frequency.clause_is_runtime_once_per_battle_activation(clause):
        hook_ids.add(CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID)
    if _clause_is_supported_tracked_target_selection(clause):
        hook_ids.add(CATALOG_IR_TRACKED_TARGET_SELECTION_CONSUMER_ID)
    if _clause_is_supported_tracked_target_reroll(clause):
        hook_ids.add(CATALOG_IR_TRACKED_TARGET_REROLL_CONSUMER_ID)
    if _clause_is_supported_tracked_target_destroyed_reselect(clause):
        hook_ids.add(CATALOG_IR_TRACKED_TARGET_DESTROYED_RESELECT_CONSUMER_ID)
    if _clause_is_supported_first_death_return(clause):
        hook_ids.add(CATALOG_IR_FIRST_DEATH_RETURN_CONSUMER_ID)
        hook_ids.add(CATALOG_IR_FIRST_DEATH_RETURN_PHASE_END_CONSUMER_ID)
    if _is_movement_transit(clause):
        hook_ids.add(CATALOG_IR_MOVEMENT_TRANSIT_PERMISSION_CONSUMER_ID)
    if _clause_is_supported_post_shoot_hit_target_status_denial(clause):
        hook_ids.add(CATALOG_IR_POST_SHOOT_HIT_TARGET_STATUS_CONSUMER_ID)
    if _clause_is_supported_unit_move_completed_mortal_wounds(clause):
        hook_ids.add(CATALOG_IR_UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_CONSUMER_ID)
    hook_ids.update(_ucbs.consumer_ids_for_clause(clause))
    if _clause_is_supported_setup_reactive_shoot_charge(clause):
        hook_ids.add(CATALOG_IR_SETUP_REACTIVE_SHOOT_CHARGE_CONSUMER_ID)
    if _reserve_restriction.clause_is_reserve_arrival_restriction(clause):
        hook_ids.add(CATALOG_IR_RESERVE_ARRIVAL_RESTRICTION_CONSUMER_ID)
    if _prebattle_redeploy.clause_is_prebattle_redeploy_permission(clause):
        hook_ids.add(CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID)
    if _unit_split.clause_is_unit_split_permission(clause):
        hook_ids.add(_unit_split.UNIT_SPLIT_CONSUMER_ID)
    hook_ids.update(_triggered_move.consumer_ids_for_clause(clause))
    hook_ids.update(_contextual.consumer_ids_for_clause(clause))
    return tuple(sorted(hook_ids))


def catalog_rule_clauses_from_record(record: AbilityCatalogRecord) -> tuple[RuleClause, ...]:
    return _clauses_from_record(record)


def catalog_rule_record_source_matches_unit(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> bool:
    return _record_source_matches_unit(
        record=record,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
    )


def catalog_rule_current_placed_alive_model_instance_ids_for_unit(
    *,
    state: GameState,
    unit: UnitInstance,
) -> tuple[str, ...]:
    return _current_placed_alive_model_instance_ids_for_unit(state=state, unit=unit)


def catalog_rule_record_current_wargear_bearer_model_ids(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str, ...]:
    return _record_current_wargear_bearer_model_ids(
        record=record,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
    )


def catalog_rule_unit_scoped_generic_records(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    trigger_kind: TimingTriggerKind,
) -> tuple[AbilityCatalogRecord, ...]:
    return _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        trigger_kind=trigger_kind,
    )


def catalog_movement_transit_permissions_for_model(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    model_instance_id: str,
    current_model_instance_ids: tuple[str, ...],
    movement_mode: str,
) -> tuple[CatalogMovementTransitPermission, ...]:
    _validate_ability_index(ability_index)
    _validate_unit(unit)
    moving_model_id = _validate_identifier("model_instance_id", model_instance_id)
    current_ids = _validate_current_model_instance_ids(current_model_instance_ids)
    if moving_model_id not in current_ids:
        raise GameLifecycleError("Catalog movement transit model must be current evidence.")
    requested_mode = _movement_mode_token(movement_mode)
    permissions: list[CatalogMovementTransitPermission] = []
    for record in _unit_scoped_generic_records(
        ability_index=ability_index,
        unit=unit,
        current_model_instance_ids=current_ids,
        trigger_kind=TimingTriggerKind.PASSIVE_QUERY,
    ):
        if record.source_kind is AbilitySourceKind.WARGEAR and moving_model_id not in set(
            _record_current_wargear_bearer_model_ids(
                record=record,
                unit=unit,
                current_model_instance_ids=current_ids,
            )
        ):
            continue
        for clause in _clauses_from_record(record):
            for permission in _movement_transit_permissions_from_clause(
                record=record,
                clause=clause,
            ):
                if permission.applies_to_movement_mode(requested_mode):
                    permissions.append(permission)
    return tuple(
        sorted(
            permissions,
            key=lambda permission: (
                permission.record_id,
                permission.clause_id,
                permission.source_rule_id,
                permission.permission,
            ),
        )
    )


def catalog_rule_clause_is_supported_tracked_target_selection(clause: RuleClause) -> bool:
    return _clause_is_supported_tracked_target_selection(clause)


def catalog_rule_clause_is_supported_tracked_target_destroyed_reselect(
    clause: RuleClause,
) -> bool:
    return _clause_is_supported_tracked_target_destroyed_reselect(clause)


def catalog_rule_tracked_target_supported_attack_roll_pairs_for_clause(
    clause: RuleClause,
) -> tuple[tuple[str, str], ...]:
    return _tracked_target_supported_attack_roll_pairs_for_clause(clause)


def catalog_rule_clause_is_supported_first_death_return(clause: RuleClause) -> bool:
    return _clause_is_supported_first_death_return(clause)


def _clause_is_supported_tracked_target_selection(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Tracked-target consumer classification requires RuleClause.")
    if _datasheet.clause_has_invalid_exact_datasheet_runtime_shape(clause):
        return False
    if not clause.is_supported:
        return False
    if clause.target is None or clause.target.kind not in {
        RuleTargetKind.ENEMY_UNIT,
        RuleTargetKind.FRIENDLY_UNIT,
    }:
        return False
    selection_effects = tuple(
        effect for effect in clause.effects if effect.kind is RuleEffectKind.SELECT_TRACKED_TARGET
    )
    if len(selection_effects) != 1:
        return False
    parameters = parameter_payload(selection_effects[0].parameters)
    return (
        parameters.get("selection_kind") == "select_one"
        and parameters.get("target_lifecycle") == "until_destroyed"
        and parameters.get("target_scope") in {"enemy_unit", "friendly_unit"}
        and parameters.get("target_allegiance") in {"enemy", "friendly"}
        and parameters.get("tracked_target_owner") in {"this_model", "this_unit"}
        and parameters.get("tracked_target_role") in {"prey", "quarry"}
        and type(parameters.get("replacement")) is bool
        and (
            (clause.target.kind is RuleTargetKind.ENEMY_UNIT)
            == (parameters.get("target_allegiance") == "enemy")
        )
        and (
            (clause.target.kind is RuleTargetKind.ENEMY_UNIT)
            == (parameters.get("target_scope") == "enemy_unit")
        )
    )


def _clause_is_supported_tracked_target_reroll(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Tracked-target consumer classification requires RuleClause.")
    if not clause.is_supported:
        return False
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.DICE_ROLL:
        return False
    trigger_parameters = parameter_payload(trigger.parameters)
    if trigger_parameters.get("target_reference") != "tracked_target":
        return False
    if trigger_parameters.get("tracked_target_owner") not in {"this_model", "this_unit"}:
        return False
    if trigger_parameters.get("tracked_target_role") not in {"prey", "quarry"}:
        return False
    if trigger_parameters.get("attack_kind") not in {"melee", "ranged"}:
        return False
    if trigger_parameters.get("actor") not in {"this_model", "model_in_this_models_unit"}:
        return False
    if not any(
        _condition_is_tracked_target_attack_constraint(
            condition,
            trigger_parameters=trigger_parameters,
        )
        for condition in clause.conditions
    ):
        return False
    reroll_effects = tuple(
        effect for effect in clause.effects if effect.kind is RuleEffectKind.REROLL_PERMISSION
    )
    if not reroll_effects or len(reroll_effects) != len(clause.effects):
        return False
    return all(
        _effect_is_supported_tracked_target_reroll(effect, trigger_parameters=trigger_parameters)
        for effect in reroll_effects
    )


def _condition_is_tracked_target_attack_constraint(
    condition: RuleCondition,
    *,
    trigger_parameters: Mapping[str, object],
) -> bool:
    if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT:
        return False
    parameters = parameter_payload(condition.parameters)
    return (
        parameters.get("relationship") == "attack_targets_tracked_target"
        and parameters.get("target_reference") == "tracked_target"
        and parameters.get("tracked_target_owner") == trigger_parameters.get("tracked_target_owner")
        and parameters.get("tracked_target_role") == trigger_parameters.get("tracked_target_role")
        and parameters.get("gate_subject") == "attack_target"
        and parameters.get("attack_kind") == trigger_parameters.get("attack_kind")
        and parameters.get("actor") == trigger_parameters.get("actor")
    )


def _effect_is_supported_tracked_target_reroll(
    effect: RuleEffectSpec,
    *,
    trigger_parameters: Mapping[str, object],
) -> bool:
    parameters = parameter_payload(effect.parameters)
    roll_type = parameters.get("roll_type")
    return (
        parameters.get("target_reference") == "tracked_target"
        and parameters.get("tracked_target_owner") == trigger_parameters.get("tracked_target_owner")
        and parameters.get("tracked_target_role") == trigger_parameters.get("tracked_target_role")
        and roll_type in {"hit", "wound"}
        and _trigger_supports_tracked_target_roll_type(
            trigger_parameters=trigger_parameters,
            roll_type=roll_type,
        )
    )


def _trigger_supports_tracked_target_roll_type(
    *,
    trigger_parameters: Mapping[str, object],
    roll_type: object,
) -> bool:
    if type(roll_type) is not str:
        return False
    single_roll_type = trigger_parameters.get("roll_type")
    if single_roll_type == roll_type:
        return True
    roll_types = trigger_parameters.get("roll_types")
    if roll_types is None:
        return False
    if type(roll_types) is not tuple:
        raise GameLifecycleError("Catalog tracked-target roll_types must be a tuple.")
    return roll_type in roll_types


def _tracked_target_supported_attack_roll_pairs_for_clause(
    clause: RuleClause,
) -> tuple[tuple[str, str], ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Tracked-target attack-roll pair derivation requires RuleClause.")
    if clause_is_tracked_target_weapon_grant(clause):
        weapon_scope = _weapon_scope_parameter(parameter_payload(clause.effects[0].parameters))
        return tuple(
            (attack_kind, "attack_sequence.hit")
            for attack_kind in ("melee", "ranged")
            if weapon_scope in {"all", attack_kind}
        )
    if not _clause_is_supported_tracked_target_reroll(clause):
        return ()
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.DICE_ROLL:
        return ()
    trigger_parameters = parameter_payload(trigger.parameters)
    attack_kind = trigger_parameters.get("attack_kind")
    if attack_kind not in {"melee", "ranged"}:
        return ()
    supported: set[tuple[str, str]] = set()
    for effect in clause.effects:
        if effect.kind is not RuleEffectKind.REROLL_PERMISSION:
            continue
        if not _effect_is_supported_tracked_target_reroll(
            effect,
            trigger_parameters=trigger_parameters,
        ):
            continue
        roll_type = parameter_payload(effect.parameters).get("roll_type")
        if roll_type == "hit":
            supported.add((str(attack_kind), "attack_sequence.hit"))
        elif roll_type == "wound":
            supported.add((str(attack_kind), "attack_sequence.wound"))
    return tuple(
        (candidate_attack_kind, candidate_roll_type)
        for candidate_attack_kind in ("melee", "ranged")
        for candidate_roll_type in ("attack_sequence.hit", "attack_sequence.wound")
        if (candidate_attack_kind, candidate_roll_type) in supported
    )


def _clause_is_supported_tracked_target_destroyed_reselect(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Tracked-target consumer classification requires RuleClause.")
    if not clause.is_supported:
        return False
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.UNIT_DESTROYED:
        return False
    trigger_parameters = parameter_payload(trigger.parameters)
    if trigger_parameters.get("timing_window") != "tracked_target_destroyed":
        return False
    if trigger_parameters.get("tracked_target_owner") not in {"this_model", "this_unit"}:
        return False
    if trigger_parameters.get("tracked_target_role") not in {"prey", "quarry"}:
        return False
    if not any(
        _condition_is_tracked_target_destroyed_constraint(condition)
        for condition in clause.conditions
    ):
        return False
    if not _clause_is_supported_tracked_target_selection(clause):
        return False
    selection_effect = next(
        effect for effect in clause.effects if effect.kind is RuleEffectKind.SELECT_TRACKED_TARGET
    )
    parameters = parameter_payload(selection_effect.parameters)
    return (
        parameters.get("replacement") is True
        and parameters.get("tracked_target_owner") == trigger_parameters.get("tracked_target_owner")
        and parameters.get("tracked_target_role") == trigger_parameters.get("tracked_target_role")
    )


def _condition_is_tracked_target_destroyed_constraint(condition: RuleCondition) -> bool:
    if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT:
        return False
    parameters = parameter_payload(condition.parameters)
    return (
        parameters.get("relationship") == "tracked_target_destroyed"
        and parameters.get("target_reference") == "tracked_target"
        and parameters.get("tracked_target_owner") in {"this_model", "this_unit"}
        and parameters.get("tracked_target_role") in {"prey", "quarry"}
        and parameters.get("gate_subject") == "destroyed_unit"
    )


def _clause_is_supported_first_death_return(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("First-death return classification requires RuleClause.")
    if not clause.is_supported:
        return False
    trigger = clause.trigger
    if trigger is None or trigger.kind not in {
        RuleTriggerKind.MODEL_DESTROYED,
        RuleTriggerKind.UNIT_DESTROYED,
    }:
        return False
    trigger_parameters = parameter_payload(trigger.parameters)
    if trigger_parameters.get("event_order") != "first":
        return False
    if trigger_parameters.get("resolution_timing") != "phase_end":
        return False
    if trigger_parameters.get("timing_window") != "phase_end_after_destroyed":
        return False
    if not _clause_has_supported_first_death_frequency_limit(clause):
        return False
    if not _clause_has_supported_first_death_roll_gate(clause):
        return False
    if not _clause_has_engagement_range_return_restriction(clause):
        return False
    return_effects = tuple(
        effect for effect in clause.effects if effect.kind is RuleEffectKind.RETURN_DESTROYED_TARGET
    )
    if len(return_effects) != 1 or len(clause.effects) != 1:
        return False
    return _first_death_return_target_shape_matches(
        clause=clause,
        effect=return_effects[0],
        trigger_parameters=trigger_parameters,
    ) and _effect_is_supported_first_death_return(return_effects[0])


def _clause_has_supported_first_death_frequency_limit(clause: RuleClause) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.FREQUENCY_LIMIT:
            continue
        parameters = parameter_payload(condition.parameters)
        if (
            parameters.get("event") == "target_destroyed"
            and parameters.get("event_order") == "first"
            and parameters.get("scope") == "battle"
        ):
            return True
    return False


def _clause_has_supported_first_death_roll_gate(clause: RuleClause) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.DICE_ROLL_GATE:
            continue
        parameters = parameter_payload(condition.parameters)
        roll_count = parameters.get("roll_count")
        success_threshold = parameters.get("success_threshold")
        if (
            parameters.get("comparison") == "greater_or_equal"
            and parameters.get("roll_expression") == "D6"
            and type(roll_count) is int
            and roll_count == 1
            and type(success_threshold) is int
            and 2 <= success_threshold <= 6
        ):
            return True
    return False


def _clause_has_engagement_range_return_restriction(clause: RuleClause) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.DISTANCE_PREDICATE:
            continue
        parameters = parameter_payload(condition.parameters)
        if (
            parameters.get("predicate") == "within_engagement_range"
            and parameters.get("range_kind") == "engagement_range"
            and parameters.get("negated") is True
            and parameters.get("object_allegiance") == "enemy"
            and parameters.get("object_kind") == "unit"
            and parameters.get("object_quantity") == "one_or_more"
        ):
            return True
    return False


def _effect_is_supported_first_death_return(effect: RuleEffectSpec) -> bool:
    parameters = parameter_payload(effect.parameters)
    restore_mode = parameters.get("restore_wounds_mode")
    wounds_remaining = parameters.get("wounds_remaining")
    if (
        parameters.get("action") != "set_back_up"
        or parameters.get("placement_kind") != "battlefield_set_up"
        or parameters.get("placement_anchor") != "destroyed_position"
        or parameters.get("placement_preference") != "as_close_as_possible"
        or parameters.get("target_lifecycle") != "destroyed"
        or parameters.get("target_scope") not in {"destroyed_model", "destroyed_unit"}
    ):
        return False
    if restore_mode == "fixed_remaining":
        return type(wounds_remaining) is int and wounds_remaining > 0
    if restore_mode == "full_health":
        return wounds_remaining is None
    return False


def _first_death_return_target_shape_matches(
    *,
    clause: RuleClause,
    effect: RuleEffectSpec,
    trigger_parameters: Mapping[str, object],
) -> bool:
    if clause.trigger is None or clause.target is None:
        return False
    parameters = parameter_payload(effect.parameters)
    if clause.trigger.kind is RuleTriggerKind.MODEL_DESTROYED:
        return (
            trigger_parameters.get("destroyed_target") == "this_model"
            and clause.target.kind is RuleTargetKind.THIS_MODEL
            and parameters.get("target") == "this_model"
            and parameters.get("target_scope") == "destroyed_model"
        )
    if clause.trigger.kind is RuleTriggerKind.UNIT_DESTROYED:
        return (
            trigger_parameters.get("destroyed_target") == "this_unit"
            and clause.target.kind is RuleTargetKind.THIS_UNIT
            and parameters.get("target") == "this_unit"
            and parameters.get("target_scope") == "destroyed_unit"
        )
    return False


def _unit_scoped_generic_records(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    trigger_kind: TimingTriggerKind,
) -> tuple[AbilityCatalogRecord, ...]:
    if type(trigger_kind) is not TimingTriggerKind:
        raise GameLifecycleError("Catalog rule consumer trigger kind must be TimingTriggerKind.")
    return tuple(
        record
        for record in ability_index.records_for(trigger_kind)
        if ability_record_is_active_generic_rule_ir(record)
        and _record_source_matches_unit(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        )
    )


def _unit_scoped_generic_records_for_all_timings(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[AbilityCatalogRecord, ...]:
    return tuple(
        record
        for record in ability_index.all_records()
        if ability_record_is_active_generic_rule_ir(record)
        and _record_source_matches_unit(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        )
    )


def _matching_advance_eligibility_records(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
    context: AdvanceEligibilityContext,
    ability: str,
) -> tuple[AbilityCatalogRecord, ...]:
    requested_ability = _validate_identifier("ability", ability)
    army = _army_for_player(armies, player_id=context.player_id)
    unit = _unit_in_army_by_id(army, unit_instance_id=context.unit_instance_id)
    index = ability_indexes_by_player_id.get(context.player_id)
    if index is None:
        raise GameLifecycleError("Catalog advance eligibility index is missing player.")
    current_model_ids = _current_model_instance_ids_for_unit(state=context.state, unit=unit)
    matching_records: list[AbilityCatalogRecord] = []
    for record in _unit_scoped_generic_records(
        ability_index=index,
        unit=unit,
        current_model_instance_ids=current_model_ids,
        trigger_kind=TimingTriggerKind.PASSIVE_QUERY,
    ):
        matching_clauses = tuple(
            clause
            for clause in _clauses_from_record(record)
            if _clause_grants_advance_eligibility(clause, ability=requested_ability)
        )
        if not matching_clauses:
            continue
        if not any(
            clause.target is not None and clause.target.kind is RuleTargetKind.THIS_UNIT
            for clause in matching_clauses
        ):
            _validate_model_scoped_advance_eligibility_source(
                state=context.state,
                record=record,
                unit=unit,
                current_model_instance_ids=current_model_ids,
            )
        matching_records.append(record)
    return tuple(sorted(matching_records, key=lambda record: record.record_id))


def _matching_fall_back_eligibility_records(
    *,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
    context: FallBackEligibilityContext,
    ability: str,
) -> tuple[AbilityCatalogRecord, ...]:
    requested_ability = _validate_identifier("ability", ability)
    army = _army_for_player(armies, player_id=context.player_id)
    unit = _unit_in_army_by_id(army, unit_instance_id=context.unit_instance_id)
    index = ability_indexes_by_player_id.get(context.player_id)
    if index is None:
        raise GameLifecycleError("Catalog Fall Back eligibility index is missing player.")
    current_model_ids = _current_model_instance_ids_for_unit(state=context.state, unit=unit)
    matching_records: list[AbilityCatalogRecord] = []
    for record in _unit_scoped_generic_records(
        ability_index=index,
        unit=unit,
        current_model_instance_ids=current_model_ids,
        trigger_kind=TimingTriggerKind.PASSIVE_QUERY,
    ):
        if any(
            _clause_grants_fall_back_eligibility(clause, ability=requested_ability)
            for clause in _clauses_from_record(record)
        ):
            matching_records.append(record)
    return tuple(sorted(matching_records, key=lambda record: record.record_id))


def _rule_ir_from_record(record: AbilityCatalogRecord) -> RuleIR:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog rule consumer requires an AbilityCatalogRecord.")
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload

    return rule_ir_from_execution_payload(record.definition.replay_payload)


def _clauses_from_record(record: AbilityCatalogRecord) -> tuple[RuleClause, ...]:
    return _scoped_rule_ir_from_record(record).clauses


def _scoped_rule_ir_from_record(record: AbilityCatalogRecord) -> RuleIR:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog rule consumer requires an AbilityCatalogRecord.")
    from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload

    return scoped_rule_ir_from_execution_payload(record.definition.replay_payload)


def _record_source_matches_unit(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> bool:
    if record.source_kind is AbilitySourceKind.DATASHEET:
        return record.datasheet_id == unit.datasheet_id
    if record.source_kind is AbilitySourceKind.WARGEAR:
        return (
            record.datasheet_id == unit.datasheet_id
            and record.wargear_id is not None
            and _unit_has_current_wargear_bearer(
                unit=unit,
                current_model_instance_ids=current_model_instance_ids,
                wargear_id=record.wargear_id,
            )
        )
    return False


def _unit_has_current_wargear_bearer(
    *,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    wargear_id: str,
) -> bool:
    return bool(
        _current_wargear_bearer_model_ids(
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
            wargear_id=wargear_id,
        )
    )


def _record_current_wargear_bearer_model_ids(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog rule consumer requires an AbilityCatalogRecord.")
    if record.source_kind is not AbilitySourceKind.WARGEAR:
        return ()
    if record.wargear_id is None:
        raise GameLifecycleError("Catalog wargear Feel No Pain source is missing wargear_id.")
    return _current_wargear_bearer_model_ids(
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        wargear_id=record.wargear_id,
    )


def _current_wargear_bearer_model_ids(
    *,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    wargear_id: str,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.catalog_source_model_presence import (
        current_wargear_bearer_model_ids,
    )

    return current_wargear_bearer_model_ids(
        unit=unit, current_model_instance_ids=current_model_instance_ids, wargear_id=wargear_id
    )


def _validate_this_model_source_id(
    *,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> str:
    if len(current_model_instance_ids) != 1:
        raise GameLifecycleError("Catalog this-model rule requires exactly one source model.")
    source_model_id = current_model_instance_ids[0]
    for model in unit.own_models:
        if model.model_instance_id != source_model_id:
            continue
        if not model.is_alive:
            raise GameLifecycleError("Catalog this-model source must be alive.")
        return source_model_id
    raise GameLifecycleError("Catalog this-model source is not owned by the unit.")


def _validate_model_scoped_advance_eligibility_source(
    *,
    state: GameState,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> None:
    source_model_id = _validate_this_model_source_id(
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
    )
    _advance_eligibility.validate_model_scoped_source_evidence(
        source_model_instance_id=source_model_id,
        source_is_wargear=record.source_kind is AbilitySourceKind.WARGEAR,
        wargear_bearer_model_instance_ids=_record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        ),
        rules_unit=rules_unit_view_by_id(
            state=state,
            unit_instance_id=unit.unit_instance_id,
        ),
    )


def _clause_targets_this_unit(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return clause.target is not None and clause.target.kind is RuleTargetKind.THIS_UNIT


def _clause_targets_this_model(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return clause.target is not None and clause.target.kind is RuleTargetKind.THIS_MODEL


def _clause_targets_attacker_status_unit(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return clause.target is not None and clause.target.kind in {
        RuleTargetKind.FRIENDLY_UNIT,
        RuleTargetKind.SELECTED_UNIT,
        RuleTargetKind.THIS_MODEL,
        RuleTargetKind.THIS_UNIT,
    }


def _clause_targets_roll_reroll_unit(clause: RuleClause) -> bool:
    if _clause_targets_this_unit(clause):
        return True
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if _clause_targets_this_model(clause):
        return True
    return (
        clause.target is not None
        and clause.target.kind is RuleTargetKind.SELECTED_UNIT
        and _clause_has_leading_unit_relationship(clause)
    )


def _clause_has_leading_unit_relationship(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship") == "this_model_leading_unit"
        for condition in clause.conditions
    )


def _clause_is_structured_wound_reroll_clause(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return (
        _clause_targets_this_model(clause)
        and _clause_has_melee_attack_target_gate(clause)
        and _clause_has_roll_trigger(clause, roll_type="wound", attack_kind="melee")
        and any(
            _effect_is_roll_reroll_permission(effect, roll_type="wound_roll")
            for effect in clause.effects
        )
    )


def _clause_is_structured_destroyed_unit_restore_clause(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return (
        _clause_targets_this_model(clause)
        and _clause_has_destroyed_enemy_unit_gate(clause)
        and clause.trigger is not None
        and clause.trigger.kind is RuleTriggerKind.UNIT_DESTROYED
        and any(effect.kind is RuleEffectKind.RESTORE_LOST_WOUNDS for effect in clause.effects)
    )


def _clause_is_supported_setup_reactive_shoot_charge(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if clause.target is None or clause.target.kind is not RuleTargetKind.ENEMY_UNIT:
        return False
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    trigger_parameters = parameter_payload(trigger.parameters)
    if trigger_parameters != {
        "edge": "end",
        "owner": "opponent",
        "phase": "movement",
        "timing_window": "end_opponent_movement_phase",
    }:
        return False
    if not _clause_has_selected_unit_setup_constraint(clause):
        return False
    if not _clause_has_selected_unit_this_model_distance(clause):
        return False
    actions = {
        _setup_reactive_action_token(effect): parameter_payload(effect.parameters)
        for effect in clause.effects
        if effect.kind is RuleEffectKind.OUT_OF_PHASE_ACTION
    }
    shoot = actions.get("shoot")
    charge = actions.get("charge")
    return (
        shoot is not None
        and shoot.get("action_group") == "setup_reactive_shoot_charge"
        and shoot.get("action_source") == "this_model"
        and shoot.get("target_reference") == "selected_unit"
        and shoot.get("eligible_target_required") is True
        and charge is not None
        and charge.get("action_group") == "setup_reactive_shoot_charge"
        and charge.get("action_source") == "this_model"
        and charge.get("target_reference") == "selected_unit"
        and charge.get("must_end_engaged_with_selected_unit") is True
        and charge.get("suppress_charge_bonus") is True
        and charge.get("suppressed_charge_bonus") == "fights_first"
    )


def _clause_has_selected_unit_setup_constraint(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters)
        == {
            "relationship": "selected_unit_set_up_on_battlefield_this_phase",
            "gate_subject": "selected_unit",
        }
        for condition in clause.conditions
    )


def _clause_has_selected_unit_this_model_distance(clause: RuleClause) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.DISTANCE_PREDICATE:
            continue
        parameters = parameter_payload(condition.parameters)
        if (
            parameters.get("predicate") == "within"
            and parameters.get("range_kind") == "numeric_range"
            and parameters.get("object_kind") == "model"
            and parameters.get("object_reference") == "this"
            and parameters.get("subject") == "selected_unit"
        ):
            distance = parameters.get("distance_inches")
            return (type(distance) is int or type(distance) is float) and distance > 0
    return False


def _setup_reactive_action_token(effect: RuleEffectSpec) -> str:
    parameters = parameter_payload(effect.parameters)
    action = parameters.get("action")
    return "" if type(action) is not str else _catalog_ir_lookup_token(action)


def _clause_is_melee_wound_reroll_against_target_keywords(
    *,
    clause: RuleClause,
    attack_kind: str,
    target_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
) -> bool:
    if attack_kind != "melee":
        return False
    if not _clause_is_structured_wound_reroll_clause(clause):
        return False
    required_keywords = _clause_required_keyword_any(
        clause=clause,
        gate_subject="attack_target",
    )
    return _keywords_match_any(
        target_keywords=target_keywords,
        name_keywords=name_keywords,
        required_keywords=required_keywords,
    )


def _clause_is_destroyed_enemy_keyword_restore_lost_wounds(
    *,
    clause: RuleClause,
    destroyed_unit_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
) -> bool:
    if not _clause_is_structured_destroyed_unit_restore_clause(clause):
        return False
    required_keywords = _clause_required_keyword_any(
        clause=clause,
        gate_subject="destroyed_unit",
    )
    return _keywords_match_any(
        target_keywords=destroyed_unit_keywords,
        name_keywords=name_keywords,
        required_keywords=required_keywords,
    )


def _clause_has_roll_trigger(
    clause: RuleClause,
    *,
    roll_type: str,
    attack_kind: str | None = None,
) -> bool:
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.DICE_ROLL:
        return False
    parameters = parameter_payload(trigger.parameters)
    return parameters.get("roll_type") == roll_type and (
        attack_kind is None or parameters.get("attack_kind") == attack_kind
    )


def _clause_has_melee_attack_target_gate(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship") == "this_model_makes_attack"
        and parameter_payload(condition.parameters).get("attack_kind") == "melee"
        and parameter_payload(condition.parameters).get("gate_subject") == "attack_target"
        for condition in clause.conditions
    ) and bool(_clause_required_keyword_any(clause=clause, gate_subject="attack_target"))


def _clause_is_supported_this_model_attack_roll_modifier(
    clause: RuleClause,
    effect: RuleEffectSpec,
) -> bool:
    return _attack_conditions.clause_effect_is_supported_this_model_attack_roll_modifier(
        clause,
        effect,
    )


def _clause_has_destroyed_enemy_unit_gate(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship")
        == "this_model_destroyed_unit"
        and parameter_payload(condition.parameters).get("destroyed_allegiance") == "enemy"
        and parameter_payload(condition.parameters).get("gate_subject") == "destroyed_unit"
        for condition in clause.conditions
    ) and bool(_clause_required_keyword_any(clause=clause, gate_subject="destroyed_unit"))


def _clause_required_keyword_any(
    *,
    clause: RuleClause,
    gate_subject: str,
) -> tuple[str, ...]:
    required_keywords: list[str] = []
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.KEYWORD_GATE:
            continue
        parameters = parameter_payload(condition.parameters)
        if parameters.get("gate_subject") != gate_subject:
            continue
        value = parameters.get("required_keyword_any")
        if value is None:
            continue
        if type(value) is not tuple:
            raise GameLifecycleError("Catalog keyword-any condition must be a tuple.")
        required_keywords.extend(_keyword_tuple_from_any_parameter(value))
    return tuple(dict.fromkeys(required_keywords))


def _keyword_tuple_from_any_parameter(value: tuple[object, ...]) -> tuple[str, ...]:
    keywords = _validate_keyword_tokens("required_keyword_any", value)
    if not keywords:
        raise GameLifecycleError("Catalog keyword-any condition is empty.")
    return keywords


def _keywords_match_any(
    *,
    target_keywords: tuple[str, ...],
    required_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...] = (),
) -> bool:
    return any(
        keyword_inventory_contains(
            keywords=target_keywords,
            keyword=keyword,
            name_keywords=name_keywords,
            normalizer=_catalog_keyword_token,
        )
        for keyword in required_keywords
    )


def _clause_targets_weapon_keyword_grant_unit(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if clause.trigger is not None or _datasheet.clause_has_invalid_exact_datasheet_runtime_shape(
        clause
    ):
        return False
    return _clause_targets_this_unit(clause) or (
        clause.target is not None
        and clause.target.kind is RuleTargetKind.SELECTED_UNIT
        and _clause_has_leading_unit_relationship(clause)
    )


def _clause_is_named_weapon_ability_choice(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if clause.trigger is None or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    if (
        trigger_parameters.get("edge") != "during"
        or trigger_parameters.get("owner") != "active_player"
        or trigger_parameters.get("phase") != BattlePhase.SHOOTING.value
    ):
        return False
    if (
        clause.duration is None
        or clause.duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT
        or parameter_payload(clause.duration.parameters).get("endpoint") != "phase"
    ):
        return False
    if clause.target is None or clause.target.kind not in {
        RuleTargetKind.THIS_MODEL,
        RuleTargetKind.THIS_UNIT,
    }:
        return False
    if len(clause.effects) < 2:
        return False
    return all(_effect_is_named_weapon_ability_choice_option(effect) for effect in clause.effects)


def _effect_is_named_weapon_ability_choice_option(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return False
    parameters = parameter_payload(effect.parameters)
    keyword = _weapon_keyword_from_parameters(parameters)
    return keyword is not None and _weapon_ability_choice_has_supported_runtime_shape(
        parameters,
        keyword=keyword,
    )


def _clause_is_supported_unit_move_completed_mortal_wounds(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if move_crossing_rule(clause) is not None:
        return True
    if not clause.is_supported:
        return False
    trigger = clause.trigger
    if trigger is None or trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    trigger_parameters = parameter_payload(trigger.parameters)
    if trigger_parameters.get("edge") != "after" or trigger_parameters.get("subject") != (
        "this_unit"
    ):
        return False
    if clause.target is None or clause.target.kind is not RuleTargetKind.ENEMY_UNIT:
        return False
    charge_shape = (
        trigger_parameters.get("phase") == BattlePhase.CHARGE.value
        and trigger_parameters.get("timing_window") == "charge_move_end"
        and len(clause.effects) == 1
        and _clause_has_selected_enemy_unit_engagement_range_target(
            clause,
            source_scope="model"
            if parameter_payload(clause.effects[0].parameters).get("roll_count_scope")
            == "source_model"
            else "unit",
        )
    )
    movement_shape = (
        trigger_parameters.get("phase") == BattlePhase.MOVEMENT.value
        and trigger_parameters.get("timing_window") == "movement_move_end_or_setup"
        and trigger_parameters.get("actions") == ("set_up", "normal_move", "advance", "fall_back")
        and trigger_parameters.get("optional") is True
        and _clause_has_selected_enemy_unit_visible_range_target(clause)
        and len(clause.effects) == 2
        and any(_effect_is_stratagem_target_restriction(effect) for effect in clause.effects)
    )
    return (charge_shape or movement_shape) and len(
        tuple(
            effect
            for effect in clause.effects
            if _effect_is_supported_unit_move_completed_mortal_wounds(effect)
        )
    ) == 1


def _clause_has_selected_enemy_unit_visible_range_target(clause: RuleClause) -> bool:
    frequency = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.FREQUENCY_LIMIT
    )
    distances = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.DISTANCE_PREDICATE
    )
    visibility = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.VISIBILITY_PREDICATE
    )
    return (
        len(frequency) == 1
        and parameter_payload(frequency[0].parameters) == {"limit": 1, "period": "turn"}
        and len(distances) == 1
        and parameter_payload(distances[0].parameters)
        == {
            "distance_inches": 8,
            "object_kind": "unit",
            "predicate": "within",
            "subject": "selected_enemy_unit",
        }
        and len(visibility) == 1
        and parameter_payload(visibility[0].parameters)
        == {
            "object_reference": "this_unit",
            "predicate": "visible_to",
            "subject": "selected_enemy_unit",
        }
    )


def _effect_is_stratagem_target_restriction(effect: RuleEffectSpec) -> bool:
    parameters = parameter_payload(effect.parameters)
    return (
        effect.kind is RuleEffectKind.GRANT_ABILITY
        and parameters.get("ability") == "stratagem_target_restriction"
        and parameters.get("target_scope") == "this_unit"
        and parameters.get("forbidden_stratagem_handler_ids") == ("core:explosives",)
    )


def _clause_has_selected_enemy_unit_engagement_range_target(
    clause: RuleClause, *, source_scope: str = "unit"
) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.DISTANCE_PREDICATE:
            continue
        parameters = parameter_payload(condition.parameters)
        if (
            parameters.get("predicate") == "within_engagement_range"
            and parameters.get("range_kind") == "engagement_range"
            and parameters.get("negated") is False
            and parameters.get("object_kind") == source_scope
            and parameters.get("object_reference") == "this"
        ):
            return True
    return False


def _effect_is_supported_unit_move_completed_mortal_wounds(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.INFLICT_MORTAL_WOUNDS:
        return False
    parameters = parameter_payload(effect.parameters)
    success_threshold = parameters.get("success_threshold")
    charge_shape = (
        parameters.get("damage_kind") == "mortal_wounds"
        and parameters.get("mortal_wounds_expression") == "D3"
        and parameters.get("roll_count") == 1
        and parameters.get("roll_count_scope") == "each_model_in_this_unit"
        and parameters.get("roll_expression") == "D6"
        and type(success_threshold) is int
        and 2 <= success_threshold <= 6
        and parameters.get("target_scope") == "selected_enemy_unit"
    )
    movement_shape = (
        parameters.get("damage_kind") == "mortal_wounds"
        and parameters.get("mortal_wounds_expression") == "1"
        and parameters.get("maximum_mortal_wounds") == 6
        and parameters.get("required_model_keyword") == "SWOOPING HAWKS"
        and parameters.get("roll_count_scope") == "each_model_in_this_unit"
        and parameters.get("roll_expression") == "D6"
        and parameters.get("success_threshold") == 4
        and parameters.get("target_scope") == "selected_enemy_unit"
    )
    model_tier_shape = (
        parameters.get("damage_kind") == "mortal_wounds"
        and parameters.get("roll_count") == 1
        and parameters.get("roll_count_scope") == "source_model"
        and parameters.get("roll_expression") == "D6"
        and parameters.get("target_scope") == "selected_enemy_unit"
        and _move_completed_damage_tier_tokens(parameters) is not None
    )
    return charge_shape or movement_shape or model_tier_shape


def _move_completed_damage_tier_tokens(parameters: Mapping[str, object]) -> tuple[str, ...] | None:
    minimum = parameters.get("success_threshold")
    raw = parameters.get("mortal_wounds_by_successful_result")
    if type(minimum) is not int or not 2 <= minimum <= 6 or not isinstance(raw, tuple):
        return None
    values = cast(tuple[object, ...], raw)
    if len(values) != 7 - minimum or not all(
        type(value) is str and value in {"1", "D3", "D3+3"} for value in values
    ):
        return None
    return cast(tuple[str, ...], values)


def _effect_is_roll_reroll_permission(effect: RuleEffectSpec, *, roll_type: str) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.REROLL_PERMISSION:
        return False
    parameters = parameter_payload(effect.parameters)
    if parameters.get("target_reference") in {"selected_unit", "tracked_target"}:
        return False
    value = parameters.get("roll_type")
    if type(value) is not str:
        return False
    return _CATALOG_IR_ROLL_REROLL_CONSUMER_IDS.get(
        _catalog_ir_lookup_token(value)
    ) == _CATALOG_IR_ROLL_REROLL_CONSUMER_IDS.get(_catalog_ir_lookup_token(roll_type))


def _roll_reroll_consumer_id_for_effect(effect: RuleEffectSpec) -> str | None:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.REROLL_PERMISSION:
        return None
    parameters = parameter_payload(effect.parameters)
    if parameters.get("target_reference") in {"selected_unit", "tracked_target"}:
        return None
    roll_type = parameters.get("roll_type")
    if type(roll_type) is not str:
        return None
    return _CATALOG_IR_ROLL_REROLL_CONSUMER_IDS.get(_catalog_ir_lookup_token(roll_type))


def _roll_modifier_consumer_id_for_effect(effect: RuleEffectSpec) -> str | None:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL:
        return None
    parameters = parameter_payload(effect.parameters)
    roll_type = parameters.get("roll_type")
    if type(roll_type) is not str:
        return None
    return _CATALOG_IR_ROLL_MODIFIER_CONSUMER_IDS.get(_catalog_ir_lookup_token(roll_type))


def _weapon_keyword_grant_consumer_ids_for_effect(effect: RuleEffectSpec) -> tuple[str, ...]:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return ()
    parameters = parameter_payload(effect.parameters)
    keyword = _weapon_keyword_from_parameters(parameters)
    if keyword is None:
        return ()
    if _weapon_ability_choice_has_supported_runtime_shape(parameters, keyword=keyword):
        return (
            CATALOG_IR_NAMED_WEAPON_ABILITY_CHOICE_CONSUMER_ID,
            CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
            _catalog_ir_weapon_keyword_grant_consumer_id(keyword.value),
        )
    if not _weapon_keyword_grant_has_supported_runtime_shape(parameters, keyword=keyword):
        return ()
    return (
        CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
        _catalog_ir_weapon_keyword_grant_consumer_id(keyword.value),
    )


def _effect_is_leadership_set(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.SET_CHARACTERISTIC:
        return False
    parameters = parameter_payload(effect.parameters)
    return parameters.get("characteristic") == Characteristic.LEADERSHIP.value


def _effect_is_feel_no_pain_grant(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.GRANT_ABILITY:
        return False
    parameters = parameter_payload(effect.parameters)
    return parameters.get("ability") == "Feel No Pain"


def _effect_is_turn_end_reserve_permission(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.PLACEMENT_PERMISSION:
        return False
    parameters = parameter_payload(effect.parameters)
    return (
        parameters.get("placement_kind") == "turn_end_reserves"
        and parameters.get("reserve_kind") == "strategic_reserves"
        and parameters.get("action") == "remove_from_battlefield_to_strategic_reserves"
    )


def _effect_is_minimum_unmodified_hit_success(effect: RuleEffectSpec) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS:
        return False
    parameters = parameter_payload(effect.parameters)
    threshold = parameters.get("minimum_unmodified_success")
    return (
        parameters.get("status") == "minimum_unmodified_hit_success"
        and parameters.get("roll_type") == "hit"
        and parameters.get("attack_role") == "attacker"
        and type(threshold) is int
        and 2 <= threshold <= 6
    )


def _clause_grants_fall_back_eligibility(clause: RuleClause, *, ability: str) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog Fall Back eligibility requires RuleClause.")
    requested_ability = _validate_identifier("ability", ability)
    return _clause_targets_this_unit(clause) and any(
        _effect_grants_ability(effect, ability=requested_ability) for effect in clause.effects
    )


def _fall_back_eligibility_consumer_id_for_effect(effect: RuleEffectSpec) -> str | None:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.GRANT_ABILITY:
        return None
    parameters = parameter_payload(effect.parameters)
    ability = parameters.get("ability")
    if type(ability) is not str:
        return None
    return _CATALOG_IR_FALL_BACK_ELIGIBILITY_GRANT_CONSUMER_IDS.get(
        _catalog_ir_lookup_token(ability)
    )


def _effect_grants_ability(effect: RuleEffectSpec, *, ability: str) -> bool:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    if effect.kind is not RuleEffectKind.GRANT_ABILITY:
        return False
    parameters = parameter_payload(effect.parameters)
    value = parameters.get("ability")
    return type(value) is str and _catalog_ir_lookup_token(value) == _catalog_ir_lookup_token(
        ability
    )


def _feel_no_pain_source_from_effect(
    *,
    record: AbilityCatalogRecord,
    clause: RuleClause,
    effect_index: int,
    effect: RuleEffectSpec,
) -> FeelNoPainSource:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog Feel No Pain source requires an ability record.")
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog Feel No Pain source requires a rule clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError("Catalog Feel No Pain effect_index must be non-negative.")
    if not _effect_is_feel_no_pain_grant(effect):
        raise GameLifecycleError("Catalog Feel No Pain source requires a Feel No Pain grant.")
    parameters = parameter_payload(effect.parameters)
    return FeelNoPainSource(
        source_id=f"{record.record_id}:{clause.clause_id}:effect-{effect_index:03d}",
        threshold=_int_parameter(parameters, key="threshold"),
        attack_condition=_feel_no_pain_attack_condition_parameter(parameters),
        mortal_wounds=_optional_bool_parameter(parameters, key="mortal_wounds"),
    )


def _catalog_roll_reroll_permission(
    *,
    record: AbilityCatalogRecord,
    clause: RuleClause,
    effect_index: int,
    player_id: str,
    roll_type: str,
    timing_window: str,
) -> RerollPermission:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog reroll permission requires an ability record.")
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog reroll permission requires a rule clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError("Catalog reroll permission effect_index must be non-negative.")
    return RerollPermission(
        source_id=f"{record.record_id}:{clause.clause_id}:effect-{effect_index:03d}:reroll",
        timing_window=_validate_identifier("timing_window", timing_window),
        owning_player_id=_validate_identifier("player_id", player_id),
        eligible_roll_type=_validate_identifier("roll_type", roll_type),
        component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
    )


def _catalog_weapon_keyword_grant_from_effect(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    clause: RuleClause,
    effect_index: int,
    effect: RuleEffectSpec,
) -> CatalogWeaponKeywordGrant | None:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog weapon keyword grant requires an ability record.")
    _validate_unit(unit)
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog weapon keyword grant requires a rule clause.")
    if type(effect_index) is not int or effect_index < 0:
        raise GameLifecycleError("Catalog weapon keyword grant effect_index must be non-negative.")
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog weapon keyword grant requires a rule effect.")
    if effect.kind is not RuleEffectKind.GRANT_WEAPON_ABILITY:
        return None
    parameters = parameter_payload(effect.parameters)
    keyword = _weapon_keyword_from_parameters(parameters)
    if keyword is None:
        return None
    if not _weapon_keyword_grant_has_supported_runtime_shape(parameters, keyword=keyword):
        return None
    return CatalogWeaponKeywordGrant(
        source_id=f"{record.record_id}:{clause.clause_id}:effect-{effect_index:03d}:weapon-keyword",
        keyword=keyword,
        weapon_scope=_weapon_scope_parameter(parameters),
        ability=_weapon_ability_descriptor_for_grant(parameters=parameters, keyword=keyword),
        tracked_target=tracked_target_weapon_grant_from_clause(
            clause=clause,
            source_rule_id=record.definition.source_id,
        ),
        source_unit_instance_id=unit.unit_instance_id,
        requires_source_leading=_clause_has_leading_unit_relationship(clause),
    )


def _weapon_keyword_from_parameters(parameters: Mapping[str, object]) -> WeaponKeyword | None:
    value = parameters.get("weapon_ability")
    if type(value) is not str:
        return None
    try:
        return weapon_keyword_from_token(value)
    except WeaponProfileError as exc:
        raise GameLifecycleError("Catalog weapon keyword grant has unsupported keyword.") from exc


def _weapon_keyword_grant_has_supported_runtime_shape(
    parameters: Mapping[str, object],
    *,
    keyword: WeaponKeyword,
) -> bool:
    if _optional_weapon_scope_parameter(parameters) is None:
        return False
    if keyword is WeaponKeyword.BLAST:
        return "weapon_ability_value" not in parameters or (
            _optional_positive_int_parameter(parameters, key="weapon_ability_value") is not None
        )
    if keyword in _VALUE_REQUIRED_WEAPON_KEYWORDS:
        return _optional_positive_int_parameter(parameters, key="weapon_ability_value") is not None
    return keyword is not WeaponKeyword.HUNTER


def _weapon_ability_choice_has_supported_runtime_shape(
    parameters: Mapping[str, object],
    *,
    keyword: WeaponKeyword,
) -> bool:
    if parameters.get("selection_kind") != "select_one":
        return False
    for key in ("selection_group_id", "selection_option_id", "target_scope"):
        if type(parameters.get(key)) is not str:
            return False
    selection_index = parameters.get("selection_option_index")
    if type(selection_index) is not int or selection_index < 1:
        return False
    if _optional_named_weapon_names(parameters) is None:
        return False
    if _optional_named_weapon_choice_target_scope(parameters) is None:
        return False
    if keyword is WeaponKeyword.BLAST:
        return "weapon_ability_value" not in parameters or (
            _optional_positive_int_parameter(parameters, key="weapon_ability_value") is not None
        )
    if keyword in _VALUE_REQUIRED_WEAPON_KEYWORDS:
        if keyword is WeaponKeyword.SUSTAINED_HITS:
            return _optional_weapon_ability_choice_value_parameter(parameters) is not None
        return _optional_positive_int_parameter(parameters, key="weapon_ability_value") is not None
    return keyword is not WeaponKeyword.HUNTER


def _weapon_ability_descriptor_for_grant(
    *,
    parameters: Mapping[str, object],
    keyword: WeaponKeyword,
) -> AbilityDescriptor | None:
    from warhammer40k_core.engine.weapon_ability_grants import weapon_ability_descriptor_for_grant

    return weapon_ability_descriptor_for_grant(parameters=parameters, keyword=keyword)


_VALUE_REQUIRED_WEAPON_KEYWORDS = frozenset(
    {
        WeaponKeyword.CLEAVE,
        WeaponKeyword.MELTA,
        WeaponKeyword.RAPID_FIRE,
        WeaponKeyword.SUSTAINED_HITS,
    }
)


def _weapon_scope_parameter(parameters: Mapping[str, object]) -> str:
    scope = _optional_weapon_scope_parameter(parameters)
    if scope is None:
        raise GameLifecycleError("Catalog weapon keyword grant requires a generic weapon scope.")
    return scope


def _optional_weapon_scope_parameter(parameters: Mapping[str, object]) -> str | None:
    value = parameters.get("weapon_scope")
    if value is not None:
        return _weapon_scope_from_token(value)
    return None


def _weapon_scope_from_token(value: object) -> str:
    if type(value) is not str:
        raise GameLifecycleError("Catalog weapon keyword grant weapon_scope must be a string.")
    if value not in {"all", "melee", "ranged"}:
        raise GameLifecycleError("Unsupported catalog weapon keyword grant scope.")
    return value


def _weapon_keyword_from_value(value: object) -> WeaponKeyword:
    if type(value) is WeaponKeyword:
        return value
    if type(value) is str:
        try:
            return weapon_keyword_from_token(value)
        except WeaponProfileError as exc:
            raise GameLifecycleError(
                "Catalog weapon keyword grant keyword is unsupported."
            ) from exc
    raise GameLifecycleError("Catalog weapon keyword grant keyword must be a WeaponKeyword.")


def _required_positive_int_parameter(parameters: Mapping[str, object], *, key: str) -> int:
    value = _optional_positive_int_parameter(parameters, key=key)
    if value is None:
        raise GameLifecycleError(f"Catalog rule parameter {key} must be a positive integer.")
    return value


def _validate_positive_int(field_name: str, value: object) -> int:
    if type(value) is not int or value < 1:
        raise GameLifecycleError(f"Catalog rule parameter {field_name} must be a positive integer.")
    return value


def _optional_positive_int_parameter(parameters: Mapping[str, object], *, key: str) -> int | None:
    value = parameters.get(key)
    if value is None:
        return None
    if type(value) is not int or value < 1:
        raise GameLifecycleError(f"Catalog rule parameter {key} must be a positive integer.")
    return value


def _optional_bool_parameter(parameters: Mapping[str, object], *, key: str) -> bool:
    value = parameters.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise GameLifecycleError(f"Catalog rule parameter {key} must be a bool.")
    return value


def _required_string_parameter(parameters: Mapping[str, object], *, key: str) -> str:
    value = parameters.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Catalog rule parameter {key} must be a string.")
    return _validate_identifier(key, value)


def _optional_weapon_ability_choice_value_parameter(
    parameters: Mapping[str, object],
) -> int | str | None:
    value = parameters.get("weapon_ability_value")
    if value is None:
        return None
    return _validate_weapon_ability_choice_value(value)


def _validate_weapon_ability_choice_value(value: object) -> int | str:
    if type(value) is int and value >= 1:
        return value
    if type(value) is str and value == "D3":
        return value
    raise GameLifecycleError("Catalog rule weapon ability value must be positive or D3.")


def _optional_named_weapon_names(parameters: Mapping[str, object]) -> tuple[str, ...] | None:
    names = parameters.get("weapon_names")
    if type(names) is tuple:
        return _validate_named_weapon_names(cast(tuple[object, ...], names))
    if names is not None:
        raise GameLifecycleError(
            "Catalog named weapon ability choice weapon_names must be a tuple."
        )
    name = parameters.get("weapon_name")
    if type(name) is str:
        return _validate_named_weapon_names((name,))
    return None


def _weapon_names_from_parameters(parameters: Mapping[str, object]) -> tuple[str, ...]:
    names = _optional_named_weapon_names(parameters)
    if names is None:
        raise GameLifecycleError("Catalog named weapon ability choice requires weapon names.")
    return names


def _validate_named_weapon_names(values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError("Catalog named weapon names must be a tuple.")
    names: list[str] = []
    seen: set[str] = set()
    for value in cast(tuple[object, ...], values):
        if type(value) is not str:
            raise GameLifecycleError("Catalog named weapon names must contain strings.")
        name = value.strip()
        if not name:
            raise GameLifecycleError("Catalog named weapon names must not be empty.")
        token = _weapon_name_match_token(name)
        if token in seen:
            raise GameLifecycleError("Catalog named weapon names must not duplicate names.")
        seen.add(token)
        names.append(name)
    if not names:
        raise GameLifecycleError("Catalog named weapon names must not be empty.")
    return tuple(names)


def _optional_named_weapon_choice_target_scope(
    parameters: Mapping[str, object],
) -> str | None:
    value = parameters.get("target_scope")
    if type(value) is not str:
        return None
    return _validate_named_weapon_choice_target_scope(value)


def _validate_named_weapon_choice_target_scope(value: object) -> str:
    if type(value) is not str:
        raise GameLifecycleError(
            "Catalog named weapon ability choice target_scope must be a string."
        )
    scope = value.strip()
    if scope in {"this_model", "models_in_this_unit"}:
        return scope
    raise GameLifecycleError("Unsupported catalog named weapon ability choice target scope.")


def _validate_named_weapon_choice_option(
    option: object,
) -> CatalogNamedWeaponAbilityChoiceOption:
    if type(option) is not CatalogNamedWeaponAbilityChoiceOption:
        raise GameLifecycleError("Catalog named weapon ability choice requires option values.")
    return option


def _validate_post_shoot_hit_target_status_option(
    option: object,
) -> CatalogPostShootHitTargetStatusOption:
    if type(option) is not CatalogPostShootHitTargetStatusOption:
        raise GameLifecycleError("Catalog post-shoot status requires option values.")
    return option


def _validate_unit_move_completed_mortal_wounds_target_option(
    option: object,
) -> CatalogUnitMoveCompletedMortalWoundsTargetOption:
    if type(option) is not CatalogUnitMoveCompletedMortalWoundsTargetOption:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds requires target option values."
        )
    return option


def _validate_identifier_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError(f"Catalog {field_name} must be a tuple.")
    resolved = tuple(
        _validate_identifier(field_name, value) for value in cast(tuple[object, ...], values)
    )
    if len(set(resolved)) != len(resolved):
        raise GameLifecycleError(f"Catalog {field_name} must not contain duplicates.")
    return tuple(sorted(resolved))


def _unit_move_completed_decisions(context: UnitMoveCompletedContext) -> DecisionController:
    if type(context) is not UnitMoveCompletedContext:
        raise GameLifecycleError("Catalog move-completed mortal wounds requires context.")
    if context.decisions is None:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds requires DecisionController context."
        )
    return context.decisions


def _catalog_mortal_wounds_dice_expression(token: str) -> DiceExpression | int:
    normalized = _string_identifier("mortal_wounds_expression", token).upper()
    if normalized == "D3":
        return DiceExpression(quantity=1, sides=3)
    if normalized == "D3+3":
        return DiceExpression(quantity=1, sides=3, modifier=3)
    if normalized == "1":
        return 1
    raise GameLifecycleError("Unsupported catalog move-completed mortal wounds expression.")


def _mortal_wounds_expression_token(
    expression: DiceExpression | int | MoveCompletedDamageTiers,
) -> str | list[str]:
    if isinstance(expression, MoveCompletedDamageTiers):
        return [
            str(value) if isinstance(value, int) else value.canonical()
            for value in expression.expressions
        ]
    if isinstance(expression, int):
        return str(expression)
    return expression.canonical()


def _weapon_scope_matches_profile(*, weapon_scope: str, profile: WeaponProfile) -> bool:
    if type(profile) is not WeaponProfile:
        raise GameLifecycleError("Catalog weapon keyword grant requires a WeaponProfile.")
    scope = _weapon_scope_from_token(weapon_scope)
    if scope == "all":
        return True
    if scope == "melee":
        return profile.range_profile.kind is RangeProfileKind.MELEE
    if scope == "ranged":
        return profile.range_profile.kind is RangeProfileKind.DISTANCE
    raise GameLifecycleError("Unsupported catalog weapon keyword grant scope.")


def _feel_no_pain_attack_condition_parameter(
    parameters: Mapping[str, object],
) -> FeelNoPainAttackCondition | None:
    value = parameters.get("attack_condition")
    if value is None:
        return None
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(
            "Catalog rule parameter attack_condition must be a non-empty string."
        )
    return feel_no_pain_attack_condition_from_token(value.strip())


def _owner_player_id_for_unit(*, state: GameState, unit: UnitInstance) -> str:
    for army in state.army_definitions:
        if any(stored.unit_instance_id == unit.unit_instance_id for stored in army.units):
            return army.player_id
    raise GameLifecycleError("Core ability source registration requires a mustered unit.")


def _catalog_ir_hook_ids_for_effect(effect: RuleEffectSpec) -> tuple[str, ...]:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule consumer requires RuleEffectSpec values.")
    parameters = parameter_payload(effect.parameters)
    if datasheet_consumer_ids := _datasheet.consumer_ids_for_effect(effect):
        return datasheet_consumer_ids
    if effect.kind is RuleEffectKind.MODIFY_DICE_ROLL:
        return _catalog_ir_roll_modifier_hook_ids(parameters)
    if effect.kind is RuleEffectKind.OVERRIDE_DICE_ROLL_RESULT:
        return (CATALOG_IR_DICE_RESULT_OVERRIDE_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS:
        return (CATALOG_IR_FORCE_DESPERATE_ESCAPE_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.REROLL_PERMISSION:
        return _catalog_ir_roll_reroll_hook_ids(parameters)
    if effect.kind is RuleEffectKind.SET_CHARACTERISTIC:
        characteristic = _characteristic_parameter(parameters, key="characteristic")
        return (_catalog_ir_characteristic_query_consumer_id(characteristic),)
    if effect.kind is RuleEffectKind.MODIFY_CHARACTERISTIC:
        characteristic = _characteristic_parameter(parameters, key="characteristic")
        return (_catalog_ir_characteristic_modifier_consumer_id(characteristic),)
    if effect.kind is RuleEffectKind.MODIFY_MOVE_DISTANCE:
        if (
            parameters.get("movement_mode") == "consolidate"
            and parameters.get("operation") == "set_maximum"
        ):
            return (_datasheet.CATALOG_IR_FIGHT_ACTIVATION_MOVEMENT_DISTANCE_CONSUMER_ID,)
        return (_catalog_ir_characteristic_modifier_consumer_id(Characteristic.MOVEMENT),)
    if effect.kind is RuleEffectKind.SPLIT_UNIT:
        return (_unit_split.UNIT_SPLIT_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.OUT_OF_PHASE_ACTION:
        parameters = parameter_payload(effect.parameters)
        if triggered_movement_ids := _triggered_move.consumer_ids_for_effect(effect):
            return triggered_movement_ids
        if parameters.get("action_group") == "setup_reactive_shoot_charge" and parameters.get(
            "action"
        ) in {"shoot", "charge"}:
            return (CATALOG_IR_SETUP_REACTIVE_SHOOT_CHARGE_CONSUMER_ID,)
        return ()
    if (
        effect.kind is RuleEffectKind.PLACEMENT_PERMISSION
        and _prebattle_redeploy.effect_is_prebattle_redeploy_permission(effect)
    ):
        return (CATALOG_IR_PREBATTLE_REDEPLOY_PERMISSION_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.GRANT_WEAPON_ABILITY:
        consumer_ids = _weapon_keyword_grant_consumer_ids_for_effect(effect)
        if consumer_ids:
            return consumer_ids
        keyword = _string_parameter(parameters, key="weapon_ability")
        return (
            CATALOG_IR_WEAPON_KEYWORD_GRANT_CONSUMER_ID,
            _catalog_ir_weapon_keyword_grant_consumer_id(keyword),
        )
    if effect.kind is RuleEffectKind.GRANT_ABILITY and _effect_is_feel_no_pain_grant(effect):
        return (CATALOG_IR_FEEL_NO_PAIN_SOURCE_CONSUMER_ID,)
    contextual_hook_ids = _contextual.hook_ids_for_effect(effect)
    if contextual_hook_ids:
        return contextual_hook_ids
    if _effect_is_minimum_unmodified_hit_success(effect):
        return (CATALOG_IR_MINIMUM_UNMODIFIED_HIT_SUCCESS_CONSUMER_ID,)
    if effect.kind is RuleEffectKind.RESTORE_LOST_WOUNDS:
        return (CATALOG_IR_DESTROYED_UNIT_RESTORE_LOST_WOUNDS_CONSUMER_ID,)
    if effect.kind in {
        RuleEffectKind.GRANT_ABILITY,
        RuleEffectKind.PLACEMENT_PERMISSION,
    }:
        return _catalog_ir_rule_exception_hook_ids(effect.kind, parameters)
    return ()


def catalog_rule_ir_consumer_ids_for_effect(
    effect: RuleEffectSpec,
) -> tuple[str, ...]:
    """Return stable consumer identities capable of hosting one effect."""
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Catalog rule effect consumption requires RuleEffectSpec.")
    if effect.kind is RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION:
        return (CATALOG_IR_MOVEMENT_TRANSIT_PERMISSION_CONSUMER_ID,)
    return tuple(
        sorted(
            {
                *_catalog_ir_hook_ids_for_effect(effect),
                *_conditional_charge.consumer_ids_for_effect(effect),
            }
        )
    )


def _catalog_ir_roll_modifier_hook_ids(parameters: Mapping[str, object]) -> tuple[str, ...]:
    roll_type = _string_parameter(parameters, key="roll_type")
    consumer_id = _CATALOG_IR_ROLL_MODIFIER_CONSUMER_IDS.get(_catalog_ir_lookup_token(roll_type))
    if consumer_id is None:
        return ()
    return (consumer_id,)


def _catalog_ir_roll_reroll_hook_ids(parameters: Mapping[str, object]) -> tuple[str, ...]:
    if parameters.get("target_reference") in {"selected_unit", "tracked_target"}:
        return ()
    roll_type = _string_parameter(parameters, key="roll_type")
    consumer_id = _CATALOG_IR_ROLL_REROLL_CONSUMER_IDS.get(_catalog_ir_lookup_token(roll_type))
    if consumer_id is None:
        return ()
    return (consumer_id,)


def _catalog_ir_rule_exception_hook_ids(
    effect_kind: RuleEffectKind,
    parameters: Mapping[str, object],
) -> tuple[str, ...]:
    if effect_kind is RuleEffectKind.GRANT_ABILITY:
        ability = _string_parameter(parameters, key="ability")
        consumer_id = _CATALOG_IR_RULE_EXCEPTION_CONSUMER_IDS.get(_catalog_ir_lookup_token(ability))
        if consumer_id is None:
            return ()
        return (consumer_id,)
    placement_kind = parameters.get("placement_kind")
    if type(placement_kind) is not str:
        return ()
    consumer_id = _CATALOG_IR_RULE_EXCEPTION_CONSUMER_IDS.get(
        _catalog_ir_lookup_token(placement_kind)
    )
    if consumer_id is None:
        return ()
    return (consumer_id,)


def _catalog_ir_characteristic_query_consumer_id(characteristic: Characteristic) -> str:
    return f"catalog-ir:{_catalog_ir_token(characteristic.value)}-characteristic-query"


def _catalog_ir_characteristic_modifier_consumer_id(characteristic: Characteristic) -> str:
    return f"catalog-ir:{_catalog_ir_token(characteristic.value)}-characteristic-modifier"


def _catalog_ir_weapon_keyword_grant_consumer_id(keyword: str) -> str:
    return f"catalog-ir:weapon-keyword-grant:{_catalog_ir_token(keyword)}"


def _characteristic_parameter(
    parameters: Mapping[str, object],
    *,
    key: str,
) -> Characteristic:
    value = _string_parameter(parameters, key=key)
    try:
        return Characteristic(value)
    except ValueError as exc:
        raise GameLifecycleError("Catalog rule characteristic parameter is invalid.") from exc


def _string_parameter(parameters: Mapping[str, object], *, key: str) -> str:
    value = parameters.get(key)
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(f"Catalog rule parameter {key} must be a non-empty string.")
    return value.strip()


def _string_identifier(label: str, value: object) -> str:
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(f"{label} must be a non-empty string.")
    return value.strip()


def _catalog_ir_token(value: str) -> str:
    return value.strip().lower().replace("_", "-").replace(" ", "-")


def _catalog_ir_lookup_token(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _catalog_keyword_token(value: str) -> str:
    return value.strip().upper().replace("-", "_").replace(" ", "_")


def _int_parameter(parameters: Mapping[str, object], *, key: str) -> int:
    value = parameters.get(key)
    if type(value) is not int:
        raise GameLifecycleError(f"Catalog rule parameter {key} must be an integer.")
    return value


def _validate_ability_index(ability_index: object) -> AbilityCatalogIndex:
    if type(ability_index) is not AbilityCatalogIndex:
        raise GameLifecycleError("Catalog rule consumer requires an AbilityCatalogIndex.")
    return ability_index


def _validate_game_state(state: GameState) -> GameState:
    from warhammer40k_core.engine.game_state import GameState as GameStateType

    if type(state) is not GameStateType:
        raise GameLifecycleError("Catalog rule consumer requires a GameState.")
    return state


def _validate_unit(unit: UnitInstance) -> UnitInstance:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Catalog rule consumer requires a UnitInstance.")
    return unit


def _validate_current_model_instance_ids(values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError("Catalog rule current model evidence must be a tuple.")
    validated: list[str] = []
    seen: set[str] = set()
    for value in cast(tuple[object, ...], values):
        if type(value) is not str or not value.strip():
            raise GameLifecycleError("Catalog rule current model evidence must contain IDs.")
        stripped = value.strip()
        if stripped in seen:
            raise GameLifecycleError("Catalog rule current model evidence must not duplicate IDs.")
        seen.add(stripped)
        validated.append(stripped)
    if not validated:
        raise GameLifecycleError("Catalog rule current model evidence must not be empty.")
    return tuple(sorted(validated))


def _validate_non_empty_text(field_name: str, value: object) -> str:
    if type(field_name) is not str or not field_name:
        raise GameLifecycleError("Catalog rule text validation requires a field name.")
    if type(value) is not str:
        raise GameLifecycleError(f"Catalog rule {field_name} must be a string.")
    stripped = value.strip()
    if not stripped:
        raise GameLifecycleError(f"Catalog rule {field_name} must not be empty.")
    return stripped


def _validate_keyword_tokens(
    field_name: str, values: object, *, name_keywords: tuple[str, ...] = ()
) -> tuple[str, ...]:
    if type(field_name) is not str or not field_name:
        raise GameLifecycleError("Catalog rule keyword validation requires a field name.")
    if type(values) is not tuple:
        raise GameLifecycleError(f"Catalog rule {field_name} must be a tuple.")
    validated: list[str] = []
    seen: set[tuple[bool, str]] = set()
    for value in cast(tuple[object, ...], values):
        if type(value) is not str or not value.strip():
            raise GameLifecycleError(f"Catalog rule {field_name} must contain keyword strings.")
        native = value.strip().upper()
        token = (
            native in name_keywords,
            native if native in name_keywords else _catalog_keyword_token(value),
        )
        if token in seen:
            raise GameLifecycleError(f"Catalog rule {field_name} must not duplicate keywords.")
        seen.add(token)
        validated.append(value.strip().upper())
    return tuple(validated)


def _validate_healing_amount(value: object) -> int:
    if type(value) is not int or value < 1 or value > 6:
        raise GameLifecycleError("Catalog restore lost wounds D6 result must be between 1 and 6.")
    return value


def _current_model_instance_ids_for_unit(
    *,
    state: GameState,
    unit: UnitInstance,
) -> tuple[str, ...]:
    _validate_game_state(state)
    _validate_unit(unit)
    if state.battlefield_state is None:
        raise GameLifecycleError("Catalog advance eligibility requires battlefield_state.")
    try:
        placement = state.battlefield_state.unit_placement_by_id(unit.unit_instance_id)
    except PlacementError as exc:
        raise GameLifecycleError("Catalog advance eligibility unit is not placed.") from exc
    return tuple(
        sorted(model_placement.model_instance_id for model_placement in placement.model_placements)
    )


def _has_advance_eligibility_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    *,
    ability: str,
) -> bool:
    requested_ability = _validate_identifier("ability", ability)
    return any(
        _record_can_grant_advance_eligibility(record, ability=requested_ability)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _has_fall_back_eligibility_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    *,
    ability: str,
) -> bool:
    requested_ability = _validate_identifier("ability", ability)
    return any(
        _record_can_grant_fall_back_eligibility(record, ability=requested_ability)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _has_catalog_weapon_keyword_grant_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        _record_can_grant_catalog_weapon_keyword(record)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _has_catalog_named_weapon_ability_choice_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        _record_can_select_catalog_named_weapon_ability(record)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _has_catalog_post_shoot_hit_target_status_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        _record_can_select_catalog_post_shoot_hit_target_status(record)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _has_catalog_unit_move_completed_mortal_wounds_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        _record_can_select_catalog_unit_move_completed_mortal_wounds_target(record)
        for index in ability_indexes_by_player_id.values()
        for record in index.all_records()
    )


def _record_can_grant_catalog_weapon_keyword(record: AbilityCatalogRecord) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog weapon keyword grants require ability records.")
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    rule_ir = _rule_ir_from_record(record)
    if not rule_ir.is_supported:
        return False
    return any(
        _clause_targets_weapon_keyword_grant_unit(clause)
        and any(_weapon_keyword_grant_consumer_ids_for_effect(effect) for effect in clause.effects)
        for clause in rule_ir.clauses
    )


def _record_can_select_catalog_named_weapon_ability(record: AbilityCatalogRecord) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog named weapon ability choices require ability records.")
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    return any(
        _clause_is_named_weapon_ability_choice(clause) for clause in _clauses_from_record(record)
    )


def _record_can_select_catalog_post_shoot_hit_target_status(
    record: AbilityCatalogRecord,
) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog post-shoot status choices require ability records.")
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    return any(
        _clause_is_supported_post_shoot_hit_target_status_denial(clause)
        for clause in _clauses_from_record(record)
    )


def _record_can_select_catalog_unit_move_completed_mortal_wounds_target(
    record: AbilityCatalogRecord,
) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError(
            "Catalog move-completed mortal wounds choices require ability records."
        )
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    return any(
        _clause_is_supported_unit_move_completed_mortal_wounds(clause)
        for clause in _clauses_from_record(record)
    )


def _record_can_grant_advance_eligibility(
    record: AbilityCatalogRecord,
    *,
    ability: str,
) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog advance eligibility requires ability records.")
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    return any(
        _clause_grants_advance_eligibility(clause, ability=ability)
        for clause in _clauses_from_record(record)
    )


def _record_can_grant_fall_back_eligibility(
    record: AbilityCatalogRecord,
    *,
    ability: str,
) -> bool:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog Fall Back eligibility requires ability records.")
    if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
        return False
    return any(
        _clause_grants_fall_back_eligibility(clause, ability=ability)
        for clause in _clauses_from_record(record)
    )


def _army_for_player(armies: tuple[ArmyDefinition, ...], *, player_id: str) -> ArmyDefinition:
    requested_player_id = _validate_identifier("player_id", player_id)
    for army in armies:
        if army.player_id == requested_player_id:
            return army
    raise GameLifecycleError("Catalog advance eligibility player army is unknown.")


def _unit_in_army_by_id(army: ArmyDefinition, *, unit_instance_id: str) -> UnitInstance:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for unit in army.units:
        if unit.unit_instance_id == requested_unit_id:
            return unit
    raise GameLifecycleError("Catalog advance eligibility unit is unknown.")


def _validate_ability_index_mapping(
    value: object,
) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(value, Mapping):
        raise GameLifecycleError("Catalog advance eligibility requires ability indexes.")
    mapping = cast(Mapping[object, object], value)
    validated: dict[str, AbilityCatalogIndex] = {}
    for player_id, index in mapping.items():
        validated[_validate_identifier("player_id", player_id)] = _validate_ability_index(index)
    return MappingProxyType(validated)


def _validate_armies(value: object) -> tuple[ArmyDefinition, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Catalog advance eligibility requires army tuple.")
    armies: list[ArmyDefinition] = []
    seen: set[str] = set()
    for army in cast(tuple[object, ...], value):
        if type(army) is not ArmyDefinition:
            raise GameLifecycleError("Catalog advance eligibility requires ArmyDefinition values.")
        if army.player_id in seen:
            raise GameLifecycleError("Catalog advance eligibility duplicate player army.")
        seen.add(army.player_id)
        armies.append(army)
    return tuple(sorted(armies, key=lambda army: army.player_id))


CATALOG_UNIT_MOVE_COMPLETED_RUNTIME_PRIVATE_API = (
    _available_catalog_unit_move_completed_mortal_wounds_groups,
    _has_catalog_unit_move_completed_mortal_wounds_records,
    _optional_payload_object,
    _optional_payload_positive_int,
    _optional_payload_string_tuple,
    _payload_int,
    _payload_object,
    _payload_string,
    _resolved_unit_move_completed_mortal_wounds_group_keys,
    _selected_unit_move_completed_mortal_wounds_targets,
    _unit_move_completed_decisions,
    _unit_move_completed_mortal_wounds_decline_option_id,
    _unit_move_completed_mortal_wounds_decline_payload,
    _unit_move_completed_mortal_wounds_effect_payload,
    _unit_move_completed_mortal_wounds_group_key,
    _unit_move_completed_mortal_wounds_selected_payload,
    _unit_move_completed_mortal_wounds_target_is_eligible,
    _unit_move_completed_mortal_wounds_target_option_label,
    _unit_move_completed_mortal_wounds_target_option_payload,
    _unit_move_completed_mortal_wounds_target_request_payload,
    _validate_ability_index_mapping,
    _validate_armies,
)  # Package-internal API consumed by the extracted move-completed runtime.
