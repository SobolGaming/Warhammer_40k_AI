from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import NotRequired, Self, TypedDict

from warhammer40k_core.geometry.base import (
    BaseShape,
    BaseShapePayload,
    CircularBase,
    OvalBase,
    base_shape_from_payload,
    bases_within_distance,
    validate_base_shape,
)
from warhammer40k_core.geometry.linear_section import LinearSection, LinearSectionPayload
from warhammer40k_core.geometry.model_body import (
    ModelBodyPart,
    ModelBodyPartPayload,
    validate_body_parts,
)
from warhammer40k_core.geometry.pose import (
    GeometryError,
    Pose,
    PosePayload,
    validate_finite_number,
    validate_pose,
)


class ModelVolumePayload(TypedDict):
    height: float
    section: NotRequired[LinearSectionPayload]


class ModelPayload(TypedDict):
    body_parts: NotRequired[list[ModelBodyPartPayload]]
    measures_every_part: NotRequired[bool]
    model_id: str
    pose: PosePayload
    base: BaseShapePayload
    volume: ModelVolumePayload


@dataclass(frozen=True, slots=True)
class ModelVolume:
    height: float
    section: LinearSection | None = None

    def __post_init__(self) -> None:
        height = validate_finite_number("ModelVolume height", self.height)
        if self.section is not None and type(self.section) is not LinearSection:
            raise GeometryError("Expected typed volume section.")
        if height <= 0.0:
            raise GeometryError("ModelVolume height must be greater than 0.")
        object.__setattr__(self, "height", height)

    def vertical_interval(self, pose: Pose) -> tuple[float, float]:
        valid_pose = validate_pose("pose", pose)
        bottom = valid_pose.position.z
        return (bottom, bottom + self.height)

    def vertical_gap_to(
        self,
        own_pose: Pose,
        other: ModelVolume,
        other_pose: Pose,
    ) -> float:
        own_interval = self.vertical_interval(own_pose)
        other_interval = _validate_model_volume("other", other).vertical_interval(other_pose)
        return _vertical_gap(own_interval, other_interval)

    def to_payload(self) -> ModelVolumePayload:
        if self.section is not None:
            return {"height": self.height, "section": self.section.to_payload()}
        return {"height": self.height}

    @classmethod
    def from_payload(cls, payload: ModelVolumePayload) -> Self:
        return cls(
            height=payload["height"],
            section=LinearSection.from_payload(payload["section"])
            if "section" in payload
            else None,
        )


@dataclass(frozen=True, slots=True)
class Model:
    model_id: str
    pose: Pose
    base: BaseShape
    volume: ModelVolume
    body_parts: tuple[ModelBodyPart, ...] = ()
    measures_every_part: bool = False

    def __post_init__(self) -> None:
        validate_body_parts(self.body_parts)
        if type(self.measures_every_part) is not bool:
            raise GeometryError("Model measures_every_part must be a bool.")
        object.__setattr__(self, "model_id", _validate_model_id(self.model_id))
        validate_pose("Model pose", self.pose)
        validate_base_shape("Model base", self.base)
        _validate_model_volume("Model volume", self.volume)
        if self.volume.section is not None:
            self.volume.section.validate_plan(self.base)

    def rules_distance_subjects(self) -> tuple[Model, ...]:
        """Parts used when a rule measures to or from this model.

        Ordinary models keep the support base. A model that measures every part
        contributes that base and each recorded body prism.
        """

        if not self.measures_every_part:
            return (self,)
        if not self.body_parts:
            return (replace(self, measures_every_part=False),)
        from warhammer40k_core.geometry.physical_model import physical_prisms

        return tuple(replace(part, measures_every_part=False) for part in physical_prisms(self))

    def stable_identity(self) -> str:
        return f"model:{self.model_id}"

    def base_distance_to(self, other: Model) -> float:
        other_model = _validate_model("other", other)
        return self.base.distance_to(self.pose, other_model.base, other_model.pose)

    def base_overlaps(self, other: Model) -> bool:
        other_model = _validate_model("other", other)
        return self.base.overlaps(self.pose, other_model.base, other_model.pose)

    def rules_horizontal_distance_to(self, other: Model) -> float:
        other_model = _validate_model("other", other)
        if not self.measures_every_part and not other_model.measures_every_part:
            return self.base_distance_to(other_model)
        return min(
            subject.base_distance_to(other_subject)
            for subject in self.rules_distance_subjects()
            for other_subject in other_model.rules_distance_subjects()
        )

    def is_within_horizontal_distance(self, other: Model, inches: float) -> bool:
        """Compare the inclusive horizontal limit without polygonizing a curved rim."""
        from warhammer40k_core.geometry.physical_predicates import binary_curved_within

        target = _validate_model("other", other)
        limit = _validate_non_negative_number("horizontal_inches", inches)
        subjects = target.rules_distance_subjects()
        for own in self.rules_distance_subjects():
            for peer in subjects:
                if (
                    isinstance(own.base, OvalBase)
                    or isinstance(peer.base, OvalBase)
                    or isinstance(own.base, CircularBase) != isinstance(peer.base, CircularBase)
                ):
                    if binary_curved_within(own.base, own.pose, peer.base, peer.pose, limit):
                        return True
                elif own.base_distance_to(peer) <= limit:
                    return True
        return False

    def range_to(self, other: Model) -> float:
        other_model = _validate_model("other", other)
        if self.measures_every_part or other_model.measures_every_part:
            return min(
                subject.range_to(other_subject)
                for subject in self.rules_distance_subjects()
                for other_subject in other_model.rules_distance_subjects()
            )
        horizontal_gap = self.base_distance_to(other_model)
        vertical_gap = self.volume.vertical_gap_to(
            self.pose,
            other_model.volume,
            other_model.pose,
        )
        return math.hypot(horizontal_gap, vertical_gap)

    def is_within_engagement_range(
        self,
        other: Model,
        horizontal_inches: float,
        vertical_inches: float,
    ) -> bool:
        other_model = _validate_model("other", other)
        horizontal_limit = _validate_non_negative_number("horizontal_inches", horizontal_inches)
        vertical_limit = _validate_non_negative_number("vertical_inches", vertical_inches)
        if self.measures_every_part or other_model.measures_every_part:
            return any(
                subject.is_within_engagement_range(
                    other_subject,
                    horizontal_inches=horizontal_limit,
                    vertical_inches=vertical_limit,
                )
                for subject in self.rules_distance_subjects()
                for other_subject in other_model.rules_distance_subjects()
            )
        return (
            bases_within_distance(
                self.base, self.pose, other_model.base, other_model.pose, horizontal_limit
            )
            and self.volume.vertical_gap_to(self.pose, other_model.volume, other_model.pose)
            <= vertical_limit
        )

    def is_within_range(self, other: Model, inches: float) -> bool:
        """Inclusive spatial range; preserve unrounded measurement scalars."""
        other_model = _validate_model("other", other)
        limit = _validate_non_negative_number("range inches", inches)
        if self.measures_every_part or other_model.measures_every_part:
            return any(
                subject.is_within_range(other_subject, limit)
                for subject in self.rules_distance_subjects()
                for other_subject in other_model.rules_distance_subjects()
            )
        if type(self.base) is CircularBase and type(other_model.base) is CircularBase:
            if self.pose.position.z == other_model.pose.position.z:
                # Positive heights at the same elevation overlap exactly.
                return bases_within_distance(
                    self.base, self.pose, other_model.base, other_model.pose, limit
                )
            return _circular_volumes_within_range(
                self.pose,
                self.base.radius,
                self.volume.height,
                other_model.pose,
                other_model.base.radius,
                other_model.volume.height,
                limit,
            )
        gap = self.volume.vertical_gap_to(self.pose, other_model.volume, other_model.pose)
        if gap > limit:
            return False
        horizontal = math.sqrt(max(0.0, (limit - gap) * (limit + gap)))
        return bases_within_distance(
            self.base, self.pose, other_model.base, other_model.pose, horizontal
        )

    def to_payload(self) -> ModelPayload:
        payload: ModelPayload = {
            "model_id": self.model_id,
            "pose": self.pose.to_payload(),
            "base": self.base.to_payload(),
            "volume": self.volume.to_payload(),
        }
        if self.body_parts:
            payload["body_parts"] = [part.to_payload() for part in self.body_parts]
        if self.measures_every_part:
            payload["measures_every_part"] = True
        return payload

    @classmethod
    def from_payload(cls, payload: ModelPayload) -> Self:
        return cls(
            model_id=payload["model_id"],
            pose=Pose.from_payload(payload["pose"]),
            base=base_shape_from_payload(payload["base"]),
            volume=ModelVolume.from_payload(payload["volume"]),
            body_parts=tuple(ModelBodyPart.from_payload(part) for part in payload["body_parts"])
            if "body_parts" in payload
            else (),
            measures_every_part=payload.get("measures_every_part", False),
        )


def _circular_volumes_within_range(
    first_pose: Pose,
    first_radius: float,
    first_height: float,
    second_pose: Pose,
    second_radius: float,
    second_height: float,
    inches: float,
) -> bool:
    """Exact inclusive distance between validated circular vertical prisms.

    Scale binary inputs to a common power-of-two denominator. For disjoint
    horizontal disks, S is squared center separation, R the summed radii and
    V the exact vertical interval gap. The required inequality is
    (sqrt(S) - R)**2 + V**2 <= L**2. After the overlap/sign guards, squaring
    A = S + R**2 + V**2 - L**2 <= 2*R*sqrt(S) is equivalent and exact.
    This is spatial range, not the separate cylindrical engagement predicate.
    """
    ratios = tuple(
        value.as_integer_ratio()
        for value in (
            first_pose.position.x,
            first_pose.position.y,
            first_pose.position.z,
            second_pose.position.x,
            second_pose.position.y,
            second_pose.position.z,
            first_radius,
            second_radius,
            first_height,
            second_height,
            inches,
        )
    )
    denominator = max(d for _, d in ratios)
    ax, ay, az, bx, by, bz, ra, rb, ha, hb, limit = (n * (denominator // d) for n, d in ratios)
    vertical = max(0, bz - az - ha, az - bz - hb)
    if vertical > limit:
        return False
    squared_center = (ax - bx) ** 2 + (ay - by) ** 2
    squared_radii = (ra + rb) ** 2
    if squared_center <= squared_radii:
        return True
    residual = squared_center + squared_radii + vertical**2 - limit**2
    return residual <= 0 or residual**2 <= 4 * squared_radii * squared_center


def _validate_model_id(value: object) -> str:
    if type(value) is not str:
        raise GeometryError("Model model_id must be a string.")
    model_id = value.strip()
    if not model_id:
        raise GeometryError("Model model_id must not be empty.")
    if model_id.startswith("model:"):
        raise GeometryError("Model model_id must not include the stable identity prefix.")
    return model_id


def _validate_model_volume(field_name: str, value: object) -> ModelVolume:
    if type(value) is not ModelVolume:
        raise GeometryError(f"{field_name} must be a ModelVolume.")
    return value


def _validate_model(field_name: str, value: object) -> Model:
    if type(value) is not Model:
        raise GeometryError(f"{field_name} must be a Model.")
    return value


def _validate_non_negative_number(field_name: str, value: object) -> float:
    number = validate_finite_number(field_name, value)
    if number < 0.0:
        raise GeometryError(f"{field_name} must not be negative.")
    return number


def _vertical_gap(
    first_interval: tuple[float, float],
    second_interval: tuple[float, float],
) -> float:
    first_bottom, first_top = first_interval
    second_bottom, second_top = second_interval
    if first_top < second_bottom:
        return second_bottom - first_top
    if second_top < first_bottom:
        return first_bottom - second_top
    return 0.0
