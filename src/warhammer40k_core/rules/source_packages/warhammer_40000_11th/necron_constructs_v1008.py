"""Provisional based FRAME geometry. This does not grant roster admission."""

from dataclasses import replace
from hashlib import sha256

import msgspec

from warhammer40k_core.core import model_geometry_catalog as geo
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import event_companion_2026_12 as companion

_FILE = "december_2026/necron-constructs.json"
_DIGEST = "e24575419e5257063a30a2d7902b32ee4f67ee71e16d12315d8c8af9b47b7643"


class _Dimensions(msgspec.Struct):
    page: int
    base_mm: tuple[int, ...]
    rectangles_mm: tuple[tuple[int, int], ...]
    clearance_mm: tuple[int, int]
    mounted_mm: tuple[int, int]


class _Audit(msgspec.Struct):
    constructs: dict[str, _Dimensions]


def construct_geometry(slug: str) -> geo.ModelGeometryCatalogRecord:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], _FILE)
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("Necron construct dimensions drifted.")
    audit = msgspec.json.decode(raw, type=_Audit)
    if slug not in audit.constructs:
        raise SourcePackageArtifactError("Unknown Necron construct.")
    spec = audit.constructs[slug]
    profile = f"necrons:{slug}:{slug}"
    evidence: list[geo.ModelGeometrySourceEvidence] = []

    def measure(
        label: str, kind: geo.GeometryMeasurementKind, **values: float
    ) -> geo.ModelGeometrySourceEvidence:
        official = kind is geo.GeometryMeasurementKind.SUPPORT_BASE
        item = geo.ModelGeometrySourceEvidence.from_source_dimensions(
            evidence_id=f"{profile}:{label}",
            evidence_kind=geo.GeometryEvidenceKind.OFFICIAL_BASE_SIZE
            if official
            else geo.GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE,
            measurement_kind=kind,
            source_id=f"{companion.SOURCE_PACKAGE_ID}:p{spec.page}:{slug}"
            if official
            else f"necrons:v1008:{slug}:{_DIGEST}",
            source_units=geo.GeometrySourceUnits.MILLIMETERS,
            source_dimensions=tuple(values.items()),
            origin=geo.GeometryOrigin.SUPPORT_BASE_CENTER_TABLE_SURFACE,
            document_reference=f"Event Companion v1.4 p. {spec.page} sha256:{companion.PDF}"
            if official
            else _FILE,
            reviewer_status=geo.GeometryReviewStatus.ACCEPTED
            if official
            else geo.GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        )
        evidence.append(item)
        return item

    def part(
        item: geo.ModelGeometrySourceEvidence, shape: geo.ModelFootprintKind
    ) -> geo.ModelFootprintPartDefinition:
        return geo.ModelFootprintPartDefinition.from_evidence(
            part_id=item.evidence_id, footprint_kind=shape, evidence=item
        )

    support = geo.GeometryMeasurementKind.SUPPORT_BASE
    if len(spec.base_mm) == 1:
        base = part(
            measure("base", support, diameter=spec.base_mm[0]), geo.ModelFootprintKind.CIRCULAR
        )
    else:
        length, width = spec.base_mm
        base = part(
            measure("base", support, length=length, width=width), geo.ModelFootprintKind.OVAL
        )
    parts = tuple(
        part(
            measure(f"body-{i}", geo.GeometryMeasurementKind.FOOTPRINT, length=x, width=y),
            geo.ModelFootprintKind.RECTANGULAR,
        )
        for i, (x, y) in enumerate(spec.rectangles_mm)
    )

    def footprint(first: geo.ModelFootprintPartDefinition) -> geo.ModelFootprintDefinition:
        return geo.ModelFootprintDefinition.single_part(
            footprint_id=first.part_id + ":footprint",
            footprint_kind=first.footprint_kind,
            part=first,
        )

    bottom = spec.clearance_mm[0]
    offset = measure("offset", geo.GeometryMeasurementKind.Z_OFFSET, z_offset=bottom)
    height = measure(
        "height", geo.GeometryMeasurementKind.HEIGHT, height=spec.mounted_mm[1] - bottom
    )
    return geo.ModelGeometryCatalogRecord(
        model_geometry_id=f"{profile}:geometry:{_DIGEST}",
        model_profile_id=profile,
        rules_footprint_policy=geo.GeometryRulesFootprintPolicy.USE_SUPPORT_BASE,
        footprint=replace(footprint(parts[0]), parts=parts),
        support_base=footprint(base),
        z_offset=geo.ModelZOffsetDefinition.from_evidence(offset),
        height=geo.ModelHeightDefinition.from_evidence(height),
        evidence=tuple(evidence),
        source_ids=tuple(sorted({e.source_id for e in evidence})),
    )
