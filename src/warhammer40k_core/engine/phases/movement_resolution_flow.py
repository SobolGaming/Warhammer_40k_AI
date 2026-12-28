# ruff: noqa: E501,F401,F403,F405,I001
# pyright: reportUnusedImport=false
from __future__ import annotations

from warhammer40k_core.engine.physical_proposal_validation import (
    physical_proposal_invalid_status as _reject_invalid_proposal,
)


from warhammer40k_core.engine.rules_units import RulesUnitView
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battle_shock_resolution import (
    BattleShockPassedStatePolicy,
    apply_battle_shock_reroll_resolution_decision,
    is_battle_shock_reroll_request,
)
from warhammer40k_core.engine.decision_result import DecisionResultPayload
from warhammer40k_core.engine.forced_desperate_escape_stratagem_source import (
    AFTER_MOVE,
    BATTLE_SHOCK_TIMING,
)
from warhammer40k_core.engine.desperate_escape import (
    DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND,
)
from warhammer40k_core.engine.primary_historical_events import (
    record_new_primary_battlefield_departure_events,
    record_primary_reserve_entry_mutation_event,
)
from warhammer40k_core.engine.phases.movement_imports import *
from warhammer40k_core.engine.phases.movement_model import *
from warhammer40k_core.engine.phases.movement_state import *
from warhammer40k_core.engine.phases.movement_battle_shock_continuation import (
    begin_desperate_escape_battle_shock_continuation,
    complete_desperate_escape_battle_shock_continuation,
    pending_desperate_escape_battle_shock_continuation,
    record_desperate_escape_battle_shock_resolution,
    validate_pending_desperate_escape_battle_shock_continuation,
)
from warhammer40k_core.engine.phases.movement_handler import *
from warhammer40k_core.engine.phases.movement_reactions import *
from warhammer40k_core.engine.phases.movement_reinforcements import *
from warhammer40k_core.engine.phases.movement_transports import *
from warhammer40k_core.engine.phases.movement_placement_proposals import *
from warhammer40k_core.engine.phases.movement_action_decisions import *

# fmt: off
if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.phases.movement_model import SELECT_MOVEMENT_UNIT_DECISION_TYPE, SELECT_MOVEMENT_ACTION_DECISION_TYPE, SELECT_DESPERATE_ESCAPE_MODEL_DECISION_TYPE, SELECT_EMBARK_TRANSPORT_DECISION_TYPE, DECLINE_EMBARK_OPTION_ID, MovementPhaseStepKind, MovementPhaseActionKind, MovementUnitLocationKind, FallBackModeKind, DesperateEscapeRequirementReason, _MOVEMENT_ACTIONS_OUTSIDE_ENEMY_ENGAGEMENT, _MOVEMENT_ACTIONS_INSIDE_ENEMY_ENGAGEMENT, _ADVANCE_REROLL_KEYWORD, _ADVANCED_UNIT_CLEANUP_POINT, _FELL_BACK_UNIT_CLEANUP_POINT, _DESPERATE_ESCAPE_ROLL_TYPE, _empty_ability_indexes, _MovementProposalParseResult, _PlacementProposalParseResult, MovementUnitSelectionPayload, PendingMovementActionSelectionPayload, MovementPhaseStatePayload, MovementActionAvailabilityContextPayload, MovementActionAvailabilityResultPayload, MovementDistanceRecordPayload, AdvanceRollRequestPayload, AdvanceRollResultPayload, MovementDiceRecordPayload, AdvancedUnitStatePayload, DesperateEscapeRequirementPayload, DesperateEscapeRollPayload, FellBackUnitStatePayload, FallBackActionResultPayload, MovementActionAvailabilityContext, MovementActionAvailabilityResult, AdvanceRollRequest, AdvanceRollResult, MovementDiceRecord, AdvancedUnitState, DesperateEscapeRequirement, DesperateEscapeRoll, FellBackUnitState, MovementUnitSelection, PendingMovementActionSelection, DisembarkCandidate, MovementDistanceRecord
    from warhammer40k_core.engine.phases.movement_state import MovementPhaseState, NormalMoveResolution, AdvanceMoveResolution, FallBackActionResult, _ResolvedUnitMove
    from warhammer40k_core.engine.phases.movement_handler import MovementPhaseHandler, _complete_move_units_step
    from warhammer40k_core.engine.phases.movement_reactions import _request_selected_to_move_stratagem_if_available, _friendly_unit_fell_back_context_from_event, _friendly_unit_fell_back_timing_window_id, _stratagem_used_for_context, _selected_to_fall_back_trigger_payload, _selected_to_fall_back_timing_window_id, _selected_to_move_timing_window_id, _stratagem_use_payload_factory, _stratagem_target_proposal_payload_factory, _movement_end_surge_distance_roll_spec, _eligible_triggered_movement_units_from_grants, _movement_end_surge_grant_distance_bonus, _movement_end_surge_event_already_processed
    from warhammer40k_core.engine.phases.movement_reinforcements import _eligible_reinforcement_reserve_states, _required_reinforcement_reserve_states, _overdue_required_reinforcement_reserve_states, _request_reinforcement_placement, _reserve_placement_kinds_for_unit, _reserve_proposal_kind, _request_placement_proposal_retry, _optional_proposal_context_string, _resolve_reinforcement_placement_submission, _reserve_arrival_distance_grants, _unit_for_reserve_state, _apply_valid_reinforcement_placement
    from warhammer40k_core.engine.phases.movement_transports import _request_disembark_placement, _resolve_disembark_placement_submission, _allowed_disembark_modes_for_placement_request, _resolve_combat_disembark_placement_submission, _disembark_candidates_for_movement_unit
    from warhammer40k_core.engine.phases.movement_placement_proposals import _parse_movement_proposal_submission_or_invalid, _parse_placement_proposal_submission_or_invalid, _proposal_payload_parse_failure, _key_error_field, _apply_placement_proposal_decision, _missing_disembark_proposal_field, _apply_valid_disembark, _apply_valid_combat_disembark
    from warhammer40k_core.engine.phases.movement_action_decisions import _request_movement_action, _apply_movement_action_decision, _decline_advance_move_grant_option, _advance_move_grant_option, _apply_advance_move_grant_decision, _assert_advance_move_grant_still_available, _record_movement_action_grant_effects, _movement_action_grant_unit_effect_target_ids, _movement_action_grant_effect_expiration, _resolve_pending_movement_action_after_grants, _resolve_pending_advance_action, _request_pending_movement_action_proposal, _request_movement_proposal, _forced_desperate_escape_sources_for_unit, _forced_desperate_escape_source_rule_ids_from_context, _request_movement_proposal_retry
    from warhammer40k_core.engine.phases.movement_fall_back_embark import _apply_desperate_escape_model_selection_decision, _apply_fall_back_result, _request_embark_after_move_or_complete_activation, _complete_activation_then_request_post_normal_disembark_if_available, _post_move_embark_options, _apply_embark_transport_selection_decision, _apply_valid_embark, _complete_movement_activation, _complete_movement_activation_with_record_ids, _maximum_model_distance_inches_from_witness
    from warhammer40k_core.engine.phases.movement_options_dice import FORCED_DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND, _mission_action_state_is_active_for_unit, _movement_action_options, _advance_roll_request_for_action, _roll_advance_dice, _record_advance_roll_resolved_event, _advance_roll_reroll_request, _dice_roll_manager_for_state, _advance_reroll_permission_for_unit, _roll_desperate_escape_dice, _resolve_forced_desperate_escape_battle_shock, _desperate_escape_model_selection_request, _desperate_escape_model_selection_options
    from warhammer40k_core.engine.phases.movement_resolvers import resolve_normal_move, resolve_advance_move, resolve_fall_back_move, _resolve_unit_move, _default_move_witness, _default_fall_back_witness, _movement_transition_batch, _fall_back_transition_batch, _normal_move_transition_batch, _movement_action_availability_result
    from warhammer40k_core.engine.phases.movement_geometry import _movement_action_availability_context, _enemy_engagement_model_ids_for_unit, _enemy_engaged_unit_ids_for_unit_placement, _desperate_escape_requirements_for_fall_back, _enemy_model_ids_crossed_by_witness, _sampled_witness_transit_poses, _interpolate_pose, _model_at_pose, _geometry_models_for_unit_placement, _friendly_geometry_models_for_path, _enemy_geometry_models_for_player, _friendly_vehicle_monster_model_ids, _enemy_vehicle_monster_model_ids_for_player, _unit_has_vehicle_or_monster_keyword, _unit_has_deep_strike_keyword, _canonical_keyword, _validate_ability_index_mapping, _ability_index_for_player, _validate_move_witness_matches_unit, _path_result_with_aircraft_violations, _normal_move_violation_code
    from warhammer40k_core.engine.phases.movement_validation import _movement_action_invalid_payload, assert_move_units_step_complete_for_reinforcements, _remaining_move_units_unit_ids, _normal_move_invalid_message, _unit_already_made_normal_move_this_phase, _ensure_movement_phase_state, _validate_movement_phase_state, _battlefield_scenario, _movement_unit_options, _active_player_id, movement_phase_action_kind_from_token, fall_back_mode_kind_from_token, movement_phase_step_kind_from_token, desperate_escape_requirement_reason_from_token, movement_mode_for_phase_action, _movement_mode_from_payload, _movement_mode_from_proposal_submission, _fall_back_mode_from_payload, _fall_back_mode_from_proposal_submission, _movement_action_option_id, _movement_action_label, _movement_modes_for_action_options, _unit_can_take_to_the_skies, _fall_back_modes_for_parameterized_option, _fall_back_result_with_mode, _fall_back_mode_violation_code, _model_movement_inches, _model_base_movement_inches, _model_movement_budget_inches, _movement_distance_modifier_inches, _movement_mode_for_action, _temporary_movement_keywords_for_unit, _movement_bonus_inches_for_unit, _effective_movement_keywords, _model_default_movement_distance_inches, _modified_movement_inches, _runtime_modifier_registry, _default_move_end_pose, _ruleset_descriptor_for_handler, _mission_setup_for_live_reinforcements, _objective_markers_for_state, _active_movement_selection, _ensure_transport_cargo_phase_states, _unit_instance_by_id, _unit_has_keyword, _transport_status_for_movement_action, _movement_completion_context_payload, _transport_operation_invalid_payload, _request_payload_for_result, _decision_payload_object, _payload_string, _payload_object, _payload_json_object, _identifier_list_from_json_object, _payload_positive_int, _optional_payload_path_witness, _payload_model_displacement_kind, _payload_transition_batch, _payload_json_array, _validate_json_object, _validate_movement_action_tuple, _validate_transport_restriction_override_tuple, _validate_path_validation_result_tuple, _validate_terrain_path_legality_result_tuple, _validate_desperate_escape_reason_tuple, _validate_desperate_escape_requirement_tuple, _validate_desperate_escape_roll_tuple, _validate_identifier_tuple, _validate_movement_distance_records, _validate_objective_marker_tuple, _validate_identifier, _validate_positive_int, _validate_non_negative_finite_number, _validate_bool
# fmt: on

__all__ = (
    "_action_result_from_proposal_request",
    "_advance_move_grants_from_context",
    "_apply_advance_move_grants",
    "_apply_advance_roll_reroll_decision",
    "_apply_desperate_escape_battle_shock_reroll_decision",
    "_apply_forced_desperate_escape_battle_shock_reroll_decision",
    "_apply_movement_proposal_decision",
    "_grant_ranged_weapon_keywords",
    "_reject_invalid_movement_resolution",
    "_reject_invalid_proposal",
    "_resolve_and_apply_advance_move",
    "_resume_desperate_escape_battle_shock_continuation",
    "_selected_advance_move_grant_hook_ids_from_context",
    "is_desperate_escape_battle_shock_reroll_request",
    "is_forced_desperate_escape_battle_shock_reroll_request",
)


def resolve_fall_back_witness(
    *,
    state: GameState,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    rules_unit: RulesUnitView,
    rules_unit_placement: RulesUnitPlacement,
    witness: PathWitness,
    proposal_request: MovementProposalRequest,
    movement_mode: MovementMode,
    fall_back_mode: FallBackModeKind,
    start_engaged_enemy_unit_ids: tuple[str, ...] | None,
    forced_desperate_escape_source_rule_ids: tuple[str, ...],
    runtime_modifier_registry: RuntimeModifierRegistry,
    ability_index: AbilityCatalogIndex,
) -> FallBackActionResult:
    from warhammer40k_core.engine.move_ability_choices import chosen_move_keywords
    from warhammer40k_core.engine.phases.movement_rules_units import (
        resolve_rules_unit_fall_back_move,
    )

    return resolve_rules_unit_fall_back_move(
        state=state,
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        rules_unit=rules_unit,
        before=rules_unit_placement,
        witness=witness,
        fall_back_mode=fall_back_mode,
        movement_mode=movement_mode,
        battle_round=state.battle_round,
        battle_shocked_unit_ids=tuple(state.battle_shocked_unit_ids),
        start_engaged_enemy_unit_ids=start_engaged_enemy_unit_ids,
        forced_desperate_escape_source_rule_ids=forced_desperate_escape_source_rule_ids,
        objective_markers=_objective_markers_for_state(state),
        movement_bonus_inches=_movement_bonus_inches_for_unit(
            state=state,
            player_id=proposal_request.actor_id,
            unit_instance_id=proposal_request.unit_instance_id,
        ),
        runtime_modifier_registry=runtime_modifier_registry,
        ability_index=ability_index,
        temporary_movement_keywords=(
            *chosen_move_keywords(proposal_request.context),
            *_temporary_movement_keywords_for_unit(
                state=state,
                player_id=proposal_request.actor_id,
                unit_instance_id=proposal_request.unit_instance_id,
            ),
        ),
    )


def _apply_movement_proposal_decision(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    advance_move_hooks: AdvanceMoveHookRegistry,
    advance_eligibility_hooks: AdvanceEligibilityHookRegistry,
    fall_back_hooks: FallBackEligibilityHookRegistry,
    ability_index: AbilityCatalogIndex,
    runtime_modifier_registry: RuntimeModifierRegistry,
    battle_shock_hooks: BattleShockHookRegistry,
) -> LifecycleStatus | None:
    _validate_movement_phase_state(state)
    active_player_id = _active_player_id(state)
    if result.actor_id != active_player_id:
        raise GameLifecycleError("Movement proposal actor must be the active player.")
    movement_state = state.movement_phase_state
    if movement_state is None or movement_state.active_selection is None:
        raise GameLifecycleError("Movement proposal requires active movement selection.")

    request = decisions.movement_request_for_result(result)
    parsed = _parse_movement_proposal_submission_or_invalid(
        state=state,
        request=request,
        result=result,
        decisions=decisions,
    )
    if isinstance(parsed, LifecycleStatus):
        return parsed
    proposal_request, submission = parsed
    proposal_validation = submission.validation_result_for_request(proposal_request)
    if not proposal_validation.is_valid:
        return _reject_invalid_proposal(
            state=state,
            result=result,
            proposal_validation=proposal_validation,
            message="Movement proposal does not match the pending request.",
        )

    if proposal_request.unit_instance_id != movement_state.active_selection.unit_instance_id:
        raise GameLifecycleError("Movement proposal unit must match active selection.")
    scenario = _battlefield_scenario(state)
    from warhammer40k_core.engine.phases.movement_rules_units import (
        replace_rules_unit_placement,
        representative_movement_placement,
        resolve_rules_unit_advance_move,
        resolve_rules_unit_normal_move,
        rules_unit_placement_for_movement,
    )

    rules_unit, rules_unit_placement = rules_unit_placement_for_movement(
        state=state,
        scenario=scenario,
        unit_instance_id=proposal_request.unit_instance_id,
    )
    action = movement_phase_action_kind_from_token(submission.movement_phase_action)
    from warhammer40k_core.engine.move_ability_choices import chosen_move_keywords

    proposal_keywords = chosen_move_keywords(proposal_request.context)
    source_selected_option_id = _payload_string(
        proposal_request.context or {},
        key="source_selected_option_id",
    )
    if action is MovementPhaseActionKind.NORMAL_MOVE:
        movement_mode = _movement_mode_from_proposal_submission(
            submission=submission,
            action=action,
        )
        resolution = resolve_rules_unit_normal_move(
            state=state,
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            rules_unit=rules_unit,
            before=rules_unit_placement,
            witness=submission.witness,
            movement_mode=movement_mode,
            objective_markers=_objective_markers_for_state(state),
            movement_bonus_inches=_movement_bonus_inches_for_unit(
                state=state,
                player_id=active_player_id,
                unit_instance_id=proposal_request.unit_instance_id,
            ),
            runtime_modifier_registry=runtime_modifier_registry,
            ability_index=ability_index,
            temporary_movement_keywords=(
                *proposal_keywords,
                *_temporary_movement_keywords_for_unit(
                    state=state,
                    player_id=active_player_id,
                    unit_instance_id=proposal_request.unit_instance_id,
                ),
            ),
        )
        decisions.commit_movement_result(result)
        if not resolution.is_valid:
            return _reject_invalid_movement_resolution(
                state=state,
                decisions=decisions,
                result=result,
                unit_instance_id=proposal_request.unit_instance_id,
                action=action,
                movement_payload=resolution.movement_payload,
                rollback_record=resolution.rollback_record,
                violation_code=_normal_move_violation_code(resolution),
                message=_normal_move_invalid_message(_normal_move_violation_code(resolution)),
                proposal_request=proposal_request,
            )
        transition_batch = resolution.transition_batch(before=rules_unit_placement)
        if type(resolution.attempted_placement) is not RulesUnitPlacement:
            raise GameLifecycleError("Normal Move rules-unit resolution lost grouped placement.")
        replace_rules_unit_placement(
            state=state,
            placement=resolution.attempted_placement,
        )
        return _request_embark_after_move_or_complete_activation(
            state=state,
            decisions=decisions,
            result=_action_result_from_proposal_request(
                proposal_request=proposal_request,
                actor_id=active_player_id,
                selected_option_id=source_selected_option_id,
                payload={
                    "movement_phase_action": MovementPhaseActionKind.NORMAL_MOVE.value,
                    "unit_instance_id": proposal_request.unit_instance_id,
                    "witness": validate_json_value(submission.witness.to_payload()),
                    **resolution.movement_payload,
                },
            ),
            action=MovementPhaseActionKind.NORMAL_MOVE,
            witness=submission.witness,
            movement_payload={
                **resolution.movement_payload,
                "proposal_request_id": proposal_request.request_id,
            },
            displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
            transition_batch=transition_batch,
            ruleset_descriptor=ruleset_descriptor,
            reaction_queue=reaction_queue,
            stratagem_index=stratagem_index,
        )

    if action is MovementPhaseActionKind.ADVANCE:
        movement_mode = _movement_mode_from_proposal_submission(
            submission=submission,
            action=action,
        )
        advance_roll_payload = _payload_object(proposal_request.context or {}, key="advance_roll")
        advance_roll = AdvanceRollResult.from_payload(
            cast(AdvanceRollResultPayload, advance_roll_payload)
        )
        advance_resolution = resolve_rules_unit_advance_move(
            state=state,
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            rules_unit=rules_unit,
            before=rules_unit_placement,
            witness=submission.witness,
            advance_roll=advance_roll,
            movement_mode=movement_mode,
            objective_markers=_objective_markers_for_state(state),
            movement_bonus_inches=_movement_bonus_inches_for_unit(
                state=state,
                player_id=active_player_id,
                unit_instance_id=proposal_request.unit_instance_id,
            ),
            runtime_modifier_registry=runtime_modifier_registry,
            ability_index=ability_index,
            temporary_movement_keywords=(
                *proposal_keywords,
                *_temporary_movement_keywords_for_unit(
                    state=state,
                    player_id=active_player_id,
                    unit_instance_id=proposal_request.unit_instance_id,
                ),
            ),
            ignores_vertical_distance=any(
                grant.ignores_vertical_distance
                for grant in _advance_move_grants_from_context(proposal_request.context or {})
            ),
        )
        decisions.commit_movement_result(result)
        if not advance_resolution.is_valid:
            violation_code = _normal_move_violation_code(advance_resolution)
            return _reject_invalid_movement_resolution(
                state=state,
                decisions=decisions,
                result=result,
                unit_instance_id=proposal_request.unit_instance_id,
                action=action,
                movement_payload=advance_resolution.movement_payload,
                rollback_record=advance_resolution.rollback_record,
                violation_code=violation_code,
                message=_normal_move_invalid_message(violation_code).replace(
                    "Normal Move",
                    "Advance",
                ),
                proposal_request=proposal_request,
            )
        transition_batch = advance_resolution.transition_batch(before=rules_unit_placement)
        if type(advance_resolution.attempted_placement) is not RulesUnitPlacement:
            raise GameLifecycleError("Advance rules-unit resolution lost grouped placement.")
        replace_rules_unit_placement(
            state=state,
            placement=advance_resolution.attempted_placement,
        )
        movement_dice_record = MovementDiceRecord(
            player_id=active_player_id,
            battle_round=state.battle_round,
            unit_instance_id=proposal_request.unit_instance_id,
            movement_phase_action=MovementPhaseActionKind.ADVANCE,
            advance_roll=advance_roll,
        )
        permission_grants = advance_eligibility_hooks.grants_for(
            AdvanceEligibilityContext(
                state=state,
                player_id=active_player_id,
                battle_round=state.battle_round,
                unit_instance_id=proposal_request.unit_instance_id,
                movement_request_id=proposal_request.request_id,
                movement_result_id=result.result_id,
            )
        )
        state.record_advanced_unit_state(
            AdvancedUnitState(
                player_id=active_player_id,
                battle_round=state.battle_round,
                unit_instance_id=proposal_request.unit_instance_id,
                movement_dice_record=movement_dice_record,
                can_shoot=any(grant.can_shoot for grant in permission_grants),
                can_declare_charge=any(grant.can_declare_charge for grant in permission_grants),
            )
        )
        if permission_grants:
            decisions.event_log.append(
                "advance_eligibility_hooks_resolved",
                {
                    "game_id": state.game_id,
                    "battle_round": state.battle_round,
                    "active_player_id": active_player_id,
                    "phase": BattlePhase.MOVEMENT.value,
                    "unit_instance_id": proposal_request.unit_instance_id,
                    "request_id": proposal_request.request_id,
                    "result_id": result.result_id,
                    "grants": [
                        validate_json_value(grant.to_payload()) for grant in permission_grants
                    ],
                },
            )
        advance_grants = _apply_advance_move_grants(
            state=state,
            decisions=decisions,
            registry=advance_move_hooks,
            player_id=active_player_id,
            unit_instance_id=proposal_request.unit_instance_id,
            proposal_request=proposal_request,
            proposal_result=result,
        )
        return _request_embark_after_move_or_complete_activation(
            state=state,
            decisions=decisions,
            result=_action_result_from_proposal_request(
                proposal_request=proposal_request,
                actor_id=active_player_id,
                selected_option_id=source_selected_option_id,
                payload={
                    "movement_phase_action": MovementPhaseActionKind.ADVANCE.value,
                    "unit_instance_id": proposal_request.unit_instance_id,
                    "witness": validate_json_value(submission.witness.to_payload()),
                    **advance_resolution.movement_payload,
                },
            ),
            action=MovementPhaseActionKind.ADVANCE,
            witness=submission.witness,
            movement_payload={
                **advance_resolution.movement_payload,
                "proposal_request_id": proposal_request.request_id,
                "advance_eligibility_grants": validate_json_value(
                    [grant.to_payload() for grant in permission_grants]
                ),
                "advance_move_grants": validate_json_value(
                    [grant.to_payload() for grant in advance_grants]
                ),
            },
            displacement_kind=ModelDisplacementKind.ADVANCE,
            transition_batch=transition_batch,
            ruleset_descriptor=ruleset_descriptor,
            reaction_queue=reaction_queue,
            stratagem_index=stratagem_index,
        )

    if action is MovementPhaseActionKind.FALL_BACK:
        movement_mode = _movement_mode_from_proposal_submission(
            submission=submission,
            action=action,
        )
        fall_back_mode = _fall_back_mode_from_proposal_submission(submission=submission)
        proposal_context = proposal_request.context or {}
        forced_desperate_escape_source_rule_ids = (
            _forced_desperate_escape_source_rule_ids_from_context(proposal_context)
        )
        forced_desperate_escape_sources = _forced_desperate_escape_sources_from_context(
            proposal_context
        )
        if bool(forced_desperate_escape_source_rule_ids) != bool(forced_desperate_escape_sources):
            raise GameLifecycleError(
                "Forced Desperate Escape source IDs and source payloads must both be present."
            )
        from warhammer40k_core.engine.catalog_desperate_escape import (
            forced_desperate_escape_rule_ids,
        )

        if (
            forced_desperate_escape_rule_ids(forced_desperate_escape_sources)
            != forced_desperate_escape_source_rule_ids
        ):
            raise GameLifecycleError("Forced Desperate Escape source payload IDs drift.")
        from warhammer40k_core.engine.phases.movement_escape_mortals import completed_escape_retry

        retry = completed_escape_retry(
            state=state,
            decisions=decisions,
            proposal=proposal_request,
            fall_back_mode=fall_back_mode,
        )
        fall_back_resolution = resolve_fall_back_witness(
            state=state,
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            rules_unit=rules_unit,
            rules_unit_placement=rules_unit_placement,
            witness=submission.witness,
            proposal_request=proposal_request,
            movement_mode=movement_mode,
            fall_back_mode=fall_back_mode,
            start_engaged_enemy_unit_ids=None
            if retry is None
            else retry.start_engaged_enemy_unit_ids,
            forced_desperate_escape_source_rule_ids=forced_desperate_escape_source_rule_ids,
            runtime_modifier_registry=runtime_modifier_registry,
            ability_index=ability_index,
        )
        fall_back_resolution = _fall_back_result_with_mode(
            resolution=fall_back_resolution,
            fall_back_mode=fall_back_mode,
        )
        if forced_desperate_escape_sources:
            fall_back_resolution = replace(
                fall_back_resolution,
                movement_payload={
                    **fall_back_resolution.movement_payload,
                    "forced_desperate_escape_sources": validate_json_value(
                        list(forced_desperate_escape_sources)
                    ),
                },
            )
        mode_violation_code = _fall_back_mode_violation_code(
            resolution=fall_back_resolution,
            fall_back_mode=fall_back_mode,
        )
        decisions.commit_movement_result(result)
        if mode_violation_code is not None:
            return _reject_invalid_movement_resolution(
                state=state,
                decisions=decisions,
                result=result,
                unit_instance_id=proposal_request.unit_instance_id,
                action=action,
                movement_payload=fall_back_resolution.movement_payload,
                rollback_record=fall_back_resolution.rollback_record,
                violation_code=mode_violation_code,
                message="Fall Back mode is not legal for the submitted movement path.",
                proposal_request=proposal_request,
                field="fall_back_mode",
            )
        if not fall_back_resolution.is_valid or (
            retry is not None and not fall_back_resolution.coherency_result.is_coherent
        ):
            violation_code = _normal_move_violation_code(fall_back_resolution)
            return _reject_invalid_movement_resolution(
                state=state,
                decisions=decisions,
                result=result,
                unit_instance_id=proposal_request.unit_instance_id,
                action=action,
                movement_payload=fall_back_resolution.movement_payload,
                rollback_record=fall_back_resolution.rollback_record,
                violation_code=violation_code,
                message=_normal_move_invalid_message(violation_code).replace(
                    "Normal Move",
                    "Fall Back",
                ),
                proposal_request=proposal_request,
            )
        fall_back_result = fall_back_resolution
        new_rolls: tuple[DesperateEscapeRoll, ...] = ()
        requirements = (
            fall_back_resolution.desperate_escape_requirements
            if retry is None
            else retry.untested_requirements(fall_back_resolution)
        )
        if fall_back_mode is FallBackModeKind.DESPERATE_ESCAPE and requirements:
            from warhammer40k_core.engine.desperate_escape_modifier_evaluation import (
                prepare_desperate_escape_modifiers,
            )
            from warhammer40k_core.engine.phases.movement_options_dice import (
                _desperate_escape_roll_modifiers,  # pyright: ignore[reportPrivateUsage]
            )

            pending = prepare_desperate_escape_modifiers(
                state=state,
                decisions=decisions,
                ability_index=ability_index,
                movement_proposal_result_id=result.result_id,
                requirements=requirements,
                modifiers=_desperate_escape_roll_modifiers(fall_back_resolution),
            )
            if pending is not None:
                return pending
            new_rolls = _roll_desperate_escape_dice(
                state=state,
                decisions=decisions,
                resolution=fall_back_resolution,
                movement_proposal_result_id=result.result_id,
                untested_requirements=requirements,
            )
        if retry is not None:
            fall_back_result = retry.with_new_rolls(fall_back_resolution, new_rolls)
        elif new_rolls:
            fall_back_result = FallBackActionResult.with_desperate_escape_rolls(
                resolution=fall_back_resolution,
                desperate_escape_rolls=new_rolls,
            )
        action_result = _action_result_from_proposal_request(
            proposal_request=proposal_request,
            actor_id=active_player_id,
            selected_option_id=source_selected_option_id,
            payload={
                "movement_phase_action": MovementPhaseActionKind.FALL_BACK.value,
                "unit_instance_id": proposal_request.unit_instance_id,
                "witness": validate_json_value(submission.witness.to_payload()),
                **fall_back_result.movement_payload,
            },
        )
        if retry is not None:
            newly_failed = frozenset(
                roll.requirement.model_instance_id for roll in new_rolls if roll.is_failed
            )
            if newly_failed:
                from warhammer40k_core.engine.desperate_escape_mortal_wounds import (
                    begin_escape_mortals,
                )

                return begin_escape_mortals(
                    state=state,
                    decisions=decisions,
                    fall_back_result=fall_back_result,
                    action_result=action_result,
                    movement_proposal_request_id=proposal_request.request_id,
                    newly_failed_model_ids=newly_failed,
                )
            retry_resolution = (
                fall_back_result
                if retry.application is None
                else replace(
                    fall_back_result,
                    movement_payload={
                        **fall_back_result.movement_payload,
                        "desperate_escape_mortal_application_id": retry.packet_id,
                    },
                )
            )
            return _apply_fall_back_result(
                state=state,
                decisions=decisions,
                result=_action_result_from_proposal_request(
                    proposal_request=proposal_request,
                    actor_id=active_player_id,
                    selected_option_id=source_selected_option_id,
                    payload={
                        "movement_phase_action": action.value,
                        "unit_instance_id": proposal_request.unit_instance_id,
                        "witness": validate_json_value(submission.witness.to_payload()),
                        **retry_resolution.movement_payload,
                    },
                ),
                destruction_source_result_id=None,
                unit_placement=rules_unit_placement,
                fall_back_result=retry_resolution,
                destroyed_model_ids=()
                if retry.application is None
                else tuple(
                    row.model_instance_id for row in retry.application.applications if row.destroyed
                ),
                mortal_wound_application=retry.application,
                movement_proposal_request_id=proposal_request.request_id,
                ruleset_descriptor=ruleset_descriptor,
                reaction_queue=reaction_queue,
                stratagem_index=stratagem_index,
                fall_back_hooks=fall_back_hooks,
                battle_shock_hooks=battle_shock_hooks,
                ability_index=ability_index,
                runtime_modifier_registry=runtime_modifier_registry,
            )
        if fall_back_mode is FallBackModeKind.DESPERATE_ESCAPE and any(
            source.get(BATTLE_SHOCK_TIMING) != AFTER_MOVE
            for source in forced_desperate_escape_sources
        ):
            begin_desperate_escape_battle_shock_continuation(
                state=state,
                continuation=PendingDesperateEscapeBattleShockContinuation(
                    source_kind=(DesperateEscapeBattleShockContinuationSourceKind.FORCED_PRE_MOVE),
                    continuation_phase=(
                        DesperateEscapeBattleShockContinuationPhase.AWAITING_BATTLE_SHOCK
                    ),
                    canonical_unit_instance_id=fall_back_result.unit_instance_id,
                    movement_proposal_request_id=proposal_request.request_id,
                    action_result=action_result,
                    fall_back_result=fall_back_result,
                    fall_back_applied_event_id=None,
                    movement_payload=None,
                    transition_batch=None,
                    battle_shock_request_id=(
                        f"forced-desperate-escape:{state.battle_round:02d}:"
                        f"{fall_back_result.unit_instance_id}"
                    ),
                ),
            )
            battle_shock_status = _resolve_forced_desperate_escape_battle_shock(
                state=state,
                decisions=decisions,
                resolution=fall_back_result,
                action_result=action_result,
                battle_shock_hooks=battle_shock_hooks,
                ability_index=ability_index,
                runtime_modifier_registry=runtime_modifier_registry,
                movement_proposal_request_id=proposal_request.request_id,
            )
            if battle_shock_status is not None:
                return battle_shock_status
        return _continue_desperate_escape_fall_back(
            state=state,
            decisions=decisions,
            fall_back_result=fall_back_result,
            action_result=action_result,
            unit_placement=rules_unit_placement,
            movement_proposal_request_id=proposal_request.request_id,
            ruleset_descriptor=ruleset_descriptor,
            reaction_queue=reaction_queue,
            stratagem_index=stratagem_index,
            fall_back_hooks=fall_back_hooks,
            battle_shock_hooks=battle_shock_hooks,
            ability_index=ability_index,
            runtime_modifier_registry=runtime_modifier_registry,
        )

    raise GameLifecycleError("Unsupported movement proposal action.")


def _forced_desperate_escape_sources_from_context(
    context: dict[str, JsonValue],
) -> tuple[dict[str, JsonValue], ...]:
    value = context.get("forced_desperate_escape_sources")
    if value is None:
        return ()
    if not isinstance(value, list) or not value:
        raise GameLifecycleError(
            "forced_desperate_escape_sources must be a non-empty list when present."
        )
    sources: list[dict[str, JsonValue]] = []
    for raw_source in value:
        if not isinstance(raw_source, dict):
            raise GameLifecycleError("forced_desperate_escape_sources must contain objects.")
        source = raw_source
        source_rule_id = source.get("source_rule_id")
        if type(source_rule_id) is not str:
            raise GameLifecycleError("forced_desperate_escape_sources require source_rule_id.")
        _validate_identifier("forced_desperate_escape_source_rule_id", source_rule_id)
        sources.append(source)
    return tuple(sources)


def is_forced_desperate_escape_battle_shock_reroll_request(
    request: DecisionRequest,
) -> bool:
    return is_battle_shock_reroll_request(
        request,
        source_kind=FORCED_DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND,
    )


def is_desperate_escape_battle_shock_reroll_request(
    request: DecisionRequest,
) -> bool:
    return is_battle_shock_reroll_request(
        request,
        source_kind=DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND,
    )


def _apply_desperate_escape_battle_shock_reroll_decision(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    battle_shock_hooks: BattleShockHookRegistry,
) -> LifecycleStatus | None:
    battle_shock_resolution = apply_battle_shock_reroll_resolution_decision(
        state=state,
        decisions=decisions,
        result=result,
        battle_shock_hooks=battle_shock_hooks,
        expected_source_kind=DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND,
        expected_passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
    )
    resolved_payload = battle_shock_resolution.resolved_payload
    if resolved_payload is None:
        raise GameLifecycleError("Desperate Escape Battle-shock reroll did not resolve.")
    continuation = pending_desperate_escape_battle_shock_continuation(state)
    status = record_desperate_escape_battle_shock_resolution(
        state=state,
        decisions=decisions,
        battle_shock_hooks=battle_shock_hooks,
        resolution=battle_shock_resolution,
        reroll_result_id=result.result_id,
    )
    if status is not None:
        return status
    fall_back_result = continuation.fall_back_result
    action_result = continuation.action_result
    return _request_embark_after_move_or_complete_activation(
        state=state,
        decisions=decisions,
        result=action_result,
        action=MovementPhaseActionKind.FALL_BACK,
        witness=fall_back_result.witness,
        movement_payload=_required_continuation_movement_payload(continuation),
        displacement_kind=ModelDisplacementKind.FALL_BACK,
        transition_batch=_required_continuation_transition_batch(continuation),
        ruleset_descriptor=ruleset_descriptor,
        reaction_queue=reaction_queue,
        stratagem_index=stratagem_index,
        fall_back_applied_event_id=continuation.fall_back_applied_event_id,
    )


def _apply_forced_desperate_escape_battle_shock_reroll_decision(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    fall_back_hooks: FallBackEligibilityHookRegistry,
    battle_shock_hooks: BattleShockHookRegistry,
    ability_index: AbilityCatalogIndex,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> LifecycleStatus | None:
    battle_shock_resolution = apply_battle_shock_reroll_resolution_decision(
        state=state,
        decisions=decisions,
        result=result,
        battle_shock_hooks=battle_shock_hooks,
        expected_source_kind=FORCED_DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_KIND,
        expected_passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
    )
    resolved_payload = battle_shock_resolution.resolved_payload
    if resolved_payload is None:
        raise GameLifecycleError("Forced Desperate Escape Battle-shock reroll did not resolve.")
    continuation = pending_desperate_escape_battle_shock_continuation(state)
    status = record_desperate_escape_battle_shock_resolution(
        state=state,
        decisions=decisions,
        battle_shock_hooks=battle_shock_hooks,
        resolution=battle_shock_resolution,
        reroll_result_id=result.result_id,
    )
    if status is not None:
        return status
    fall_back_result = continuation.fall_back_result
    action_result = continuation.action_result
    movement_proposal_request_id = continuation.movement_proposal_request_id
    scenario = _battlefield_scenario(state)
    from warhammer40k_core.engine.phases.movement_rules_units import (
        rules_unit_placement_for_movement,
    )

    _rules_unit, unit_placement = rules_unit_placement_for_movement(
        state=state,
        scenario=scenario,
        unit_instance_id=fall_back_result.unit_instance_id,
    )
    return _continue_desperate_escape_fall_back(
        state=state,
        decisions=decisions,
        fall_back_result=fall_back_result,
        action_result=action_result,
        unit_placement=unit_placement,
        movement_proposal_request_id=movement_proposal_request_id,
        ruleset_descriptor=ruleset_descriptor,
        reaction_queue=reaction_queue,
        stratagem_index=stratagem_index,
        fall_back_hooks=fall_back_hooks,
        battle_shock_hooks=battle_shock_hooks,
        ability_index=ability_index,
        runtime_modifier_registry=runtime_modifier_registry,
    )


def _resume_desperate_escape_battle_shock_continuation(
    *,
    state: GameState,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    fall_back_hooks: FallBackEligibilityHookRegistry,
    battle_shock_hooks: BattleShockHookRegistry,
    ability_index: AbilityCatalogIndex,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> LifecycleStatus | None:
    continuation = pending_desperate_escape_battle_shock_continuation(state)
    if decisions.queue.pending_requests:
        raise GameLifecycleError(
            "Desperate Escape Battle-shock continuation cannot resume before its queue closes."
        )
    validate_pending_desperate_escape_battle_shock_continuation(
        state=state,
        decisions=decisions,
        battle_shock_hooks=battle_shock_hooks,
        require_pending_request=False,
    )
    complete_desperate_escape_battle_shock_continuation(state=state)
    if continuation.source_kind is (
        DesperateEscapeBattleShockContinuationSourceKind.VOLUNTARY_POST_MOVE
    ):
        return _request_embark_after_move_or_complete_activation(
            state=state,
            decisions=decisions,
            result=continuation.action_result,
            action=MovementPhaseActionKind.FALL_BACK,
            witness=continuation.fall_back_result.witness,
            movement_payload=_required_continuation_movement_payload(continuation),
            displacement_kind=ModelDisplacementKind.FALL_BACK,
            transition_batch=_required_continuation_transition_batch(continuation),
            ruleset_descriptor=ruleset_descriptor,
            reaction_queue=reaction_queue,
            stratagem_index=stratagem_index,
            fall_back_applied_event_id=continuation.fall_back_applied_event_id,
        )
    reconciliation = reconcile_rules_unit_identity(
        state=state,
        unit_instance_id=continuation.canonical_unit_instance_id,
    )
    if reconciliation.placed_surviving_unit_instance_ids != (
        continuation.canonical_unit_instance_id,
    ):
        _complete_movement_activation(
            state=state,
            decisions=decisions,
            result=continuation.action_result,
            action=MovementPhaseActionKind.FALL_BACK,
            witness=None,
            movement_payload={
                **continuation.fall_back_result.movement_payload,
                "movement_inches": 0,
                "model_movements": [],
                "battle_shock_outcome_prevented_fall_back": True,
                "rules_unit_identity_reconciliation": validate_json_value(
                    reconciliation.to_payload()
                ),
            },
        )
        return None
    from warhammer40k_core.engine.phases.movement_rules_units import (
        rules_unit_placement_for_movement,
    )

    _rules_unit, unit_placement = rules_unit_placement_for_movement(
        state=state,
        scenario=_battlefield_scenario(state),
        unit_instance_id=continuation.canonical_unit_instance_id,
    )
    return _continue_desperate_escape_fall_back(
        state=state,
        decisions=decisions,
        fall_back_result=continuation.fall_back_result,
        action_result=continuation.action_result,
        unit_placement=unit_placement,
        movement_proposal_request_id=continuation.movement_proposal_request_id,
        ruleset_descriptor=ruleset_descriptor,
        reaction_queue=reaction_queue,
        stratagem_index=stratagem_index,
        fall_back_hooks=fall_back_hooks,
        battle_shock_hooks=battle_shock_hooks,
        ability_index=ability_index,
        runtime_modifier_registry=runtime_modifier_registry,
    )


def _required_continuation_movement_payload(
    continuation: PendingDesperateEscapeBattleShockContinuation,
) -> dict[str, JsonValue]:
    movement_payload = continuation.movement_payload
    if movement_payload is None:
        raise GameLifecycleError("Post-move Desperate Escape continuation lost movement payload.")
    return movement_payload


def _required_continuation_transition_batch(
    continuation: PendingDesperateEscapeBattleShockContinuation,
) -> BattlefieldTransitionBatch:
    transition_batch = continuation.transition_batch
    if transition_batch is None:
        raise GameLifecycleError("Post-move Desperate Escape continuation lost transition batch.")
    return transition_batch


def _continue_desperate_escape_fall_back(
    *,
    state: GameState,
    decisions: DecisionController,
    fall_back_result: FallBackActionResult,
    action_result: DecisionResult,
    unit_placement: UnitPlacement | RulesUnitPlacement,
    movement_proposal_request_id: str,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    fall_back_hooks: FallBackEligibilityHookRegistry,
    battle_shock_hooks: BattleShockHookRegistry,
    ability_index: AbilityCatalogIndex,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> LifecycleStatus | None:
    if fall_back_result.failed_desperate_escape_rolls:
        from warhammer40k_core.engine.desperate_escape_mortal_wounds import begin_escape_mortals

        return begin_escape_mortals(
            state=state,
            decisions=decisions,
            fall_back_result=fall_back_result,
            action_result=action_result,
            movement_proposal_request_id=movement_proposal_request_id,
        )
    return _apply_fall_back_result(
        state=state,
        decisions=decisions,
        result=action_result,
        destruction_source_result_id=None,
        unit_placement=unit_placement,
        fall_back_result=fall_back_result,
        destroyed_model_ids=(),
        movement_proposal_request_id=movement_proposal_request_id,
        ruleset_descriptor=ruleset_descriptor,
        reaction_queue=reaction_queue,
        stratagem_index=stratagem_index,
        fall_back_hooks=fall_back_hooks,
        battle_shock_hooks=battle_shock_hooks,
        ability_index=ability_index,
        runtime_modifier_registry=runtime_modifier_registry,
    )


def _action_result_from_proposal_request(
    *,
    proposal_request: MovementProposalRequest,
    actor_id: str,
    selected_option_id: str,
    payload: JsonValue,
) -> DecisionResult:
    return DecisionResult(
        result_id=proposal_request.source_decision_result_id,
        request_id=proposal_request.source_decision_request_id,
        decision_type=SELECT_MOVEMENT_ACTION_DECISION_TYPE,
        actor_id=actor_id,
        selected_option_id=selected_option_id,
        payload=validate_json_value(payload),
    )


def _reject_invalid_movement_resolution(
    *,
    state: GameState,
    decisions: DecisionController,
    result: DecisionResult,
    unit_instance_id: str,
    action: MovementPhaseActionKind,
    movement_payload: dict[str, JsonValue],
    rollback_record: MovementRollbackRecord | None,
    violation_code: str,
    message: str,
    proposal_request: MovementProposalRequest,
    field: str = "witness",
) -> LifecycleStatus:
    proposal_validation = ProposalValidationResult.invalid(
        proposal_request_id=proposal_request.request_id,
        proposal_kind=proposal_request.proposal_kind,
        violation_code=violation_code,
        message=message,
        field=field,
    )
    invalid_payload = _movement_action_invalid_payload(
        state=state,
        active_player_id=_active_player_id(state),
        unit_instance_id=unit_instance_id,
        action=action,
        result=result,
        violation_code=violation_code,
        movement_payload={
            **movement_payload,
            "proposal_request_id": proposal_request.request_id,
            "proposal_validation": validate_json_value(proposal_validation.to_payload()),
        },
        rollback_record=rollback_record,
    )
    decisions.event_log.append("movement_proposal_invalid", invalid_payload)
    retry_request = _request_movement_proposal_retry(
        state=state,
        decisions=decisions,
        proposal_request=proposal_request,
        rejected_result=result,
    )
    return LifecycleStatus.invalid(
        stage=GameLifecycleStage.BATTLE,
        message=message,
        payload={
            "phase": BattlePhase.MOVEMENT.value,
            "phase_body_status": "movement_proposal_invalid",
            "battle_round": state.battle_round,
            "active_player_id": _active_player_id(state),
            "unit_instance_id": unit_instance_id,
            "movement_phase_action": action.value,
            "violation_code": violation_code,
            "next_request_id": retry_request.request_id,
            "proposal_validation": validate_json_value(proposal_validation.to_payload()),
        },
    )


def _apply_advance_roll_reroll_decision(
    *,
    state: GameState,
    result: DecisionResult,
    decisions: DecisionController,
    ruleset_descriptor: RulesetDescriptor,
    reaction_queue: ReactionQueue | None,
    stratagem_index: StratagemCatalogIndex | None,
    cost_modifiers: StratagemCostModifierRegistry,
) -> LifecycleStatus | None:
    _validate_movement_phase_state(state)
    active_player_id = _active_player_id(state)
    if result.actor_id != active_player_id:
        raise GameLifecycleError("Advance reroll actor must be the active player.")
    movement_state = state.movement_phase_state
    if movement_state is None or movement_state.active_selection is None:
        raise GameLifecycleError("Advance reroll requires active movement selection.")

    record = decisions.record_for_result(result)
    request_payload = _decision_payload_object(record.request.payload)
    context_payload = _payload_object(request_payload, key="movement_context")
    if _payload_string(context_payload, key="movement_phase_action") != (
        MovementPhaseActionKind.ADVANCE.value
    ):
        raise GameLifecycleError("Advance reroll request context must be for Advance.")
    unit_instance_id = _payload_string(context_payload, key="unit_instance_id")
    if unit_instance_id != movement_state.active_selection.unit_instance_id:
        raise GameLifecycleError("Advance reroll unit must match active movement selection.")
    action_request_id = _payload_string(context_payload, key="action_request_id")
    action_result_id = _payload_string(context_payload, key="action_result_id")
    initial_roll_payload = _payload_object(context_payload, key="advance_roll_state")
    advance_request_payload = _payload_object(context_payload, key="advance_roll_request")
    advance_request = AdvanceRollRequest.from_payload(
        cast(AdvanceRollRequestPayload, advance_request_payload)
    )
    initial_roll_state = DiceRollState.from_payload(
        cast(DiceRollStatePayload, initial_roll_payload)
    )
    from warhammer40k_core.engine.paid_advance_reroll import (
        is_paid_advance_reroll_request,
        paid_advance_reroll_authority,
        request_paid_advance_reroll_if_available,
    )
    from warhammer40k_core.engine.paid_rerolls import apply_paid_reroll

    if is_paid_advance_reroll_request(record.request):
        offer = paid_advance_reroll_authority(
            state=state, decisions=decisions, request=record.request
        )
        rerolled_state = apply_paid_reroll(
            state=state, decisions=decisions, offer=offer, record=record
        )
    else:
        dice_manager = _dice_roll_manager_for_state(state=state, decisions=decisions)
        rerolled_state = dice_manager.resolve_reroll(
            initial_roll_state,
            request=record.request,
            result=result,
            record_decision=False,
        )
        if not rerolled_state.rerolls:
            paid_status = request_paid_advance_reroll_if_available(
                state=state, decisions=decisions, roll=rerolled_state, context=context_payload
            )
            if paid_status is not None:
                return paid_status
    advance_roll = AdvanceRollResult.from_roll_state(
        request=advance_request,
        roll_state=rerolled_state,
    )
    movement_mode = _movement_mode_from_payload(
        payload=context_payload,
        action=MovementPhaseActionKind.ADVANCE,
    )
    action_result = DecisionResult(
        result_id=action_result_id,
        request_id=action_request_id,
        decision_type=SELECT_MOVEMENT_ACTION_DECISION_TYPE,
        actor_id=active_player_id,
        selected_option_id=_payload_string(context_payload, key="action_selected_option_id"),
        payload={
            "movement_phase_action": MovementPhaseActionKind.ADVANCE.value,
            "unit_instance_id": unit_instance_id,
            "movement_mode": movement_mode.value,
        },
    )
    return _resolve_and_apply_advance_move(
        state=state,
        decisions=decisions,
        result=action_result,
        ruleset_descriptor=ruleset_descriptor,
        unit_instance_id=unit_instance_id,
        advance_roll=advance_roll,
        movement_mode=movement_mode,
        selected_advance_move_grants=_advance_move_grants_from_context(context_payload),
        reaction_queue=reaction_queue,
        stratagem_index=stratagem_index,
        cost_modifiers=cost_modifiers,
    )


def _resolve_and_apply_advance_move(
    *,
    state: GameState,
    decisions: DecisionController,
    result: DecisionResult,
    ruleset_descriptor: RulesetDescriptor,
    unit_instance_id: str,
    advance_roll: AdvanceRollResult,
    movement_mode: MovementMode,
    selected_advance_move_grants: tuple[AdvanceMoveGrant, ...],
    reaction_queue: ReactionQueue | None = None,
    stratagem_index: StratagemCatalogIndex | None = None,
    cost_modifiers: StratagemCostModifierRegistry | None = None,
) -> LifecycleStatus | None:
    _record_advance_roll_resolved_event(
        state=state,
        decisions=decisions,
        advance_roll=advance_roll,
    )
    context: dict[str, JsonValue] = {
        "advance_roll": validate_json_value(advance_roll.to_payload()),
        "movement_mode": movement_mode.value,
        "selected_movement_action_grant_hook_ids": [
            grant.hook_id for grant in selected_advance_move_grants
        ],
        "selected_movement_action_grants": validate_json_value(
            [grant.to_payload() for grant in selected_advance_move_grants]
        ),
    }
    if stratagem_index is not None:
        from warhammer40k_core.engine.stratagems_requests import (
            request_post_roll_movement_stratagem,
        )

        status = request_post_roll_movement_stratagem(
            state=state,
            decisions=decisions,
            stratagem_index=stratagem_index,
            cost_modifiers=cost_modifiers,
            phase=BattlePhase.MOVEMENT,
            player_id=_active_player_id(state),
            action_id=result.result_id,
        )
        if status is not None:
            selection = _active_movement_selection(state)
            decisions.event_log.append(
                "advance_post_roll_proposal_deferred",
                {
                    "selection_id": selection.request_id,
                    "unit_instance_id": unit_instance_id,
                    "source_decision_request_id": result.request_id,
                    "source_decision_result_id": result.result_id,
                    "proposal_context": context,
                },
            )
            return status
    return _request_movement_proposal(
        state=state,
        decisions=decisions,
        result=result,
        unit_instance_id=unit_instance_id,
        action=MovementPhaseActionKind.ADVANCE,
        proposal_kind=ProposalKind.ADVANCE,
        context=context,
    )


def resume_advance_move_after_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    selection: MovementUnitSelection,
    stratagem_index: StratagemCatalogIndex,
) -> LifecycleStatus | None:
    """Resume the native proposal from its original settled Advance, never a new roll."""
    from warhammer40k_core.engine.stratagems_requests import post_roll_movement_stratagem_records

    if not post_roll_movement_stratagem_records(stratagem_index, BattlePhase.MOVEMENT):
        return None
    for event in reversed(decisions.event_log.records):
        if event.event_type in {"movement_unit_selected", "movement_proposal_requested"}:
            return None
        if event.event_type != "advance_post_roll_proposal_deferred":
            continue
        payload = _decision_payload_object(event.payload)
        if payload.get("selection_id") != selection.request_id:
            return None
        unit_id = _payload_string(payload, key="unit_instance_id")
        request_id = _payload_string(payload, key="source_decision_request_id")
        result_id = _payload_string(payload, key="source_decision_result_id")
        matches = tuple(
            record.result
            for record in decisions.records
            if record.request.request_id == request_id and record.result.result_id == result_id
        )
        if len(matches) != 1 or unit_id != selection.unit_instance_id:
            raise GameLifecycleError("Deferred Advance proposal lost its original action.")
        (result,) = matches
        action_payload = _decision_payload_object(result.payload)
        if (
            result.actor_id != selection.player_id
            or result.decision_type != SELECT_MOVEMENT_ACTION_DECISION_TYPE
            or action_payload.get("unit_instance_id") != unit_id
            or action_payload.get("movement_phase_action") != MovementPhaseActionKind.ADVANCE.value
        ):
            raise GameLifecycleError("Deferred Advance proposal source action drifted.")
        return _request_movement_proposal(
            state=state,
            decisions=decisions,
            result=result,
            unit_instance_id=unit_id,
            action=MovementPhaseActionKind.ADVANCE,
            proposal_kind=ProposalKind.ADVANCE,
            context=_payload_json_object(payload, key="proposal_context"),
        )
    return None


def _advance_move_grants_from_context(
    context: dict[str, JsonValue],
) -> tuple[AdvanceMoveGrant, ...]:
    value = context.get("selected_movement_action_grants")
    if value is None:
        return ()
    if not isinstance(value, list):
        raise GameLifecycleError("selected_movement_action_grants must be a list.")
    grants: list[AdvanceMoveGrant] = []
    seen_hook_ids: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise GameLifecycleError("selected_movement_action_grants must contain objects.")
        grant = AdvanceMoveGrant.from_payload(cast(AdvanceMoveGrantPayload, item))
        if grant.hook_id in seen_hook_ids:
            raise GameLifecycleError("selected_movement_action_grants must not contain duplicates.")
        seen_hook_ids.add(grant.hook_id)
        grants.append(grant)
    return tuple(sorted(grants, key=lambda grant: grant.hook_id))


def _selected_advance_move_grant_hook_ids_from_context(
    context: dict[str, JsonValue],
) -> tuple[str, ...]:
    value = context.get("selected_movement_action_grant_hook_ids")
    if value is None:
        return ()
    if not isinstance(value, list):
        raise GameLifecycleError("selected_movement_action_grant_hook_ids must be a list.")
    hook_ids: list[str] = []
    for item in value:
        if type(item) is not str:
            raise GameLifecycleError("selected_movement_action_grant_hook_ids must be strings.")
        hook_ids.append(item)
    return tuple(
        sorted(
            _validate_identifier_tuple(
                "selected_movement_action_grant_hook_ids",
                tuple(hook_ids),
            )
        )
    )


def _apply_advance_move_grants(
    *,
    state: GameState,
    decisions: DecisionController,
    registry: AdvanceMoveHookRegistry,
    player_id: str,
    unit_instance_id: str,
    proposal_request: MovementProposalRequest,
    proposal_result: DecisionResult,
) -> tuple[AdvanceMoveGrant, ...]:
    if type(registry) is not AdvanceMoveHookRegistry:
        raise GameLifecycleError("Advance grants require an AdvanceMoveHookRegistry.")
    if type(proposal_request) is not MovementProposalRequest:
        raise GameLifecycleError("Advance grants require a MovementProposalRequest.")
    if type(proposal_result) is not DecisionResult:
        raise GameLifecycleError("Advance grants require a DecisionResult.")
    grants = _advance_move_grants_from_context(proposal_request.context or {})
    if not grants:
        return ()
    selected_hook_ids = _selected_advance_move_grant_hook_ids_from_context(
        proposal_request.context or {}
    )
    if selected_hook_ids != tuple(grant.hook_id for grant in grants):
        raise GameLifecycleError("Advance move grant context hook IDs drift.")
    for grant in grants:
        _grant_ranged_weapon_keywords(grant)
    decisions.event_log.append(
        "advance_move_hooks_resolved",
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": player_id,
            "phase": BattlePhase.MOVEMENT.value,
            "unit_instance_id": unit_instance_id,
            "proposal_request_id": proposal_request.request_id,
            "proposal_result_id": proposal_result.result_id,
            "grants": validate_json_value([grant.to_payload() for grant in grants]),
            "persisting_effects": [],
        },
    )
    return grants


def _grant_ranged_weapon_keywords(grant: AdvanceMoveGrant) -> tuple[WeaponKeyword, ...]:
    if type(grant) is not AdvanceMoveGrant:
        raise GameLifecycleError("Advance grant keyword conversion requires a grant.")
    keywords: list[WeaponKeyword] = []
    for raw_keyword in grant.granted_ranged_weapon_keywords:
        if raw_keyword == WeaponKeyword.ASSAULT.value:
            keywords.append(WeaponKeyword.ASSAULT)
            continue
        raise GameLifecycleError("Advance grant contains unsupported ranged weapon keyword.")
    return tuple(sorted(keywords, key=lambda keyword: keyword.value))
