"""Existence of a translated/rotated analytic base wholly inside a setup region.

Fit coordinates use decimal rationals. Fixed clearance uses binary coordinates. A negative answer
requires an unsatisfiability proof over *all* translations and orientations; failed
sampling, terrain congestion and the proposed orientation are never such proof.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache
from math import isqrt

from warhammer40k_core.geometry.base import (
    BaseShape,
    CircularBase,
    OvalBase,
    RectangularBase,
    TrapezoidalBase,
)
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.physical_predicates import binary_footprint
from warhammer40k_core.geometry.placement_predicates import (
    Footprint,
    PlacementPredicates,
    body_frame,
    rational,
)
from warhammer40k_core.geometry.pose import GeometryError, Pose
from warhammer40k_core.geometry.section_contact import VerticalBody
from warhammer40k_core.geometry.setup_circle_fit import circle_containment
from warhammer40k_core.geometry.visibility_algebra import (
    Formula,
    RealTerm,
    both,
    decide,
    either,
    implies,
    negate,
    quantified,
    term,
    variable,
)
from warhammer40k_core.geometry.visibility_exact import (
    RationalPolygon,
    _validate_rational_polygon,  # pyright: ignore[reportPrivateUsage]
    convex_polygon_parts,
)
from warhammer40k_core.geometry.volume import Model

type Polygon = tuple[tuple[float, float], ...]
type Circle = tuple[float, float, float]
type Region = tuple[tuple[Polygon, ...], tuple[Polygon, ...], tuple[Circle, ...]]


def _rational_polygon(
    polygon: Polygon, coordinate: Callable[[float], Fraction] = rational
) -> RationalPolygon:
    return tuple((coordinate(x), coordinate(y)) for x, y in polygon)


def _inside(x: RealTerm, y: RealTerm, polygon: RationalPolygon, *, strict: bool = False) -> Formula:
    def halfplanes(part: RationalPolygon) -> Formula:
        values = tuple(
            (term(b[0] - a[0]) * (y - a[1]) - term(b[1] - a[1]) * (x - a[0]))
            for a, b in zip(part, (*part[1:], part[0]), strict=True)
        )
        return both(*(v.gt(0) if strict else v.ge(0) for v in values))

    # Cutout interior excludes its outside boundary, not internal triangulation seams.
    if strict:
        boundary = either(
            *(
                both(
                    (term(b[0] - a[0]) * (y - a[1]) - term(b[1] - a[1]) * (x - a[0])).eq(0),
                    x.ge(min(a[0], b[0])),
                    x.le(max(a[0], b[0])),
                    y.ge(min(a[1], b[1])),
                    y.le(max(a[1], b[1])),
                )
                for a, b in zip(polygon, (*polygon[1:], polygon[0]), strict=True)
            )
        )
        return both(_inside(x, y, polygon), negate(boundary))
    return either(*(halfplanes(part) for part in convex_polygon_parts(polygon)))


def _region_membership(
    x: RealTerm, y: RealTerm, region: Region, coordinate: Callable[[float], Fraction] = rational
) -> Formula:
    polygons, holes, circles = region
    return both(
        either(*(_inside(x, y, _rational_polygon(p, coordinate)) for p in polygons)),
        *(negate(_inside(x, y, _rational_polygon(p, coordinate), strict=True)) for p in holes),
        *(
            ((x - coordinate(hx)) ** 2 + (y - coordinate(hy)) ** 2).ge(coordinate(radius) ** 2)
            for hx, hy, radius in circles
        ),
    )


def _near_polygon(
    x: RealTerm, y: RealTerm, polygon: RationalPolygon, distance: Fraction
) -> Formula:
    """A nearest point is the witness itself, a vertex or an edge projection."""
    choices = [_inside(x, y, polygon)]
    for (ax, ay), (bx, by) in zip(polygon, (*polygon[1:], polygon[0]), strict=True):
        u, v = x - ax, y - ay
        choices.append((u**2 + v**2).le(distance**2))
        dx, dy = bx - ax, by - ay
        length2 = dx**2 + dy**2
        if length2:
            along = u * dx + v * dy
            choices.append(
                both(
                    along.ge(0),
                    along.le(length2),
                    ((u * dy - v * dx) ** 2).le(distance**2 * length2),
                )
            )
    return either(*choices)


@lru_cache(maxsize=4096)
def footprint_within_region_distance(
    base: BaseShape, pose: Pose, region: Region, inches: float
) -> bool:
    """Does any point of the closed setup region lie within the horizontal limit?

    The same witness must belong to a zone polygon and avoid every open
    cutout. Keep rims analytic, including holes crossing polygon boundaries.
    """
    if not region[0]:
        raise GeometryError("Zone clearance requires at least one polygon.")
    predicates = PlacementPredicates()
    x, y = predicates.scalar(), predicates.scalar()
    shape = binary_footprint(base, pose)
    if inches < 0:
        raise GeometryError("Zone clearance requires a nonnegative limit.")
    if shape.kind in ("ellipse", "trapezoid"):
        # Witness a footprint point first. It must reach an outer polygon
        # and cannot be strictly deeper than the limit in any circular hole.
        # These conditions suffice only when the zone has no cutouts.
        polygons, holes, circles = region
        limit = Fraction(inches)
        reachable = either(
            *(_near_polygon(x, y, _rational_polygon(poly, Fraction), limit) for poly in polygons)
        )
        rims = (
            ((x - Fraction(cx)) ** 2 + (y - Fraction(cy)) ** 2).ge((Fraction(r) - limit) ** 2)
            for cx, cy, r in circles
            if r > inches
        )
        possible = both(shape.member(x, y), reachable, *rims)
        if not decide(possible, tuple(predicates.names)):
            return False
        if not holes and not circles:
            return True
        # A limit disk missing every open cutout certifies the witness.
        # On partial intersections retain the joint zone-point proof below.
        clear = both(
            *(negate(_near_polygon(x, y, _rational_polygon(h, Fraction), limit)) for h in holes),
            *(
                ((x - Fraction(cx)) ** 2 + (y - Fraction(cy)) ** 2).ge((Fraction(r) + limit) ** 2)
                for cx, cy, r in circles
            ),
        )
        if decide(both(possible, clear), tuple(predicates.names)):
            return True
    inside = _region_membership(x, y, region, Fraction)
    near = predicates.point_near(x, y, shape, term(Fraction(inches)))
    return decide(both(inside, near), tuple(predicates.names))


def _irredundant_regions(regions: tuple[Region, ...]) -> tuple[Region, ...]:
    retained = list(dict.fromkeys(regions))
    if len(retained) == 1:
        return tuple(retained)
    x, y = variable("x"), variable("y")
    membership = {region: _region_membership(x, y, region) for region in retained}
    # Prefer removing cutout/decomposed representations. Containment is proved
    # over actual sets, including coverage by multiple remaining regions. Tuple
    # equality cannot recognize equivalent decompositions or scoped cutouts.
    for region in sorted(
        retained, key=lambda row: (len(row[1]) + len(row[2]), len(row[0])), reverse=True
    ):
        if len(retained) == 1:
            break
        others = either(*(membership[other] for other in retained if other != region))
        if not decide(both(membership[region], negate(others)), ("x", "y")):
            retained.remove(region)
    return tuple(retained)


@lru_cache(maxsize=512)
def base_fits_region(
    base: BaseShape,
    polygons: tuple[Polygon, ...],
    polygon_cutouts: tuple[Polygon, ...] = (),
    circle_cutouts: tuple[Circle, ...] = (),
) -> bool:
    return base_fits_regions(base, ((polygons, polygon_cutouts, circle_cutouts),))


def _ellipse_in_ring(
    ring: RationalPolygon,
    x: Fraction,
    y: Fraction,
    a: Fraction,
    b: Fraction,
    c: Fraction,
    s: Fraction,
) -> bool:
    """A simple ring encloses a disk iff it winds around its centre and misses its open interior."""
    # Invert the actual fixed setup transform. Decimal sine and cosine need
    # not satisfy c²+s²=1. Preserve tangency to any edge or vertex.
    try:
        _validate_rational_polygon(ring)
    except ValueError as exc:
        raise GeometryError("Ellipse containment requires a simple setup polygon.") from exc
    det = c * c + s * s
    points = tuple(
        ((c * (px - x) + s * (py - y)) / (det * a), (c * (py - y) - s * (px - x)) / (det * b))
        for px, py in ring
    )
    winding = 0
    for (u, v), (w, t) in zip(points, (*points[1:], points[0]), strict=True):
        if u * u + v * v < 1:
            return False
        dx, dy = w - u, t - v
        length2 = dx * dx + dy * dy
        area = u * t - v * w
        if 0 < -(u * dx + v * dy) < length2 and area * area < length2:
            return False
        if v <= 0 < t and area > 0:
            winding += 1
        elif t <= 0 < v and area < 0:
            winding -= 1
    return winding != 0


@lru_cache(maxsize=512)
def base_fits_regions(base: BaseShape, setup_regions: tuple[Region, ...]) -> bool:
    if not setup_regions or any(not region[0] for region in setup_regions):
        raise GeometryError("Setup fit requires nonempty polygon regions.")
    # Redundant nonlinear branches change nlqsat's result at tangency in the
    # pinned solver. Exact quantifier-free containment proofs remove them before
    # constructing the quantified fit formula; unresolved proofs still raise.
    setup_regions = _irredundant_regions(setup_regions)
    polygons, polygon_cutouts, circle_cutouts = setup_regions[0]
    if not polygons:
        raise GeometryError("Setup fit requires at least one polygon.")
    if isinstance(base, TrapezoidalBase):
        return _fit(base, (), setup_regions, setup_regions, None)
    if type(base) is CircularBase:
        a = b = Fraction(str(base.radius))
    elif isinstance(base, OvalBase | RectangularBase):
        a, b = Fraction(str(base.length)) / 2, Fraction(str(base.width)) / 2
    else:
        raise GeometryError("Unsupported analytic setup base.")
    regions = tuple(_rational_polygon(p) for p in polygons)
    holes = tuple(_rational_polygon(p) for p in polygon_cutouts)
    circles = tuple(tuple(Fraction(str(v)) for v in circle) for circle in circle_cutouts)
    x, y, c, s = (variable(n) for n in ("x", "y", "c", "s"))
    orientation = (c * c + s * s).eq(1)
    names: tuple[str, ...] = ("x", "y", "c", "s")
    if type(base) is CircularBase:
        c, s = term(1), term(0)
        orientation = c.eq(1)
        names = ("x", "y")
    # Convex regions have an exact finite support-function formulation. Circle
    # cutouts against circular bases also have a finite separating condition.
    parts = convex_polygon_parts(regions[0]) if len(regions) == 1 else ()

    if (
        len(setup_regions) == len(regions) == 1
        and not holes
        and not circles
        and len(parts) > 1
        and isinstance(base, CircularBase | OvalBase)
    ):
        # A single proved pose suffices to rule out the size exception.
        # Failure leaves the original all-poses solver authoritative.
        xs, ys = zip(*regions[0], strict=True)
        # A stepped zone can have its box centre beside an inward corner.
        # Test interior triangle centres against the original ring so seams
        # between adjacent cells never constrain the footprint.
        centers = [((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)]
        centers.extend(
            (
                sum((x for x, _ in cell), Fraction(0)) / len(cell),
                sum((y for _, y in cell), Fraction(0)) / len(cell),
            )
            for cell in parts
        )
        if any(
            _ellipse_in_ring(regions[0], cx, cy, a, b, Fraction(1), Fraction(0))
            for cx, cy in centers
        ):
            return True
    if (
        len(setup_regions) == 1
        and len(parts) == 1
        and not holes
        and (not circles or type(base) is CircularBase)
    ):
        constraints = [orientation]
        part = parts[0]
        for p, q in zip(part, (*part[1:], part[0]), strict=True):
            dx, dy = q[0] - p[0], q[1] - p[1]
            margin = term(dx) * (y - p[1]) - term(dy) * (x - p[0])
            u = (term(dx) * s - term(dy) * c) * a
            v = (term(dx) * c + term(dy) * s) * b
            if type(base) is RectangularBase:
                constraints.extend(margin.ge(u * i + v * j) for i in (-1, 1) for j in (-1, 1))
            else:
                constraints.extend((margin.ge(0), (margin * margin).ge(u * u + v * v)))
        constraints.extend(
            ((x - hx) ** 2 + (y - hy) ** 2).ge((a + radius) ** 2) for hx, hy, radius in circles
        )
        return decide(both(*constraints), names)
    u, v = variable("u"), variable("v")
    px, py = x + c * u - s * v, y + s * u + c * v
    in_base = (
        both(u.ge(-a), u.le(a), v.ge(-b), v.le(b))
        if type(base) is RectangularBase
        else ((u * b) ** 2 + (v * a) ** 2).le((a * b) ** 2)
    )
    in_region = either(*(_region_membership(px, py, region) for region in setup_regions))
    return decide(
        both(orientation, quantified("forall", ("u", "v"), implies(in_base, in_region))), names
    )


def _shape_containment(
    base: BaseShape,
    x: RealTerm,
    y: RealTerm,
    c: RealTerm,
    s: RealTerm,
    regions: tuple[Region, ...],
) -> Formula:
    if isinstance(base, TrapezoidalBase):
        shape = Footprint.moving(base, x, y, c, s)
        polygons, holes, circles = regions[0]
        if (
            len(regions) == 1
            and len(polygons) == 1
            and not holes
            and not circles
            and len(convex_polygon_parts(_rational_polygon(polygons[0]))) == 1
        ):
            return both(*(_region_membership(px, py, regions[0]) for px, py in shape.vertices()))
        u, v = variable("u"), variable("v")
        return quantified(
            "forall",
            ("u", "v"),
            implies(
                shape.member(u, v),
                either(*(_region_membership(u, v, region) for region in regions)),
            ),
        )
    if isinstance(base, CircularBase):
        a = b = Fraction(str(base.radius))
        c, s = term(1), term(0)
    elif isinstance(base, OvalBase | RectangularBase):
        a, b = Fraction(str(base.length)) / 2, Fraction(str(base.width)) / 2
    else:
        raise GeometryError("Unsupported whole-model setup shape.")
    polygons, holes, circles = regions[0]
    if isinstance(base, CircularBase) and len(regions) == 1:
        finite = circle_containment(x, y, a, polygons, holes, circles)
        if finite is not None:
            return finite
    parts = convex_polygon_parts(_rational_polygon(polygons[0])) if len(polygons) == 1 else ()
    if len(regions) == 1 and len(parts) == 1 and not holes and not circles:
        constraints: list[Formula] = []
        for p, q in zip(parts[0], (*parts[0][1:], parts[0][0]), strict=True):
            dx, dy = q[0] - p[0], q[1] - p[1]
            margin = term(dx) * (y - p[1]) - term(dy) * (x - p[0])
            u = (term(dx) * s - term(dy) * c) * a
            v = (term(dx) * c + term(dy) * s) * b
            if isinstance(base, RectangularBase):
                constraints.extend(margin.ge(u * i + v * j) for i in (-1, 1) for j in (-1, 1))
            else:
                constraints.extend((margin.ge(0), (margin * margin).ge(u * u + v * v)))
        return both(*constraints)
    u, v = variable("u"), variable("v")
    in_shape = (
        both(u.ge(-a), u.le(a), v.ge(-b), v.le(b))
        if isinstance(base, RectangularBase)
        else ((u * b) ** 2 + (v * a) ** 2).le((a * b) ** 2)
    )
    return quantified(
        "forall",
        ("u", "v"),
        implies(
            in_shape,
            either(
                *(
                    _region_membership(x + c * u - s * v, y + s * u + c * v, region)
                    for region in regions
                )
            ),
        ),
    )


def _part_containment(
    part: ModelBodyPart,
    x: RealTerm,
    y: RealTerm,
    c: RealTerm,
    s: RealTerm,
    regions: tuple[Region, ...],
) -> Formula:
    """Test the occupied projection, preserving local yaw and the empty tip corners."""
    frame = body_frame(part, x, y, c, s)
    section = part.section
    if section is None or section.radial_half_width is None:
        return _shape_containment(part.base, *frame, regions)
    if not isinstance(part.base, RectangularBase):
        raise GeometryError("Radial section requires rectangular limits.")
    a, b = Fraction(part.base.length) / 2, Fraction(part.base.width) / 2
    px, py, cosine, sine = frame
    plan = Footprint("rectangle", px, py, a, b, cosine, sine)
    polygons, holes, circles = regions[0]
    if len(regions) == len(polygons) == 1 and not holes and not circles:
        pieces = convex_polygon_parts(_rational_polygon(polygons[0]))
        if len(pieces) == 1:
            # The whole projection lies in each closed half-plane.
            body = VerticalBody(plan, term(0), term(1), section)
            constraints: list[Formula] = []
            for start, end in zip(pieces[0], (*pieces[0][1:], pieces[0][0]), strict=True):
                nx, ny = end[1] - start[1], start[0] - end[0]
                bound = start[0] * nx + start[1] * ny
                constraints.append(body.bounded(term(nx), term(ny), term(0), term(bound)))
            return both(*constraints)
    # Every intermediate slice is nested in this end. Test its actual
    # projected points against the union, including closed cutout boundaries.
    u, v = variable("u"), variable("v")
    widest = term(1 if section.expands else 0)
    member = section.member(u, v, widest, Fraction(0), Fraction(1), term(1), False)
    wx, wy = plan.world(u * a, v * b)
    return quantified(
        "forall",
        ("u", "v"),
        implies(member, either(*(_region_membership(wx, wy, r) for r in regions))),
    )


def _fixed_certificate(
    base: BaseShape,
    body: tuple[ModelBodyPart, ...],
    regions: tuple[Region, ...],
    x: RealTerm,
    y: RealTerm,
    c: RealTerm,
    s: RealTerm,
) -> bool | None:
    """Prove containment by enclosure, or disprove it with a real corner.

    The local rectangular frame encloses its oval. Its corners cannot by
    themselves reject a pose. Inconclusive poses retain the full proof.
    """
    frames = [Footprint.moving(base, x, y, c, s)]
    for part in body:
        plan = Footprint.moving_part(part, x, y, c, s)
        if part.section is not None and part.section.radial_half_width is not None:
            if not isinstance(part.base, RectangularBase):
                raise GeometryError("Expected a rectangular rib envelope.")
            plan = replace(plan, a=Fraction(part.base.length) / 2, b=Fraction(part.base.width) / 2)
        frames.append(plan)
    left, bottom, right, top = zip(*(frame.fixed_bounds() for frame in frames), strict=True)
    a, b = variable("a"), variable("b")
    inside = both(a.ge(min(left)), a.le(max(right)), b.ge(min(bottom)), b.le(max(top)))
    if decide(
        quantified(
            "forall",
            ("a", "b"),
            implies(inside, either(*(_region_membership(a, b, r) for r in regions))),
        )
    ):
        return True
    for i, frame in enumerate(frames):
        if frame.kind in ("rectangle", "trapezoid"):
            section = body[i - 1].section if i else None
            vertices = frame.vertices()
            if section is not None and section.radial_half_width is not None:
                # A corner of the enclosing rectangle beyond the curved tip
                # cannot disprove containment. Use a rational point inside it.
                square = (frame.a * 2) ** 2 - frame.b**2
                reach = Fraction(isqrt(square.numerator * square.denominator), square.denominator)
                vertices = tuple(
                    frame.world(term(dx), term(dy))
                    for dx in (-frame.a, reach - frame.a)
                    for dy in (-frame.b, frame.b)
                )
            for u, v in vertices:
                if not decide(either(*(_region_membership(u, v, r) for r in regions))):
                    return False
    return None


@lru_cache(maxsize=512)
def _fit(
    base: BaseShape,
    body: tuple[ModelBodyPart, ...],
    regions: tuple[Region, ...],
    base_regions: tuple[Region, ...],
    base_contact: tuple[float, float, float] | None,
) -> bool:
    if (
        not body
        and regions == base_regions
        and base_contact is None
        and not isinstance(base, TrapezoidalBase)
    ):
        return base_fits_regions(base, regions)
    regions = _irredundant_regions(regions)
    base_regions = _irredundant_regions(base_regions)
    if (
        base_contact is None
        and body
        and (
            isinstance(base, OvalBase)
            or any(part.yaw_degrees or isinstance(part.base, TrapezoidalBase) for part in body)
        )
    ):
        # A legal translated pose disproves the size exception. A missed
        # witness leaves all translations and rotations to the solver below.
        for polygons, _, _ in base_regions:
            for polygon in polygons:
                for cell in convex_polygon_parts(_rational_polygon(polygon)):
                    xs, ys = zip(*cell, strict=True)
                    cx, cy = (
                        term(sum(xs, Fraction(0)) / len(xs)),
                        term(sum(ys, Fraction(0)) / len(ys)),
                    )
                    if base_regions != regions and not decide(
                        _shape_containment(base, cx, cy, term(1), term(0), base_regions)
                    ):
                        continue
                    if _fixed_certificate(base, body, regions, cx, cy, term(1), term(0)):
                        return True
    x, y, c, s = (variable(name) for name in ("x", "y", "c", "s"))
    names: tuple[str, ...] = ("x", "y", "c", "s")
    orientation = (c * c + s * s).eq(1)
    if isinstance(base, CircularBase) and all(
        isinstance(part.base, CircularBase) and part.offset_x_inches == part.offset_y_inches == 0
        for part in body
    ):
        c, s = term(1), term(0)
        names = ("x", "y")
        orientation = c.eq(1)
    constraints = [orientation, _shape_containment(base, x, y, c, s, base_regions)]
    constraints.append(_shape_containment(base, x, y, c, s, regions))
    if base_contact is not None:
        nx, ny, bound = (Fraction(str(value)) for value in base_contact)
        if isinstance(base, CircularBase):
            constraints.append((term(bound) - x * nx - y * ny).eq(Fraction(str(base.radius))))
        elif isinstance(base, OvalBase | RectangularBase):
            margin = term(bound) - x * nx - y * ny
            u = (c * nx + s * ny) * (Fraction(str(base.length)) / 2)
            v = (-s * nx + c * ny) * (Fraction(str(base.width)) / 2)
            if isinstance(base, RectangularBase):
                supports = tuple(u * i + v * j for i in (-1, 1) for j in (-1, 1))
                constraints.extend(margin.ge(support) for support in supports)
                constraints.append(either(*(margin.eq(support) for support in supports)))
            else:
                constraints.extend((margin.ge(0), (margin * margin).eq(u * u + v * v)))
        else:
            raise GeometryError("Unsupported whole-model setup contact shape.")
    for part in body:
        constraints.append(_part_containment(part, x, y, c, s, regions))
    return decide(both(*constraints), names)


def model_fits_regions(
    model: Model,
    regions: tuple[Region, ...],
    *,
    base_regions: tuple[Region, ...] | None = None,
    base_contact: tuple[float, float, float] | None = None,
) -> bool:
    required_base_regions = regions if base_regions is None else base_regions
    if (
        not regions
        or not required_base_regions
        or any(not region[0] for region in (*regions, *required_base_regions))
    ):
        raise GeometryError("Whole-model setup fit requires nonempty regions.")
    return _fit(model.base, model.body_parts, regions, required_base_regions, base_contact)


def model_wholly_within_regions(model: Model, regions: tuple[Region, ...]) -> bool:
    """Check the actual pose with the same analytic containment predicates."""
    import math

    if not regions or any(not region[0] for region in regions):
        raise GeometryError("Whole-model setup containment requires nonempty regions.")
    x, y = term(Fraction(str(model.pose.position.x))), term(Fraction(str(model.pose.position.y)))
    degrees = model.pose.facing.degrees % 360
    cardinal = {0.0: (1, 0), 90.0: (0, 1), 180.0: (-1, 0), 270.0: (0, -1)}
    if degrees in cardinal:
        cosine, sine = cardinal[degrees]
        c, s = term(cosine), term(sine)
    else:
        angle = math.radians(degrees)
        c, s = term(Fraction(str(math.cos(angle)))), term(Fraction(str(math.sin(angle))))

    polygons, holes, circles = regions[0]
    if (
        len(regions) == len(polygons) == 1
        and not holes
        and not circles
        and not model.body_parts
        and isinstance(model.base, CircularBase | OvalBase)
    ):
        shape = Footprint.moving(model.base, x, y, c, s)
        cx, cy, cosine_value, sine_value = (
            shape.x.constant,
            shape.y.constant,
            shape.c.constant,
            shape.s.constant,
        )
        if cx is None or cy is None or cosine_value is None or sine_value is None:
            raise GeometryError("Setup containment requires a fixed pose.")
        return _ellipse_in_ring(
            _rational_polygon(polygons[0]), cx, cy, shape.a, shape.b, cosine_value, sine_value
        )
    if any(part.yaw_degrees or isinstance(part.base, TrapezoidalBase) for part in model.body_parts):
        result = _fixed_certificate(model.base, model.body_parts, regions, x, y, c, s)
        if result is not None:
            return result
    constraints = [_shape_containment(model.base, x, y, c, s, regions)]
    for part in model.body_parts:
        constraints.append(_part_containment(part, x, y, c, s, regions))
    return decide(both(*constraints), ())
