"""Infiltration through analytic enemy zones on an empty board."""

import math
from dataclasses import replace

import pytest

from tests.support.section02_fixtures import RANGERS, Section02Definitions
from tests.support.section03_fixtures import grid, native_state
from tests.support.section03_setup import deployment_case
from warhammer40k_core.core.deployment_zones import (
    DeploymentZone,
    DeploymentZoneCircleCutout,
    DeploymentZonePoint,
    DeploymentZonePolygon,
    DeploymentZonePolygonCutout,
    DeploymentZoneShape,
)
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementResolution,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.geometry.base import (
    BaseShape,
    CircularBase,
    OvalBase,
    RectangularBase,
    TrapezoidalBase,
)
from warhammer40k_core.geometry.pose import GeometryError, Pose
from warhammer40k_core.geometry.setup_fit import Region, footprint_within_region_distance


def _clearance_zone(kind: str, reach: float) -> tuple[DeploymentZone, float, float]:
    # Halfway between adjacent sampled vertices on a round rim.
    a = math.pi / 4 + math.pi / 256
    c, d = math.cos(a), math.sin(a)
    if kind == "corner":
        return (
            DeploymentZone.rectangle("east", "opponent", min_x=42, min_y=22, max_x=60, max_y=44),
            42 - reach * c,
            22 - reach * d,
        )
    if kind == "edge":
        v = tuple(
            DeploymentZonePoint(x, y)
            for x, y in ((42 + 12 * d / c, 10), (60, 10), (60, 34), (42 - 12 * d / c, 34))
        )
        return (
            DeploymentZone("east", "opponent", DeploymentZoneShape((DeploymentZonePolygon(v),))),
            42 - reach * c,
            22 - reach * d,
        )
    outer = DeploymentZoneShape.rectangle(min_x=19, min_y=1, max_x=59, max_y=43)
    cut: DeploymentZoneCircleCutout | DeploymentZonePolygonCutout
    if kind == "circle":
        cut = DeploymentZoneCircleCutout(39, 22, 12)
    else:
        assert kind == "polygon"
        cut = DeploymentZonePolygonCutout(
            tuple(
                DeploymentZonePoint(39 + u * c - v * d, 22 + u * d + v * c)
                for u, v in ((-12, -12), (12, -12), (12, 12), (-12, 12))
            )
        )
    zone = DeploymentZone("east", "opponent", replace(outer, cutouts=(cut,)))
    return zone, 39 + (12 - reach) * c, 22 + (12 - reach) * d


@pytest.mark.parametrize("kind", ["corner", "edge", "polygon", "circle"])
@pytest.mark.parametrize("gap", [7.99998, 8.0, 8.00002])
def test_infiltrator_zone_clearance(
    section03_definitions: Section02Definitions,
    section03_setup_mission: MissionSetup,
    kind: str,
    gap: float,
) -> None:
    unit = section03_definitions.unit(RANGERS)
    first = geometry_model_at_pose(model=unit.own_models[0], pose=Pose.at(0, 0))
    assert isinstance(first.base, CircularBase)
    zone, x, y = _clearance_zone(kind, gap + first.base.radius)
    (west,) = (
        item
        for item in section03_setup_mission.deployment_zones
        if item.deployment_zone_id == "west"
    )
    mission = replace(
        section03_setup_mission,
        deployment_zones=(west, DeploymentZone.from_payload(zone.to_payload())),
    )
    poses = tuple(Pose.at(x - pt.position.x, y - pt.position.y) for pt in grid(unit, 0, 0))
    state = native_state(section03_definitions, unit)
    request, proposal = deployment_case(state, unit, mission, poses)
    assert state.battlefield_state is not None
    assert not state.battlefield_state.placed_armies
    before = state.to_payload()

    def resolve() -> DeploymentPlacementResolution:
        return resolve_deployment_placement(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            request=request,
            proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
        )

    result = resolve()
    assert result.to_payload() == resolve().to_payload()
    assert state.to_payload() == before
    assert result.is_valid == (gap > 8)
    assert (result.transition_batch is not None) == result.is_valid
    assert [
        (v.violation_code.value, v.model_instance_id, v.blocker_id) for v in result.violations
    ] == ([] if gap > 8 else [("infiltrators_enemy_zone_distance", first.model_id, "east")])


@pytest.mark.parametrize(
    "base", [CircularBase(2), OvalBase(4, 2), RectangularBase(4, 2), TrapezoidalBase(4, 2, 1)]
)
def test_cutout_rims_require_a_common_reachable_point(base: BaseShape) -> None:
    outer = ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0))
    hole = ((-16.0, -16.0), (10.0, -16.0), (10.0, 16.0), (-16.0, 16.0))
    region: Region = ((outer,), (hole,), ((0, 0, 5),))
    # The nearer circular rim lies inside the open polygonal cutout.
    assert not footprint_within_region_distance(base, Pose.at(0, 0), region, 7.99998)
    assert footprint_within_region_distance(base, Pose.at(0, 0), region, 8)


def test_oval_clearance_respects_open_hole_and_disjoint_cutouts() -> None:
    base = OvalBase(4, 2)
    region: Region = ((((-20, -20), (20, -20), (20, 20), (-20, 20)),), (), ((0, 0, 10),))
    assert not footprint_within_region_distance(base, Pose.at(0, 0), region, 7.99998)
    assert footprint_within_region_distance(base, Pose.at(0, 0), region, 8)
    # The support reaches the near edge but neither distant cutout can mask it.
    far: Region = (
        (((0, 0), (18, 0), (18, 44), (0, 44)),),
        (((2, 5), (3, 5), (3, 7), (2, 7)),),
        ((5, 5, 3),),
    )
    assert footprint_within_region_distance(base, Pose.at(28, 22, 0, 180), far, 8)
    assert not footprint_within_region_distance(base, Pose.at(28, 22, 0, 180), far, 7.99998)


def test_zone_parts_share_cutouts_and_reject_missing_bounds() -> None:
    first = ((1.0, -1.0), (2.0, -1.0), (2.0, 1.0), (1.0, 1.0))
    last = ((9.0, -1.0), (10.0, -1.0), (10.0, 1.0), (9.0, 1.0))
    region: Region = ((first, last), (), ((1.5, 0, 2),))
    base, pose = CircularBase(1), Pose.at(0, 0)
    assert not footprint_within_region_distance(base, pose, region, 7.99998)
    assert footprint_within_region_distance(base, pose, region, 8)
    with pytest.raises(GeometryError, match="at least one polygon"):
        footprint_within_region_distance(base, pose, ((), (), ()), 8)
    with pytest.raises(GeometryError, match="nonnegative"):
        footprint_within_region_distance(base, pose, region, -1)
