"""December EC Chaos Rhino with the reviewed v1008 card and provisional kit geometry."""

import hashlib
import json
from dataclasses import replace
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor, DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

RHINO = "000004093"
MODEL = f"{RHINO}:chaos-rhino"
SOURCE = "faction-app:emperors-children:datasheet:chaos-rhino"
_AUDIT = "380214bd63fe7c66d727a399e8864966fcca622fa516d4d337a9fcca4c62f89e"
_CATALOG = "bca2213fd0528ab21ad75073fa458fc28126539c49e589b29f704b25cd2ff5b1"


def _artifact(name: str, digest: str) -> bytes:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], f"december_2026/{name}.json")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise FactionSourceError("EC transport observation or catalog bytes drifted.")
    return raw


@cache
def source_audit() -> FactionSourceAudit:
    return validate_faction_source_audit_bytes(_artifact("ec-rhino", _AUDIT))


@cache
def advance_disembark_grant() -> DatasheetAbilityDescriptor:
    payload = json.loads(_artifact("ec-rhino-catalog", _CATALOG))
    sheet = DatasheetDefinition.from_payload(payload["datasheet"])
    return next(
        a
        for a in sheet.abilities
        if a.ability_id == f"{RHINO}:assault-vehicle" and a.source_id == SOURCE
    )


def with_rhino(base: ArmyCatalog) -> tuple[ArmyCatalog, ModelGeometryCatalogRecord]:
    """Use only the Chaos Rhino kit with its raised launcher development geometry."""
    faction_source_package_from_audit(
        source_audit(), package_name="reviewed-december-v1008-ec-rhino"
    )
    payload = json.loads(_artifact("ec-rhino-catalog", _CATALOG))
    sheet = DatasheetDefinition.from_payload(payload["datasheet"])
    geometry = ModelGeometryCatalogRecord.from_payload(payload["geometry"])
    if (
        sheet.datasheet_id != RHINO
        or SOURCE not in sheet.source_ids
        or geometry.model_profile_id != MODEL
    ):
        raise FactionSourceError("EC Rhino identity or geometry drifted.")
    return replace(
        base,
        catalog_id=f"{base.catalog_id}-rhino",
        datasheets=(*base.datasheets, sheet),
        wargear=(*base.wargear, *(Wargear.from_payload(row) for row in payload["wargear"])),
        source_ids=(*base.source_ids, SOURCE),
    ), geometry
