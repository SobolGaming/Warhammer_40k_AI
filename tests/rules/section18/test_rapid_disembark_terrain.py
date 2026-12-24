"""Passengers must satisfy the terrain condition used by their arriving transport."""

import pytest

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section18_fixtures import transport_scene
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.ingress_placement_restrictions import restrictions_for_arrival
from warhammer40k_core.engine.transports import (
    DisembarkModeKind,
    TransportMovementStatus,
    resolve_disembark,
)
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(("x", "valid"), [(18, True), (22, False)])
def test_rapid_disembark_rechecks_original_terrain_region_for_passengers(
    section18_definitions: Section02Definitions, x: int, valid: bool
) -> None:
    from warhammer40k_core.engine.arrival_placement_conditions import ArrivalPlacementCondition
    from warhammer40k_core.engine.ingress_placement_restrictions import IngressPlacementRestrictions
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.reserve_arrival_hooks import ReserveArrivalDistanceGrant
    from warhammer40k_core.rules.mission_pack_import import (
        warhammer_event_companion_2026_07_mission_pack,
    )

    s = transport_scene(section18_definitions)
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id="mission-disruption-vs-reconnaissance-layout-2",
        terrain_layout_id="disruption-vs-reconnaissance-layout-2",
        attacker_player_id="owner",
        defender_player_id="opponent",
        attacker_force_disposition_id="disruption",
        defender_force_disposition_id="reconnaissance",
    )
    # A constructed transport restriction exercises only passenger inheritance.
    area_id = "disruption-vs-reconnaissance-layout-2-7x11-5-central-west"
    grant = ReserveArrivalDistanceGrant(
        hook_id="constructed:s18:area",
        source_id="constructed:s18:ingress",
        enemy_horizontal_distance_inches=6.0,
        replay_payload={"area": area_id},
        placement_conditions=(ArrivalPlacementCondition((), False, (), None, (area_id,)),),
    )
    rules = restrictions_for_arrival(
        placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
        battle_round=2,
        strategic_rule=None,
        deep_strike_enemy_distance=6,
        source_restrictions=(),
        distance_grants=(grant,),
    )
    result = resolve_disembark(
        scenario=s.scenario,
        ruleset_descriptor=s.state.runtime_ruleset_descriptor(),
        cargo_state=s.cargo,
        selection=s.selection(
            DisembarkModeKind.RAPID_DISEMBARK,
            TransportMovementStatus.INGRESS_MOVE,
            poses=(Pose.at(x, 22),),
        ),
        unit=s.passenger,
        transport_placement=s.carrier_placement,
        ingress_restrictions=IngressPlacementRestrictions.from_payload(rules.to_payload()),
        enemy_deployment_zones=mission.enemy_deployment_zones_for_player("owner"),
        deployment_zones=mission.deployment_zones,
        mission_setup=mission,
    )
    assert result.is_valid is valid, result.violations
    if valid:
        assert result.updated_cargo_state is not None
        assert result.updated_cargo_state.embarked_unit_instance_ids == ()
    else:
        assert {v.violation_code.value for v in result.violations} == {
            "rapid_disembark_ingress_restriction"
        }
        assert result.updated_cargo_state is None
        assert result.transition_batch is None
