# ruff: noqa: E501,F401,F403,F405,I001
# pyright: reportUnusedImport=false
from __future__ import annotations

from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionHookRegistry

from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
    rules_unit_views_from_armies,
)

from collections.abc import Callable
from warhammer40k_core.engine.rapid_ingress_eligibility import rapid_ingress_window_error

from typing import TYPE_CHECKING

from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleIR

from warhammer40k_core.engine.stratagems_imports import *
from warhammer40k_core.engine.stratagems_generic_metadata import (
    CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    EFFECT_SELECTION_KIND_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
    TARGET_FORBIDDEN_IF_FELL_BACK_THIS_TURN_KEY,
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
    TARGET_REQUIRED_CONTEXTUAL_STATUS_KEY,
    TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY,
    TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY,
    TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY,
    COMPANION_EMBARK_WHOLLY_WITHIN_KEY,
    command_engagement_stratagem,
    command_engagement_target_ids,
    companion_embark_unavailable,
    companion_selection_error,
    companion_stratagem_target_id,
    companion_unit_id_or_none,
    objective_selection_error,
    stratagem_turn_unavailable_reason,
    target_in_objective_range,
    unit_arrived_from_reserves_this_turn,
    unit_has_contextual_status,
    visible_enemy_requires_unengaged,
)
from warhammer40k_core.engine.ranged_engagement import TARGET_REQUIRES_ENGAGEMENT_KEY
from warhammer40k_core.engine.stratagems_model import *
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    DEEP_STRIKE_ARRIVING_TARGET_POLICY_ID,
    CHARGE_COMPLETED_UNIT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.stratagems_requests import *
from warhammer40k_core.engine.stratagems_apply import *
from warhammer40k_core.engine.stratagems_selection import *
from warhammer40k_core.engine.stratagem_phase_use_exceptions import (
    phase_use_exception_restriction_violation,
)

# fmt: off
if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerRegistry
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import STRATAGEM_DECISION_TYPE, STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE, STRATAGEM_PROPOSAL_PAYLOAD_KIND, DECLINE_STRATAGEM_WINDOW_OPTION_ID, DECLINE_STRATAGEM_WINDOW_PAYLOAD_KIND, STRATAGEM_WINDOW_DECLINED_EVENT_TYPE, UNSUPPORTED_STRATAGEM_HANDLER_PREFIX, CORE_COMMAND_REROLL_HANDLER_ID, CORE_INSANE_BRAVERY_HANDLER_ID, CORE_RAPID_INGRESS_HANDLER_ID, CORE_NEW_ORDERS_HANDLER_ID, CORE_FIRE_OVERWATCH_HANDLER_ID, CORE_GO_TO_GROUND_HANDLER_ID, CORE_EXPLOSIVES_HANDLER_ID, CORE_HEROIC_INTERVENTION_HANDLER_ID, CORE_COUNTEROFFENSIVE_HANDLER_ID, CORE_CRUSHING_IMPACT_HANDLER_ID, CORE_EPIC_CHALLENGE_HANDLER_ID, GENERIC_INGRESS_MOVE_HANDLER_ID, GENERIC_FORCE_DESPERATE_ESCAPE_HANDLER_ID, GENERIC_RULE_IR_STRATAGEM_HANDLER_ID, COMMAND_REROLL_DICE_CONTEXT_KEY, COMMAND_REROLL_AFFECTED_UNIT_CONTEXT_KEY, INSANE_BRAVERY_TARGET_POLICY_ID, RAPID_INGRESS_TARGET_POLICY_ID, STRATEGIC_RESERVES_INGRESS_TARGET_POLICY_ID, NEW_ORDERS_TARGET_POLICY_ID, FIRE_OVERWATCH_TARGET_POLICY_ID, GO_TO_GROUND_TARGET_POLICY_ID, SELECTED_TARGET_CONTROLLED_OBJECTIVE_INFANTRY_TARGET_POLICY_ID, EXPLOSIVES_TARGET_POLICY_ID, SMOKESCREEN_TARGET_POLICY_ID, HEROIC_INTERVENTION_TARGET_POLICY_ID, COUNTEROFFENSIVE_TARGET_POLICY_ID, CRUSHING_IMPACT_TARGET_POLICY_ID, EPIC_CHALLENGE_TARGET_POLICY_ID, SELECTED_TO_MOVE_TARGET_POLICY_ID, JUST_FELL_BACK_UNIT_TARGET_POLICY_ID, JUST_SHOT_UNIT_TARGET_POLICY_ID, ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID, EXPLOSIVES_TARGET_CONTEXT_KEY, CRUSHING_IMPACT_ENEMY_TARGET_CONTEXT_KEY, CRUSHING_IMPACT_MODEL_CONTEXT_KEY, EPIC_CHALLENGE_CHARACTER_MODEL_CONTEXT_KEY, HEROIC_INTERVENTION_MODE_CONTEXT_KEY, HEROIC_INTERVENTION_MODE_LEAP_TO_DEFEND, HEROIC_INTERVENTION_MODE_INTO_THE_FRAY, SELECTED_TARGET_UNIT_CONTEXT_KEY, SELECTED_TO_MOVE_UNIT_CONTEXT_KEY, JUST_FELL_BACK_UNIT_CONTEXT_KEY, JUST_SHOT_UNIT_CONTEXT_KEY, HIT_TARGET_UNIT_CONTEXT_KEY, DESTROYED_TARGET_UNIT_CONTEXT_KEY, DESTROYED_ENEMY_UNIT_CONTEXT_KEY, HIT_ENEMY_UNIT_EFFECT_SELECTION_KIND, HIT_ENEMY_UNIT_CONTEXT_KEY, ENGAGED_ENEMY_UNIT_EFFECT_SELECTION_KIND, ENGAGED_ENEMY_UNIT_CONTEXT_KEY, ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY, FALL_BACK_UNIT_CONTEXT_KEY, FALL_BACK_MODE_CONTEXT_KEY, FORCED_FALL_BACK_DESPERATE_ESCAPE_EFFECT_KIND, FIRE_OVERWATCH_TRIGGER_CONTEXT_KEY, FIRE_OVERWATCH_MAX_RANGE_INCHES, HEROIC_INTERVENTION_TARGET_RANGE_INCHES, HEROIC_INTERVENTION_INTO_THE_FRAY_TARGET_RANGE_INCHES, CRUSHING_IMPACT_MAX_MORTAL_WOUNDS_PER_UNIT, StratagemAvailabilityKind, StratagemCategory, StratagemTargetKind, StratagemUseRecordPayload, StratagemTimingDescriptorPayload, StratagemRestrictionPolicyPayload, StratagemTargetSpecPayload, StratagemDefinitionPayload, StratagemCatalogRecordPayload, StratagemEligibilityContextPayload, StratagemTargetBindingPayload, StratagemTargetProposalPayload, StratagemTimingDescriptor, StratagemRestrictionPolicy, StratagemTargetSpec, StratagemDefinition, StratagemCatalogRecord, StratagemCatalogIndex, StratagemEligibilityContext, StratagemTargetBinding, StratagemTargetProposal, StratagemUseRequest, StratagemUseRecord
    from warhammer40k_core.engine.stratagems_requests import request_stratagem_use, request_stratagem_use_from_index, _request_stratagem_use_with_options, create_stratagem_use_decision_request, stratagem_decline_option, stratagem_decline_payload, is_stratagem_window_decline_result, stratagem_window_decline_allowed, stratagem_window_context_from_request, stratagem_window_decline_event_payload, stratagem_window_declined_for_context, stratagem_use_options, stratagem_use_options_from_index, stratagem_use_options_for_handler_from_index, hit_enemy_unit_effect_selection, engaged_enemy_unit_effect_selection, _stratagem_use_options_for_records, _effect_selections_for_binding, request_stratagem_target_proposal, create_stratagem_target_proposal_decision_request, stratagem_target_proposal_request_payload, stratagem_target_proposal_from_index
    from warhammer40k_core.engine.stratagems_apply import invalid_stratagem_use_status, apply_stratagem_decision, _apply_stratagem_use, invalid_stratagem_target_proposal_status, apply_stratagem_target_proposal, is_stratagem_placement_proposal_request, invalid_stratagem_placement_proposal_status, apply_stratagem_placement_proposal
    from warhammer40k_core.engine.stratagems_selection import stratagem_availability_kind_from_token, stratagem_category_from_token, stratagem_target_kind_from_token, _stratagem_decision_option, _effect_selection_token, _stratagem_selection_from_result_payload, _require_stratagem_selection, stratagem_selection_from_decision_result, stratagem_selection_from_target_proposal_result, _record_is_available_for_context, _stratagem_unavailable_reason, _context_state_drift, _detachment_gate_allows, _effect_selection_error, _selected_command_point_cost, _selected_command_point_cost_result, _heroic_intervention_mode_error, _heroic_intervention_mode, _heroic_intervention_mode_additional_cost, _heroic_intervention_mode_costs, _required_effect_selection_fields_error, _effect_selection_string_or_none
    from warhammer40k_core.engine.stratagems_targeting import _target_binding_error, _target_unit_owner, _target_unit_has_keyword, _target_unit_within_controlled_objective_range, _objective_control_result_has_unit, _target_unit_satisfies_required_keywords, _target_unit_satisfies_required_keywords_any, _target_unit_satisfies_required_faction_keywords, _unit_has_keyword, _canonical_keyword, _active_tactical_secondary_cards, _battle_shock_test_unit_ids, _rapid_ingress_unit_ids, _strategic_reserves_ingress_unit_ids, _deep_strike_arriving_unit_ids, _command_reroll_context_error, _command_reroll_roll_class, _command_reroll_state, _command_reroll_affected_unit_id, _command_reroll_permission, _selected_target_context_error, _selected_target_unit_ids_or_none, _selected_to_fight_target_context_error, _selected_to_fight_unit_id_or_none, _selected_to_move_target_context_error, _selected_to_move_unit_id_or_none, _selected_to_shoot_target_context_error, _selected_to_shoot_unit_id_or_none, _just_fell_back_target_context_error, _just_fell_back_unit_id_or_none, _just_shot_target_context_error, _just_shot_unit_id_or_none, _hit_target_unit_ids_or_empty, _engaged_enemy_unit_ids_or_empty, _effect_selection_required_target_keywords, _target_unit_has_all_keywords, destroyed_target_unit_ids_from_context, destroyed_enemy_unit_ids_from_context, _identifier_list_from_trigger_payload, _hit_enemy_unit_id_or_none, _engaged_enemy_unit_id_or_none, _engaged_with_fall_back_unit_target_context_error, _fall_back_unit_id_or_none, _engaged_fall_back_target_unit_ids, _fire_overwatch_target_binding_error
    from warhammer40k_core.engine.stratagems_geometry import _heroic_intervention_target_binding_error, _crushing_impact_context_error, _counteroffensive_target_context_error, _epic_challenge_context_error, _units_are_within_range_inches, _friendly_unit_within_enemy_range, _units_are_engaged, _model_engaged_with_unit, _geometry_model_for_model_id, _model_is_alive_and_placed, _model_toughness, _crushing_impact_enemy_target_id_or_none, _crushing_impact_model_id_or_none, _epic_challenge_character_model_id_or_none, _explosives_context_error, _explosives_target_unit_id, _explosives_target_unit_id_or_none, _explosives_target_is_visible_and_in_range, _unit_is_within_enemy_engagement_range, _enemy_unit_is_within_friendly_engagement_range, _any_models_within_engagement_range, _geometry_models_for_unit, _battlefield_scenario_for_stratagem, _stratagem_terrain_features, _stratagem_ruleset_descriptor, _explosives_visibility_profile, _unit_owner, _unit_by_id, _unit_by_id_or_none, _reserve_state_for_target, _unit_for_reserve_state, _reserve_placement_kinds_for_unit, _reserve_proposal_kind, _unit_has_deep_strike_keyword, _battlefield_scenario, _proposal_from_request_payload, _proposal_from_result_payload, _proposal_context_error, _movement_proposal_request_from_payload, _placement_proposal_from_result_payload, _proposal_request_is_rapid_ingress
    from warhammer40k_core.engine.stratagems_ingress import _apply_rapid_ingress_placement, _strategic_reserve_rule_for_ingress_request, _proposal_request_marks_movement_phase_arrival, _request_rapid_ingress_placement_retry
    from warhammer40k_core.engine.stratagems_core_handlers import _stratagem_use_from_proposal_context, _apply_supported_stratagem_handler, _validate_supported_stratagem_handler_available, _validate_supported_stratagem_handler_preflight, _generic_rule_ir_from_stratagem_payload, _apply_generic_rule_ir_stratagem_handler, _apply_command_reroll_handler, is_command_reroll_decision_request, invalid_command_reroll_decision_status, apply_command_reroll_decision, _command_reroll_request_context, _apply_insane_bravery_handler, _apply_rapid_ingress_handler, _apply_ingress_move_handler, _ingress_move_effect_payload, _apply_force_desperate_escape_handler
    from warhammer40k_core.engine.stratagems_tactical_secondaries import _apply_new_orders_handler
    from warhammer40k_core.engine.stratagems_fire_overwatch import _apply_fire_overwatch_handler
    from warhammer40k_core.engine.stratagems_effect_handlers import _apply_go_to_ground_handler, _apply_explosives_handler, apply_explosives_mortal_wound_feel_no_pain_decision, _emit_explosives_resolved, _apply_counteroffensive_handler, _apply_crushing_impact_handler, _apply_epic_challenge_handler, _apply_heroic_intervention_handler, _apply_stratagem_mortal_wounds, _heroic_intervention_reachable_target_distances, _enemy_unit_ids_for_player, _closest_unit_distance_inches
    from warhammer40k_core.engine.stratagems_validation import _apply_command_point_effects, _stratagem_handler_is_unsupported, _next_stratagem_use_id, _target_binding_token, _require_target_unit_id, _target_secondary_mission_id, _validate_catalog_records, _require_decline_event_fields, _invalid, _validate_identifier, _validate_optional_identifier, _validate_identifier_tuple, _validate_stratagem_affected_unit_ids, _validate_optional_phase, _validate_target_policy_id, _validate_positive_int, _validate_non_negative_int, _validate_bool
# fmt: on

__all__ = (
    "_attached_unit_id_for_component",
    "_canonical_stratagem_affected_unit_id",
    "_enumerated_target_bindings",
    "_handler_unavailable_reason",
    "_restriction_violation",
    "_rules_unit_owner",
    "_same_stratagem_phase",
    "_stratagem_affected_unit_ids",
    "_stratagem_targeted_unit_ids",
    "_unit_has_runtime_attached_role",
    "derive_recorded_stratagem_use_unit_ids",
    "derive_stratagem_use_unit_ids",
)


def derive_stratagem_use_unit_ids(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the canonical targeted and affected IDs owned by a selection."""
    return (
        _stratagem_targeted_unit_ids(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        ),
        _stratagem_affected_unit_ids(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        ),
    )


def derive_recorded_stratagem_use_unit_ids(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
    recorded_targeted_unit_ids: tuple[str, ...],
    recorded_affected_unit_ids: tuple[str, ...],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Re-derive immutable use IDs without recanonicalizing historical topology."""
    validated_targeted_ids = _validate_stratagem_affected_unit_ids(recorded_targeted_unit_ids)
    validated_affected_ids = _validate_stratagem_affected_unit_ids(recorded_affected_unit_ids)
    targeted_ids = _stratagem_targeted_unit_ids(
        state=state,
        definition=definition,
        context=context,
        target_binding=target_binding,
        effect_selection=effect_selection,
        unit_id_resolver=lambda raw_id: _recorded_stratagem_unit_id(
            state=state,
            raw_unit_id=raw_id,
            recorded_unit_ids=validated_targeted_ids,
        ),
    )
    affected_ids = _stratagem_affected_unit_ids(
        state=state,
        definition=definition,
        context=context,
        target_binding=target_binding,
        effect_selection=effect_selection,
        unit_id_resolver=lambda raw_id: _recorded_stratagem_unit_id(
            state=state,
            raw_unit_id=raw_id,
            recorded_unit_ids=validated_affected_ids,
        ),
    )
    if targeted_ids != validated_targeted_ids or affected_ids != validated_affected_ids:
        raise GameLifecycleError("Recorded Stratagem unit identity set drift.")
    return targeted_ids, affected_ids


def _handler_unavailable_reason(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
    ruleset_descriptor: RulesetDescriptor | None,
) -> str | None:
    if (
        target_binding is not None
        and (target_id := target_binding.target_unit_instance_id) is not None
        and isinstance(definition.effect_payload, dict)
        and _optional_generic_metadata_bool(
            definition.effect_payload, key=TARGET_REQUIRES_ENGAGEMENT_KEY
        )
        and not _unit_is_within_enemy_engagement_range(
            state=state, player_id=context.player_id, unit_instance_id=target_id
        )
    ):
        return "target_requires_engagement_range"
    if (
        target_binding is not None
        and isinstance(definition.effect_payload, dict)
        and COMPANION_EMBARK_WHOLLY_WITHIN_KEY in definition.effect_payload
        and companion_embark_unavailable(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            companion_unit_id=companion_unit_id_or_none(effect_selection),
        )
    ):
        return "companion_embark_unavailable"
    if definition.handler_id == CORE_COMMAND_REROLL_HANDLER_ID:
        return _command_reroll_context_error(
            state=state,
            definition=definition,
            context=context,
        )
    if definition.handler_id == CORE_INSANE_BRAVERY_HANDLER_ID:
        if target_binding is None:
            if _battle_shock_test_unit_ids(state=state, player_id=context.player_id):
                return None
            return "no_eligible_battle_shock_test"
        return None
    if definition.handler_id == CORE_RAPID_INGRESS_HANDLER_ID:
        window_error = rapid_ingress_window_error(state=state, player_id=context.player_id)
        if window_error is not None:
            return window_error
        if target_binding is None:
            return (
                None
                if _rapid_ingress_unit_ids(state=state, player_id=context.player_id)
                else ("no_eligible_reserve_unit")
            )
        return None
    if definition.handler_id == GENERIC_INGRESS_MOVE_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.END_PHASE:
            return "ingress_move_requires_end_phase"
        if context.phase is not BattlePhase.MOVEMENT:
            return "ingress_move_requires_movement_phase"
        if target_binding is None:
            return (
                None
                if _strategic_reserves_ingress_unit_ids(state=state, player_id=context.player_id)
                else "no_eligible_strategic_reserve_unit"
            )
        return None
    if definition.handler_id == GENERIC_FORCE_DESPERATE_ESCAPE_HANDLER_ID:
        if context.trigger_kind is not (
            TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_SELECTED_TO_FALL_BACK
        ):
            return "force_desperate_escape_requires_fall_back_selection_trigger"
        if context.phase is not BattlePhase.MOVEMENT:
            return "force_desperate_escape_requires_movement_phase"
        if context.active_player_id == context.player_id:
            return "force_desperate_escape_requires_opponent_turn"
        if _fall_back_unit_id_or_none(context) is None:
            return "missing_fall_back_unit_context"
        if target_binding is None:
            return (
                None
                if _engaged_fall_back_target_unit_ids(
                    state=state,
                    player_id=context.player_id,
                    context=context,
                    canonical=(
                        definition.target_spec.target_policy_id
                        == CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID
                    ),
                )
                else "no_eligible_engaged_unit"
            )
        return None
    if definition.handler_id == CORE_NEW_ORDERS_HANDLER_ID:
        if target_binding is None:
            return (
                None
                if _active_tactical_secondary_cards(
                    state=state,
                    player_id=context.player_id,
                )
                else "no_active_tactical_secondary_card"
            )
        return None
    if definition.handler_id == CORE_FIRE_OVERWATCH_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.END_PHASE:
            return "fire_overwatch_requires_end_opponent_movement_phase"
        if context.phase is not BattlePhase.MOVEMENT:
            return "fire_overwatch_requires_movement_phase"
        if context.active_player_id == context.player_id:
            return "fire_overwatch_requires_opponent_turn"
        return None
    if definition.handler_id in {
        CORE_GO_TO_GROUND_HANDLER_ID,
    }:
        if context.active_player_id == context.player_id:
            return "defensive_stratagem_requires_opponent_turn"
        selected_context_error = _selected_target_context_error(
            state=state,
            context=context,
            target_binding=target_binding,
        )
        if selected_context_error is not None:
            return selected_context_error
        return None
    if definition.handler_id == CORE_EXPLOSIVES_HANDLER_ID:
        if context.active_player_id != context.player_id:
            return "explosives_requires_own_shooting_phase"
        if target_binding is None:
            return None
        return _explosives_context_error(
            state=state,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        )
    if definition.handler_id == CORE_HEROIC_INTERVENTION_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.END_PHASE:
            return "heroic_intervention_requires_end_charge_phase"
        if context.phase is not BattlePhase.CHARGE:
            return "heroic_intervention_requires_charge_phase"
        if context.active_player_id == context.player_id:
            return "heroic_intervention_requires_opponent_turn"
        return None
    if definition.handler_id == CORE_COUNTEROFFENSIVE_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_FOUGHT:
            return "counteroffensive_requires_enemy_fought_trigger"
        if context.phase is not BattlePhase.FIGHT:
            return "counteroffensive_requires_fight_phase"
        if context.active_player_id is None:
            return "counteroffensive_requires_active_player"
        if target_binding is not None:
            return _counteroffensive_target_context_error(
                state=state,
                context=context,
                target_binding=target_binding,
                ruleset_descriptor=ruleset_descriptor,
                respect_ordering_band=False,
            )
        return None
    if definition.handler_id == CORE_CRUSHING_IMPACT_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.AFTER_UNIT_ENDS_CHARGE_MOVE:
            return "crushing_impact_requires_charge_move_trigger"
        if context.phase is not BattlePhase.CHARGE:
            return "crushing_impact_requires_charge_phase"
        if context.active_player_id != context.player_id:
            return "crushing_impact_requires_own_charge_phase"
        if target_binding is None:
            return None
        return _crushing_impact_context_error(
            state=state,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        )
    if definition.handler_id == CORE_EPIC_CHALLENGE_HANDLER_ID:
        if context.trigger_kind is not TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT:
            return "epic_challenge_requires_selected_to_fight_trigger"
        if context.phase is not BattlePhase.FIGHT:
            return "epic_challenge_requires_fight_phase"
        if target_binding is None:
            return None
        return _epic_challenge_context_error(
            state=state,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        )
    if definition.handler_id == GENERIC_RULE_IR_STRATAGEM_HANDLER_ID:
        _rule_ir_from_stratagem_definition(definition)
    elif not (
        isinstance(definition.effect_payload, dict)
        and definition.effect_payload.get("use_target_constraints") is True
    ):
        return None
    return _generic_rule_ir_stratagem_unavailable_reason(
        state=state,
        definition=definition,
        context=context,
        target_binding=target_binding,
        effect_selection=effect_selection,
    )


def _restriction_violation(
    *,
    state: GameState,
    player_id: str,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue = None,
) -> str | None:
    policy = definition.restriction_policy
    previous_uses = state.stratagem_use_records_for_player(player_id)
    payload = definition.effect_payload
    if (
        isinstance(payload, dict)
        and _optional_generic_metadata_bool(payload, key="once_per_battle_round")
        and any(
            use.stratagem_id == definition.stratagem_id and use.battle_round == context.battle_round
            for use in previous_uses
        )
    ):
        return "once_per_battle_round"
    if policy.same_stratagem_per_phase:
        phase_use_violation = phase_use_exception_restriction_violation(
            state=state,
            player_id=player_id,
            definition=definition,
            context=context,
            target_binding=target_binding,
            previous_uses=previous_uses,
        )
        if phase_use_violation is not None:
            return phase_use_violation
    if policy.once_per_turn and any(
        use.stratagem_id == definition.stratagem_id
        and use.battle_round == context.battle_round
        and use.player_id == player_id
        for use in previous_uses
    ):
        return "once_per_turn"
    if policy.once_per_battle and any(
        use.stratagem_id == definition.stratagem_id for use in previous_uses
    ):
        return "once_per_battle"
    if (
        policy.once_per_target_per_phase
        and target_binding is not None
        and target_binding.target_unit_instance_id is not None
        and any(
            use.stratagem_id == definition.stratagem_id
            and _same_stratagem_phase(use=use, context=context)
            and use.target_binding.target_unit_instance_id == target_binding.target_unit_instance_id
            for use in previous_uses
        )
    ):
        return "once_per_target_per_phase"
    targeted_unit_ids = _stratagem_targeted_unit_ids(
        state=state,
        definition=definition,
        context=context,
        target_binding=target_binding,
        effect_selection=effect_selection,
    )
    if policy.same_unit_target_per_phase and targeted_unit_ids:
        targeted_unit_id_set = set(targeted_unit_ids)
        if any(
            _same_stratagem_phase(use=use, context=context)
            and targeted_unit_id_set.intersection(use.targeted_unit_instance_ids)
            for use in previous_uses
        ):
            return "targeted_unit_already_stratagem_target"
    return None


def _same_stratagem_phase(*, use: StratagemUseRecord, context: StratagemEligibilityContext) -> bool:
    return (
        use.battle_round == context.battle_round
        and use.phase is context.phase
        and use.active_player_id == context.active_player_id
    )


def _stratagem_targeted_unit_ids(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue = None,
    unit_id_resolver: Callable[[str], str] | None = None,
) -> tuple[str, ...]:
    raw_unit_ids: list[str] = []
    if target_binding is not None and target_binding.target_unit_instance_id is not None:
        raw_unit_ids.append(target_binding.target_unit_instance_id)
    companion = companion_stratagem_target_id(definition, effect_selection)
    if companion is not None:
        raw_unit_ids.append(companion)
    if not raw_unit_ids:
        return ()
    return _validate_stratagem_affected_unit_ids(
        tuple(
            (
                _canonical_stratagem_affected_unit_id(
                    state=state,
                    unit_instance_id=unit_instance_id,
                )
                if unit_id_resolver is None
                else unit_id_resolver(unit_instance_id)
            )
            for unit_instance_id in raw_unit_ids
        )
    )


def _stratagem_affected_unit_ids(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue = None,
    unit_id_resolver: Callable[[str], str] | None = None,
) -> tuple[str, ...]:
    raw_unit_ids: list[str] = []
    if target_binding is not None and target_binding.target_unit_instance_id is not None:
        raw_unit_ids.append(target_binding.target_unit_instance_id)
    if definition.handler_id == CORE_EXPLOSIVES_HANDLER_ID and target_binding is not None:
        explosives_target_id = _explosives_target_unit_id_or_none(effect_selection)
        if explosives_target_id is not None:
            raw_unit_ids.append(explosives_target_id)
    if definition.handler_id == CORE_CRUSHING_IMPACT_HANDLER_ID and target_binding is not None:
        crushing_target_id = _crushing_impact_enemy_target_id_or_none(effect_selection)
        if crushing_target_id is not None:
            raw_unit_ids.append(crushing_target_id)
    if _definition_forces_fall_back_unit_desperate_escape(definition, target_binding):
        fall_back_unit_id = _fall_back_unit_id_or_none(context)
        if fall_back_unit_id is not None:
            raw_unit_ids.append(fall_back_unit_id)
    hit_enemy_unit_id = _hit_enemy_unit_id_or_none(effect_selection)
    if hit_enemy_unit_id is not None:
        raw_unit_ids.append(hit_enemy_unit_id)
    engaged_enemy_unit_id = _engaged_enemy_unit_id_or_none(effect_selection)
    if engaged_enemy_unit_id is not None:
        raw_unit_ids.append(engaged_enemy_unit_id)
    if isinstance(effect_selection, dict) and (
        effect_selection.get("effect_selection_kind") == VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND
    ):
        visible_enemy_unit_id = effect_selection.get(VISIBLE_ENEMY_UNIT_CONTEXT_KEY)
        if type(visible_enemy_unit_id) is str:
            raw_unit_ids.append(visible_enemy_unit_id)
    companion_unit_id = companion_unit_id_or_none(effect_selection)
    if companion_unit_id is not None:
        raw_unit_ids.append(companion_unit_id)
    if (
        command_engagement_stratagem(definition.effect_payload)
        and target_binding is not None
        and (source_id := target_binding.target_unit_instance_id) is not None
    ):
        engaged_ids = command_engagement_target_ids(context, source_id, definition.effect_payload)
        if engaged_ids is None:
            raise GameLifecycleError("Command engagement affected units lack a target snapshot.")
        raw_unit_ids.extend(engaged_ids)
    if not raw_unit_ids:
        return ()
    return _validate_stratagem_affected_unit_ids(
        tuple(
            (
                _canonical_stratagem_affected_unit_id(
                    state=state,
                    unit_instance_id=unit_instance_id,
                )
                if unit_id_resolver is None
                else unit_id_resolver(unit_instance_id)
            )
            for unit_instance_id in raw_unit_ids
        )
    )


def _recorded_stratagem_unit_id(
    *,
    state: GameState,
    raw_unit_id: str,
    recorded_unit_ids: tuple[str, ...],
) -> str:
    from warhammer40k_core.engine.rules_units import rules_unit_identities_share_lineage

    matches = tuple(
        recorded_id
        for recorded_id in recorded_unit_ids
        if rules_unit_identities_share_lineage(
            state=state,
            first_unit_instance_id=raw_unit_id,
            second_unit_instance_id=recorded_id,
        )
    )
    if len(matches) != 1:
        raise GameLifecycleError("Recorded Stratagem unit identity is historically ambiguous.")
    return matches[0]


def _canonical_stratagem_affected_unit_id(
    *,
    state: GameState,
    unit_instance_id: str,
) -> str:
    requested_unit_id = _validate_identifier("affected_unit_instance_id", unit_instance_id)
    from warhammer40k_core.engine.rules_units import current_rules_unit_views_for_identity

    current_views = current_rules_unit_views_for_identity(
        state=state,
        unit_instance_id=requested_unit_id,
    )
    if not current_views:
        raise GameLifecycleError("Stratagem affected unit has no current rules-unit view.")
    owners = {view.owner_player_id for view in current_views}
    if len(owners) != 1:
        raise GameLifecycleError("Stratagem affected unit owner is ambiguous.")
    if requested_unit_id.startswith("attached-unit:") or len(current_views) > 1:
        return requested_unit_id
    current_view = next(iter(current_views))
    if (
        current_view.is_attached_rules_unit
        and requested_unit_id in current_view.component_unit_instance_ids
    ):
        return current_view.unit_instance_id
    historical_attached_records = tuple(
        record
        for record in state.starting_attached_unit_records
        if requested_unit_id in record.component_unit_instance_ids
    )
    if len(historical_attached_records) > 1:
        raise GameLifecycleError("Stratagem affected unit attachment lineage is ambiguous.")
    if not historical_attached_records:
        starting_strength_attached_id = _attached_unit_id_for_component(
            state=state,
            unit_instance_id=requested_unit_id,
        )
        if starting_strength_attached_id is not None:
            return starting_strength_attached_id
    unit = _unit_by_id_or_none(state=state, unit_instance_id=requested_unit_id)
    if unit is not None and _unit_has_keyword(unit, "ATTACHED_UNIT"):
        return requested_unit_id
    if unit is not None and _unit_has_runtime_attached_role(unit):
        raise GameLifecycleError("Runtime attached unit requires attached-unit identity.")
    return requested_unit_id


def _definition_forces_fall_back_unit_desperate_escape(
    definition: StratagemDefinition,
    target_binding: StratagemTargetBinding | None,
) -> bool:
    if target_binding is None:
        return False
    if definition.handler_id == GENERIC_FORCE_DESPERATE_ESCAPE_HANDLER_ID:
        return True
    if definition.handler_id != GENERIC_RULE_IR_STRATAGEM_HANDLER_ID:
        return False
    rule_ir = _rule_ir_from_stratagem_definition(definition)
    return any(
        effect.kind is RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS
        for clause in rule_ir.clauses
        for effect in clause.effects
    )


def _generic_rule_ir_stratagem_unavailable_reason(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
) -> str | None:
    effect_payload = definition.effect_payload
    if not isinstance(effect_payload, dict):
        raise GameLifecycleError("Generic RuleIR stratagem effect payload must be an object.")
    trigger_context_error = _generic_required_trigger_context_error(
        effect_payload=effect_payload,
        context=context,
    )
    if trigger_context_error is not None:
        return trigger_context_error
    if command_engagement_stratagem(effect_payload) and target_binding is not None:
        from warhammer40k_core.engine.physical_engagement import (
            current_physically_engaged_enemy_rules_unit_ids,
        )

        source_id = target_binding.target_unit_instance_id
        from warhammer40k_core.engine.command_shock_radius import RADIUS, radius_targets

        if source_id is None:
            return "command_engagement_source_missing"
        actual = command_engagement_target_ids(context, source_id, effect_payload)
        if actual is None:
            return "command_engagement_target_snapshot_missing"
        expected = (
            radius_targets(state, source_id, effect_payload[RADIUS])
            if RADIUS in effect_payload
            else current_physically_engaged_enemy_rules_unit_ids(
                state=state, unit_instance_id=source_id
            )
        )
        if actual != expected:
            return "command_engagement_target_snapshot_drift"
    if target_binding is not None:
        from warhammer40k_core.engine.paid_transport_disembark import (
            paid_disembark_unavailable_reason,
        )

        paid_error = paid_disembark_unavailable_reason(
            state=state,
            context=context,
            effect_payload=effect_payload,
            transport_id=target_binding.target_unit_instance_id,
        )
        if paid_error is not None:
            return paid_error
    if _optional_generic_metadata_bool(effect_payload, key="requires_objective_marker"):
        from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries

        if (
            state.mission_setup is None
            or state.battlefield_state is None
            or not any(
                objective.marker is not None for objective in mission_objective_geometries(state)
            )
        ):
            return "stratagem_requires_objective_marker"
    turn_error = stratagem_turn_unavailable_reason(definition=definition, context=context)
    if turn_error is not None:
        return turn_error
    target_unit_id = target_binding.target_unit_instance_id if target_binding is not None else None
    if (
        target_unit_id is not None
        and _optional_generic_metadata_bool(effect_payload, key="target_requires_objective_range")
        and not target_in_objective_range(state, target_unit_id)
    ):
        return "target_outside_objective_range"
    exclusive_stratagem = _optional_generic_metadata_identifier(
        effect_payload, key=TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY
    )
    if (
        target_unit_id is not None
        and exclusive_stratagem is not None
        and any(
            use.stratagem_id == exclusive_stratagem
            and use.player_id == context.player_id
            and use.battle_round == context.battle_round
            and use.active_player_id == context.active_player_id
            and use.phase is context.phase
            and target_unit_id in use.targeted_unit_instance_ids
            for use in state.stratagem_use_records
        )
    ):
        return "target_used_exclusive_stratagem_this_phase"
    if (
        _optional_generic_metadata_bool(
            effect_payload,
            key="target_forbidden_if_battle_shocked",
        )
        and target_unit_id is not None
        and target_unit_id in state.battle_shocked_unit_ids
    ):
        return "target_battle_shocked"
    if (
        _optional_generic_metadata_bool(
            effect_payload,
            key="target_forbidden_if_within_engagement_range",
        )
        and target_unit_id is not None
        and _unit_is_within_enemy_engagement_range(
            state=state,
            player_id=context.player_id,
            unit_instance_id=target_unit_id,
        )
    ):
        return "target_within_engagement_range"
    if (
        target_unit_id is not None
        and _optional_generic_metadata_bool(
            effect_payload,
            key=TARGET_FORBIDDEN_IF_FELL_BACK_THIS_TURN_KEY,
        )
        and _rules_unit_owner(state=state, unit_instance_id=target_unit_id) == context.player_id
    ):
        unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
        if any(
            state.fell_back_unit_state_for_unit(
                player_id=context.player_id,
                battle_round=context.battle_round,
                unit_instance_id=unit_id,
            )
            is not None
            for unit_id in (unit.unit_instance_id, *unit.component_unit_instance_ids)
        ):
            return "target_fell_back_this_turn"
    target_trigger_list_key = _optional_generic_metadata_identifier(
        effect_payload,
        key=TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    )
    if target_trigger_list_key is not None and target_unit_id is not None:
        trigger_payload = context.trigger_payload
        if not isinstance(trigger_payload, dict):
            return "missing_trigger_payload"
        allowed_unit_ids = _generic_trigger_identifier_list(
            trigger_payload=trigger_payload,
            key=target_trigger_list_key,
            field_name=f"Generic trigger context {target_trigger_list_key}",
        )
        if target_unit_id not in allowed_unit_ids:
            return "target_unit_not_in_trigger_context"
    if target_unit_id is not None and _optional_generic_metadata_bool(
        effect_payload, key=TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY
    ):
        from warhammer40k_core.engine.surge_movement import surge_ineligibility

        surge_error = surge_ineligibility(state, target_unit_id)
        if surge_error is not None:
            return surge_error
    if (
        _optional_generic_metadata_bool(
            effect_payload,
            key=TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY,
        )
        and target_unit_id is not None
        and not unit_arrived_from_reserves_this_turn(state=state, unit_instance_id=target_unit_id)
    ):
        return "target_unit_not_arrived_from_reserves_this_turn"
    from warhammer40k_core.engine.charge_effects import (
        REQUIRES_NORMAL_TRANSPORT,
        disembarked_from_normal_move_transport,
    )

    if (
        target_unit_id is not None
        and _optional_generic_metadata_bool(effect_payload, key=REQUIRES_NORMAL_TRANSPORT)
        and not disembarked_from_normal_move_transport(state, context.player_id, target_unit_id)
    ):
        return "target_not_disembarked_from_normal_move_transport"
    if target_unit_id is not None and _optional_generic_metadata_bool(
        effect_payload, key=TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY
    ):
        from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
            rules_unit_charged_this_turn,
        )

        if not rules_unit_charged_this_turn(state=state, unit_instance_id=target_unit_id):
            return "target_unit_did_not_make_charge_move_this_turn"
    if target_unit_id is not None and _optional_generic_metadata_bool(
        effect_payload, key=TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY
    ):
        from warhammer40k_core.engine.fight_eligibility_queries import (
            unit_was_selected_to_fight_this_phase,
        )

        fight_state = state.fight_phase_state
        if fight_state is None:
            return "missing_fight_selection_state"
        if unit_was_selected_to_fight_this_phase(
            state=state, fight_state=fight_state, unit_instance_id=target_unit_id
        ):
            return "target_already_selected_to_fight"
    target_contextual_status = _optional_generic_metadata_identifier(
        effect_payload,
        key=TARGET_REQUIRED_CONTEXTUAL_STATUS_KEY,
    )
    if (
        target_contextual_status is not None
        and target_unit_id is not None
        and not unit_has_contextual_status(
            state=state,
            player_id=context.player_id,
            unit_instance_id=target_unit_id,
            status=target_contextual_status,
        )
    ):
        return "target_unit_missing_contextual_status"
    if (
        effect_payload.get(EFFECT_SELECTION_KIND_KEY)
        == SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND
    ):
        companion_error = companion_selection_error(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        )
        if companion_error is not None:
            return companion_error
    if (
        effect_payload.get(EFFECT_SELECTION_KIND_KEY)
        == CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND
    ):
        objective_error = objective_selection_error(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
        )
        if objective_error is not None:
            return objective_error
    if effect_payload.get(EFFECT_SELECTION_KIND_KEY) == VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND:
        visible_enemy_error = _visible_enemy_selection_error(
            state=state,
            context=context,
            target_binding=target_binding,
            effect_selection=effect_selection,
            effect_payload=effect_payload,
        )
        if visible_enemy_error is not None:
            return visible_enemy_error
    from warhammer40k_core.engine.movement_charge_stratagem import (
        TRIGGER_RANGE,
        fall_back_charge_target_error,
    )

    if TRIGGER_RANGE in effect_payload:
        return fall_back_charge_target_error(
            state=state,
            context=context,
            target_unit_id=target_unit_id,
            trigger_range=effect_payload[TRIGGER_RANGE],
            metadata=effect_payload,
        )
    effect_selection_battle_shock_key = _optional_generic_metadata_identifier(
        effect_payload,
        key="effect_selection_unit_forbidden_if_battle_shocked",
    )
    if effect_selection_battle_shock_key is not None:
        selected_unit_id = _generic_effect_selection_identifier_or_none(
            effect_selection=effect_selection,
            key=effect_selection_battle_shock_key,
        )
        if selected_unit_id is not None and selected_unit_id in state.battle_shocked_unit_ids:
            return "target_already_battle_shocked"
    return None


def _visible_enemy_selection_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
    effect_payload: dict[str, JsonValue],
) -> str | None:
    source_context_key = effect_payload.get(VISIBLE_ENEMY_SOURCE_UNIT_CONTEXT_KEY)
    if source_context_key != TARGET_BINDING_UNIT_CONTEXT_KEY:
        raise GameLifecycleError("Visible enemy selection requires target binding source metadata.")
    raw_range = effect_payload.get(VISIBLE_ENEMY_RANGE_INCHES_KEY)
    if type(raw_range) is not int or raw_range <= 0:
        raise GameLifecycleError("Visible enemy selection requires positive range metadata.")
    if target_binding is None:
        return None
    source_unit_id = target_binding.target_unit_instance_id
    if source_unit_id is None:
        return "target_unit_required"
    if _rules_unit_owner(state=state, unit_instance_id=source_unit_id) != context.player_id:
        return "target_not_friendly"
    if state.battlefield_state is None:
        return "visible_enemy_requires_battlefield"
    from warhammer40k_core.engine.stratagems_geometry import visible_enemy_unit_ids_for_source
    from warhammer40k_core.engine.stratagems_targeting import _visible_enemy_unit_id_or_none

    require_unengaged = visible_enemy_requires_unengaged(effect_payload)
    if require_unengaged and (
        source_unit_id
        != rules_unit_view_by_id(state=state, unit_instance_id=source_unit_id).unit_instance_id
    ):
        return "visible_enemy_source_must_be_rules_unit"
    eligible_unit_ids = visible_enemy_unit_ids_for_source(
        state=state,
        player_id=context.player_id,
        source_unit_instance_id=source_unit_id,
        range_inches=raw_range,
        require_unengaged=require_unengaged,
        canonical=_optional_generic_metadata_bool(effect_payload, key="visible_enemy_rules_units"),
    )
    selected_unit_id = _visible_enemy_unit_id_or_none(effect_selection)
    if selected_unit_id is None:
        return "no_visible_enemy_unit" if not eligible_unit_ids else "visible_enemy_unit_required"
    selected_owner = _rules_unit_owner(state=state, unit_instance_id=selected_unit_id)
    if selected_owner is None:
        return "unknown_visible_enemy_unit"
    if selected_owner == context.player_id:
        return "visible_enemy_unit_not_enemy"
    if selected_unit_id not in eligible_unit_ids:
        return "visible_enemy_unit_not_visible_and_within_range"
    return None


def _generic_required_trigger_context_error(
    *,
    effect_payload: dict[str, JsonValue],
    context: StratagemEligibilityContext,
) -> str | None:
    trigger_payload = context.trigger_payload
    raw_present_keys = effect_payload.get(REQUIRED_TRIGGER_CONTEXT_KEYS_KEY)
    if raw_present_keys is not None:
        if not isinstance(raw_present_keys, list):
            raise GameLifecycleError("Generic required trigger context keys must be a list.")
        if not isinstance(trigger_payload, dict):
            return "missing_trigger_payload"
        for raw_key in raw_present_keys:
            if type(raw_key) is not str:
                raise GameLifecycleError("Generic required trigger context key must be a string.")
            key = _generic_metadata_identifier("Generic required trigger context key", raw_key)
            if key not in trigger_payload:
                return f"{key}_required"
            if _trigger_payload_value_is_empty(trigger_payload[key]):
                return f"{key}_required"
    raw_keys = effect_payload.get("required_non_empty_trigger_context_keys")
    if raw_keys is None:
        return None
    if not isinstance(raw_keys, list):
        raise GameLifecycleError("Generic required trigger context keys must be a list.")
    if not isinstance(trigger_payload, dict):
        return "missing_trigger_payload"
    for raw_key in raw_keys:
        if type(raw_key) is not str:
            raise GameLifecycleError("Generic required trigger context key must be a string.")
        key = _generic_metadata_identifier("Generic required trigger context key", raw_key)
        values = _generic_trigger_identifier_list(
            trigger_payload=trigger_payload,
            key=key,
            field_name=f"Generic trigger context {key}",
        )
        if values:
            continue
        if key == DESTROYED_ENEMY_UNIT_CONTEXT_KEY:
            return "no_enemy_unit_destroyed"
        if key == DESTROYED_TARGET_UNIT_CONTEXT_KEY:
            return "target_models_not_destroyed"
        return f"{key}_required"
    return None


def _trigger_payload_value_is_empty(value: JsonValue) -> bool:
    if value is None:
        return True
    if isinstance(value, list | dict | str):
        return not value
    return False


def _optional_generic_metadata_bool(
    effect_payload: dict[str, JsonValue],
    *,
    key: str,
) -> bool:
    value = effect_payload.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise GameLifecycleError(f"{key} must be a bool.")
    return value


def _optional_generic_metadata_identifier(
    effect_payload: dict[str, JsonValue],
    *,
    key: str,
) -> str | None:
    value = effect_payload.get(key)
    if value is None:
        return None
    return _generic_metadata_identifier(key, value)


def _generic_effect_selection_identifier_or_none(
    *,
    effect_selection: JsonValue,
    key: str,
) -> str | None:
    if not isinstance(effect_selection, dict):
        return None
    value = effect_selection.get(key)
    if value is None:
        return None
    return _generic_metadata_identifier(key, value)


def _generic_trigger_identifier_list(
    *,
    trigger_payload: dict[str, JsonValue],
    key: str,
    field_name: str,
) -> tuple[str, ...]:
    raw_values = trigger_payload.get(key)
    if raw_values is None:
        return ()
    if not isinstance(raw_values, list):
        raise GameLifecycleError(f"{field_name} must be a list.")
    values: list[str] = []
    seen: set[str] = set()
    for raw_value in raw_values:
        identifier = _generic_metadata_identifier(field_name, raw_value)
        if identifier in seen:
            raise GameLifecycleError(f"{field_name} must not contain duplicates.")
        seen.add(identifier)
        values.append(identifier)
    return tuple(values)


_generic_metadata_identifier_validator = IdentifierValidator(GameLifecycleError)


def _generic_metadata_identifier(field_name: str, value: object) -> str:
    return _generic_metadata_identifier_validator(field_name, value)


def _rule_ir_from_stratagem_definition(definition: StratagemDefinition) -> RuleIR:
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload

    return rule_ir_from_execution_payload(definition.effect_payload)


def _attached_unit_id_for_component(*, state: GameState, unit_instance_id: str) -> str | None:
    requested_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for view in rules_unit_views_from_armies(armies=tuple(state.army_definitions)):
        if view.is_attached_rules_unit and requested_id in view.component_unit_instance_ids:
            return view.unit_instance_id
    return None


def _unit_has_runtime_attached_role(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Attached-role lookup requires a UnitInstance.")
    return any(
        source_id.startswith(("runtime-attached-unit:", "attached-role:"))
        for model in unit.own_models
        for source_id in model.source_ids
    )


def _rules_unit_owner(*, state: GameState, unit_instance_id: str) -> str | None:
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    owner = _unit_owner(state=state, unit_instance_id=requested_unit_id)
    if owner is not None:
        return owner
    historical_owners = {
        record.player_id
        for record in state.starting_attached_unit_records
        if requested_unit_id == record.attached_unit_instance_id
        or requested_unit_id in record.component_unit_instance_ids
    }
    if len(historical_owners) > 1:
        raise GameLifecycleError("Rules-unit owner identity is ambiguous.")
    if historical_owners:
        return next(iter(historical_owners))
    for record in state.starting_strength_records:
        if record.unit_instance_id == requested_unit_id:
            return record.player_id
    return None


def _enumerated_target_bindings(
    *,
    state: GameState,
    player_id: str,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext | None = None,
    ruleset_descriptor: RulesetDescriptor | None = None,
    army_catalog: ArmyCatalog | None = None,
    shooting_target_restriction_hooks: ShootingTargetRestrictionHookRegistry | None = None,
) -> tuple[StratagemTargetBinding, ...]:
    target_spec = definition.target_spec
    if target_spec.target_policy_id == "command_reroll_unit":
        if (
            context is None
            or _command_reroll_context_error(state=state, definition=definition, context=context)
            is not None
        ):
            return ()
        unit_id = _canonical_stratagem_affected_unit_id(
            state=state, unit_instance_id=_command_reroll_affected_unit_id(context)
        )
        binding = StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id=player_id,
            target_unit_instance_id=unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id in {
        CHARGE_COMPLETED_UNIT_TARGET_POLICY_ID,
        CRUSHING_IMPACT_TARGET_POLICY_ID,
    }:
        if context is None or not isinstance(context.trigger_payload, dict):
            return ()
        source_id = context.trigger_payload.get("triggering_unit_instance_id")
        if type(source_id) is not str:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=context.player_id,
            target_unit_instance_id=source_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
            )
            is None
            else ()
        )
    if target_spec.target_kind is StratagemTargetKind.NONE:
        return (StratagemTargetBinding.none(),)
    if target_spec.target_kind is StratagemTargetKind.TACTICAL_SECONDARY_CARD:
        return tuple(
            StratagemTargetBinding(
                target_kind=StratagemTargetKind.TACTICAL_SECONDARY_CARD,
                target_player_id=card.player_id,
                target_secondary_mission_id=card.secondary_mission_id,
            )
            for card in _active_tactical_secondary_cards(state=state, player_id=player_id)
        )
    if target_spec.target_policy_id == SELECTED_TO_MOVE_TARGET_POLICY_ID:
        if context is None:
            return ()
        selected_unit_id = _selected_to_move_unit_id_or_none(context)
        if selected_unit_id is None:
            return ()
        target_owner = _unit_owner(state=state, unit_instance_id=selected_unit_id)
        if target_owner is None:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=target_owner,
            target_unit_instance_id=selected_unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id == SELECTED_TO_SHOOT_TARGET_POLICY_ID:
        if context is None:
            return ()
        selected_unit_id = _selected_to_shoot_unit_id_or_none(context)
        if selected_unit_id is None:
            return ()
        target_owner = _rules_unit_owner(state=state, unit_instance_id=selected_unit_id)
        if target_owner is None:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=target_owner,
            target_unit_instance_id=selected_unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id in {
        SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        SELECTED_TO_FIGHT_CHARGED_TARGET_POLICY_ID,
    }:
        if context is None:
            return ()
        selected_unit_id = _selected_to_fight_unit_id_or_none(context)
        if selected_unit_id is None:
            return ()
        target_owner = _rules_unit_owner(state=state, unit_instance_id=selected_unit_id)
        if target_owner is None:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=target_owner,
            target_unit_instance_id=selected_unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id == JUST_SHOT_UNIT_TARGET_POLICY_ID:
        if context is None:
            return ()
        shot_unit_id = _just_shot_unit_id_or_none(context)
        if shot_unit_id is None:
            return ()
        target_owner = _rules_unit_owner(state=state, unit_instance_id=shot_unit_id)
        if target_owner is None:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=target_owner,
            target_unit_instance_id=shot_unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id == DESTROYED_TARGET_BY_JUST_SHOT_UNIT_TARGET_POLICY_ID:
        if context is None or _just_shot_unit_id_or_none(context) is None:
            return ()
        destroyed_bindings: list[StratagemTargetBinding] = []
        for target_unit_id in destroyed_target_unit_ids_from_context(context):
            target_owner = _rules_unit_owner(state=state, unit_instance_id=target_unit_id)
            if target_owner is None:
                continue
            binding = StratagemTargetBinding(
                target_kind=target_spec.target_kind,
                target_player_id=target_owner,
                target_unit_instance_id=target_unit_id,
            )
            if (
                _target_binding_error(
                    state=state,
                    player_id=player_id,
                    target_spec=target_spec,
                    policy=definition.restriction_policy,
                    target_binding=binding,
                    context=context,
                    ruleset_descriptor=ruleset_descriptor,
                    army_catalog=army_catalog,
                    shooting_target_restriction_hooks=shooting_target_restriction_hooks,
                )
                is None
            ):
                destroyed_bindings.append(binding)
        return tuple(
            sorted(
                destroyed_bindings,
                key=lambda binding: (
                    "" if binding.target_player_id is None else binding.target_player_id,
                    ""
                    if binding.target_unit_instance_id is None
                    else binding.target_unit_instance_id,
                ),
            )
        )
    if target_spec.target_policy_id == JUST_FELL_BACK_UNIT_TARGET_POLICY_ID:
        if context is None:
            return ()
        fell_back_unit_id = _just_fell_back_unit_id_or_none(context)
        if fell_back_unit_id is None:
            return ()
        target_owner = _rules_unit_owner(state=state, unit_instance_id=fell_back_unit_id)
        if target_owner is None:
            return ()
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=target_owner,
            target_unit_instance_id=fell_back_unit_id,
        )
        return (
            (binding,)
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
            else ()
        )
    if target_spec.target_policy_id == RAPID_INGRESS_TARGET_POLICY_ID:
        candidates = tuple(
            StratagemTargetBinding(
                target_kind=target_spec.target_kind,
                target_player_id=player_id,
                target_unit_instance_id=unit_id,
            )
            for unit_id in _rapid_ingress_unit_ids(state=state, player_id=player_id)
        )
        return tuple(
            binding
            for binding in candidates
            if _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
        )
    payload = definition.effect_payload
    if (
        isinstance(payload, dict)
        and payload.get(EFFECT_SELECTION_KIND_KEY) == VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND
        and visible_enemy_requires_unengaged(payload)
    ):
        if state.battlefield_state is None:
            return ()
        unit_candidates = (
            (view.owner_player_id, view.unit_instance_id)
            for view in placed_alive_rules_unit_views(state=state)
            if view.owner_player_id == player_id
        )
    elif target_spec.target_policy_id == DEEP_STRIKE_ARRIVING_TARGET_POLICY_ID:
        unit_candidates = (
            (player_id, unit_id)
            for unit_id in _deep_strike_arriving_unit_ids(
                state=state, player_id=player_id, context=context
            )
        )
    elif target_spec.target_policy_id == CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID:
        if context is None:
            return ()
        unit_candidates = (
            (player_id, unit_id)
            for unit_id in _engaged_fall_back_target_unit_ids(
                state=state, player_id=player_id, context=context, canonical=True
            )
        )
    elif target_spec.target_policy_id in {
        CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
        SELECTED_TARGET_CONTROLLED_OBJECTIVE_INFANTRY_TARGET_POLICY_ID,
    }:
        if state.battlefield_state is None:
            return ()
        unit_candidates = (
            (view.owner_player_id, view.unit_instance_id)
            for view in placed_alive_rules_unit_views(state=state)
            if view.owner_player_id == player_id
        )
    elif target_spec.target_policy_id in {
        CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
        CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
    }:
        unit_candidates = (
            (view.owner_player_id, view.unit_instance_id)
            for view in rules_unit_views_for_state(state=state)
            if view.owner_player_id == player_id and view.alive_models()
        )
    else:
        unit_candidates = (
            (army.player_id, unit.unit_instance_id)
            for army in state.army_definitions
            if target_spec.target_kind is not StratagemTargetKind.FRIENDLY_UNIT
            or army.player_id == player_id
            for unit in army.units
        )
    bindings: list[StratagemTargetBinding] = []
    for owner, unit_id in unit_candidates:
        binding = StratagemTargetBinding(
            target_kind=target_spec.target_kind,
            target_player_id=owner,
            target_unit_instance_id=unit_id,
        )
        if (
            _target_binding_error(
                state=state,
                player_id=player_id,
                target_spec=target_spec,
                policy=definition.restriction_policy,
                target_binding=binding,
                context=context,
                ruleset_descriptor=ruleset_descriptor,
                army_catalog=army_catalog,
                shooting_target_restriction_hooks=shooting_target_restriction_hooks,
            )
            is None
        ):
            bindings.append(binding)
    return tuple(
        sorted(
            bindings,
            key=lambda binding: (
                "" if binding.target_player_id is None else binding.target_player_id,
                "" if binding.target_unit_instance_id is None else binding.target_unit_instance_id,
                ""
                if binding.target_secondary_mission_id is None
                else binding.target_secondary_mission_id,
            ),
        )
    )
