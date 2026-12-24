"""Objective territory and Corrupt Realspace sources for Shadow of Chaos."""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol, cast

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
    ObjectiveControlRecord,
    ObjectiveControlStatus,
    ObjectiveControlTiming,
    objective_control_record_id,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.sticky_objective_control import (
    StickyObjectiveControlState,
)
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.volume import Model as GeometryModel
from warhammer40k_core.rules.rule_ir import parameter_payload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_daemonic_incursion_ir_support_2026_27 as source,
)

CORRUPTED_REALSPACE_STICKY_EFFECT_KIND = source.CORRUPTED_REALSPACE_STICKY_EFFECT_KIND
_validate_identifier = IdentifierValidator(GameLifecycleError)


class CorruptedRealspaceObjectivesInRange(Protocol):
    def __call__(
        self,
        *,
        mission: MissionSetup,
        models: tuple[GeometryModel, ...],
        states: tuple[StickyObjectiveControlState, ...],
        player_id: str,
    ) -> tuple[tuple[str], ...]: ...


def _checkpoint_opening(
    subject: GameState | HistoricalBattleShockAuthorityContext,
    *,
    game_id: str,
    turn: str,
    battle_round: int,
    phase: BattlePhase,
) -> ObjectiveControlRecord:
    """An initial scene can begin in the queried phase without a prior phase."""
    if isinstance(subject, GameState):
        openings = tuple(
            row
            for row in subject.primary_objective_turn_start_states
            if (row.game_id, row.battle_round, row.active_player_id)
            == (game_id, battle_round, turn)
        )
    else:
        from warhammer40k_core.engine.primary_historical_events import (
            PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT,
        )
        from warhammer40k_core.engine.scoring import (
            PrimaryObjectiveTurnStartState,
            PrimaryObjectiveTurnStartStatePayload,
        )

        openings = tuple(
            PrimaryObjectiveTurnStartState.from_payload(
                cast(
                    PrimaryObjectiveTurnStartStatePayload,
                    payload.get("primary_objective_turn_start_state"),
                )
            )
            for event in subject.event_records[: subject.boundary_event_index]
            if event.event_type == PRIMARY_TURN_START_EVIDENCE_RECORDED_EVENT
            and isinstance(payload := event.payload, dict)
            and (
                payload.get("game_id"),
                payload.get("battle_round"),
                payload.get("active_player_id"),
            )
            == (game_id, battle_round, turn)
        )
    if len(openings) != 1:
        raise GameLifecycleError("Shadow opening requires one authenticated checkpoint.")
    record = openings[0].source_objective_control_record
    if (
        record.game_id != game_id
        or record.active_player_id != turn
        or record.battle_round != battle_round
        or record.phase != phase.value
        or record.record_id
        != objective_control_record_id(
            battle_round=battle_round,
            active_player_id=turn,
            phase=phase.value,
            timing=ObjectiveControlTiming.TURN_START,
        )
    ):
        raise GameLifecycleError("Shadow opening lacks its preceding control boundary.")
    return record


_OPENING_PHASES = frozenset((BattlePhase.MOVEMENT, BattlePhase.SHOOTING, BattlePhase.CHARGE))


def live_regional_control(state: GameState) -> ObjectiveControlRecord | None:
    """Keep Fight's existing optional battle-shock snapshot independent."""
    if state.current_battle_phase in _OPENING_PHASES:
        return _regional_opening_control(state)
    if state.current_battle_phase is not BattlePhase.FIGHT:
        return None
    from warhammer40k_core.engine.fight_opening_objective_control import fight_opening_control

    active = state.effective_active_player_id()
    if active is None:
        return None
    return fight_opening_control(
        tuple(state.objective_control_records),
        battle_round=state.battle_round,
        active_player_id=active,
    )


def _regional_opening_control(
    subject: GameState | HistoricalBattleShockAuthorityContext,
) -> ObjectiveControlRecord:
    """Use control already determined under 14.02, even during end effects."""
    if isinstance(subject, GameState):
        game_id, battle_round, phase = (
            subject.game_id,
            subject.battle_round,
            subject.current_battle_phase,
        )
    else:
        game_id, battle_round, phase = (
            subject.request.game_id,
            subject.request.battle_round,
            subject.phase,
        )
    turn = subject.active_player_id
    order = subject.turn_order
    phases = subject.battle_phase_sequence
    if turn is None or turn not in order or phase is None or phase not in phases:
        raise GameLifecycleError("Shadow opening requires an active player and phase.")
    position = phases.index(phase)
    if not position:
        raise GameLifecycleError("Shadow opening requires a preceding phase.")
    timing = ObjectiveControlTiming.PHASE_END
    previous = phases[position - 1].value
    expected_id = objective_control_record_id(
        battle_round=battle_round, active_player_id=turn, phase=previous, timing=timing
    )
    matches = tuple(
        r
        for r in subject.objective_control_records
        if r.record_id == expected_id
        or (r.active_player_id, r.battle_round, r.phase, r.timing)
        == (turn, battle_round, previous, timing)
    )
    if not matches:
        return _checkpoint_opening(
            subject, game_id=game_id, turn=turn, battle_round=battle_round, phase=phase
        )
    if len(matches) != 1:
        raise GameLifecycleError("Shadow opening requires exactly one prior control boundary.")
    record = matches[0]
    if (
        record.record_id != expected_id
        or record.game_id != game_id
        or record.battle_round != battle_round
        or record.active_player_id != turn
        or record.phase != previous
        or record.timing is not timing
    ):
        raise GameLifecycleError("Shadow opening control identity drifted.")
    if isinstance(subject, HistoricalBattleShockAuthorityContext):
        from warhammer40k_core.engine.objective_control_record_authority import (
            objective_control_boundary_event_index_or_none,
        )

        event_index = objective_control_boundary_event_index_or_none(
            event_records=subject.event_records, record=record
        )
        if event_index is None or event_index >= subject.boundary_event_index:
            raise GameLifecycleError("Shadow opening lacks a preceding control event.")
    return record


def historical_objective_shadow_control(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    models: tuple[GeometryModel, ...],
    sticky: tuple[StickyObjectiveControlState, ...],
    additional_regions: frozenset[str] = frozenset(),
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
        if "opponent_deployment_zone" in additional_regions:
            return True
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
        if "no_mans_land" in additional_regions:
            return True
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
    if context.phase in _OPENING_PHASES:
        opening_control = _regional_opening_control(context)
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
    objectives_in_range: CorruptedRealspaceObjectivesInRange,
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
        if is_corrupted_realspace_state(state) or state.source_event_id in used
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
    groups = objectives_in_range(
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


def is_corrupted_realspace_state(state: StickyObjectiveControlState) -> bool:
    if not isinstance(state.replay_payload, dict):
        raise GameLifecycleError("Corrupted Realspace sticky payload must be an object.")
    return state.replay_payload.get("effect_kind") == CORRUPTED_REALSPACE_STICKY_EFFECT_KIND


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


def historical_unit_intersects_owner_deployment(
    *,
    context: HistoricalBattleShockAuthorityContext,
    player_id: str,
    target: RulesUnitView,
    include_retained: bool = False,
) -> bool:
    zones = tuple(
        zone for zone in context.mission_setup.deployment_zones if zone.player_id == player_id
    )
    if not zones:
        raise GameLifecycleError("Chaos Daemons historical deployment zone is missing.")
    return any(
        shapely_backend.base_footprint_intersects_deployment_zone(
            model.base,
            model.pose,
            zone,
        )
        for model in context.geometry_models(
            target.unit_instance_id, include_retained=include_retained
        )
        for zone in zones
    )


def unit_intersects_deployment_zones(
    *,
    state: GameState,
    unit_instance_id: str,
    player_id: str,
    owner_zone: bool,
) -> bool:
    if state.mission_setup is None or state.battlefield_state is None:
        raise GameLifecycleError("Deployment-zone Shadow check requires battle setup.")
    zones = tuple(
        zone
        for zone in state.mission_setup.deployment_zones
        if (zone.player_id == player_id) is owner_zone
    )
    if not zones:
        raise GameLifecycleError("Deployment-zone Shadow check requires matching zones.")
    for geometry_model in present_geometry_models_for_rules_unit(
        state=state, unit_instance_id=unit_instance_id
    ):
        if any(
            shapely_backend.base_footprint_intersects_deployment_zone(
                geometry_model.base,
                geometry_model.pose,
                zone,
            )
            for zone in zones
        ):
            return True
    return False


def unit_intersects_no_mans_land(
    *,
    state: GameState,
    unit_instance_id: str,
) -> bool:
    if state.mission_setup is None:
        raise GameLifecycleError("No Man's Land Shadow check requires MissionSetup.")
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("No Man's Land Shadow check requires battlefield_state.")
    for geometry_model in present_geometry_models_for_rules_unit(
        state=state, unit_instance_id=unit_instance_id
    ):
        if shapely_backend.base_footprint_intersects_no_mans_land(
            geometry_model.base,
            geometry_model.pose,
            battlefield_bounds=(
                0.0,
                0.0,
                battlefield_state.battlefield_width_inches,
                battlefield_state.battlefield_depth_inches,
            ),
            deployment_zones=state.mission_setup.deployment_zones,
        ):
            return True
    return False


class ShadowRegion(StrEnum):
    OWN_DEPLOYMENT_ZONE = "own_deployment_zone"
    NO_MANS_LAND = "no_mans_land"
    OPPONENT_DEPLOYMENT_ZONE = "opponent_deployment_zone"


def controlled_live_regions(
    requested_player_id: str,
    objective_record: ObjectiveControlRecord,
    additional_regions: frozenset[str],
    *,
    no_mans_land_ids: tuple[str, ...],
    opponent_ids: tuple[str, ...],
) -> tuple[ShadowRegion, ...]:
    regions: list[ShadowRegion] = [ShadowRegion.OWN_DEPLOYMENT_ZONE]
    if ShadowRegion.NO_MANS_LAND.value in additional_regions or controls_at_least_half(
        objective_record=objective_record,
        objective_ids=no_mans_land_ids,
        player_id=requested_player_id,
    ):
        regions.append(ShadowRegion.NO_MANS_LAND)
    if ShadowRegion.OPPONENT_DEPLOYMENT_ZONE.value in additional_regions or controls_at_least_half(
        objective_record=objective_record,
        objective_ids=opponent_ids,
        player_id=requested_player_id,
    ):
        regions.append(ShadowRegion.OPPONENT_DEPLOYMENT_ZONE)
    return tuple(regions)
