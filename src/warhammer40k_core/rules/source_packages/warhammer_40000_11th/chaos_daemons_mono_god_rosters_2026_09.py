"""Canonical mono-god detachments and retained native roster components."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256
from typing import Final, cast

from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.rules.catalog_package import (
    CanonicalCatalogPackage,
    CanonicalCatalogPackageError,
    CanonicalCatalogPackagePayload,
)
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

from . import chaos_daemons_mono_god_2026_09 as source
from . import chaos_daemons_monster_mash_2026_11, mfm_2026_10

_ARTIFACT = "chaos_daemons_mono_god_roster_components.json"
_COMPONENT_IDS = ("000001149", "000001151", "000002758")
_DETACHMENTS: Final = (
    (
        source.LEGION_OF_EXCESS,
        "SLAANESH",
        (
            ("avatar-of-perfection", "000009806004", True),
            ("dreaming-crown", "000009806003", False),
            ("false-majesty", "000009806002", False),
            ("soul-glutton", "000009806005", True),
        ),
    ),
    (
        source.PLAGUE_LEGION,
        "NURGLE",
        (
            ("cankerblight", "000009819002", False),
            ("droning-shroud", "000009819004", True),
            ("font-of-spores", "000009819005", True),
            ("maggot-maws", "000009819003", False),
        ),
    ),
    (
        source.SCINTILLATING_LEGION,
        "TZEENTCH",
        (
            ("improbable-shield", "000009810005", False),
            ("inescapable-eye", source.INESCAPABLE_EYE_ENHANCEMENT_ID, False),
            ("infernal-puppeteer", "000009810003", True),
            ("neverblade", source.NEVERBLADE_ENHANCEMENT_ID, True),
        ),
    ),
)


@cache
def catalog_package() -> CanonicalCatalogPackage:
    base = chaos_daemons_monster_mash_2026_11.catalog_package()
    raw = package_artifact_bytes(__name__.rpartition(".")[0], _ARTIFACT)
    extra = CanonicalCatalogPackage.from_payload(
        cast(CanonicalCatalogPackagePayload, json.loads(raw))
    )
    if (
        tuple(sheet.datasheet_id for sheet in extra.army_catalog.datasheets) != _COMPONENT_IDS
        or len(extra.model_geometries) != len(_COMPONENT_IDS)
        or any(row.blocking for row in extra.diagnostics)
    ):
        raise CanonicalCatalogPackageError("Mono-god roster component scope drifted.")
    original = base.army_catalog
    components = extra.army_catalog
    sheets = (*original.datasheets, *components.datasheets)
    points = mfm_2026_10.faction_record("chaos-daemons")
    by_id = {detachment.detachment_id: detachment for detachment in points.detachments}

    definitions: list[DetachmentDefinition] = []
    enhancements: list[EnhancementDefinition] = []
    for detachment_id, keyword, records in _DETACHMENTS:
        detachment = by_id[detachment_id]
        disposition = detachment.force_disposition_id
        if disposition is None:
            raise CanonicalCatalogPackageError("Mono-god Detachment lacks its force disposition.")
        prices = {row.enhancement_id: row for row in detachment.enhancements}
        if prices.keys() != {name for name, _, _ in records}:
            raise CanonicalCatalogPackageError("Mono-god Enhancement source identity drifted.")
        for name, canonical_id, monster in records:
            row = prices[name]
            enhancements.append(
                EnhancementDefinition(
                    enhancement_id=canonical_id,
                    name=row.name,
                    source_id=row.source_id,
                    points=row.points,
                    target_required_keywords=(keyword, "MONSTER") if monster else (keyword,),
                    target_required_faction_keywords=(source.LEGIONES_DAEMONICA,),
                )
            )
        definitions.append(
            DetachmentDefinition(
                detachment_id=detachment_id,
                canonical_detachment_id=detachment_id,
                name=detachment.name,
                faction_id="chaos-daemons",
                detachment_point_cost=detachment.detachment_point_cost,
                unit_datasheet_ids=tuple(sheet.datasheet_id for sheet in sheets),
                force_disposition_ids=(disposition,),
                source_ids=(detachment.source_id, source.OFFICIAL_PACK_SOURCE_ID),
                enhancement_ids=tuple(canonical_id for _, canonical_id, _ in records),
            )
        )
    package_id = replace(
        base.package_id, package_name="chaos-daemons-mono-god", version="2026-09-v1.2-mfm-1.6"
    )
    return replace(
        base,
        package_id=package_id,
        catalog_version=replace(base.catalog_version, version_id=package_id.version),
        source_artifacts=(
            *base.source_artifacts,
            SourceArtifactHash(_ARTIFACT, sha256(raw).hexdigest()),
        ),
        army_catalog=replace(
            original,
            catalog_id="chaos-daemons-mono-god-v995-mfm-1.6",
            source_package_id=package_id.stable_identity(),
            datasheets=sheets,
            wargear=(*original.wargear, *components.wargear),
            detachments=tuple(definitions),
            enhancements=tuple(enhancements),
            stratagems=(),
            source_ids=tuple(sorted((*original.source_ids, source.OFFICIAL_PACK_SOURCE_ID))),
            model_keyword_assignments=(
                *original.model_keyword_assignments,
                *components.model_keyword_assignments,
            ),
        ),
        model_geometries=(*base.model_geometries, *extra.model_geometries),
        diagnostics=(*base.diagnostics, *extra.diagnostics),
    )
