# ruff: noqa: E501,F401,F403,F405,I001
# pyright: reportUnusedImport=false
from __future__ import annotations

from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
)

from warhammer40k_core.engine.attack_sequence_selection import target_has_character_for_attack_group
from warhammer40k_core.engine.phase import LifecycleStatusKind

from warhammer40k_core.engine.model_shooting_completion import before_shooting_gathering
from warhammer40k_core.engine.shooting_target_replacement import request_shooting_target_replacement
from warhammer40k_core.engine.selected_target_stratagem_reactions import (
    request_after_unit_selected_as_target_stratagem_if_available,
)

from typing import TYPE_CHECKING

from warhammer40k_core.engine.mortal_wound_stratagems import is_mortal_wound_stratagem_result

from warhammer40k_core.engine import unit_grant_preparation as preparation_flow

from warhammer40k_core.engine.phases.shooting_imports import *
from warhammer40k_core.engine.phases.shooting_model import *

# fmt: off
if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState, OneShotWeaponUseRecord, RangedAttackHistoryRecord
    from warhammer40k_core.engine.reaction_queue import ReactionQueue
    from warhammer40k_core.engine.stratagems import StratagemCatalogIndex, StratagemEligibilityContext
    from warhammer40k_core.engine.phases.shooting_model import SELECT_SHOOTING_UNIT_DECISION_TYPE, SELECT_SHOOTING_TYPE_DECISION_TYPE, SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE, COMPLETE_SHOOTING_PHASE_OPTION_ID, _COMPLETE_SHOOTING_PHASE_STATUS, _default_stratagem_index, ShootingUnitSelectionPayload, ShootingTypeSelectionPayload, ShootingPhaseStatePayload, OutOfPhaseShootingStatePayload, ShootingDeclarationProposalRequestPayload, ShootingDeclarationDecisionPayload, _AvailableWeapon, _ShootingUnitCandidateCacheKey, _ShootingModelCandidateCacheKey, _ShootingModelCandidateCache, ShootingUnitSelection, ShootingTypeSelection, ShootingPhaseState, OutOfPhaseShootingState
    from warhammer40k_core.engine.phases.shooting_reactions import _complete_out_of_phase_shooting, _request_active_shooting_phase_stratagem_if_available, _request_after_unit_selected_as_target_stratagem_if_available, _request_selected_to_shoot_stratagem_if_available, _resolve_completed_shooting_attack_sequence_continuation, _request_friendly_unit_has_shot_stratagem_if_available, _request_enemy_unit_has_shot_stratagem_if_available, _request_shooting_end_surge_if_available, _eligible_triggered_movement_units_from_shooting_grants, _shooting_end_surge_grant_distance_bonus, _shooting_end_surge_distance_roll_spec, _attack_sequence_completed_event_id, _friendly_unit_has_shot_timing_window_id, _active_shooting_phase_stratagem_timing_window_id, _selected_to_shoot_timing_window_id, _selected_as_target_timing_window_id, _enemy_unit_has_shot_timing_window_id, _target_unit_ids_for_attack_sequence, _stratagem_used_for_context, _successful_hit_target_unit_ids_for_sequence, _destroyed_target_unit_ids_for_sequence, _destroyed_enemy_unit_ids_for_sequence, _shooting_end_surge_event_already_processed
    from warhammer40k_core.engine.phases.shooting_requests import _request_shooting_type_selection, _request_shooting_declaration, request_out_of_phase_shooting_declaration, _target_candidate_payload_for_request, _embedded_weapon_ability_request_prefix, _required_weapon_ability_selections_for_target, _shooting_types_for_candidate_payload, _shooting_types_for_selected_type, _shooting_types_for_selected_type_for_rules_unit
    from warhammer40k_core.engine.phases.shooting_unit_selection import _apply_shooting_unit_selection_decision, _apply_shooting_unit_selected_effect_grants, _request_shooting_unit_selected_grant_decision_if_available, _shooting_unit_selected_grant_options, _apply_shooting_unit_selected_grant_decision, _selected_shooting_unit_grants_from_payload, _validate_selected_shooting_unit_grants, _record_shooting_unit_selected_grant_effects, _shooting_unit_selected_context, _active_shooting_unit_selection, _validate_shooting_unit_selected_grant_payload_context, _shooting_unit_selected_grant_unit_effect_target_ids, _shooting_unit_selected_grant_effect_expiration
    from warhammer40k_core.engine.phases.shooting_decisions import _apply_shooting_dice_reroll_decision, _apply_shooting_type_selection_decision, _apply_shooting_declaration_decision, _apply_out_of_phase_shooting_declaration_decision, _record_ranged_attack_history_for_declaration, _record_one_shot_weapon_uses_for_attack_pools, apply_hidden_status_loss_after_ranged_attacks, _apply_attack_sequence_decision, _apply_attack_sequence_selection_decision, _apply_attack_sequence_selection_to_sequence, _apply_attack_sequence_decision_to_sequence
    from warhammer40k_core.engine.phases.shooting_declaration_validation import _validate_declaration_submission, _validate_out_of_phase_declaration_submission, _attack_pools_for_proposal, _AttackPoolValidationResult, _attack_pools_or_validation, _validate_duplicate_weapon_ability_selection, _shooting_candidate_with_target_restrictions, _modified_shooting_weapon_profile, _runtime_modifier_registry, _out_of_phase_allowed_target_unit_ids, _out_of_phase_uses_fire_overwatch, _forced_shooting_type_for_out_of_phase, _selected_shooting_type_for_declaration, _shooting_types_for_declaration_candidate, _targeting_rule_ids_with_shooting_type, _validate_model_pistol_exclusivity, _apply_phase13d_weapon_modifiers
    from warhammer40k_core.engine.phases.shooting_targeting import _target_within_half_weapon_range, _snap_shooting_type_allowed_for_unit_target, _unit_target_within_max_range, _unit_placements_for_rules_unit_or_none, _rules_unit_remained_stationary, _heavy_hit_roll_modifier_applies, _rules_unit_set_up_this_turn, _rules_unit_within_enemy_engagement_range, _target_visible_to_friendly_unit, _declaration_source_unit
    from warhammer40k_core.engine.phases.shooting_firing_deck import _declaration_source_model_id, _validate_firing_deck_selection, _validate_firing_deck_weapon_against_catalog, _available_weapon_by_declaration_key_for_rules_unit, _available_weapon_key, _component_unit_for_available_weapon, _component_unit_for_declaration, _component_unit_by_id, _declaration_available_weapon_key, _available_weapons_for_unit, _available_weapons_for_rules_unit, _available_weapons_for_model, _available_own_weapons_for_model, _available_firing_deck_weapons, _transport_firing_deck_model, _available_weapon_to_payload
    from warhammer40k_core.engine.phases.shooting_eligibility import _legal_shooting_unit_ids, _rules_unit_has_legal_shooting_declaration, _hidden_target_model_ids, _detection_range_bonus_inches_by_target_id, _shot_source_unit_ids_for_detection_effects, _target_unit_ids_with_recent_ranged_attacks, _targeting_detection_context_fingerprint, _unit_has_legal_shooting_declaration, _legal_shooting_types_for_rules_unit, _cached_shooting_target_candidate_for_model, _shooting_unit_candidate_cache_key, _shooting_model_candidate_cache_key, _weapon_profile_cache_fingerprint, shooting_unit_can_select_to_shoot, shooting_unit_has_legal_declaration_against_targets, shooting_rules_unit_is_eligible_to_shoot, _rules_unit_state_unit_ids, _unit_can_select_to_shoot, _rules_unit_can_select_to_shoot, _advanced_unit_is_restricted_to_assault_weapons, _rules_unit_advanced_is_restricted_to_assault_weapons, _unit_advanced_this_turn, _rules_unit_advanced_this_turn, _unit_has_assault_ranged_weapon, _rules_unit_has_assault_ranged_weapon, _unit_has_indirect_ranged_weapon, _rules_unit_has_indirect_ranged_weapon, _unit_has_already_shot
    from warhammer40k_core.engine.phases.shooting_validation import _attack_sequence_for_selection_request, _invalid_if_current_option_payload_drifted, _invalid_finite_decision_status, _proposal_request_from_decision_request, _reject_invalid_declaration, _ensure_shooting_phase_state, _validate_shooting_phase_state, _battlefield_scenario, _terrain_features_for_state, _active_player_id, _active_player_placed_unit_ids, _enemy_placed_unit_ids, _unit_by_id, _model_by_id, _model_has_wargear_id, _wargear_by_id, _weapon_profile_for_wargear, _shooting_unit_options, _shooting_type_options, _shooting_phase_status_payload, _decision_payload_object, _payload_string, _payload_int, _army_catalog_for_handler, _ruleset_descriptor_for_handler, _firing_deck_value_for_unit, _firing_deck_value_for_rules_unit, _unit_has_vehicle_or_monster_keyword, _rules_unit_has_vehicle_or_monster_keyword, _rules_unit_label, _unit_has_keyword, _canonical_keyword, _validate_attack_pools, _validate_identifier, _validate_positive_int, _validate_identifier_tuple
# fmt: on

__all__ = (
    "SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE",
    "SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE",
    "ShootingPhaseHandler",
    "_request_shooting_phase_start_rule_if_available",
    "_shooting_phase_start_faction_rule_drift_reason",
    "invalid_catalog_post_shoot_decision_status",
    "invalid_shooting_phase_start_faction_rule_status",
)


@dataclass(frozen=True, slots=True)
class ShootingPhaseHandler:
    ruleset_descriptor: RulesetDescriptor | None = None
    army_catalog: ArmyCatalog | None = None
    stratagem_index: StratagemCatalogIndex = field(default_factory=_default_stratagem_index)
    shooting_unit_selected_hooks: ShootingUnitSelectedHookRegistry = field(
        default_factory=ShootingUnitSelectedHookRegistry.empty
    )
    shooting_unit_selected_grant_hooks: ShootingUnitSelectedGrantRegistry = field(
        default_factory=ShootingUnitSelectedGrantRegistry.empty
    )
    shooting_target_restriction_hooks: ShootingTargetRestrictionHookRegistry = field(
        default_factory=ShootingTargetRestrictionHookRegistry.empty
    )
    shooting_phase_start_hooks: ShootingPhaseStartHookRegistry = field(
        default_factory=ShootingPhaseStartHookRegistry.empty
    )
    shooting_end_surge_hooks: ShootingEndSurgeHookRegistry = field(
        default_factory=ShootingEndSurgeHookRegistry.empty
    )
    attack_sequence_completed_hooks: AttackSequenceCompletedHookRegistry = field(
        default_factory=AttackSequenceCompletedHookRegistry.empty
    )
    battle_shock_hooks: BattleShockHookRegistry = field(
        default_factory=BattleShockHookRegistry.empty
    )
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex] = field(
        default_factory=lambda: MappingProxyType({})
    )
    stratagem_cost_modifier_registry: StratagemCostModifierRegistry = field(
        default_factory=StratagemCostModifierRegistry.empty
    )
    runtime_modifier_registry: RuntimeModifierRegistry = field(
        default_factory=RuntimeModifierRegistry.empty
    )

    def __post_init__(self) -> None:
        if (
            self.ruleset_descriptor is not None
            and type(self.ruleset_descriptor) is not RulesetDescriptor
        ):
            raise GameLifecycleError(
                "ShootingPhaseHandler ruleset_descriptor must be a RulesetDescriptor."
            )
        if self.army_catalog is not None and type(self.army_catalog) is not ArmyCatalog:
            raise GameLifecycleError("ShootingPhaseHandler army_catalog must be an ArmyCatalog.")
        from warhammer40k_core.engine.stratagems import StratagemCatalogIndex

        if type(self.stratagem_index) is not StratagemCatalogIndex:
            raise GameLifecycleError("ShootingPhaseHandler stratagem_index must be an index.")
        if type(self.shooting_unit_selected_hooks) is not ShootingUnitSelectedHookRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler shooting_unit_selected_hooks must be a registry."
            )
        if type(self.shooting_unit_selected_grant_hooks) is not ShootingUnitSelectedGrantRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler shooting_unit_selected_grant_hooks must be a registry."
            )
        if type(self.shooting_target_restriction_hooks) is not (
            ShootingTargetRestrictionHookRegistry
        ):
            raise GameLifecycleError(
                "ShootingPhaseHandler shooting_target_restriction_hooks must be a registry."
            )
        if type(self.shooting_phase_start_hooks) is not ShootingPhaseStartHookRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler shooting_phase_start_hooks must be a registry."
            )
        if type(self.shooting_end_surge_hooks) is not ShootingEndSurgeHookRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler shooting_end_surge_hooks must be a registry."
            )
        if type(self.attack_sequence_completed_hooks) is not AttackSequenceCompletedHookRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler attack_sequence_completed_hooks must be a registry."
            )
        if type(self.battle_shock_hooks) is not BattleShockHookRegistry:
            raise GameLifecycleError("ShootingPhaseHandler battle_shock_hooks must be a registry.")
        object.__setattr__(
            self,
            "ability_indexes_by_player_id",
            _validate_ability_index_mapping(self.ability_indexes_by_player_id),
        )
        if type(self.stratagem_cost_modifier_registry) is not StratagemCostModifierRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler stratagem_cost_modifier_registry must be a registry."
            )
        if type(self.runtime_modifier_registry) is not RuntimeModifierRegistry:
            raise GameLifecycleError(
                "ShootingPhaseHandler runtime_modifier_registry must be a registry."
            )

    @property
    def phase(self) -> BattlePhase:
        return BattlePhase.SHOOTING

    def begin_phase(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        reaction_queue: ReactionQueue | None = None,
    ) -> LifecycleStatus:
        del reaction_queue
        _validate_shooting_phase_state(state)
        if state.shooting_phase_state is None:
            phase_start_status = _request_shooting_phase_start_rule_if_available(
                handler=self,
                state=state,
                decisions=decisions,
            )
            if phase_start_status is not None:
                return phase_start_status
        shooting_state = _ensure_shooting_phase_state(state=state)
        if shooting_state.pending_completed_attack_sequence is not None:
            completion_status = _resolve_completed_shooting_attack_sequence_continuation(
                handler=self,
                state=state,
                decisions=decisions,
                completed_sequence=shooting_state.pending_completed_attack_sequence,
            )
            if completion_status is not None:
                return completion_status
            shooting_state = _ensure_shooting_phase_state(state=state)
            shooting_state = shooting_state.with_pending_completed_attack_sequence(None)
            state.replace_shooting_phase_state(shooting_state)
        if shooting_state.attack_sequence is not None:
            completed_candidate = shooting_state.attack_sequence
            target_stratagem_status = _request_after_unit_selected_as_target_stratagem_if_available(
                state=state,
                decisions=decisions,
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
                attack_sequence=shooting_state.attack_sequence,
            )
            if target_stratagem_status is not None:
                return target_stratagem_status
            attack_sequence, allocated_model_ids, status = resolve_attack_sequence_until_blocked(
                state=state,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                attack_sequence=shooting_state.attack_sequence,
                before_gathering=lambda sequence: before_shooting_gathering(
                    handler=self,
                    state=state,
                    decisions=decisions,
                    sequence=sequence,
                ),
                already_allocated_model_ids=shooting_state.allocated_model_ids_this_phase,
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
                runtime_modifier_registry=self.runtime_modifier_registry,
            )
            shooting_state = shooting_state.with_attack_sequence_update(
                attack_sequence=attack_sequence,
                allocated_model_ids_this_phase=allocated_model_ids,
                pending_decision_requests=decisions.queue.pending_requests,
            )
            state.replace_shooting_phase_state(shooting_state)
            if status is not None:
                return status
            if attack_sequence is None:
                if any(
                    pool.pending_attack_count_bonus is not None
                    for pool in completed_candidate.attack_pools
                ):
                    from warhammer40k_core.engine.attack_completion_authority import (
                        completed_attack_sequence,
                    )
                    from warhammer40k_core.engine.shooting_target_replacement import (
                        declaration_record_for_sequence,
                    )
                    from warhammer40k_core.engine.shooting_target_replacement_authority import (
                        validate_sequence_authority,
                    )

                    completed_candidate = completed_attack_sequence(
                        event_records=decisions.event_log.records,
                        sequence_id=completed_candidate.sequence_id,
                    )
                    declaration, _ = declaration_record_for_sequence(decisions, completed_candidate)
                    validate_sequence_authority(decisions, declaration, completed_candidate)
                shooting_state = shooting_state.with_pending_completed_attack_sequence(
                    completed_candidate
                )
                state.replace_shooting_phase_state(shooting_state)
                completion_status = _resolve_completed_shooting_attack_sequence_continuation(
                    handler=self,
                    state=state,
                    decisions=decisions,
                    completed_sequence=completed_candidate,
                )
                if completion_status is not None:
                    return completion_status
                shooting_state = _ensure_shooting_phase_state(state=state)
                shooting_state = shooting_state.with_pending_completed_attack_sequence(None)
                state.replace_shooting_phase_state(shooting_state)
        if shooting_state.phase_complete:
            decisions.event_log.append(
                "shooting_phase_completed",
                _shooting_phase_status_payload(
                    state=state,
                    phase_body_status="complete",
                    skipped_unit_ids=shooting_state.skipped_unit_ids,
                ),
            )
            return LifecycleStatus.advanced(
                stage=GameLifecycleStage.BATTLE,
                payload=_shooting_phase_status_payload(
                    state=state,
                    phase_body_status=_COMPLETE_SHOOTING_PHASE_STATUS,
                    skipped_unit_ids=shooting_state.skipped_unit_ids,
                ),
            )
        if (
            shooting_state.active_selection is not None
            and shooting_state.selected_shooting_type is None
        ):
            selected_to_shoot_stratagem_status = _request_selected_to_shoot_stratagem_if_available(
                army_catalog=_army_catalog_for_handler(self),
                state=state,
                decisions=decisions,
                shooting_state=shooting_state,
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
            )
            if selected_to_shoot_stratagem_status is not None:
                return selected_to_shoot_stratagem_status
            return _request_shooting_type_selection(
                state=state,
                decisions=decisions,
                shooting_state=shooting_state,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            )
        if (
            shooting_state.active_selection is not None
            and shooting_state.selected_shooting_type is not None
        ):
            declaration_status = _request_shooting_declaration(
                state=state,
                runtime_modifier_registry=self.runtime_modifier_registry,
                decisions=decisions,
                active_selection=shooting_state.active_selection,
                completion_hooks=self.attack_sequence_completed_hooks,
                selected_shooting_type=shooting_state.selected_shooting_type.shooting_type,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            )

            if declaration_status.status_kind is not LifecycleStatusKind.ADVANCED:
                return declaration_status
            shooting_state = _ensure_shooting_phase_state(state=state)
            if shooting_state.pending_completed_attack_sequence is not None:
                return self.begin_phase(state=state, decisions=decisions)

        active_stratagem_status = _request_active_shooting_phase_stratagem_if_available(
            state=state,
            decisions=decisions,
            shooting_state=shooting_state,
            stratagem_index=self.stratagem_index,
            stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
        )
        if active_stratagem_status is not None:
            return active_stratagem_status

        from warhammer40k_core.engine.battle_shock_rule_choices import request_phase_rule_choice

        rule_choice_status = request_phase_rule_choice(
            state=state, decisions=decisions, registry=self.battle_shock_hooks
        )
        if rule_choice_status is not None:
            return rule_choice_status

        from warhammer40k_core.engine.mission_decisions import (
            request_mission_action_opportunity,
        )

        mission_action_status = request_mission_action_opportunity(
            state=state,
            decisions=decisions,
            player_id=_active_player_id(state),
            runtime_modifier_registry=self.runtime_modifier_registry,
        )
        if mission_action_status is not None:
            return mission_action_status

        legal_unit_ids = _legal_shooting_unit_ids(
            stratagem_index=self.stratagem_index,
            costs=self.stratagem_cost_modifier_registry,
            state=state,
            shooting_state=shooting_state,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            army_catalog=_army_catalog_for_handler(self),
            shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
        )
        if not legal_unit_ids:
            state.replace_shooting_phase_state(shooting_state.with_phase_complete())
            decisions.event_log.append(
                "shooting_phase_completed",
                _shooting_phase_status_payload(
                    state=state,
                    phase_body_status=_COMPLETE_SHOOTING_PHASE_STATUS,
                ),
            )
            return LifecycleStatus.advanced(
                stage=GameLifecycleStage.BATTLE,
                payload=_shooting_phase_status_payload(
                    state=state,
                    phase_body_status=_COMPLETE_SHOOTING_PHASE_STATUS,
                ),
            )

        request = DecisionRequest(
            request_id=state.next_decision_request_id(),
            decision_type=SELECT_SHOOTING_UNIT_DECISION_TYPE,
            actor_id=_active_player_id(state),
            payload={
                "game_id": state.game_id,
                "battle_round": state.battle_round,
                "phase": BattlePhase.SHOOTING.value,
                "active_player_id": _active_player_id(state),
            },
            options=_shooting_unit_options(
                state=state,
                unit_ids=legal_unit_ids,
                include_complete=True,
            ),
        )
        decisions.request_decision(request)
        return LifecycleStatus.waiting_for_decision(
            stage=GameLifecycleStage.BATTLE,
            decision_request=request,
            payload={
                "phase": BattlePhase.SHOOTING.value,
                "battle_round": state.battle_round,
                "active_player_id": _active_player_id(state),
                "legal_unit_count": len(legal_unit_ids),
            },
        )

    def advance_out_of_phase_shooting_if_needed(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
    ) -> LifecycleStatus | None:
        out_of_phase_state = state.out_of_phase_shooting_state
        if out_of_phase_state is None:
            return None
        if out_of_phase_state.pending_completed_attack_sequence is not None:
            return self._resolve_completed_out_of_phase_shooting_continuation(
                state=state,
                decisions=decisions,
                completed_sequence=out_of_phase_state.pending_completed_attack_sequence,
            )
        if out_of_phase_state.attack_sequence is None:
            if out_of_phase_state.attack_pools:
                return _complete_out_of_phase_shooting(
                    state=state,
                    decisions=decisions,
                    completed_state=out_of_phase_state,
                )
            return None
        completed_candidate = out_of_phase_state.attack_sequence
        target_stratagem_status = request_after_unit_selected_as_target_stratagem_if_available(
            state=state,
            decisions=decisions,
            stratagem_index=self.stratagem_index,
            stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
            attack_sequence=out_of_phase_state.attack_sequence,
            phase=out_of_phase_state.parent_phase,
        )
        if target_stratagem_status is not None:
            return target_stratagem_status
        attack_sequence, allocated_model_ids, status = resolve_attack_sequence_until_blocked(
            state=state,
            decisions=decisions,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            attack_sequence=out_of_phase_state.attack_sequence,
            before_gathering=lambda sequence: before_shooting_gathering(
                handler=self,
                state=state,
                decisions=decisions,
                sequence=sequence,
            ),
            already_allocated_model_ids=out_of_phase_state.allocated_model_ids,
            stratagem_index=self.stratagem_index,
            stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
            runtime_modifier_registry=self.runtime_modifier_registry,
        )
        completed_state = out_of_phase_state.with_attack_sequence_update(
            attack_sequence=attack_sequence,
            allocated_model_ids=allocated_model_ids,
        )
        state.replace_out_of_phase_shooting_state(completed_state)
        if status is not None:
            return status
        if completed_state.attack_sequence is not None:
            raise GameLifecycleError("Out-of-phase shooting completion state drift.")
        completed_state = completed_state.with_pending_completed_attack_sequence(
            completed_candidate
        )
        state.replace_out_of_phase_shooting_state(completed_state)
        return self._resolve_completed_out_of_phase_shooting_continuation(
            state=state,
            decisions=decisions,
            completed_sequence=completed_candidate,
        )

    def _resolve_completed_out_of_phase_shooting_continuation(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        completed_sequence: AttackSequence,
    ) -> LifecycleStatus | None:
        if type(completed_sequence) is not AttackSequence:
            raise GameLifecycleError(
                "Out-of-phase shooting completion continuation requires AttackSequence."
            )
        out_of_phase_state = state.out_of_phase_shooting_state
        if out_of_phase_state is None:
            raise GameLifecycleError("Out-of-phase shooting completion requires state.")
        if out_of_phase_state.pending_completed_attack_sequence != completed_sequence:
            raise GameLifecycleError("Out-of-phase completed attack sequence continuation drift.")
        from warhammer40k_core.engine.phases.shooting_completion_candidates import (
            shooting_completion_candidates,
        )

        completion_hook_status = self.attack_sequence_completed_hooks.resolve_completed_sequence(
            AttackSequenceCompletedContext(
                state=state,
                decisions=decisions,
                dice_manager=DiceRollManager(state.private_rng_seed, event_log=decisions.event_log),
                runtime_modifier_registry=self.runtime_modifier_registry,
                source_phase=completed_sequence.source_phase,
                attack_sequence=completed_sequence,
                attack_sequence_completed_event_id=attack_sequence_completed_event_id(
                    decisions=decisions,
                    attack_sequence=completed_sequence,
                ),
            ),
            additional_candidates=lambda: shooting_completion_candidates(
                handler=self,
                state=state,
                decisions=decisions,
                sequence=completed_sequence,
                completed_event_id=attack_sequence_completed_event_id(
                    decisions=decisions,
                    attack_sequence=completed_sequence,
                ),
            ),
        )
        if completion_hook_status is not None:
            return completion_hook_status
        _aur.reconcile_after_attack_sequence(state, completed_sequence)
        out_of_phase_state = state.out_of_phase_shooting_state
        if out_of_phase_state is None:
            raise GameLifecycleError("Out-of-phase shooting state disappeared during completion.")
        completed_state = out_of_phase_state.with_pending_completed_attack_sequence(None)
        state.replace_out_of_phase_shooting_state(completed_state)
        return _complete_out_of_phase_shooting(
            state=state,
            decisions=decisions,
            completed_state=completed_state,
        )

    def invalid_declaration_submission_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
        decisions: DecisionController,
    ) -> LifecycleStatus | None:
        if request.decision_type != SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE:
            raise GameLifecycleError("Shooting prevalidation received unsupported decision_type.")
        missing = shooting_declaration_missing_field(result.payload)
        proposal_request = _proposal_request_from_decision_request(request)
        if missing is not None:
            return _reject_invalid_declaration(
                state=state,
                proposal_validation=ShootingProposalValidationResult.invalid(
                    proposal_request_id=proposal_request.request_id,
                    violation_code="proposal_payload_missing_field",
                    message=f"Shooting declaration proposal missing {missing}.",
                    field=missing,
                ),
                message="Shooting declaration proposal is malformed.",
            )
        try:
            proposal = shooting_declaration_proposal_from_json(result.payload)
        except GameLifecycleError as exc:
            return _reject_invalid_declaration(
                state=state,
                proposal_validation=ShootingProposalValidationResult.invalid(
                    proposal_request_id=proposal_request.request_id,
                    violation_code="proposal_schema_invalid",
                    message=str(exc),
                    field=None,
                ),
                message="Shooting declaration proposal is schema-invalid.",
            )
        proposal_validation = proposal.validation_result_for_request(proposal_request)
        if not proposal_validation.is_valid:
            return _reject_invalid_declaration(
                state=state,
                proposal_validation=proposal_validation,
                message="Shooting declaration proposal does not match the pending request.",
            )
        rule_validation = _validate_declaration_submission(
            pending_request=request,
            event_log=decisions.event_log,
            state=state,
            proposal=proposal,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            army_catalog=_army_catalog_for_handler(self),
            shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            runtime_modifier_registry=self.runtime_modifier_registry,
        )
        if not rule_validation.is_valid:
            return _reject_invalid_declaration(
                state=state,
                proposal_validation=rule_validation,
                message="Shooting declaration proposal is not currently legal.",
            )
        return None

    def invalid_shooting_unit_selection_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> LifecycleStatus | None:
        if request.decision_type != SELECT_SHOOTING_UNIT_DECISION_TYPE:
            raise GameLifecycleError(
                "Shooting unit prevalidation received unsupported decision_type."
            )
        shooting_state = state.shooting_phase_state
        if shooting_state is None:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting unit selection has no active phase state.",
                payload={"invalid_reason": "shooting_unit_wrong_context"},
            )
        legal_unit_ids = _legal_shooting_unit_ids(
            stratagem_index=self.stratagem_index,
            costs=self.stratagem_cost_modifier_registry,
            state=state,
            shooting_state=shooting_state,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            army_catalog=_army_catalog_for_handler(self),
            shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            candidate_unit_ids=None
            if result.selected_option_id == COMPLETE_SHOOTING_PHASE_OPTION_ID
            else (result.selected_option_id,),
        )
        options = _shooting_unit_options(
            state=state, unit_ids=legal_unit_ids, include_complete=True
        )
        selected = next(
            (option for option in options if option.option_id == result.selected_option_id), None
        )
        if selected is None or selected.payload != result.payload:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting unit selection is no longer legal.",
                payload={"invalid_reason": "shooting_unit_option_drift"},
            )
        return None

    def invalid_shooting_type_selection_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> LifecycleStatus | None:
        if request.decision_type != SELECT_SHOOTING_TYPE_DECISION_TYPE:
            raise GameLifecycleError(
                "Shooting type prevalidation received unsupported decision_type."
            )
        shooting_state = state.shooting_phase_state
        if shooting_state is None or shooting_state.active_selection is None:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting type selection requires an active shooting unit.",
                payload={"invalid_reason": "shooting_type_wrong_context"},
            )
        payload = _decision_payload_object(result.payload)
        unit_instance_id = _payload_string(payload, key="unit_instance_id")
        if unit_instance_id != shooting_state.active_selection.unit_instance_id:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting type selection unit drifted.",
                payload={"invalid_reason": "shooting_type_unit_drift"},
            )
        from warhammer40k_core.engine.phases.shooting_firing_deck import firing_deck_cargo_snapshot

        cargo_snapshot = firing_deck_cargo_snapshot(
            state=state,
            unit_instance_id=unit_instance_id,
            army_catalog=_army_catalog_for_handler(self),
        )
        if _decision_payload_object(request.payload).get(
            "firing_deck_embarked_unit_instance_ids"
        ) != (list(cargo_snapshot) if cargo_snapshot else None):
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting type cargo snapshot drifted.",
                payload={"invalid_reason": "shooting_type_cargo_drift"},
            )
        shooting_type = shooting_type_from_token(_payload_string(payload, key="shooting_type"))
        rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
        legal_types = _legal_shooting_types_for_rules_unit(
            state=state,
            rules_unit=rules_unit,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            army_catalog=_army_catalog_for_handler(self),
            shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
        )
        if shooting_type not in legal_types:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting type selection is no longer legal.",
                payload={
                    "invalid_reason": "shooting_type_option_drift",
                    "unit_instance_id": unit_instance_id,
                    "shooting_type": shooting_type.value,
                    "legal_shooting_types": [legal.value for legal in legal_types],
                },
            )
        return None

    def resume_unit_grant_commitment(
        self,
        *,
        state: GameState,
        decisions: DecisionController,
        result: DecisionResult,
        resolved: bool = False,
    ) -> LifecycleStatus | None:
        from warhammer40k_core.engine.phases.shooting_unit_selection import (
            resume_shooting_unit_grant_commitment,
        )

        return resume_shooting_unit_grant_commitment(
            state=state,
            decisions=decisions,
            result=result,
            resolved=resolved,
            runtime_modifier_registry=self.runtime_modifier_registry,
            registry=self.shooting_unit_selected_grant_hooks,
            completion_hooks=self.attack_sequence_completed_hooks,
            ruleset_descriptor=_ruleset_descriptor_for_handler(self),
            army_catalog=_army_catalog_for_handler(self),
            shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
        )

    def invalid_shooting_unit_selected_grant_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> LifecycleStatus | None:
        if request.decision_type != SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE:
            raise GameLifecycleError(
                "Shooting unit grant prevalidation received unsupported decision_type."
            )
        try:
            result.validate_for_request(request)
            selection = _active_shooting_unit_selection(state)
            if preparation_flow.is_commitment_request(request):
                from warhammer40k_core.engine.phases.shooting_unit_selection import (
                    _shooting_unit_selected_context,
                )

                grants = self.shooting_unit_selected_grant_hooks.grants_for(
                    _shooting_unit_selected_context(state=state, selection=selection)
                )
                preparation_flow.validate_commitment(
                    request=request,
                    result=result,
                    preparation=preparation_flow.preparation_for(grants),
                    unit_id=selection.unit_instance_id,
                    selection_request_id=selection.request_id,
                    selection_result_id=selection.result_id,
                )
                return None
            payload = _decision_payload_object(result.payload)
            _validate_shooting_unit_selected_grant_payload_context(
                payload=payload,
                selection=selection,
            )
            if result.selected_option_id == DECLINE_SHOOTING_UNIT_GRANT_OPTION_ID:
                if _selected_shooting_unit_grants_from_payload(payload):
                    return LifecycleStatus.invalid(
                        stage=state.stage,
                        message="Declined shooting unit grant cannot carry selected grants.",
                        payload={
                            "invalid_reason": "shooting_unit_grant_decline_payload_drift",
                            "unit_instance_id": selection.unit_instance_id,
                        },
                    )
                return None
            selected_grants = _selected_shooting_unit_grants_from_payload(payload)
            _validate_selected_shooting_unit_grants(
                state=state,
                selection=selection,
                registry=self.shooting_unit_selected_grant_hooks,
                selected_grants=selected_grants,
            )
        except (DecisionError, GameLifecycleError) as exc:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Shooting unit grant result is invalid.",
                payload={
                    "invalid_reason": "shooting_unit_grant_invalid",
                    "detail": str(exc),
                },
            )
        return None

    def invalid_attack_sequence_selection_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> LifecycleStatus | None:
        if request.decision_type not in ATTACK_RESOLUTION_SELECTION_DECISION_TYPES:
            raise GameLifecycleError(
                "Attack sequence selection prevalidation received unsupported decision_type."
            )
        try:
            result.validate_for_request(request)
        except DecisionError as exc:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Attack sequence selection result is malformed.",
                payload={
                    "invalid_reason": "attack_sequence_selection_malformed",
                    "detail": str(exc),
                },
            )
        attack_sequence = _attack_sequence_for_selection_request(state=state, request=request)
        if request.decision_type == SELECT_RESOLVE_TARGET_UNIT_DECISION_TYPE:
            selected_target_id = selected_resolve_target_from_result(result)
            if selected_target_id not in unresolved_target_unit_ids(attack_sequence):
                return LifecycleStatus.invalid(
                    stage=state.stage,
                    message="Resolve target selection is no longer legal.",
                    payload={
                        "invalid_reason": "resolve_target_option_drift",
                        "selected_target_unit_instance_id": selected_target_id,
                    },
                )
            expected_request = build_select_resolve_target_unit_request(
                request_id=request.request_id,
                state=state,
                attack_sequence=attack_sequence,
            )
            return _invalid_if_current_option_payload_drifted(
                state=state,
                result=result,
                expected_request=expected_request,
                invalid_reason="resolve_target_payload_drift",
            )
        if request.decision_type == SELECT_POST_ROLL_ATTACK_POOL_DECISION_TYPE:
            pool_set = attack_sequence.post_roll_attack_pools
            if (
                pool_set is None
                or pool_set.selected_pool is not None
                or result.selected_option_id
                not in {pool.pool_id for pool in pool_set.unresolved_pools}
            ):
                return LifecycleStatus.invalid(
                    stage=state.stage,
                    message="Post-roll attack pool selection is no longer legal.",
                    payload={
                        "invalid_reason": "post_roll_attack_pool_option_drift",
                        "selected_pool_id": result.selected_option_id,
                    },
                )
            expected_request = build_select_post_roll_attack_pool_request(
                request_id=request.request_id,
                state=state,
                attack_sequence=attack_sequence,
            )
            return _invalid_if_current_option_payload_drifted(
                state=state,
                result=result,
                expected_request=expected_request,
                invalid_reason="post_roll_attack_pool_payload_drift",
            )
        selected_group = selected_attack_weapon_group_from_result(result)
        if (
            attack_sequence.selected_target_unit_instance_id
            != selected_group.target_unit_instance_id
        ):
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Attack weapon group target context drifted.",
                payload={
                    "invalid_reason": "attack_group_target_drift",
                    "selected_target_unit_instance_id": selected_group.target_unit_instance_id,
                },
            )
        from warhammer40k_core.engine.native_attack_gathering import (
            gathered_groups_for_pending_request,
        )
        from warhammer40k_core.engine.attack_sequence_selection import (
            request_for_gathered_attack_groups,
        )

        current_groups = gathered_groups_for_pending_request(
            attack_sequence=attack_sequence,
            target_unit_instance_id=selected_group.target_unit_instance_id,
            target_has_character=target_has_character_for_attack_group(
                state=state, target_unit_instance_id=selected_group.target_unit_instance_id
            ),
            request=request,
        )
        if selected_group.group_id not in {group.group_id for group in current_groups}:
            return LifecycleStatus.invalid(
                stage=state.stage,
                message="Attack weapon group selection is no longer legal.",
                payload={
                    "invalid_reason": "attack_group_option_drift",
                    "selected_group_id": selected_group.group_id,
                },
            )
        expected_request = request_for_gathered_attack_groups(
            request_id=request.request_id,
            state=state,
            attack_sequence=attack_sequence,
            target_unit_instance_id=selected_group.target_unit_instance_id,
            groups=current_groups,
        )
        return _invalid_if_current_option_payload_drifted(
            state=state,
            result=result,
            expected_request=expected_request,
            invalid_reason="attack_group_payload_drift",
        )

    def validate_restored_shooting_start(
        self, *, state: GameState, decisions: DecisionController
    ) -> None:
        for request in decisions.queue.pending_requests:
            if (
                request.decision_type
                != SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE
            ):
                continue
            _validate_shooting_start_issue(state=state, decisions=decisions, request=request)
            if not self._shooting_start_is_current(
                state=state, decisions=decisions, request=request
            ):
                raise GameLifecycleError(
                    "Pending Shooting phase start request differs from current authority."
                )

    def _shooting_start_is_current(
        self, *, state: GameState, decisions: DecisionController, request: DecisionRequest
    ) -> bool:
        from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
        from warhammer40k_core.engine.timing_request_candidates import selected_timing_request
        from warhammer40k_core.engine.timing_window_events import timing_window_boundary_state

        if (
            state.current_battle_phase is not BattlePhase.SHOOTING
            or state.shooting_phase_state is not None
        ):
            return False
        context = phase_start_context(state)
        if timing_window_boundary_state(decisions=decisions, window=context.timing_window) != (
            True,
            False,
        ):
            return False
        expected = selected_timing_request(
            context=context,
            validate_participant=True,
            decisions=decisions,
            request=request,
            candidates=self.shooting_phase_start_hooks.candidates_for(
                ShootingPhaseStartRequestContext(
                    state=state,
                    decisions=decisions,
                    ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                    army_catalog=_army_catalog_for_handler(self),
                    shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
                    runtime_modifier_registry=self.runtime_modifier_registry,
                )
            ),
        )
        return expected is not None and expected.history_token() == request.history_token()

    def invalid_shooting_phase_start_faction_rule_status(
        self,
        *,
        state: GameState,
        request: DecisionRequest,
        result: DecisionResult,
        decisions: DecisionController,
    ) -> LifecycleStatus | None:
        invalid_status = invalid_shooting_phase_start_faction_rule_status(
            state=state,
            request=request,
            result=result,
        )
        if invalid_status is not None:
            return invalid_status
        if self._shooting_start_is_current(state=state, decisions=decisions, request=request):
            return None
        return LifecycleStatus.invalid(
            stage=state.stage,
            message="Shooting phase start selected target is no longer eligible.",
            payload=validate_json_value(
                {
                    "game_id": state.game_id,
                    "player_id": result.actor_id,
                    "battle_round": state.battle_round,
                    "phase": BattlePhase.SHOOTING.value,
                    "invalid_reason": "shooting_phase_start_selected_target_drift",
                }
            ),
        )

    def apply_decision(
        self,
        *,
        state: GameState,
        result: DecisionResult,
        decisions: DecisionController,
    ) -> LifecycleStatus | None:
        if result.decision_type == SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE:
            phase_start_result = self.shooting_phase_start_hooks.apply_result(
                ShootingPhaseStartResultContext(
                    state=state,
                    decisions=decisions,
                    request=decisions.record_for_result(result).request,
                    result=result,
                    ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                    army_catalog=_army_catalog_for_handler(self),
                    shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
                    battle_shock_hooks=self.battle_shock_hooks,
                    runtime_modifier_registry=self.runtime_modifier_registry,
                    ability_indexes_by_player_id=self.ability_indexes_by_player_id,
                )
            )
            if type(phase_start_result) is LifecycleStatus:
                return phase_start_result
            if phase_start_result:
                return None
            raise GameLifecycleError("Shooting phase start faction rule result was not handled.")
        if result.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE:
            return apply_catalog_post_shoot_hit_target_status_result(
                state=state,
                decisions=decisions,
                result=result,
            )
        if result.decision_type == SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE:
            context, handler = self.attack_sequence_completed_hooks.completion_option(
                state=state,
                decisions=decisions,
                request=decisions.record_for_result(result).request,
                runtime_modifiers=self.runtime_modifier_registry,
            )
            return handler(context, result)
        if result.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE:
            return apply_catalog_post_shoot_hit_target_effect_result(
                state=state,
                decisions=decisions,
                result=result,
                battle_shock_hooks=self.battle_shock_hooks,
                runtime_modifier_registry=self.runtime_modifier_registry,
                ability_indexes_by_player_id=self.ability_indexes_by_player_id,
            )
        if result.decision_type == SELECT_SHOOTING_UNIT_DECISION_TYPE:
            return _apply_shooting_unit_selection_decision(
                stratagem_index=self.stratagem_index,
                costs=self.stratagem_cost_modifier_registry,
                state=state,
                result=result,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_unit_selected_hooks=self.shooting_unit_selected_hooks,
                shooting_unit_selected_grant_hooks=self.shooting_unit_selected_grant_hooks,
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            )
        if result.decision_type == SELECT_SHOOTING_UNIT_GRANT_DECISION_TYPE:
            return _apply_shooting_unit_selected_grant_decision(
                state=state,
                runtime_modifier_registry=self.runtime_modifier_registry,
                result=result,
                decisions=decisions,
                registry=self.shooting_unit_selected_grant_hooks,
                completion_hooks=self.attack_sequence_completed_hooks,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            )
        if result.decision_type == SELECT_SHOOTING_TYPE_DECISION_TYPE:
            _apply_shooting_type_selection_decision(
                state=state,
                result=result,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
            )
            return None
        if result.decision_type == SUBMIT_SHOOTING_DECLARATION_DECISION_TYPE:
            _apply_shooting_declaration_decision(
                state=state,
                result=result,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                army_catalog=_army_catalog_for_handler(self),
                shooting_target_restriction_hooks=self.shooting_target_restriction_hooks,
                runtime_modifier_registry=self.runtime_modifier_registry,
            )
            return None
        if result.decision_type in ATTACK_RESOLUTION_SELECTION_DECISION_TYPES:
            from warhammer40k_core.engine.shooting_target_replacement import (
                active_shooting_sequence,
            )

            replacement_status = request_shooting_target_replacement(
                handler=self,
                state=state,
                decisions=decisions,
                sequence=active_shooting_sequence(state),
            )
            if replacement_status is not None:
                replacement_request = replacement_status.decision_request
                if replacement_request is None:
                    raise GameLifecycleError("Target replacement must request a decision.")
                decisions.event_log.append(
                    "target_replacement_interrupts_resolution_choice",
                    {
                        "source_decision_request_id": result.request_id,
                        "source_decision_result_id": result.result_id,
                        "replacement_request_id": replacement_request.request_id,
                    },
                )
                return replacement_status
            _apply_attack_sequence_selection_decision(
                state=state,
                result=result,
                decisions=decisions,
            )
            return None
        if result.decision_type in ATTACK_ALLOCATION_DECISION_TYPES or (
            is_mortal_wound_stratagem_result(decisions=decisions, result=result)
        ):
            return _apply_attack_sequence_decision(
                state=state,
                result=result,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
                runtime_modifier_registry=self.runtime_modifier_registry,
            )
        if result.decision_type == DICE_REROLL_DECISION_TYPE:
            reroll_record = decisions.record_for_result(result)
            from warhammer40k_core.engine.grant_leadership_reroll import marked, verify

            if marked(reroll_record.request):
                checked = verify(state, decisions, self.shooting_unit_selected_grant_hooks, result)
                if checked is None:
                    raise GameLifecycleError("Leadership reroll lacks authority.")
                commitment, original = checked
                status = preparation_flow.resolve_commitment(
                    state=state,
                    decisions=decisions,
                    runtime_modifier_registry=self.runtime_modifier_registry,
                    result=commitment,
                    phase=BattlePhase.SHOOTING,
                    continuation=(original, result),
                )
                if status is not None:
                    return status
                return self.resume_unit_grant_commitment(
                    state=state, decisions=decisions, result=commitment, resolved=True
                )
            if is_triggered_movement_distance_reroll_request(reroll_record.request):
                return apply_triggered_movement_distance_reroll_decision(
                    state=state,
                    result=result,
                    decisions=decisions,
                )
            if is_catalog_selected_target_battle_shock_reroll_request(reroll_record.request):
                return apply_catalog_selected_target_battle_shock_reroll_decision(
                    state=state,
                    decisions=decisions,
                    result=result,
                    battle_shock_hooks=self.battle_shock_hooks,
                    runtime_modifier_registry=self.runtime_modifier_registry,
                    ability_indexes_by_player_id=self.ability_indexes_by_player_id,
                )
            if is_stratagem_battle_shock_reroll_request(reroll_record.request):
                apply_stratagem_battle_shock_reroll_decision(
                    runtime=BattleShockTestRuntime(
                        ability_indexes_by_player_id=self.ability_indexes_by_player_id,
                        runtime_modifier_registry=self.runtime_modifier_registry,
                        battle_shock_hook_registry=self.battle_shock_hooks,
                    ),
                    state=state,
                    decisions=decisions,
                    result=result,
                )
                return None
            return _apply_shooting_dice_reroll_decision(
                state=state,
                result=result,
                decisions=decisions,
                runtime_modifier_registry=self.runtime_modifier_registry,
            )
        if result.decision_type == PLACEMENT_PROPOSAL_DECISION_TYPE:
            return _apply_attack_sequence_decision(
                state=state,
                result=result,
                decisions=decisions,
                ruleset_descriptor=_ruleset_descriptor_for_handler(self),
                stratagem_index=self.stratagem_index,
                stratagem_cost_modifier_registry=self.stratagem_cost_modifier_registry,
                runtime_modifier_registry=self.runtime_modifier_registry,
            )
        raise GameLifecycleError("ShootingPhaseHandler received unsupported decision_type.")


def invalid_catalog_post_shoot_decision_status(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    if request.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_STATUS_DECISION_TYPE:
        return invalid_catalog_post_shoot_hit_target_status_status(
            state=state,
            request=request,
            result=result,
        )
    if request.decision_type == SELECT_CATALOG_POST_SHOOT_HIT_TARGET_EFFECT_DECISION_TYPE:
        return invalid_catalog_post_shoot_hit_target_effect_status(
            state=state,
            request=request,
            result=result,
        )
    return None


def _validate_ability_index_mapping(
    value: object,
) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(value, Mapping):
        raise GameLifecycleError("ShootingPhaseHandler ability indexes must be a mapping.")
    indexes: dict[str, AbilityCatalogIndex] = {}
    for player_id, index in cast(Mapping[object, object], value).items():
        if type(player_id) is not str or type(index) is not AbilityCatalogIndex:
            raise GameLifecycleError("ShootingPhaseHandler ability index entry is invalid.")
        indexes[player_id] = index
    return MappingProxyType(indexes)


def invalid_shooting_phase_start_faction_rule_status(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    invalid_status = _invalid_finite_decision_status(
        state=state,
        request=request,
        result=result,
        invalid_reason="invalid_shooting_phase_start_faction_rule_result",
    )
    if invalid_status is not None:
        return invalid_status
    payload = _decision_payload_object(result.payload)
    request_payload = _decision_payload_object(request.payload)
    drift_reason = _shooting_phase_start_faction_rule_drift_reason(
        state=state,
        request=request,
        result=result,
        payload=payload,
        request_payload=request_payload,
    )
    if drift_reason is None:
        return None
    return LifecycleStatus.invalid(
        stage=state.stage,
        message="Shooting phase start faction rule option drifted.",
        payload=validate_json_value(
            {
                "game_id": state.game_id,
                "player_id": result.actor_id,
                "battle_round": state.battle_round,
                "phase": (
                    None if state.current_battle_phase is None else state.current_battle_phase.value
                ),
                "invalid_reason": drift_reason,
            }
        ),
    )


def _shooting_phase_start_faction_rule_drift_reason(
    *,
    state: GameState,
    request: DecisionRequest,
    result: DecisionResult,
    payload: dict[str, object],
    request_payload: dict[str, object],
) -> str | None:
    if result.actor_id is None:
        return "actor_missing"
    if request.actor_id != result.actor_id:
        return "actor_player_drift"
    if _payload_string(payload, key="game_id") != state.game_id:
        return "game_id_drift"
    if _payload_int(payload, key="battle_round") != state.battle_round:
        return "battle_round_drift"
    if _payload_string(payload, key="phase") != BattlePhase.SHOOTING.value:
        return "payload_phase_drift"
    if _payload_string(payload, key="active_player_id") != _active_player_id(state):
        return "active_player_drift"
    if _payload_string(request_payload, key="game_id") != state.game_id:
        return "request_game_id_drift"
    if _payload_int(request_payload, key="battle_round") != state.battle_round:
        return "request_battle_round_drift"
    if _payload_string(request_payload, key="phase") != BattlePhase.SHOOTING.value:
        return "request_phase_drift"
    if _payload_string(request_payload, key="active_player_id") != _active_player_id(state):
        return "request_active_player_drift"
    if state.current_battle_phase is not BattlePhase.SHOOTING:
        return "phase_drift"
    if state.shooting_phase_state is not None:
        return "shooting_phase_start_window_closed"
    return None


def _request_shooting_phase_start_rule_if_available(
    *,
    handler: ShootingPhaseHandler,
    state: GameState,
    decisions: DecisionController,
) -> LifecycleStatus | None:
    request = handler.shooting_phase_start_hooks.next_request_for(
        ShootingPhaseStartRequestContext(
            state=state,
            decisions=decisions,
            ruleset_descriptor=_ruleset_descriptor_for_handler(handler),
            army_catalog=_army_catalog_for_handler(handler),
            shooting_target_restriction_hooks=handler.shooting_target_restriction_hooks,
            runtime_modifier_registry=handler.runtime_modifier_registry,
        )
    )
    if isinstance(request, LifecycleStatus):
        return request
    if request is None:
        return None
    decisions.request_decision(request)
    decisions.event_log.append(
        "shooting_phase_start_faction_rule_requested",
        _shooting_start_issue_payload(state=state, request=request),
    )
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload=validate_json_value(
            {
                "phase": BattlePhase.SHOOTING.value,
                "active_player_id": _active_player_id(state),
                "phase_body_status": "shooting_phase_start_faction_rule_pending",
                "request_id": request.request_id,
            }
        ),
    )


def _shooting_start_issue_payload(*, state: GameState, request: DecisionRequest) -> JsonValue:
    return validate_json_value(
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": _active_player_id(state),
            "phase": BattlePhase.SHOOTING.value,
            "decision_type": request.decision_type,
            "request_id": request.request_id,
            "actor_id": request.actor_id,
        }
    )


def _validate_shooting_start_issue(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> None:
    from warhammer40k_core.engine.event_log import canonical_json

    events = decisions.event_log.records
    issued = [
        index
        for index, event in enumerate(events)
        if event.event_type in ("decision_requested", "shooting_phase_start_faction_rule_requested")
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == request.request_id
    ]
    if len(issued) != 2 or issued[1] != issued[0] + 1:
        raise GameLifecycleError("Pending Shooting phase start lacks its unique issuance.")
    queued, announced = (events[index] for index in issued)
    if (
        queued.event_type != "decision_requested"
        or canonical_json(queued.payload) != request.history_token()
        or announced.event_type != "shooting_phase_start_faction_rule_requested"
        or canonical_json(announced.payload)
        != canonical_json(_shooting_start_issue_payload(state=state, request=request))
    ):
        raise GameLifecycleError("Pending Shooting phase start issuance drifted.")
