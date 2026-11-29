"""Objective territory and Corrupt Realspace sources for Shadow of Chaos."""

from __future__ import annotations

from typing import cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    battle_shock_territory_authority,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlRecord,
    ObjectiveControlStatus,
    ObjectiveControlTiming,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.sticky_objective_control import (
    StickyObjectiveControlState,
    apply_sticky_objective_control,
)
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model as GeometryModel
from warhammer40k_core.rules.rule_ir import parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_daemonic_incursion_ir_support_2026_27 as source,
)

CORRUPTED_REALSPACE_SHADOW_AURA_INCHES = source.CORRUPTED_REALSPACE_SHADOW_AURA_INCHES
CORRUPTED_REALSPACE_STICKY_EFFECT_KIND = source.CORRUPTED_REALSPACE_STICKY_EFFECT_KIND
_validate_identifier = IdentifierValidator(GameLifecycleError)


def historical_objective_shadow_control(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
) -> bool | None:
    """Derive the two controlled regions from past geometry and opening Battle-shock."""
    mission = context.mission_setup
    groups: list[tuple[str, ...]] = []
    if any(
        shapely_backend.base_footprint_intersects_deployment_zone(model.base, model.pose, zone)
        for zone in mission.deployment_zones
        if zone.player_id != player_id
        for model in models
    ):
        groups.append(_opponent_deployment_objective_ids_for_mission(mission, player_id=player_id))
    if any(
        shapely_backend.base_footprint_intersects_no_mans_land(
            model.base,
            model.pose,
            battlefield_bounds=(
                0.0,
                0.0,
                context.battlefield_width_inches,
                context.battlefield_depth_inches,
            ),
            deployment_zones=mission.deployment_zones,
        )
        for model in models
    ):
        groups.append(_no_mans_land_objective_ids_for_mission(mission))
    from warhammer40k_core.engine.fight_opening_objective_control import (
        opening_control_for_test,
    )

    opening_control = opening_control_for_test(
        context.objective_control_records,
        phase=context.phase,
        battle_round=context.request.battle_round,
        active_player_id=context.active_player_id,
        request_id=context.request.request_id,
    )
    if opening_control is not None:
        return any(
            controls_at_least_half(
                objective_record=opening_control, objective_ids=ids, player_id=player_id
            )
            for ids in groups
        )
    return battle_shock_territory_authority.historical_territorial_control(
        context=context,
        player_id=player_id,
        objective_groups=tuple(groups),
        sticky_candidates=sticky,
    )


def historical_corrupted_realspace_shadow(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
) -> bool | None:
    from warhammer40k_core.engine.objective_control_record_authority import (
        sticky_objective_states_before_boundary,
        validate_historical_generic_sticky_state,
    )

    prior_events = context.event_records[: context.boundary_event_index]
    used = {
        use_id
        for event in prior_events
        if event.event_type == "stratagem_used"
        and isinstance(event.payload, dict)
        and event.payload.get("player_id") == player_id
        and event.payload.get("stratagem_id") == source.CORRUPT_REALSPACE_STRATAGEM_ID
        and isinstance(use_id := event.payload.get("use_id"), str)
    }
    registrations = tuple(
        state
        for state in sticky
        if _is_corrupted_realspace_state(state) or state.source_event_id in used
    )
    if not used and not registrations:
        return False
    if {state.source_event_id for state in registrations} != used:
        raise GameLifecycleError("Historical Corrupted Realspace lacks its registration or use.")
    for state in registrations:
        validate_historical_generic_sticky_state(
            prior_events=prior_events,
            decision_records=context.decision_records,
            stratagem_use_records=context.stratagem_use_records,
            witness=state,
        )
        _validate_corrupted_realspace_source(context, state)
    active = sticky_objective_states_before_boundary(
        prior_events=prior_events,
        records=context.objective_control_records,
        player_ids=context.player_ids,
    )
    groups = _corrupted_realspace_objectives_in_range(
        mission=context.mission_setup, models=models, states=active, player_id=player_id
    )
    return battle_shock_territory_authority.historical_territorial_control(
        context=context,
        player_id=player_id,
        objective_groups=groups,
        sticky_candidates=active,
        roll_time=True,
    )


def _validate_corrupted_realspace_source(
    context: HistoricalBattleShockAuthorityContext, state: StickyObjectiveControlState
) -> None:
    from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload

    sources = context.historical_effect_sources
    index = None if sources is None else sources.stratagem_indexes_by_player_id.get(state.player_id)
    if index is None:
        raise GameLifecycleError("Historical Corrupted Realspace lacks its loaded Stratagem.")
    descriptors = tuple(
        row.definition
        for row in index.all_records()
        if not row.disabled and row.definition.stratagem_id == source.CORRUPT_REALSPACE_STRATAGEM_ID
    )
    if len(descriptors) != 1:
        raise GameLifecycleError("Historical Corrupted Realspace source is ambiguous.")
    (descriptor,) = descriptors
    rule = scoped_rule_ir_from_execution_payload(descriptor.effect_payload)
    payload = state.replay_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
    recorded = payload.get("generic_rule_effect")
    effects = tuple(
        effect
        for clause in rule.clauses
        for effect in clause.effects
        if parameter_payload(effect.parameters).get("sticky_effect_kind")
        == CORRUPTED_REALSPACE_STICKY_EFFECT_KIND
    )
    if len(effects) != 1 or not isinstance(recorded, dict):
        raise GameLifecycleError("Historical Corrupted Realspace effect source is ambiguous.")
    (effect,) = effects
    parameters = parameter_payload(effect.parameters)
    if (
        rule.source_id != state.source_rule_id
        or recorded.get("effect") != validate_json_value(effect.to_payload())
        or payload.get("effect_kind") != parameters["sticky_effect_kind"]
        or payload.get("shadow_of_chaos_aura_inches") != parameters["shadow_of_chaos_aura_inches"]
    ):
        raise GameLifecycleError("Historical Corrupted Realspace aura differs from its source.")


def unit_within_corrupted_realspace_shadow(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("Corrupted Realspace Shadow check requires MissionSetup.")
    target_models = present_geometry_models_for_rules_unit(
        state=state, unit_instance_id=unit_instance_id
    )
    if not target_models:
        return False
    return any(
        _objective_controlled_by_player(state=state, objective_id=objective_id, player_id=player_id)
        for (objective_id,) in _corrupted_realspace_objectives_in_range(
            mission=state.mission_setup,
            models=target_models,
            states=tuple(state.sticky_objective_control_states),
            player_id=player_id,
        )
    )


def _is_corrupted_realspace_state(state: StickyObjectiveControlState) -> bool:
    if not isinstance(state.replay_payload, dict):
        raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
    return state.replay_payload.get("effect_kind") == CORRUPTED_REALSPACE_STICKY_EFFECT_KIND


def _corrupted_realspace_objectives_in_range(
    *,
    mission: MissionSetup,
    models: tuple[GeometryModel, ...],
    states: tuple[StickyObjectiveControlState, ...],
    player_id: str,
) -> tuple[tuple[str], ...]:
    markers = {
        marker.objective_marker_id: marker.to_objective_marker()
        for marker in mission.objective_markers
    }
    in_range: set[str] = set()
    for sticky in states:
        if sticky.player_id != player_id or not _is_corrupted_realspace_state(sticky):
            continue
        assert isinstance(sticky.replay_payload, dict)
        raw_aura_inches = sticky.replay_payload.get("shadow_of_chaos_aura_inches")
        if type(raw_aura_inches) not in (float, int):
            raise GameLifecycleError("Corrupted Realspace aura payload must contain inches.")
        aura_inches = float(cast(float | int, raw_aura_inches))
        if aura_inches <= 0:
            raise GameLifecycleError("Corrupted Realspace aura inches must be positive.")
        marker = markers.get(sticky.objective_id)
        if marker is None:
            raise GameLifecycleError("Corrupted Realspace objective marker is unknown.")
        marker_pose = Pose.at(marker.x_inches, marker.y_inches, marker.z_inches)
        if any(
            DistanceMeasurementContext.from_objective_marker_to_model(
                marker_id=marker.objective_marker_id,
                marker_pose=marker_pose,
                model=model,
                marker_diameter_inches=marker.marker_diameter_inches,
            ).horizontal_distance_inches()
            <= aura_inches
            for model in models
        ):
            in_range.add(sticky.objective_id)
    return tuple((objective_id,) for objective_id in sorted(in_range))


def _objective_controlled_by_player(
    *,
    state: GameState,
    objective_id: str,
    player_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("Objective control lookup requires MissionSetup.")
    objective_context = ObjectiveControlContext.from_game_state(
        state,
        timing=ObjectiveControlTiming.PHASE_END,
        phase=state.current_battle_phase or BattlePhase.COMMAND,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
    )
    objective_record = apply_sticky_objective_control(
        record=resolve_objective_control(objective_context),
        states=tuple(state.sticky_objective_control_states),
    )
    result = objective_record.result_by_objective_id(
        _validate_identifier("objective_id", objective_id)
    )
    if result.status is ObjectiveControlStatus.UNSUPPORTED:
        raise GameLifecycleError("Shadow of Chaos cannot use unsupported objective control.")
    return (
        result.status is ObjectiveControlStatus.CONTROLLED
        and result.controlled_by_player_id == player_id
    )


def no_mans_land_objective_ids(state: GameState) -> tuple[str, ...]:
    if state.mission_setup is None:
        raise GameLifecycleError("No Man's Land objective lookup requires MissionSetup.")
    return _no_mans_land_objective_ids_for_mission(state.mission_setup)


def _no_mans_land_objective_ids_for_mission(mission: MissionSetup) -> tuple[str, ...]:
    return tuple(
        sorted(
            marker.objective_marker_id
            for marker in mission.objective_markers
            if not any(
                zone.contains_point(marker.x_inches, marker.y_inches)
                for zone in mission.deployment_zones
            )
        )
    )


def opponent_deployment_objective_ids(
    state: GameState,
    *,
    player_id: str,
) -> tuple[str, ...]:
    if state.mission_setup is None:
        raise GameLifecycleError("Opponent deployment objective lookup requires MissionSetup.")
    return _opponent_deployment_objective_ids_for_mission(state.mission_setup, player_id=player_id)


def _opponent_deployment_objective_ids_for_mission(
    mission: MissionSetup,
    *,
    player_id: str,
) -> tuple[str, ...]:
    requested_player_id = _validate_identifier("player_id", player_id)
    opponent_zones = tuple(
        zone for zone in mission.deployment_zones if zone.player_id != requested_player_id
    )
    return tuple(
        sorted(
            marker.objective_marker_id
            for marker in mission.objective_markers
            if any(zone.contains_point(marker.x_inches, marker.y_inches) for zone in opponent_zones)
        )
    )


def controls_at_least_half(
    *,
    objective_record: ObjectiveControlRecord,
    objective_ids: tuple[str, ...],
    player_id: str,
) -> bool:
    if not objective_ids:
        return False
    controlled = 0
    for objective_id in objective_ids:
        result = objective_record.result_by_objective_id(objective_id)
        if result.status is ObjectiveControlStatus.UNSUPPORTED:
            raise GameLifecycleError("Shadow of Chaos cannot use unsupported objective control.")
        if (
            result.status is ObjectiveControlStatus.CONTROLLED
            and result.controlled_by_player_id == player_id
        ):
            controlled += 1
    return controlled * 2 >= len(objective_ids)
