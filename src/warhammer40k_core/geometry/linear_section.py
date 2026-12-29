"""Nested affine sections of a vertical solid, parameterized by its widest plan."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Self, TypedDict

from warhammer40k_core.geometry.base import BaseShape, CircularBase, RectangularBase
from warhammer40k_core.geometry.pose import GeometryError
from warhammer40k_core.geometry.visibility_algebra import Formula, RealTerm, both


class _Ratios(TypedDict):
    length_ratio: list[int]
    width_ratio: list[int]
    expands: bool


class LinearSectionPayload(_Ratios, total=False):
    radial_half_width: list[int]


def _section_object(raw: object) -> bool:
    return type(raw) is dict


def _ratio(values: list[int]) -> Fraction:
    if (
        type(values) is not list
        or len(values) != 2
        or any(type(v) is not int or v <= 0 for v in values)
    ):
        raise GeometryError("Section ratios require a positive numerator and denominator.")
    q = Fraction(values[0], values[1])
    if [q.numerator, q.denominator] != values:
        raise GeometryError("Section ratios must be reduced.")
    return q


@dataclass(frozen=True, slots=True)
class LinearSection:
    """A concentric circular frustum or a rib fixed to its local -X edge."""

    length_ratio: Fraction
    width_ratio: Fraction
    expands: bool

    radial_half_width: Fraction | None = None

    def __post_init__(self) -> None:
        if (
            type(self.expands) is not bool
            or any(
                type(r) is not Fraction or not 0 < r <= 1
                for r in (self.length_ratio, self.width_ratio)
            )
            or self.length_ratio == self.width_ratio == 1
        ):
            raise GeometryError("Linear section requires nested, distinct end sections.")

        k = self.radial_half_width
        if k is not None and (
            type(k) is not Fraction
            or not 0 < k < 1
            or self.length_ratio <= k * self.width_ratio
            # The radius and width decrease together. Require the actual
            # axial reach to decrease as well, starting at the wide end.
            or 1 - self.length_ratio < k * k * (1 - self.width_ratio)
        ):
            raise GeometryError("Invalid outer radius for a flat-ended rib.")

    def validate_plan(self, base: BaseShape) -> None:
        if self.radial_half_width is not None:
            if not isinstance(base, RectangularBase) or self.radial_half_width != Fraction(
                base.width
            ) / (2 * Fraction(base.length)):
                raise GeometryError("Rib aspect differs from its bounding plan.")
            return
        if isinstance(base, CircularBase) and self.length_ratio == self.width_ratio:
            return
        if not isinstance(base, RectangularBase):
            raise GeometryError("Sections require a round cone or a rectangular rib.")

    def to_payload(self) -> LinearSectionPayload:
        a, b = self.length_ratio, self.width_ratio
        payload: LinearSectionPayload = {
            "length_ratio": [a.numerator, a.denominator],
            "width_ratio": [b.numerator, b.denominator],
            "expands": self.expands,
        }

        k = self.radial_half_width
        if k is not None:
            payload["radial_half_width"] = [k.numerator, k.denominator]
        return payload

    @classmethod
    def from_payload(cls, raw: LinearSectionPayload) -> Self:
        expected = {"length_ratio", "width_ratio", "expands"}
        if not _section_object(raw) or set(raw) not in (expected, expected | {"radial_half_width"}):
            raise GeometryError("Invalid section schema.")
        return cls(
            _ratio(raw["length_ratio"]),
            _ratio(raw["width_ratio"]),
            raw["expands"],
            _ratio(raw["radial_half_width"]) if "radial_half_width" in raw else None,
        )

    def ratios(self, height: Fraction) -> tuple[Fraction, Fraction]:
        t = 1 - height if self.expands else height
        if not 0 <= t <= 1:
            raise GeometryError("Cross section must lie inside its vertical interval.")
        return 1 - t * (1 - self.length_ratio), 1 - t * (1 - self.width_ratio)

    def member(
        self,
        u: RealTerm,
        v: RealTerm,
        z: RealTerm,
        low: Fraction,
        high: Fraction,
        scale: RealTerm,
        curved: bool,
    ) -> Formula:
        """Closed half-space and cone inequalities in scaled local coordinates."""
        t = ((scale * high - z) if self.expands else (z - scale * low)) * (1 / (high - low))
        a = scale - t * (1 - self.length_ratio)
        b = scale - t * (1 - self.width_ratio)
        k = self.radial_half_width
        if k is not None:
            if curved:
                raise GeometryError("Flat-ended radial sections require rectangular bounds.")
            # The rib starts at the centre. Its solid extension through the
            # core is contained in the union. The two tip corners, not the
            # face midpoint, trace the linearly interpolated outer radius.
            return both(
                t.ge(0),
                t.le(scale),
                u.ge(-scale),
                v.ge(-b),
                v.le(b),
                ((u + scale) ** 2 + (b * (2 * k)) ** 2).le((a * 2) ** 2),
            )
        xy = (
            (u * u + v * v).le(a * a)
            if curved
            else both(u.ge(-scale), u.le(a * 2 - scale), v.ge(-b), v.le(b))
        )
        return both(xy, t.ge(0), t.le(scale))
