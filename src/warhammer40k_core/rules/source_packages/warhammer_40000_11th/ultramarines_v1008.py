"""December Kaius and the four in-scope Support recipients, for roster and setup."""

import json
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

_DIGEST = "428ab92d3bb6ba0ec3409a5d175a173aed5b94bcbb2858689beca6916ecb16d1"


def _load(raw: bytes) -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("Kaius stock digest mismatch.")
    data = json.loads(raw)
    source = mfm_2026_12.roster_prices("space-marines").faction_by_id("space-marines")
    if data["version"] != 1 or data["unit"] != source.unit_by_id("kaius-konorius").source_id:
        raise SourcePackageArtifactError("Kaius stock price source mismatch.")
    catalog = ArmyCatalog.from_payload(data["catalog"])
    geometries = tuple(ModelGeometryCatalogRecord.from_payload(g) for g in data["geometries"])
    profiles = {p.model_profile_id for sheet in catalog.datasheets for p in sheet.model_profiles}
    if len(geometries) != len(profiles) or {g.model_profile_id for g in geometries} != profiles:
        raise SourcePackageArtifactError("Kaius stock geometry mismatch.")
    return catalog, geometries


def kaius_stock() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """The card's reciprocal matched-play links exclude the out-of-scope fifth MFM target."""
    return _load(
        package_artifact_bytes(__name__.rpartition(".")[0], "december_2026/kaius-stock.json")
    )
