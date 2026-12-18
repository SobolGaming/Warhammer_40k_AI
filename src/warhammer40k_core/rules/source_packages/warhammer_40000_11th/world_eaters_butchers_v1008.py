"""Optional December World Eaters catalog. Admission does not qualify Bloody Fury."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    EnhancementSubtype,
)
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
from . import world_eaters_brazen_butchers_v995 as reference
from . import world_eaters_faction_pack_2026_09 as september

DETACHMENT = "butchers-of-khorne"
UNIT = "000002629"
SHEET = "faction-app:world-eaters:datasheet:chaos-terminators"
CARD = "faction-app:world-eaters:detachment:butchers-of-khorne"
_AUDIT = "bfa28481e1524486b8caf8406f13acf43527b33aa0d737a1748fe771d6df502d"
_COMPONENTS = "e80aad8a8abfc04797a2c3605b78471728524252af363b8fdd91e2f245208e8f"
_PACKAGE = __name__.rpartition(".")[0]
type Catalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]


@cache
def source_audit() -> FactionSourceAudit:
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-butchers-v1008.json")
    if sha256(raw).hexdigest() != _AUDIT:
        raise FactionSourceError("Butchers v1008 observation bytes drifted.")
    audit = validate_faction_source_audit_bytes(raw)
    if audit.app_version != "1008" or audit.selected_source_ids != (SHEET, CARD):
        raise FactionSourceError("Wrong Butchers source set.")
    return audit


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        source_audit(), package_name="december-v1008-we-butchers"
    )


def with_butchers(base: Catalog) -> Catalog:
    """Keep both named exercise catalogs immutable and the two source owners explicit."""
    if not any(
        base == mfm_2026_12.roster_catalog(name) for name in ("berzerkers", "vehicle-zerkers")
    ):
        raise SourcePackageArtifactError("Butchers requires a reviewed World Eaters roster.")
    package = faction_package()
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-butchers-catalog-v1008.json")
    if sha256(raw).hexdigest() != _COMPONENTS:
        raise SourcePackageArtifactError("Butchers component bytes drifted.")
    data = json.loads(raw)
    if (data["audit_sha256"], data["companion_sha256"]) != (_AUDIT, event_companion_2026_12.PDF):
        raise SourcePackageArtifactError("Butchers provenance drifted.")
    catalog, geometry = base
    sheet = DatasheetDefinition.from_payload(data["sheet"])
    gear = tuple(Wargear.from_payload(w) for w in data["gear"])
    profiles = tuple(ModelGeometryCatalogRecord.from_payload(row) for row in data["models"])
    faction = mfm_2026_12.source_package().faction_by_id("world-eaters")
    cost = faction.unit_by_record_id("units-chaos-terminators")
    (row,) = (d for d in faction.detachments if d.detachment_id == DETACHMENT)
    unit_page, card = source_audit().observations
    if (
        sheet.datasheet_id != UNIT
        or sheet.keywords.faction_keywords != ("WORLD EATERS",)
        or set(sheet.source_ids)
        != {SHEET, "v1008:sha256:" + unit_page.capture_sha256, cost.source_id}
        or row.detachment_point_cost != 1
        or row.force_disposition_id != "take-and-hold"
        or not all(x.is_upgrade for x in row.enhancements)
        or {x.enhancement_id: x.points for x in row.enhancements}
        != {"gore-stained-veterans": 20, "sanctified-in-slaughter": 15}
    ):
        raise SourcePackageArtifactError("December Butchers unit, owner or price drifted.")
    upgrades = tuple(
        EnhancementDefinition(
            x.enhancement_id,
            x.name,
            x.source_id,
            points=x.points,
            subtypes=(EnhancementSubtype.UPGRADE,),
            target_required_keywords=("TERMINATOR SQUAD",),
            target_required_faction_keywords=("WORLD EATERS",),
        )
        for x in row.enhancements
    )
    # The card and MFM above own the December selection. Keep the existing p. 3
    # hook identities without importing the October upgrade definitions or prices.
    cards = reference.STRATAGEMS_BY_DETACHMENT[DETACHMENT]
    detachment = DetachmentDefinition(
        DETACHMENT,
        row.name,
        "world-eaters",
        DETACHMENT,
        detachment_point_cost=row.detachment_point_cost,
        force_disposition_ids=(row.force_disposition_id,),
        rule_source_ids=(september.ADAMANTINE_AVALANCHE_SOURCE_ID,),
        unit_datasheet_ids=tuple(
            s.datasheet_id
            for s in (*catalog.datasheets, sheet)
            if "WORLD EATERS" in s.keywords.faction_keywords
        ),
        enhancement_ids=tuple(x.enhancement_id for x in upgrades),
        stratagem_ids=tuple(x.stratagem_id for x in cards),
        source_ids=(CARD, "v1008:sha256:" + card.capture_sha256, row.source_id),
    )
    return replace(
        catalog,
        catalog_id=catalog.catalog_id + ":butchers:v1008",
        datasheets=(*catalog.datasheets, sheet),
        wargear=(*catalog.wargear, *gear),
        enhancements=(*catalog.enhancements, *upgrades),
        stratagems=(*catalog.stratagems, *cards),
        detachments=(*catalog.detachments, detachment),
        source_ids=tuple(
            sorted(set(catalog.source_ids).union(package.evidence_required_source_ids))
        ),
    ), (*geometry, *profiles)
