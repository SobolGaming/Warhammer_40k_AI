"""Own-zone containment for measured oval bases, independent of body overhang."""

import math
from dataclasses import replace

import pytest

from tests.support.section02_fixtures import MAULERFIEND, Section02Definitions
from tests.support.section03_fixtures import geometry, native_state, scenario
from tests.support.section03_setup import deployment_case
from warhammer40k_core.core.deployment_zones import DeploymentZoneCircleCutout, DeploymentZoneShape
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementRequest,
    create_empty_deployment_battlefield_state,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.large_model_setup import base_wholly_within_zone
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.prebattle import PreBattleViolation, start_is_eligible_for_scout_move
from warhammer40k_core.engine.prebattle_setup_geometry import append_setup_geometry_violations
from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase
from warhammer40k_core.geometry.pose import GeometryError, Pose
from warhammer40k_core.geometry.setup_fit import (
    Region,
    base_fits_region,
    model_wholly_within_regions,
)
from warhammer40k_core.geometry.volume import Model, ModelVolume
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)


def test_oval_deployment_at_companion_cutout(section03_definitions: Section02Definitions) -> None:
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id="mission-disruption-vs-reconnaissance-layout-3",
        terrain_layout_id="disruption-vs-reconnaissance-layout-3",
        attacker_player_id="owner",
        defender_player_id="opponent",
        attacker_force_disposition_id="disruption",
        defender_force_disposition_id="reconnaissance",
    )
    (zone,) = (z for z in mission.deployment_zones if z.player_id == "owner")
    # Use a real mid-arc segment of the mission polygon. Rotate the 120x92 mm
    # oval so its contact lies between polygonal samples of the base.
    v, w = zone.shape.polygons[0].vertices[8:10]
    phi = math.atan2(w.x - v.x, v.y - w.y)
    a, b = 60 / 25.4, 46 / 25.4
    t = math.pi / 256
    yaw = phi - math.atan(a / b * math.tan(t))
    x = (v.x + w.x) / 2 + math.cos(yaw) * a * math.cos(t) - math.sin(yaw) * b * math.sin(t)
    y = (v.y + w.y) / 2 + math.sin(yaw) * a * math.cos(t) + math.cos(yaw) * b * math.sin(t)
    unit = section03_definitions.unit(MAULERFIEND)
    for margin in (-0.00002, 0.00002):
        pose = Pose.at(x + margin * math.cos(phi), y + margin * math.sin(phi), 0, math.degrees(yaw))
        (model,) = geometry(unit, (pose,))
        assert model.base == OvalBase(2 * a, 2 * b)
        state = native_state(section03_definitions, unit)
        request, proposal = deployment_case(state, unit, mission, (pose,))
        proposal = replace(proposal, ruleset_descriptor_hash=request.ruleset_descriptor_hash)
        field = create_empty_deployment_battlefield_state(state=state)
        state.battlefield_state = field
        descriptor = state.runtime_ruleset_descriptor()
        before = state.to_payload()
        verdict = resolve_deployment_placement(
            state=state, ruleset_descriptor=descriptor, request=request, proposal=proposal
        )
        assert state.to_payload() == before
        assert verdict.is_valid is (margin > 0)
        assert (verdict.transition_batch is not None) is verdict.is_valid
        assert [v.violation_code.value for v in verdict.violations] == (
            [] if margin > 0 else ["deployment_zone_violation"] * 2
        )
        state.battlefield_state = BattlefieldRuntimeState.from_payload(field.to_payload())
        repeat = resolve_deployment_placement(
            state=state,
            ruleset_descriptor=descriptor,
            request=DeploymentPlacementRequest.from_payload(request.to_payload()),
            proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
        )
        assert repeat.to_payload() == verdict.to_payload()
        assert state.to_payload() == before


def test_prebattle_oval_origin_and_setup_share_own_zone(
    section03_definitions: Section02Definitions, section03_setup_mission: MissionSetup
) -> None:
    unit = section03_definitions.unit(MAULERFIEND)
    (zone,) = (z for z in section03_setup_mission.deployment_zones if z.player_id == "owner")
    yaw = math.atan(60 / 46 * math.tan(math.pi / 256))
    h = math.hypot(60 * math.cos(yaw), 46 * math.sin(yaw)) / 25.4
    for delta in (-0.00002, 0.00002):
        poses = (Pose.at(18 - h + delta, 15, 0, math.degrees(yaw)),)
        state = native_state(section03_definitions, unit, poses)
        state.mission_setup = section03_setup_mission
        (view,) = rules_unit_views_from_armies(armies=tuple(state.army_definitions))
        # Only the spatial origin predicate, not a grant of Scouts.
        assert start_is_eligible_for_scout_move(state=state, view=view) is (delta < 0)
        issues: list[PreBattleViolation] = []
        append_setup_geometry_violations(
            violations=issues,
            state=state,
            scenario=scenario(state),
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            view=view,
            models=geometry(unit, poses),
            deployment_zones=(zone,),
        )
        assert [v.violation_code.value for v in issues] == (
            [] if delta < 0 else ["deployment_zone_violation"] * 2
        )


def test_closed_ellipse_fit_preserves_tangency_and_union() -> None:
    ring = ((0.0, 0.0), (8.0, 0.0), (8.0, 8.0), (0.0, 8.0))
    for vertices in (ring, ring[::-1]):
        region: Region = ((vertices,), (), ())
        for base in (CircularBase(2), OvalBase(4, 2)):
            for x in (1.99998, 2.0, 2.00002, -3.0):
                m = Model("base", Pose.at(x, 4), base, ModelVolume(1))
                assert model_wholly_within_regions(m, (region,)) is (x >= 2)
    # The two polygons must cover the oval jointly. Their shared edge is internal.
    left = ((0.0, 0.0), (4.0, 0.0), (4.0, 8.0), (0.0, 8.0))
    right = ((4.0, 0.0), (8.0, 0.0), (8.0, 8.0), (4.0, 8.0))
    oval = Model("oval", Pose.at(4, 4), OvalBase(4, 2), ModelVolume(1))
    assert model_wholly_within_regions(oval, (((left, right), (), ()),))
    # Bounding-box centre is in the notch, but a disk fits down either leg.
    notch = ((0.0, 0.0), (8.0, 0.0), (8.0, 2.0), (2.0, 2.0), (2.0, 8.0), (0.0, 8.0))
    assert base_fits_region(CircularBase(0.5), (notch,))
    with pytest.raises(GeometryError, match="simple setup polygon"):
        model_wholly_within_regions(oval, ((((ring[0], ring[2], ring[1], ring[3]),), (), ()),))


def test_own_zone_excludes_the_open_cutout_between_chord_samples() -> None:
    shape = replace(
        DeploymentZoneShape.rectangle(min_x=0, min_y=0, max_x=18, max_y=44),
        cutouts=(DeploymentZoneCircleCutout(6, 22, 2),),
    )
    base = RectangularBase(4, 2)
    for angle in (0.0, 180 / 256):
        theta = math.radians(angle)
        for margin in (-0.00002, 0.00002):
            r = 4 + margin
            pose = Pose.at(6 + r * math.cos(theta), 22 + r * math.sin(theta), 0, angle)
            assert base_wholly_within_zone(Model("hull", pose, base, ModelVolume(2)), shape) is (
                margin > 0
            )
    tangent = Model("hull", Pose.at(10, 22), base, ModelVolume(2))
    assert base_wholly_within_zone(tangent, shape)
