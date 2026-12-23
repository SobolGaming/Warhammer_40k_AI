"""Terrain preparation: immutable reuse, differential legality and input isolation."""

# pyright: reportPrivateUsage=false

import math
from dataclasses import replace
from typing import cast

import pytest

from warhammer40k_core.core.ruleset_descriptor import (
    MovementMode,
    RulesetDescriptor,
    TerrainFeatureKind,
)
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.battlefield_state import ModelDisplacementKind
from warhammer40k_core.engine.movement_legality import MovementLegalityContext
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.geometry import polygons, shapely_backend
from warhammer40k_core.geometry.base import BaseShape, CircularBase, OvalBase, RectangularBase
from warhammer40k_core.geometry.pathing import (
    PathWitness,
    TerrainPathLegalityContext,
)
from warhammer40k_core.geometry.pose import GeometryError, Point3, Pose
from warhammer40k_core.geometry.terrain import (
    ObstacleVolume,
    TerrainFeatureDefinition,
    TerrainFloorDefinition,
    TerrainVolume,
    TerrainWallDefinition,
)
from warhammer40k_core.geometry.volume import Model, ModelVolume


def _preparation_legality() -> MovementLegalityContext:
    return MovementLegalityContext.from_keywords(
        keywords=("INFANTRY",),
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh(),
        movement_mode=MovementMode.NORMAL,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
        displacement_kind=ModelDisplacementKind.NORMAL_MOVE,
    )


def _preparation_context(
    legality: MovementLegalityContext,
    *,
    moving_model: Model,
    terrain_features: tuple[TerrainFeatureDefinition, ...],
    end_pose: Pose,
) -> TerrainPathLegalityContext:
    return legality.to_terrain_path_legality_context(
        moving_model=moving_model,
        witness=PathWitness.for_paths(((moving_model.model_id, (moving_model.pose, end_pose)),)),
        terrain=(),
        terrain_features=terrain_features,
        contact_footprint_available=True,
        sample_interval_inches=0.5,
    )


def _preparation_wall() -> TerrainFeatureDefinition:
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=3,
        center_y_inches=1,
        width_inches=6,
        depth_inches=6,
        display_template_id=None,
    )
    return TerrainFeatureDefinition(
        "preparation-wall",
        TerrainFeatureKind.RUINS,
        3,
        1,
        6,
        6,
        display.footprint_polygon,
        display,
        walls=(TerrainWallDefinition("wall", 3, 1, 0, 1, 1, 3),),
        floors=(TerrainFloorDefinition("floor", 3, 1, 0, 6, 6, 0.12),),
    )


@pytest.mark.parametrize("base", [CircularBase(0.5), OvalBase(2, 1), RectangularBase(2, 1)])
@pytest.mark.parametrize("rotation", [0, 15, 90, 179])
def test_prepared_terrain_samples_match_direct_intersections(
    base: BaseShape, rotation: int
) -> None:
    from warhammer40k_core.geometry.terrain_path_preparation import TerrainPathFootprints

    poses = tuple(
        Pose.at(x, y, z, facing_degrees=facing)
        for x, y, z, facing in (
            (0, 0, 0, 0),
            (1, 1, 0, 15),
            (2, 1, 0, 90),
            (1, 1, 3, 15),
            (1, 1, 0, 15),
            (100, 100, 0, 0),
        )
    )
    prepared = TerrainPathFootprints(base, poses)
    for center_x in (0.5, 1, 1.5, math.nextafter(1.5, math.inf), 3, 1000):
        terrain = TerrainVolume(
            terrain_id="probe",
            bottom_center=Point3(center_x, 0, 0),
            width=1,
            depth=1,
            height=2,
            rotation_degrees=rotation,
        )
        footprint = shapely_backend.footprint_for_terrain(terrain)
        expected = tuple(
            pose
            for pose in poses
            if footprint.intersects(shapely_backend.footprint_for_base(base, pose))
        )
        assert prepared.touching_poses(terrain) == expected
        assert prepared.touching_poses(terrain) == expected


def test_prepared_terrain_builds_each_sample_once_and_keeps_boundary_contact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from warhammer40k_core.geometry.terrain_path_preparation import TerrainPathFootprints

    calls: list[Pose] = []
    original = shapely_backend.footprint_for_base

    def counted(base: BaseShape, pose: Pose) -> shapely_backend.FootprintGeometry:
        calls.append(pose)
        return original(base, pose)

    monkeypatch.setattr(shapely_backend, "footprint_for_base", counted)
    poses = (Pose.at(0, 0), Pose.at(1, 0), Pose.at(2, 0))
    prepared = TerrainPathFootprints(CircularBase(0.5), poses)
    assert calls == []
    tangent = TerrainVolume(
        terrain_id="tangent",
        bottom_center=Point3(1, 1, 0),
        width=1,
        depth=1,
        height=1,
    )
    assert prepared.touching_poses(tangent) == (poses[1],)
    for i in range(8):
        distant = replace(tangent, bottom_center=Point3(100 + i, 100, 0))
        assert prepared.touching_poses(distant) == ()
    assert calls == list(poses)
    # A separate validation owns fresh preparation even with identical identifiers.
    other = TerrainPathFootprints(CircularBase(1), poses)
    assert other.touching_poses(tangent) != prepared.touching_poses(tangent)
    assert calls == [*poses, *poses]


def test_terrain_preparation_preserves_complete_results_and_context_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from warhammer40k_core.geometry.terrain_path_preparation import TerrainPathFootprints

    mover = Model("mover", Pose.at(1, 1), CircularBase(0.5), ModelVolume(2))
    wall = _preparation_wall()
    original = _preparation_context(
        _preparation_legality(),
        moving_model=mover,
        terrain_features=(wall,),
        end_pose=Pose.at(5, 1),
    )
    shifted = replace(mover, pose=Pose.at(1, 8), base=OvalBase(2, 1))
    contexts = (
        original,
        replace(original, can_transit_all_terrain=True),
        replace(original, movement_keywords=("VEHICLE",), can_traverse_ruins_walls=False),
        replace(
            original,
            witness=PathWitness.for_paths(((mover.model_id, (mover.pose, Pose.at(3, 1))),)),
        ),
        replace(
            original,
            witness=PathWitness.for_paths(((mover.model_id, (mover.pose, Pose.at(5, 1, 2))),)),
        ),
        replace(
            original, witness=PathWitness.for_paths(((mover.model_id, (mover.pose, mover.pose)),))
        ),
        _preparation_context(
            _preparation_legality(),
            moving_model=shifted,
            terrain_features=(wall,),
            end_pose=Pose.at(5, 8),
        ),
        replace(original, terrain_features=()),
        TerrainPathLegalityContext.from_payload(original.to_payload()),
    )
    actual = tuple(context.validate().to_payload() for context in contexts)

    def direct(self: TerrainPathFootprints, terrain: TerrainVolume) -> tuple[Pose, ...]:
        footprint = shapely_backend.footprint_for_terrain(terrain)
        return tuple(
            pose
            for pose in self.sampled_path
            if footprint.intersects(shapely_backend.footprint_for_base(self.base, pose))
        )

    monkeypatch.setattr(TerrainPathFootprints, "touching_poses", direct)
    monkeypatch.setattr(
        shapely_backend,
        "_cached_terrain_footprint",
        shapely_backend._cached_terrain_footprint.__wrapped__,
    )
    monkeypatch.setattr(
        TerrainWallDefinition,
        "_cached_terrain_volume",
        TerrainWallDefinition._cached_terrain_volume.__wrapped__,
    )
    monkeypatch.setattr(
        TerrainFloorDefinition,
        "_cached_terrain_volume",
        TerrainFloorDefinition._cached_terrain_volume.__wrapped__,
    )
    expected = tuple(context.validate().to_payload() for context in contexts)
    assert actual == expected
    assert actual[0]["is_valid"]
    assert not actual[2]["is_valid"]  # Permission changes still invalidate transit.
    assert not actual[3]["is_valid"]  # Endpoint inside terrain is never bypassed.
    assert not actual[4]["is_valid"]  # Unsupported elevated endpoint is still rejected.
    assert actual[0] == actual[-1]


def test_terrain_footprint_cache_uses_exact_horizontal_geometry() -> None:
    terrain = TerrainVolume("same-id", Point3(3, 4, 0), 2, 1, 3, 15)
    footprint = shapely_backend.footprint_for_terrain(terrain)
    # IDs, Z, height and sight policy have no part in a horizontal footprint.
    equivalent = replace(
        terrain,
        terrain_id="other-id",
        bottom_center=Point3(3, 4, 8),
        height=9,
        blocks_line_of_sight=True,
    )
    assert shapely_backend.footprint_for_terrain(equivalent) is footprint
    for changed in (
        replace(terrain, bottom_center=Point3(3.1, 4, 0)),
        replace(terrain, bottom_center=Point3(3, 4.1, 0)),
        replace(terrain, width=2.1),
        replace(terrain, depth=1.1),
        replace(terrain, rotation_degrees=15.1),
        replace(terrain, rotation_degrees=math.nextafter(15, math.inf)),
    ):
        actual = shapely_backend.footprint_for_terrain(changed)
        assert actual is not footprint
        expected = shapely_backend._cached_terrain_footprint.__wrapped__(
            (
                changed.bottom_center.x,
                changed.bottom_center.y,
                changed.width,
                changed.depth,
                changed.rotation_degrees,
            )
        )
        assert actual.bounds == expected.bounds
        assert actual.symmetric_difference(expected).is_empty
    # A warm cache must not bypass the public input boundary.
    with pytest.raises(GeometryError, match="must be a TerrainVolume"):
        shapely_backend.footprint_for_terrain(cast(TerrainVolume, []))


@pytest.mark.parametrize("wall", [True, False])
def test_terrain_volume_cache_preserves_definition_identity_and_validation(wall: bool) -> None:
    part = (
        TerrainWallDefinition("part", 3, 4, 0, 2, 1, 3, 15)
        if wall
        else TerrainFloorDefinition("part", 3, 4, 0, 2, 1, 3, 15)
    )
    volume = part.to_terrain_volume(feature_id="feature")
    assert type(volume) is (ObstacleVolume if wall else TerrainVolume)
    assert replace(part).to_terrain_volume(feature_id=" feature ") is volume
    assert part.to_terrain_volume(feature_id="other").terrain_id == "other:part"
    changed_parts = (
        replace(part, center_x_inches=3.1),
        replace(part, center_y_inches=4.1),
        replace(part, bottom_z_inches=0.1),
        replace(part, width_inches=2.1),
        replace(part, depth_inches=1.1),
        replace(part, rotation_degrees=15.1),
    )
    for changed in changed_parts:
        actual = changed.to_terrain_volume(feature_id="feature")
        assert actual != volume
        assert (
            actual.to_payload()
            == changed._cached_terrain_volume.__wrapped__(changed, "feature").to_payload()
        )
    if isinstance(part, TerrainWallDefinition):
        assert replace(part, wall_id="other").to_terrain_volume(feature_id="feature") != volume
        assert replace(part, height_inches=4).to_terrain_volume(feature_id="feature") != volume
    else:
        assert replace(part, floor_id="other").to_terrain_volume(feature_id="feature") != volume
        assert replace(part, thickness_inches=4).to_terrain_volume(feature_id="feature") != volume
    invalid_ids: tuple[object, ...] = ("", "terrain:feature", [], True)
    for invalid_id in invalid_ids:
        with pytest.raises(GeometryError):
            part.to_terrain_volume(feature_id=cast(str, invalid_id))


def test_immutable_terrain_caches_are_bounded_and_eviction_preserves_values() -> None:
    footprint_cache = shapely_backend._cached_terrain_footprint
    wall_cache = TerrainWallDefinition._cached_terrain_volume
    floor_cache = TerrainFloorDefinition._cached_terrain_volume
    footprint_cache.cache_clear()
    wall_cache.cache_clear()
    floor_cache.cache_clear()
    feature = _preparation_wall()
    original = feature.terrain_volumes()
    original_footprint = shapely_backend.footprint_for_terrain(original[0])
    for index in range(4096):
        feature_id = f"eviction-{index}"
        feature.walls[0].to_terrain_volume(feature_id=feature_id)
        volume = feature.floors[0].to_terrain_volume(feature_id=feature_id)
        shapely_backend.footprint_for_terrain(
            replace(volume, bottom_center=Point3(100 + index, 100, 0))
        )
    for cache in (footprint_cache, wall_cache, floor_cache):
        assert cache.cache_info().maxsize == 4096
        assert cache.cache_info().currsize == 4096
    rebuilt = feature.terrain_volumes()
    assert rebuilt == original
    assert all(a is not b for a, b in zip(rebuilt, original, strict=True))
    assert tuple(volume.terrain_id for volume in rebuilt) == (
        "preparation-wall:floor",
        "preparation-wall:wall",
    )
    rebuilt_footprint = shapely_backend.footprint_for_terrain(rebuilt[0])
    assert rebuilt_footprint is not original_footprint
    assert rebuilt_footprint.symmetric_difference(original_footprint).is_empty
    footprint_cache.cache_clear()
    wall_cache.cache_clear()
    floor_cache.cache_clear()


def test_base_distance_cache_preserves_order_and_exact_horizontal_keys() -> None:
    cache = shapely_backend._cached_base_distance
    cache.cache_clear()
    distance = shapely_backend.base_footprint_distance
    left = RectangularBase(2, 1)
    right = CircularBase(0.5)
    origin = Pose.at(1, 2, facing_degrees=17)
    end = Pose.at(5, 3)
    for index, (base, pose, other, target) in enumerate(
        (
            (left, origin, right, end),
            (right, end, left, origin),
            (right, end, left, Pose.at(1, 2, facing_degrees=18)),
            (OvalBase(2, 1), origin, right, end),
            (RectangularBase(2, 1.1), origin, right, end),
            (left, Pose.at(1, 2, facing_degrees=18), right, end),
            (left, origin, CircularBase(0.6), end),
            (left, origin, right, Pose.at(math.nextafter(5, math.inf), 3)),
            (left, origin, right, Pose.at(5, 4)),
        ),
        start=1,
    ):
        expected = shapely_backend.footprint_for_base(base, pose).distance(
            shapely_backend.footprint_for_base(other, target)
        )
        assert distance(base, pose, other, target) == expected
        assert cache.cache_info().misses == index
        assert distance(base, pose, other, target) == expected
        assert cache.cache_info().hits == index

    raised = Pose.at(5, 3, 7, facing_degrees=90)
    assert distance(left, origin, CircularBase(0.5), raised) == distance(left, origin, right, end)
    assert cache.cache_info().hits == 11
    warm = cache.cache_info()
    with pytest.raises(GeometryError, match="base must be a BaseShape"):
        distance(cast(BaseShape, []), origin, right, end)
    with pytest.raises(GeometryError, match="pose must be a Pose"):
        distance(left, origin, right, cast(Pose, []))
    assert cache.cache_info() == warm


def test_polygon_query_caches_validate_before_lookup_and_retain_member_order() -> None:
    distance = shapely_backend.base_footprint_distance_to_polygon
    intersects = shapely_backend.base_footprint_intersects_polygon_union
    distances = shapely_backend._cached_polygon_distance
    intersections = shapely_backend._cached_union_intersection
    distances.cache_clear()
    intersections.cache_clear()
    base = CircularBase(0.5)
    pose = Pose.at(0.5, 0.5)
    footprint = shapely_backend.footprint_for_base(base, pose)
    near = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    far = tuple((x + 3, y) for x, y in near)
    changed = ((math.nextafter(3, math.inf), 0.0), *far[1:])
    for polygon in (near, far, changed):
        expected = shapely_backend.footprint_for_polygon(polygon).distance(footprint)
        assert distance(base, pose, polygon) == expected
        assert distance(CircularBase(0.5), Pose.at(0.5, 0.5, 2), polygon) == expected
    for members in ((near, far), (far, near), (far,), (near, changed)):
        expected_hit = shapely_backend.footprint_for_polygon_union(members).intersects(footprint)
        assert intersects(base, pose, members) is expected_hit
        assert intersects(base, Pose.at(0.5, 0.5, 1), members) is expected_hit
    assert distances.cache_info().hits == distances.cache_info().misses == 3
    assert intersections.cache_info().hits == intersections.cache_info().misses == 4
    warm = distances.cache_info(), intersections.cache_info()
    # True hashes and compares equal to 1.0, even inside a tuple key.
    invalid: tuple[tuple[float, float], ...] = (near[0], (True, 0.0), *near[2:])
    assert invalid == near
    with pytest.raises(GeometryError, match="polygon coordinates must be numbers"):
        distance(base, pose, invalid)
    with pytest.raises(GeometryError, match="polygon union member 1 coordinates must be numbers"):
        intersects(base, pose, (far, invalid))
    with pytest.raises(GeometryError, match="polygon must be a tuple"):
        distance(cast(BaseShape, []), pose, cast(tuple[tuple[float, float], ...], []))
    with pytest.raises(GeometryError, match="polygon union must be a non-empty tuple"):
        intersects(base, cast(Pose, []), ())
    assert (distances.cache_info(), intersections.cache_info()) == warm


def test_horizontal_query_caches_evict_and_recompute_exact_values() -> None:
    caches = (
        shapely_backend._cached_base_distance,
        shapely_backend._cached_polygon_distance,
        shapely_backend._cached_union_intersection,
    )
    base = RectangularBase(1, 1)
    origin = Pose.at(0, 0)
    polygon = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))

    def query(pose: Pose) -> tuple[float, float, bool]:
        return (
            shapely_backend.base_footprint_distance(base, pose, base, origin),
            shapely_backend.base_footprint_distance_to_polygon(base, pose, polygon),
            shapely_backend.base_footprint_intersects_polygon_union(base, pose, (polygon,)),
        )

    for cache in caches:
        cache.cache_clear()
    original = query(origin)
    assert original == (0.0, 0.0, True)
    for x in range(1, 4097):
        result = query(Pose.at(x, 0))
        if x == 1:
            assert result == (0.0, 0.0, True)
        else:
            assert result == (x - 1.0, x - 1.5, False)
    for cache in caches:
        info = cache.cache_info()
        assert info.maxsize == info.currsize == 4096
        assert info.misses == 4097
    assert query(origin) == original
    for cache in caches:
        assert cache.cache_info().misses == 4098
        cache.cache_clear()


def test_footprint_shape_cache_preserves_validation_and_returns_fresh_coordinates() -> None:
    validate = polygons.validate_footprint_polygon
    field = "polygon union member 2"
    triangle = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
    collision = ((0.0, 0.0), (True, 0.0), (0.0, 1.0))
    bowtie = ((0.0, 0.0), (4.0, 4.0), (0.0, 4.0), (2.0, 0.0))
    assert polygons.signed_polygon_area(bowtie) == 4.0
    assert polygons.polygon_self_intersects(bowtie)
    tiny = ((0.0, 0.0), (1.0, 0.0), (0.0, 1e-9))
    assert 0 < polygons.signed_polygon_area(tiny) < 1e-9
    assert validate(field, triangle) == triangle
    with pytest.raises(
        GeometryError, match=r"^polygon union member 2 coordinates must be numbers\.$"
    ):
        validate(field, collision)

    cache = polygons._cached_validate_footprint_shape
    cache.cache_clear()
    first = validate(field, triangle)
    second = validate(field, ((-0.0, 0), (1, 0), (0, 1)))
    assert first == second == triangle
    assert first is not second
    assert math.copysign(1, first[0][0]) == 1
    assert math.copysign(1, second[0][0]) == -1
    assert all(type(value) is float for point in second for value in point)
    assert cache.cache_info().maxsize == 4096
    assert cache.cache_info().hits == cache.cache_info().misses == 1
    warm = cache.cache_info()

    class DisplayField(str):
        def __hash__(self) -> int:
            raise TypeError("Diagnostic labels must never be cache keys.")

    label = DisplayField("other area")
    assert validate(label, triangle) == triangle
    with pytest.raises(GeometryError, match="other area must be a simple polygon"):
        validate(label, bowtie)
    assert cache.cache_info().hits == warm.hits + 1
    warm = cache.cache_info()
    for malformed, reason in (
        (collision, "coordinates must be numbers"),
        (list(triangle), "must be a tuple"),
        (triangle[:2], "must contain at least three points"),
        (((), *triangle[1:]), "points must be 2-tuples"),
        (((math.nan, 0.0), *triangle[1:]), "coordinates must be finite"),
        (((0.0, math.inf), *triangle[1:]), "coordinates must be finite"),
    ):
        with pytest.raises(GeometryError) as error:
            validate(field, malformed)
        assert str(error.value) == f"{field} {reason}."
        assert cache.cache_info() == warm

    for name in (field, "Visibility polygon"):
        for invalid, message in (
            ((*triangle, triangle[0]), "must be unclosed"),
            (tiny, "must be a simple polygon with positive area"),
            (bowtie, "must be a simple polygon with positive area"),
        ):
            for _ in range(2):
                with pytest.raises(GeometryError) as error:
                    validate(name, invalid)
                assert str(error.value) == f"{name} {message}."
                assert cache.cache_info().currsize == 1
                assert cache.cache_info().hits == warm.hits

    for x in range(1, 4097):
        shifted = tuple((px + x, py) for px, py in triangle)
        assert validate(field, shifted) == shifted
    full = cache.cache_info()
    assert full.currsize == full.maxsize == 4096
    assert validate(field, triangle) == first
    assert cache.cache_info().misses == full.misses + 1
    cache.cache_clear()
