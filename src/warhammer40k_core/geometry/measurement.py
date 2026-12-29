from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.geometry.base import (
    BaseShape,
    BaseShapePayload,
    CircularBase,
    OvalBase,
    RectangularBase,
    TrapezoidalBase,
    base_distance,
    base_shape_from_payload,
    bases_overlap,
    validate_base_shape,
)
from warhammer40k_core.geometry.placement_predicates import Footprint
from warhammer40k_core.geometry.pose import (
    GeometryError,
    Pose,
    PosePayload,
    contact_planes_coincide,
    validate_finite_number,
    validate_pose,
)
from warhammer40k_core.geometry.visibility_algebra import (
    Formula,
    RealTerm,
    both,
    decide,
    either,
    implies,
    quantified,
    term,
    variable,
)
from warhammer40k_core.geometry.visibility_shapes import rational_rotation
from warhammer40k_core.geometry.volume import Model, ModelPayload

MILLIMETERS_PER_INCH = 25.4
OBJECTIVE_MARKER_DIAMETER_INCHES = 40.0 / MILLIMETERS_PER_INCH
OBJECTIVE_CONTROL_HORIZONTAL_INCHES = 3.0
OBJECTIVE_CONTROL_VERTICAL_INCHES = 5.0


class DistanceComparison(StrEnum):
    WITHIN = "within"
    MORE_THAN = "more_than"
    AT_LEAST = "at_least"
    AT_MOST = "at_most"
    EXACTLY = "exactly"


class DistanceMeasurementContextPayload(TypedDict):
    source_id: str
    source_pose: PosePayload
    source_base: BaseShapePayload | None
    source_contact_radius_inches: float | None
    source_height_inches: float
    source_subjects: NotRequired[list[ModelPayload]]
    target_id: str
    target_pose: PosePayload
    target_base: BaseShapePayload | None
    target_contact_radius_inches: float | None
    target_height_inches: float
    target_subjects: NotRequired[list[ModelPayload]]


class DistancePredicatePayload(TypedDict):
    predicate_type: str
    comparison: str | None
    distance_inches: float


@dataclass(frozen=True, slots=True)
class DistanceMeasurementContext:
    source_id: str
    source_pose: Pose
    source_base: BaseShape | None
    source_contact_radius_inches: float | None
    source_height_inches: float
    target_id: str
    target_pose: Pose
    target_base: BaseShape | None
    target_contact_radius_inches: float | None
    target_height_inches: float
    source_subjects: tuple[Model, ...] = ()
    target_subjects: tuple[Model, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(self, "source_pose", validate_pose("source_pose", self.source_pose))
        object.__setattr__(
            self,
            "source_base",
            _validate_optional_base_shape("source_base", self.source_base),
        )
        object.__setattr__(
            self,
            "source_contact_radius_inches",
            _validate_contact_radius(
                "source_contact_radius_inches",
                self.source_base,
                self.source_contact_radius_inches,
            ),
        )
        object.__setattr__(
            self,
            "source_height_inches",
            _validate_non_negative_inches("source_height_inches", self.source_height_inches),
        )
        object.__setattr__(self, "target_id", _validate_identifier("target_id", self.target_id))
        object.__setattr__(self, "target_pose", validate_pose("target_pose", self.target_pose))
        object.__setattr__(
            self,
            "target_base",
            _validate_optional_base_shape("target_base", self.target_base),
        )
        object.__setattr__(
            self,
            "target_contact_radius_inches",
            _validate_contact_radius(
                "target_contact_radius_inches",
                self.target_base,
                self.target_contact_radius_inches,
            ),
        )
        object.__setattr__(
            self,
            "target_height_inches",
            _validate_non_negative_inches("target_height_inches", self.target_height_inches),
        )
        object.__setattr__(
            self,
            "source_subjects",
            _validate_measurement_subjects("source_subjects", self.source_subjects),
        )
        object.__setattr__(
            self,
            "target_subjects",
            _validate_measurement_subjects("target_subjects", self.target_subjects),
        )

    @classmethod
    def from_models(cls, source: Model, target: Model) -> Self:
        source_model = _validate_model("source", source)
        target_model = _validate_model("target", target)
        return cls(
            source_id=source_model.model_id,
            source_pose=source_model.pose,
            source_base=source_model.base,
            source_contact_radius_inches=None,
            source_height_inches=source_model.volume.height,
            target_id=target_model.model_id,
            target_pose=target_model.pose,
            target_base=target_model.base,
            target_contact_radius_inches=None,
            target_height_inches=target_model.volume.height,
            source_subjects=_measurement_subjects(source_model),
            target_subjects=_measurement_subjects(target_model),
        )

    @classmethod
    def from_baseless_source_to_model(
        cls,
        *,
        source_id: str,
        source_pose: Pose,
        source_contact_radius_inches: float,
        source_height_inches: float,
        target: Model,
    ) -> Self:
        target_model = _validate_model("target", target)
        return cls(
            source_id=source_id,
            source_pose=source_pose,
            source_base=None,
            source_contact_radius_inches=source_contact_radius_inches,
            source_height_inches=source_height_inches,
            target_id=target_model.model_id,
            target_pose=target_model.pose,
            target_base=target_model.base,
            target_contact_radius_inches=None,
            target_height_inches=target_model.volume.height,
            target_subjects=_measurement_subjects(target_model),
        )

    @classmethod
    def from_objective_marker_to_model(
        cls,
        *,
        marker_id: str,
        marker_pose: Pose,
        model: Model,
        marker_diameter_inches: float = OBJECTIVE_MARKER_DIAMETER_INCHES,
    ) -> Self:
        target_model = _validate_model("model", model)
        diameter = _validate_positive_inches("marker_diameter_inches", marker_diameter_inches)
        return cls(
            source_id=marker_id,
            source_pose=marker_pose,
            source_base=CircularBase(radius=diameter / 2.0),
            source_contact_radius_inches=None,
            source_height_inches=0.0,
            target_id=target_model.model_id,
            target_pose=target_model.pose,
            target_base=target_model.base,
            target_contact_radius_inches=None,
            target_height_inches=target_model.volume.height,
            target_subjects=_measurement_subjects(target_model),
        )

    def horizontal_distance_inches(self) -> float:
        if not self._measures_parts():
            return base_distance(
                self._source_footprint(),
                self.source_pose,
                self._target_footprint(),
                self.target_pose,
            )
        return min(pair[0] for pair in self._part_separations())

    def vertical_gap_inches(self) -> float:
        if not self._measures_parts():
            return _vertical_gap(
                self.source_pose.position.z,
                self.source_pose.position.z + self.source_height_inches,
                self.target_pose.position.z,
                self.target_pose.position.z + self.target_height_inches,
            )
        return min(pair[1] for pair in self._part_separations())

    def closest_distance_inches(self) -> float:
        if not self._measures_parts():
            return math.hypot(self.horizontal_distance_inches(), self.vertical_gap_inches())
        return min(
            math.hypot(horizontal, vertical) for horizontal, vertical in self._part_separations()
        )

    def within_axis_limits(self, horizontal_inches: float, vertical_inches: float) -> bool:
        horizontal_limit = _validate_non_negative_inches("horizontal_inches", horizontal_inches)
        vertical_limit = _validate_non_negative_inches("vertical_inches", vertical_inches)
        if not self._measures_parts():
            return (
                self.horizontal_distance_inches() <= horizontal_limit
                and self.vertical_gap_inches() <= vertical_limit
            )
        return any(
            horizontal <= horizontal_limit and vertical <= vertical_limit
            for horizontal, vertical in self._part_separations()
        )

    def footprints_overlap(self) -> bool:
        if not self._measures_parts():
            return bases_overlap(
                self._source_footprint(),
                self.source_pose,
                self._target_footprint(),
                self.target_pose,
            )
        return any(
            bases_overlap(source_base, source_pose, target_base, target_pose)
            for (
                source_base,
                source_pose,
                _source_height,
                target_base,
                target_pose,
                _target_height,
            ) in self._part_footprints()
        )

    def contact_plane_footprints_overlap(self) -> bool:
        if not self._measures_parts():
            return self.footprints_overlap() and contact_planes_coincide(
                self.target_pose.position.z,
                self.source_pose.position.z,
            )
        return any(
            bases_overlap(source_base, source_pose, target_base, target_pose)
            and contact_planes_coincide(target_pose.position.z, source_pose.position.z)
            for (
                source_base,
                source_pose,
                _source_height,
                target_base,
                target_pose,
                _target_height,
            ) in self._part_footprints()
        )

    def target_wholly_within_distance(
        self,
        distance_inches: float,
        *,
        horizontal_only: bool = False,
    ) -> bool:
        distance = _validate_positive_inches("distance_inches", distance_inches)
        if not self.target_subjects:
            return self._support_base_wholly_within(distance, horizontal_only=horizontal_only)
        return all(
            _frame_prism_wholly_within(
                sources=self._source_measurements(),
                target=target,
                distance_inches=distance,
                horizontal_only=horizontal_only,
            )
            for target in self._target_measurements()
        )

    def _support_base_wholly_within(self, distance: float, *, horizontal_only: bool) -> bool:
        """Ordinary targets use the support base, even when the source is FRAME."""

        return _closest_gap_cover(
            sources=self._source_measurements(),
            target=self._target_measurements()[0],
            distance_inches=distance,
            horizontal_only=horizontal_only,
        )

    def _measures_parts(self) -> bool:
        return bool(self.source_subjects or self.target_subjects)

    def _source_measurements(self) -> tuple[_MeasurementPart, ...]:
        if self.source_subjects:
            return tuple(_part_from_model(subject) for subject in self.source_subjects)
        return (
            _MeasurementPart(
                self._source_footprint(),
                self.source_pose,
                self.source_pose.position.z,
                self.source_pose.position.z + self.source_height_inches,
            ),
        )

    def _target_measurements(self) -> tuple[_MeasurementPart, ...]:
        if self.target_subjects:
            return tuple(_part_from_model(subject) for subject in self.target_subjects)
        return (
            _MeasurementPart(
                self._target_footprint(),
                self.target_pose,
                self.target_pose.position.z,
                self.target_pose.position.z + self.target_height_inches,
            ),
        )

    def _part_separations(self) -> tuple[tuple[float, float], ...]:
        return tuple(
            (
                base_distance(source.base, source.pose, target.base, target.pose),
                _vertical_gap(source.bottom, source.top, target.bottom, target.top),
            )
            for source in self._source_measurements()
            for target in self._target_measurements()
        )

    def _part_footprints(
        self,
    ) -> tuple[tuple[BaseShape, Pose, float, BaseShape, Pose, float], ...]:
        return tuple(
            (
                source.base,
                source.pose,
                source.top - source.bottom,
                target.base,
                target.pose,
                target.top - target.bottom,
            )
            for source in self._source_measurements()
            for target in self._target_measurements()
        )

    def to_payload(self) -> DistanceMeasurementContextPayload:
        payload: DistanceMeasurementContextPayload = {
            "source_id": self.source_id,
            "source_pose": self.source_pose.to_payload(),
            "source_base": None if self.source_base is None else self.source_base.to_payload(),
            "source_contact_radius_inches": self.source_contact_radius_inches,
            "source_height_inches": self.source_height_inches,
            "target_id": self.target_id,
            "target_pose": self.target_pose.to_payload(),
            "target_base": None if self.target_base is None else self.target_base.to_payload(),
            "target_contact_radius_inches": self.target_contact_radius_inches,
            "target_height_inches": self.target_height_inches,
        }
        if self.source_subjects:
            payload["source_subjects"] = [subject.to_payload() for subject in self.source_subjects]
        if self.target_subjects:
            payload["target_subjects"] = [subject.to_payload() for subject in self.target_subjects]
        return payload

    @classmethod
    def from_payload(cls, payload: DistanceMeasurementContextPayload) -> Self:
        source_base_payload = payload["source_base"]
        target_base_payload = payload["target_base"]
        source_subjects = payload.get("source_subjects")
        target_subjects = payload.get("target_subjects")
        return cls(
            source_id=payload["source_id"],
            source_pose=Pose.from_payload(payload["source_pose"]),
            source_base=None
            if source_base_payload is None
            else base_shape_from_payload(source_base_payload),
            source_contact_radius_inches=payload["source_contact_radius_inches"],
            source_height_inches=payload["source_height_inches"],
            target_id=payload["target_id"],
            target_pose=Pose.from_payload(payload["target_pose"]),
            target_base=None
            if target_base_payload is None
            else base_shape_from_payload(target_base_payload),
            target_contact_radius_inches=payload["target_contact_radius_inches"],
            target_height_inches=payload["target_height_inches"],
            source_subjects=()
            if source_subjects is None
            else tuple(Model.from_payload(subject) for subject in source_subjects),
            target_subjects=()
            if target_subjects is None
            else tuple(Model.from_payload(subject) for subject in target_subjects),
        )

    def _source_footprint(self) -> BaseShape:
        return _contact_footprint(self.source_base, self.source_contact_radius_inches)

    def _target_footprint(self) -> BaseShape:
        return _contact_footprint(self.target_base, self.target_contact_radius_inches)


@dataclass(frozen=True, slots=True)
class WithinPredicate:
    distance_inches: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "distance_inches",
            _validate_positive_inches("WithinPredicate distance_inches", self.distance_inches),
        )

    def to_payload(self) -> DistancePredicatePayload:
        return {
            "predicate_type": "within",
            "comparison": None,
            "distance_inches": self.distance_inches,
        }

    @classmethod
    def from_payload(cls, payload: DistancePredicatePayload) -> Self:
        _validate_predicate_payload_type(payload, "within")
        if payload["comparison"] is not None:
            raise GeometryError("WithinPredicate payload comparison must be null.")
        return cls(distance_inches=payload["distance_inches"])


@dataclass(frozen=True, slots=True)
class WhollyWithinPredicate:
    distance_inches: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "distance_inches",
            _validate_positive_inches(
                "WhollyWithinPredicate distance_inches",
                self.distance_inches,
            ),
        )

    def to_payload(self) -> DistancePredicatePayload:
        return {
            "predicate_type": "wholly_within",
            "comparison": None,
            "distance_inches": self.distance_inches,
        }

    @classmethod
    def from_payload(cls, payload: DistancePredicatePayload) -> Self:
        _validate_predicate_payload_type(payload, "wholly_within")
        if payload["comparison"] is not None:
            raise GeometryError("WhollyWithinPredicate payload comparison must be null.")
        return cls(distance_inches=payload["distance_inches"])


@dataclass(frozen=True, slots=True)
class HorizontalDistancePredicate:
    distance_inches: float
    comparison: DistanceComparison = DistanceComparison.WITHIN

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "distance_inches",
            _validate_positive_inches(
                "HorizontalDistancePredicate distance_inches",
                self.distance_inches,
            ),
        )
        object.__setattr__(
            self,
            "comparison",
            distance_comparison_from_token(self.comparison),
        )

    def to_payload(self) -> DistancePredicatePayload:
        return {
            "predicate_type": "horizontal",
            "comparison": self.comparison.value,
            "distance_inches": self.distance_inches,
        }

    @classmethod
    def from_payload(cls, payload: DistancePredicatePayload) -> Self:
        _validate_predicate_payload_type(payload, "horizontal")
        comparison = payload["comparison"]
        if comparison is None:
            raise GeometryError("HorizontalDistancePredicate payload comparison is required.")
        return cls(
            distance_inches=payload["distance_inches"],
            comparison=distance_comparison_from_token(comparison),
        )


type DistancePredicate = WithinPredicate | WhollyWithinPredicate | HorizontalDistancePredicate


@dataclass(frozen=True, slots=True)
class DistancePredicateEvaluator:
    context: DistanceMeasurementContext

    def __post_init__(self) -> None:
        if type(self.context) is not DistanceMeasurementContext:
            raise GeometryError(
                "DistancePredicateEvaluator context must be a DistanceMeasurementContext."
            )

    def evaluate(self, predicate: DistancePredicate) -> bool:
        if type(predicate) is WithinPredicate:
            return self.context.closest_distance_inches() <= predicate.distance_inches
        if type(predicate) is WhollyWithinPredicate:
            return self.context.target_wholly_within_distance(predicate.distance_inches)
        if type(predicate) is HorizontalDistancePredicate:
            return _compare_distance(
                self.context.horizontal_distance_inches(),
                predicate.comparison,
                predicate.distance_inches,
            )
        raise GeometryError("Unsupported distance predicate.")

    def more_than(self, distance_inches: float) -> bool:
        distance = _validate_positive_inches("distance_inches", distance_inches)
        return self.context.closest_distance_inches() > distance


def distance_comparison_from_token(token: object) -> DistanceComparison:
    if type(token) is DistanceComparison:
        return token
    if type(token) is not str:
        raise GeometryError("DistanceComparison token must be a string.")
    try:
        return DistanceComparison(token)
    except ValueError as exc:
        raise GeometryError(f"Unsupported DistanceComparison token: {token}.") from exc


def distance_predicate_from_payload(payload: DistancePredicatePayload) -> DistancePredicate:
    predicate_type = payload["predicate_type"]
    if predicate_type == "within":
        return WithinPredicate.from_payload(payload)
    if predicate_type == "wholly_within":
        return WhollyWithinPredicate.from_payload(payload)
    if predicate_type == "horizontal":
        return HorizontalDistancePredicate.from_payload(payload)
    raise GeometryError(f"Unsupported distance predicate payload type: {predicate_type}.")


def objective_marker_controls_model(
    marker_pose: Pose,
    model: Model,
    *,
    marker_id: str = "objective-marker",
    horizontal_inches: float = OBJECTIVE_CONTROL_HORIZONTAL_INCHES,
    vertical_inches: float = OBJECTIVE_CONTROL_VERTICAL_INCHES,
    marker_diameter_inches: float = OBJECTIVE_MARKER_DIAMETER_INCHES,
) -> bool:
    context = DistanceMeasurementContext.from_objective_marker_to_model(
        marker_id=marker_id,
        marker_pose=marker_pose,
        model=model,
        marker_diameter_inches=marker_diameter_inches,
    )
    horizontal_limit = _validate_non_negative_inches("horizontal_inches", horizontal_inches)
    vertical_limit = _validate_non_negative_inches("vertical_inches", vertical_inches)
    return context.within_axis_limits(horizontal_limit, vertical_limit)


def objective_marker_endpoint_is_clear(
    marker_pose: Pose,
    model: Model,
    *,
    marker_id: str = "objective-marker",
    marker_diameter_inches: float = OBJECTIVE_MARKER_DIAMETER_INCHES,
) -> bool:
    context = DistanceMeasurementContext.from_objective_marker_to_model(
        marker_id=marker_id,
        marker_pose=marker_pose,
        model=model,
        marker_diameter_inches=marker_diameter_inches,
    )
    return not context.contact_plane_footprints_overlap()


def millimeters_to_inches(value_mm: object) -> float:
    millimeters = validate_finite_number("millimeters", value_mm)
    if millimeters <= 0.0:
        raise GeometryError("millimeters must be greater than 0.")
    return millimeters / MILLIMETERS_PER_INCH


_validate_identifier = IdentifierValidator(GeometryError)


def _validate_optional_base_shape(field_name: str, value: object | None) -> BaseShape | None:
    if value is None:
        return None
    return validate_base_shape(field_name, value)


def _validate_contact_radius(
    field_name: str,
    base: BaseShape | None,
    value: object | None,
) -> float | None:
    if base is not None:
        if value is not None:
            raise GeometryError(f"{field_name} must be null when a base is supplied.")
        return None
    if value is None:
        raise GeometryError(f"{field_name} is required for baseless measurement.")
    return _validate_positive_inches(field_name, value)


def _validate_positive_inches(field_name: str, value: object) -> float:
    inches = validate_finite_number(field_name, value)
    if inches <= 0.0:
        raise GeometryError(f"{field_name} must be greater than 0.")
    return inches


def _validate_non_negative_inches(field_name: str, value: object) -> float:
    inches = validate_finite_number(field_name, value)
    if inches < 0.0:
        raise GeometryError(f"{field_name} must not be negative.")
    return inches


@dataclass(frozen=True, slots=True)
class _MeasurementPart:
    base: BaseShape
    pose: Pose
    bottom: float
    top: float


def _circular_whole_distance(
    source: CircularBase,
    source_pose: Pose,
    target: CircularBase,
    target_pose: Pose,
    allowance: float,
) -> bool:
    """Inclusive disk containment using radii, independent of polygon tessellation.

    Poses formed by translated trigonometric offsets incur floating-point roundoff.
    Eight coordinate ULPs bound that arithmetic, capped at 32 length ULPs so
    large translated coordinates cannot turn a material exterior gap into a pass.
    """
    coordinates = (
        source_pose.position.x,
        source_pose.position.y,
        target_pose.position.x,
        target_pose.position.y,
    )
    center_distance = math.hypot(
        target_pose.position.x - source_pose.position.x,
        target_pose.position.y - source_pose.position.y,
    )
    outer_radius = center_distance + target.radius
    limit = source.radius + allowance
    roundoff = min(
        8 * max(math.ulp(value) for value in (*coordinates, outer_radius, limit)),
        32 * max(math.ulp(outer_radius), math.ulp(limit)),
    )
    return outer_radius <= limit + roundoff


def _measurement_subjects(model: Model) -> tuple[Model, ...]:
    """FRAME subjects include the main prism when no extra body part is recorded."""

    if not model.measures_every_part:
        return ()
    return model.rules_distance_subjects()


def _part_from_model(model: Model) -> _MeasurementPart:
    bottom = model.pose.position.z
    return _MeasurementPart(model.base, model.pose, bottom, bottom + model.volume.height)


def _closest_gap_cover(
    *,
    sources: tuple[_MeasurementPart, ...],
    target: _MeasurementPart,
    distance_inches: float,
    horizontal_only: bool,
) -> bool:
    """Cover an ordinary support base using each source part's closest vertical gap."""

    if (
        len(sources) == 1
        and type(sources[0].base) is CircularBase
        and type(target.base) is CircularBase
    ):
        source = sources[0]
        vertical = (
            0.0
            if horizontal_only
            else _vertical_gap(source.bottom, source.top, target.bottom, target.top)
        )
        if vertical > distance_inches:
            return False
        return _circular_whole_distance(
            cast(CircularBase, source.base),
            source.pose,
            target.base,
            target.pose,
            math.sqrt(distance_inches**2 - vertical**2),
        )

    return _sources_cover_footprint(
        sources, target, distance_inches, horizontal_only=horizontal_only, whole_prism=False
    )


def _frame_prism_wholly_within(
    *,
    sources: tuple[_MeasurementPart, ...],
    target: _MeasurementPart,
    distance_inches: float,
    horizontal_only: bool,
) -> bool:
    if (
        len(sources) == 1
        and type(sources[0].base) is CircularBase
        and type(target.base) is CircularBase
    ):
        source = sources[0]
        vertical = (
            0.0
            if horizontal_only
            else max(
                _vertical_distance_to_interval(height, source.bottom, source.top)
                for height in (target.bottom, target.top)
            )
        )
        if vertical > distance_inches:
            return False
        return _circular_whole_distance(
            cast(CircularBase, source.base),
            source.pose,
            target.base,
            target.pose,
            math.sqrt(distance_inches**2 - vertical**2),
        )
    return _sources_cover_footprint(
        sources, target, distance_inches, horizontal_only=horizontal_only, whole_prism=True
    )


def _disk_ellipse_certificate(
    source: Pose,
    a: Fraction,
    b: Fraction,
    center: Pose,
    radius: Fraction,
    budget: Fraction,
) -> tuple[bool, Fraction, Fraction]:
    """Prove disk coverage by one point or nominate a possible missed point.

    Bisect the nearest-point multiplier only to choose candidates. Precision
    cannot decide the result. Verify the interior contact and distance by
    rational inequalities, and let the caller verify any miss against every
    source before using the complete union test on inconclusive cases.
    """
    c, s = rational_rotation(source.facing.degrees)
    dx = Fraction(center.position.x) - Fraction(source.position.x)
    dy = Fraction(center.position.y) - Fraction(source.position.y)
    x, y = dx * c + dy * s, dy * c - dx * s
    norm = c * c + s * s
    # The point (a² nx, b² ny) is inside for any upper bracket value.
    lo, hi = Fraction(0), a * abs(x) + b * abs(y)
    for _ in range(32):
        t = (lo + hi) / 2
        if (a * x / (a * a + t)) ** 2 + (b * y / (b * b + t)) ** 2 <= 1:
            hi = t
        else:
            lo = t
    nx, ny = x / (a * a + hi), y / (b * b + hi)
    span = (a * nx) ** 2 + (b * ny) ** 2
    dist2 = ((x - a * a * nx) ** 2 + (y - b * b * ny) ** 2) / norm
    slack = budget - radius * radius - dist2
    # This single ellipse point covers the entire disk by the triangle inequality.
    covers = span <= 1 and slack >= 0 and slack**2 >= 4 * radius**2 * dist2
    # A rational upper bound on the normal length keeps the trial inside
    # the disk. The strict upper bound is positive even for a zero normal.
    length2 = norm * (nx * nx + ny * ny)
    den = length2.denominator
    scale = radius * den / (math.isqrt(length2.numerator * den) + 1)
    return (
        covers,
        Fraction(center.position.x) + scale * (c * nx - s * ny),
        Fraction(center.position.y) + scale * (s * nx + c * ny),
    )


def _covered_by_wedge(source: _MeasurementPart, target: _MeasurementPart, budget: Fraction) -> bool:
    """A single convex part covering the whole target certifies coverage by the union."""
    wedge = Footprint.fixed(source.base, source.pose)
    if isinstance(target.base, TrapezoidalBase):
        subject = Footprint.fixed(target.base, target.pose)
    else:
        # _footprint_contains uses dot products with the two rational
        # axes. Their inverse basis divides by the squared axis length.
        base, pose = target.base, target.pose
        x, y = _rational(pose.position.x), _rational(pose.position.y)
        if isinstance(base, CircularBase):
            radius = Fraction(base.radius)
            subject = Footprint("circle", x, y, radius, radius, term(1), term(0))
        elif isinstance(base, OvalBase | RectangularBase):
            c, s = rational_rotation(pose.facing.degrees)
            norm = c * c + s * s
            subject = Footprint(
                "ellipse" if isinstance(base, OvalBase) else "rectangle",
                x,
                y,
                Fraction(base.length) / (2 * norm),
                Fraction(base.width) / (2 * norm),
                term(c),
                term(s),
            )
        else:
            raise GeometryError("Unsupported target shape for whole-distance measurement.")
    # Scale the direction to an edge of the unit square. No normalization
    # or rounding is needed and the remaining polynomial is univariate.
    t = variable("t")
    for sign in (-1, 1):
        for nx, ny in ((term(sign), t), (t, term(sign))):
            allowance2 = (nx**2 + ny**2) * budget
            projections = [(x - subject.x) * nx + (y - subject.y) * ny for x, y in wedge.vertices()]
            if subject.kind in {"circle", "ellipse"}:
                a = (nx * subject.c + ny * subject.s) * subject.a
                b = (ny * subject.c - nx * subject.s) * subject.b
                far = both(*(_support_exceeds(a**2 + b**2, p, allowance2) for p in projections))
            else:
                far = either(
                    *(
                        both(
                            *(
                                both((h - p).gt(0), ((h - p) ** 2).gt(allowance2))
                                for p in projections
                            )
                        )
                        for x, y in subject.vertices()
                        for h in ((x - subject.x) * nx + (y - subject.y) * ny,)
                    )
                )
            if decide(both(t.ge(-1), t.le(1), far), ("t",)):
                return False
    return True


def _support_exceeds(square: RealTerm, offset: RealTerm, allowance: RealTerm) -> Formula:
    """sqrt(square) > offset + sqrt(allowance), without spurious squared roots."""
    d = square - offset**2 - allowance
    e = allowance - square - offset**2
    return either(
        both(offset.ge(0), d.gt(0), (d**2).gt(allowance * offset**2 * 4)),
        both(offset.lt(0), either(e.lt(0), (e**2).lt(square * offset**2 * 4))),
    )


def _outside_trapezoid(
    part: _MeasurementPart, x: RealTerm, y: RealTerm, allowance: RealTerm
) -> Formula:
    """A point beyond a convex footprint offset is beyond a face or a vertex.

    At a closest vertex, both incident edge projections lie outside their
    segments. Other exterior points project onto a face. Preserve the sign
    of the outward projection before comparing squared distances.
    """
    vertices = Footprint.fixed(part.base, part.pose).vertices()
    outside: list[Formula] = [allowance.lt(0)]
    for i, (ax, ay) in enumerate(vertices):
        bx, by = vertices[(i + 1) % len(vertices)]
        cx, cy = vertices[i - 1]
        u, v = x - ax, y - ay
        dx, dy = bx - ax, by - ay
        gap = u * dy - v * dx
        outside.append(both(gap.gt(0), (gap**2).gt((dx**2 + dy**2) * allowance)))
        outside.append(
            both(
                (u * dx + v * dy).le(0),
                (u * (cx - ax) + v * (cy - ay)).le(0),
                (u**2 + v**2).gt(allowance),
            )
        )
    return either(*outside)


def _sources_cover_footprint(
    sources: tuple[_MeasurementPart, ...],
    target: _MeasurementPart,
    distance: float,
    *,
    horizontal_only: bool,
    whole_prism: bool,
) -> bool:
    """Whole-footprint coverage by the union of the exact closed offsets.

    Ordinary targets use the closest gap for each source independently. A
    prism needs every height. If the same endpoint is worst for every part,
    its coverage is necessary and sufficient. Otherwise retain the continuous
    union proof (even two covered endpoints can hide a gap between them).
    """
    radius2 = Fraction(distance) ** 2
    bottom, top = Fraction(target.bottom), Fraction(target.top)
    zero = Fraction(0)
    budgets: list[tuple[_MeasurementPart, Fraction]] = []
    bottom_worse = top_worse = False
    for part in sources:
        lo, hi = Fraction(part.bottom), Fraction(part.top)
        gap = zero if horizontal_only else max(zero, lo - top, bottom - hi)
        if gap**2 > radius2:
            continue
        if whole_prism and not horizontal_only:
            lower = max(zero, lo - bottom, bottom - hi)
            upper = max(zero, lo - top, top - hi)
            bottom_worse |= lower > upper
            top_worse |= upper > lower
            if bottom_worse and top_worse:
                return not _prism_has_point_beyond_union(sources, target, distance)
            gap = max(lower, upper)
        if gap**2 <= radius2:
            budgets.append((part, radius2 - gap**2))
    if not budgets:
        return False
    # A change of witness coordinates keeps the parallel faces linear and axis-aligned.
    c, sine = rational_rotation(sources[0].pose.facing.degrees)
    u0, v0 = variable("x"), variable("y")
    x, y = u0 * c - v0 * sine, u0 * sine + v0 * c
    inside = _footprint_contains(target.base, target.pose, x, y)
    outside: list[Formula] = []
    names = ["x", "y"]
    outer: list[Formula] = []
    trials: list[Formula] = []
    strips: list[Formula] = []
    rectangles: list[tuple[Fraction, Formula]] = []
    for i, (part, world_budget) in enumerate(budgets):
        allowance = world_budget
        if part.pose.facing == sources[0].pose.facing:
            a0, b0 = _model_local(part.pose, term(0), term(0))
            u, v = u0 * (c * c + sine * sine) + a0, v0 * (c * c + sine * sine) + b0
        else:
            u, v = _model_local(part.pose, x, y)
        base = part.base
        if isinstance(base, TrapezoidalBase):
            if _covered_by_wedge(part, target, world_budget):
                return True
            beyond = _outside_trapezoid(part, x, y, term(world_budget))
            outside.append(beyond)
            outer.append(beyond)
            strips.append(beyond)
            continue
        if isinstance(base, OvalBase):
            # The ellipse membership test is in local coordinates. Its two
            # rational axes are orthogonal, but their squared norm can differ
            # from one. Express the world squared allowance in the same frame.
            axis_x, axis_y = rational_rotation(part.pose.facing.degrees)
            allowance *= axis_x**2 + axis_y**2
        # Exact rational bounds enclose the offset and inscribe side strips.
        factor = allowance.denominator
        n = allowance.numerator * factor
        root = math.isqrt(n)
        low = Fraction(root, factor)
        high = Fraction(root + int(root * root < n), factor)
        if isinstance(base, CircularBase):
            a = b = Fraction(base.radius)
            u, v = x - _rational(part.pose.position.x), y - _rational(part.pose.position.y)
        elif isinstance(base, RectangularBase | OvalBase):
            a, b = Fraction(base.length) / 2, Fraction(base.width) / 2
        else:
            raise GeometryError("Unsupported projected source footprint.")
        left = either(u.gt(a), (-u).gt(a))
        above = either(v.gt(b), (-v).gt(b))
        outer.append(either(u.gt(a + high), (-u).gt(a + high), v.gt(b + high), (-v).gt(b + high)))
        if isinstance(base, OvalBase) and isinstance(target.base, CircularBase):
            covers, trial_x, trial_y = _disk_ellipse_certificate(
                part.pose, a, b, target.pose, Fraction(target.base.radius), world_budget
            )
            if covers:
                return True
            trials.append(both(x.eq(trial_x), y.eq(trial_y)))
        if isinstance(base, RectangularBase):
            strips.append(
                either(
                    u.gt(a + low),
                    (-u).gt(a + low),
                    v.gt(b + low),
                    (-v).gt(b + low),
                    both(left, above),
                )
            )
            # A point is clear along an axis or beyond a rounded corner.
            dx = (u - _rational(base.length / 2), -u - _rational(base.length / 2))
            dy = (v - _rational(base.width / 2), -v - _rational(base.width / 2))
            outside.append(
                either(
                    *(both(t.gt(0), (t**2).gt(allowance)) for t in (*dx, *dy)),
                    *(both(a.gt(0), b.gt(0), (a**2 + b**2).gt(allowance)) for a in dx for b in dy),
                )
            )
            # The closest rectangle by center is only a sufficient single-part
            # candidate. Failure always continues to the union.
            dx0 = Fraction(part.pose.position.x) - Fraction(target.pose.position.x)
            dy0 = Fraction(part.pose.position.y) - Fraction(target.pose.position.y)
            rectangles.append((dx0**2 + dy0**2, outside[-1]))
        elif isinstance(base, CircularBase):
            # d > r + sqrt(allowance), retaining the sign before squaring.
            radius_sq = Fraction(base.radius) ** 2
            excess = u**2 + v**2 - radius_sq - allowance
            outside.append(both(excess.gt(0), (excess**2).gt(4 * radius_sq * allowance)))
        else:
            # Minimise squared distance to the filled ellipse subject to
            # X²/a²+Y²/b²<=1. For multiplier t>=0 its dual value is
            # t*u²/(a²+t) + t*v²/(b²+t) - t. Strict feasibility gives strong
            # duality. Clearing positive denominators keeps a strict miss.
            names.append(f"lambda{i}")
            t = variable(names[-1])
            aa = t + a * a
            bb = t + b * b
            outside.append(
                both(t.gt(0), (t * (u**2 * bb + v**2 * aa)).gt((t + allowance) * aa * bb))
            )
    # A point outside one part can still lie inside the union.
    for trial in trials:
        if decide(both(inside, trial, *outside), tuple(names)):
            return False
    if decide(both(inside, *outer), ("x", "y")):
        return False
    if strips and not decide(both(inside, *strips), ("x", "y")):
        return True
    if len(rectangles) > 1:
        _, nearest = min(rectangles, key=lambda item: item[0])
        if not decide(both(inside, nearest), ("x", "y")):
            return True
    return not decide(both(inside, *outside), tuple(names))


def _prism_has_point_beyond_union(
    sources: tuple[_MeasurementPart, ...],
    target: _MeasurementPart,
    distance_inches: float,
) -> bool:
    """True when some point of the target prism is outside every source offset."""

    x, y, z = variable("x"), variable("y"), variable("z")
    outside: list[Formula] = []
    names = ["x", "y", "z"]
    for index, source in enumerate(sources):
        formula, auxiliaries = _point_outside_prism(source, x, y, z, distance_inches, index)
        outside.append(formula)
        names.extend(auxiliaries)
    body = both(
        z.ge(_rational(target.bottom)),
        z.le(_rational(target.top)),
        _footprint_contains(target.base, target.pose, x, y),
        *outside,
    )
    return decide(quantified("exists", tuple(names), body))


def _point_outside_prism(
    part: _MeasurementPart,
    x: RealTerm,
    y: RealTerm,
    z: RealTerm,
    distance_inches: float,
    index: int,
) -> tuple[Formula, tuple[str, ...]]:
    if type(part.base) is CircularBase:
        return _outside_disk(part, x, y, z, distance_inches, index)
    if type(part.base) is RectangularBase:
        return _outside_rectangle(part, x, y, z, distance_inches, index)
    if type(part.base) is TrapezoidalBase:
        name = f"w{index}z"
        vertical, exact = _exact_vertical(z, part, name)
        allowance = _rational(distance_inches) ** 2 - vertical**2
        return both(exact, _outside_trapezoid(part, x, y, allowance)), (name,)
    return _outside_oval(part, x, y, z, distance_inches, index)


def _outside_disk(
    part: _MeasurementPart,
    point_x: RealTerm,
    point_y: RealTerm,
    point_z: RealTerm,
    distance_inches: float,
    index: int,
) -> tuple[Formula, tuple[str, ...]]:
    name = f"s{index}"
    radius = cast(CircularBase, part.base).radius
    radial = variable(name)
    squared = (point_x - _rational(part.pose.position.x)) ** 2 + (
        point_y - _rational(part.pose.position.y)
    ) ** 2
    limit = _rational(distance_inches) ** 2
    outward = (radial - _rational(radius)) ** 2
    above = (point_z - _rational(part.top)) ** 2
    below = (_rational(part.bottom) - point_z) ** 2
    return both(
        radial.ge(0),
        (radial**2).eq(squared),
        either(
            both(radial.le(_rational(radius)), point_z.gt(_rational(part.top)), above.gt(limit)),
            both(radial.le(_rational(radius)), point_z.lt(_rational(part.bottom)), below.gt(limit)),
            both(
                radial.ge(_rational(radius)),
                point_z.ge(_rational(part.bottom)),
                point_z.le(_rational(part.top)),
                outward.gt(limit),
            ),
            both(
                radial.ge(_rational(radius)),
                point_z.gt(_rational(part.top)),
                (outward + above).gt(limit),
            ),
            both(
                radial.ge(_rational(radius)),
                point_z.lt(_rational(part.bottom)),
                (outward + below).gt(limit),
            ),
        ),
    ), (name,)


def _outside_rectangle(
    part: _MeasurementPart,
    point_x: RealTerm,
    point_y: RealTerm,
    point_z: RealTerm,
    distance_inches: float,
    index: int,
) -> tuple[Formula, tuple[str, ...]]:
    base = cast(RectangularBase, part.base)
    local_x, local_y = _model_local(part.pose, point_x, point_y)
    outward_x, exact_x = _exact_outward(local_x, base.length / 2.0, f"u{index}")
    outward_y, exact_y = _exact_outward(local_y, base.width / 2.0, f"v{index}")
    vertical, exact_z = _exact_vertical(point_z, part, f"w{index}")
    limit = _rational(distance_inches) ** 2
    return both(
        exact_x,
        exact_y,
        exact_z,
        (outward_x**2 + outward_y**2 + vertical**2).gt(limit),
    ), (f"u{index}", f"v{index}", f"w{index}")


def _outside_oval(
    part: _MeasurementPart,
    point_x: RealTerm,
    point_y: RealTerm,
    point_z: RealTerm,
    distance_inches: float,
    index: int,
) -> tuple[Formula, tuple[str, ...]]:
    qx, qy = variable(f"e{index}x"), variable(f"e{index}y")
    member = _footprint_contains(part.base, part.pose, qx, qy)
    horizontal = (point_x - qx) ** 2 + (point_y - qy) ** 2
    limit = _rational(distance_inches) ** 2
    above = (point_z - _rational(part.top)) ** 2
    below = (_rational(part.bottom) - point_z) ** 2

    def beyond(vertical: RealTerm) -> Formula:
        return quantified(
            "forall",
            (f"e{index}x", f"e{index}y"),
            implies(member, (horizontal + vertical).gt(limit)),
        )

    return either(
        both(point_z.gt(_rational(part.top)), beyond(above)),
        both(point_z.lt(_rational(part.bottom)), beyond(below)),
        both(
            point_z.ge(_rational(part.bottom)),
            point_z.le(_rational(part.top)),
            beyond(term(0)),
        ),
    ), ()


def _exact_outward(offset: RealTerm, half: float, name: str) -> tuple[RealTerm, Formula]:
    excess = variable(name)
    limit = _rational(half)
    positive = offset - limit
    negative = -offset - limit
    exact = either(
        both(excess.eq(0), offset.le(limit), (-offset).le(limit)),
        both(excess.eq(positive), positive.ge(0), positive.ge(negative)),
        both(excess.eq(negative), negative.ge(0), negative.ge(positive)),
    )
    return excess, exact


def _exact_vertical(value: RealTerm, part: _MeasurementPart, name: str) -> tuple[RealTerm, Formula]:
    excess = variable(name)
    above = value - _rational(part.top)
    below = _rational(part.bottom) - value
    exact = either(
        both(excess.eq(0), value.ge(_rational(part.bottom)), value.le(_rational(part.top))),
        both(excess.eq(above), above.ge(0), above.ge(below)),
        both(excess.eq(below), below.ge(0), below.ge(above)),
    )
    return excess, exact


def _footprint_contains(
    base: BaseShape, pose: Pose, point_x: RealTerm, point_y: RealTerm
) -> Formula:
    if type(base) is CircularBase:
        dx = point_x - _rational(pose.position.x)
        dy = point_y - _rational(pose.position.y)
        return (dx**2 + dy**2).le(_rational(base.radius) ** 2)
    if type(base) is TrapezoidalBase:
        return Footprint.fixed(base, pose).member(point_x, point_y)
    local_x, local_y = _model_local(pose, point_x, point_y)
    if type(base) is RectangularBase:
        half_length = _rational(base.length / 2.0)
        half_width = _rational(base.width / 2.0)
        return both(
            local_x.le(half_length),
            (-local_x).le(half_length),
            local_y.le(half_width),
            (-local_y).le(half_width),
        )
    if type(base) is OvalBase:
        semi_major = _rational(base.length / 2.0)
        semi_minor = _rational(base.width / 2.0)
        return (semi_minor**2 * local_x**2 + semi_major**2 * local_y**2).le(
            semi_major**2 * semi_minor**2
        )
    raise GeometryError("Unsupported footprint for FRAME whole-distance containment.")


def _model_local(pose: Pose, point_x: RealTerm, point_y: RealTerm) -> tuple[RealTerm, RealTerm]:
    cosine, sine = rational_rotation(pose.facing.degrees)
    dx = point_x - _rational(pose.position.x)
    dy = point_y - _rational(pose.position.y)
    rotation_c, rotation_s = term(cosine), term(sine)
    return rotation_c * dx + rotation_s * dy, -rotation_s * dx + rotation_c * dy


def _rational(value: float) -> RealTerm:
    return term(Fraction(value))


def _vertical_distance_to_interval(height: float, bottom: float, top: float) -> float:
    if height < bottom:
        return bottom - height
    if height > top:
        return height - top
    return 0.0


def _validate_measurement_subjects(field_name: str, value: object) -> tuple[Model, ...]:
    if type(value) is not tuple:
        raise GeometryError(f"{field_name} must be a tuple.")
    subjects: list[Model] = []
    for subject in cast(tuple[object, ...], value):
        if type(subject) is not Model:
            raise GeometryError(f"{field_name} must contain Model values.")
        if subject.measures_every_part:
            raise GeometryError(f"{field_name} must contain individual measurement parts.")
        subjects.append(subject)
    return tuple(subjects)


def _validate_model(field_name: str, value: object) -> Model:
    if type(value) is not Model:
        raise GeometryError(f"{field_name} must be a Model.")
    return value


def _contact_footprint(base: BaseShape | None, contact_radius_inches: float | None) -> BaseShape:
    if base is not None:
        return base
    if contact_radius_inches is None:
        raise GeometryError("Baseless measurement requires a contact radius.")
    return CircularBase(radius=contact_radius_inches)


def _vertical_gap(
    first_bottom: float,
    first_top: float,
    second_bottom: float,
    second_top: float,
) -> float:
    if first_top < second_bottom:
        return second_bottom - first_top
    if second_top < first_bottom:
        return first_bottom - second_top
    return 0.0


def _compare_distance(
    actual_inches: float,
    comparison: DistanceComparison,
    expected_inches: float,
) -> bool:
    if comparison is DistanceComparison.WITHIN or comparison is DistanceComparison.AT_MOST:
        return actual_inches <= expected_inches
    if comparison is DistanceComparison.MORE_THAN:
        return actual_inches > expected_inches
    if comparison is DistanceComparison.AT_LEAST:
        return actual_inches >= expected_inches
    if comparison is DistanceComparison.EXACTLY:
        return math.isclose(actual_inches, expected_inches, rel_tol=0.0, abs_tol=1e-9)
    raise GeometryError("Unsupported distance comparison.")


def _validate_predicate_payload_type(
    payload: DistancePredicatePayload,
    expected_type: str,
) -> None:
    if payload["predicate_type"] != expected_type:
        raise GeometryError("Distance predicate payload type does not match class.")
