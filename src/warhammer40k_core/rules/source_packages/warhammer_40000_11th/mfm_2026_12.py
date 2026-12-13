"""Hash-bound December MFM and the five reviewed roster-specific catalogs."""

from __future__ import annotations

import hashlib
import json
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.mfm_source import MfmSourcePackage
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

FACTION_PACKAGE_NAME = "reviewed-december-v1008-closed-faction-observations"
_ROSTER_DIGESTS = {
    "army-list-anvanth-11th": "eed858198951856c3dc03e2dd03a92a05cb8bc8c5e7e65cb4dc52ce01d14af4d",
    "army-list-berzerkers": "2f7050fc69700577474376cee416565783e2b6e7f9753d031adf10ed9fc9cc85",
    "army-list-cavalcade-shadow-bloodthirster": (
        "0aac7cc2b89088b147ba6dbef584d7052071c654a71e6d306d8a28bf9b0c354d"
    ),
    "army-list-court-of-slaughter": (
        "c500628faf24d5178f74b3b8e491747839f9704d824f7439f28d28a12d46510c"
    ),
    "army-list-monster-mash": "644ebd1c6df29f1d8442a850f7b653f5e9a0a02599932cce74077d08497cafb7",
}
_DIGESTS = {
    "observations": "f47d295b34f0ce51f977411550aa09d1b54114fcf209a539f7b95b3df5157250",
    "mfm": "b5aad50a572784fe23bf6b455743fbdeddd2c730cf983ec885e286228d71ef53",
    "anvanth-11th": "016e2286ca7a12d7c60cd77f77e33e4080a487cf0eca167ace569d457c41c083",
    "berzerkers": "b169eef3a7cc546f5c2dcaaa5401a198bf6dafd17b8d441195b10335713c6fff",
    "court-of-slaughter": "dbaa0b579be26861536e023bf971130bacb4c52c286c422e6ac9bc66e5bdf51b",
    "cavalcade-shadow-bloodthirster": (
        "b07f37e344b55f06913d07c56b9ec52c1ad33dc212ed413318c3b530a6acf127"
    ),
    "monster-mash": "de3e03e3919454e894513a5a2af3fa55d054670edf2f57e0536391c67162d1d0",
}


def _read(key: str) -> bytes:
    if key not in _DIGESTS:
        raise SourcePackageArtifactError("Unknown December source.")
    raw = package_artifact_bytes(__name__.rpartition(".")[0], f"december_2026/{key}.json")
    if hashlib.sha256(raw).hexdigest() != _DIGESTS[key]:
        raise SourcePackageArtifactError("December package byte mismatch.")
    return raw


@cache
def source_package() -> MfmSourcePackage:
    return MfmSourcePackage.from_payload(json.loads(_read("mfm")))


@cache
def roster_catalog(name: str) -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Only admitted geometry records are present. Mustering does not establish fieldability."""
    if name in {"mfm", "observations"}:
        raise SourcePackageArtifactError("A roster catalog is required.")
    faction_package()
    payload = json.loads(_read(name))
    return ArmyCatalog.from_payload(payload["catalog"]), tuple(
        ModelGeometryCatalogRecord.from_payload(g) for g in payload["geometries"]
    )


@cache
def source_audit() -> FactionSourceAudit:
    return validate_faction_source_audit_bytes(_read("observations"))


@cache
def faction_package() -> RuleSourcePackage:
    """Resolve the exact 45 observations against the live authority registry."""
    audit = source_audit()
    return faction_source_package_from_audit(audit, package_name=FACTION_PACKAGE_NAME)


def registered_observations(previous: FactionSourceAudit) -> RuleSourcePackage:
    """Resolve stable IDs under their single December owner, never under the old audit.

    A previous observation identifies the page only. Clause-specific producers
    still have to validate their fields against the registered source text.
    """
    current = source_audit()
    by_id = {r.source_id: r for r in current.observations}
    for prior in previous.observations:
        target = by_id.get(prior.source_id)
        if target is None or target.source_url != prior.source_url.replace(
            "/factions/", "/1008/factions/", 1
        ):
            raise FactionSourceError("Previous page is not in the reviewed December source set.")
    return faction_package()


def roster_bytes(name: str) -> bytes:
    """Read a reviewed player export paired with its versioned catalog."""
    key = "army-list-" + name
    if key not in _ROSTER_DIGESTS:
        raise SourcePackageArtifactError("No reviewed December player list.")
    raw = package_artifact_bytes(__name__.rpartition(".")[0], f"december_2026/{key}.json")
    if hashlib.sha256(raw).hexdigest() != _ROSTER_DIGESTS[key]:
        raise SourcePackageArtifactError("December player list drift.")
    return raw
