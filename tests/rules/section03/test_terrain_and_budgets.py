"""Full-witness obstruction and heterogeneous-M contract; no source-stat certification."""

import math
from dataclasses import replace

import pytest

from tests.support.section02_fixtures import CHAOS_SPAWN, Section02Definitions
from tests.support.section03_fixtures import geometry, native_state, paths, scenario
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.ruleset_descriptor import TerrainFeatureKind
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.endpoint_placement import terrain_endpoint_placement_violation
from warhammer40k_core.engine.phases.movement import resolve_normal_move
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.pathing import (
    PathValidationContext,
    PathWitness,
)
from warhammer40k_core.geometry.physical_model import physical_prisms
from warhammer40k_core.geometry.physical_predicates import physical_footprints_overlap
from warhammer40k_core.geometry.pose import Point3, Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFloorDefinition,
    TerrainVolume,
    TerrainWallDefinition,
)
from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification
from warhammer40k_core.geometry.terrain_solid import solid_endpoint_intersection
from warhammer40k_core.geometry.volume import Model, ModelVolume


@pytest.mark.parametrize(("end_y", "valid"), [(10, False), (14, True)])
def test_actual_base_must_fit_entire_transit_space(
    section03_definitions: Section02Definitions, end_y: float, valid: bool
) -> None:
    unit = section03_definitions.unit(CHAOS_SPAWN)
    model = geometry(unit, (Pose.at(10, end_y), Pose.at(10, 18)))[0]
    wall = TerrainVolume("solid-wall", Point3(13, 10, 0), 0.5, 3, 5)
    witness = PathWitness.for_paths(((model.model_id, (model.pose, Pose.at(16, end_y))),))
    result = PathValidationContext(
        moving_model=model,
        witness=witness,
        battlefield_width_inches=60,
        battlefield_depth_inches=44,
        enemy_engagement_horizontal_inches=2,
        enemy_engagement_vertical_inches=5,
        terrain=(wall,),
    ).validate()
    assert result.is_valid is valid
    if not valid:
        assert result.violations[0].violation_code == "terrain_collision"


@pytest.mark.parametrize(("distance", "valid"), [(2, True), (2.001, False)])
def test_constructed_mixed_m_characteristics_keep_each_physical_model_budget(
    section03_definitions: Section02Definitions, distance: float, valid: bool
) -> None:
    native = section03_definitions.unit(CHAOS_SPAWN)
    models = tuple(
        replace(
            m,
            characteristics=tuple(
                CharacteristicValue.from_raw(Characteristic.MOVEMENT, value)
                if c.characteristic is Characteristic.MOVEMENT
                else c
                for c in m.characteristics
            ),
        )
        for m, value in zip(native.own_models, (2, 6), strict=True)
    )
    unit = replace(native, name="CONSTRUCTED mixed-M Core contract", own_models=models)
    starts = (Pose.at(10, 10), Pose.at(12.5, 10))
    ends = (Pose.at(10, 10 + distance), Pose.at(12.5, 14))
    state = native_state(section03_definitions, unit, starts)
    board = scenario(state)
    result = resolve_normal_move(
        scenario=board,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_placement=board.battlefield_state.unit_placement_by_id(unit.unit_instance_id),
        path_witness=paths(unit, starts, ends),
    )
    assert result.is_valid is valid
    distances = {
        r.movement_distance_witness.model_id: r.movement_distance_witness.budget
        for r in result.path_validation_results
        if r.movement_distance_witness is not None
    }
    assert distances[unit.own_model_ids()[0]] is not None
    if not valid:
        assert (
            result.path_validation_results[0].violations[0].violation_code
            == "movement_distance_exceeded"
        )


@pytest.mark.parametrize(("end_x", "valid"), [(13, False), (16, True)])
def test_native_model_cannot_end_embedded_in_terrain(
    section03_definitions: Section02Definitions, end_x: float, valid: bool
) -> None:
    unit = section03_definitions.unit(CHAOS_SPAWN)
    model = geometry(unit, (Pose.at(10, 10), Pose.at(10, 13)))[0]
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=13,
        center_y_inches=10,
        width_inches=6,
        depth_inches=6,
        display_template_id=None,
    )
    feature = TerrainFeatureDefinition(
        "wall-feature",
        TerrainFeatureKind.RUINS,
        13,
        10,
        6,
        6,
        display.footprint_polygon,
        display,
        walls=(TerrainWallDefinition("wall", 13, 10, 0, 0.5, 3, 5),),
        floors=(TerrainFloorDefinition("floor", 13, 10, 4, 6, 6, 0.1),),
    )
    result = terrain_endpoint_placement_violation(
        model=replace(model, pose=Pose.at(end_x, 10)),
        unit=unit,
        ruleset_descriptor=native_state(section03_definitions, unit).runtime_ruleset_descriptor(),
        terrain_features=(feature,),
        violation_code="embedded_endpoint",
        placement_label="Core move",
    )
    assert (result is None) is valid
    if result is not None:
        assert result.blocker_id == "wall-feature:wall"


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
