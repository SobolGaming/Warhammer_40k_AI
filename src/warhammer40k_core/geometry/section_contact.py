"""Contact between convex linear-height bodies, including opposite tapers."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction

from warhammer40k_core.geometry.linear_section import LinearSection
from warhammer40k_core.geometry.physical_predicates import OVERLAP_TOLERANCE, nonoverlapping
from warhammer40k_core.geometry.placement_predicates import Footprint, PlacementPredicates, rational
from warhammer40k_core.geometry.pose import GeometryError
from warhammer40k_core.geometry.visibility_algebra import (
    Formula,
    RealTerm,
    both,
    decide,
    either,
    term,
)
from warhammer40k_core.geometry.volume import Model


@dataclass(frozen=True, slots=True)
class VerticalBody:
    plan: Footprint
    bottom: RealTerm
    top: RealTerm
    section: LinearSection | None = None

    @classmethod
    def fixed(cls, model: Model) -> VerticalBody:
        plan = Footprint.fixed(model.base, model.pose)
        profile = model.volume.section
        if profile is not None and profile.radial_half_width is not None:
            # Use the very same rational origin, plan and interval as the
            # visibility solid. Avoid rounding a sum of two floats at its top.
            from warhammer40k_core.geometry.base import RectangularBase

            if not isinstance(model.base, RectangularBase):
                raise GeometryError("Expected rectangular limits for the radial body.")
            origin = model.pose.position
            z = Fraction(origin.z)
            plan = replace(
                plan,
                x=term(Fraction(origin.x)),
                y=term(Fraction(origin.y)),
                a=Fraction(model.base.length) / 2,
                b=Fraction(model.base.width) / 2,
            )
            return cls(plan, term(z), term(z + Fraction(model.volume.height)), profile)
        return cls.at(model, plan)

    @classmethod
    def at(cls, model: Model, shape: Footprint) -> VerticalBody:
        low, high = model.volume.vertical_interval(model.pose)
        return cls(shape, term(rational(low)), term(rational(high)), model.volume.section)

    @property
    def radial(self) -> bool:
        return self.section is not None and self.section.radial_half_width is not None

    def at_ratio(self, t: Fraction) -> Footprint:
        p = self.plan
        if self.section is None:
            return p
        if self.radial:
            raise GeometryError("An inset face requires an algebraic support bound.")
        sx, sy = self.section.ratios(t)
        a = p.a * sx
        b = p.b * sy
        if p.kind == "circle":
            return replace(p, a=a, b=b)
        if p.kind != "rectangle":
            raise GeometryError("Unsupported linear-section plan.")
        return replace(p, a=a, b=b, x=p.x + p.c * (a - p.a), y=p.y + p.s * (a - p.a))

    def widest(self, other: VerticalBody, pad: Fraction) -> Footprint:
        if self.section is None:
            return self.plan
        low, high = self.bottom.constant, self.top.constant
        lo, hi = other.bottom.constant, other.top.constant
        if low is None or high is None or lo is None or hi is None or high <= low:
            raise GeometryError("Clipping requires fixed contact elevations.")
        z = min(high, hi + pad) if self.section.expands else max(low, lo - pad)
        return self.at_ratio((z - low) / (high - low))

    def radial_slice(
        self, ctx: PlacementPredicates, other: VerticalBody
    ) -> tuple[Formula, RealTerm, Fraction]:
        if self.section is None:
            raise GeometryError("Missing rib interval.")
        low, high = self.bottom.constant, self.top.constant
        lo, hi = other.bottom.constant, other.top.constant
        if low is None or high is None or lo is None or hi is None or high <= low:
            raise GeometryError("Fixed contact requires fixed elevations.")
        z = min(high, hi) if self.section.expands else max(low, lo)
        r, h = self.section.ratios((z - low) / (high - low))
        p = self.plan
        half = h * p.b
        tip = ctx.scalar()
        interval = both(tip.ge(0), (tip * tip).eq((r * 2 * p.a) ** 2 - half**2))
        return interval, tip - p.a, half

    def box_vertices(
        self, ctx: PlacementPredicates, other: VerticalBody
    ) -> tuple[Formula, tuple[tuple[RealTerm, RealTerm], ...]]:
        if not self.radial:
            return both(), self.widest(other, Fraction(0)).vertices()
        interval, end, half = self.radial_slice(ctx, other)
        p = self.plan
        return interval, tuple(
            p.world(x, term(y)) for x in (term(-p.a), end) for y in (-half, half)
        )

    def bounded(self, nx: RealTerm, ny: RealTerm, nz: RealTerm, offset: RealTerm) -> Formula:
        if self.section is not None and self.section.radial_half_width is not None:
            return _radial_bound(self.plan, self.section, self.bottom, self.top, nx, ny, nz, offset)
        return both(
            *(
                p.support_at_most(nx, ny, offset - p.x * nx - p.y * ny - z * nz)
                for p, z in (
                    (self.at_ratio(Fraction(0)), self.bottom),
                    (self.at_ratio(Fraction(1)), self.top),
                )
            )
        )


def _radial_bound(
    p: Footprint,
    section: LinearSection,
    low: RealTerm,
    high: RealTerm,
    nx: RealTerm,
    ny: RealTerm,
    nz: RealTerm,
    offset: RealTerm,
) -> Formula:
    """Bound a face x=sqrt(R(t)^2-h(t)^2) at every height.

    After accounting for the heel, both side limits are linear in t.
    For a forward normal they must also dominate the face. Squaring with
    nonnegative limits gives A(1-t)^2 + 2Bt(1-t) + Ct^2. This is nonnegative
    throughout [0,1] iff A,C >= 0 and B >= 0 or B^2 <= AC when B < 0.
    """
    forward = p.c * nx + p.s * ny
    across = p.c * ny - p.s * nx
    heel = offset - p.x * nx - p.y * ny + forward * p.a
    r0, h0 = section.ratios(Fraction(0))
    r1, h1 = section.ratios(Fraction(1))
    r0 *= 2 * p.a
    r1 *= 2 * p.a
    h0 *= p.b
    h1 *= p.b

    def side(sign: int) -> Formula:
        left = heel - nz * low - across * (sign * h0)
        right = heel - nz * high - across * (sign * h1)
        a = left**2 - forward**2 * (r0 * r0 - h0 * h0)
        b = left * right - forward**2 * (r0 * r1 - h0 * h1)
        c = right**2 - forward**2 * (r1 * r1 - h1 * h1)
        return both(
            left.ge(0),
            right.ge(0),
            either(forward.le(0), both(a.ge(0), c.ge(0), either(b.ge(0), (b * b).le(a * c)))),
        )

    return both(side(-1), side(1))


def _clipped_boxes(ctx: PlacementPredicates, a: VerticalBody, b: VerticalBody) -> Formula:
    """SAT on the shared widest plane, with an exact positive root for each rib."""
    a_bounds, left = a.box_vertices(ctx, b)
    b_bounds, right = b.box_vertices(ctx, a)

    def plane(nx: RealTerm, ny: RealTerm) -> Formula:
        epsilon2 = (nx * nx + ny * ny) * OVERLAP_TOLERANCE**2
        gaps = tuple((x - u) * nx + (y - v) * ny for x, y in left for u, v in right)
        return either(
            *(
                both(*(either((gap * sign).le(0), (gap * gap).le(epsilon2)) for gap in gaps))
                for sign in (-1, 1)
            )
        )

    return both(
        a_bounds,
        b_bounds,
        either(*(plane(x, y) for p in (a.plan, b.plan) for x, y in [(p.c, p.s), (-p.s, p.c)])),
    )


def _clipped_disk(ctx: PlacementPredicates, box: VerticalBody, disk: VerticalBody) -> Formula:
    """Exact squared distance from the disk centre to the clipped rib."""
    constraint, end, half = box.radial_slice(ctx, disk)
    p = box.plan
    target = disk.widest(box, Fraction(0))
    u, v = p.local(target.x, target.y)
    axial = (-u - p.a, u - end)
    across = (-v - half, v - half)
    radius = target.a - OVERLAP_TOLERANCE

    def above(x: RealTerm) -> Formula:
        if radius <= 0:
            return either(x.ge(0), ((x * x) * p.determinant).le(radius**2))
        return both(x.ge(0), ((x * x) * p.determinant).ge(radius**2))

    sides = either(*(above(delta) for delta in (*axial, *across)))
    if radius <= 0:
        return both(constraint, sides)
    corners = either(
        *(
            both(x.ge(0), y.ge(0), ((x * x + y * y) * p.determinant).ge(radius**2))
            for x in axial
            for y in across
        )
    )
    return both(constraint, either(sides, corners))


def _clipped_convex(ctx: PlacementPredicates, box: VerticalBody, other: VerticalBody) -> Formula:
    """Separate the clipped rib and a fixed oval or trapezoid in their common plane.

    The rational circle parametrization covers every oriented unit normal
    except (-1,0), checked explicitly. All terms share a positive denominator.
    """
    constraint, corners = box.box_vertices(ctx, other)
    p = other.widest(box, Fraction(0))

    def separates(nx: RealTerm, ny: RealTerm, scale: RealTerm) -> Formula:
        return both(
            *(
                p.support_at_most(
                    -nx, -ny, (p.x - x) * nx + (p.y - y) * ny + scale * OVERLAP_TOLERANCE
                )
                for x, y in corners
            )
        )

    t = ctx.scalar()
    return both(
        constraint,
        either(separates(term(-1), term(0), term(1)), separates(term(1) - t * t, t * 2, t * t + 1)),
    )


def section_separated(
    ctx: PlacementPredicates, a: VerticalBody, b: VerticalBody, *, distance: Fraction | None = None
) -> Formula:
    """Use continuous support over the whole volume, including curved rib faces.

    For collision normalize only XY to preserve the existing horizontal
    contact tolerance even on steep faces. The caller first checks Z overlap.
    For distance normalize the 3D normal and preserve inclusive tangency.
    """
    # Constant elevations and nested plans have a common widest section
    # whenever both tapers grow in the same direction or one is flat.
    if (
        distance is None
        and all(t.constant is not None for t in (a.bottom, a.top, b.bottom, b.top))
        and (a.section is None or b.section is None or a.section.expands == b.section.expands)
    ):
        if not (a.radial or b.radial):
            return nonoverlapping(ctx, a.widest(b, Fraction(0)), b.widest(a, Fraction(0)))
        if a.plan.kind == b.plan.kind == "rectangle":
            return _clipped_boxes(ctx, a, b)
        if a.plan.kind == "circle":
            return _clipped_disk(ctx, b, a)
        if b.plan.kind == "circle":
            return _clipped_disk(ctx, a, b)
        if a.radial:
            return _clipped_convex(ctx, a, b)
        return _clipped_convex(ctx, b, a)
    x, y, z, c, d = (ctx.scalar() for _ in range(5))
    if distance is None:
        unit = (x * x + y * y).eq(1)
        gap = (c + d).le(OVERLAP_TOLERANCE)
    else:
        unit = (x * x + y * y + z * z).eq(1)
        gap = (c + d).lt(-distance)
    return both(unit, gap, a.bounded(x, y, z, c), b.bounded(-x, -y, -z, d))


def _attained_near(first: Model, second: Model, limit: Fraction) -> bool:
    """Closed distance needs an attainable point on each solid."""
    from warhammer40k_core.geometry.visibility_algebra import variable
    from warhammer40k_core.geometry.visibility_shapes import model_visibility_prism

    x, y, z = (variable(n) for n in ("x", "y", "z"))
    u, v, w = (variable(n) for n in ("u", "v", "w"))

    def member(actor: Model, a: RealTerm, b: RealTerm, height: RealTerm) -> Formula:
        if actor.volume.section is not None:
            return model_visibility_prism(actor).section_member((a, b, height), term(1))
        flat = VerticalBody.fixed(actor)
        return both(flat.plan.member(a, b), height.ge(flat.bottom), height.le(flat.top))

    if limit == 0:
        return decide(both(member(first, x, y, z), member(second, x, y, z)), ("x", "y", "z"))
    return decide(
        both(
            member(first, x, y, z),
            member(second, u, v, w),
            ((x - u) ** 2 + (y - v) ** 2 + (z - w) ** 2).le(limit**2),
        ),
        ("x", "y", "z", "u", "v", "w"),
    )


def section_contact(a: Model, b: Model, *, distance: float | None = None) -> bool:
    if distance is not None and (
        type(distance) not in (int, float) or not math.isfinite(distance) or distance < 0
    ):
        raise GeometryError("Contact distance must be finite and nonnegative.")
    first, second = VerticalBody.fixed(a), VerticalBody.fixed(b)
    # Strict gaps between fixed full-height envelopes also separate every
    # narrower slice. Keep all potential tangencies on the exact path.
    if distance is None:
        x0, y0, x1, y1 = first.plan.fixed_bounds()
        u0, v0, u1, v1 = second.plan.fixed_bounds()
        if x1 < u0 or u1 < x0 or y1 < v0 or v1 < y0:
            return False
    if distance is not None and (first.radial or second.radial):
        return _attained_near(a, b, rational(distance))
    if distance is not None:
        # A close pair must project inside both distance-expanded height
        # intervals. A common-Z witness supplies the converse when available.
        padding = rational(distance)
        for pad, answer in ((padding, False), (Fraction(0), True)):
            if answer and (
                a.volume.vertical_gap_to(a.pose, b.volume, b.pose) > 0
                or (
                    first.section is not None
                    and second.section is not None
                    and first.section.expands != second.section.expands
                )
            ):
                break
            ctx = PlacementPredicates(prefix="plan")
            near = ctx.near(first.widest(second, pad), second.widest(first, pad), term(padding))
            if decide(near, tuple(ctx.names)) == answer:
                return answer
    ctx = PlacementPredicates(prefix="section")
    condition = section_separated(
        ctx, first, second, distance=None if distance is None else rational(distance)
    )
    return not decide(condition, tuple(ctx.names))


def endpoint_parts(
    source: Model, x: RealTerm, y: RealTerm, c: RealTerm, s: RealTerm, z: float
) -> tuple[tuple[Footprint, float, float, LinearSection | None], ...]:
    """Preserve the vertical section for physical clearance at an endpoint."""
    return (
        (
            Footprint.moving(source.base, x, y, c, s),
            z,
            z + source.volume.height,
            source.volume.section,
        ),
        *(
            (
                Footprint.moving_part(part, x, y, c, s),
                z + part.bottom_inches,
                z + part.bottom_inches + part.height_inches,
                part.section,
            )
            for part in source.body_parts
        ),
    )


def endpoint_section_clear(
    predicates: PlacementPredicates,
    shape: Footprint,
    bottom: float,
    top: float,
    section: LinearSection | None,
    other: Model,
) -> Formula:
    moving = VerticalBody(shape, term(rational(bottom)), term(rational(top)), section)
    return section_separated(predicates, moving, VerticalBody.fixed(other))
