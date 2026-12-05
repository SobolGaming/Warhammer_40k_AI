"""September Stratagem metadata for the two v995 Daemons roster catalogs."""

from dataclasses import replace
from functools import cache
from hashlib import sha256
from typing import Final

import msgspec

from warhammer40k_core.rules.catalog_package import (
    CanonicalCatalogPackage,
    CanonicalCatalogPackageError,
)
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

from . import chaos_daemons_cavalcade_2026_11, chaos_daemons_monster_mash_2026_11

ARTIFACT_NAME: Final = "chaos_daemons_v995_stratagem_correction.json"
ARTIFACT_SHA256: Final = "fa7432afcb4ca3bebd1631dca31d58414d0d8aa85996870d87db1e001c82b18a"
SCHEMA_VERSION: Final = "chaos-daemons-v995-stratagem-correction-v1"
OFFICIAL_PACK_SOURCE_ID: Final = "gw-11e-chaos-daemons-faction-pack-2026-09-v1.2"
OFFICIAL_PACK_SHA256: Final = "de3f7c0319fa96530dfa687a516668cf7e52dc9d5a87954c44c7e38842569075"
_VERSION_SUFFIX: Final = "sept-stratagem-correction-v1"


class StratagemMetadata(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    command_point_cost: int
    timing_tags: tuple[str, ...]


class StratagemCorrection(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    detachment_id: str
    stratagem_id: str
    source_id: str
    before: StratagemMetadata
    after: StratagemMetadata


class CorrectionArtifact(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    schema_version: str
    official_pack_source_id: str
    official_pack_sha256: str
    corrections: tuple[StratagemCorrection, ...]


@cache
def cavalcade_catalog_package() -> CanonicalCatalogPackage:
    return _correct_catalog(chaos_daemons_cavalcade_2026_11.catalog_package())


@cache
def monster_mash_catalog_package() -> CanonicalCatalogPackage:
    return _correct_catalog(chaos_daemons_monster_mash_2026_11.catalog_package())


@cache
def _correction_artifact() -> CorrectionArtifact:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], ARTIFACT_NAME)
    if sha256(raw).hexdigest() != ARTIFACT_SHA256:
        raise CanonicalCatalogPackageError("Daemons v995 Stratagem correction bytes drifted.")
    try:
        artifact = msgspec.json.decode(raw, type=CorrectionArtifact)
    except msgspec.DecodeError as exc:
        raise CanonicalCatalogPackageError("Daemons v995 Stratagem correction is invalid.") from exc
    if (
        artifact.schema_version != SCHEMA_VERSION
        or artifact.official_pack_source_id != OFFICIAL_PACK_SOURCE_ID
        or artifact.official_pack_sha256 != OFFICIAL_PACK_SHA256
    ):
        raise CanonicalCatalogPackageError("Daemons v995 Stratagem correction identity drifted.")
    return artifact


def _correct_catalog(retained: CanonicalCatalogPackage) -> CanonicalCatalogPackage:
    catalog = retained.army_catalog
    artifact = _correction_artifact()
    detachment_ids = {row.detachment_id for row in catalog.detachments}
    applicable = tuple(row for row in artifact.corrections if row.detachment_id in detachment_ids)
    corrections = {row.stratagem_id: row for row in applicable}
    observed = {
        row.stratagem_id: (
            row.source_id,
            StratagemMetadata(row.command_point_cost, row.timing_tags),
        )
        for row in catalog.stratagems
        if row.stratagem_id in corrections
    }
    expected = {row.stratagem_id: (row.source_id, row.before) for row in applicable}
    if len(corrections) != len(applicable) or not expected or observed != expected:
        raise CanonicalCatalogPackageError("Daemons v995 Stratagem correction preimage drifted.")

    package_id = replace(
        retained.package_id, version=f"{retained.package_id.version}-{_VERSION_SUFFIX}"
    )
    return replace(
        retained,
        package_id=package_id,
        catalog_version=replace(
            retained.catalog_version,
            version_id=f"{retained.catalog_version.version_id}-{_VERSION_SUFFIX}",
        ),
        army_catalog=replace(
            catalog,
            catalog_id=f"{catalog.catalog_id}-{_VERSION_SUFFIX}",
            source_package_id=package_id.stable_identity(),
            source_ids=tuple(sorted((*catalog.source_ids, OFFICIAL_PACK_SOURCE_ID))),
            stratagems=tuple(
                replace(
                    row,
                    command_point_cost=correction.after.command_point_cost,
                    timing_tags=correction.after.timing_tags,
                )
                if (correction := corrections.get(row.stratagem_id)) is not None
                else row
                for row in catalog.stratagems
            ),
        ),
        source_artifacts=(
            *retained.source_artifacts,
            SourceArtifactHash(OFFICIAL_PACK_SOURCE_ID, OFFICIAL_PACK_SHA256),
            SourceArtifactHash(ARTIFACT_NAME, ARTIFACT_SHA256),
        ),
    )
