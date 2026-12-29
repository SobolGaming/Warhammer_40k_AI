"""Local transforms and continuous model bodies, independent of support bases."""

import itertools
import json
import math
from dataclasses import replace
from fractions import Fraction
from typing import cast

import pytest

from tests.support.december_projected_hulls import (
    continuous_subject,
    projected_roster,
    stepped_subject,
)
from tests.support.section01_geometry import witnessed_query
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitInstance
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase, TrapezoidalBase
from warhammer40k_core.geometry.base_contact_proof import closer_body_endpoint_exists
from warhammer40k_core.geometry.collision import CollisionSet
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.model_body import ModelBodyPart, ModelBodyPartPayload
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.movement_reachability import MovementGoal
from warhammer40k_core.geometry.objective_endpoint_proof import objective_endpoint_excluded
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.physical_model import (
    models_overlap_physically,
    physical_prisms,
    physical_top,
    transit_model,
)
from warhammer40k_core.geometry.physical_predicates import physical_footprints_overlap
from warhammer40k_core.geometry.physical_visibility import (
    physical_model_visibility_prisms,
    resolve_physical_any_visibility,
    resolve_physical_visibility,
)
from warhammer40k_core.geometry.pose import GeometryError, Point3, Pose
from warhammer40k_core.geometry.return_placement_proof import (
    ReturnSpace,
    closer_return_exists,
    return_prism_footprint,
)
from warhammer40k_core.geometry.setup_fit import (
    Region,
    model_fits_regions,
    model_wholly_within_regions,
)
from warhammer40k_core.geometry.shapely_backend import footprint_for_base
from warhammer40k_core.geometry.tactical_setup_proof import (
    TacticalSetupProofQuery,
    TacticalSupportRegion,
    TacticalSupportSurface,
    tactical_setup_is_excluded,
)
from warhammer40k_core.geometry.terrain import ObstacleVolume, TerrainVolume
from warhammer40k_core.geometry.visibility_algebra import decide, term
from warhammer40k_core.geometry.visibility_shapes import model_visibility_prism, rational_point
from warhammer40k_core.geometry.volume import Model, ModelVolume


def _box(x: float, y: float) -> tuple[Region, ...]:
    return (((((-x, -y), (x, -y), (x, y), (-x, y)),), (), ()),)


def test_yaw_contract_and_solver_fit() -> None:
    flat = ModelBodyPart("rib", RectangularBase(8, 2), 0, 0, 1, 2, "section")
    assert "yaw_degrees" not in flat.to_payload()
    for bad in (True, None, -181, 360, "72", math.inf):
        with pytest.raises(GeometryError):
            ModelBodyPart.from_payload(
                cast(ModelBodyPartPayload, {**flat.to_payload(), "yaw_degrees": bad})
            )
    cross = replace(flat, part_id="other", yaw_degrees=90)
    one = Model("m", Pose.at(0, 0), CircularBase(1), ModelVolume(1), (cross,))
    assert model_wholly_within_regions(one, _box(1.1, 4.1))
    assert not model_wholly_within_regions(one, _box(4.1, 1.1))
    pair = replace(one, body_parts=(flat, cross))
    assert not model_fits_regions(pair, _box(4.1, 1.1))
    assert model_fits_regions(pair, _box(4.1, 4.1))


@pytest.mark.parametrize("parent", [0, 90])
@pytest.mark.parametrize("yaw", [72, -144])
def test_radial_local_axes_preserve_parent_offset(parent: int, yaw: int) -> None:
    def rotate(x: float, y: float, angle: int) -> tuple[float, float]:
        t = math.radians(angle)
        return (x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t))

    dx, dy = rotate(53, 0, yaw)
    rib = ModelBodyPart(
        "probe", RectangularBase(14, 17), dx, dy, 15, 1, "rib-section", yaw_degrees=yaw
    )
    model = Model(
        "m", Pose.at(0, 0, 2, facing_degrees=parent), CircularBase(50), ModelVolume(3), (rib,)
    )
    restored = Model.from_payload(json.loads(json.dumps(model.to_payload())))
    assert restored == model
    _, part = physical_prisms(restored)
    assert part.pose.facing.degrees == (parent + yaw) % 360
    ux, uy = rotate(53, 0, parent + yaw)
    assert math.isclose(part.pose.position.x, ux, abs_tol=1e-12)
    assert math.isclose(part.pose.position.y, uy, abs_tol=1e-12)
    assert part.pose.position.z == 17
    for x, y, inside in ((59, -8, True), (61, 0, False), (59, 9, False)):
        u, v = rotate(x, y, parent + yaw)
        assert (
            model_visibility_prism(part).contains_point((Fraction(u), Fraction(v), Fraction(17)))
            is inside
        )


def test_return_prism_uses_local_axes_and_parent_translation() -> None:
    bar = ModelBodyPart("rib", RectangularBase(4, 1), 3, 0, 1, 1, "rib-evidence", yaw_degrees=90)
    one = Model("anchor", Pose.at(0, 0), CircularBase(0.5), ModelVolume(1), (bar,))
    _, part = physical_prisms(one)
    shape = return_prism_footprint(part, term(10), term(10), term(0), term(1))
    assert decide(shape.member(term(11), term(13)), ())
    assert not decide(shape.member(term(10), term(14)), ())


MM = 25.4


def _body(owner: str, angle: float = 0) -> Model:
    catalog, request, _ = projected_roster(owner)
    record = continuous_subject(owner)
    _, selection = request.unit_selections
    unit = UnitFactory(catalog, (record,)).instantiate_unit(
        army_id=request.army_id,
        selection=selection,
        datasheet=catalog.datasheet_by_id(selection.datasheet_id),
    )
    assert unit == UnitInstance.from_payload(json.loads(json.dumps(unit.to_payload())))
    (model,) = unit.own_models
    return geometry_model_at_pose(model=model, pose=Pose.at(0, 0, facing_degrees=angle))


@pytest.mark.parametrize("reverse", [False, True])
def test_partial_nose_sight(reverse: bool) -> None:
    # A wall covers y >= 0, with a clear corridor along negative y.
    nose = physical_model_visibility_prisms(_body("space-marines"))[-1:]
    enemy = physical_model_visibility_prisms(
        Model(
            "enemy",
            Pose.at(85 / MM, 0, 30 / MM),
            RectangularBase(2 / MM, 70 / MM),
            ModelVolume(10 / MM),
        )
    )
    wall = physical_model_visibility_prisms(
        Model(
            "wall",
            Pose.at(75.5 / MM, 40 / MM),
            RectangularBase(11 / MM, 80 / MM),
            ModelVolume(80 / MM),
        )
    )
    source, target = (enemy, nose) if reverse else (nose, enemy)
    assert resolve_physical_any_visibility(source, target, wall, wall, None).model_visible
    result = resolve_physical_visibility(source, target, wall, wall, None)
    assert result.model_visible
    assert not result.model_fully_visible


@pytest.mark.parametrize(
    ("owner", "volumes", "top", "gap"), [("space-marines", 6, 72, 12), ("tyranids", 19, 140, 29)]
)
@pytest.mark.parametrize("angle", [0, 90])
def test_support_and_physical_clearance(
    owner: str, volumes: int, top: int, gap: int, angle: int
) -> None:
    body = _body(owner, angle)
    ship = owner == "space-marines"
    assert body.measures_every_part is ship
    assert len(physical_prisms(body)) == volumes
    assert len(body.rules_distance_subjects()) == (volumes if ship else 1)
    assert math.isclose(body.volume.height * MM, 3)
    assert math.isclose(physical_top(body) * MM, top)
    assert transit_model(body).body_parts == ()
    assert Model.from_payload(json.loads(json.dumps(body.to_payload()))) == body
    parts = physical_model_visibility_prisms(body)

    def local(x: float, y: float, z: float) -> Point3:
        u, v = (x, y) if not angle else (-y, x)
        return Point3(u / MM, v / MM, z / MM)

    probe = Model(
        "probe",
        Pose.at(80 / MM if not angle else 0, 80 / MM if angle else 0),
        CircularBase(1 / MM),
        ModelVolume(50 / MM),
    )
    for source, target in ((body, probe), (probe, body)):
        context = DistanceMeasurementContext.from_models(source, target)
        assert math.isclose(context.horizontal_distance_inches() * MM, gap)
        assert math.isclose(context.closest_distance_inches() * MM, gap)
        assert source.is_within_range(target, (gap + 0.01) / MM)
        assert not source.is_within_range(target, (gap - 0.01) / MM)

    def check(x: float, y: float, z: float, occupied: bool) -> None:
        solid = ObstacleVolume("probe", local(x, y, z - 0.1), 0.2 / MM, 0.2 / MM, 0.2 / MM)
        assert CollisionSet(terrain_blockers=(solid,)).colliding_terrain_ids(body) == (
            ("probe",) if occupied else ()
        )
        point = rational_point(local(x, y, z))
        assert any(part.contains_point(point) for part in parts) is occupied

    check(0, 0, 2, True)
    check(0, 0, 5, False)
    if ship:
        check(-18, 0, 14, True)
        check(-14, 0, 14, False)
        check(65, 23, 36, True)
        check(65, 27, 36, False)
        check(65, 0, 27, False)
        check(68, 0, 36, False)
        check(0, 0, 71, True)
        for i in range(8):
            x = 22 + 45 * (i + 0.5) / 8
            half = 32 - 8 * (x - 22) / 45
            check(x, half - 0.35, 36, True)
            check(x, half + 0.35, 36, False)
    else:
        check(0, 0, 14.5, False)
        check(0, 0, 15.5, True)
        check(0, 0, 127, True)
        check(0, 0, 129, False)
        for direction in range(0, 360, 72):
            t = math.radians(direction)
            for x, y, z, solid in (
                (59, 8, 16, True),
                (59.75, 8, 16, False),
                (59, 0, 61, False),
                (44.496, 32.328, 16, False),
                (46, 8, 16, True),
                (22, 6, 101, True),
                (22, 6, 139, False),
                (22, 4, 139, True),
            ):
                check(
                    x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t), z, solid
                )


@pytest.mark.parametrize("angle", [0, 37, 90])
def test_sporocyst_outer_radius_is_measured_to_rib_corners(angle: int) -> None:
    body = _body("tyranids", angle)
    shapes = physical_prisms(body)[1:]
    ribs = {
        p.part_id: solid
        for p, solid in zip(body.body_parts, shapes, strict=True)
        if p.part_id.startswith("rib-")
    }
    assert len(ribs) == 10
    stations = ((15, 46, 60, 17), (60, 48, 58, 14), (100, 36, 42, 10))
    for group, (start, end) in enumerate(itertools.pairwise(stations)):
        for yaw in (0, 72, 144, -144, -72):
            rib = ribs[f"rib-{group}:{yaw}"]
            assert isinstance(rib.base, RectangularBase)
            assert rib.pose.facing.degrees == (angle + yaw) % 360
            assert math.isclose(rib.pose.position.z * MM, start[0])
            assert math.isclose(rib.volume.height * MM, end[0] - start[0])
            assert math.isclose(rib.base.width * MM, start[3])
            t = math.radians(angle + yaw)
            c, s = math.cos(t), math.sin(t)
            prism = model_visibility_prism(rib)
            # Probe both ends and each 5 mm band against the interpolated radius.
            for offset in (0.001, *range(2, end[0] - start[0], 5), end[0] - start[0] - 0.001):
                f = offset / (end[0] - start[0])
                radius = start[2] + f * (end[2] - start[2])
                half = (start[3] + f * (end[3] - start[3])) / 2
                face = math.sqrt(radius**2 - half**2)
                for u, v, inside in (
                    (face - 0.01, half - 0.01, True),
                    (face + 0.01, half - 0.01, False),
                    (face - 0.01, half + 0.01, False),
                ):
                    point = Point3(
                        (u * c - v * s) / MM, (u * s + v * c) / MM, (start[0] + offset) / MM
                    )
                    assert prism.contains_point(rational_point(point)) is inside


@pytest.mark.parametrize("owner", ["space-marines", "tyranids"])
def test_continuous_body_is_bound_to_exact_source_and_parts(owner: str) -> None:
    with pytest.raises(GeometryError):
        ModelGeometry.from_catalog_record(stepped_subject(owner))
    record = continuous_subject(owner)
    shape = ModelGeometry.from_catalog_record(record)
    assert ModelGeometry.from_payload(json.loads(json.dumps(shape.to_payload()))) == shape
    with pytest.raises(GeometryError):
        ModelGeometry.from_catalog_record(replace(record, source_ids=("wrong",)))
    for key, value in (("yaw_degrees", 19), ("bottom_inches", 0), ("height_inches", 2)):
        parts = json.loads(json.dumps(shape.to_payload()))
        parts["body_parts"][1][key] = value
        with pytest.raises(GeometryError):
            ModelGeometry.from_payload(parts)


def test_sporocyst_deployment_requires_a_whole_legal_translated_pose() -> None:
    # Take and Hold layout 1, attacker. The perimeter has an inside corner.
    zone: Region = ((((0, 60), (44, 60), (44, 48), (22, 48), (22, 40), (0, 40)),), (), ())
    body = _body("tyranids")
    valid = replace(body, pose=Pose.at(14, 56.9, facing_degrees=90))
    assert model_wholly_within_regions(valid, (zone,))
    for angle in (90, 0):
        overhang = replace(body, pose=Pose.at(14, 57.8, facing_degrees=angle))
        assert model_wholly_within_regions(transit_model(overhang), (zone,))
        assert not model_wholly_within_regions(overhang, (zone,))
    assert model_fits_regions(body, (zone,))
    field: Region = ((((0, 0), (44, 0), (44, 60), (0, 60)),), (), ())
    assert model_fits_regions(body, (field,), base_regions=(zone,))


def test_yawed_fit_needs_full_proof_on_inconclusive_bounds() -> None:
    # The base is inside the diamond even though its enclosing box is not.
    rib = ModelBodyPart("bar", RectangularBase(0.2, 1), 0, 0, 1, 1, "owner", yaw_degrees=90)
    actor = Model("actor", Pose.at(0, 0), CircularBase(1), ModelVolume(1), (rib,))
    diamond: Region = ((((1.5, 0), (0, 1.5), (-1.5, 0), (0, -1.5)),), (), ())
    assert model_wholly_within_regions(actor, (diamond,))
    # All corners of the bar fit. Its interior crosses a hole outside the support base.
    gap: Region = (_box(2, 2)[0][0], (((1.2, -0.2), (1.3, -0.2), (1.3, 0.2), (1.2, 0.2)),), ())
    stretched = replace(actor, body_parts=(replace(rib, base=RectangularBase(0.2, 3)),))
    assert model_wholly_within_regions(transit_model(stretched), (gap,))
    assert not model_wholly_within_regions(stretched, (gap,))
    assert not model_fits_regions(actor, _box(2, 2), base_regions=_box(0.5, 0.5))
    assert not model_fits_regions(actor, _box(2, 2), base_contact=(1, 0, 4))


def test_failed_centroid_keeps_rotated_fit_and_independent_base_proof() -> None:
    rib = ModelBodyPart("rib", RectangularBase(4, 1), 0, 0, 1, 1, "owner", yaw_degrees=90)
    actor = Model("rotating", Pose.at(0, 0), CircularBase(0.4), ModelVolume(1), (rib,))
    region = _box(2.1, 0.6)
    assert not model_wholly_within_regions(actor, region)
    assert model_wholly_within_regions(
        replace(actor, pose=Pose.at(0, 0, facing_degrees=90)), region
    )
    assert model_fits_regions(actor, region)
    assert model_fits_regions(actor, region, base_regions=_box(0.45, 0.45))
    assert model_fits_regions(actor, region, base_contact=(1, 0, 0.4))


@pytest.mark.parametrize(
    ("offset", "overlap"), [(0.01, False), (0.0, False), (-0.5e-9, False), (-2e-9, True)]
)
def test_disjoint_frames_preserve_exact_contact(offset: float, overlap: bool) -> None:
    # One long wall runs along Y. A gap or tangency has no interior penetration.
    wall = RectangularBase(6, 2)
    for shape in (RectangularBase(2, 1), OvalBase(2, 1), CircularBase(1)):
        a, b = Pose.at(0, 0), Pose.at(2 + offset, 0, facing_degrees=90)
        assert physical_footprints_overlap(shape, a, wall, b) is overlap
        assert physical_footprints_overlap(wall, b, shape, a) is overlap


def test_tilted_box_extents_are_conservative_not_a_collision_verdict() -> None:
    # Overlapping world boxes can still be disjoint on a local axis.
    bar = RectangularBase(8, 1)
    at = Pose.at(0, 0, facing_degrees=45)
    assert not physical_footprints_overlap(bar, at, bar, Pose.at(0, 2, facing_degrees=45))
    assert physical_footprints_overlap(bar, at, bar, Pose.at(0, 1, facing_degrees=45))
    assert physical_footprints_overlap(bar, at, bar, Pose.at(5, 5, facing_degrees=45))


@pytest.mark.parametrize("angle", [0.0, math.degrees(math.atan2(3, 4))])
@pytest.mark.parametrize("frame", [False, True])
def test_tilted_oval_at_six_inches(angle: float, frame: bool) -> None:
    # The far point projects inside the end face. Its distance is therefore
    # determined by the ellipse support, independent of in-plane rotation.
    theta = math.radians(angle)
    yaw = math.radians(20)
    support = math.hypot(52.5 * math.cos(yaw), 35 * math.sin(yaw))
    hull = Model(
        "hull", Pose.at(0, 0, 0, angle), RectangularBase(225 / MM, 140 / MM), ModelVolume(58 / MM)
    )
    for source, edge, z, height in [
        (hull, 112.5, 0, 4),
        (_body("space-marines", angle), 67, 44, 2),
    ]:
        for delta in (-0.001, 0.001):
            x = (edge + 6 * MM - support + delta) / MM
            target = Model(
                "oval",
                Pose.at(x * math.cos(theta), x * math.sin(theta), z / MM, angle + 20),
                OvalBase(105 / MM, 70 / MM),
                ModelVolume(height / MM),
                measures_every_part=frame,
            )
            ctx = DistanceMeasurementContext.from_models(source, target)
            restored = DistanceMeasurementContext.from_payload(
                json.loads(json.dumps(ctx.to_payload()))
            )
            assert restored == ctx
            for horizontal in (True, False):
                assert restored.target_wholly_within_distance(6, horizontal_only=horizontal) is (
                    delta < 0
                )


@pytest.mark.parametrize("angle", [0.0, math.degrees(math.atan2(3, 4))])
@pytest.mark.parametrize("frame", [False, True])
def test_continuous_nose_covers_tilted_target_only_within_limit(angle: float, frame: bool) -> None:
    # The nose edge is 8*x + 45*y = 1616. Project the rotated ellipse onto its normal.
    support = math.hypot(8 * (8 * 3 + 45 * 4) / 5, 3 * (-8 * 4 + 45 * 3) / 5)
    gap = (54 * 8 + 20 * 45 + support - 1616) / math.hypot(8, 45)
    assert 1.0544 < gap < 1.05456
    theta = math.radians(angle)
    c, s = math.cos(theta), math.sin(theta)
    target = Model(
        "tilt",
        Pose.at(
            (54 * c - 20 * s) / MM,
            (54 * s + 20 * c) / MM,
            44 / MM,
            angle + math.degrees(math.atan2(4, 3)),
        ),
        OvalBase(16 / MM, 6 / MM),
        ModelVolume(4 / MM),
        measures_every_part=frame,
    )
    ctx = DistanceMeasurementContext.from_models(_body("space-marines", angle), target)
    for horizontal in (True, False):
        threshold = gap if horizontal or not frame else math.hypot(gap, 2)
        for delta in (-0.00004, 0.00004):
            assert ctx.target_wholly_within_distance(
                (threshold + delta) / MM, horizontal_only=horizontal
            ) is (delta > 0)


def test_whole_offset_requires_interior_and_preserves_tangency() -> None:
    def at(key: str, x: float, y: float, length: float, width: float) -> ModelBodyPart:
        return ModelBodyPart(key, RectangularBase(length, width), x, y, 0, 1, "case")

    bars = (at("top", 0, 1.5, 4, 1), at("bottom", 0, -1.5, 4, 1), at("right", 1.5, 0, 1, 4))
    frame = Model(
        "ring",
        Pose.at(-1.5, 0),
        RectangularBase(1, 4),
        ModelVolume(1),
        tuple(replace(b, offset_x_inches=b.offset_x_inches + 1.5) for b in bars),
        True,
    )
    target = Model("full", Pose.at(0, 0), RectangularBase(4, 4), ModelVolume(1))
    ctx = DistanceMeasurementContext.from_models(frame, target)
    # The four boundary edges lie inside the bars at any distance. The center needs one inch.
    assert not ctx.target_wholly_within_distance(math.nextafter(1.0, 0.0))
    assert ctx.target_wholly_within_distance(1.0)
    rounded = replace(frame, pose=Pose.at(0, 0), base=OvalBase(4, 2), body_parts=())
    corner = replace(target, base=RectangularBase(4, 2))
    ellipse = DistanceMeasurementContext.from_models(rounded, corner)
    assert not ellipse.target_wholly_within_distance(0.1)
    assert ellipse.target_wholly_within_distance(1.0)


def test_opposing_worst_heights_require_continuous_union() -> None:
    high = ModelBodyPart("upper", CircularBase(1), 0, 0, 4, 1, "upper-source")
    split = Model("split", Pose.at(0, 0), CircularBase(1), ModelVolume(1), (high,), True)
    prism = Model("tall", Pose.at(0, 0), CircularBase(1), ModelVolume(5), measures_every_part=True)
    ctx = DistanceMeasurementContext.from_models(split, prism)
    assert ctx.target_wholly_within_distance(0.1, horizontal_only=True)
    assert not ctx.target_wholly_within_distance(1.49)
    assert ctx.target_wholly_within_distance(1.5)
    assert DistanceMeasurementContext.from_models(
        split, replace(prism, measures_every_part=False)
    ).target_wholly_within_distance(0.1)


def test_ordinary_target_uses_nearest_vertical_gap_and_full_footprint() -> None:
    source = Model("source", Pose.at(0, 0), RectangularBase(2, 2), ModelVolume(1))
    target = Model("raised", Pose.at(3, 0, 5), RectangularBase(2, 2), ModelVolume(2))
    # The far edge projects three inches beyond the source. The bottom is
    # four inches above it, while the top is six inches above it.
    ordinary = DistanceMeasurementContext.from_models(source, target)
    assert ordinary.target_wholly_within_distance(3, horizontal_only=True)
    assert not ordinary.target_wholly_within_distance(math.nextafter(5.0, 0.0))
    assert ordinary.target_wholly_within_distance(5)
    frame = DistanceMeasurementContext.from_models(
        source, replace(target, measures_every_part=True)
    )
    assert not frame.target_wholly_within_distance(5)
    assert frame.target_wholly_within_distance(7)


@pytest.mark.parametrize(("radius_mm", "gap_mm"), [(1.0, 5.0), (12.5, MM)])
def test_raised_body_measures_to_round_base_at_tilted_support(
    radius_mm: float, gap_mm: float
) -> None:
    # The closest vertical gap excludes the wide wing pods. The stem is
    # too far inboard, so the 70 mm wide support controls the outer edge.
    angle = 37
    source = _body("space-marines", angle)
    theta = math.radians(angle)
    for delta in (-0.00004, 0.00004):
        along = (35 + gap_mm - radius_mm + delta) / MM
        target = Model(
            "round",
            Pose.at(-math.sin(theta) * along, math.cos(theta) * along),
            CircularBase(radius_mm / MM),
            ModelVolume(1 / MM),
        )
        ctx = DistanceMeasurementContext.from_models(source, target)
        restored = DistanceMeasurementContext.from_payload(json.loads(json.dumps(ctx.to_payload())))
        assert restored == ctx
        assert restored.target_wholly_within_distance(gap_mm / MM) is (delta < 0)


def test_oblique_round_base_needs_the_entire_source_union() -> None:
    # At this support normal the 25 mm base clears the raised cockpit and
    # wing pod. Its farthest point is controlled by the underlying oval.
    angle = 37
    source = _body("space-marines", angle)
    theta = math.radians(angle)
    c, s = math.cos(theta), math.sin(theta)
    normal = math.radians(79)
    nx, ny = math.cos(normal), math.sin(normal)
    h = math.hypot(52.5 * nx, 35 * ny)
    for delta in (-0.001, 0.001):
        x = nx * (52.5**2 / h + MM - 12.5 + delta)
        y = ny * (35**2 / h + MM - 12.5 + delta)
        target = Model(
            "round",
            Pose.at((x * c - y * s) / MM, (x * s + y * c) / MM),
            CircularBase(12.5 / MM),
            ModelVolume(30 / MM),
        )
        ctx = DistanceMeasurementContext.from_models(source, target)
        assert ctx.closest_distance_inches() < 1
        assert ctx.target_wholly_within_distance(1) is (delta < 0)

    # The trial far point is beyond the oval, but another part covers it.
    end = ModelBodyPart("end", RectangularBase(1, 1.5), 3, 0, 0, 1, "second")
    oval = Model("oval", Pose.at(0, 0), OvalBase(4, 2), ModelVolume(1))
    disk = Model("test", Pose.at(2.5, 0), CircularBase(0.5), ModelVolume(1))
    assert not DistanceMeasurementContext.from_models(oval, disk).target_wholly_within_distance(0.5)
    pair = replace(oval, body_parts=(end,), measures_every_part=True)
    assert DistanceMeasurementContext.from_models(pair, disk).target_wholly_within_distance(0.5)


def _pose(x: float, y: float, angle: int) -> Pose:
    a, b = (x, y) if angle == 0 else (-y, x)
    return Pose.at(12 + a / 25.4, 12 + b / 25.4, 0, angle)


def _placed_body(angle: int, *, tyranid: bool) -> Model:
    subject = _body("tyranids" if tyranid else "space-marines")
    return replace(subject, pose=_pose(0, 0, angle))


def _proof(blocker: Model, m: Model, mm: float) -> bool:
    space = ReturnSpace(m, (blocker,), frozenset(), (), 44, 60, 2, 5)
    return closer_return_exists(space, distance=mm / 25.4, tolerance=1e-6)


@pytest.mark.parametrize("angle", [0, 90])
def test_inset_empty_space(angle: int) -> None:
    m = _placed_body(angle, tyranid=True)
    subject = Model(
        "test-probe", _pose(59.7, 8, angle), CircularBase(0.05 / 25.4), ModelVolume(16 / 25.4)
    )
    point = subject.pose.position
    corner = rational_point(Pose.at(point.x, point.y, 16 / 25.4).position)
    assert not any(s.contains_point(corner) for s in physical_model_visibility_prisms(m))
    assert not models_overlap_physically(subject, m)
    assert _proof(m, subject, 0.02)


@pytest.mark.parametrize("angle", [0, 90])
def test_recover_round_base_outside_inset(angle: int) -> None:
    m = _placed_body(angle, tyranid=True)
    x = 75.1
    gap = math.sqrt(60**2 - 8.5**2) + 16 - x
    assert 0 < gap < 0.5

    def at(distance: float) -> Model:
        return Model(
            "returning",
            _pose(x + distance, 0, angle),
            CircularBase(16 / 25.4),
            ModelVolume(38 / 25.4),
        )

    assert models_overlap_physically(at(0), m)
    for delta in (-0.01, 0.01):
        assert models_overlap_physically(at(gap + delta), m) is (delta < 0)
        assert _proof(m, at(0), gap + delta) is (delta > 0)


@pytest.mark.parametrize("angle", [0, 90])
def test_speeder_still_uses_tapered_nose(angle: int) -> None:
    m = _placed_body(angle, tyranid=False)
    subject = Model(
        "returning", _pose(82.75, 0, angle), CircularBase(16 / 25.4), ModelVolume(38 / 25.4)
    )
    assert models_overlap_physically(subject, m)
    assert not _proof(m, subject, 0.24)
    assert _proof(m, subject, 0.26)


@pytest.mark.parametrize("angle", [0, 90])
@pytest.mark.parametrize("goal", ["contact", "objective"])
def test_section_gap_is_a_real_endpoint(angle: int, goal: str) -> None:
    blocker = _placed_body(angle, tyranid=True)
    source = Model(
        "charger", _pose(75.5, 0, angle), CircularBase(16 / 25.4), ModelVolume(38 / 25.4)
    )
    endpoint = _pose(75.48, 0, angle)
    final = replace(source, pose=endpoint)
    assert not models_overlap_physically(source, blocker)
    assert not models_overlap_physically(final, blocker)
    assert 0 < final.range_to(blocker) < source.range_to(blocker)
    budget = 0.04 / 25.4
    query = witnessed_query(
        source,
        endpoint,
        budget,
        MovementGoal(disk=(_pose(39.49, 0, angle), CircularBase(20 / 25.4))),
        (blocker,),
    )
    assert query.path_context.validate().is_valid
    if goal == "contact":
        assert closer_body_endpoint_exists(
            source, blocker, budget, source.range_to(blocker), (0.0,)
        )
        assert not closer_body_endpoint_exists(source, blocker, budget, 9.43 / 25.4, (0.0,))
    else:
        assert not objective_endpoint_excluded(query)
        missed = replace(
            query, goal=MovementGoal(disk=(_pose(39.41, 0, angle), CircularBase(20 / 25.4)))
        )
        assert objective_endpoint_excluded(missed)


@pytest.mark.parametrize("yaw", [0, 90])
@pytest.mark.parametrize("radius", [60, 62])
def test_elevated_bay_exclusion(yaw: int, radius: int) -> None:
    # A geometric negative certificate, no faction-specific transport permission.
    # At z70 the core radius is 45, decreasing through the passenger's height.
    # The two adjacent ribs do not reach the central bay at 36 degrees.
    spore = _placed_body(yaw, tyranid=True)
    t = math.radians(yaw + 36)
    x = 12 + math.cos(t) * radius / MM
    y = 12 + math.sin(t) * radius / MM
    passenger = Model(
        "passenger", Pose.at(x, y, 70 / MM), CircularBase(16 / MM), ModelVolume(38 / MM)
    )
    carrier = Model("carrier", Pose.at(x, y, 145 / MM), CircularBase(20 / MM), ModelVolume(12 / MM))
    assert not models_overlap_physically(carrier, spore)
    assert not models_overlap_physically(passenger, carrier)
    assert DistanceMeasurementContext.from_models(carrier, passenger).target_wholly_within_distance(
        3
    )
    blocked = radius < 61
    assert models_overlap_physically(passenger, spore) is blocked
    width = 16.01 / MM
    support = TacticalSupportSurface((x - width, y - width, x + width, y + width), 70 / MM)
    region = TacticalSupportRegion((x - 6, y - 6, x + 6, y + 6), (support,))
    query = TacticalSetupProofQuery(
        (passenger,), (carrier,), (carrier, spore), (), 3, 1, 1, 5, (region,)
    )
    assert tactical_setup_is_excluded(query) is blocked


@pytest.mark.parametrize("yaw", [0, 90])
@pytest.mark.parametrize("delta", [0.1, -0.1])
def test_sight_clips_the_live_face(yaw: int, delta: float) -> None:
    # Width and radius interpolate from (17,60) at z15 to (14,58) at z60.
    # These rays cross a single component of the registered physical assembly.
    spore = _placed_body(yaw, tyranid=True)
    (face,) = [i for i, part in enumerate(spore.body_parts, 1) if part.part_id == "rib-0:0"]
    obstacle = physical_model_visibility_prisms(spore)[face]
    radius = 60 - 2 / 45
    width = 17 - 3 / 45
    beam = math.sqrt(radius**2 - (width / 2) ** 2) + 0.5 + delta

    def eye(y: float) -> Model:
        pp = _pose(beam, y, yaw).position
        return Model(
            "eye" + str(y),
            Pose.at(pp.x, pp.y, 15.99 / MM),
            RectangularBase(0.02 / MM, 0.02 / MM),
            ModelVolume(0.02 / MM),
        )

    for sign in [1, -1]:
        a, b = eye(14 * sign), eye(-14 * sign)
        assert not models_overlap_physically(a, spore)
        assert not models_overlap_physically(b, spore)
        p, q = map(physical_model_visibility_prisms, (a, b))
        assert obstacle.intersects_corridor(
            rational_point(a.pose.position), rational_point(b.pose.position)
        ) is (delta < 0)
        blockers = physical_model_visibility_prisms(spore)
        assert len(blockers) == 19
        answer = resolve_physical_visibility(p, q, blockers, blockers, None)
        assert answer.model_visible is (delta > 0)
        assert answer.model_fully_visible is (delta > 0)


def test_tapered_footprint_cache_distinguishes_tip_width() -> None:
    pose = Pose.at(4, 8, facing_degrees=90)
    narrow = TrapezoidalBase(45 / MM, 64 / MM, 48 / MM)
    wide = replace(narrow, tip_width=56 / MM)
    # A probe near the forward end distinguishes two plans with identical bounds.
    probe = footprint_for_base(CircularBase(0.1 / MM), Pose.at(4 - 26 / MM, 8 + 21 / MM))
    for base, tip, hit in ((narrow, 48, False), (wide, 56, True), (narrow, 48, False)):
        footprint = footprint_for_base(base, pose)
        assert math.isclose(footprint.area * MM**2, 45 * (64 + tip) / 2)
        assert footprint.intersects(probe) is hit


@pytest.mark.parametrize("angle", [0, 90])
@pytest.mark.parametrize(
    ("bottom", "height", "radius", "half_width", "offset", "blocked"),
    [
        (0, 38, 60, 8.5, -0.01, True),
        (0, 38, 60, 8.5, 0.01, False),
        (0, 14, 60, 8.5, -0.01, False),
        (37.5, 15, 59, 7.75, -0.01, True),
        (37.5, 15, 59, 7.75, 0.01, False),
        (80, 15, 50, 6, -0.01, True),
        (80, 15, 50, 6, 0.01, False),
    ],
)
def test_witness_grazing_stationary_rib(
    angle: int,
    bottom: float,
    height: int,
    radius: float,
    half_width: float,
    offset: float,
    blocked: bool,
) -> None:
    spore = _placed_body(angle, tyranid=True)
    face = math.sqrt(radius**2 - half_width**2)

    # Each elevated path grazes the rib midway between two height stations.
    # Its 2.90 mm travel fits between successive regular samples.
    def pose(t: float) -> Pose:
        at = _pose(
            face + (16 + offset + t) / math.sqrt(2),
            half_width + (16 + offset - t) / math.sqrt(2),
            angle,
        ).position
        return Pose.at(at.x, at.y, bottom / MM, angle)

    _assert_graze(spore, pose(-1.45), pose(0), pose(1.45), height, blocked)


@pytest.mark.parametrize("angle", [0, 90])
@pytest.mark.parametrize(
    ("offset", "height", "blocked"), [(-0.01, 38, True), (0.01, 38, False), (-0.01, 27, False)]
)
def test_witness_grazing_speeder_nose(
    angle: int, offset: float, height: int, blocked: bool
) -> None:
    speeder = _placed_body(angle, tyranid=False)

    def pose(t: float) -> Pose:
        return _pose(
            67 + (16 + offset + t) / math.sqrt(2), 24 + (16 + offset - t) / math.sqrt(2), angle
        )

    _assert_graze(speeder, pose(-1.45), pose(0), pose(1.45), height, blocked)


def _assert_graze(
    blocker: Model, start: Pose, middle: Pose, end: Pose, height: int, blocked: bool
) -> None:
    mover = Model("charger", start, CircularBase(16 / MM), ModelVolume(height / MM))
    assert not models_overlap_physically(mover, blocker)
    assert not models_overlap_physically(replace(mover, pose=end), blocker)
    assert models_overlap_physically(replace(mover, pose=middle), blocker) is blocked
    path = witnessed_query(
        mover, end, 3 / MM, MovementGoal(disk=(end, CircularBase(20 / MM))), (blocker,)
    ).path_context
    result = path.validate()
    assert result.is_valid is not blocked
    if blocked:
        (crossing,) = result.violations
        assert crossing.violation_code == "enemy_model_base_crossed"
        assert crossing.model_id == mover.model_id
        assert crossing.blocker_id == blocker.model_id


@pytest.mark.parametrize("angle", [0, 90])
@pytest.mark.parametrize("offset", [-0.01, 0.01])
def test_rib_crossing_independent_of_witness_subdivision(angle: int, offset: float) -> None:
    spore = _placed_body(angle, tyranid=True)
    face = math.sqrt(60**2 - 8.5**2)

    def tangent(t: float, z: float) -> Pose:
        p = _pose(
            face + (16 + offset + t) / math.sqrt(2), 8.5 + (16 + offset - t) / math.sqrt(2), angle
        ).position
        return Pose.at(p.x, p.y, z / MM, angle)

    begin = _pose(112, 8.5 + (16 + offset + 1.45) / math.sqrt(2), angle)
    contact_y = math.sqrt(66**2 - 60**2)
    end = _pose(60, contact_y, angle)
    mover = Model("charger", begin, CircularBase(16 / MM), ModelVolume(38 / MM))
    query = witnessed_query(
        mover, end, 3, MovementGoal(disk=(end, CircularBase(20 / MM))), (spore,)
    )
    wall = TerrainVolume("climb", _pose(85, 44, angle).position, 6 / MM, 6 / MM, 50 / MM)
    middle = tangent(0, 0.005)
    assert models_overlap_physically(replace(mover, pose=middle), spore) is (offset < 0)
    # The same incline must produce the same result with or without a waypoint at contact.
    for waypoints in ((middle,), ()):
        path = (
            begin,
            tangent(-1.45, 0),
            *waypoints,
            tangent(1.45, 0.01),
            tangent(1.45, 0),
            _pose(72, contact_y, angle),
            end,
        )
        witness = PathWitness.for_paths(((mover.model_id, path),))
        terrain = replace(query.terrain_context, witness=witness, terrain=(wall,))
        assert terrain.validate().is_valid
        (missing,) = replace(terrain, terrain=()).validate().violations
        assert missing.violation_code == "climbing_contact_required"
        result = replace(query.path_context, witness=witness, terrain=()).validate()
        assert result.is_valid is (offset > 0)
        if offset < 0:
            (crossing,) = result.violations
            assert crossing.violation_code == "enemy_model_base_crossed"
            assert crossing.blocker_id == spore.model_id


@pytest.mark.parametrize("initial", [8, 9.99, 10, 11])
def test_climb_past_speeder_underside(initial: float) -> None:
    speeder = _placed_body(0, tyranid=False)

    def pose(x: float, z: float) -> Pose:
        return Pose.at(12 + x / MM, 12, z / MM)

    # At 10 mm, rounding the entry fraction can leave the top just below
    # the nose. At 11 the collision begins sooner. Keep a true clear pass too.
    for x in (84, 80):
        wall = TerrainVolume("climb", _pose(x + 3, 23, 0).position, 6 / MM, 6 / MM, 50 / MM)
        mover = Model("climber", pose(x, 0), CircularBase(16 / MM), ModelVolume(14 / MM))
        end = pose(x + 6, 0)
        query = witnessed_query(
            mover, end, 3, MovementGoal(disk=(end, CircularBase(20 / MM))), (speeder,)
        )
        interior = pose(x + 2.7, initial + 0.45 * (20 - initial))
        assert models_overlap_physically(replace(mover, pose=interior), speeder) is (
            x == 80 and initial > 8
        )
        for waypoints in ((interior,), ()):
            poses = (mover.pose, pose(x, initial), *waypoints, pose(x + 6, 20), end)
            witness = PathWitness.for_paths(((mover.model_id, poses),))
            assert (
                replace(query.terrain_context, witness=witness, terrain=(wall,)).validate().is_valid
            )
            result = replace(query.path_context, witness=witness).validate()
            assert result.is_valid is (x == 84 or initial == 8)
            if x == 80 and initial > 8:
                assert {v.violation_code for v in result.violations} == {"enemy_model_base_crossed"}
