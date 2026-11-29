"""Versioned Monster Mash source package with the provisional stock Exalted Flamer."""

from __future__ import annotations

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256
from typing import Final, cast

from warhammer40k_core.rules.catalog_package import (
    CanonicalCatalogPackage,
    CanonicalCatalogPackagePayload,
)
from warhammer40k_core.rules.data_package import DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
)

EXALTED_FLAMER_ID: Final = "000001126"
FLAMERS_ID: Final = "000001125"
CATALOG_ID: Final = "core-v2:chaos-daemons-monster-mash-exalted:2026-11-v995-provisional-v1"
PACKAGE: Final = DataPackageId(
    namespace="core-v2",
    package_name="chaos-daemons-monster-mash-exalted",
    version="2026-11-v995-provisional-v1",
)
LAYER_SHA256: Final = "c15889e99f8216a9750c6f1274fb4fe065c78156747bab80869067f2b00aac8a"


@cache
def catalog_package() -> CanonicalCatalogPackage:
    raw = package_artifact_bytes(__name__, "artifacts/exalted-flamer-layer.json")
    if sha256(raw).hexdigest() != LAYER_SHA256:
        raise ValueError("Exalted Flamer source layer bytes drifted.")
    layer = CanonicalCatalogPackage.from_payload(
        cast(CanonicalCatalogPackagePayload, json.loads(raw))
    )
    geometry_bytes = package_artifact_bytes(__name__, "artifacts/geometry-v1.json")
    source_hashes = {row.artifact_name: row.artifact_hash for row in layer.source_artifacts}
    retained = chaos_daemons_monster_mash_2026_11
    if (
        layer.package_id != PACKAGE
        or layer.diagnostics
        or source_hashes.get("exalted-flamer-geometry-v1") != sha256(geometry_bytes).hexdigest()
        or source_hashes.get("retained-monster-mash-catalog") != retained.CATALOG_SHA256
    ):
        raise ValueError("Exalted Flamer source layer identity or evidence drifted.")
    source = layer.army_catalog
    exalted = source.datasheet_by_id(EXALTED_FLAMER_ID)
    (profile,) = exalted.model_profiles
    (geometry,) = (
        row for row in layer.model_geometries if row.model_profile_id == profile.model_profile_id
    )
    if not profile.requires_geometry_record:
        raise ValueError("Exalted Flamer must require its explicit geometry record.")
    parent = retained.catalog_package()
    army = parent.army_catalog
    catalog = replace(
        army,
        catalog_id=CATALOG_ID,
        source_package_id=PACKAGE.stable_identity(),
        datasheets=(*army.datasheets, exalted),
        wargear=(
            *army.wargear,
            *(row for row in source.wargear if row.wargear_id.startswith(f"{EXALTED_FLAMER_ID}:")),
        ),
        detachments=tuple(
            replace(
                detachment, unit_datasheet_ids=(*detachment.unit_datasheet_ids, EXALTED_FLAMER_ID)
            )
            if detachment.detachment_id == "daemonic-incursion"
            else detachment
            for detachment in army.detachments
        ),
        source_ids=tuple(sorted({*army.source_ids, *source.source_ids})),
    )
    return CanonicalCatalogPackage(
        package_id=PACKAGE,
        catalog_version=layer.catalog_version,
        source_edition=parent.source_edition,
        source_artifacts=(
            *parent.source_artifacts,
            SourceArtifactHash("monster-mash-exalted-flamer-layer", LAYER_SHA256),
        ),
        army_catalog=catalog,
        model_geometries=(*parent.model_geometries, geometry),
    )
