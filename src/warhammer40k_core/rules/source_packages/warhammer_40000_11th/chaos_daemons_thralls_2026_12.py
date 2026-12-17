"""Solo Shadow Legion Sorcerer for the ordinary December catalogs.

Only the solo CSM profile is admitted. None of its allowed CSM bodyguards is
in this catalog. Descriptor-only abilities are not a claim of combat support.
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.mfm_source import MfmUnitRecord
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import mfm_2026_12

SORCERER_ID = "000000938"
SOURCE_ID = "40k-app:v1008:chaos-space-marines:sorcerer"
_DIGEST = "9eb976b914b4544cf312bfe1ebfe856bb9efcdc6bb7c3f923493a9c3936d8055"


def _verified_bytes() -> bytes:
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "december_2026/shadow-legion-thralls.json"
    )
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("Shadow Legion CSM supplement changed.")
    return raw


def reviewed_text() -> str:
    text = json.loads(_verified_bytes())["evidence"]["operative_text"]
    if not isinstance(text, str) or not text:
        raise SourcePackageArtifactError("Sorcerer requires its complete reviewed rules text.")
    return text


@cache
def component() -> tuple[
    DatasheetDefinition, tuple[Wargear, ...], ModelGeometryCatalogRecord, MfmUnitRecord
]:
    data = json.loads(_verified_bytes())
    return (
        DatasheetDefinition.from_payload(data["datasheet"]),
        tuple(Wargear.from_payload(w) for w in data["wargear"]),
        ModelGeometryCatalogRecord.from_payload(data["geometry"]),
        MfmUnitRecord.from_payload(data["cost"]),
    )


@cache
def thralls_catalog() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Keep the existing isolated fixture identity over the ordinary loaded profiles."""
    catalog, geometry = mfm_2026_12.roster_catalog("monster-mash")
    return replace(
        catalog, catalog_id="core-v2:chaos-daemons:shadow-legion-thralls:v1008"
    ), geometry
