"""Continuous closest-position proof for a destroyed model set back up on the battlefield.

A valid proposal supplies the upper bound. A strictly closer feasible pose disproves
it. No search radius, headings or rounded grid are used to certify optimality.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import pairwise

from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.base import BaseShape, CircularBase, RectangularBase
from warhammer40k_core.geometry.emergency_setup_proof import SetupTerrain
from warhammer40k_core.geometry.endpoint_support import endpoint_support_elevations
from warhammer40k_core.geometry.physical_model import (
    collision_geometry_is_rotation_invariant,
    physical_prisms,
    physical_radius,
    transit_model,
)
from warhammer40k_core.geometry.physical_predicates import nonoverlapping, separated_from_solid
from warhammer40k_core.geometry.placement_predicates import Footprint, PlacementPredicates
from warhammer40k_core.geometry.pose import Pose, contact_planes_coincide
from warhammer40k_core.geometry.section_contact import VerticalBody, section_separated
from warhammer40k_core.geometry.terrain import TerrainVolume
from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification
from warhammer40k_core.geometry.visibility_algebra import (
    TRUE,
    Formula,
    RealTerm,
    both,
    decide,
    either,
    term,
)
from warhammer40k_core.geometry.visibility_exact import convex_polygon_parts
from warhammer40k_core.geometry.volume import Model

type _Point = tuple[RealTerm, RealTerm]
type _Ring = tuple[_Point, ...]


@dataclass(frozen=True, slots=True)
class ReturnSpace:
    anchor: Model
    blockers: tuple[Model, ...]
    enemy_ids: frozenset[str]
    terrain: tuple[SetupTerrain, ...]
    width: float
    depth: float
    horizontal: float
    vertical: float


def _fixed(points: tuple[tuple[float, float], ...]) -> _Ring:
    return tuple((term(Fraction(x)), term(Fraction(y))) for x, y in points)


def _ring(base: BaseShape, shape: Footprint) -> _Ring:
    local = shapely_backend.footprint_vertices(
        shapely_backend.footprint_for_base(base, Pose.at(0, 0))
    )
    return tuple(shape.world(term(Fraction(u)), term(Fraction(v))) for u, v in local)


def _separated(ctx: PlacementPredicates, a: _Ring, b: _Ring, gap: float = 0.0) -> Formula:
    """Strict separating axis for the same convex polygons used in endpoint distance."""
    nx, ny, bound = ctx.scalar(), ctx.scalar(), ctx.scalar()
    return both(
        (nx * nx + ny * ny).eq(1),
        *((x * nx + y * ny).le(bound) for x, y in a),
        *((x * nx + y * ny).gt(bound + Fraction(gap)) for x, y in b),
    )


def _inside(point: _Point, polygon: _Ring) -> Formula:
    # A convex footprint can have either winding.
    x, y = point
    sides = tuple(
        (x - a) * (d - b) - (y - b) * (c - a) for (a, b), (c, d) in pairwise((*polygon, polygon[0]))
    )
    return either(both(*(v.ge(0) for v in sides)), both(*(v.le(0) for v in sides)))


def _contact(ctx: PlacementPredicates, a: _Ring, b: _Ring) -> Formula:
    point = (ctx.scalar(), ctx.scalar())
    return both(_inside(point, a), _inside(point, b))


def _volume_ring(volume: TerrainVolume) -> _Ring:
    return _fixed(shapely_backend.footprint_vertices(shapely_backend.footprint_for_terrain(volume)))


def _physical_clear(
    ctx: PlacementPredicates, model: Model, shape: Footprint, other: Model, *, multipart: bool
) -> Formula:
    if model.volume.section is not None or other.volume.section is not None:
        return section_separated(ctx, VerticalBody.at(model, shape), VerticalBody.fixed(other))
    if multipart:
        return nonoverlapping(ctx, shape, Footprint.fixed(other.base, other.pose))
    dx = shape.x - Fraction(other.pose.position.x)
    dy = shape.y - Fraction(other.pose.position.y)
    # The physical collision owner permits external tangency of the bounding circles.
    outside = (dx**2 + dy**2).ge(Fraction(model.base.max_radius() + other.base.max_radius()) ** 2)
    if type(model.base) is CircularBase and type(other.base) is CircularBase:
        return outside
    return either(
        outside,
        _separated(
            ctx,
            _ring(model.base, shape),
            _fixed(
                shapely_backend.footprint_vertices(
                    shapely_backend.footprint_for_base(other.base, other.pose)
                )
            ),
        ),
    )


def _unengaged(
    ctx: PlacementPredicates, model: Model, shape: Footprint, other: Model, limit: float
) -> Formula:
    if type(model.base) is CircularBase and type(other.base) is CircularBase:
        # Match bases_within_distance, including its use of the exact binary inputs.
        dx = shape.x - Fraction(other.pose.position.x)
        dy = shape.y - Fraction(other.pose.position.y)
        radius = Fraction(model.base.radius) + Fraction(other.base.radius) + Fraction(limit)
        return (dx**2 + dy**2).gt(radius**2)
    return _separated(
        ctx,
        _ring(model.base, shape),
        _fixed(
            shapely_backend.footprint_vertices(
                shapely_backend.footprint_for_base(other.base, other.pose)
            )
        ),
        limit,
    )


def return_prism_footprint(
    part: Model, x: RealTerm, y: RealTerm, c: RealTerm, s: RealTerm
) -> Footprint:
    u, v = Fraction(part.pose.position.x), Fraction(part.pose.position.y)
    return Footprint.moving_local(part.base, u, v, part.pose.facing.degrees, x, y, c, s)


def _terrain(
    ctx: PlacementPredicates,
    source: Model,
    parts: tuple[tuple[Model, Footprint], ...],
    features: tuple[SetupTerrain, ...],
) -> Formula:
    primary = parts[0][1]
    z, top = source.volume.vertical_interval(source.pose)
    constraints: list[Formula] = []
    supported: list[Formula] = []
    for entry in features:
        feature = entry.feature
        if feature.classification in (
            TerrainAreaClassification.DENSE,
            TerrainAreaClassification.MIXED,
        ):
            for wall in (*feature.wall_volumes(), *feature.solid_opening_volumes()):
                for part, shape in parts:
                    lower, upper = part.volume.vertical_interval(part.pose)
                    if lower >= min(3.0, wall.top_z_inches()) or upper <= wall.bottom_center.z:
                        continue
                    solid = Footprint.fixed(
                        RectangularBase(wall.width, wall.depth),
                        Pose.at(
                            wall.bottom_center.x,
                            wall.bottom_center.y,
                            facing_degrees=wall.rotation_degrees,
                        ),
                    )
                    constraints.append(separated_from_solid(ctx, shape, solid))
        footprint = _ring(source.base, primary)
        touched: list[Formula] = []
        for surface in feature.support_surfaces(no_overhang_required=entry.no_overhang):
            if not contact_planes_coincide(surface.z_inches, z):
                continue
            floor = _fixed(surface.footprint_polygon())
            elevated = surface.z_inches > 0
            if not (entry.elevated_allowed if elevated else entry.ground_allowed):
                constraints.append(_separated(ctx, footprint, floor))
                continue
            if entry.no_overhang and (elevated or entry.ground_containment):
                contained = both(*(_inside(point, floor) for point in footprint))
                constraints.append(either(contained, _separated(ctx, footprint, floor)))
                touched.append(contained)
            else:
                touched.append(_contact(ctx, footprint, floor))
            if z == surface.z_inches:
                supported.append(touched[-1])
        clear = [
            _separated(ctx, footprint, _volume_ring(volume))
            for volume in feature.terrain_volumes()
            if top >= volume.bottom_center.z and z <= volume.top_z_inches()
        ]
        if z > 0 and entry.no_overhang:
            polygon = tuple((Fraction(x), Fraction(y)) for x, y in feature.rules_footprint_points())
            clear.extend(
                _separated(ctx, footprint, tuple((term(u), term(v)) for u, v in piece))
                for piece in convex_polygon_parts(polygon)
            )
        constraints.append(either(*touched, both(*clear)))
    return both(*constraints, TRUE if z == 0 else either(*supported))


def _plane(space: ReturnSpace, distance: Fraction, z: float) -> bool:
    origin = space.anchor.pose.position
    radius2 = distance**2 - (Fraction(z) - Fraction(origin.z)) ** 2
    if radius2 <= 0:
        return False
    ctx = PlacementPredicates()
    x, y = ctx.scalar(), ctx.scalar()
    rules = [((x - Fraction(origin.x)) ** 2 + (y - Fraction(origin.y)) ** 2).lt(radius2)]
    source = replace(space.anchor, pose=Pose.at(0, 0, z))
    if collision_geometry_is_rotation_invariant(source):
        c, s = term(1), term(0)
    else:
        c, s = ctx.scalar(), ctx.scalar()
        rules.append((c * c + s * s).eq(1))
    parts = tuple(
        (part, return_prism_footprint(part, x, y, c, s)) for part in physical_prisms(source)
    )
    for part in physical_prisms(transit_model(source)):
        shape = return_prism_footprint(part, x, y, c, s)
        if type(part.base) is CircularBase:
            r = Fraction(part.base.radius)
            rules.extend(
                (
                    shape.x.ge(r),
                    shape.y.ge(r),
                    shape.x.le(Fraction(space.width) - r),
                    shape.y.le(Fraction(space.depth) - r),
                )
            )
        else:
            rules.extend(
                both(u.ge(0), v.ge(0), u.le(Fraction(space.width)), v.le(Fraction(space.depth)))
                for u, v in _ring(part.base, shape)
            )

    for other in space.blockers:
        enemy = other.model_id in space.enemy_ids
        for part, shape in parts:
            for fixed in physical_prisms(other):
                if part.volume.vertical_gap_to(part.pose, fixed.volume, fixed.pose) == 0:
                    # No point in the search ball can bring an unshifted
                    # round return into a strictly disjoint fixed envelope.
                    if not source.body_parts and shape.kind == "circle":
                        x0, y0, x1, y1 = Footprint.fixed(fixed.base, fixed.pose).fixed_bounds()
                        reach = shape.a + distance
                        px, py = Fraction(origin.x), Fraction(origin.y)
                        if x0 > px + reach or y0 > py + reach or x1 < px - reach or y1 < py - reach:
                            continue
                    rules.append(
                        _physical_clear(
                            ctx,
                            part,
                            shape,
                            fixed,
                            multipart=bool(source.body_parts or other.body_parts),
                        )
                    )
        if enemy:
            for part in source.rules_distance_subjects():
                for fixed in other.rules_distance_subjects():
                    if (
                        part.volume.vertical_gap_to(part.pose, fixed.volume, fixed.pose)
                        <= space.vertical
                    ):
                        rules.append(
                            _unengaged(
                                ctx,
                                part,
                                return_prism_footprint(part, x, y, c, s),
                                fixed,
                                space.horizontal,
                            )
                        )
    rules.append(_terrain(ctx, source, parts, space.terrain))
    return decide(both(*rules), tuple(ctx.names))


def closer_return_exists(space: ReturnSpace, *, distance: float, tolerance: float) -> bool:
    """Prove existence inside the open ball, including all supported elevations."""
    limit = Fraction(distance) - Fraction(tolerance)
    if limit <= 0:
        return False
    # A conservative box culls only objects unreachable by any orientation in the ball.
    center = space.anchor.pose.position
    reach = limit + Fraction(physical_radius(space.anchor))

    def nearby(bounds: tuple[float, float, float, float]) -> bool:
        x0, y0, x1, y1 = bounds
        return (
            Fraction(x0) - reach <= Fraction(center.x) <= Fraction(x1) + reach
            and Fraction(y0) - reach <= Fraction(center.y) <= Fraction(y1) + reach
        )

    features = tuple(entry for entry in space.terrain if nearby(entry.feature.bounds()))
    blockers = tuple(
        m
        for m in space.blockers
        if max(
            abs(Fraction(m.pose.position.x) - Fraction(center.x)),
            abs(Fraction(m.pose.position.y) - Fraction(center.y)),
        )
        <= reach + Fraction(physical_radius(m)) + Fraction(space.horizontal)
    )
    # For one isolated polygon and a disjoint circular return, translating
    # along the closest-point normal increases the base gap by exactly the
    # translation length. No translation can increase it by more. Use the
    # same polygon distance owner as engagement, on a clear ground plane.
    if (
        not features
        and center.z == 0
        and len(blockers) == 1
        and type(space.anchor.base) is CircularBase
        and not space.anchor.body_parts
        and min(
            Fraction(center.x),
            Fraction(center.y),
            Fraction(space.width) - Fraction(center.x),
            Fraction(space.depth) - Fraction(center.y),
        )
        >= reach
    ):
        other = blockers[0]
        if (
            other.model_id in space.enemy_ids
            and type(other.base) is not CircularBase
            and not other.body_parts
            and space.anchor.volume.vertical_gap_to(space.anchor.pose, other.volume, other.pose)
            <= space.vertical
        ):
            gap = space.anchor.base_distance_to(other)
            if gap > 0:
                return Fraction(gap) + limit > Fraction(space.horizontal)
    local = replace(space, terrain=features, blockers=blockers)
    elevations = endpoint_support_elevations(
        terrain=(), features=tuple(entry.feature for entry in features)
    )
    return any(_plane(local, limit, z) for z in elevations)
