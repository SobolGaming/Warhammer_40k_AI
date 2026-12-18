"""Opt-in December Pact of Blood muster. The two exercise exports remain immutable."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import event_companion_2026_12, mfm_2026_12

DETACHMENT = "khorne-daemonkin"
DISCIPLE = "disciple-of-khorne"
LORD = "000002625"
ALLIES = ("000004104", "000004105", "000004106", "000004107", "000004108")
FACTION = "world-eaters"
KEYWORD = "BLOOD LEGIONS"
_AUDIT = "2b963dfd4d7e554fd911c3c5f38cb8c2b7e5b5d068b5059eb3a56faf21b12f22"
_COMPONENTS = "3a5907b31cc9b7200d62c5d22efcbc798dcafc0ca3ca20d78ff56a79a6afd3f4"
_PACKAGE = __name__.rpartition(".")[0]
_OWNER = "faction-app:blood-legions"
type Catalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]


@cache
def source_audit() -> FactionSourceAudit:
    raw = package_artifact_bytes(_PACKAGE, "december_2026/blood-legions-v1008.json")
    if sha256(raw).hexdigest() != _AUDIT:
        raise FactionSourceError("December Pact of Blood observation bytes drifted.")
    return validate_faction_source_audit_bytes(raw)


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        source_audit(), package_name="december-v1008-blood-legions"
    )


def _with_native_bearer(base: Catalog) -> Catalog:
    """Include the exact Lord and his required native bodyguards on the vehicle base."""
    catalog, geometry = base
    native, records = mfm_2026_12.roster_catalog("berzerkers")
    lord = native.datasheet_by_id(LORD)
    targets = {
        t.bodyguard_datasheet_id for grant in lord.attachment_eligibilities for t in grant.targets
    }
    missing = ({LORD} | targets) - {s.datasheet_id for s in catalog.datasheets}
    if not missing:
        return base
    sheets = tuple(native.datasheet_by_id(uid) for uid in sorted(missing))
    gear = {
        wid for s in sheets for option in s.wargear_options for wid in option.allowed_wargear_ids
    }
    profiles = {m.model_profile_id for s in sheets for m in s.model_profiles}
    return replace(
        catalog,
        datasheets=catalog.datasheets + sheets,
        wargear=catalog.wargear + tuple(w for w in native.wargear if w.wargear_id in gear),
    ), geometry + tuple(g for g in records if g.model_profile_id in profiles)


def with_daemonkin(base: Catalog) -> Catalog:
    """Compose verified mustering records only. No Blood Tithe execution is registered."""
    package = faction_package()
    raw = package_artifact_bytes(_PACKAGE, "december_2026/blood-legions-catalog-v1008.json")
    if sha256(raw).hexdigest() != _COMPONENTS:
        raise SourcePackageArtifactError("December Blood Legions catalog bytes drifted.")
    data = json.loads(raw)
    pages = {p.source_id: "v1008:sha256:" + p.capture_sha256 for p in source_audit().observations}
    permission = pages[f"{_OWNER}:detachment:{DETACHMENT}"]
    pact = pages[f"{_OWNER}:army-rules"]
    if (data["audit_sha256"], data["companion_sha256"], data["permission"], data["pact"]) != (
        _AUDIT,
        event_companion_2026_12.PDF,
        permission,
        pact,
    ):
        raise SourcePackageArtifactError("December Pact of Blood source binding drifted.")
    sheets = tuple(DatasheetDefinition.from_payload(s) for s in data["sheets"])
    gear = tuple(Wargear.from_payload(w) for w in data["gear"])
    records = tuple(ModelGeometryCatalogRecord.from_payload(g) for g in data["geometry"])
    faction = mfm_2026_12.source_package().faction_by_id(FACTION)
    if tuple(s.datasheet_id for s in sheets) != ALLIES:
        raise SourcePackageArtifactError("Blood Legions membership drifted.")
    for sheet in sheets:
        (page,) = (key for key in sheet.source_ids if key.startswith(_OWNER + ":datasheet:"))
        price = faction.unit_by_record_id("blood-legions-" + page.rsplit(":", 1)[1])
        if sheet.keywords.faction_keywords != (KEYWORD,) or set(sheet.source_ids) != {
            page,
            pages[page],
            price.source_id,
        }:
            raise SourcePackageArtifactError("December Blood Legions ownership drifted.")
    (card,) = (d for d in faction.detachments if d.detachment_id == DETACHMENT)
    paid = faction.enhancement_by_id(DISCIPLE)
    if (
        card.detachment_point_cost != 2
        or card.force_disposition_id != "reconnaissance"
        or paid not in card.enhancements
        or paid.points != 15
        or paid.leader_allowance is None
        or paid.leader_allowance.allowed_bodyguard_unit_ids != ("bloodcrushers", "flesh-hounds")
    ):
        raise SourcePackageArtifactError("December Disciple permission drifted.")
    enhancement = EnhancementDefinition(
        DISCIPLE,
        paid.name,
        paid.source_id,
        points=paid.points,
        target_required_keywords=("LORD ON JUGGERNAUT",),
    )
    detachment = DetachmentDefinition(
        DETACHMENT,
        card.name,
        FACTION,
        DETACHMENT,
        detachment_point_cost=card.detachment_point_cost,
        force_disposition_ids=(card.force_disposition_id,),
        rule_source_ids=(permission,),
        unit_datasheet_ids=(*ALLIES, LORD),
        enhancement_ids=(DISCIPLE,),
        source_ids=(card.source_id,),
    )
    owner = FactionDefinition("blood-legions", "Blood Legions", (KEYWORD,), source_ids=(pact,))
    catalog, geometry = _with_native_bearer(base)
    return replace(
        catalog,
        catalog_id=catalog.catalog_id + ":khorne-daemonkin:v1008",
        factions=(*catalog.factions, owner),
        datasheets=catalog.datasheets + sheets,
        wargear=catalog.wargear + gear,
        detachments=(*catalog.detachments, detachment),
        enhancements=(*catalog.enhancements, enhancement),
        source_ids=tuple(
            sorted(set(catalog.source_ids).union(package.evidence_required_source_ids))
        ),
    ), geometry + records
