"""Explicit model-body prisms, independent of the base used for rules distances."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Self, TypedDict

from warhammer40k_core.geometry.base import (
    BaseShape,
    BaseShapePayload,
    base_shape_from_payload,
    validate_base_shape,
)
from warhammer40k_core.geometry.linear_section import LinearSection, LinearSectionPayload
from warhammer40k_core.geometry.pose import GeometryError, Pose, validate_finite_number


class _BodyFields(TypedDict):
    part_id: str
    base: BaseShapePayload
    offset_x_inches: float
    offset_y_inches: float
    bottom_inches: float
    height_inches: float
    evidence_id: str


class ModelBodyPartPayload(_BodyFields, total=False):
    is_hull_projection: bool
    yaw_degrees: float
    section: LinearSectionPayload


@dataclass(frozen=True, slots=True)
class ModelBodyPart:
    part_id: str
    base: BaseShape
    offset_x_inches: float
    offset_y_inches: float
    bottom_inches: float
    height_inches: float
    evidence_id: str

    # Additional baseless hull prisms take part in transit. Ordinary based
    # overhangs (including FRAME) remain endpoint-only for collision.
    is_hull_projection: bool = False
    yaw_degrees: float = 0.0
    section: LinearSection | None = None

    def __post_init__(self) -> None:
        if type(self.is_hull_projection) is not bool:
            raise GeometryError("Hull projection marker must be boolean.")
        yaw = validate_finite_number("Local body yaw", self.yaw_degrees)
        if not -180 <= yaw < 180 or (yaw and self.is_hull_projection):
            raise GeometryError("Body yaw must be in [-180, 180) and absent for hull projections.")
        object.__setattr__(self, "yaw_degrees", yaw)
        for value in (self.part_id, self.evidence_id):
            if type(value) is not str or not value.strip():
                raise GeometryError("Model body requires part and evidence identities.")
        validate_base_shape("Model body footprint", self.base)
        if self.section is not None:
            if type(self.section) is not LinearSection or self.is_hull_projection:
                raise GeometryError("Invalid section on physical body.")
            self.section.validate_plan(self.base)
        for name in ("offset_x_inches", "offset_y_inches", "bottom_inches", "height_inches"):
            object.__setattr__(self, name, validate_finite_number(name, getattr(self, name)))
        if self.bottom_inches < 0 or self.height_inches <= 0:
            raise GeometryError("Model body requires nonnegative bottom and positive height.")

    def pose_at(self, pose: Pose) -> Pose:
        angle = math.radians(pose.facing.degrees)
        c, s = math.cos(angle), math.sin(angle)
        return Pose.at(
            pose.position.x + c * self.offset_x_inches - s * self.offset_y_inches,
            pose.position.y + s * self.offset_x_inches + c * self.offset_y_inches,
            pose.position.z + self.bottom_inches,
            facing_degrees=pose.facing.degrees + self.yaw_degrees,
        )

    def to_payload(self) -> ModelBodyPartPayload:
        payload: ModelBodyPartPayload = {
            "part_id": self.part_id,
            "base": self.base.to_payload(),
            "offset_x_inches": self.offset_x_inches,
            "offset_y_inches": self.offset_y_inches,
            "bottom_inches": self.bottom_inches,
            "height_inches": self.height_inches,
            "evidence_id": self.evidence_id,
        }

        if self.is_hull_projection:
            payload["is_hull_projection"] = True
        if self.yaw_degrees:
            payload["yaw_degrees"] = self.yaw_degrees
        if self.section is not None:
            payload["section"] = self.section.to_payload()
        return payload

    @classmethod
    def from_payload(cls, payload: ModelBodyPartPayload) -> Self:
        if set(payload) - {"is_hull_projection", "yaw_degrees", "section"} != set(
            _BodyFields.__required_keys__
        ):
            raise GeometryError("Model body payload fields differ from the closed schema.")
        return cls(
            part_id=payload["part_id"],
            base=base_shape_from_payload(payload["base"]),
            offset_x_inches=payload["offset_x_inches"],
            offset_y_inches=payload["offset_y_inches"],
            bottom_inches=payload["bottom_inches"],
            height_inches=payload["height_inches"],
            evidence_id=payload["evidence_id"],
            section=LinearSection.from_payload(payload["section"])
            if "section" in payload
            else None,
            yaw_degrees=payload.get("yaw_degrees", 0.0),
            is_hull_projection=payload.get("is_hull_projection", False),
        )


def validate_body_parts(parts: tuple[ModelBodyPart, ...]) -> None:
    if type(parts) is not tuple or any(type(part) is not ModelBodyPart for part in parts):
        raise GeometryError("Model body must contain typed body parts.")
    if len({part.part_id for part in parts}) != len(parts):
        raise GeometryError("Model body part identities must be unique.")
