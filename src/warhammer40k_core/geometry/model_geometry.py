from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.datasheet import BaseSizeDefinition, BaseSizeKind
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryRulesFootprintPolicy,
    ModelFootprintKind,
    ModelFootprintPartDefinition,
    ModelGeometryCatalogError,
    ModelGeometryCatalogRecord,
)
from warhammer40k_core.geometry.base import (
    BaseShape,
    CircularBase,
    OvalBase,
    RectangularBase,
    TrapezoidalBase,
)
from warhammer40k_core.geometry.measurement import millimeters_to_inches
from warhammer40k_core.geometry.model_body import (
    ModelBodyPart,
    ModelBodyPartPayload,
    validate_body_parts,
)
from warhammer40k_core.geometry.pose import GeometryError, validate_finite_number
from warhammer40k_core.geometry.registered_bodies import BODIES, BODY_HEIGHT_SOURCES, BODY_PROFILES
from warhammer40k_core.geometry.registered_hulls import (
    RAISED_HEIGHT_SOURCES,
    RAISED_HULLS,
    hull_digest,
)


class BaseFootprintKind(StrEnum):
    CIRCULAR = "circular"
    OVAL = "oval"
    RECTANGULAR = "rectangular"
    HULL = "hull"


class GeometrySourceKind(StrEnum):
    CATALOG_BASE_SIZE = "catalog_base_size"
    CATALOG_GEOMETRY_RECORD = "catalog_geometry_record"
    MANUAL_OVERRIDE = "manual_override"
    MANUAL_OVERRIDE_REQUIRED = "manual_override_required"


class HeightSourceKind(StrEnum):
    CATALOG_GEOMETRY_RECORD = "catalog_geometry_record"
    KEYWORD_HEURISTIC = "keyword_heuristic"
    FALLBACK_BASE_MINOR_DIAMETER = "fallback_base_minor_diameter"
    MANUAL_OVERRIDE = "manual_override"


class FootprintPartPayload(TypedDict):
    part_id: str
    footprint_kind: str
    radius_x_inches: float
    radius_y_inches: float
    offset_x_inches: float
    offset_y_inches: float


class ModelGeometryPayload(TypedDict):
    body_parts: NotRequired[list[ModelBodyPartPayload]]
    footprint_kind: str
    parts: list[FootprintPartPayload]
    height_inches: float
    geometry_source_kind: str
    geometry_source_id: str | None
    height_source_kind: str
    height_source_id: str | None


@dataclass(frozen=True, slots=True)
class FootprintPart:
    part_id: str
    footprint_kind: BaseFootprintKind
    radius_x_inches: float
    radius_y_inches: float
    offset_x_inches: float = 0.0
    offset_y_inches: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "part_id",
            _validate_non_empty_string("FootprintPart part_id", self.part_id),
        )
        object.__setattr__(
            self,
            "footprint_kind",
            base_footprint_kind_from_token(self.footprint_kind),
        )
        object.__setattr__(
            self,
            "radius_x_inches",
            _validate_positive_inches("FootprintPart radius_x_inches", self.radius_x_inches),
        )
        object.__setattr__(
            self,
            "radius_y_inches",
            _validate_positive_inches("FootprintPart radius_y_inches", self.radius_y_inches),
        )
        object.__setattr__(
            self,
            "offset_x_inches",
            validate_finite_number("FootprintPart offset_x_inches", self.offset_x_inches),
        )
        object.__setattr__(
            self,
            "offset_y_inches",
            validate_finite_number("FootprintPart offset_y_inches", self.offset_y_inches),
        )
        if self.footprint_kind is BaseFootprintKind.CIRCULAR and (
            self.radius_x_inches != self.radius_y_inches
        ):
            raise GeometryError("Circular FootprintPart radii must match.")
        if self.footprint_kind is BaseFootprintKind.OVAL and (
            self.radius_x_inches < self.radius_y_inches
        ):
            raise GeometryError(
                "Oval FootprintPart radius_x_inches must be at least radius_y_inches."
            )

    def to_payload(self) -> FootprintPartPayload:
        return {
            "part_id": self.part_id,
            "footprint_kind": self.footprint_kind.value,
            "radius_x_inches": self.radius_x_inches,
            "radius_y_inches": self.radius_y_inches,
            "offset_x_inches": self.offset_x_inches,
            "offset_y_inches": self.offset_y_inches,
        }

    @classmethod
    def from_payload(cls, payload: FootprintPartPayload) -> Self:
        return cls(
            part_id=payload["part_id"],
            footprint_kind=base_footprint_kind_from_token(payload["footprint_kind"]),
            radius_x_inches=payload["radius_x_inches"],
            radius_y_inches=payload["radius_y_inches"],
            offset_x_inches=payload["offset_x_inches"],
            offset_y_inches=payload["offset_y_inches"],
        )


@dataclass(frozen=True, slots=True)
class ModelGeometry:
    footprint_kind: BaseFootprintKind
    parts: tuple[FootprintPart, ...]
    height_inches: float
    geometry_source_kind: GeometrySourceKind
    geometry_source_id: str | None
    height_source_kind: HeightSourceKind
    height_source_id: str | None
    body_parts: tuple[ModelBodyPart, ...] = ()

    def __post_init__(self) -> None:
        validate_body_parts(self.body_parts)
        footprint_kind = base_footprint_kind_from_token(self.footprint_kind)
        object.__setattr__(self, "footprint_kind", footprint_kind)
        parts = _validate_footprint_parts(self.parts)
        if any(part.footprint_kind is not footprint_kind for part in parts):
            raise GeometryError("ModelGeometry parts must match footprint_kind.")
        object.__setattr__(self, "parts", parts)
        object.__setattr__(
            self,
            "height_inches",
            _validate_positive_inches("ModelGeometry height_inches", self.height_inches),
        )
        geometry_source_kind = geometry_source_kind_from_token(self.geometry_source_kind)
        geometry_source_id = _validate_optional_source_id(
            "ModelGeometry geometry_source_id",
            self.geometry_source_id,
        )
        if (
            geometry_source_kind
            in {
                GeometrySourceKind.CATALOG_BASE_SIZE,
                GeometrySourceKind.CATALOG_GEOMETRY_RECORD,
            }
            and geometry_source_id is None
        ):
            raise GeometryError("Catalog-derived geometry requires geometry_source_id.")
        object.__setattr__(
            self,
            "geometry_source_kind",
            geometry_source_kind,
        )
        object.__setattr__(self, "geometry_source_id", geometry_source_id)
        height_source_kind = height_source_kind_from_token(self.height_source_kind)
        height_source_id = _validate_optional_source_id(
            "ModelGeometry height_source_id",
            self.height_source_id,
        )
        if (
            height_source_kind
            in {
                HeightSourceKind.CATALOG_GEOMETRY_RECORD,
                HeightSourceKind.KEYWORD_HEURISTIC,
                HeightSourceKind.FALLBACK_BASE_MINOR_DIAMETER,
            }
            and height_source_id is None
        ):
            raise GeometryError("Resolved model height requires height_source_id.")
        object.__setattr__(
            self,
            "height_source_kind",
            height_source_kind,
        )
        object.__setattr__(self, "height_source_id", height_source_id)
        # The independent registry binds the entire expected projection, including
        # the pivot, bounds, source links and projection flags, on every restore.
        if self.geometry_source_id is not None and self.geometry_source_id in RAISED_HULLS:
            if hull_digest(self.to_payload()) != RAISED_HULLS[self.geometry_source_id].projection:
                raise GeometryError("Registered hull projection drift.")
        elif self.geometry_source_id is not None and self.geometry_source_id in BODIES:
            if hull_digest(self.to_payload()) != BODIES[self.geometry_source_id].projection:
                raise GeometryError("Registered body projection drift.")
        elif self.height_source_id in BODY_HEIGHT_SOURCES or any(
            p.section is not None or p.yaw_degrees or isinstance(p.base, TrapezoidalBase)
            for p in self.body_parts
        ):
            raise GeometryError("Profiled geometry requires its registered source.")
        elif self.height_source_id in RAISED_HEIGHT_SOURCES:
            raise GeometryError("Registered hull identity drift.")
        elif len(parts) > 1 or any(part.is_hull_projection for part in self.body_parts):
            self._validate_hull_projections()

    def _validate_hull_projections(self) -> None:
        # The first footprint supplies the pivot. The remaining footprints
        # and their collision prisms must survive serialization together.
        primary, *projections = self.parts
        if (
            primary.offset_x_inches
            or primary.offset_y_inches
            or not projections
            or len(projections) != len(self.body_parts)
        ):
            raise GeometryError("Compound hull requires its pivot and every projection.")
        for part, body in zip(projections, self.body_parts, strict=True):
            if (
                not body.is_hull_projection
                or not (part.offset_x_inches or part.offset_y_inches)
                or part.part_id != body.part_id
                or part.offset_x_inches != body.offset_x_inches
                or part.offset_y_inches != body.offset_y_inches
                or body.bottom_inches != 0
                or body.height_inches != self.height_inches
                or body.base
                != _part_base_shape(part.footprint_kind, part.radius_x_inches, part.radius_y_inches)
            ):
                raise GeometryError("Compound hull projection disagrees with the footprint.")

    @classmethod
    def from_base_size(
        cls,
        base_size: BaseSizeDefinition,
        *,
        geometry_source_id: str,
        keywords: tuple[str, ...] = (),
    ) -> Self:
        if type(base_size) is not BaseSizeDefinition:
            raise GeometryError("base_size must be a BaseSizeDefinition.")
        part = _footprint_part_from_base_size(base_size)
        height_inches, height_source_kind, height_source_id = _resolve_height_from_keywords(
            keywords=keywords,
            minor_diameter_inches=part.radius_y_inches * 2.0,
        )
        return cls(
            footprint_kind=part.footprint_kind,
            parts=(part,),
            height_inches=height_inches,
            geometry_source_kind=GeometrySourceKind.CATALOG_BASE_SIZE,
            geometry_source_id=geometry_source_id,
            height_source_kind=height_source_kind,
            height_source_id=height_source_id,
        )

    @classmethod
    def from_catalog_record(cls, record: ModelGeometryCatalogRecord) -> Self:
        if type(record) is not ModelGeometryCatalogRecord:
            raise GeometryError("catalog record must be a ModelGeometryCatalogRecord.")
        try:
            footprint = record.rules_footprint()
            hull = record.rules_footprint_policy is GeometryRulesFootprintPolicy.USE_HULL
            primary = footprint.parts[0]
            physical_parts: tuple[ModelFootprintPartDefinition, ...] = ()
            if hull and len(footprint.parts) > 1:
                # Catalog order is lexical. Use the unique model origin for
                # the pivot and preserve every other part as a separate prism.
                centers = tuple(
                    p for p in footprint.parts if p.offset_x_inches == 0 and p.offset_y_inches == 0
                )
                if len(centers) != 1 or record.z_offset is not None:
                    raise GeometryError("Compound hull requires one centred part and no z-offset.")
                primary = centers[0]
                physical_parts = tuple(p for p in footprint.parts if p != primary)
            elif record.rules_footprint_policy is GeometryRulesFootprintPolicy.USE_SUPPORT_BASE:
                physical_parts = record.footprint.parts
            identity = record.stable_identity()
            registered = BODIES.get(identity)
            if registered is not None:
                if (
                    registered.profile != record.model_profile_id
                    or hull_digest(record.to_payload()) != registered.record
                ):
                    raise GeometryError("Registered body catalog drift.")
            elif record.model_profile_id in BODY_PROFILES:
                raise GeometryError("Missing registered body.")
            if identity in RAISED_HULLS:
                binding = RAISED_HULLS[identity]
                if (
                    not hull
                    or (
                        not physical_parts
                        and (
                            binding.anchor != identity
                            or record.z_offset is not None
                            or primary.footprint_kind is not ModelFootprintKind.RECTANGULAR
                            or primary.offset_x_inches != 0
                            or primary.offset_y_inches != 0
                            or binding.root_height_inches != record.height.height_inches
                            or binding.height_source != record.height.evidence_id
                        )
                    )
                    or hull_digest(record.to_payload()) != binding.record
                ):
                    raise GeometryError("Registered hull catalog drift.")
                bounds = {e.evidence_id: dict(e.canonical_dimensions) for e in record.evidence}
                bottoms = tuple(
                    _registered_part_bottom(bounds[p.evidence_id]) for p in physical_parts
                )
                heights = tuple(
                    bounds[p.evidence_id]["body_top"] - z
                    for p, z in zip(physical_parts, bottoms, strict=True)
                )
            else:
                heights = _physical_part_heights(record, physical_parts)
                bottom = 0.0 if record.z_offset is None else record.z_offset.z_offset_inches
                bottoms = (bottom,) * len(physical_parts)
            parts = tuple(
                FootprintPart(
                    part_id=part.part_id,
                    footprint_kind=_base_footprint_kind_from_catalog_kind(part.footprint_kind),
                    radius_x_inches=part.radius_x_inches,
                    radius_y_inches=part.radius_y_inches,
                    offset_x_inches=part.offset_x_inches,
                    offset_y_inches=part.offset_y_inches,
                )
                for part in ((primary, *physical_parts) if hull else footprint.parts)
            )
            return cls(
                footprint_kind=_base_footprint_kind_from_catalog_kind(footprint.footprint_kind),
                parts=parts,
                height_inches=record.height.height_inches,
                geometry_source_kind=GeometrySourceKind.CATALOG_GEOMETRY_RECORD,
                geometry_source_id=record.stable_identity(),
                height_source_kind=HeightSourceKind.CATALOG_GEOMETRY_RECORD,
                height_source_id=record.height.evidence_id,
                body_parts=registered.body
                if registered is not None
                else tuple(
                    ModelBodyPart(
                        part_id=part.part_id,
                        base=_part_base_shape(
                            _base_footprint_kind_from_catalog_kind(part.footprint_kind),
                            part.radius_x_inches,
                            part.radius_y_inches,
                        ),
                        offset_x_inches=part.offset_x_inches,
                        offset_y_inches=part.offset_y_inches,
                        bottom_inches=bottom,
                        height_inches=height,
                        evidence_id=part.evidence_id,
                        is_hull_projection=hull,
                    )
                    for part, height, bottom in zip(physical_parts, heights, bottoms, strict=True)
                ),
            )
        except ModelGeometryCatalogError as exc:
            raise GeometryError("catalog model geometry record is invalid.") from exc

    @property
    def root_height_inches(self) -> float:
        """Height of the central solid, independent of the overall maximum."""
        if self.geometry_source_id is not None and self.geometry_source_id in RAISED_HULLS:
            return RAISED_HULLS[self.geometry_source_id].root_height_inches
        if self.geometry_source_id is not None and self.geometry_source_id in BODIES:
            return BODIES[self.geometry_source_id].root_height_inches
        return self.height_inches

    def primary_part(self) -> FootprintPart:
        return self.parts[0]

    def base_shape(self) -> BaseShape:
        part = self.primary_part()
        if part.offset_x_inches != 0.0 or part.offset_y_inches != 0.0:
            raise GeometryError("Offset footprint parts do not have a single BaseShape.")
        if part.footprint_kind is BaseFootprintKind.CIRCULAR:
            return CircularBase(radius=part.radius_x_inches)
        if part.footprint_kind is BaseFootprintKind.OVAL:
            return OvalBase(length=part.radius_x_inches * 2.0, width=part.radius_y_inches * 2.0)
        return RectangularBase(length=part.radius_x_inches * 2.0, width=part.radius_y_inches * 2.0)

    def to_payload(self) -> ModelGeometryPayload:
        payload: ModelGeometryPayload = {
            "footprint_kind": self.footprint_kind.value,
            "parts": [part.to_payload() for part in self.parts],
            "height_inches": self.height_inches,
            "geometry_source_kind": self.geometry_source_kind.value,
            "geometry_source_id": self.geometry_source_id,
            "height_source_kind": self.height_source_kind.value,
            "height_source_id": self.height_source_id,
        }
        if self.body_parts:
            payload["body_parts"] = [part.to_payload() for part in self.body_parts]
        return payload

    @classmethod
    def from_payload(cls, payload: ModelGeometryPayload) -> Self:
        return cls(
            footprint_kind=base_footprint_kind_from_token(payload["footprint_kind"]),
            parts=tuple(FootprintPart.from_payload(part) for part in payload["parts"]),
            height_inches=payload["height_inches"],
            geometry_source_kind=geometry_source_kind_from_token(payload["geometry_source_kind"]),
            geometry_source_id=payload["geometry_source_id"],
            height_source_kind=height_source_kind_from_token(payload["height_source_kind"]),
            height_source_id=payload["height_source_id"],
            body_parts=tuple(ModelBodyPart.from_payload(part) for part in payload["body_parts"])
            if "body_parts" in payload
            else (),
        )


def _registered_part_bottom(dimensions: dict[str, float]) -> float:
    """Only a full-height grounded solid may start at the tabletop."""
    if "body_height" in dimensions:
        if "body_bottom" in dimensions or dimensions["body_height"] != dimensions.get("body_top"):
            raise GeometryError("Grounded hull height must equal the absolute top.")
        return 0.0
    if "body_bottom" not in dimensions or "body_top" not in dimensions:
        raise GeometryError("Raised hull requires explicit vertical bounds.")
    return dimensions["body_bottom"]


def _physical_part_heights(
    record: ModelGeometryCatalogRecord, parts: tuple[ModelFootprintPartDefinition, ...]
) -> tuple[float, ...]:
    """A raised assembly can specify absolute part tops above the support surface."""
    tops = {
        row.evidence_id: value
        for row in record.evidence
        for key, value in row.canonical_dimensions
        if key == "body_top"
    }
    if not tops:
        return (record.height.height_inches,) * len(parts)
    if (
        record.rules_footprint_policy is not GeometryRulesFootprintPolicy.USE_SUPPORT_BASE
        or record.z_offset is None
        or tops.keys() != {part.evidence_id for part in parts}
    ):
        raise GeometryError("Raised body tops require a support base, clearance and every part.")
    bottom = record.z_offset.z_offset_inches
    if any(top <= bottom or top > record.height.height_inches for top in tops.values()):
        raise GeometryError("Raised body tops must exceed clearance and fit within model height.")
    return tuple(tops[part.evidence_id] - bottom for part in parts)


def _part_base_shape(kind: BaseFootprintKind, radius_x: float, radius_y: float) -> BaseShape:
    if kind is BaseFootprintKind.CIRCULAR:
        return CircularBase(radius_x)
    if kind is BaseFootprintKind.OVAL:
        return OvalBase(length=2 * radius_x, width=2 * radius_y)
    return RectangularBase(length=2 * radius_x, width=2 * radius_y)


def base_footprint_kind_from_token(token: object) -> BaseFootprintKind:
    if type(token) is BaseFootprintKind:
        return token
    if type(token) is not str:
        raise GeometryError("BaseFootprintKind token must be a string.")
    try:
        return BaseFootprintKind(token)
    except ValueError as exc:
        raise GeometryError(f"Unsupported BaseFootprintKind token: {token}.") from exc


def geometry_source_kind_from_token(token: object) -> GeometrySourceKind:
    if type(token) is GeometrySourceKind:
        return token
    if type(token) is not str:
        raise GeometryError("GeometrySourceKind token must be a string.")
    try:
        return GeometrySourceKind(token)
    except ValueError as exc:
        raise GeometryError(f"Unsupported GeometrySourceKind token: {token}.") from exc


def height_source_kind_from_token(token: object) -> HeightSourceKind:
    if type(token) is HeightSourceKind:
        return token
    if type(token) is not str:
        raise GeometryError("HeightSourceKind token must be a string.")
    try:
        return HeightSourceKind(token)
    except ValueError as exc:
        raise GeometryError(f"Unsupported HeightSourceKind token: {token}.") from exc


def _footprint_part_from_base_size(base_size: BaseSizeDefinition) -> FootprintPart:
    if base_size.kind is BaseSizeKind.CIRCULAR:
        if base_size.diameter_mm is None:
            raise GeometryError("Circular BaseSizeDefinition must include diameter_mm.")
        radius_inches = millimeters_to_inches(base_size.diameter_mm) / 2.0
        return FootprintPart(
            part_id="base",
            footprint_kind=BaseFootprintKind.CIRCULAR,
            radius_x_inches=radius_inches,
            radius_y_inches=radius_inches,
        )
    if base_size.length_mm is None or base_size.width_mm is None:
        raise GeometryError("Non-circular BaseSizeDefinition must include length_mm and width_mm.")
    radius_x_inches = millimeters_to_inches(base_size.length_mm) / 2.0
    radius_y_inches = millimeters_to_inches(base_size.width_mm) / 2.0
    if base_size.kind is BaseSizeKind.OVAL:
        return FootprintPart(
            part_id="base",
            footprint_kind=BaseFootprintKind.OVAL,
            radius_x_inches=radius_x_inches,
            radius_y_inches=radius_y_inches,
        )
    return FootprintPart(
        part_id="base",
        footprint_kind=BaseFootprintKind.RECTANGULAR,
        radius_x_inches=radius_x_inches,
        radius_y_inches=radius_y_inches,
    )


def _base_footprint_kind_from_catalog_kind(token: ModelFootprintKind) -> BaseFootprintKind:
    if token is ModelFootprintKind.CIRCULAR:
        return BaseFootprintKind.CIRCULAR
    if token is ModelFootprintKind.OVAL:
        return BaseFootprintKind.OVAL
    if token is ModelFootprintKind.RECTANGULAR:
        return BaseFootprintKind.RECTANGULAR
    if token is ModelFootprintKind.HULL:
        return BaseFootprintKind.HULL
    raise GeometryError("Unsupported catalog footprint kind.")


def _resolve_height_from_keywords(
    *,
    keywords: tuple[str, ...],
    minor_diameter_inches: float,
) -> tuple[float, HeightSourceKind, str]:
    normalized_keywords = _normalize_keywords(keywords)
    if "aircraft" in normalized_keywords:
        return (
            minor_diameter_inches * 0.6,
            HeightSourceKind.KEYWORD_HEURISTIC,
            "keyword:aircraft",
        )
    if "monster" in normalized_keywords or "walker" in normalized_keywords:
        return (
            minor_diameter_inches * 1.55,
            HeightSourceKind.KEYWORD_HEURISTIC,
            "keyword:monster_or_walker",
        )
    if "vehicle" in normalized_keywords:
        return (
            minor_diameter_inches * 0.8,
            HeightSourceKind.KEYWORD_HEURISTIC,
            "keyword:vehicle",
        )
    if "beast" in normalized_keywords or "cavalry" in normalized_keywords:
        return (
            minor_diameter_inches * 1.1,
            HeightSourceKind.KEYWORD_HEURISTIC,
            "keyword:beast_or_cavalry",
        )
    if "infantry" in normalized_keywords or "character" in normalized_keywords:
        return (
            minor_diameter_inches * 1.4,
            HeightSourceKind.KEYWORD_HEURISTIC,
            "keyword:infantry_or_character",
        )
    return (
        minor_diameter_inches,
        HeightSourceKind.FALLBACK_BASE_MINOR_DIAMETER,
        "base_minor_diameter",
    )


def _normalize_keywords(keywords: object) -> frozenset[str]:
    if type(keywords) is not tuple:
        raise GeometryError("keywords must be a tuple.")
    normalized: set[str] = set()
    for keyword in cast(tuple[object, ...], keywords):
        normalized.add(_validate_non_empty_string("keyword", keyword).strip().lower())
    return frozenset(normalized)


def _validate_footprint_parts(parts: object) -> tuple[FootprintPart, ...]:
    if type(parts) is not tuple:
        raise GeometryError("ModelGeometry parts must be a tuple.")
    if not parts:
        raise GeometryError("ModelGeometry parts must not be empty.")
    validated: list[FootprintPart] = []
    seen: set[str] = set()
    for part in cast(tuple[object, ...], parts):
        if type(part) is not FootprintPart:
            raise GeometryError("ModelGeometry parts must contain FootprintPart values.")
        if part.part_id in seen:
            raise GeometryError("ModelGeometry parts must not contain duplicate part IDs.")
        seen.add(part.part_id)
        validated.append(part)
    return tuple(validated)


def _validate_positive_inches(field_name: str, value: object) -> float:
    inches = validate_finite_number(field_name, value)
    if inches <= 0.0:
        raise GeometryError(f"{field_name} must be greater than 0.")
    return inches


def _validate_optional_source_id(field_name: str, value: object) -> str | None:
    if value is None:
        return None
    return _validate_non_empty_string(field_name, value)


def _validate_non_empty_string(field_name: str, value: object) -> str:
    if type(value) is not str:
        raise GeometryError(f"{field_name} must be a string.")
    stripped = value.strip()
    if not stripped:
        raise GeometryError(f"{field_name} must not be empty.")
    return stripped
