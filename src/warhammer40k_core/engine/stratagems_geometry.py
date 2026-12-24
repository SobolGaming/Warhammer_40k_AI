# ruff: noqa: E501,F401,F403,F405,I001
# pyright: reportUnusedImport=false
from __future__ import annotations

from warhammer40k_core.engine.explosives_selection import ExplosivesSelection, KEYWORDS
from warhammer40k_core.engine.shooting_eligibility_state import shooting_state_restriction_reason
from warhammer40k_core.engine.mission_action_eligibility import (
    rules_unit_started_mission_action_this_turn,
)

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_presence import (
    battlefield_scenario_for_state,
    rules_unit_has_placed_alive_model,
)
from warhammer40k_core.engine.reserve_arrival_requirements import (
    placement_kinds_for_reserve_state,
    proposal_kind_for_reserve_state,
)
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.stratagems_unit_targeting import canonical_friendly_target_error
from warhammer40k_core.engine.stratagems_imports import *
from warhammer40k_core.engine.stratagems_model import *
from warhammer40k_core.engine.stratagems_requests import *
from warhammer40k_core.engine.stratagems_apply import *
from warhammer40k_core.engine.stratagems_selection import *
from warhammer40k_core.engine.stratagems_eligibility import *
from warhammer40k_core.engine.stratagems_targeting import *
from warhammer40k_core.engine.retained_model_presence import model_is_present_on_battlefield
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
    current_rules_unit_is_physically_engaged,
)
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import (
    shooting_terrain_areas_for_state,
)

# fmt: off
if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerRegistry
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import STRATAGEM_DECISION_TYPE, STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE, STRATAGEM_PROPOSAL_PAYLOAD_KIND, DECLINE_STRATAGEM_WINDOW_OPTION_ID, DECLINE_STRATAGEM_WINDOW_PAYLOAD_KIND, STRATAGEM_WINDOW_DECLINED_EVENT_TYPE, UNSUPPORTED_STRATAGEM_HANDLER_PREFIX, CORE_COMMAND_REROLL_HANDLER_ID, CORE_INSANE_BRAVERY_HANDLER_ID, CORE_RAPID_INGRESS_HANDLER_ID, CORE_NEW_ORDERS_HANDLER_ID, CORE_FIRE_OVERWATCH_HANDLER_ID, CORE_GO_TO_GROUND_HANDLER_ID, CORE_EXPLOSIVES_HANDLER_ID, CORE_HEROIC_INTERVENTION_HANDLER_ID, CORE_COUNTEROFFENSIVE_HANDLER_ID, CORE_CRUSHING_IMPACT_HANDLER_ID, CORE_EPIC_CHALLENGE_HANDLER_ID, GENERIC_INGRESS_MOVE_HANDLER_ID, GENERIC_FORCE_DESPERATE_ESCAPE_HANDLER_ID, GENERIC_RULE_IR_STRATAGEM_HANDLER_ID, COMMAND_REROLL_DICE_CONTEXT_KEY, COMMAND_REROLL_AFFECTED_UNIT_CONTEXT_KEY, INSANE_BRAVERY_TARGET_POLICY_ID, RAPID_INGRESS_TARGET_POLICY_ID, STRATEGIC_RESERVES_INGRESS_TARGET_POLICY_ID, NEW_ORDERS_TARGET_POLICY_ID, FIRE_OVERWATCH_TARGET_POLICY_ID, GO_TO_GROUND_TARGET_POLICY_ID, SELECTED_TARGET_CONTROLLED_OBJECTIVE_INFANTRY_TARGET_POLICY_ID, EXPLOSIVES_TARGET_POLICY_ID, SMOKESCREEN_TARGET_POLICY_ID, HEROIC_INTERVENTION_TARGET_POLICY_ID, COUNTEROFFENSIVE_TARGET_POLICY_ID, CRUSHING_IMPACT_TARGET_POLICY_ID, EPIC_CHALLENGE_TARGET_POLICY_ID, SELECTED_TO_MOVE_TARGET_POLICY_ID, JUST_FELL_BACK_UNIT_TARGET_POLICY_ID, JUST_SHOT_UNIT_TARGET_POLICY_ID, ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID, EXPLOSIVES_TARGET_CONTEXT_KEY, CRUSHING_IMPACT_ENEMY_TARGET_CONTEXT_KEY, CRUSHING_IMPACT_MODEL_CONTEXT_KEY, EPIC_CHALLENGE_CHARACTER_MODEL_CONTEXT_KEY, HEROIC_INTERVENTION_MODE_CONTEXT_KEY, HEROIC_INTERVENTION_MODE_LEAP_TO_DEFEND, HEROIC_INTERVENTION_MODE_INTO_THE_FRAY, SELECTED_TARGET_UNIT_CONTEXT_KEY, SELECTED_TO_MOVE_UNIT_CONTEXT_KEY, JUST_FELL_BACK_UNIT_CONTEXT_KEY, JUST_SHOT_UNIT_CONTEXT_KEY, HIT_TARGET_UNIT_CONTEXT_KEY, DESTROYED_TARGET_UNIT_CONTEXT_KEY, DESTROYED_ENEMY_UNIT_CONTEXT_KEY, HIT_ENEMY_UNIT_EFFECT_SELECTION_KIND, HIT_ENEMY_UNIT_CONTEXT_KEY, ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND, ENGAGED_ENEMY_UNIT_CONTEXT_KEY, ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY, FALL_BACK_UNIT_CONTEXT_KEY, FALL_BACK_MODE_CONTEXT_KEY, FORCED_FALL_BACK_DESPERATE_ESCAPE_EFFECT_KIND, FIRE_OVERWATCH_TRIGGER_CONTEXT_KEY, FIRE_OVERWATCH_MAX_RANGE_INCHES, HEROIC_INTERVENTION_TARGET_RANGE_INCHES, HEROIC_INTERVENTION_INTO_THE_FRAY_TARGET_RANGE_INCHES, CRUSHING_IMPACT_MAX_MORTAL_WOUNDS_PER_UNIT, StratagemAvailabilityKind, StratagemCategory, StratagemTargetKind, StratagemUseRecordPayload, StratagemTimingDescriptorPayload, StratagemRestrictionPolicyPayload, StratagemTargetSpecPayload, StratagemDefinitionPayload, StratagemCatalogRecordPayload, StratagemEligibilityContextPayload, StratagemTargetBindingPayload, StratagemTargetProposalPayload, StratagemTimingDescriptor, StratagemRestrictionPolicy, StratagemTargetSpec, StratagemDefinition, StratagemCatalogRecord, StratagemCatalogIndex, StratagemEligibilityContext, StratagemTargetBinding, StratagemTargetProposal, StratagemUseRequest, StratagemUseRecord
    from warhammer40k_core.engine.stratagems_requests import request_stratagem_use, request_stratagem_use_from_index, _request_stratagem_use_with_options, create_stratagem_use_decision_request, stratagem_decline_option, stratagem_decline_payload, is_stratagem_window_decline_result, stratagem_window_decline_allowed, stratagem_window_context_from_request, stratagem_window_decline_event_payload, stratagem_window_declined_for_context, stratagem_use_options, stratagem_use_options_from_index, stratagem_use_options_for_handler_from_index, hit_enemy_unit_effect_selection, engaged_enemy_unit_effect_selection, _stratagem_use_options_for_records, _effect_selections_for_binding, request_stratagem_target_proposal, create_stratagem_target_proposal_decision_request, stratagem_target_proposal_request_payload, stratagem_target_proposal_from_index
    from warhammer40k_core.engine.stratagems_apply import invalid_stratagem_use_status, apply_stratagem_decision, _apply_stratagem_use, invalid_stratagem_target_proposal_status, apply_stratagem_target_proposal, is_stratagem_placement_proposal_request, invalid_stratagem_placement_proposal_status, apply_stratagem_placement_proposal
    from warhammer40k_core.engine.stratagems_selection import stratagem_availability_kind_from_token, stratagem_category_from_token, stratagem_target_kind_from_token, _stratagem_decision_option, _effect_selection_token, _stratagem_selection_from_result_payload, _require_stratagem_selection, stratagem_selection_from_decision_result, stratagem_selection_from_target_proposal_result, _record_is_available_for_context, _stratagem_unavailable_reason, _context_state_drift, _detachment_gate_allows, _effect_selection_error, _selected_command_point_cost, _selected_command_point_cost_result, _heroic_intervention_mode_error, _heroic_intervention_mode, _heroic_intervention_mode_additional_cost, _heroic_intervention_mode_costs, _required_effect_selection_fields_error, _effect_selection_string_or_none
    from warhammer40k_core.engine.stratagems_eligibility import _handler_unavailable_reason, _restriction_violation, _same_stratagem_phase, _stratagem_targeted_unit_ids, _stratagem_affected_unit_ids, _canonical_stratagem_affected_unit_id, _attached_unit_id_for_component, _unit_has_runtime_attached_role, _rules_unit_owner, _enumerated_target_bindings
    from warhammer40k_core.engine.stratagems_targeting import _target_binding_error, _target_unit_owner, _target_unit_has_keyword, _target_unit_within_controlled_objective_range, _objective_control_result_has_unit, _target_unit_satisfies_required_keywords, _target_unit_satisfies_required_keywords_any, _target_unit_satisfies_required_faction_keywords, _unit_has_keyword, _canonical_keyword, _active_tactical_secondary_cards, _battle_shock_test_unit_ids, _rapid_ingress_unit_ids, _strategic_reserves_ingress_unit_ids, _command_reroll_context_error, _command_reroll_roll_class, _command_reroll_state, _command_reroll_affected_unit_id, _command_reroll_permission, _selected_target_context_error, _selected_target_unit_ids_or_none, _selected_to_move_target_context_error, _selected_to_move_unit_id_or_none, _just_fell_back_target_context_error, _just_fell_back_unit_id_or_none, _just_shot_target_context_error, _just_shot_unit_id_or_none, _hit_target_unit_ids_or_empty, _engaged_enemy_unit_ids_or_empty, _effect_selection_required_target_keywords, _target_unit_has_all_keywords, destroyed_target_unit_ids_from_context, destroyed_enemy_unit_ids_from_context, _identifier_list_from_trigger_payload, _hit_enemy_unit_id_or_none, _engaged_enemy_unit_id_or_none, _engaged_with_fall_back_unit_target_context_error, _fall_back_unit_id_or_none, _engaged_fall_back_target_unit_ids, _fire_overwatch_target_binding_error
    from warhammer40k_core.engine.stratagems_ingress import _apply_rapid_ingress_placement, _strategic_reserve_rule_for_ingress_request, _proposal_request_marks_movement_phase_arrival, _request_rapid_ingress_placement_retry
    from warhammer40k_core.engine.stratagems_core_handlers import _stratagem_use_from_proposal_context, _apply_supported_stratagem_handler, _validate_supported_stratagem_handler_available, _validate_supported_stratagem_handler_preflight, _generic_rule_ir_from_stratagem_payload, _apply_generic_rule_ir_stratagem_handler, _apply_command_reroll_handler, is_command_reroll_decision_request, invalid_command_reroll_decision_status, apply_command_reroll_decision, _command_reroll_request_context, _apply_insane_bravery_handler, _apply_rapid_ingress_handler, _apply_ingress_move_handler, _ingress_move_effect_payload, _apply_force_desperate_escape_handler
    from warhammer40k_core.engine.stratagems_tactical_secondaries import _apply_new_orders_handler
    from warhammer40k_core.engine.stratagems_fire_overwatch import _apply_fire_overwatch_handler
    from warhammer40k_core.engine.stratagems_effect_handlers import _apply_go_to_ground_handler, _apply_explosives_handler, apply_explosives_mortal_wound_feel_no_pain_decision, _emit_explosives_resolved, _apply_counteroffensive_handler, _apply_crushing_impact_handler, _apply_epic_challenge_handler, _apply_heroic_intervention_handler, _apply_stratagem_mortal_wounds, _heroic_intervention_reachable_target_distances, _enemy_unit_ids_for_player, _closest_unit_distance_inches
    from warhammer40k_core.engine.stratagems_validation import _apply_command_point_effects, _stratagem_handler_is_unsupported, _next_stratagem_use_id, _target_binding_token, _require_target_unit_id, _target_secondary_mission_id, _validate_catalog_records, _require_decline_event_fields, _invalid, _validate_identifier, _validate_optional_identifier, _validate_identifier_tuple, _validate_stratagem_affected_unit_ids, _validate_optional_phase, _validate_target_policy_id, _validate_positive_int, _validate_non_negative_int, _validate_bool
# fmt: on

__all__ = (
    "_any_models_within_engagement_range",
    "_battlefield_scenario",
    "_battlefield_scenario_for_stratagem",
    "_counteroffensive_target_context_error",
    "_crushing_impact_context_error",
    "_crushing_impact_enemy_target_id_or_none",
    "_crushing_impact_model_id_or_none",
    "_enemy_unit_is_within_friendly_engagement_range",
    "_epic_challenge_character_model_id_or_none",
    "_epic_challenge_context_error",
    "_explosives_context_error",
    "_explosives_pair_error",
    "_explosives_target_is_visible_and_in_range",
    "_explosives_target_unit_id",
    "_explosives_target_unit_id_or_none",
    "_explosives_visibility_profile",
    "_friendly_unit_within_enemy_range",
    "_geometry_model_for_model_id",
    "_geometry_models_for_unit",
    "_heroic_intervention_target_binding_error",
    "_model_engaged_with_unit",
    "_model_is_alive_and_placed",
    "_model_toughness",
    "_movement_proposal_request_from_payload",
    "_placement_proposal_from_result_payload",
    "_proposal_context_error",
    "_proposal_from_request_payload",
    "_proposal_from_result_payload",
    "_proposal_request_is_rapid_ingress",
    "_reserve_placement_kinds_for_unit",
    "_reserve_proposal_kind",
    "_reserve_state_for_target",
    "_stratagem_ruleset_descriptor",
    "_stratagem_terrain_features",
    "_unit_by_id",
    "_unit_by_id_or_none",
    "_unit_for_reserve_state",
    "_unit_has_deep_strike_keyword",
    "_unit_is_within_enemy_engagement_range",
    "_unit_owner",
    "_units_are_engaged",
    "_units_are_within_range_inches",
    "visible_enemy_unit_ids_for_source",
)


def _heroic_intervention_target_binding_error(
    *,
    state: GameState,
    player_id: str,
    target_binding: StratagemTargetBinding,
) -> str | None:
    target_unit_id = _require_target_unit_id(target_binding)
    canonical_error = canonical_friendly_target_error(
        state, target_unit_id, require_battlefield=True
    )
    if canonical_error is not None:
        return canonical_error
    if rules_unit_started_mission_action_this_turn(
        state=state,
        player_id=player_id,
        unit_instance_id=target_unit_id,
    ):
        return "heroic_intervention_unit_started_action"
    if _target_unit_has_keyword(
        state=state, target_binding=target_binding, keyword="VEHICLE"
    ) and not (
        _target_unit_has_keyword(state=state, target_binding=target_binding, keyword="CHARACTER")
        or _target_unit_has_keyword(state=state, target_binding=target_binding, keyword="WALKER")
    ):
        return "heroic_intervention_vehicle_not_character_or_walker"
    if _unit_is_within_enemy_engagement_range(
        state=state,
        player_id=player_id,
        unit_instance_id=target_unit_id,
    ):
        return "heroic_intervention_unit_engaged"
    if not _friendly_unit_within_enemy_range(
        state=state,
        player_id=player_id,
        unit_instance_id=target_unit_id,
        distance_inches=HEROIC_INTERVENTION_TARGET_RANGE_INCHES,
    ):
        return "heroic_intervention_unit_not_within_12"
    from warhammer40k_core.engine.charge_eligibility import charge_unit_ineligibility_reason
    from warhammer40k_core.engine.charge_phase_state import ChargePhaseState

    return charge_unit_ineligibility_reason(
        state=state,
        unit_instance_id=target_unit_id,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        charge_state=ChargePhaseState(battle_round=state.battle_round, active_player_id=player_id),
        ignore_already_selected=True,
    )


def _crushing_impact_context_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
    effect_selection: JsonValue,
) -> str | None:
    source_unit_id = _require_target_unit_id(target_binding)
    enemy_unit_id = _crushing_impact_enemy_target_id_or_none(effect_selection)
    if enemy_unit_id is None:
        return "missing_crushing_impact_enemy_target"
    from warhammer40k_core.engine.stratagems_eligibility import _rules_unit_owner

    enemy_owner = _rules_unit_owner(state=state, unit_instance_id=enemy_unit_id)
    if enemy_owner is None:
        return "unknown_crushing_impact_enemy_target"
    if enemy_owner == context.player_id:
        return "crushing_impact_target_not_enemy"
    model_id = _crushing_impact_model_id_or_none(effect_selection)
    if model_id is None:
        return "missing_crushing_impact_model"
    source = rules_unit_view_by_id(state=state, unit_instance_id=source_unit_id)
    if model_id not in {model.model_instance_id for model in source.own_models}:
        return "crushing_impact_model_not_in_unit"
    if not _model_is_alive_and_placed(state=state, model_instance_id=model_id):
        return "crushing_impact_model_not_alive_and_placed"
    if not _units_are_engaged(
        state=state,
        first_unit_instance_id=source_unit_id,
        second_unit_instance_id=enemy_unit_id,
    ):
        return "crushing_impact_units_not_engaged"
    if not _model_engaged_with_unit(
        state=state,
        model_instance_id=model_id,
        target_unit_instance_id=enemy_unit_id,
    ):
        return "crushing_impact_model_not_engaged_with_target"
    if not any(
        value.characteristic is Characteristic.TOUGHNESS
        for value in source.model_by_id(model_id).characteristics
    ):
        return "crushing_impact_model_missing_toughness"
    trigger = context.trigger_payload
    if (
        source_unit_id != source.unit_instance_id
        or not isinstance(trigger, dict)
        or trigger.get("triggering_unit_instance_id") != source.unit_instance_id
    ):
        return "crushing_impact_requires_triggering_unit"
    return None


def _counteroffensive_target_context_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
    ruleset_descriptor: RulesetDescriptor | None,
    respect_ordering_band: bool = True,
) -> str | None:
    """Validate a target in the explicitly requested fight-eligibility scope.

    The Core handler requests pre-grant eligibility. The default band query
    remains available to direct geometry callers and historical band controls;
    those controls alone do not establish Core Stratagem availability.
    """
    fight_state = state.fight_phase_state
    if fight_state is None:
        return "counteroffensive_requires_fight_phase_state"
    descriptor = (
        _stratagem_ruleset_descriptor() if ruleset_descriptor is None else ruleset_descriptor
    )
    target_unit_id = _require_target_unit_id(target_binding)
    contexts = eligible_fight_contexts_for_player(
        state=state,
        fight_state=fight_state,
        player_id=context.player_id,
        policy=descriptor.fight_policy,
        respect_ordering_band=respect_ordering_band,
    )
    for fight_context in contexts:
        if fight_context.unit_instance_id != target_unit_id:
            continue
        if legal_fight_types_for_context(
            context=fight_context,
            policy=descriptor.fight_policy,
        ):
            return None
        return "counteroffensive_target_has_no_legal_fight_type"
    return "counteroffensive_target_not_eligible_to_fight"


def _epic_challenge_context_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
    effect_selection: JsonValue,
) -> str | None:
    target_unit_id = _require_target_unit_id(target_binding)
    trigger_payload = context.trigger_payload
    if not isinstance(trigger_payload, dict):
        return "missing_epic_challenge_trigger_context"
    selected_unit_id = trigger_payload.get("selected_unit_instance_id")
    if selected_unit_id != target_unit_id:
        return "epic_challenge_unit_not_selected_to_fight"
    model_id = _epic_challenge_character_model_id_or_none(effect_selection)
    if model_id is None:
        return "missing_epic_challenge_character_model"
    unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    if model_id not in {model.model_instance_id for model in unit.own_models}:
        return "epic_challenge_model_not_in_unit"
    if not _target_unit_has_keyword(
        state=state, target_binding=target_binding, keyword="CHARACTER"
    ):
        return "epic_challenge_unit_not_character"
    if "CHARACTER" not in unit.model_by_id(model_id).keywords:
        return "epic_challenge_model_not_character"
    if not model_is_present_on_battlefield(state=state, model_instance_id=model_id):
        return "epic_challenge_model_not_alive_and_placed"
    return None


def _units_are_within_range_inches(
    *,
    state: GameState,
    first_unit_instance_id: str,
    second_unit_instance_id: str,
    distance_inches: float,
) -> bool:
    first_models = _geometry_models_for_unit(
        state=state,
        unit_instance_id=first_unit_instance_id,
    )
    second_models = _geometry_models_for_unit(
        state=state,
        unit_instance_id=second_unit_instance_id,
    )
    if not first_models or not second_models:
        return False
    for first_model in first_models:
        for second_model in second_models:
            if first_model.range_to(second_model) <= distance_inches:
                return True
    return False


def _friendly_unit_within_enemy_range(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
    distance_inches: float,
) -> bool:
    for army in state.army_definitions:
        if army.player_id == player_id:
            continue
        for unit in army.units:
            if _units_are_within_range_inches(
                state=state,
                first_unit_instance_id=unit_instance_id,
                second_unit_instance_id=unit.unit_instance_id,
                distance_inches=distance_inches,
            ):
                return True
    return False


def _units_are_engaged(
    *,
    state: GameState,
    first_unit_instance_id: str,
    second_unit_instance_id: str,
) -> bool:
    second_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=second_unit_instance_id,
    )
    return second_rules_unit.unit_instance_id in current_physically_engaged_enemy_rules_unit_ids(
        state=state,
        unit_instance_id=first_unit_instance_id,
    )


def _model_engaged_with_unit(
    *,
    state: GameState,
    model_instance_id: str,
    target_unit_instance_id: str,
) -> bool:
    model = _geometry_model_for_model_id(state=state, model_instance_id=model_instance_id)
    return _any_models_within_engagement_range(
        first_models=(model,),
        second_models=_geometry_models_for_unit(
            state=state,
            unit_instance_id=target_unit_instance_id,
        ),
    )


def _geometry_model_for_model_id(*, state: GameState, model_instance_id: str) -> Model:
    requested_model_id = _validate_identifier("model_instance_id", model_instance_id)
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Stratagem model geometry requires battlefield_state.")
    for army in state.army_definitions:
        for unit in army.units:
            for model in unit.own_models:
                if model.model_instance_id != requested_model_id:
                    continue
                try:
                    return geometry_model_for_placement(
                        model=model,
                        placement=battlefield_state.model_placement_by_id(model.model_instance_id),
                    )
                except PlacementError as exc:
                    raise GameLifecycleError("Stratagem model placement is invalid.") from exc
    raise GameLifecycleError("model_instance_id is unknown.")


def _model_is_alive_and_placed(*, state: GameState, model_instance_id: str) -> bool:
    requested_model_id = _validate_identifier("model_instance_id", model_instance_id)
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Stratagem model placement requires battlefield_state.")
    for army in state.army_definitions:
        for unit in army.units:
            for model in unit.own_models:
                if model.model_instance_id == requested_model_id:
                    return rules_unit_has_placed_alive_model(
                        state=state,
                        rules_unit=rules_unit_view_by_id(
                            state=state,
                            unit_instance_id=unit.unit_instance_id,
                        ),
                        model_instance_id=requested_model_id,
                    )
    raise GameLifecycleError("model_instance_id is unknown.")


def _model_toughness(*, state: GameState, model_instance_id: str) -> int | None:
    requested_model_id = _validate_identifier("model_instance_id", model_instance_id)
    for army in state.army_definitions:
        for unit in army.units:
            for model in unit.own_models:
                if model.model_instance_id != requested_model_id:
                    continue
                for value in model.characteristics:
                    if value.characteristic is Characteristic.TOUGHNESS:
                        return value.final
                return None
    raise GameLifecycleError("model_instance_id is unknown.")


def _crushing_impact_enemy_target_id_or_none(
    effect_selection: JsonValue,
) -> str | None:
    return _effect_selection_string_or_none(
        effect_selection=effect_selection,
        key=CRUSHING_IMPACT_ENEMY_TARGET_CONTEXT_KEY,
    )


def _crushing_impact_model_id_or_none(effect_selection: JsonValue) -> str | None:
    return _effect_selection_string_or_none(
        effect_selection=effect_selection,
        key=CRUSHING_IMPACT_MODEL_CONTEXT_KEY,
    )


def _epic_challenge_character_model_id_or_none(
    effect_selection: JsonValue,
) -> str | None:
    return _effect_selection_string_or_none(
        effect_selection=effect_selection,
        key=EPIC_CHALLENGE_CHARACTER_MODEL_CONTEXT_KEY,
    )


def explosives_source_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
) -> str | None:
    source_id = target_binding.target_unit_instance_id
    if source_id is None or _rules_unit_owner(state=state, unit_instance_id=source_id) is None:
        return "unknown_target_unit"
    source = rules_unit_view_by_id(state=state, unit_instance_id=source_id)
    if source.owner_player_id != context.player_id:
        return "target_not_friendly"
    if not KEYWORDS.intersection(source.keywords):
        return "unit_not_explosives_or_grenades"
    if state.battlefield_state is None or state.mission_setup is None:
        return "explosives_requires_battlefield"
    present_models = tuple(
        m
        for m in source.alive_models()
        if model_is_present_on_battlefield(state=state, model_instance_id=m.model_instance_id)
    )
    if not present_models:
        return "explosives_unit_not_on_battlefield"
    unit_ids = (source.unit_instance_id, *source.component_unit_instance_ids)
    if any(
        state.advanced_unit_state_for_unit(
            player_id=context.player_id, battle_round=context.battle_round, unit_instance_id=uid
        )
        is not None
        for uid in unit_ids
    ):
        return "explosives_unit_advanced"
    restriction = shooting_state_restriction_reason(
        state=state, rules_unit=source, player_id=context.player_id
    )
    if restriction is not None:
        return f"explosives_unit_{restriction}"
    shooting = state.shooting_phase_state
    if shooting is not None and any(uid in shooting.shot_unit_ids for uid in unit_ids):
        return "explosives_unit_already_shot"
    if current_physically_engaged_enemy_rules_unit_ids(
        state=state, unit_instance_id=source.unit_instance_id
    ):
        return "explosives_unit_in_engagement_range"
    return None


def _explosives_context_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
    effect_selection: JsonValue,
) -> str | None:
    error = explosives_source_error(state=state, context=context, target_binding=target_binding)
    if error is not None:
        return error
    return _explosives_pair_error(
        state=state,
        context=context,
        target_binding=target_binding,
        effect_selection=effect_selection,
        engaged_targets={},
    )


def _explosives_pair_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
    effect_selection: JsonValue,
    engaged_targets: dict[str, bool],
) -> str | None:
    """Check one pair after source eligibility in the same read-only query."""
    try:
        selection = ExplosivesSelection.from_payload(effect_selection)
    except GameLifecycleError as exc:
        return f"malformed_explosives_selection: {exc}"
    source = rules_unit_view_by_id(
        state=state, unit_instance_id=_require_target_unit_id(target_binding)
    )
    models = {m.model_instance_id: m for m in source.alive_models()}
    model = models.get(selection.source_model_instance_id)
    if model is None or not model_is_present_on_battlefield(
        state=state, model_instance_id=model.model_instance_id
    ):
        return "explosives_model_not_alive_and_placed_in_source"
    if not KEYWORDS.intersection(model.keywords):
        return "explosives_model_missing_keyword"
    target_id = selection.enemy_target_unit_instance_id
    target_owner = _rules_unit_owner(state=state, unit_instance_id=target_id)
    if target_owner is None:
        return "unknown_explosives_target"
    if target_owner == context.player_id:
        return "explosives_target_not_enemy"
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    if not any(
        model_is_present_on_battlefield(state=state, model_instance_id=m.model_instance_id)
        for m in target.alive_models()
    ):
        return "explosives_target_not_on_battlefield"
    enemy_id = target.unit_instance_id
    if enemy_id not in engaged_targets:
        engaged_targets[enemy_id] = bool(
            current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=enemy_id)
        )
    if engaged_targets[enemy_id]:
        return "explosives_target_engaged_with_friendly_unit"
    if not _explosives_target_is_visible_and_in_range(
        state=state,
        explosives_unit_instance_id=source.unit_instance_id,
        source_model_instance_id=model.model_instance_id,
        target_unit_instance_id=target.unit_instance_id,
    ):
        return "explosives_target_not_visible_and_within_range"
    return None


def _explosives_target_unit_id(effect_selection: JsonValue) -> str:
    return ExplosivesSelection.from_payload(effect_selection).enemy_target_unit_instance_id


def _explosives_target_unit_id_or_none(effect_selection: JsonValue) -> str | None:
    if effect_selection is None:
        return None  # An unbound affordability query has no selected enemy.
    return _explosives_target_unit_id(effect_selection)


def _explosives_target_is_visible_and_in_range(
    *,
    state: GameState,
    explosives_unit_instance_id: str,
    source_model_instance_id: str,
    target_unit_instance_id: str,
) -> bool:
    source = rules_unit_view_by_id(state=state, unit_instance_id=explosives_unit_instance_id)
    target = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_instance_id)
    observer = _geometry_model_for_model_id(state=state, model_instance_id=source_model_instance_id)
    if not any(
        observer.range_to(
            _geometry_model_for_model_id(state=state, model_instance_id=m.model_instance_id)
        )
        <= 8
        for m in target.alive_models()
        if model_is_present_on_battlefield(state=state, model_instance_id=m.model_instance_id)
    ):
        return False
    return unit_has_line_of_sight_to_target(
        state=state,
        scenario=_battlefield_scenario_for_stratagem(state),
        ruleset_descriptor=_stratagem_ruleset_descriptor(),
        observing_unit=source.component_unit_for_model(source_model_instance_id),
        observer_model_instance_id=source_model_instance_id,
        target_unit_id=target.unit_instance_id,
        terrain_features=_stratagem_terrain_features(state),
        terrain_areas=shooting_terrain_areas_for_state(state),
        placed_alive_models_only=True,
    )


def visible_enemy_unit_ids_for_source(
    *,
    state: GameState,
    player_id: str,
    source_unit_instance_id: str,
    range_inches: int,
    require_unengaged: bool = False,
    canonical: bool = False,
) -> tuple[str, ...]:
    requested_player_id = _validate_identifier("player_id", player_id)
    requested_source_id = _validate_identifier("source_unit_instance_id", source_unit_instance_id)
    distance = _visible_enemy_range_inches(range_inches)
    if require_unengaged or canonical:
        return _visible_enemy_rules_unit_ids(
            require_unengaged=require_unengaged,
            state=state,
            player_id=requested_player_id,
            source_unit_instance_id=requested_source_id,
            range_inches=distance,
        )
    if _unit_owner(state=state, unit_instance_id=requested_source_id) != requested_player_id:
        return ()
    candidate_ids: list[str] = []
    for army in state.army_definitions:
        if army.player_id == requested_player_id:
            continue
        for unit in army.units:
            if _visible_enemy_target_is_visible_and_in_range(
                state=state,
                source_unit_instance_id=requested_source_id,
                target_unit_instance_id=unit.unit_instance_id,
                range_inches=distance,
            ):
                candidate_ids.append(unit.unit_instance_id)
    return tuple(sorted(candidate_ids))


def _visible_enemy_rules_unit_ids(
    *,
    require_unengaged: bool,
    state: GameState,
    player_id: str,
    source_unit_instance_id: str,
    range_inches: int,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids

    units = placed_alive_rules_unit_views(state=state)
    source = next(
        (
            unit
            for unit in units
            if unit.owner_player_id == player_id
            and source_unit_instance_id == unit.unit_instance_id
        ),
        None,
    )
    if source is None:
        return ()
    source_models = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=source.unit_instance_id
    )
    scenario = _battlefield_scenario_for_stratagem(state)
    ruleset = state.runtime_ruleset_descriptor()
    terrain_features = _stratagem_terrain_features(state)
    terrain_areas = shooting_terrain_areas_for_state(state)
    observers = tuple(
        component.unit
        for component in source.components
        if scenario.battlefield_state.unit_placement_or_none(component.unit.unit_instance_id)
        is not None
    )
    eligible_ids: list[str] = []
    for enemy in units:
        enemy_id = enemy.unit_instance_id
        if enemy.owner_player_id == player_id:
            continue
        target_models = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=enemy_id
        )
        if not target_in_range_model_ids(
            attacker_models=source_models,
            target_models=target_models,
            range_inches=range_inches,
        ):
            continue
        if require_unengaged and _enemy_unit_is_within_friendly_engagement_range(
            state=state, player_id=player_id, target_unit_instance_id=enemy_id
        ):
            continue
        if any(
            unit_has_line_of_sight_to_target(
                state=state,
                scenario=scenario,
                ruleset_descriptor=ruleset,
                observing_unit=observer,
                target_unit_id=enemy_id,
                terrain_features=terrain_features,
                terrain_areas=terrain_areas,
                placed_alive_models_only=True,
            )
            for observer in observers
        ):
            eligible_ids.append(enemy_id)
    return tuple(sorted(eligible_ids))


def _visible_enemy_target_is_visible_and_in_range(
    *,
    state: GameState,
    source_unit_instance_id: str,
    target_unit_instance_id: str,
    range_inches: int,
) -> bool:
    if not _units_are_within_range_inches(
        state=state,
        first_unit_instance_id=source_unit_instance_id,
        second_unit_instance_id=target_unit_instance_id,
        distance_inches=range_inches,
    ):
        return False
    scenario = _battlefield_scenario_for_stratagem(state)
    source_unit = _unit_by_id(state=state, unit_instance_id=source_unit_instance_id)
    return unit_has_line_of_sight_to_target(
        state=state,
        scenario=scenario,
        ruleset_descriptor=_stratagem_ruleset_descriptor(),
        observing_unit=source_unit,
        target_unit_id=target_unit_instance_id,
        placed_alive_models_only=False,
        terrain_features=_stratagem_terrain_features(state),
        terrain_areas=shooting_terrain_areas_for_state(state),
    )


def _visible_enemy_range_inches(range_inches: object) -> int:
    if type(range_inches) is not int:
        raise GameLifecycleError("Visible enemy range must be an int.")
    if range_inches <= 0:
        raise GameLifecycleError("Visible enemy range must be greater than zero.")
    return range_inches


def _unit_is_within_enemy_engagement_range(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if rules_unit.owner_player_id != player_id:
        raise GameLifecycleError("Stratagem Engagement source owner drift.")
    return current_rules_unit_is_physically_engaged(
        state=state,
        unit_instance_id=rules_unit.unit_instance_id,
    )


def _enemy_unit_is_within_friendly_engagement_range(
    *,
    state: GameState,
    player_id: str,
    target_unit_instance_id: str,
) -> bool:
    target_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=target_unit_instance_id,
    )
    if target_rules_unit.owner_player_id == player_id:
        raise GameLifecycleError("Stratagem Engagement target owner drift.")
    return any(
        rules_unit_view_by_id(state=state, unit_instance_id=engaged_unit_id).owner_player_id
        == player_id
        for engaged_unit_id in current_physically_engaged_enemy_rules_unit_ids(
            state=state,
            unit_instance_id=target_rules_unit.unit_instance_id,
        )
    )


def _any_models_within_engagement_range(
    *,
    first_models: tuple[Model, ...],
    second_models: tuple[Model, ...],
) -> bool:
    policy = _stratagem_ruleset_descriptor().engagement_policy
    for first_model in first_models:
        for second_model in second_models:
            if first_model.is_within_engagement_range(
                second_model,
                horizontal_inches=policy.horizontal_inches,
                vertical_inches=policy.vertical_inches,
            ):
                return True
    return False


def _geometry_models_for_unit(
    *,
    state: GameState,
    unit_instance_id: str,
) -> tuple[Model, ...]:
    from warhammer40k_core.engine.physical_engagement import physical_geometry_models_for_rules_unit

    return physical_geometry_models_for_rules_unit(
        scenario=_battlefield_scenario_for_stratagem(state), unit_instance_id=unit_instance_id
    )


def _battlefield_scenario_for_stratagem(state: GameState) -> BattlefieldScenario:
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Stratagem battlefield scenario requires battlefield_state.")
    try:
        return battlefield_scenario_for_state(state=state)
    except PlacementError as exc:
        raise GameLifecycleError("Stratagem battlefield scenario is invalid.") from exc


def _stratagem_terrain_features(state: GameState) -> tuple[TerrainFeatureDefinition, ...]:
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Stratagem terrain requires battlefield_state.")
    return battlefield_state.terrain_features


def _stratagem_ruleset_descriptor() -> RulesetDescriptor:
    return RulesetDescriptor.warhammer_40000_eleventh()


def _explosives_visibility_profile() -> WeaponProfile:
    return WeaponProfile(
        profile_id="core-stratagem:explosives:visibility-range",
        name="Explosives Stratagem Visibility Range",
        range_profile=RangeProfile.distance(8),
        attack_profile=AttackProfile.fixed(1),
        skill=CharacteristicValue.from_raw(Characteristic.BALLISTIC_SKILL, 4),
        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 1),
        armor_penetration=CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, 0),
        damage_profile=DamageProfile.fixed(1),
    )


def _unit_owner(*, state: GameState, unit_instance_id: str) -> str | None:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == requested_unit_id:
                return army.player_id
    return None


def _unit_by_id(*, state: GameState, unit_instance_id: str) -> UnitInstance:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == requested_unit_id:
                return unit
    raise GameLifecycleError("unit_instance_id is unknown.")


def _unit_by_id_or_none(*, state: GameState, unit_instance_id: str) -> UnitInstance | None:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == requested_unit_id:
                return unit
    return None


def _reserve_state_for_target(
    *,
    state: GameState,
    target_binding: StratagemTargetBinding,
) -> ReserveState:
    reserve_state = state.reserve_state_for_unit(_require_target_unit_id(target_binding))
    if reserve_state is None:
        raise GameLifecycleError("Stratagem reserve target requires ReserveState.")
    if reserve_state.status is not ReserveStatus.IN_RESERVES:
        raise GameLifecycleError("Stratagem reserve target must be unarrived.")
    return reserve_state


def _unit_for_reserve_state(*, state: GameState, reserve_state: ReserveState) -> RulesUnitView:
    rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=reserve_state.unit_instance_id,
    )
    if rules_unit.owner_player_id != reserve_state.player_id:
        raise GameLifecycleError("ReserveState player does not own its rules unit.")
    return rules_unit


def _reserve_placement_kinds_for_unit(
    *,
    reserve_state: ReserveState,
    unit: RulesUnitView,
) -> tuple[BattlefieldPlacementKind, ...]:
    from warhammer40k_core.engine.while_leading_rule_effects import rules_unit_has_deep_strike

    return placement_kinds_for_reserve_state(
        reserve_state,
        all_components_have_deep_strike=rules_unit_has_deep_strike(unit),
    )


def _reserve_proposal_kind(reserve_state: ReserveState) -> ProposalKind:
    return proposal_kind_for_reserve_state(reserve_state)


def _unit_has_deep_strike_keyword(unit: UnitInstance) -> bool:
    return unit_has_deep_strike(unit)


def _battlefield_scenario(state: GameState) -> BattlefieldScenario:
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Stratagem placement requires battlefield_state.")
    return battlefield_scenario_for_state(state=state)


def _proposal_from_request_payload(payload: JsonValue) -> StratagemTargetProposal | None:
    if not isinstance(payload, dict):
        return None
    proposal_payload = payload.get("proposal_request")
    if not isinstance(proposal_payload, dict):
        return None
    try:
        proposal = StratagemTargetProposal.from_payload(
            cast(StratagemTargetProposalPayload, proposal_payload)
        )
    except (KeyError, GameLifecycleError):  # fmt: skip
        return None
    if proposal.target_binding is not None:
        return None
    return proposal


def _proposal_from_result_payload(payload: JsonValue) -> StratagemTargetProposal | None:
    if not isinstance(payload, dict):
        return None
    proposal_payload = payload.get("proposal")
    if not isinstance(proposal_payload, dict):
        return None
    try:
        return StratagemTargetProposal.from_payload(
            cast(StratagemTargetProposalPayload, proposal_payload)
        )
    except (KeyError, GameLifecycleError):  # fmt: skip
        return None


def _proposal_json_equal(left: JsonValue, right: JsonValue) -> bool:
    # JSON booleans and numbers are distinct; equal number spellings may round-trip.
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, dict):
        return (
            isinstance(right, dict)
            and left.keys() == right.keys()
            and all(_proposal_json_equal(value, right[key]) for key, value in left.items())
        )
    if isinstance(left, list):
        return (
            isinstance(right, list)
            and len(left) == len(right)
            and all(_proposal_json_equal(a, b) for a, b in zip(left, right, strict=True))
        )
    return left == right


def _proposal_context_error(
    *,
    state: GameState,
    request_proposal: StratagemTargetProposal,
    submitted_proposal: StratagemTargetProposal,
) -> str | None:
    if submitted_proposal.proposal_kind != request_proposal.proposal_kind:
        return "wrong_context"
    if submitted_proposal.game_id != request_proposal.game_id:
        return "wrong_context"
    if submitted_proposal.player_id != request_proposal.player_id:
        return "wrong_context"
    if submitted_proposal.stratagem_id != request_proposal.stratagem_id:
        return "wrong_context"
    if not _proposal_json_equal(
        cast(JsonValue, submitted_proposal.catalog_record.to_payload()),
        cast(JsonValue, request_proposal.catalog_record.to_payload()),
    ):
        return "wrong_context"
    if submitted_proposal.battle_round != request_proposal.battle_round:
        return "stale_battle_round"
    if submitted_proposal.phase is not request_proposal.phase:
        return "stale_phase"
    if not _proposal_json_equal(
        cast(JsonValue, submitted_proposal.context.to_payload()),
        cast(JsonValue, request_proposal.context.to_payload()),
    ):
        return "wrong_context"
    return _context_state_drift(state=state, context=request_proposal.context)


def _movement_proposal_request_from_payload(payload: JsonValue) -> MovementProposalRequest | None:
    try:
        return MovementProposalRequest.from_decision_request_payload(payload)
    except (KeyError, GameLifecycleError):  # fmt: skip
        return None


def _placement_proposal_from_result_payload(payload: JsonValue) -> PlacementProposalPayload | None:
    if not isinstance(payload, dict):
        return None
    try:
        return PlacementProposalPayload.from_payload(cast(PlacementProposalPayloadPayload, payload))
    except (KeyError, GameLifecycleError):  # fmt: skip
        return None


def _proposal_request_is_rapid_ingress(proposal_request: MovementProposalRequest) -> bool:
    context = proposal_request.context or {}
    handler = context.get("stratagem_handler_id")
    return handler in {
        CORE_RAPID_INGRESS_HANDLER_ID,
        GENERIC_INGRESS_MOVE_HANDLER_ID,
        GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    }
