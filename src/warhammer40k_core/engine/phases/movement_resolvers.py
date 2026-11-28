# ruff: noqa: E501,F401,F403,F405,I001
# pyright: reportUnusedImport=false
from __future__ import annotations

from warhammer40k_core.engine.model_movement_permission import (
    model_movement_path_context,
    model_movement_terrain_context,
)

from warhammer40k_core.core.attributes import CharacteristicValue
from warhammer40k_core.engine.aircraft import AircraftMovementViolationCode
from warhammer40k_core.engine.base_contact_authority import (
    contact_query_for_move,
    contacts_for_validated_move,
)
from warhammer40k_core.engine.movement_budget_modifiers import model_movement_characteristic

from typing import TYPE_CHECKING

from warhammer40k_core.engine.phases.movement_imports import *
from warhammer40k_core.engine.desperate_escape import (
    DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_RULE_ID,
    FALL_BACK_SELECTING_MODES_SOURCE_RULE_ID,
)
from warhammer40k_core.engine.phases.movement_model import *
from warhammer40k_core.engine.phases.movement_state import *
from warhammer40k_core.engine.phases.movement_handler import *
from warhammer40k_core.engine.phases.movement_reactions import *
from warhammer40k_core.engine.phases.movement_reinforcements import *
from warhammer40k_core.engine.phases.movement_transports import *
from warhammer40k_core.engine.phases.movement_placement_proposals import *
from warhammer40k_core.engine.phases.movement_action_decisions import *
from warhammer40k_core.engine.phases.movement_resolution_flow import *
from warhammer40k_core.engine.phases.movement_fall_back_embark import *
from warhammer40k_core.engine.phases.movement_options_dice import *
from warhammer40k_core.engine.phases.movement_geometry import (
    _enemy_model_ids_with_keyword_any_for_player,
    _friendly_model_ids_with_keyword_any,
)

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
    from warhammer40k_core.engine.phases.movement_resolution_flow import _apply_movement_proposal_decision, _action_result_from_proposal_request, _reject_invalid_proposal, _reject_invalid_movement_resolution, _apply_advance_roll_reroll_decision, _resolve_and_apply_advance_move, _advance_move_grants_from_context, _selected_advance_move_grant_hook_ids_from_context, _apply_advance_move_grants, _grant_ranged_weapon_keywords
    from warhammer40k_core.engine.phases.movement_fall_back_embark import _apply_desperate_escape_model_selection_decision, _apply_fall_back_result, _request_embark_after_move_or_complete_activation, _complete_activation_then_request_post_normal_disembark_if_available, _post_move_embark_options, _apply_embark_transport_selection_decision, _apply_valid_embark, _complete_movement_activation, _complete_movement_activation_with_record_ids, _maximum_model_distance_inches_from_witness
    from warhammer40k_core.engine.phases.movement_options_dice import _mission_action_state_is_active_for_unit, _movement_action_options, _advance_roll_request_for_action, _roll_advance_dice, _record_advance_roll_resolved_event, _advance_roll_reroll_request, _dice_roll_manager_for_state, _advance_reroll_permission_for_unit, _roll_desperate_escape_dice, _desperate_escape_model_selection_request, _desperate_escape_model_selection_options
    from warhammer40k_core.engine.phases.movement_geometry import _movement_action_availability_context, _enemy_engagement_model_ids_for_unit, _enemy_engaged_unit_ids_for_unit_placement, _desperate_escape_requirements_for_fall_back, _enemy_model_ids_crossed_by_witness, _sampled_witness_transit_poses, _interpolate_pose, _model_at_pose, _geometry_models_for_unit_placement, _friendly_geometry_models_for_path, _enemy_geometry_models_for_player, _friendly_vehicle_monster_model_ids, _enemy_vehicle_monster_model_ids_for_player, _unit_has_vehicle_or_monster_keyword, _unit_has_deep_strike_keyword, _canonical_keyword, _validate_ability_index_mapping, _ability_index_for_player, _validate_move_witness_matches_unit, _path_result_with_aircraft_violations, _normal_move_violation_code
    from warhammer40k_core.engine.phases.movement_validation import _movement_action_invalid_payload, assert_move_units_step_complete_for_reinforcements, _remaining_move_units_unit_ids, _normal_move_invalid_message, _ensure_movement_phase_state, _validate_movement_phase_state, _battlefield_scenario, _movement_unit_options, _active_player_id, movement_phase_action_kind_from_token, fall_back_mode_kind_from_token, movement_phase_step_kind_from_token, desperate_escape_requirement_reason_from_token, movement_mode_for_phase_action, _movement_mode_from_payload, _movement_mode_from_proposal_submission, _fall_back_mode_from_payload, _fall_back_mode_from_proposal_submission, _movement_action_option_id, _movement_action_label, _movement_modes_for_action_options, _unit_can_take_to_the_skies, _fall_back_modes_for_parameterized_option, _fall_back_result_with_mode, _fall_back_mode_violation_code, _model_movement_inches, _model_base_movement_inches, _model_movement_budget_inches, _movement_distance_modifier_inches, _movement_mode_for_action, _temporary_movement_keywords_for_unit, _movement_bonus_inches_for_unit, _effective_movement_keywords, _model_default_movement_distance_inches, _modified_movement_inches, _runtime_modifier_registry, _default_move_end_pose, _ruleset_descriptor_for_handler, _mission_setup_for_live_reinforcements, _objective_markers_for_state, _active_movement_selection, _ensure_transport_cargo_phase_states, _unit_instance_by_id, _unit_has_keyword, _transport_status_for_movement_action, _movement_completion_context_payload, _transport_operation_invalid_payload, _request_payload_for_result, _decision_payload_object, _payload_string, _payload_object, _payload_json_object, _identifier_list_from_json_object, _payload_positive_int, _optional_payload_path_witness, _payload_model_displacement_kind, _payload_transition_batch, _payload_json_array, _validate_json_object, _validate_movement_action_tuple, _validate_transport_restriction_override_tuple, _validate_path_validation_result_tuple, _validate_terrain_path_legality_result_tuple, _validate_desperate_escape_reason_tuple, _validate_desperate_escape_requirement_tuple, _validate_desperate_escape_roll_tuple, _validate_identifier_tuple, _validate_movement_distance_records, _validate_objective_marker_tuple, _validate_identifier, _validate_positive_int, _validate_non_negative_finite_number, _validate_bool
# fmt: on

__all__ = (
    "_default_fall_back_witness",
    "_default_move_witness",
    "_fall_back_transition_batch",
    "_movement_action_availability_result",
    "_movement_transition_batch",
    "_normal_move_transition_batch",
    "_resolve_unit_move",
    "resolve_advance_move",
    "resolve_fall_back_move",
    "resolve_normal_move",
)


def resolve_normal_move(
    *,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    unit_placement: UnitPlacement,
    state: GameState | None = None,
    movement_mode: MovementMode = MovementMode.NORMAL,
    path_witness: PathWitness | None = None,
    terrain: tuple[TerrainVolume, ...] = (),
    objective_markers: tuple[ObjectiveMarker, ...] = (),
    movement_bonus_inches: int = 0,
    runtime_modifier_registry: RuntimeModifierRegistry | None = None,
    ability_index: AbilityCatalogIndex | None = None,
    temporary_movement_keywords: tuple[str, ...] = (),
    rules_unit_instance_id: str | None = None,
) -> NormalMoveResolution:
    resolved_unit_id = (
        unit_placement.unit_instance_id
        if rules_unit_instance_id is None
        else _validate_identifier("rules_unit_instance_id", rules_unit_instance_id)
    )
    resolved = _resolve_unit_move(
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        unit_placement=unit_placement,
        state=state,
        path_witness=path_witness,
        battlefield_width_inches=scenario.battlefield_state.battlefield_width_inches,
        battlefield_depth_inches=scenario.battlefield_state.battlefield_depth_inches,
        terrain=terrain,
        terrain_features=scenario.battlefield_state.terrain_features,
        objective_markers=objective_markers,
        movement_bonus_inches=movement_bonus_inches,
        movement_mode=_movement_mode_for_action(
            action=MovementPhaseActionKind.NORMAL_MOVE,
            movement_mode=movement_mode,
        ),
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
        action_label="Normal Move",
        rollback_on_endpoint_coherency=True,
        runtime_modifier_registry=runtime_modifier_registry,
        ability_index=ability_index,
        temporary_movement_keywords=temporary_movement_keywords,
        rules_unit_instance_id=resolved_unit_id,
    )
    return NormalMoveResolution(
        unit_instance_id=unit_placement.unit_instance_id,
        attempted_placement=resolved.attempted_placement,
        witness=resolved.witness,
        path_validation_results=resolved.path_validation_results,
        terrain_path_legality_results=resolved.terrain_path_legality_results,
        coherency_result=resolved.coherency_result,
        rollback_record=resolved.rollback_record,
        movement_payload=resolved.movement_payload,
    )


def resolve_advance_move(
    *,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    unit_placement: UnitPlacement,
    advance_roll: AdvanceRollResult,
    state: GameState | None = None,
    movement_mode: MovementMode = MovementMode.ADVANCE,
    path_witness: PathWitness | None = None,
    terrain: tuple[TerrainVolume, ...] = (),
    objective_markers: tuple[ObjectiveMarker, ...] = (),
    movement_bonus_inches: int = 0,
    runtime_modifier_registry: RuntimeModifierRegistry | None = None,
    ability_index: AbilityCatalogIndex | None = None,
    temporary_movement_keywords: tuple[str, ...] = (),
    ignores_vertical_distance: bool = False,
    rules_unit_instance_id: str | None = None,
) -> AdvanceMoveResolution:
    if type(advance_roll) is not AdvanceRollResult:
        raise GameLifecycleError("Advance requires an AdvanceRollResult.")
    resolved_unit_id = (
        unit_placement.unit_instance_id
        if rules_unit_instance_id is None
        else _validate_identifier("rules_unit_instance_id", rules_unit_instance_id)
    )
    resolved = _resolve_unit_move(
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        unit_placement=unit_placement,
        state=state,
        path_witness=path_witness,
        battlefield_width_inches=scenario.battlefield_state.battlefield_width_inches,
        battlefield_depth_inches=scenario.battlefield_state.battlefield_depth_inches,
        terrain=terrain,
        terrain_features=scenario.battlefield_state.terrain_features,
        objective_markers=objective_markers,
        movement_bonus_inches=advance_roll.value + movement_bonus_inches,
        movement_mode=_movement_mode_for_action(
            action=MovementPhaseActionKind.ADVANCE,
            movement_mode=movement_mode,
        ),
        movement_phase_action=MovementPhaseActionKind.ADVANCE,
        displacement_kind=ModelDisplacementKind.ADVANCE,
        action_label="Advance",
        rollback_on_endpoint_coherency=True,
        runtime_modifier_registry=runtime_modifier_registry,
        ability_index=ability_index,
        temporary_movement_keywords=temporary_movement_keywords,
        ignores_vertical_distance=ignores_vertical_distance,
        rules_unit_instance_id=resolved_unit_id,
    )
    movement_payload = {
        **resolved.movement_payload,
        "advance_roll": validate_json_value(advance_roll.to_payload()),
    }
    return AdvanceMoveResolution(
        unit_instance_id=unit_placement.unit_instance_id,
        attempted_placement=resolved.attempted_placement,
        witness=resolved.witness,
        advance_roll=advance_roll,
        path_validation_results=resolved.path_validation_results,
        terrain_path_legality_results=resolved.terrain_path_legality_results,
        coherency_result=resolved.coherency_result,
        rollback_record=resolved.rollback_record,
        movement_payload=movement_payload,
    )


def resolve_fall_back_move(
    *,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    unit_placement: UnitPlacement,
    fall_back_mode: FallBackModeKind,
    state: GameState | None = None,
    movement_mode: MovementMode = MovementMode.FALL_BACK,
    path_witness: PathWitness | None = None,
    battle_round: int = 1,
    battle_shocked_unit_ids: tuple[str, ...] = (),
    forced_desperate_escape_source_rule_ids: tuple[str, ...] = (),
    terrain: tuple[TerrainVolume, ...] = (),
    objective_markers: tuple[ObjectiveMarker, ...] = (),
    movement_bonus_inches: int = 0,
    runtime_modifier_registry: RuntimeModifierRegistry | None = None,
    ability_index: AbilityCatalogIndex | None = None,
    temporary_movement_keywords: tuple[str, ...] = (),
    rules_unit_instance_id: str | None = None,
) -> FallBackActionResult:
    resolved_unit_id = (
        unit_placement.unit_instance_id
        if rules_unit_instance_id is None
        else _validate_identifier("rules_unit_instance_id", rules_unit_instance_id)
    )
    forced_source_ids = _validate_identifier_tuple(
        "forced_desperate_escape_source_rule_ids",
        forced_desperate_escape_source_rule_ids,
    )
    fall_back_witness = (
        _default_fall_back_witness(
            scenario=scenario,
            unit_placement=unit_placement,
            state=state,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        if path_witness is None
        else path_witness
    )
    resolved = _resolve_unit_move(
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        unit_placement=unit_placement,
        state=state,
        path_witness=fall_back_witness,
        battlefield_width_inches=scenario.battlefield_state.battlefield_width_inches,
        battlefield_depth_inches=scenario.battlefield_state.battlefield_depth_inches,
        terrain=terrain,
        terrain_features=scenario.battlefield_state.terrain_features,
        objective_markers=objective_markers,
        movement_bonus_inches=movement_bonus_inches,
        movement_mode=_movement_mode_for_action(
            action=MovementPhaseActionKind.FALL_BACK,
            movement_mode=movement_mode,
        ),
        movement_phase_action=MovementPhaseActionKind.FALL_BACK,
        displacement_kind=ModelDisplacementKind.FALL_BACK,
        action_label="Fall Back",
        rollback_on_endpoint_coherency=False,
        runtime_modifier_registry=runtime_modifier_registry,
        ability_index=ability_index,
        temporary_movement_keywords=temporary_movement_keywords,
        rules_unit_instance_id=resolved_unit_id,
        fall_back_mode=fall_back_mode,
    )
    desperate_escape_requirements, exempt_model_ids = _desperate_escape_requirements_for_fall_back(
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        unit_placement=unit_placement,
        witness=resolved.witness,
        fall_back_mode=fall_back_mode,
        battle_round=battle_round,
        battle_shocked_unit_ids=battle_shocked_unit_ids,
        forced_desperate_escape_source_rule_ids=forced_source_ids,
        overflight_auto_pass_model_ids=resolved.desperate_escape_auto_pass_model_ids,
    )
    movement_payload = {
        **resolved.movement_payload,
        "fall_back_mode": fall_back_mode.value,
        "fall_back_source_rule_id": DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_RULE_ID,
        "selecting_modes_source_rule_id": FALL_BACK_SELECTING_MODES_SOURCE_RULE_ID,
        "desperate_escape_requirements": validate_json_value(
            [requirement.to_payload() for requirement in desperate_escape_requirements]
        ),
        "desperate_escape_rolls": [],
        "desperate_escape_auto_pass_model_ids": validate_json_value(
            list(resolved.desperate_escape_auto_pass_model_ids)
        ),
    }
    if exempt_model_ids:
        movement_payload["fortification_desperate_escape_exempt_model_ids"] = list(exempt_model_ids)
    if forced_source_ids:
        movement_payload["forced_desperate_escape_source_rule_ids"] = list(forced_source_ids)
    return FallBackActionResult.unresolved(
        unit_instance_id=unit_placement.unit_instance_id,
        attempted_placement=resolved.attempted_placement,
        witness=resolved.witness,
        desperate_escape_requirements=desperate_escape_requirements,
        path_validation_results=resolved.path_validation_results,
        terrain_path_legality_results=resolved.terrain_path_legality_results,
        coherency_result=resolved.coherency_result,
        rollback_record=resolved.rollback_record,
        movement_payload=movement_payload,
    )


def _resolve_unit_move(
    *,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    unit_placement: UnitPlacement,
    state: GameState | None,
    path_witness: PathWitness | None,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
    terrain: tuple[TerrainVolume, ...],
    terrain_features: tuple[TerrainFeatureDefinition, ...],
    objective_markers: tuple[ObjectiveMarker, ...],
    movement_bonus_inches: int,
    movement_mode: MovementMode,
    movement_phase_action: MovementPhaseActionKind,
    displacement_kind: ModelDisplacementKind,
    action_label: str,
    rollback_on_endpoint_coherency: bool,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
    ability_index: AbilityCatalogIndex | None,
    temporary_movement_keywords: tuple[str, ...],
    ignores_vertical_distance: bool = False,
    rules_unit_instance_id: str | None = None,
    occupancy_witness: PathWitness | None = None,
    fall_back_mode: FallBackModeKind | None = None,
) -> _ResolvedUnitMove:
    if type(scenario) is not BattlefieldScenario:
        raise GameLifecycleError(f"{action_label} requires a BattlefieldScenario.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError(f"{action_label} requires a RulesetDescriptor.")
    if type(unit_placement) is not UnitPlacement:
        raise GameLifecycleError(f"{action_label} unit_placement must be a UnitPlacement.")
    if type(movement_bonus_inches) is not int:
        raise GameLifecycleError(f"{action_label} movement_bonus_inches must be an integer.")
    if movement_bonus_inches < 0:
        raise GameLifecycleError(f"{action_label} movement_bonus_inches must not be negative.")
    if type(ignores_vertical_distance) is not bool:
        raise GameLifecycleError(f"{action_label} ignores_vertical_distance must be a bool.")
    validated_temporary_keywords = _validate_identifier_tuple(
        f"{action_label} temporary_movement_keywords",
        temporary_movement_keywords,
    )
    markers = _validate_objective_marker_tuple(
        f"{action_label} objective_markers",
        objective_markers,
    )
    movement_unit_id = (
        unit_placement.unit_instance_id
        if rules_unit_instance_id is None
        else _validate_identifier("rules_unit_instance_id", rules_unit_instance_id)
    )
    unit = scenario.unit_instance_for_placement(unit_placement)
    unit_persisting_effects = (
        tuple(state.persisting_effects_for_unit(movement_unit_id)) if state is not None else ()
    )
    aircraft_policy = AircraftMovementPolicy.from_unit(
        unit=unit,
        ruleset_descriptor=ruleset_descriptor,
    )
    from warhammer40k_core.engine.move_ability_choices import movement_ability_keywords
    from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies

    rules_unit = rules_unit_view_from_armies(
        armies=scenario.armies,
        unit_instance_id=movement_unit_id,
    )
    from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
    from warhammer40k_core.engine.while_leading_rule_effects import leading_movement_permissions

    unit_persisting_effects += leading_movement_permissions(
        rules_unit, phase=BattlePhaseKind.MOVEMENT
    )
    ability_keywords = movement_ability_keywords(rules_unit)
    effective_movement_keywords = _effective_movement_keywords(
        tuple(sorted({*aircraft_policy.effective_keywords, *ability_keywords})),
        temporary_keywords=validated_temporary_keywords,
    )
    witness = (
        _default_move_witness(
            scenario=scenario,
            unit_placement=unit_placement,
            state=state,
            ruleset_descriptor=ruleset_descriptor,
            aircraft_policy=aircraft_policy,
            movement_bonus_inches=movement_bonus_inches,
            movement_mode=movement_mode,
            movement_phase_action=movement_phase_action,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        if path_witness is None
        else path_witness
    )
    _validate_move_witness_matches_unit(
        witness=witness,
        unit_placement=unit_placement,
        action_label=action_label,
    )
    aircraft_model_ids = aircraft_model_ids_for_scenario(
        scenario,
    )
    moved_placements: list[ModelPlacement] = []
    for placement in unit_placement.model_placements:
        moved_placements.append(
            placement.with_pose(witness.final_pose_for_model(placement.model_instance_id))
        )
    attempted_placement = unit_placement.with_model_placements(tuple(moved_placements))
    path_validation_results: list[PathValidationResult] = []
    terrain_path_legality_results: list[TerrainPathLegalityResult] = []
    model_movements: list[JsonValue] = []
    desperate_escape_auto_pass_model_ids: list[str] = []
    max_movement_inches = 0.0
    for placement in unit_placement.model_placements:
        model = scenario.model_instance_for_placement(placement)
        base_movement_inches = _model_base_movement_inches(
            model=model,
            aircraft_policy=aircraft_policy,
            state=state,
            unit_instance_id=movement_unit_id,
            model_instance_id=placement.model_instance_id,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        movement_inches = _model_default_movement_distance_inches(
            model=model,
            aircraft_policy=aircraft_policy,
            ruleset_descriptor=ruleset_descriptor,
            state=state,
            unit_instance_id=movement_unit_id,
            model_instance_id=placement.model_instance_id,
            movement_bonus_inches=movement_bonus_inches,
            movement_mode=movement_mode,
            movement_phase_action=movement_phase_action,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        movement_distance_budget_inches = _model_movement_budget_inches(
            model=model,
            aircraft_policy=aircraft_policy,
            ruleset_descriptor=ruleset_descriptor,
            state=state,
            unit_instance_id=movement_unit_id,
            model_instance_id=placement.model_instance_id,
            movement_bonus_inches=movement_bonus_inches,
            movement_mode=movement_mode,
            movement_phase_action=movement_phase_action,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        movement_distance_modifier_inches = _movement_distance_modifier_inches(
            state=state,
            unit_instance_id=movement_unit_id,
            aircraft_policy=aircraft_policy,
            ruleset_descriptor=ruleset_descriptor,
            movement_mode=movement_mode,
        )
        max_movement_inches = max(max_movement_inches, movement_inches)
        moving_model = geometry_model_for_placement(model=model, placement=placement)
        model_witness = PathWitness.for_paths(
            ((placement.model_instance_id, witness.poses_for_model(placement.model_instance_id)),)
        )
        legality_context = MovementLegalityContext.from_keywords(
            keywords=effective_movement_keywords,
            ruleset_descriptor=ruleset_descriptor,
            movement_mode=movement_mode,
            movement_phase_action=movement_phase_action.value,
            displacement_kind=displacement_kind,
            ability_index=ability_index,
            unit=unit,
            model_instance_id=placement.model_instance_id,
            current_model_instance_ids=tuple(
                model_placement.model_instance_id
                for model_placement in unit_placement.model_placements
            ),
            unit_persisting_effects=unit_persisting_effects,
            owner_player_id=unit_placement.player_id,
            ignores_vertical_distance_override=ignores_vertical_distance,
        )
        path_context = model_movement_path_context(
            model=model,
            context=legality_context.to_path_validation_context(
                moving_model=moving_model,
                witness=model_witness,
                battlefield_width_inches=battlefield_width_inches,
                battlefield_depth_inches=battlefield_depth_inches,
                friendly_models=_friendly_geometry_models_for_path(
                    scenario=scenario,
                    unit_placement=unit_placement,
                    attempted_placement=attempted_placement,
                    witness=witness if occupancy_witness is None else occupancy_witness,
                    moving_model_instance_id=placement.model_instance_id,
                ),
                enemy_models=_enemy_geometry_models_for_player(
                    scenario=scenario,
                    player_id=unit_placement.player_id,
                ),
                terrain=(),
                friendly_vehicle_monster_model_ids=_friendly_vehicle_monster_model_ids(
                    scenario=scenario,
                    player_id=unit_placement.player_id,
                    moving_model_instance_id=placement.model_instance_id,
                ),
                enemy_vehicle_monster_model_ids=_enemy_vehicle_monster_model_ids_for_player(
                    scenario=scenario,
                    player_id=unit_placement.player_id,
                ),
                friendly_model_transit_blocker_ids=_friendly_model_ids_with_keyword_any(
                    scenario=scenario,
                    player_id=unit_placement.player_id,
                    moving_model_instance_id=placement.model_instance_id,
                    keyword_any=legality_context.capabilities.friendly_model_transit_blocker_keywords,
                ),
                enemy_model_transit_blocker_ids=_enemy_model_ids_with_keyword_any_for_player(
                    scenario=scenario,
                    player_id=unit_placement.player_id,
                    keyword_any=legality_context.capabilities.enemy_model_transit_blocker_keywords,
                ),
                aircraft_model_ids=tuple(
                    model_id
                    for model_id in aircraft_model_ids
                    if model_id != placement.model_instance_id
                ),
                movement_distance_budget_inches=movement_distance_budget_inches,
            ),
        )
        if fall_back_mode is FallBackModeKind.DESPERATE_ESCAPE:
            path_context = replace(path_context, may_transit_enemy_models=True)
        path_result = path_context.validate()
        if legality_context.capabilities.desperate_escape_tests_auto_passed:
            desperate_escape_auto_pass_model_ids.append(placement.model_instance_id)
        aircraft_violations: tuple[AircraftMovementViolation, ...] = ()
        if "AIRCRAFT" in rules_unit.keywords:
            aircraft_violations = (
                AircraftMovementViolation(
                    violation_code=AircraftMovementViolationCode.INGRESS_ONLY,
                    message="AIRCRAFT units may only make ingress moves.",
                    model_instance_id=moving_model.model_id,
                ),
            )
            path_result = _path_result_with_aircraft_violations(
                path_result=path_result,
                aircraft_violations=aircraft_violations,
            )
        terrain_context = model_movement_terrain_context(
            model=model,
            context=legality_context.to_terrain_path_legality_context(
                moving_model=moving_model,
                witness=model_witness,
                terrain=terrain,
                terrain_features=terrain_features,
            ),
            granted_keywords=validated_temporary_keywords,
        )
        terrain_result = terrain_context.validate()
        if path_context.enemy_models:
            path_result = contacts_for_validated_move(
                path_context=path_context,
                terrain_context=terrain_context,
                path_result=path_result,
                terrain_result=terrain_result,
                query=contact_query_for_move(
                    path_context=path_context,
                    terrain_context=terrain_context,
                    scenario=scenario,
                    unit_instance_id=unit_placement.unit_instance_id,
                    ruleset=ruleset_descriptor,
                ),
            )
        end_model = geometry_model_for_placement(
            model=model,
            placement=placement.with_pose(
                witness.final_pose_for_model(placement.model_instance_id)
            ),
        )
        objective_marker_violation = objective_marker_endpoint_placement_violation(
            model=end_model,
            objective_markers=markers,
            violation_code="objective_marker_endpoint_overlap",
            placement_label=action_label,
        )
        if objective_marker_violation is not None and path_result.is_valid:
            path_result = PathValidationResult.invalid(
                PathConstraintViolation(
                    violation_code=objective_marker_violation.violation_code,
                    message=objective_marker_violation.message,
                    model_id=objective_marker_violation.model_instance_id,
                    blocker_id=objective_marker_violation.blocker_id,
                ),
                sampled_pose_count=path_result.sampled_pose_count,
                model_collision_check_count=path_result.model_collision_check_count,
                terrain_collision_check_count=path_result.terrain_collision_check_count,
                engagement_check_count=path_result.engagement_check_count,
                movement_distance_witness=path_result.movement_distance_witness,
            )
        if state is not None:
            from warhammer40k_core.engine.large_model_restrictions import (
                large_model_activity_reason,
            )

            lock = large_model_activity_reason(state, movement_unit_id, movement_mode.value)
            if lock is not None:
                path_result = PathValidationResult.invalid(
                    PathConstraintViolation(
                        violation_code=lock, message=lock, model_id=model.model_instance_id
                    ),
                    sampled_pose_count=path_result.sampled_pose_count,
                    model_collision_check_count=path_result.model_collision_check_count,
                    terrain_collision_check_count=path_result.terrain_collision_check_count,
                    engagement_check_count=path_result.engagement_check_count,
                    movement_distance_witness=path_result.movement_distance_witness,
                )
        path_validation_results.append(path_result)
        terrain_path_legality_results.append(terrain_result)
        model_movement_payload: dict[str, object] = {
            "model_instance_id": placement.model_instance_id,
            "movement_inches": movement_inches,
            "base_movement_inches": base_movement_inches,
            "movement_bonus_inches": movement_bonus_inches,
            "movement_mode": movement_mode.value,
            "movement_distance_modifier_inches": movement_distance_modifier_inches,
            "movement_keywords": list(effective_movement_keywords),
            "temporary_movement_keywords": list(validated_temporary_keywords),
            "ignores_vertical_distance": ignores_vertical_distance,
            "base_size": model.base_size.to_payload(),
            "start_pose": placement.pose.to_payload(),
            "end_pose": witness.final_pose_for_model(placement.model_instance_id).to_payload(),
            "movement_distance_witness": (
                None
                if path_result.movement_distance_witness is None
                else path_result.movement_distance_witness.to_payload()
            ),
            "path_validation_result": path_result.to_payload(),
            "terrain_path_legality_result": terrain_result.to_payload(),
        }
        if aircraft_violations:
            model_movement_payload["aircraft_movement_violations"] = [
                violation.to_payload() for violation in aircraft_violations
            ]
        model_movements.append(validate_json_value(model_movement_payload))
    if rollback_on_endpoint_coherency:
        _, coherency_result, rollback_record = resolve_unit_movement_endpoint_coherency(
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            before=unit_placement,
            attempted=attempted_placement,
            displacement_kind=displacement_kind,
        )
    else:
        coherency_result = unit_placement_coherency_result(
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            unit_placement=attempted_placement,
        )
        rollback_record = None
    movement_payload: dict[str, JsonValue] = {
        "movement_mode": movement_mode.value,
        "movement_inches": max_movement_inches,
        "model_movements": model_movements,
        "path_validation_results": validate_json_value(
            [result.to_payload() for result in path_validation_results]
        ),
        "terrain_path_legality_results": validate_json_value(
            [result.to_payload() for result in terrain_path_legality_results]
        ),
        "coherency_result": validate_json_value(coherency_result.to_payload()),
    }
    if aircraft_policy.has_aircraft_keyword:
        movement_payload["aircraft_movement_policy"] = validate_json_value(
            aircraft_policy.to_payload()
        )
    return _ResolvedUnitMove(
        attempted_placement=attempted_placement,
        witness=witness,
        path_validation_results=tuple(path_validation_results),
        terrain_path_legality_results=tuple(terrain_path_legality_results),
        coherency_result=coherency_result,
        rollback_record=rollback_record,
        movement_payload=movement_payload,
        desperate_escape_auto_pass_model_ids=tuple(sorted(desperate_escape_auto_pass_model_ids)),
    )


def _default_move_witness(
    *,
    scenario: BattlefieldScenario,
    unit_placement: UnitPlacement,
    state: GameState | None,
    ruleset_descriptor: RulesetDescriptor,
    aircraft_policy: AircraftMovementPolicy,
    movement_bonus_inches: int,
    movement_mode: MovementMode,
    movement_phase_action: MovementPhaseActionKind,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> PathWitness:
    model_paths: list[tuple[str, Pose, Pose]] = []
    for placement in unit_placement.model_placements:
        model = scenario.model_instance_for_placement(placement)
        movement_inches = _model_default_movement_distance_inches(
            model=model,
            aircraft_policy=aircraft_policy,
            ruleset_descriptor=ruleset_descriptor,
            state=state,
            unit_instance_id=unit_placement.unit_instance_id,
            model_instance_id=placement.model_instance_id,
            movement_bonus_inches=movement_bonus_inches,
            movement_mode=movement_mode,
            movement_phase_action=movement_phase_action,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        model_paths.append(
            (
                placement.model_instance_id,
                placement.pose,
                _default_move_end_pose(
                    start_pose=placement.pose,
                    aircraft_policy=aircraft_policy,
                    movement_inches=movement_inches,
                ),
            )
        )
    return PathWitness.for_straight_line_endpoints(tuple(model_paths))


def _default_fall_back_witness(
    *,
    scenario: BattlefieldScenario,
    unit_placement: UnitPlacement,
    state: GameState | None,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> PathWitness:
    model_paths: list[tuple[str, Pose, Pose]] = []
    for placement in unit_placement.model_placements:
        model = scenario.model_instance_for_placement(placement)
        movement_inches = _modified_movement_inches(
            state=state,
            unit_instance_id=unit_placement.unit_instance_id,
            model_instance_id=placement.model_instance_id,
            movement=model_movement_characteristic(model),
            runtime_modifier_registry=runtime_modifier_registry,
        )
        model_paths.append(
            (
                placement.model_instance_id,
                placement.pose,
                Pose.at(
                    x=placement.pose.position.x,
                    y=placement.pose.position.y + movement_inches,
                    z=placement.pose.position.z,
                    facing_degrees=placement.pose.facing.degrees,
                ),
            )
        )
    return PathWitness.for_straight_line_endpoints(tuple(model_paths))


def _movement_transition_batch(
    *,
    before: UnitPlacement,
    after: UnitPlacement,
    witness: PathWitness,
    displacement_kind: ModelDisplacementKind,
) -> BattlefieldTransitionBatch:
    before_poses = {
        placement.model_instance_id: placement.pose for placement in before.model_placements
    }
    displacement_records: list[ModelDisplacementRecord] = []
    for placement in after.model_placements:
        if placement.model_instance_id not in before_poses:
            raise GameLifecycleError("Movement transition references an unknown model.")
        if placement.pose == before_poses[placement.model_instance_id]:
            continue
        model_path = witness.poses_for_model(placement.model_instance_id)
        displacement_records.append(
            ModelDisplacementRecord(
                model_instance_id=placement.model_instance_id,
                displacement_kind=displacement_kind,
                start_pose=before_poses[placement.model_instance_id],
                end_pose=placement.pose,
                path_witness=PathWitness.for_paths(((placement.model_instance_id, model_path),)),
                source_phase=BattlePhase.MOVEMENT.value,
                source_step=MovementPhaseStepKind.MOVE_UNITS.value,
                source_rule_id=None,
                source_event_id=None,
            )
        )
    return BattlefieldTransitionBatch(displacements=tuple(displacement_records))


def _fall_back_transition_batch(
    *,
    before: UnitPlacement,
    after: UnitPlacement,
    witness: PathWitness,
    destroyed_model_ids: tuple[str, ...],
) -> BattlefieldTransitionBatch:
    before_poses = {
        placement.model_instance_id: placement.pose for placement in before.model_placements
    }
    destroyed_id_set = set(_validate_identifier_tuple("destroyed_model_ids", destroyed_model_ids))
    displacement_records: list[ModelDisplacementRecord] = []
    removal_records: list[ModelRemovalRecord] = []
    for placement in after.model_placements:
        if placement.model_instance_id not in before_poses:
            raise GameLifecycleError("Fall Back transition references an unknown model.")
        if placement.model_instance_id in destroyed_id_set:
            removal_records.append(
                ModelRemovalRecord(
                    model_instance_id=placement.model_instance_id,
                    removal_kind=BattlefieldRemovalKind.DESTROYED,
                    source_phase=BattlePhase.MOVEMENT.value,
                    source_step=MovementPhaseStepKind.MOVE_UNITS.value,
                    source_rule_id=DESPERATE_ESCAPE_BATTLE_SHOCK_SOURCE_RULE_ID,
                    source_event_id=None,
                    destination_id=None,
                )
            )
            continue
        if placement.pose == before_poses[placement.model_instance_id]:
            continue
        model_path = witness.poses_for_model(placement.model_instance_id)
        displacement_records.append(
            ModelDisplacementRecord(
                model_instance_id=placement.model_instance_id,
                displacement_kind=ModelDisplacementKind.FALL_BACK,
                start_pose=before_poses[placement.model_instance_id],
                end_pose=placement.pose,
                path_witness=PathWitness.for_paths(((placement.model_instance_id, model_path),)),
                source_phase=BattlePhase.MOVEMENT.value,
                source_step=MovementPhaseStepKind.MOVE_UNITS.value,
                source_rule_id=None,
                source_event_id=None,
            )
        )
    return BattlefieldTransitionBatch(
        removals=tuple(removal_records),
        displacements=tuple(displacement_records),
    )


def _normal_move_transition_batch(
    *,
    before: UnitPlacement,
    after: UnitPlacement,
    witness: PathWitness,
) -> BattlefieldTransitionBatch:
    return _movement_transition_batch(
        before=before,
        after=after,
        witness=witness,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
    )


def _movement_action_availability_result(
    *,
    scenario: BattlefieldScenario,
    unit_placement: UnitPlacement,
    ruleset_descriptor: RulesetDescriptor,
) -> MovementActionAvailabilityResult:
    return _movement_action_availability_context(
        scenario=scenario,
        unit_placement=unit_placement,
        ruleset_descriptor=ruleset_descriptor,
    ).evaluate()
