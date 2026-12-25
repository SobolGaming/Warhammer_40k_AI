from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.keyword_membership import keyword_inventory_contains
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.command_shock_radius import RADIUS, radius_targets
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    rules_unit_is_battle_shocked,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.stratagem_effect_modes import (
    COMPANION_UNIT_CONTEXT_KEY as COMPANION_UNIT_CONTEXT_KEY,
)
from warhammer40k_core.engine.stratagem_effect_modes import EFFECT_MODE_SELECTION_KIND
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID,
    StratagemDefinition,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemUseRecord,
)
from warhammer40k_core.engine.unit_factory import UnitInstance

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND = "selected_friendly_companion_unit"
CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND = "controlled_objective_marker"
TARGET_PASSENGER_KEYWORDS = "target_requires_passenger_keywords"
OBJECTIVE_MARKER_CONTEXT_KEY = "objective_marker_id"
COMPANION_OPTIONAL_KEY = "companion_optional"
COMPANION_EMBARK_WHOLLY_WITHIN_KEY = "companion_embark_wholly_within_inches"
COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY = (
    "companion_forbidden_if_within_engagement_range"
)
COMPANION_REQUIRED_CONTEXTUAL_STATUS_KEY = "companion_required_contextual_status"
COMPANION_CANONICAL_RULES_UNIT_KEY = "companion_canonical_rules_unit"
COMPANION_MATCHES_TARGET_POLICY_KEY = "companion_matches_target_policy"
COMPANION_IS_STRATAGEM_TARGET_KEY = "companion_is_stratagem_target"
COMPANION_FACTION_PAIR_KEY = "companion_faction_pair"
COMPANION_PAIR_EXCLUDED_KEYWORDS_KEY = "companion_pair_excluded_keywords"
CONTEXTUAL_STATUS_NOT_SELECTED_TO_FIGHT = "not_selected_to_fight"
COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY = "companion_required_keywords_by_target_keyword"
COMPANION_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY = (
    "companion_required_reinforcement_arrival_this_turn"
)
VISIBLE_ENEMY_REQUIRES_UNENGAGED_KEY = "visible_enemy_requires_unengaged"
TARGET_FORBIDDEN_IF_FELL_BACK_THIS_TURN_KEY = "target_forbidden_if_fell_back_this_turn"
DECLARE_ANY_PHASE_STRATAGEM_WINDOW = "declare_any_phase_stratagem_window"
DECLARE_FIGHT_END_STRATAGEM_WINDOW = "declare_fight_end_stratagem_window"
EFFECT_SELECTION_KIND_KEY = "effect_selection_kind"
FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY = "forces_engaged_enemy_battle_shock"
COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY = "command_engagement_targets_by_source"
TARGET_REQUIRED_CONTEXTUAL_STATUS_KEY = "target_required_contextual_status"
TARGET_CONTEXTUAL_STATUS_SHADOW_OF_CHAOS = (
    "warhammer_40000_11th:chaos_daemons:army_rule:shadow_of_chaos"
)
TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY = (
    "target_required_reinforcement_arrival_this_turn"
)
TARGET_EXCLUSIVE_WITH_STRATAGEM_KEY = "target_exclusive_with_stratagem"
TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY = "target_required_trigger_context_list_key"
ENEMY_MOVE_REACTION_RANGE_KEY = "enemy_move_reaction_range_inches"
UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY = "units_within_enemy_move_range"
PHASE_END_EDGE_BAND_UNIT_IDS_KEY = "phase_end_edge_band_unit_ids"
PHASE_END_EDGE_BAND_KEY = "phase_end_edge_band"
SELECTED_TO_ADVANCE_UNIT_IDS_CONTEXT_KEY = "selected_to_advance_unit_instance_ids"
TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY = "target_requires_surge_eligibility"
TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY = "target_requires_charge_move_this_turn"
TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY = "target_forbidden_if_selected_to_fight"
ALLOW_SHOOTING_START_BEFORE_SELECTION_KEY = "allow_shooting_start_before_selection"
REQUIRED_TRIGGER_CONTEXT_KEYS_KEY = "required_trigger_context_keys"
REQUIRED_NON_EMPTY_TRIGGER_CONTEXT_KEYS_KEY = "required_non_empty_trigger_context_keys"

_validate_identifier = IdentifierValidator(GameLifecycleError)


def target_in_objective_range(state: GameState, unit_id: str) -> bool:
    """Any objective, regardless of controller or this unit's OC."""
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.objective_geometry import measure_rules_unit_to_objective
    from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if state.mission_setup is None or state.battlefield_state is None:
        return False
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    scenario = battlefield_scenario_for_state(state=state)
    return any(
        measurement.within_control_range
        for objective in mission_objective_geometries(state)
        for measurement in measure_rules_unit_to_objective(
            scenario=scenario, rules_unit=unit, objective=objective
        )
    )


def stratagem_turn_unavailable_reason(
    *,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
) -> str | None:
    """Apply source-carried turn restrictions independently of effect handler."""
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        return None
    phases = payload.get("allowed_phases")
    if phases is not None:
        if (
            not isinstance(phases, list)
            or not phases
            or any(p not in tuple(x.value for x in BattlePhase) for p in phases)
        ):
            raise GameLifecycleError("Invalid stratagem phases.")
        if context.phase.value not in phases:
            return "stratagem_requires_another_phase"
    opponent_phase = payload.get("requires_opponent_turn_in_phase")
    if opponent_phase is not None and opponent_phase not in tuple(x.value for x in BattlePhase):
        raise GameLifecycleError("Invalid stratagem opponent phase.")
    if (
        opponent_phase is not None
        and opponent_phase == context.phase.value
        and context.active_player_id == context.player_id
    ):
        return "stratagem_requires_opponent_turn"
    for key, own_turn, reason in (
        ("requires_own_turn", True, "stratagem_requires_own_turn"),
        ("requires_opponent_turn", False, "stratagem_requires_opponent_turn"),
    ):
        required = payload.get(key)
        if required is None:
            continue
        if type(required) is not bool:
            raise GameLifecycleError(f"{key} must be a bool.")
        if required and (context.active_player_id == context.player_id) is not own_turn:
            return reason
    return None


def visible_enemy_requires_unengaged(effect_payload: dict[str, JsonValue]) -> bool:
    required = effect_payload.get(VISIBLE_ENEMY_REQUIRES_UNENGAGED_KEY, False)
    if type(required) is not bool:
        raise GameLifecycleError("Visible enemy engagement restriction must be a bool.")
    return required


def command_engagement_stratagem(effect_payload: JsonValue) -> bool:
    return isinstance(effect_payload, dict) and (
        effect_payload.get(FORCES_ENGAGED_ENEMY_BATTLE_SHOCK_KEY) is True
        or RADIUS in effect_payload
    )


def command_engagement_target_ids(
    context: StratagemEligibilityContext, source_unit_id: str, effect_payload: JsonValue = None
) -> tuple[str, ...] | None:
    payload = context.trigger_payload
    if not isinstance(payload, dict) or not isinstance(
        targets := payload.get(
            RADIUS
            if isinstance(effect_payload, dict) and RADIUS in effect_payload
            else COMMAND_ENGAGEMENT_TARGETS_CONTEXT_KEY
        ),
        dict,
    ):
        return None
    ids = targets.get(source_unit_id)
    if ids is None:
        return None
    if not isinstance(ids, list) or any(type(unit_id) is not str for unit_id in ids):
        raise GameLifecycleError("Command engagement targets require a list of unit IDs.")
    return tuple(_validate_identifier("engaged enemy unit", unit_id) for unit_id in ids)


def _every_model_in_terrain(state: GameState, unit_id: str) -> bool:
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.physical_engagement import physical_geometry_models_for_rules_unit
    from warhammer40k_core.engine.shooting_terrain_visibility import (
        shooting_terrain_areas_for_state,
        terrain_visibility_areas_from_placements,
    )
    from warhammer40k_core.geometry.terrain_area_visibility import model_intersects_terrain_area

    areas = terrain_visibility_areas_from_placements(shooting_terrain_areas_for_state(state))
    if not areas:
        return False
    models = physical_geometry_models_for_rules_unit(
        scenario=battlefield_scenario_for_state(state=state), unit_instance_id=unit_id
    )
    return bool(models) and all(
        any(model_intersects_terrain_area(model, area) for area in areas) for model in models
    )


def bound_target_unavailable_reason(
    state: GameState,
    context: StratagemEligibilityContext,
    effect_payload: dict[str, JsonValue],
    target_binding: StratagemTargetBinding,
) -> str | None:
    """Check the primary unit even when no optional companion was selected."""
    from warhammer40k_core.engine.paid_transport_disembark import paid_disembark_unavailable_reason

    source_id = target_binding.target_unit_instance_id
    if optional_generic_metadata_bool(
        effect_payload, "target_requires_every_model_in_terrain"
    ) and (source_id is None or not _every_model_in_terrain(state, source_id)):
        return "target_not_in_terrain"
    if COMPANION_FACTION_PAIR_KEY in effect_payload:
        if source_id is None:
            return "companion_primary_unit_missing"
        primary = rules_unit_view_by_id(state=state, unit_instance_id=source_id)
        if _paired_faction(effect_payload, primary) is None:
            return "unit_missing_required_faction_keyword"
    if command_engagement_stratagem(effect_payload):
        from warhammer40k_core.engine.physical_engagement import (
            current_physically_engaged_enemy_rules_unit_ids,
        )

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
    return paid_disembark_unavailable_reason(
        state=state, context=context, effect_payload=effect_payload, transport_id=source_id
    )


def companion_unit_effect_selection(unit_instance_id: str) -> JsonValue:
    return {
        EFFECT_SELECTION_KIND_KEY: SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
        COMPANION_UNIT_CONTEXT_KEY: _validate_identifier(
            COMPANION_UNIT_CONTEXT_KEY,
            unit_instance_id,
        ),
    }


def companion_unit_id_or_none(effect_selection: JsonValue) -> str | None:
    if not isinstance(effect_selection, dict):
        return None
    if effect_selection.get(EFFECT_SELECTION_KIND_KEY) not in (
        SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
        EFFECT_MODE_SELECTION_KIND,
    ):
        return None
    value = effect_selection.get(COMPANION_UNIT_CONTEXT_KEY)
    if value is None:
        return None
    if type(value) is not str:
        raise GameLifecycleError("Companion unit effect selection must contain a unit ID.")
    return _validate_identifier(COMPANION_UNIT_CONTEXT_KEY, value)


def companion_stratagem_target_id(
    definition: StratagemDefinition, effect_selection: JsonValue
) -> str | None:
    payload = definition.effect_payload
    if isinstance(payload, dict) and optional_generic_metadata_bool(
        payload, COMPANION_IS_STRATAGEM_TARGET_KEY
    ):
        return companion_unit_id_or_none(effect_selection)
    return None


def objective_marker_effect_selection(objective_marker_id: str) -> JsonValue:
    return {
        EFFECT_SELECTION_KIND_KEY: CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
        OBJECTIVE_MARKER_CONTEXT_KEY: _validate_identifier(
            OBJECTIVE_MARKER_CONTEXT_KEY,
            objective_marker_id,
        ),
    }


def objective_marker_id_or_none(effect_selection: JsonValue) -> str | None:
    if not isinstance(effect_selection, dict):
        return None
    if (
        effect_selection.get(EFFECT_SELECTION_KIND_KEY)
        != CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND
    ):
        return None
    value = effect_selection.get(OBJECTIVE_MARKER_CONTEXT_KEY)
    if value is None:
        return None
    if type(value) is not str:
        raise GameLifecycleError("Objective marker effect selection must contain a marker ID.")
    return _validate_identifier(OBJECTIVE_MARKER_CONTEXT_KEY, value)


def generic_rule_ir_execution_target_unit_ids(
    *, state: GameState, use_record: StratagemUseRecord
) -> tuple[str, ...]:
    if type(use_record) is not StratagemUseRecord:
        raise GameLifecycleError("Generic RuleIR target IDs require a StratagemUseRecord.")
    target_ids = list(use_record.targeted_unit_instance_ids)
    companion_id = companion_unit_id_or_none(use_record.effect_selection)
    if companion_id is not None:
        from warhammer40k_core.engine.rules_units import (
            current_rules_unit_views_for_identity,
            rules_unit_identities_share_lineage,
        )

        recorded_companion_ids = tuple(
            unit_id
            for unit_id in use_record.affected_unit_instance_ids
            if rules_unit_identities_share_lineage(
                state=state,
                first_unit_instance_id=unit_id,
                second_unit_instance_id=companion_id,
            )
        )
        if len(recorded_companion_ids) == 1:
            canonical_companion_id = recorded_companion_ids[0]
        else:
            current_views = current_rules_unit_views_for_identity(
                state=state,
                unit_instance_id=companion_id,
            )
            if len(current_views) != 1:
                raise GameLifecycleError(
                    "Generic RuleIR companion identity is historically ambiguous."
                )
            canonical_companion_id = current_views[0].unit_instance_id
        if canonical_companion_id not in target_ids:
            target_ids.append(canonical_companion_id)
    return tuple(sorted(target_ids))


def companion_effect_selections_for_binding(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
) -> tuple[JsonValue, ...]:
    if type(definition) is not StratagemDefinition:
        raise GameLifecycleError("Companion selection requires a StratagemDefinition.")
    if type(context) is not StratagemEligibilityContext:
        raise GameLifecycleError("Companion selection requires a StratagemEligibilityContext.")
    target_unit_id = target_binding.target_unit_instance_id
    if target_unit_id is None:
        raise GameLifecycleError("Companion selection requires a target unit.")
    payload = _payload_object(definition.effect_payload)
    selections: list[JsonValue] = []
    if optional_generic_metadata_bool(payload, COMPANION_OPTIONAL_KEY):
        selections.append(None)
    target_unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    unit_ids = tuple(
        unit.unit_instance_id for unit in friendly_units(state=state, player_id=context.player_id)
    )
    if optional_generic_metadata_bool(payload, COMPANION_CANONICAL_RULES_UNIT_KEY):
        from warhammer40k_core.engine.rules_units import rules_unit_views_for_state

        unit_ids = tuple(
            unit.unit_instance_id
            for unit in rules_unit_views_for_state(state=state)
            if unit.owner_player_id == context.player_id and unit.alive_models()
        )
    for unit_id in unit_ids:
        companion = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
        if companion.unit_instance_id == target_unit.unit_instance_id:
            continue
        if not companion_keywords_match(
            payload=payload, target_unit=target_unit, companion_unit=companion
        ):
            continue
        if optional_generic_metadata_bool(
            payload,
            COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY,
        ):
            from warhammer40k_core.engine.stratagems_geometry import (
                _unit_is_within_enemy_engagement_range,
            )

            if _unit_is_within_enemy_engagement_range(
                state=state,
                player_id=context.player_id,
                unit_instance_id=unit_id,
            ):
                continue
        companion_status = _payload_optional_string(
            payload,
            COMPANION_REQUIRED_CONTEXTUAL_STATUS_KEY,
        )
        if companion_status is not None and not unit_has_contextual_status(
            state=state,
            player_id=context.player_id,
            unit_instance_id=unit_id,
            status=companion_status,
        ):
            continue
        if companion_embark_unavailable(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
            companion_unit_id=unit_id,
        ):
            continue
        selections.append(companion_unit_effect_selection(unit_id))
    return tuple(selections)


def companion_embark_unavailable(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    companion_unit_id: str | None,
) -> bool:
    payload = _payload_object(definition.effect_payload)
    distance = payload.get(COMPANION_EMBARK_WHOLLY_WITHIN_KEY)
    if distance is None:
        return False
    if type(distance) is not int or distance < 1:
        raise GameLifecycleError("Companion Embark distance must be positive.")
    if (
        target_binding is None
        or target_binding.target_unit_instance_id is None
        or companion_unit_id is None
        or context.active_player_id is None
        or context.timing_window_id is None
        or state.transport_cargo_state_for_transport(companion_unit_id) is None
        or rules_unit_is_battle_shocked(state=state, unit_instance_id=companion_unit_id)
    ):
        return True
    from warhammer40k_core.engine.transport_embark_context import NoMovementEmbarkContext
    from warhammer40k_core.engine.transport_source_embark import paired_source_embark_is_available

    permission = NoMovementEmbarkContext(
        source_rule_id=definition.source_id,
        permission_effect_id=f"{definition.source_id}:prospective-embark:{companion_unit_id}",
        occasion_id=context.timing_window_id,
        battle_round=context.battle_round,
        turn_player_id=context.active_player_id,
        phase=context.phase,
        unit_instance_id=target_binding.target_unit_instance_id,
        transport_unit_instance_id=companion_unit_id,
        wholly_within_inches=distance,
    )
    return not paired_source_embark_is_available(
        state=state, context=permission, owner_player_id=context.player_id
    )


def controlled_objective_effect_selections_for_binding(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
) -> tuple[JsonValue, ...]:
    return tuple(
        objective_marker_effect_selection(objective_id)
        for objective_id in controlled_objective_effect_selection_ids_for_binding(
            state=state, definition=definition, context=context, target_binding=target_binding
        )
    )


def companion_selection_error(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
) -> str | None:
    payload = _payload_object(definition.effect_payload)
    companion_id = companion_unit_id_or_none(effect_selection)
    if companion_id is None:
        if optional_generic_metadata_bool(payload, COMPANION_OPTIONAL_KEY):
            return None
        return f"{COMPANION_UNIT_CONTEXT_KEY}_required"
    if target_binding is None or target_binding.target_unit_instance_id is None:
        return "target_unit_required"
    target_unit_id = target_binding.target_unit_instance_id
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if (
        rules_unit_view_by_id(
            state=state,
            unit_instance_id=companion_id,
        ).unit_instance_id
        == rules_unit_view_by_id(
            state=state,
            unit_instance_id=target_unit_id,
        ).unit_instance_id
    ):
        return "companion_unit_is_target"
    companion = rules_unit_view_by_id(state=state, unit_instance_id=companion_id)
    if companion.owner_player_id != context.player_id:
        return "companion_unit_not_friendly"
    if companion_stratagem_target_id(definition, effect_selection) is not None:
        from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked

        if (
            not definition.restriction_policy.allow_battle_shocked_targets
            and rules_unit_is_battle_shocked(state=state, unit_instance_id=companion_id)
        ):
            return "companion_stratagem_target_battle_shocked"
    if optional_generic_metadata_bool(payload, COMPANION_MATCHES_TARGET_POLICY_KEY):
        from warhammer40k_core.engine.stratagems_targeting import _target_binding_error

        target_spec = definition.target_spec
        target_error = _target_binding_error(
            state=state,
            player_id=context.player_id,
            target_spec=target_spec,
            policy=definition.restriction_policy,
            target_binding=StratagemTargetBinding(
                target_kind=target_spec.target_kind,
                target_player_id=context.player_id,
                target_unit_instance_id=companion_id,
            ),
            context=context,
            ruleset_descriptor=None,
            army_catalog=None,
        )
        if target_error is not None:
            return f"companion_{target_error}"
    if optional_generic_metadata_bool(payload, COMPANION_CANONICAL_RULES_UNIT_KEY) and (
        companion.unit_instance_id != companion_id or not companion.alive_models()
    ):
        return "companion_unit_not_canonical_or_alive"
    if optional_generic_metadata_bool(
        payload,
        COMPANION_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY,
    ) and not unit_arrived_from_reserves_this_turn(state=state, unit_instance_id=companion_id):
        return "companion_unit_not_arrived_from_reserves_this_turn"
    if optional_generic_metadata_bool(payload, COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY):
        from warhammer40k_core.engine.stratagems_geometry import (
            _unit_is_within_enemy_engagement_range,
        )

        if _unit_is_within_enemy_engagement_range(
            state=state,
            player_id=context.player_id,
            unit_instance_id=companion_id,
        ):
            return "companion_unit_within_engagement_range"
    companion_status = _payload_optional_string(payload, COMPANION_REQUIRED_CONTEXTUAL_STATUS_KEY)
    if companion_status is not None and not unit_has_contextual_status(
        state=state,
        player_id=context.player_id,
        unit_instance_id=companion_id,
        status=companion_status,
    ):
        return "companion_unit_missing_contextual_status"
    target_unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_id)
    if not companion_keywords_match(
        payload=payload,
        target_unit=target_unit,
        companion_unit=companion,
    ):
        return "companion_unit_keyword_mismatch"
    return None


def objective_selection_error(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    effect_selection: JsonValue,
) -> str | None:
    if target_binding is None or target_binding.target_unit_instance_id is None:
        return "target_unit_required"
    objective_id = objective_marker_id_or_none(effect_selection)
    if objective_id is None:
        return f"{OBJECTIVE_MARKER_CONTEXT_KEY}_required"
    eligible_objective_ids = {
        _validate_identifier(OBJECTIVE_MARKER_CONTEXT_KEY, eligible_id)
        for eligible_id in controlled_objective_effect_selection_ids_for_binding(
            state=state,
            definition=definition,
            context=context,
            target_binding=target_binding,
        )
    }
    if not eligible_objective_ids:
        return "no_controlled_objective_marker"
    if objective_id not in eligible_objective_ids:
        if definition.target_spec.target_policy_id == CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID:
            return "objective_marker_not_controlled_or_in_target_range"
        return "objective_marker_not_controlled_by_target_unit"
    return None


def controlled_objective_effect_selection_ids_for_binding(
    *,
    state: GameState,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.destroyed_unit_objective_evidence import (
        DESTRUCTION_OBJECTIVE_EVIDENCE_KEY,
    )
    from warhammer40k_core.engine.stratagems_targeting import (
        _controlled_objective_marker_ids_for_target,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    trigger = context.trigger_payload
    if (
        context.trigger_kind is TimingTriggerKind.AFTER_UNIT_DESTROYED
        and isinstance(trigger, dict)
        and isinstance(evidence := trigger.get(DESTRUCTION_OBJECTIVE_EVIDENCE_KEY), dict)
        and isinstance(ids := evidence.get("objective_ids"), list)
    ):
        return tuple(_validate_identifier(OBJECTIVE_MARKER_CONTEXT_KEY, row) for row in ids)
    if (
        context.trigger_kind in (TimingTriggerKind.START_PHASE, TimingTriggerKind.END_PHASE)
        and definition.target_spec.target_policy_id
        == CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID
    ):
        from warhammer40k_core.engine.unit_objective_control import (
            controlled_objective_ids_in_range,
        )

        unit_id = target_binding.target_unit_instance_id
        if unit_id is None:
            raise GameLifecycleError("Unit control requires a target unit.")
        return tuple(
            sorted(
                controlled_objective_ids_in_range(
                    state=state,
                    unit_instance_id=unit_id,
                    controlling_player_id=context.player_id,
                    require_unit_control=True,
                )
            )
        )
    return _controlled_objective_marker_ids_for_target(
        state=state,
        player_id=context.player_id,
        context=context,
        target_binding=target_binding,
        ruleset_descriptor=None,
        require_unit_control=(
            definition.target_spec.target_policy_id != CONTROLLED_OBJECTIVE_UNIT_TARGET_POLICY_ID
        ),
    )


def unit_has_contextual_status(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
    status: str,
) -> bool:
    contextual_status = _payload_string(TARGET_REQUIRED_CONTEXTUAL_STATUS_KEY, status)
    if contextual_status == TARGET_CONTEXTUAL_STATUS_SHADOW_OF_CHAOS:
        from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
            army_rule,
        )

        return army_rule.unit_within_shadow_of_chaos(
            state=state,
            player_id=player_id,
            unit_instance_id=unit_instance_id,
        )
    if contextual_status == CONTEXTUAL_STATUS_NOT_SELECTED_TO_FIGHT:
        from warhammer40k_core.engine.fight_eligibility_queries import (
            unit_was_selected_to_fight_this_phase,
        )

        fight = state.fight_phase_state
        return fight is not None and not unit_was_selected_to_fight_this_phase(
            state=state, fight_state=fight, unit_instance_id=unit_instance_id
        )
    raise GameLifecycleError(f"Unsupported contextual status: {contextual_status}.")


def _paired_faction(payload: dict[str, JsonValue], unit: RulesUnitView) -> str | None:
    """Resolve one side of a faction pair using only the live faction keywords."""
    raw = payload[COMPANION_FACTION_PAIR_KEY]
    if not isinstance(raw, list) or len(raw) != 2:
        raise GameLifecycleError("Companion faction pair requires two keywords.")
    pair = {_canonical_keyword(_payload_string(COMPANION_FACTION_PAIR_KEY, v)) for v in raw}
    if len(pair) != 2:
        raise GameLifecycleError("Companion faction keywords must be distinct.")
    matches = pair.intersection(_canonical_keyword(v) for v in unit.faction_keywords)
    return next(iter(matches)) if len(matches) == 1 else None


def companion_keywords_match(
    *,
    payload: dict[str, JsonValue],
    target_unit: RulesUnitView,
    companion_unit: RulesUnitView,
) -> bool:
    excluded = payload.get(COMPANION_PAIR_EXCLUDED_KEYWORDS_KEY, [])
    if not isinstance(excluded, list) or any(type(keyword) is not str for keyword in excluded):
        raise GameLifecycleError("Companion pair exclusions must contain keyword strings.")
    if any(
        unit_has_keyword(unit, keyword)
        for unit in (target_unit, companion_unit)
        for keyword in cast(list[str], excluded)
    ):
        return False
    if COMPANION_FACTION_PAIR_KEY in payload:
        primary = _paired_faction(payload, target_unit)
        secondary = _paired_faction(payload, companion_unit)
        if primary is None or secondary is None or primary == secondary:
            return False
    mapping = payload.get(COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY)
    if mapping is None:
        return True
    if not isinstance(mapping, dict):
        raise GameLifecycleError("Companion keyword mapping must be an object.")
    required_keywords: set[str] = set()
    for raw_target_keyword, raw_companion_keywords in mapping.items():
        if type(raw_target_keyword) is not str:
            raise GameLifecycleError("Companion keyword map keys must be strings.")
        if not unit_has_keyword(target_unit, raw_target_keyword):
            continue
        if not isinstance(raw_companion_keywords, list):
            raise GameLifecycleError("Companion keyword map values must be lists.")
        for raw_companion_keyword in raw_companion_keywords:
            if type(raw_companion_keyword) is not str:
                raise GameLifecycleError("Companion keyword map values must contain strings.")
            required_keywords.add(raw_companion_keyword)
    if not required_keywords:
        return False
    return any(unit_has_keyword(companion_unit, keyword) for keyword in required_keywords)


def unit_arrived_from_reserves_this_turn(*, state: GameState, unit_instance_id: str) -> bool:
    reserve_state = state.reserve_state_for_unit(unit_instance_id)
    if reserve_state is None:
        return False
    return (
        reserve_state.status is ReserveStatus.ARRIVED
        and reserve_state.arrived_battle_round == state.battle_round
    )


def unit_by_id(*, state: GameState, unit_instance_id: str) -> UnitInstance:
    requested_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == requested_id:
                return unit
    raise GameLifecycleError("Generic stratagem metadata unit is unknown.")


def friendly_units(*, state: GameState, player_id: str) -> tuple[UnitInstance, ...]:
    requested_player_id = _validate_identifier("player_id", player_id)
    for army in state.army_definitions:
        if army.player_id == requested_player_id:
            return tuple(army.units)
    raise GameLifecycleError("Generic stratagem metadata player has no army.")


def unit_owner_player_id(*, state: GameState, unit_instance_id: str) -> str:
    requested_id = _validate_identifier("unit_instance_id", unit_instance_id)
    for army in state.army_definitions:
        if any(unit.unit_instance_id == requested_id for unit in army.units):
            return army.player_id
    raise GameLifecycleError("Generic stratagem metadata unit owner is unknown.")


def unit_has_keyword(unit: RulesUnitView, keyword: str) -> bool:
    if type(unit) is not RulesUnitView:
        raise GameLifecycleError(
            "Generic stratagem keyword lookup requires a current RulesUnitView."
        )
    return keyword_inventory_contains(
        ordinary_keywords=unit.faction_keywords,
        keywords=(*unit.keywords, *unit.faction_keywords),
        keyword=keyword,
        name_keywords=unit.datasheet_name_keywords,
        normalizer=_canonical_keyword,
    )


def unit_keyword_set(unit: RulesUnitView) -> set[str]:
    if type(unit) is not RulesUnitView:
        raise GameLifecycleError(
            "Generic stratagem keyword lookup requires a current RulesUnitView."
        )
    return {_canonical_keyword(keyword) for keyword in (*unit.keywords, *unit.faction_keywords)}


def _payload_object(value: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError("Generic stratagem metadata payload must be an object.")
    return value


def optional_generic_metadata_bool(payload: dict[str, JsonValue], key: str) -> bool:
    value = payload.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise GameLifecycleError(f"{key} must be a bool.")
    return value


def _payload_optional_string(payload: dict[str, JsonValue], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    return _payload_string(key, value)


def _payload_string(key: str, value: object) -> str:
    if type(value) is not str:
        raise GameLifecycleError(f"{key} must be a string.")
    if not value.strip():
        raise GameLifecycleError(f"{key} must not be empty.")
    return value.strip()


def _canonical_keyword(keyword: str) -> str:
    if type(keyword) is not str:
        raise GameLifecycleError("Keyword must be a string.")
    return keyword.strip().upper().replace("_", " ").replace("-", " ")


def movement_target_error(
    state: GameState,
    context: StratagemEligibilityContext,
    target_unit_id: str,
    effect_payload: dict[str, JsonValue],
) -> str | None:
    if TARGET_PASSENGER_KEYWORDS in effect_payload:
        required = effect_payload[TARGET_PASSENGER_KEYWORDS]
        if not isinstance(required, dict) or set(required) != {"faction", "keyword"}:
            raise GameLifecycleError("Passenger requires a faction keyword and a unit keyword.")
        faction = _validate_identifier("Passenger faction", required["faction"])
        keyword = _validate_identifier("Passenger keyword", required["keyword"])
        cargo = state.transport_cargo_state_for_transport(target_unit_id)
        if cargo is None:
            return "target_missing_required_passenger"
        passengers = (
            rules_unit_view_by_id(state=state, unit_instance_id=component)
            for component in cargo.embarked_unit_instance_ids
        )
        if not any(
            passenger.owner_player_id == context.player_id
            and faction in passenger.faction_keywords
            and unit_has_keyword(passenger, keyword)
            for passenger in passengers
        ):
            return "target_missing_required_passenger"
    if optional_generic_metadata_bool(
        effect_payload, key="target_requires_normal_move_eligibility"
    ):
        from warhammer40k_core.engine.triggered_movement_selection import (
            triggered_normal_move_ineligibility,
        )

        reason = triggered_normal_move_ineligibility(state, context.player_id, target_unit_id)
        if reason is not None:
            return reason
    if optional_generic_metadata_bool(effect_payload, key=TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY):
        from warhammer40k_core.engine.surge_movement import surge_ineligibility

        surge_error = surge_ineligibility(state, target_unit_id)
        if surge_error is not None:
            return surge_error
    return None
