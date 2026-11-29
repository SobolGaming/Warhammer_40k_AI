"""Build the two-datasheet source layer for the provisional Exalted Flamer catalog."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

from tools.generate_cavalcade_v995_catalog import build_reviewed_datasheets
from warhammer40k_core.core.datasheet import BaseSizeDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11 as retained,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_exalted_2026_11 as stock,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_roster_2026_07 as july,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_deep_strike_description_2026_11,
    mfm_2026_10,
)
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path(stock.__file__).resolve().parent / "artifacts"
OUTPUT = ARTIFACTS / "exalted-flamer-layer.json"
GEOMETRY = ARTIFACTS / "geometry-v1.json"
REVIEW = ROOT / "data/source_audits/exalted_flamer_2026_11/source-review-v1.json"
VERSION = CatalogVersion.dated(
    version_id="warhammer-40000-11th-monster-mash-exalted-v995-provisional-v1",
    source_date=date(2026, 11, 29),
)
REVIEWED = DataPackageId(
    namespace="core-v2",
    package_name="monster-mash-exalted-reviewed-datasheets",
    version="2026-11-v995-provisional-v1",
)
CLOSURE = (stock.FLAMERS_ID, stock.EXALTED_FLAMER_ID)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _retained_bodyguard_heights(parent: CanonicalCatalogPackage) -> tuple[ModelHeightOverride, ...]:
    profiles = parent.army_catalog.datasheet_by_id(stock.FLAMERS_ID).model_profiles
    records = {row.model_profile_id: row for row in parent.model_geometries}
    overrides: list[ModelHeightOverride] = []
    for profile in profiles:
        record = records[profile.model_profile_id]
        (height,) = tuple(
            row for row in record.evidence if row.measurement_kind is GeometryMeasurementKind.HEIGHT
        )
        if height.document_reference is None:
            raise ValueError("Retained Flamer height requires versioned evidence.")
        overrides.append(
            ModelHeightOverride(
                datasheet_id=stock.FLAMERS_ID,
                model_name=profile.name,
                height=dict(height.source_dimensions)["height"],
                height_units=height.source_units,
                height_source_id=height.source_id,
                height_document_reference=height.document_reference,
                reviewer_status=height.reviewer_status,
                evidence_kind=height.evidence_kind,
            )
        )
    return tuple(overrides)


def build_source_layer() -> CanonicalCatalogPackage:
    parent = retained.catalog_package()
    review = json.loads(REVIEW.read_bytes())
    geometry = json.loads(GEOMETRY.read_bytes())
    footprint = geometry["footprint"]
    if (
        review["official_pdf_sha256"] != july.OFFICIAL_PDF_SHA256
        or _sha256(ROOT / review["official_pdf"]) != july.OFFICIAL_PDF_SHA256
        or review["points_source_package_id"] != mfm_2026_10.SOURCE_PACKAGE_ID
        or review["retained_bodyguard"]["catalog_sha256"] != retained.CATALOG_SHA256
        or _sha256(ROOT / footprint["source"]) != footprint["source_pdf_sha256"]
        or footprint["dimensions_mm"] != [75, 42]
        or review["base_source"]["size"] != "75x42mm Oval Base"
        or _sha256(ROOT / review["points_source_artifact"]["path"])
        != review["points_source_artifact"]["sha256"]
    ):
        raise ValueError("Exalted Flamer publisher source pins drifted.")
    bodyguard_sources = review["retained_bodyguard"]
    for field in ("geometry", "source_review"):
        pin = bodyguard_sources[field]
        if _sha256(ROOT / pin["path"]) != pin["sha256"]:
            raise ValueError("Retained Flamer geometry or source review drifted.")
    (bodyguard,) = (
        row
        for row in json.loads((ROOT / bodyguard_sources["source_review"]["path"]).read_bytes())[
            "datasheets"
        ]
        if row["datasheet_id"] == stock.FLAMERS_ID
    )
    height = geometry["height"]
    if (
        geometry["datasheet_id"] != stock.EXALTED_FLAMER_ID
        or geometry["model_profile_id"] != f"{stock.EXALTED_FLAMER_ID}:exalted-flamer"
        or height["evidence_kind"] != GeometryEvidenceKind.UNVERIFIED_ESTIMATE.value
        or height["reviewer_status"] != GeometryReviewStatus.PROVISIONAL_ESTIMATE.value
    ):
        raise ValueError("Exalted Flamer provisional geometry scope drifted.")
    heights = (
        *_retained_bodyguard_heights(parent),
        ModelHeightOverride(
            datasheet_id=stock.EXALTED_FLAMER_ID,
            model_name="Exalted Flamer",
            height=height["height_mm"],
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=height["source_id"],
            height_document_reference=GEOMETRY.relative_to(ROOT).as_posix(),
            reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
            evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
        ),
    )
    package = build_reviewed_datasheets(
        review={"datasheets": [bodyguard, *review["datasheets"]]},
        datasheet_ids=CLOSURE,
        reviewed_package=REVIEWED,
        output_package=stock.PACKAGE,
        output_version=VERSION,
        heights=heights,
    )
    exalted = package.army_catalog.datasheet_by_id(stock.EXALTED_FLAMER_ID)
    (profile,) = exalted.model_profiles
    targets = {
        target.bodyguard_datasheet_id
        for eligibility in exalted.attachment_eligibilities
        for target in eligibility.targets
    }
    inherited = {row.model_profile_id for row in parent.model_geometries}
    if (
        package.diagnostics
        or profile.base_size != BaseSizeDefinition.oval(length_mm=75, width_mm=42)
        or not profile.requires_geometry_record
        or targets != {stock.FLAMERS_ID}
        or not set(bodyguard_sources["model_profile_ids"]) <= inherited
    ):
        raise ValueError("Exalted Flamer exact geometry and attachment closure were not admitted.")
    (deep_strike,) = core_deep_strike_description_2026_11.source_rules()
    (descriptor,) = (row for row in exalted.abilities if row.ability_id == "000008343")
    exalted = replace(
        exalted,
        abilities=tuple(
            replace(row, effect_description=deep_strike.source_text) if row == descriptor else row
            for row in exalted.abilities
        ),
    )
    return replace(
        package,
        army_catalog=replace(
            package.army_catalog,
            datasheets=tuple(
                exalted if row.datasheet_id == stock.EXALTED_FLAMER_ID else row
                for row in package.army_catalog.datasheets
            ),
        ),
        source_artifacts=(
            *package.source_artifacts,
            SourceArtifactHash("exalted-flamer-source-review-v1", _sha256(REVIEW)),
            SourceArtifactHash("exalted-flamer-geometry-v1", _sha256(GEOMETRY)),
            SourceArtifactHash("retained-monster-mash-catalog", retained.CATALOG_SHA256),
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = build_source_layer().to_json_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if args.check:
        if OUTPUT.read_bytes() != raw or digest != stock.LAYER_SHA256:
            raise SystemExit("Exalted Flamer source layer or its pin is stale.")
    else:
        OUTPUT.write_bytes(raw)
    print(f"Exalted Flamer source layer SHA-256 {digest}")


if __name__ == "__main__":
    main()
