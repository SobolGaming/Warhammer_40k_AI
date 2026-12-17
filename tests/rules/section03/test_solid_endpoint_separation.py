"""Solid endpoint broad bound and exact fallback regression controls."""

import math
from dataclasses import replace

import pytest

from warhammer40k_core.core.ruleset_descriptor import TerrainFeatureKind
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.physical_model import physical_prisms
from warhammer40k_core.geometry.physical_predicates import physical_footprints_overlap
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFloorDefinition,
    TerrainWallDefinition,
)
from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification
from warhammer40k_core.geometry.terrain_solid import solid_endpoint_intersection
from warhammer40k_core.geometry.volume import Model, ModelVolume


def _solid_wall() -> TerrainFeatureDefinition:
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=13,
        center_y_inches=10,
        width_inches=6,
        depth_inches=6,
        display_template_id=None,
    )
    # After the quarter turn the wall occupies [11, 15] x [9.75, 10.25].
    return TerrainFeatureDefinition(
        "wall-feature",
        TerrainFeatureKind.RUINS,
        13,
        10,
        6,
        6,
        display.footprint_polygon,
        display,
        walls=(TerrainWallDefinition("wall", 13, 10, 0, 0.5, 4, 5, 90),),
        floors=(TerrainFloorDefinition("floor", 13, 10, 4, 6, 6, 0.1),),
        classification=TerrainAreaClassification.DENSE,
    )


def test_solid_wall_respects_rotated_footprints_and_offset_parts() -> None:
    feature = _solid_wall()
    wall = "wall-feature:wall"
    disk = Model("disk", Pose.at(10, 10), CircularBase(1), ModelVolume(1))
    assert solid_endpoint_intersection(disk, feature) is None  # tangent
    assert solid_endpoint_intersection(replace(disk, pose=Pose.at(10.00001, 10)), feature) == wall
    for base in (OvalBase(4, 1), RectangularBase(4, 1)):
        near = replace(disk, base=base, pose=Pose.at(13, 8, facing_degrees=90))
        assert solid_endpoint_intersection(near, feature) == wall
        assert solid_endpoint_intersection(replace(near, pose=Pose.at(13, 8)), feature) is None
        assert solid_endpoint_intersection(replace(near, pose=Pose.at(13, 4)), feature) is None
    far = replace(disk, pose=Pose.at(8, 10))
    assert solid_endpoint_intersection(far, feature) is None
    offset = ModelBodyPart("tip", CircularBase(0.5), 3, 0, 0, 1, "offset-fixture")
    assert solid_endpoint_intersection(replace(far, body_parts=(offset,)), feature) == wall


@pytest.mark.parametrize(
    ("x", "expected_calls"),
    [(math.nextafter(16.25, 0), 1), (16.25, 1), (math.nextafter(16.25, math.inf), 0)],
)
def test_solid_bound_only_prunes_strict_separation(x: float, expected_calls: int) -> None:
    # 13 + radius 1 + wall half-extents 0.25 + 2. All three poses are clear.
    feature = _solid_wall()
    disk = Model("at-bound", Pose.at(x, 10), CircularBase(1), ModelVolume(1))
    before = physical_footprints_overlap.cache_info()
    actual = solid_endpoint_intersection(disk, feature)
    after = physical_footprints_overlap.cache_info()
    assert after.hits + after.misses - before.hits - before.misses == expected_calls
    # Ask the original narrow predicate directly, including for the pruned pair.
    assert not physical_footprints_overlap(
        disk.base, disk.pose, RectangularBase(0.5, 4), Pose.at(13, 10, facing_degrees=90)
    )
    assert actual is None


def test_solid_rotated_offset_preserves_first_vertical_blocker() -> None:
    feature = _solid_wall()
    wall = feature.walls[0]
    above = replace(wall, wall_id="above", bottom_z_inches=3)
    second = replace(wall, wall_id="second", center_y_inches=10.125)
    feature = replace(
        feature, classification=TerrainAreaClassification.MIXED, walls=(above, wall, second)
    )
    # The 3-4-5 offset rotates the tip onto both low walls. The hull is clear.
    tip = ModelBodyPart("tip", OvalBase(1, 0.5), 5, 0, 0, 1, "offset-fixture")
    model = Model(
        "rotated",
        Pose.at(9, 7, facing_degrees=math.degrees(math.atan2(3, 4))),
        CircularBase(1),
        ModelVolume(1),
        body_parts=(tip,),
    )
    hull, prism = physical_prisms(model)
    before = physical_footprints_overlap.cache_info()
    # TerrainFeatureDefinition canonicalizes by wall ID. "above" is above
    # the prism, then "second" precedes "wall" regardless of input order.
    assert solid_endpoint_intersection(model, feature) == "wall-feature:second"
    after = physical_footprints_overlap.cache_info()
    assert after.hits + after.misses - before.hits - before.misses == 1
    for y in (10, 10.125):
        pose = Pose.at(13, y, facing_degrees=90)
        assert not physical_footprints_overlap(hull.base, hull.pose, RectangularBase(0.5, 4), pose)
        assert physical_footprints_overlap(prism.base, prism.pose, RectangularBase(0.5, 4), pose)
    reordered = replace(feature, walls=(above, second, wall))
    assert solid_endpoint_intersection(model, reordered) == "wall-feature:second"
