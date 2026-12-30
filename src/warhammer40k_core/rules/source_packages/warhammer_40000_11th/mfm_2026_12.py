"""Hash-bound December MFM and the reviewed roster-specific catalogs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.mfm_source import MfmLeaderAllowance, MfmSourcePackage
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
    "army-list-vehicle-zerkers": "ef96ae62b226f609ff4c3495df4e51ec0064fa827791f7c8106477c350a12da1",
    "army-list-monster-mash": "644ebd1c6df29f1d8442a850f7b653f5e9a0a02599932cce74077d08497cafb7",
}
_DIGESTS = {
    "mfm-excluded-links": "2d7dbfe764c0d625148ee688d784f01da596d801cdffb521e498a8d81fb46f5e",
    "mfm-price-exclusions": "3f19f12285a964fdf9339763e5f43cb7a7550674f32e7bd7f28854a331287ce6",
    "mfm-stock-prices": "6a55ba20c8566303e630cffdf76fa930f91d9d0c60d294734585041edfbabeeb",
    "we-cult": "c85a0abf6fb8d6880809062476bf532a45c8fbf4bd681cd77ee2469e280068ab",
    "we-vehicles": "8681231d0f5be43b5dda6d6d8f43a48474d774bc879a0551907c3d42969ba31a",
    "observations": "26ffe59ab4e1aaba58353f83526516606ed84a3996961758a4e8c21dac8c5679",
    "mfm": "b5aad50a572784fe23bf6b455743fbdeddd2c730cf983ec885e286228d71ef53",
    "anvanth-11th": "016e2286ca7a12d7c60cd77f77e33e4080a487cf0eca167ace569d457c41c083",
    "berzerkers": "d297bc92505c92de39f63d67de236c9ac981745f87bc63976c0e029b024808f0",
    "court-of-slaughter": "dbaa0b579be26861536e023bf971130bacb4c52c286c422e6ac9bc66e5bdf51b",
    "cavalcade-shadow-bloodthirster": (
        "4b4a1002440dd0caaa279e350d2b8c01e4a286dbe10bc52efc64c94f1cd41c16"
    ),
    "vehicle-zerkers": "5924c5e0cfe963db607b9897939cf2811b91e15d96ddbecc4f2d1c96cf252605",
    "monster-mash": "a4608f80565a99eb010fa625ceb0d8e58ba640143ff2aa97f3b3287918539893",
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
def _stock_prices() -> MfmSourcePackage:
    """Only the reviewed stock price rows, separate from tournament admission."""
    stock = MfmSourcePackage.from_payload(json.loads(_read("mfm-stock-prices")))
    primary = source_package()
    if replace(stock, factions=primary.factions) != primary or {
        f.faction_id for f in primary.factions
    }.intersection(f.faction_id for f in stock.factions):
        raise SourcePackageArtifactError("Stock price authority differs or overlaps.")
    return stock


def roster_prices(faction_id: str) -> MfmSourcePackage:
    """Resolve a December ledger by stable faction ID, never by its display label."""
    primary = source_package()
    if any(f.faction_id == faction_id for f in primary.factions):
        return primary
    stock = _stock_prices()
    stock.faction_by_id(faction_id)
    return stock


@cache
def roster_catalog(
    name: str, *, detachment_id: str | None = None
) -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Only admitted geometry records are present. Mustering does not establish fieldability."""
    if "army-list-" + name not in _ROSTER_DIGESTS:
        raise SourcePackageArtifactError("A roster catalog is required.")
    if detachment_id is not None:
        from . import world_eaters_butchers_v1008 as butchers
        from .aeldari_twilight_v1008 import DETACHMENT as TWILIGHT
        from .aeldari_twilight_v1008 import with_twilight_flickers
        from .world_eaters_daemonkin_v1008 import DETACHMENT, with_daemonkin
        from .world_eaters_helbrute_v1008 import with_warband

        supplements = {
            ("berzerkers", "berzerker-warband"): with_warband,
            ("vehicle-zerkers", "berzerker-warband"): with_warband,
            ("berzerkers", butchers.DETACHMENT): butchers.with_butchers,
            ("vehicle-zerkers", butchers.DETACHMENT): butchers.with_butchers,
            ("berzerkers", DETACHMENT): with_daemonkin,
            ("vehicle-zerkers", DETACHMENT): with_daemonkin,
            ("anvanth-11th", TWILIGHT): with_twilight_flickers,
        }
        compose = supplements.get((name, detachment_id))
        if compose is None:
            raise SourcePackageArtifactError("No December detachment supplement for this roster.")
        return compose(roster_catalog(name))
    original = retained_roster_catalog(name)
    if name == "court-of-slaughter":
        from .ec_rhino_v1008 import with_rhino

        catalog, hull = with_rhino(original[0])
        return catalog, (*original[1], hull)
    if name in {"monster-mash", "cavalcade-shadow-bloodthirster"}:
        from .chaos_daemons_admission_v1008 import with_reviewed_daemons

        return with_reviewed_daemons(original)
    return original


@cache
def retained_roster_catalog(
    name: str,
) -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Load the pinned roster before extensions, including for isolated fixture composition."""
    if "army-list-" + name not in _ROSTER_DIGESTS:
        raise SourcePackageArtifactError("A roster catalog is required.")
    faction_package()
    if name == "vehicle-zerkers":
        vehicle_package()
    payload = json.loads(_read(name))
    catalog = ArmyCatalog.from_payload(payload["catalog"])
    if name in {"berzerkers", "vehicle-zerkers"}:
        from .world_eaters_cult_of_blood_v1008 import with_cult_of_blood

        catalog = with_cult_of_blood(catalog)
    return catalog, tuple(ModelGeometryCatalogRecord.from_payload(g) for g in payload["geometries"])


@cache
def source_audit() -> FactionSourceAudit:
    return validate_faction_source_audit_bytes(_read("observations"))


@cache
def faction_package() -> RuleSourcePackage:
    """Resolve the exact 56 observations against the live authority registry."""
    audit = source_audit()
    return faction_source_package_from_audit(audit, package_name=FACTION_PACKAGE_NAME)


@cache
def cult_audit() -> FactionSourceAudit:
    return validate_faction_source_audit_bytes(_read("we-cult"))


@cache
def cult_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        cult_audit(), package_name="reviewed-december-v1008-we-cult"
    )


@cache
def vehicle_audit() -> FactionSourceAudit:
    return validate_faction_source_audit_bytes(_read("we-vehicles"))


@cache
def vehicle_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        vehicle_audit(), package_name="reviewed-december-v1008-we-vehicles"
    )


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


@cache
def _price_exclusions() -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
    """Explicit December price sections and overrides missing from the primary grids."""
    data: dict[str, list[list[str]]] = json.loads(_read("mfm-price-exclusions"))
    if type(data) is not dict or set(data) != {"records", "detachments"}:
        raise SourcePackageArtifactError("Invalid December price exclusions.")
    registered = {
        unit.source_id: faction.source_id
        for faction in _stock_prices().factions
        for unit in faction.units
    }
    records: set[str] = set()
    overrides: set[tuple[str, str]] = set()
    for key, marker in (("records", ":unit:"), ("detachments", ":detachment:")):
        if type(data[key]) is not list or not data[key]:
            raise SourcePackageArtifactError("Missing December price exclusions.")
        for row in data[key]:
            if type(row) is not list or len(row) != 2 or not all(type(item) is str for item in row):
                raise SourcePackageArtifactError("Invalid December price exclusion row.")
            primary, other = row
            if primary not in registered or not other.startswith(registered[primary] + marker):
                raise SourcePackageArtifactError("December price exclusion source mismatch.")
            if key == "records":
                records.add(other)
            else:
                overrides.add((primary, other.rsplit(":", 1)[1]))
    if len(records) != len(data["records"]) or len(overrides) != len(data["detachments"]):
        raise SourcePackageArtifactError("Duplicate December price exclusion.")
    return frozenset(records), frozenset(overrides)


def requires_explicit_price_record(faction_source_id: str, record_id: str) -> bool:
    return f"{faction_source_id}:unit:{record_id}" in _price_exclusions()[0]


def requires_detachment_price(unit_source_id: str, detachment_ids: tuple[str, ...]) -> bool:
    overrides = _price_exclusions()[1]
    return any((unit_source_id, choice) in overrides for choice in detachment_ids)


@cache
def _excluded_links() -> dict[str, tuple[tuple[str, ...], str]]:
    """Bind reviewed out-of-scope edges to the original ordered MFM recipient IDs."""
    rows = json.loads(_read("mfm-excluded-links"))
    result: dict[str, tuple[tuple[str, ...], str]] = {}
    for source_id, row in rows.items():
        ids = tuple(row["ids"])
        excluded = row["excluded"]
        if ids.count(excluded) != 1 or len(ids) < 2:
            raise SourcePackageArtifactError("Invalid December attachment exclusion.")
        result[source_id] = (ids, excluded)
    return result


def matched_play_bodyguard_ids(allowance: MfmLeaderAllowance) -> tuple[str, ...]:
    """Keep the complete pricing record while projecting its matched-play links."""
    review = _excluded_links().get(allowance.source_id)
    if review is None:
        return allowance.allowed_bodyguard_unit_ids
    expected, excluded = review
    if allowance.allowed_bodyguard_unit_ids != expected:
        raise SourcePackageArtifactError("Reviewed December attachment targets changed.")
    return tuple(unit_id for unit_id in expected if unit_id != excluded)
