from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine import (
    catalog_conditional_charge_runtime as _conditional_charge,
)
from warhammer40k_core.engine import (
    generic_detachment_rule_effects,
    generic_rule_lifecycle_hooks,
    generic_target_restriction_effects,
)
from warhammer40k_core.engine import generic_rule_advance_move_lifecycle_hooks as amh
from warhammer40k_core.engine import (
    start_battle_hooks as _sbh,
)
from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilityHandlerBinding,
    AbilityHandlerRegistry,
)
from warhammer40k_core.engine.advance_eligibility_hooks import (
    AdvanceEligibilityHookBinding,
    AdvanceEligibilityHookRegistry,
)
from warhammer40k_core.engine.advance_hooks import AdvanceMoveHookBinding, AdvanceMoveHookRegistry
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierBinding,
    EnhancementAllocatedDamageModifier,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    AttackSequenceCompletedHookBinding,
    AttackSequenceCompletedHookRegistry,
)
from warhammer40k_core.engine.battle_formation_hooks import (
    BattleFormationHookBinding,
    BattleFormationHookRegistry,
)
from warhammer40k_core.engine.battle_round_hooks import (
    BattleRoundStartHookBinding,
    BattleRoundStartHookRegistry,
)
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockHookBinding,
    BattleShockHookRegistry,
)
from warhammer40k_core.engine.catalog_command_point_runtime import CatalogCommandPointRuntime
from warhammer40k_core.engine.catalog_datasheet_rule_runtime import CatalogDatasheetRuleRuntime
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_advance_eligibility_hook_bindings,
    catalog_fall_back_eligibility_hook_bindings,
    catalog_post_shoot_hit_target_status_hook_bindings,
    catalog_weapon_profile_modifier_bindings,
)
from warhammer40k_core.engine.catalog_selected_to_fight_risk_runtime import (
    CatalogSelectedToFightRiskRuntime,
)
from warhammer40k_core.engine.charge_declaration_hooks import (
    ChargeDeclarationHookBinding,
    ChargeDeclarationHookRegistry,
)
from warhammer40k_core.engine.command_leadership import CommandLeadership
from warhammer40k_core.engine.command_phase_start_hooks import (
    CommandPhaseStartHookBinding,
    CommandPhaseStartHookRegistry,
)
from warhammer40k_core.engine.damaged_effects import CatalogDamagedEffectRuntime
from warhammer40k_core.engine.enhancement_dice_overrides import EnhancementDiceOverrideBinding
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectRegistry,
)
from warhammer40k_core.engine.faction_content import bundle_catalog_indexes as _catalog_indexes
from warhammer40k_core.engine.faction_content import (
    bundle_execution_records as _bundle_execution_records,
)
from warhammer40k_core.engine.faction_content import bundle_payloads as _bundle_payloads
from warhammer40k_core.engine.faction_content import bundle_validation as _bundle_validation
from warhammer40k_core.engine.faction_content import catalog_generic_hooks, catalog_runtime_hooks
from warhammer40k_core.engine.faction_content import unit_move_completed as _unit_move_completed
from warhammer40k_core.engine.faction_content.ability_record_merge import (
    merge_ability_records_with_contribution_overrides,
)
from warhammer40k_core.engine.faction_content.activation import RuntimeContentActivation
from warhammer40k_core.engine.faction_content.contribution_combination import (
    combine_runtime_content_contributions as combine_runtime_content_contributions,
)
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventHandlerRegistry,
    RuntimeContentEventIndex,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.faction_content.hooks import (
    EMPTY_HOOK_BINDINGS_BY_EVENT,
    AnyHookBinding,
    AnyHookBindingInput,
    RuntimeHookBindings,
    RuntimeHookBindingsByEvent,
    hook_bindings_by_event_from_registry_owner,
    hook_bindings_by_event_from_sources,
    hook_bindings_for_event,
    validate_any_hook_bindings,
)
from warhammer40k_core.engine.faction_content.registry_merging import (
    merged_ability_registry as _merged_ability_registry,
)
from warhammer40k_core.engine.faction_content.registry_merging import (
    merged_rule_registry as _merged_rule_registry,
)
from warhammer40k_core.engine.faction_content.registry_merging import (
    merged_stratagem_registry as _merged_stratagem_registry,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerRegistry,
)
from warhammer40k_core.engine.faction_content.stratagem_record_merge import (
    merge_stratagem_records_with_contribution_overrides,
)
from warhammer40k_core.engine.faction_rule_execution import (
    FactionRuleExecutionRegistry,
    FactionRuleIrResolver,
    FactionRuleNamedHandler,
    faction_rule_ir_runtime,
)
from warhammer40k_core.engine.fall_back_hooks import (
    FallBackEligibilityHookBinding,
    FallBackEligibilityHookRegistry,
)
from warhammer40k_core.engine.fight_activation_abilities import (
    FightActivationAbilityHookBinding,
    FightActivationAbilityHookRegistry,
)
from warhammer40k_core.engine.fight_phase_end_hooks import (
    FightPhaseEndHookBinding,
    FightPhaseEndHookRegistry,
)
from warhammer40k_core.engine.fight_phase_start_hooks import (
    FightPhaseStartHookBinding,
    FightPhaseStartHookRegistry,
)
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedGrantBinding,
    FightUnitSelectedGrantRegistry,
    FightUnitSelectedHookBinding,
    FightUnitSelectedHookRegistry,
)
from warhammer40k_core.engine.generic_enhancement_effects import (
    generic_enhancement_aura_weapon_profile_modifier_bindings,
    generic_enhancement_deadly_demise_unit_destroyed_hook_bindings,
    generic_enhancement_effect_bindings,
)
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent
from warhammer40k_core.engine.model_ability_grants import ModelAbilityGrantBinding
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookBinding,
    MortalWoundFeelNoPainContinuationHookRegistry,
)
from warhammer40k_core.engine.move_completion_rule_hooks import MoveCompletionRuleRegistry
from warhammer40k_core.engine.movement_end_surge_hooks import (
    MovementEndSurgeHookBinding,
    MovementEndSurgeHookRegistry,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.post_roll_weapon_profile_modifiers import (
    PostRollWeaponProfileModifierBinding,
)
from warhammer40k_core.engine.reserve_arrival_hooks import (
    ReserveArrivalDistanceHookBinding,
    ReserveArrivalDistanceHookRegistry,
    ReserveArrivalRestrictionHookRegistry,
)
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionRegistry,
    RuleRuntimeBinding,
)
from warhammer40k_core.engine.runtime_modifiers import (
    AdvanceRollModifierBinding,
    AttackRerollPermissionBinding,
    ChargeRollModifierBinding,
    HitRollModifierBinding,
    MovementBudgetModifierBinding,
    ObjectiveControlModifierBinding,
    RuntimeModifierRegistry,
    SaveOptionModifierBinding,
    UnitCharacteristicModifierBinding,
    WeaponProfileModifierBinding,
    WoundRollModifierBinding,
)
from warhammer40k_core.engine.shooting_end_surge_hooks import (
    ShootingEndSurgeHookBinding,
    ShootingEndSurgeHookRegistry,
)
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartHookRegistry,
)
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedGrantBinding,
    ShootingUnitSelectedGrantRegistry,
    ShootingUnitSelectedHookBinding,
    ShootingUnitSelectedHookRegistry,
)
from warhammer40k_core.engine.sticky_objective_control import (
    PhaseEndObjectiveControlHookBinding,
    PhaseEndObjectiveControlHookRegistry,
)
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    StratagemCostChoiceHookBinding,
    StratagemCostChoiceHookRegistry,
)
from warhammer40k_core.engine.stratagem_cost_modifiers import (
    StratagemCostModifierBinding,
    StratagemCostModifierRegistry,
)
from warhammer40k_core.engine.stratagems import StratagemCatalogIndex, StratagemCatalogRecord
from warhammer40k_core.engine.target_restriction_hooks import (
    ChargeTargetRestrictionHookBinding,
    ChargeTargetRestrictionHookRegistry,
    ShootingTargetRestrictionHookBinding,
    ShootingTargetRestrictionHookRegistry,
)
from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding, TurnEndHookRegistry
from warhammer40k_core.engine.unit_destroyed_hooks import (
    UnitDestroyedHookBinding,
    UnitDestroyedHookRegistry,
)
from warhammer40k_core.engine.unit_move_completed_hooks import (
    UnitMoveCompletedBattleShockHookRegistry,
    UnitMoveCompletedMortalWoundHookBinding,
    UnitMoveCompletedMortalWoundHookRegistry,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    december_command_grants_2026 as command_grants,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import faction_execution_2026_27

COMMAND_POLICY = CommandLeadership(
    strategic_commander=command_grants.STRATEGIC_COMMANDER,
    tactical_leader=command_grants.TACTICAL_LEADER,
    tactical_source_rule_id=command_grants.TACTICAL_SOURCE_RULE_ID,
)

DEFAULT_RUNTIME_CONTENT_CONTRIBUTION_ID = "runtime-content:module-default"
EMPTY_NAMED_HANDLERS: Mapping[str, FactionRuleNamedHandler] = MappingProxyType({})
_BundleSummaryPayload = _bundle_payloads.RuntimeContentBundleSummaryPayload
_bundle_summary_payload = _bundle_payloads.runtime_content_bundle_summary_payload
_Phase17FExecutionRecord = faction_execution_2026_27.Phase17FExecutionRecord
_xrecords = faction_execution_2026_27.execution_records
_summary_hash = _bundle_validation.summary_hash
_validate_contribution_tuple = _bundle_validation.validate_contribution_tuple
_validate_identifier = _bundle_validation.validate_identifier
_validate_identifier_tuple = _bundle_validation.validate_identifier_tuple
_validate_index_mapping = _bundle_validation.validate_index_mapping
_validate_runtime_contributions = _bundle_validation.validate_runtime_content_contributions
_selected_faction_execution_records = _bundle_execution_records.selected_faction_execution_records
_merge_records = _bundle_validation.merge_records
_contribution_values = _bundle_validation.contribution_values


@dataclass(frozen=True, slots=True, init=False)
class RuntimeContentContribution:
    contribution_id: str = DEFAULT_RUNTIME_CONTENT_CONTRIBUTION_ID
    ability_records: tuple[AbilityCatalogRecord, ...] = ()
    stratagem_records: tuple[StratagemCatalogRecord, ...] = ()
    ability_handler_bindings: tuple[AbilityHandlerBinding, ...] = ()
    stratagem_handler_bindings: tuple[StratagemHandlerBinding, ...] = ()
    rule_runtime_bindings: tuple[RuleRuntimeBinding, ...] = ()
    event_subscriptions: tuple[RuntimeContentEventSubscription, ...] = ()
    event_handler_bindings: tuple[RuntimeContentEventHandlerBinding, ...] = ()
    hook_bindings: tuple[AnyHookBinding, ...] = ()
    enhancement_dice_override_bindings: tuple[EnhancementDiceOverrideBinding, ...] = ()
    enhancement_effect_bindings: tuple[EnhancementEffectBinding, ...] = ()
    enhancement_allocated_damage_modifiers: tuple[EnhancementAllocatedDamageModifier, ...] = ()
    allocated_attack_damage_modifier_bindings: tuple[AllocatedAttackDamageModifierBinding, ...] = ()
    stratagem_cost_modifier_bindings: tuple[StratagemCostModifierBinding, ...] = ()
    unit_characteristic_modifier_bindings: tuple[UnitCharacteristicModifierBinding, ...] = ()
    hit_roll_modifier_bindings: tuple[HitRollModifierBinding, ...] = ()
    model_ability_grant_bindings: tuple[ModelAbilityGrantBinding, ...] = ()
    wound_roll_modifier_bindings: tuple[WoundRollModifierBinding, ...] = ()
    save_option_modifier_bindings: tuple[SaveOptionModifierBinding, ...] = ()
    movement_budget_modifier_bindings: tuple[MovementBudgetModifierBinding, ...] = ()
    objective_control_modifier_bindings: tuple[ObjectiveControlModifierBinding, ...] = ()
    advance_roll_modifier_bindings: tuple[AdvanceRollModifierBinding, ...] = ()
    charge_roll_modifier_bindings: tuple[ChargeRollModifierBinding, ...] = ()
    weapon_profile_modifier_bindings: tuple[WeaponProfileModifierBinding, ...] = ()
    attack_reroll_permission_bindings: tuple[AttackRerollPermissionBinding, ...] = ()
    post_roll_weapon_profile_modifier_bindings: tuple[
        PostRollWeaponProfileModifierBinding,
        ...,
    ] = ()
    faction_named_handlers: Mapping[str, FactionRuleNamedHandler] = EMPTY_NAMED_HANDLERS

    def __init__(
        self,
        contribution_id: str = DEFAULT_RUNTIME_CONTENT_CONTRIBUTION_ID,
        *,
        ability_records: tuple[AbilityCatalogRecord, ...] = (),
        stratagem_records: tuple[StratagemCatalogRecord, ...] = (),
        ability_handler_bindings: tuple[AbilityHandlerBinding, ...] = (),
        stratagem_handler_bindings: tuple[StratagemHandlerBinding, ...] = (),
        rule_runtime_bindings: tuple[RuleRuntimeBinding, ...] = (),
        event_subscriptions: tuple[RuntimeContentEventSubscription, ...] = (),
        event_handler_bindings: tuple[RuntimeContentEventHandlerBinding, ...] = (),
        hook_bindings: tuple[AnyHookBindingInput, ...] = (),
        battle_formation_hook_bindings: tuple[BattleFormationHookBinding, ...] = (),
        battle_round_start_hook_bindings: tuple[BattleRoundStartHookBinding, ...] = (),
        turn_end_hook_bindings: tuple[TurnEndHookBinding, ...] = (),
        command_phase_start_hook_bindings: tuple[CommandPhaseStartHookBinding, ...] = (),
        fight_phase_start_hook_bindings: tuple[FightPhaseStartHookBinding, ...] = (),
        fight_phase_end_hook_bindings: tuple[FightPhaseEndHookBinding, ...] = (),
        shooting_phase_start_hook_bindings: tuple[ShootingPhaseStartHookBinding, ...] = (),
        unit_destroyed_hook_bindings: tuple[UnitDestroyedHookBinding, ...] = (),
        battle_shock_hook_bindings: tuple[BattleShockHookBinding, ...] = (),
        advance_eligibility_hook_bindings: tuple[AdvanceEligibilityHookBinding, ...] = (),
        advance_move_hook_bindings: tuple[AdvanceMoveHookBinding, ...] = (),
        fall_back_hook_bindings: tuple[FallBackEligibilityHookBinding, ...] = (),
        movement_end_surge_hook_bindings: tuple[MovementEndSurgeHookBinding, ...] = (),
        reserve_arrival_distance_hook_bindings: tuple[ReserveArrivalDistanceHookBinding, ...] = (),
        unit_move_completed_mortal_wound_hook_bindings: tuple[
            UnitMoveCompletedMortalWoundHookBinding,
            ...,
        ] = (),
        mortal_wound_feel_no_pain_hook_bindings: tuple[
            MortalWoundFeelNoPainContinuationHookBinding,
            ...,
        ] = (),
        charge_declaration_hook_bindings: tuple[ChargeDeclarationHookBinding, ...] = (),
        shooting_target_restriction_hook_bindings: tuple[
            ShootingTargetRestrictionHookBinding,
            ...,
        ] = (),
        charge_target_restriction_hook_bindings: tuple[
            ChargeTargetRestrictionHookBinding,
            ...,
        ] = (),
        shooting_unit_selected_hook_bindings: tuple[ShootingUnitSelectedHookBinding, ...] = (),
        shooting_unit_selected_grant_hook_bindings: tuple[
            ShootingUnitSelectedGrantBinding,
            ...,
        ] = (),
        attack_sequence_completed_hook_bindings: tuple[
            AttackSequenceCompletedHookBinding,
            ...,
        ] = (),
        shooting_end_surge_hook_bindings: tuple[ShootingEndSurgeHookBinding, ...] = (),
        fight_activation_ability_hook_bindings: tuple[
            FightActivationAbilityHookBinding,
            ...,
        ] = (),
        fight_unit_selected_hook_bindings: tuple[FightUnitSelectedHookBinding, ...] = (),
        fight_unit_selected_grant_hook_bindings: tuple[FightUnitSelectedGrantBinding, ...] = (),
        phase_end_objective_control_hook_bindings: tuple[
            PhaseEndObjectiveControlHookBinding,
            ...,
        ] = (),
        stratagem_cost_choice_hook_bindings: tuple[StratagemCostChoiceHookBinding, ...] = (),
        enhancement_dice_override_bindings: tuple[EnhancementDiceOverrideBinding, ...] = (),
        enhancement_effect_bindings: tuple[EnhancementEffectBinding, ...] = (),
        enhancement_allocated_damage_modifiers: tuple[EnhancementAllocatedDamageModifier, ...] = (),
        allocated_attack_damage_modifier_bindings: tuple[
            AllocatedAttackDamageModifierBinding, ...
        ] = (),
        stratagem_cost_modifier_bindings: tuple[StratagemCostModifierBinding, ...] = (),
        unit_characteristic_modifier_bindings: tuple[UnitCharacteristicModifierBinding, ...] = (),
        hit_roll_modifier_bindings: tuple[HitRollModifierBinding, ...] = (),
        model_ability_grant_bindings: tuple[ModelAbilityGrantBinding, ...] = (),
        wound_roll_modifier_bindings: tuple[WoundRollModifierBinding, ...] = (),
        save_option_modifier_bindings: tuple[SaveOptionModifierBinding, ...] = (),
        movement_budget_modifier_bindings: tuple[MovementBudgetModifierBinding, ...] = (),
        objective_control_modifier_bindings: tuple[ObjectiveControlModifierBinding, ...] = (),
        advance_roll_modifier_bindings: tuple[AdvanceRollModifierBinding, ...] = (),
        charge_roll_modifier_bindings: tuple[ChargeRollModifierBinding, ...] = (),
        weapon_profile_modifier_bindings: tuple[WeaponProfileModifierBinding, ...] = (),
        attack_reroll_permission_bindings: tuple[AttackRerollPermissionBinding, ...] = (),
        post_roll_weapon_profile_modifier_bindings: tuple[
            PostRollWeaponProfileModifierBinding,
            ...,
        ] = (),
        faction_named_handlers: Mapping[str, FactionRuleNamedHandler] = EMPTY_NAMED_HANDLERS,
    ) -> None:
        object.__setattr__(
            self,
            "contribution_id",
            _validate_identifier("contribution_id", contribution_id),
        )
        object.__setattr__(
            self,
            "ability_records",
            _validate_contribution_tuple("ability_records", ability_records, AbilityCatalogRecord),
        )
        object.__setattr__(
            self,
            "stratagem_records",
            _validate_contribution_tuple(
                "stratagem_records",
                stratagem_records,
                StratagemCatalogRecord,
            ),
        )
        object.__setattr__(
            self,
            "ability_handler_bindings",
            _validate_contribution_tuple(
                "ability_handler_bindings",
                ability_handler_bindings,
                AbilityHandlerBinding,
            ),
        )
        object.__setattr__(
            self,
            "stratagem_handler_bindings",
            _validate_contribution_tuple(
                "stratagem_handler_bindings",
                stratagem_handler_bindings,
                StratagemHandlerBinding,
            ),
        )
        object.__setattr__(
            self,
            "rule_runtime_bindings",
            _validate_contribution_tuple(
                "rule_runtime_bindings",
                rule_runtime_bindings,
                RuleRuntimeBinding,
            ),
        )
        object.__setattr__(
            self,
            "event_subscriptions",
            _validate_contribution_tuple(
                "event_subscriptions",
                event_subscriptions,
                RuntimeContentEventSubscription,
            ),
        )
        object.__setattr__(
            self,
            "event_handler_bindings",
            _validate_contribution_tuple(
                "event_handler_bindings",
                event_handler_bindings,
                RuntimeContentEventHandlerBinding,
            ),
        )
        validated_hook_bindings = validate_any_hook_bindings(hook_bindings)
        legacy_hook_bindings: tuple[AnyHookBindingInput, ...] = (
            *_validate_contribution_tuple(
                "battle_formation_hook_bindings",
                battle_formation_hook_bindings,
                BattleFormationHookBinding,
            ),
            *_validate_contribution_tuple(
                "battle_round_start_hook_bindings",
                battle_round_start_hook_bindings,
                BattleRoundStartHookBinding,
            ),
            *_validate_contribution_tuple(
                "turn_end_hook_bindings",
                turn_end_hook_bindings,
                TurnEndHookBinding,
            ),
            *_validate_contribution_tuple(
                "command_phase_start_hook_bindings",
                command_phase_start_hook_bindings,
                CommandPhaseStartHookBinding,
            ),
            *_validate_contribution_tuple(
                "fight_phase_start_hook_bindings",
                fight_phase_start_hook_bindings,
                FightPhaseStartHookBinding,
            ),
            *_validate_contribution_tuple(
                "fight_phase_end_hook_bindings",
                fight_phase_end_hook_bindings,
                FightPhaseEndHookBinding,
            ),
            *_validate_contribution_tuple(
                "shooting_phase_start_hook_bindings",
                shooting_phase_start_hook_bindings,
                ShootingPhaseStartHookBinding,
            ),
            *_validate_contribution_tuple(
                "unit_destroyed_hook_bindings",
                unit_destroyed_hook_bindings,
                UnitDestroyedHookBinding,
            ),
            *_validate_contribution_tuple(
                "battle_shock_hook_bindings",
                battle_shock_hook_bindings,
                BattleShockHookBinding,
            ),
            *_validate_contribution_tuple(
                "advance_eligibility_hook_bindings",
                advance_eligibility_hook_bindings,
                AdvanceEligibilityHookBinding,
            ),
            *_validate_contribution_tuple(
                "advance_move_hook_bindings",
                advance_move_hook_bindings,
                AdvanceMoveHookBinding,
            ),
            *_validate_contribution_tuple(
                "fall_back_hook_bindings",
                fall_back_hook_bindings,
                FallBackEligibilityHookBinding,
            ),
            *_validate_contribution_tuple(
                "movement_end_surge_hook_bindings",
                movement_end_surge_hook_bindings,
                MovementEndSurgeHookBinding,
            ),
            *_validate_contribution_tuple(
                "reserve_arrival_distance_hook_bindings",
                reserve_arrival_distance_hook_bindings,
                ReserveArrivalDistanceHookBinding,
            ),
            *_validate_contribution_tuple(
                "unit_move_completed_mortal_wound_hook_bindings",
                unit_move_completed_mortal_wound_hook_bindings,
                UnitMoveCompletedMortalWoundHookBinding,
            ),
            *_validate_contribution_tuple(
                "mortal_wound_feel_no_pain_hook_bindings",
                mortal_wound_feel_no_pain_hook_bindings,
                MortalWoundFeelNoPainContinuationHookBinding,
            ),
            *_validate_contribution_tuple(
                "charge_declaration_hook_bindings",
                charge_declaration_hook_bindings,
                ChargeDeclarationHookBinding,
            ),
            *_validate_contribution_tuple(
                "shooting_target_restriction_hook_bindings",
                shooting_target_restriction_hook_bindings,
                ShootingTargetRestrictionHookBinding,
            ),
            *_validate_contribution_tuple(
                "charge_target_restriction_hook_bindings",
                charge_target_restriction_hook_bindings,
                ChargeTargetRestrictionHookBinding,
            ),
            *_validate_contribution_tuple(
                "shooting_unit_selected_hook_bindings",
                shooting_unit_selected_hook_bindings,
                ShootingUnitSelectedHookBinding,
            ),
            *_validate_contribution_tuple(
                "shooting_unit_selected_grant_hook_bindings",
                shooting_unit_selected_grant_hook_bindings,
                ShootingUnitSelectedGrantBinding,
            ),
            *_validate_contribution_tuple(
                "attack_sequence_completed_hook_bindings",
                attack_sequence_completed_hook_bindings,
                AttackSequenceCompletedHookBinding,
            ),
            *_validate_contribution_tuple(
                "shooting_end_surge_hook_bindings",
                shooting_end_surge_hook_bindings,
                ShootingEndSurgeHookBinding,
            ),
            *_validate_contribution_tuple(
                "fight_activation_ability_hook_bindings",
                fight_activation_ability_hook_bindings,
                FightActivationAbilityHookBinding,
            ),
            *_validate_contribution_tuple(
                "fight_unit_selected_hook_bindings",
                fight_unit_selected_hook_bindings,
                FightUnitSelectedHookBinding,
            ),
            *_validate_contribution_tuple(
                "fight_unit_selected_grant_hook_bindings",
                fight_unit_selected_grant_hook_bindings,
                FightUnitSelectedGrantBinding,
            ),
            *_validate_contribution_tuple(
                "phase_end_objective_control_hook_bindings",
                phase_end_objective_control_hook_bindings,
                PhaseEndObjectiveControlHookBinding,
            ),
            *_validate_contribution_tuple(
                "stratagem_cost_choice_hook_bindings",
                stratagem_cost_choice_hook_bindings,
                StratagemCostChoiceHookBinding,
            ),
        )
        object.__setattr__(
            self,
            "hook_bindings",
            validate_any_hook_bindings((*validated_hook_bindings, *legacy_hook_bindings)),
        )
        object.__setattr__(
            self,
            "enhancement_dice_override_bindings",
            _validate_contribution_tuple(
                "enhancement_dice_override_bindings",
                enhancement_dice_override_bindings,
                EnhancementDiceOverrideBinding,
            ),
        )
        object.__setattr__(
            self,
            "enhancement_effect_bindings",
            _validate_contribution_tuple(
                "enhancement_effect_bindings",
                enhancement_effect_bindings,
                EnhancementEffectBinding,
            ),
        )
        object.__setattr__(
            self,
            "stratagem_cost_modifier_bindings",
            _validate_contribution_tuple(
                "stratagem_cost_modifier_bindings",
                stratagem_cost_modifier_bindings,
                StratagemCostModifierBinding,
            ),
        )
        modifier_binding_fields: tuple[tuple[str, object, type[object]], ...] = (
            (
                "enhancement_allocated_damage_modifiers",
                enhancement_allocated_damage_modifiers,
                EnhancementAllocatedDamageModifier,
            ),
            (
                "allocated_attack_damage_modifier_bindings",
                allocated_attack_damage_modifier_bindings,
                AllocatedAttackDamageModifierBinding,
            ),
            (
                "unit_characteristic_modifier_bindings",
                unit_characteristic_modifier_bindings,
                UnitCharacteristicModifierBinding,
            ),
            ("hit_roll_modifier_bindings", hit_roll_modifier_bindings, HitRollModifierBinding),
            (
                "model_ability_grant_bindings",
                model_ability_grant_bindings,
                ModelAbilityGrantBinding,
            ),
            (
                "wound_roll_modifier_bindings",
                wound_roll_modifier_bindings,
                WoundRollModifierBinding,
            ),
            (
                "save_option_modifier_bindings",
                save_option_modifier_bindings,
                SaveOptionModifierBinding,
            ),
            (
                "movement_budget_modifier_bindings",
                movement_budget_modifier_bindings,
                MovementBudgetModifierBinding,
            ),
            (
                "objective_control_modifier_bindings",
                objective_control_modifier_bindings,
                ObjectiveControlModifierBinding,
            ),
            (
                "advance_roll_modifier_bindings",
                advance_roll_modifier_bindings,
                AdvanceRollModifierBinding,
            ),
            (
                "charge_roll_modifier_bindings",
                charge_roll_modifier_bindings,
                ChargeRollModifierBinding,
            ),
            (
                "weapon_profile_modifier_bindings",
                weapon_profile_modifier_bindings,
                WeaponProfileModifierBinding,
            ),
            (
                "attack_reroll_permission_bindings",
                attack_reroll_permission_bindings,
                AttackRerollPermissionBinding,
            ),
            (
                "post_roll_weapon_profile_modifier_bindings",
                post_roll_weapon_profile_modifier_bindings,
                PostRollWeaponProfileModifierBinding,
            ),
        )
        for field_name, field_value, binding_type in modifier_binding_fields:
            object.__setattr__(
                self,
                field_name,
                _validate_contribution_tuple(field_name, field_value, binding_type),
            )
        object.__setattr__(
            self,
            "faction_named_handlers",
            _bundle_validation.validate_named_handlers(faction_named_handlers),
        )

    @property
    def battle_formation_hook_bindings(self) -> tuple[BattleFormationHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.BATTLE_FORMATION,
            BattleFormationHookBinding,
        )

    @property
    def battle_round_start_hook_bindings(self) -> tuple[BattleRoundStartHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.BATTLE_ROUND_START,
            BattleRoundStartHookBinding,
        )

    @property
    def turn_end_hook_bindings(self) -> tuple[TurnEndHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.TURN_END,
            TurnEndHookBinding,
        )

    @property
    def command_phase_start_hook_bindings(self) -> tuple[CommandPhaseStartHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.COMMAND_PHASE_START,
            CommandPhaseStartHookBinding,
        )

    @property
    def fight_phase_start_hook_bindings(self) -> tuple[FightPhaseStartHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FIGHT_PHASE_START,
            FightPhaseStartHookBinding,
        )

    @property
    def fight_phase_end_hook_bindings(self) -> tuple[FightPhaseEndHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FIGHT_PHASE_END,
            FightPhaseEndHookBinding,
        )

    @property
    def shooting_phase_start_hook_bindings(self) -> tuple[ShootingPhaseStartHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.SHOOTING_PHASE_START,
            ShootingPhaseStartHookBinding,
        )

    @property
    def unit_destroyed_hook_bindings(self) -> tuple[UnitDestroyedHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.UNIT_DESTROYED,
            UnitDestroyedHookBinding,
        )

    @property
    def battle_shock_hook_bindings(self) -> tuple[BattleShockHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.BATTLE_SHOCK,
            BattleShockHookBinding,
        )

    @property
    def advance_eligibility_hook_bindings(self) -> tuple[AdvanceEligibilityHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.ADVANCE_ELIGIBILITY,
            AdvanceEligibilityHookBinding,
        )

    @property
    def advance_move_hook_bindings(self) -> tuple[AdvanceMoveHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.ADVANCE_MOVE,
            AdvanceMoveHookBinding,
        )

    @property
    def fall_back_hook_bindings(self) -> tuple[FallBackEligibilityHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FALL_BACK_ELIGIBILITY,
            FallBackEligibilityHookBinding,
        )

    @property
    def movement_end_surge_hook_bindings(self) -> tuple[MovementEndSurgeHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.MOVEMENT_END_SURGE,
            MovementEndSurgeHookBinding,
        )

    @property
    def reserve_arrival_distance_hook_bindings(
        self,
    ) -> tuple[ReserveArrivalDistanceHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.RESERVE_ARRIVAL_DISTANCE,
            ReserveArrivalDistanceHookBinding,
        )

    @property
    def unit_move_completed_mortal_wound_hook_bindings(
        self,
    ) -> tuple[UnitMoveCompletedMortalWoundHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.UNIT_MOVE_COMPLETED_MORTAL_WOUND,
            UnitMoveCompletedMortalWoundHookBinding,
        )

    @property
    def mortal_wound_feel_no_pain_hook_bindings(
        self,
    ) -> tuple[MortalWoundFeelNoPainContinuationHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.MORTAL_WOUND_FEEL_NO_PAIN_CONTINUATION,
            MortalWoundFeelNoPainContinuationHookBinding,
        )

    @property
    def charge_declaration_hook_bindings(self) -> tuple[ChargeDeclarationHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.CHARGE_DECLARATION,
            ChargeDeclarationHookBinding,
        )

    @property
    def shooting_target_restriction_hook_bindings(
        self,
    ) -> tuple[ShootingTargetRestrictionHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.SHOOTING_TARGET_RESTRICTION,
            ShootingTargetRestrictionHookBinding,
        )

    @property
    def charge_target_restriction_hook_bindings(
        self,
    ) -> tuple[ChargeTargetRestrictionHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.CHARGE_TARGET_RESTRICTION,
            ChargeTargetRestrictionHookBinding,
        )

    @property
    def shooting_unit_selected_hook_bindings(self) -> tuple[ShootingUnitSelectedHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.SHOOTING_UNIT_SELECTED,
            ShootingUnitSelectedHookBinding,
        )

    @property
    def shooting_unit_selected_grant_hook_bindings(
        self,
    ) -> tuple[ShootingUnitSelectedGrantBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.SHOOTING_UNIT_SELECTED_GRANT,
            ShootingUnitSelectedGrantBinding,
        )

    @property
    def attack_sequence_completed_hook_bindings(
        self,
    ) -> tuple[AttackSequenceCompletedHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.ATTACK_SEQUENCE_COMPLETED,
            AttackSequenceCompletedHookBinding,
        )

    @property
    def shooting_end_surge_hook_bindings(self) -> tuple[ShootingEndSurgeHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.SHOOTING_END_SURGE,
            ShootingEndSurgeHookBinding,
        )

    @property
    def fight_activation_ability_hook_bindings(
        self,
    ) -> tuple[FightActivationAbilityHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FIGHT_ACTIVATION_ABILITY,
            FightActivationAbilityHookBinding,
        )

    @property
    def fight_unit_selected_hook_bindings(self) -> tuple[FightUnitSelectedHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FIGHT_UNIT_SELECTED,
            FightUnitSelectedHookBinding,
        )

    @property
    def fight_unit_selected_grant_hook_bindings(
        self,
    ) -> tuple[FightUnitSelectedGrantBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.FIGHT_UNIT_SELECTED_GRANT,
            FightUnitSelectedGrantBinding,
        )

    @property
    def phase_end_objective_control_hook_bindings(
        self,
    ) -> tuple[PhaseEndObjectiveControlHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.PHASE_END_OBJECTIVE_CONTROL,
            PhaseEndObjectiveControlHookBinding,
        )

    @property
    def stratagem_cost_choice_hook_bindings(self) -> tuple[StratagemCostChoiceHookBinding, ...]:
        return hook_bindings_for_event(
            self.hook_bindings,
            LifecycleHookEvent.STRATAGEM_COST_CHOICE,
            StratagemCostChoiceHookBinding,
        )

    def with_contribution_id(self, contribution_id: str) -> RuntimeContentContribution:
        return replace(self, contribution_id=contribution_id)


@dataclass(frozen=True, slots=True)
class RuntimeContentBundle:
    activation: RuntimeContentActivation
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex]
    stratagem_indexes_by_player_id: Mapping[str, StratagemCatalogIndex]
    ability_handler_registry: AbilityHandlerRegistry
    stratagem_handler_registry: StratagemHandlerRegistry
    rule_execution_registry: RuleExecutionRegistry
    faction_rule_execution_registry: FactionRuleExecutionRegistry
    event_index: RuntimeContentEventIndex
    battle_formation_hook_registry: BattleFormationHookRegistry
    start_battle_hook_registry: _sbh.StartBattleHookRegistry
    battle_round_start_hook_registry: BattleRoundStartHookRegistry
    turn_end_hook_registry: TurnEndHookRegistry
    command_phase_start_hook_registry: CommandPhaseStartHookRegistry
    fight_phase_start_hook_registry: FightPhaseStartHookRegistry
    fight_phase_end_hook_registry: FightPhaseEndHookRegistry
    shooting_phase_start_hook_registry: ShootingPhaseStartHookRegistry
    unit_destroyed_hook_registry: UnitDestroyedHookRegistry
    battle_shock_hook_registry: BattleShockHookRegistry
    advance_eligibility_hook_registry: AdvanceEligibilityHookRegistry
    advance_move_hook_registry: AdvanceMoveHookRegistry
    fall_back_hook_registry: FallBackEligibilityHookRegistry
    movement_end_surge_hook_registry: MovementEndSurgeHookRegistry
    reserve_arrival_distance_hook_registry: ReserveArrivalDistanceHookRegistry
    reserve_arrival_restriction_hook_registry: ReserveArrivalRestrictionHookRegistry
    unit_move_completed_mortal_wound_hook_registry: UnitMoveCompletedMortalWoundHookRegistry
    unit_move_completed_battle_shock_hook_registry: UnitMoveCompletedBattleShockHookRegistry
    move_completion_rule_registry: MoveCompletionRuleRegistry
    mortal_wound_feel_no_pain_hook_registry: MortalWoundFeelNoPainContinuationHookRegistry
    charge_declaration_hook_registry: ChargeDeclarationHookRegistry
    shooting_target_restriction_hook_registry: ShootingTargetRestrictionHookRegistry
    charge_target_restriction_hook_registry: ChargeTargetRestrictionHookRegistry
    shooting_unit_selected_hook_registry: ShootingUnitSelectedHookRegistry
    shooting_unit_selected_grant_hook_registry: ShootingUnitSelectedGrantRegistry
    attack_sequence_completed_hook_registry: AttackSequenceCompletedHookRegistry
    shooting_end_surge_hook_registry: ShootingEndSurgeHookRegistry
    enhancement_effect_registry: EnhancementEffectRegistry
    fight_activation_ability_hook_registry: FightActivationAbilityHookRegistry
    fight_unit_selected_hook_registry: FightUnitSelectedHookRegistry
    fight_unit_selected_grant_hook_registry: FightUnitSelectedGrantRegistry
    phase_end_objective_control_hook_registry: PhaseEndObjectiveControlHookRegistry
    stratagem_cost_choice_hook_registry: StratagemCostChoiceHookRegistry
    stratagem_cost_modifier_registry: StratagemCostModifierRegistry
    runtime_modifier_registry: RuntimeModifierRegistry
    contribution_ids: tuple[str, ...] = ()
    enhancement_dice_override_bindings: tuple[EnhancementDiceOverrideBinding, ...] = ()
    hook_bindings_by_event: RuntimeHookBindingsByEvent = EMPTY_HOOK_BINDINGS_BY_EVENT
    native_catalog_consumer_ids: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if type(self.native_catalog_consumer_ids) is not frozenset:
            raise GameLifecycleError("Native catalog consumer IDs must be a frozenset.")
        if type(self.activation) is not RuntimeContentActivation:
            raise GameLifecycleError("RuntimeContentBundle requires RuntimeContentActivation.")
        object.__setattr__(
            self,
            "ability_indexes_by_player_id",
            _validate_index_mapping(
                "ability_indexes_by_player_id",
                self.ability_indexes_by_player_id,
                AbilityCatalogIndex,
            ),
        )
        object.__setattr__(
            self,
            "stratagem_indexes_by_player_id",
            _validate_index_mapping(
                "stratagem_indexes_by_player_id",
                self.stratagem_indexes_by_player_id,
                StratagemCatalogIndex,
            ),
        )
        if type(self.ability_handler_registry) is not AbilityHandlerRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires AbilityHandlerRegistry.")
        if type(self.stratagem_handler_registry) is not StratagemHandlerRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires StratagemHandlerRegistry.")
        if type(self.rule_execution_registry) is not RuleExecutionRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires RuleExecutionRegistry.")
        if type(self.faction_rule_execution_registry) is not FactionRuleExecutionRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires FactionRuleExecutionRegistry.")
        if type(self.event_index) is not RuntimeContentEventIndex:
            raise GameLifecycleError("RuntimeContentBundle requires RuntimeContentEventIndex.")
        if type(self.battle_formation_hook_registry) is not BattleFormationHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires BattleFormationHookRegistry.")
        if type(self.start_battle_hook_registry) is not _sbh.StartBattleHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires StartBattleHookRegistry.")
        if type(self.battle_round_start_hook_registry) is not BattleRoundStartHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires BattleRoundStartHookRegistry.")
        if type(self.turn_end_hook_registry) is not TurnEndHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires TurnEndHookRegistry.")
        if type(self.command_phase_start_hook_registry) is not CommandPhaseStartHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires CommandPhaseStartHookRegistry.")
        if type(self.fight_phase_start_hook_registry) is not FightPhaseStartHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires FightPhaseStartHookRegistry.")
        if type(self.fight_phase_end_hook_registry) is not FightPhaseEndHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires FightPhaseEndHookRegistry.")
        if type(self.shooting_phase_start_hook_registry) is not ShootingPhaseStartHookRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires ShootingPhaseStartHookRegistry."
            )
        if type(self.unit_destroyed_hook_registry) is not UnitDestroyedHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires UnitDestroyedHookRegistry.")
        if type(self.battle_shock_hook_registry) is not BattleShockHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires BattleShockHookRegistry.")
        if type(self.advance_eligibility_hook_registry) is not AdvanceEligibilityHookRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires AdvanceEligibilityHookRegistry."
            )
        if type(self.advance_move_hook_registry) is not AdvanceMoveHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires AdvanceMoveHookRegistry.")
        if type(self.fall_back_hook_registry) is not FallBackEligibilityHookRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires FallBackEligibilityHookRegistry."
            )
        if type(self.movement_end_surge_hook_registry) is not MovementEndSurgeHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires MovementEndSurgeHookRegistry.")
        if type(self.move_completion_rule_registry) is not MoveCompletionRuleRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires MoveCompletionRuleRegistry.")
        _bundle_validation.validate_reserve_arrival_hook_registries(
            self.reserve_arrival_distance_hook_registry,
            self.reserve_arrival_restriction_hook_registry,
        )
        if (
            type(self.unit_move_completed_mortal_wound_hook_registry)
            is not UnitMoveCompletedMortalWoundHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires UnitMoveCompletedMortalWoundHookRegistry."
            )
        if (
            type(self.unit_move_completed_battle_shock_hook_registry)
            is not UnitMoveCompletedBattleShockHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires UnitMoveCompletedBattleShockHookRegistry."
            )
        if (
            type(self.mortal_wound_feel_no_pain_hook_registry)
            is not MortalWoundFeelNoPainContinuationHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires MortalWoundFeelNoPainContinuationHookRegistry."
            )
        if type(self.charge_declaration_hook_registry) is not ChargeDeclarationHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires ChargeDeclarationHookRegistry.")
        if (
            type(self.shooting_target_restriction_hook_registry)
            is not ShootingTargetRestrictionHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires ShootingTargetRestrictionHookRegistry."
            )
        if (
            type(self.charge_target_restriction_hook_registry)
            is not ChargeTargetRestrictionHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires ChargeTargetRestrictionHookRegistry."
            )
        if type(self.shooting_unit_selected_hook_registry) is not ShootingUnitSelectedHookRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires ShootingUnitSelectedHookRegistry."
            )
        if (
            type(self.shooting_unit_selected_grant_hook_registry)
            is not ShootingUnitSelectedGrantRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires ShootingUnitSelectedGrantRegistry."
            )
        if (
            type(self.attack_sequence_completed_hook_registry)
            is not AttackSequenceCompletedHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires AttackSequenceCompletedHookRegistry."
            )
        if type(self.shooting_end_surge_hook_registry) is not ShootingEndSurgeHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires ShootingEndSurgeHookRegistry.")
        if type(self.enhancement_effect_registry) is not EnhancementEffectRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires EnhancementEffectRegistry.")
        if (
            type(self.fight_activation_ability_hook_registry)
            is not FightActivationAbilityHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires FightActivationAbilityHookRegistry."
            )
        if type(self.fight_unit_selected_hook_registry) is not FightUnitSelectedHookRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires FightUnitSelectedHookRegistry.")
        if type(self.fight_unit_selected_grant_hook_registry) is not FightUnitSelectedGrantRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires FightUnitSelectedGrantRegistry."
            )
        if (
            type(self.phase_end_objective_control_hook_registry)
            is not PhaseEndObjectiveControlHookRegistry
        ):
            raise GameLifecycleError(
                "RuntimeContentBundle requires PhaseEndObjectiveControlHookRegistry."
            )
        if type(self.stratagem_cost_choice_hook_registry) is not StratagemCostChoiceHookRegistry:
            raise GameLifecycleError(
                "RuntimeContentBundle requires StratagemCostChoiceHookRegistry."
            )
        if type(self.stratagem_cost_modifier_registry) is not StratagemCostModifierRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires StratagemCostModifierRegistry.")
        if type(self.runtime_modifier_registry) is not RuntimeModifierRegistry:
            raise GameLifecycleError("RuntimeContentBundle requires RuntimeModifierRegistry.")
        object.__setattr__(
            self,
            "contribution_ids",
            _validate_identifier_tuple("contribution_ids", self.contribution_ids),
        )
        object.__setattr__(
            self,
            "hook_bindings_by_event",
            hook_bindings_by_event_from_registry_owner(
                owner=self,
                extra_bindings_by_event=self.hook_bindings_by_event,
            ),
        )

    def hook_bindings_for_event(self, lifecycle_event: LifecycleHookEvent) -> RuntimeHookBindings:
        if type(lifecycle_event) is not LifecycleHookEvent:
            raise GameLifecycleError("RuntimeContentBundle lifecycle event is invalid.")
        return self.hook_bindings_by_event.get(lifecycle_event, ())

    @classmethod
    def from_contributions(
        cls,
        *,
        activation: RuntimeContentActivation,
        armies: tuple[ArmyDefinition, ...],
        catalog: ArmyCatalog,
        model_geometries: tuple[ModelGeometryCatalogRecord, ...] = (),
        contributions: tuple[RuntimeContentContribution, ...],
        base_ability_records: tuple[AbilityCatalogRecord, ...] = (),
        base_stratagem_records: tuple[StratagemCatalogRecord, ...] = (),
        base_ability_handler_registry: AbilityHandlerRegistry | None = None,
        base_stratagem_handler_registry: StratagemHandlerRegistry | None = None,
        base_rule_execution_registry: RuleExecutionRegistry | None = None,
        faction_execution_records: tuple[_Phase17FExecutionRecord, ...] | None = None,
        include_unselected_faction_execution_records: bool = False,
        faction_rule_ir_resolver: FactionRuleIrResolver | None = None,
    ) -> RuntimeContentBundle:
        if type(activation) is not RuntimeContentActivation:
            raise GameLifecycleError("Runtime content bundle requires activation.")
        if type(include_unselected_faction_execution_records) is not bool:
            raise GameLifecycleError("Runtime content faction execution scope flag is invalid.")
        validated_armies = _bundle_validation.validate_armies(armies)
        if type(catalog) is not ArmyCatalog:
            raise GameLifecycleError("Runtime content bundle requires ArmyCatalog.")
        validated_contributions = _validate_contributions(contributions)
        vc = validated_contributions
        contribution_ability_records = _contribution_values(
            validated_contributions,
            lambda contribution: contribution.ability_records,
        )
        ability_records = merge_ability_records_with_contribution_overrides(
            base_ability_records,
            contribution_ability_records,
        )
        contribution_stratagem_records = _contribution_values(
            validated_contributions,
            lambda contribution: contribution.stratagem_records,
        )
        stratagem_records = merge_stratagem_records_with_contribution_overrides(
            base_stratagem_records,
            contribution_stratagem_records,
        )
        ability_registry = _merged_ability_registry(
            base_ability_handler_registry,
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.ability_handler_bindings,
            ),
        )
        stratagem_registry = _merged_stratagem_registry(
            base_stratagem_handler_registry,
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.stratagem_handler_bindings,
            ),
        )
        rule_registry = _merged_rule_registry(
            base_rule_execution_registry,
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.rule_runtime_bindings,
            ),
        )
        named_handlers = _bundle_validation.merge_named_handlers(
            tuple(contribution.faction_named_handlers for contribution in validated_contributions)
        )
        available_records = faction_execution_records
        if available_records is None:
            available_records = (
                _xrecords()
                if include_unselected_faction_execution_records
                or activation.selected_execution_record_ids
                else ()
            )
        records = (
            available_records
            if include_unselected_faction_execution_records
            else _selected_faction_execution_records(
                available_records, activation.selected_execution_record_ids
            )
        )
        rule_ir_resolver, generic_ir_executor = faction_rule_ir_runtime(faction_rule_ir_resolver)
        faction_registry = FactionRuleExecutionRegistry.from_records(
            records,
            named_handlers=named_handlers,
            generic_ir_executor=generic_ir_executor,
            rule_ir_resolver=rule_ir_resolver,
        )
        contribution_ids = _validate_identifier_tuple(
            "contribution_ids",
            tuple(contribution.contribution_id for contribution in validated_contributions),
        )
        ability_indexes_by_player_id = _catalog_indexes.ability_indexes_by_player_id(
            armies=validated_armies,
            catalog=catalog,
            records=ability_records,
        )
        stratagem_records = (
            _conditional_charge.stratagem_records_with_source_backed_phase_use_exceptions(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                stratagem_records=stratagem_records,
            )
        )
        catalog_cp = CatalogCommandPointRuntime(ability_indexes_by_player_id, validated_armies)
        catalog_rules = CatalogDatasheetRuleRuntime(ability_indexes_by_player_id, validated_armies)
        catalog_selected_fight_risk = CatalogSelectedToFightRiskRuntime(
            ability_indexes_by_player_id,
            validated_armies,
        )
        event_handler_registry = RuntimeContentEventHandlerRegistry.from_bindings(
            (
                *catalog_cp.event_handler_bindings(),
                *catalog_rules.event_handler_bindings(),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.event_handler_bindings,
                ),
            )
        )
        event_index = RuntimeContentEventIndex.from_subscriptions(
            (
                *catalog_cp.event_subscriptions(),
                *catalog_rules.event_subscriptions(),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.event_subscriptions,
                ),
            ),
            handler_registry=event_handler_registry,
        )
        battle_formation_hook_registry = BattleFormationHookRegistry.from_bindings(
            (
                *generic_detachment_rule_effects.battle_formation_hook_bindings(
                    activation,
                    records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *generic_rule_lifecycle_hooks.battle_formation_hook_bindings(
                    activation=activation,
                    execution_records=records,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda c: c.battle_formation_hook_bindings,
                ),
            )
        )
        start_battle_hook_registry = _sbh.StartBattleHookRegistry.from_bindings(
            (
                *catalog_runtime_hooks.start_battle_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *(
                    cast(_sbh.StartBattleHookBinding, binding.binding)
                    for contribution in validated_contributions
                    for binding in contribution.hook_bindings
                    if binding.lifecycle_event is LifecycleHookEvent.START_BATTLE
                ),
            )
        )
        battle_round_start_hook_registry = BattleRoundStartHookRegistry.from_bindings(
            (
                *COMMAND_POLICY.round_bindings(validated_armies),
                *catalog_runtime_hooks.battle_round_start_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.battle_round_start_hook_bindings,
                ),
            )
        )
        from warhammer40k_core.engine.faction_content.phase_end_hook_registries import (
            phase_end_registry,
        )

        turn_end_hook_registry = phase_end_registry(
            activation=activation,
            records=records,
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            validated_armies=validated_armies,
            validated_contributions=validated_contributions,
            event_index=event_index,
        )
        from warhammer40k_core.engine.faction_content.timing_hook_registries import (
            phase_start_registries,
        )

        phase_starts = phase_start_registries(
            activation=activation,
            records=records,
            event_index=event_index,
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            validated_armies=validated_armies,
            validated_contributions=validated_contributions,
        )
        command_phase_start_hook_registry = phase_starts.command
        fight_phase_start_hook_registry = phase_starts.fight
        shooting_phase_start_hook_registry = phase_starts.shooting
        fight_phase_end_hook_registry = FightPhaseEndHookRegistry.from_bindings(
            catalog_runtime_hooks.fight_end_hooks(ability_indexes_by_player_id, validated_armies)
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.fight_phase_end_hook_bindings,
            )
        )
        from warhammer40k_core.engine.fight_phase_end_sequencing import fight_end_boundary_binding

        turn_end_hook_registry = TurnEndHookRegistry.from_bindings(
            (
                *turn_end_hook_registry.bindings,
                fight_end_boundary_binding(fight_phase_end_hook_registry),
            )
        )
        unit_destroyed_hook_registry = UnitDestroyedHookRegistry.from_bindings(
            (
                *catalog_cp.unit_destroyed_hook_bindings(),
                *catalog_runtime_hooks.unit_destroyed_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *generic_rule_lifecycle_hooks.unit_destroyed_hook_bindings(
                    activation=activation,
                    execution_records=records,
                ),
                *generic_enhancement_deadly_demise_unit_destroyed_hook_bindings(
                    activation=activation,
                    execution_records=records,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.unit_destroyed_hook_bindings,
                ),
            ),
            active_stratagem_ids=activation.selected_stratagem_ids,
        )
        advance_eligibility_hook_registry = AdvanceEligibilityHookRegistry.from_bindings(
            (
                *catalog_advance_eligibility_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *generic_rule_lifecycle_hooks.advance_eligibility_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(vc, lambda c: c.advance_eligibility_hook_bindings),
            )
        )
        advance_move_hook_registry = AdvanceMoveHookRegistry.from_bindings(
            catalog_rules.advance_move_hook_bindings()
            + catalog_generic_hooks.advance(ability_indexes_by_player_id, validated_armies)
            + amh.advance_move_hook_bindings(
                activation=activation,
                execution_records=records,
                rule_ir_resolver=rule_ir_resolver,
            )
            + _contribution_values(vc, lambda c: c.advance_move_hook_bindings)
        )
        fall_back_hook_registry = FallBackEligibilityHookRegistry.from_bindings(
            (
                *catalog_fall_back_eligibility_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *generic_rule_lifecycle_hooks.fall_back_eligibility_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.fall_back_hook_bindings,
                ),
            )
        )
        movement_end_surge_hook_registry = MovementEndSurgeHookRegistry.from_bindings(
            (
                *catalog_runtime_hooks.movement_end_surge_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *generic_rule_lifecycle_hooks.movement_end_surge_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.movement_end_surge_hook_bindings,
                ),
            )
        )
        reserve_arrival_distance_hook_registry = ReserveArrivalDistanceHookRegistry.from_bindings(
            (
                *generic_rule_lifecycle_hooks.reserve_arrival_distance_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.reserve_arrival_distance_hook_bindings,
                ),
            )
        )
        reserve_arrival_restriction_hook_registry = (
            catalog_runtime_hooks.reserve_arrival_restriction_hook_registry(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                armies=validated_armies,
            )
        )
        unit_move_completed_mortal_wound_hook_registry = (
            _unit_move_completed.unit_move_completed_mortal_wound_hook_registry(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                armies=validated_armies,
                contributions=validated_contributions,
            )
        )
        unit_move_completed_battle_shock_hook_registry = (
            _unit_move_completed.catalog_unit_move_completed_battle_shock_hook_registry(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                armies=validated_armies,
            )
        )
        mortal_wound_feel_no_pain_hook_registry = (
            MortalWoundFeelNoPainContinuationHookRegistry.from_bindings(
                (
                    *catalog_generic_hooks.mortal_wound_feel_no_pain(ability_indexes_by_player_id),
                    *generic_rule_lifecycle_hooks.mortal_wound_feel_no_pain_hook_bindings(
                        activation=activation,
                        execution_records=records,
                        rule_ir_resolver=rule_ir_resolver,
                    ),
                    *_contribution_values(
                        validated_contributions,
                        lambda contribution: contribution.mortal_wound_feel_no_pain_hook_bindings,
                    ),
                )
            )
        )
        charge_declaration_hook_registry = ChargeDeclarationHookRegistry.from_bindings(
            (
                *_conditional_charge.catalog_conditional_charge_declaration_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *_contribution_values(vc, lambda c: c.charge_declaration_hook_bindings),
            )
        )
        shooting_target_restriction_hook_registry = (
            ShootingTargetRestrictionHookRegistry.from_bindings(
                (
                    *generic_target_restriction_effects.shooting_target_restriction_hook_bindings(),
                    *catalog_rules.shooting_target_restriction_bindings(),
                    *generic_rule_lifecycle_hooks.shooting_target_restriction_hook_bindings(
                        activation=activation,
                        execution_records=records,
                        rule_ir_resolver=rule_ir_resolver,
                    ),
                    *_contribution_values(
                        validated_contributions,
                        lambda contribution: contribution.shooting_target_restriction_hook_bindings,
                    ),
                )
            )
        )
        charge_target_restriction_hook_registry = ChargeTargetRestrictionHookRegistry.from_bindings(
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.charge_target_restriction_hook_bindings,
            )
        )
        from warhammer40k_core.engine.catalog_shooting_casualty_surge import (
            shooting_casualty_surge_bindings,
        )

        shooting_end_surge_hook_registry = ShootingEndSurgeHookRegistry.from_bindings(
            (
                *shooting_casualty_surge_bindings(ability_indexes_by_player_id),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.shooting_end_surge_hook_bindings,
                ),
            )
        )
        shooting_unit_selected_hook_registry = ShootingUnitSelectedHookRegistry.from_bindings(
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.shooting_unit_selected_hook_bindings,
            )
        )
        shooting_unit_selected_grant_hook_registry = (
            ShootingUnitSelectedGrantRegistry.from_bindings(
                (
                    *generic_rule_lifecycle_hooks.shooting_unit_selected_grant_hook_bindings(
                        activation=activation,
                        execution_records=records,
                        rule_ir_resolver=rule_ir_resolver,
                    ),
                    *_contribution_values(
                        validated_contributions,
                        lambda contribution: (
                            contribution.shooting_unit_selected_grant_hook_bindings
                        ),
                    ),
                )
            )
        )
        attack_sequence_completed_hook_registry = AttackSequenceCompletedHookRegistry.from_bindings(
            (
                *generic_rule_lifecycle_hooks.attack_sequence_completed_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *catalog_post_shoot_hit_target_status_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *catalog_runtime_hooks.attack_sequence_completed_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                    army_catalog=catalog,
                    model_geometries=model_geometries,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.attack_sequence_completed_hook_bindings,
                ),
            ),
            destruction_hooks=unit_destroyed_hook_registry,
        )
        enhancement_effect_registry = EnhancementEffectRegistry.from_bindings(
            (
                *generic_rule_lifecycle_hooks.enhancement_effect_bindings(
                    activation=activation,
                    execution_records=records,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.enhancement_effect_bindings,
                ),
                *generic_enhancement_effect_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
            )
        )
        fight_activation_ability_hook_registry = FightActivationAbilityHookRegistry.from_bindings(
            (
                *generic_rule_lifecycle_hooks.fight_activation_ability_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *catalog_rules.fight_activation_ability_hook_bindings(),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.fight_activation_ability_hook_bindings,
                ),
            )
        )
        fight_unit_selected_hook_registry = FightUnitSelectedHookRegistry.from_bindings(
            _contribution_values(
                validated_contributions,
                lambda contribution: contribution.fight_unit_selected_hook_bindings,
            )
        )
        fight_unit_selected_grant_hook_registry = FightUnitSelectedGrantRegistry.from_bindings(
            (
                *generic_rule_lifecycle_hooks.fight_unit_selected_grant_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *catalog_rules.fight_unit_selected_grant_bindings(),
                *catalog_selected_fight_risk.fight_unit_selected_grant_bindings(),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.fight_unit_selected_grant_hook_bindings,
                ),
            )
        )
        phase_end_objective_control_hook_registry = (
            PhaseEndObjectiveControlHookRegistry.from_bindings(
                (
                    *catalog_runtime_hooks.phase_end_objective_control_hook_bindings(
                        ability_indexes_by_player_id=ability_indexes_by_player_id,
                        armies=validated_armies,
                    ),
                    *generic_rule_lifecycle_hooks.phase_end_objective_control_hook_bindings(
                        activation=activation,
                        execution_records=records,
                        rule_ir_resolver=rule_ir_resolver,
                    ),
                    *_contribution_values(
                        validated_contributions,
                        lambda contribution: contribution.phase_end_objective_control_hook_bindings,
                    ),
                )
            )
        )
        stratagem_cost_choice_hook_registry = StratagemCostChoiceHookRegistry.from_bindings(
            (
                *catalog_cp.stratagem_cost_choice_hook_bindings(),
                *generic_rule_lifecycle_hooks.stratagem_cost_choice_hook_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.stratagem_cost_choice_hook_bindings,
                ),
            )
        )
        stratagem_cost_modifier_registry = StratagemCostModifierRegistry.from_bindings(
            (
                *COMMAND_POLICY.cost_bindings(validated_armies),
                *catalog_cp.stratagem_cost_modifier_bindings(),
                *generic_rule_lifecycle_hooks.stratagem_cost_modifier_bindings(
                    activation=activation,
                    execution_records=records,
                    rule_ir_resolver=rule_ir_resolver,
                ),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.stratagem_cost_modifier_bindings,
                ),
            )
        )
        unit_destroyed_hook_registry = replace(
            unit_destroyed_hook_registry, stratagem_cost_modifiers=stratagem_cost_modifier_registry
        )
        damaged_runtime = CatalogDamagedEffectRuntime(armies=validated_armies)
        reaction_hooks = tuple(
            hook
            for hook in shooting_unit_selected_hook_registry.bindings
            if hook.applies_out_of_phase
        )
        # A rule can modify both tests. Carry only explicit Leadership providers
        # from the same combined source binding as its Battle-shock modifier.
        test_hooks = _contribution_values(
            validated_contributions,
            lambda contribution: contribution.battle_shock_hook_bindings,
        )
        runtime_modifier_registry = RuntimeModifierRegistry.from_bindings(
            leadership_roll_hooks=tuple(
                hook for hook in test_hooks if hook.leadership_roll_handler is not None
            ),
            reaction_shooter_hooks=(
                ShootingUnitSelectedHookRegistry.from_bindings(reaction_hooks)
                if reaction_hooks
                else None
            ),
            modifier_permission_indexes=tuple(sorted(ability_indexes_by_player_id.items())),
            unit_characteristic_modifier_bindings=catalog_rules.unit_characteristic_modifier_bindings()
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.unit_characteristic_modifier_bindings,
            ),
            hit_roll_modifier_bindings=catalog_rules.hit_roll_modifier_bindings()
            + catalog_generic_hooks.hit_roll_modifiers(ability_indexes_by_player_id)
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.hit_roll_modifier_bindings,
            )
            + damaged_runtime.hit_roll_bindings(),
            model_ability_grant_bindings=catalog_rules.model_ability_grant_bindings()
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.model_ability_grant_bindings,
            ),
            wound_roll_modifier_bindings=catalog_rules.wound_roll_modifier_bindings()
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.wound_roll_modifier_bindings,
            ),
            allocated_attack_damage_modifier_bindings=(
                *catalog_rules.allocated_attack_damage_modifier_bindings(),
                *_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.allocated_attack_damage_modifier_bindings,
                ),
                *(
                    binding
                    for contribution in validated_contributions
                    for modifier in contribution.enhancement_allocated_damage_modifiers
                    for binding in modifier.bindings_for_activation(activation)
                ),
            ),
            save_option_modifier_bindings=(
                catalog_rules.save_option_modifier_bindings()
                + generic_rule_lifecycle_hooks.save_option_modifier_bindings(
                    activation=activation,
                    execution_records=records,
                )
                + _contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.save_option_modifier_bindings,
                )
            ),
            movement_budget_modifier_bindings=catalog_rules.movement_budget_modifier_bindings()
            + _contribution_values(
                validated_contributions,
                lambda contribution: contribution.movement_budget_modifier_bindings,
            ),
            objective_control_modifier_bindings=(
                generic_rule_lifecycle_hooks.objective_control_modifier_bindings(
                    activation=activation,
                    execution_records=records,
                )
                + _contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.objective_control_modifier_bindings,
                )
                + damaged_runtime.objective_control_bindings()
            ),
            advance_roll_modifier_bindings=_contribution_values(
                validated_contributions,
                lambda contribution: contribution.advance_roll_modifier_bindings,
            ),
            charge_roll_modifier_bindings=_contribution_values(
                validated_contributions,
                lambda contribution: contribution.charge_roll_modifier_bindings,
            ),
            weapon_profile_modifier_bindings=catalog_rules.weapon_profile_modifier_bindings()
            + tuple(
                binding
                for binding in _contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.weapon_profile_modifier_bindings,
                )
                if binding.required_detachment_id is None
                or any(
                    detachment.detachment_id == binding.required_detachment_id
                    and binding.source_id in detachment.rule_source_ids
                    for detachment in catalog.detachments
                )
            )
            + generic_rule_lifecycle_hooks.weapon_profile_modifier_bindings(
                activation=activation,
                execution_records=records,
                rule_ir_resolver=rule_ir_resolver,
            )
            + generic_enhancement_aura_weapon_profile_modifier_bindings(
                activation=activation,
                execution_records=records,
                rule_ir_resolver=rule_ir_resolver,
            )
            + damaged_runtime.weapon_profile_bindings()
            + catalog_weapon_profile_modifier_bindings(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                armies=validated_armies,
            )
            + catalog_generic_hooks.weapon_modifiers(
                ability_indexes_by_player_id, validated_armies
            ),
            post_roll_weapon_profile_modifier_bindings=_contribution_values(
                validated_contributions,
                lambda contribution: contribution.post_roll_weapon_profile_modifier_bindings,
            ),
            attack_reroll_permission_bindings=(
                catalog_rules.attack_reroll_permission_bindings(
                    shooting_target_restriction_hooks=shooting_target_restriction_hook_registry,
                    army_catalog=catalog,
                )
                + _contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.attack_reroll_permission_bindings,
                )
            ),
            failed_save_damage_replacement_bindings=(
                catalog_rules.failed_save_damage_replacement_bindings()
            ),
        )
        from warhammer40k_core.engine.stratagem_boundary_registries import (
            with_command_start_objective_stratagems,
            with_fight_start_stratagems,
            with_stratagem_boundary_rules,
        )

        stratagem_indexes = _catalog_indexes.stratagem_indexes_by_player_id(
            armies=validated_armies,
            catalog=catalog,
            records=stratagem_records,
        )
        from warhammer40k_core.engine.generic_effect_history import HistoricalEffectSources

        battle_shock_hook_registry = BattleShockHookRegistry.from_bindings(
            (
                *catalog_runtime_hooks.battle_shock_hook_bindings(
                    ability_indexes_by_player_id=ability_indexes_by_player_id,
                    armies=validated_armies,
                ),
                *test_hooks,
            ),
            historical_effect_sources=HistoricalEffectSources(
                ability_indexes_by_player_id=ability_indexes_by_player_id,
                stratagem_indexes_by_player_id=stratagem_indexes,
                faction_rule_execution_registry=faction_registry,
                activation=activation,
            ),
        )
        command_phase_start_hook_registry = with_command_start_objective_stratagems(
            command_phase_start_hook_registry,
            stratagems=stratagem_indexes,
            costs=stratagem_cost_modifier_registry,
        )
        fight_phase_start_hook_registry = with_fight_start_stratagems(
            fight_phase_start_hook_registry,
            stratagems=stratagem_indexes,
            costs=stratagem_cost_modifier_registry,
        )
        turn_end_hook_registry, shooting_phase_start_hook_registry = with_stratagem_boundary_rules(
            turn_end_hook_registry,
            shooting_phase_start_hook_registry,
            abilities=ability_indexes_by_player_id,
            stratagems=stratagem_indexes,
            costs=stratagem_cost_modifier_registry,
            shooting_target_restriction_hooks=shooting_target_restriction_hook_registry,
        )
        return cls(
            activation=activation,
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            stratagem_indexes_by_player_id=stratagem_indexes,
            ability_handler_registry=ability_registry,
            stratagem_handler_registry=stratagem_registry,
            rule_execution_registry=rule_registry,
            faction_rule_execution_registry=faction_registry,
            event_index=event_index,
            battle_formation_hook_registry=battle_formation_hook_registry,
            start_battle_hook_registry=start_battle_hook_registry,
            battle_round_start_hook_registry=battle_round_start_hook_registry,
            turn_end_hook_registry=turn_end_hook_registry,
            command_phase_start_hook_registry=command_phase_start_hook_registry,
            fight_phase_start_hook_registry=fight_phase_start_hook_registry,
            fight_phase_end_hook_registry=fight_phase_end_hook_registry,
            shooting_phase_start_hook_registry=shooting_phase_start_hook_registry,
            unit_destroyed_hook_registry=unit_destroyed_hook_registry,
            battle_shock_hook_registry=battle_shock_hook_registry,
            advance_eligibility_hook_registry=advance_eligibility_hook_registry,
            advance_move_hook_registry=advance_move_hook_registry,
            fall_back_hook_registry=fall_back_hook_registry,
            movement_end_surge_hook_registry=movement_end_surge_hook_registry,
            reserve_arrival_distance_hook_registry=reserve_arrival_distance_hook_registry,
            reserve_arrival_restriction_hook_registry=reserve_arrival_restriction_hook_registry,
            unit_move_completed_mortal_wound_hook_registry=(
                unit_move_completed_mortal_wound_hook_registry
            ),
            unit_move_completed_battle_shock_hook_registry=(
                unit_move_completed_battle_shock_hook_registry
            ),
            move_completion_rule_registry=_unit_move_completed.move_completion_rule_registry(
                validated_armies
            ),
            mortal_wound_feel_no_pain_hook_registry=mortal_wound_feel_no_pain_hook_registry,
            charge_declaration_hook_registry=charge_declaration_hook_registry,
            shooting_target_restriction_hook_registry=shooting_target_restriction_hook_registry,
            charge_target_restriction_hook_registry=charge_target_restriction_hook_registry,
            shooting_unit_selected_hook_registry=shooting_unit_selected_hook_registry,
            shooting_unit_selected_grant_hook_registry=(shooting_unit_selected_grant_hook_registry),
            attack_sequence_completed_hook_registry=attack_sequence_completed_hook_registry,
            shooting_end_surge_hook_registry=shooting_end_surge_hook_registry,
            enhancement_effect_registry=enhancement_effect_registry,
            fight_activation_ability_hook_registry=fight_activation_ability_hook_registry,
            fight_unit_selected_hook_registry=fight_unit_selected_hook_registry,
            fight_unit_selected_grant_hook_registry=fight_unit_selected_grant_hook_registry,
            phase_end_objective_control_hook_registry=(phase_end_objective_control_hook_registry),
            stratagem_cost_choice_hook_registry=stratagem_cost_choice_hook_registry,
            stratagem_cost_modifier_registry=stratagem_cost_modifier_registry,
            runtime_modifier_registry=runtime_modifier_registry,
            contribution_ids=contribution_ids,
            enhancement_dice_override_bindings=_contribution_values(
                validated_contributions, lambda item: item.enhancement_dice_override_bindings
            ),
            native_catalog_consumer_ids=frozenset(
                record.record_id
                for contribution in validated_contributions
                for record in contribution.ability_records
            ).union(
                (
                    record.record_id
                    for contribution in validated_contributions
                    for record in contribution.stratagem_records
                ),
                (
                    modifier.source_id
                    for contribution in validated_contributions
                    for modifier in contribution.enhancement_allocated_damage_modifiers
                ),
            ),
            hook_bindings_by_event=hook_bindings_by_event_from_sources(
                emitted_bindings=(),
                contribution_bindings=_contribution_values(
                    validated_contributions,
                    lambda contribution: contribution.hook_bindings,
                ),
            ),
        )

    def to_summary_payload(self) -> _BundleSummaryPayload:
        return _bundle_summary_payload(self, summary_hash=_summary_hash)


def _validate_contributions(contributions: object) -> tuple[RuntimeContentContribution, ...]:
    return _validate_runtime_contributions(contributions, RuntimeContentContribution)
