"""Optional December World Eaters Master of Executions. Admission and attachment only."""

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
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

SHEET = "faction-app:world-eaters:datasheet:master-of-executions"
UNIT = "000002626"
ROW = SHEET + ":app-data-1008"
_AUDIT = "52f7d4e37a56e4de21deaa05731cbc2bb517afcdab431e894fb86e712999fb3a"
_COMPONENT = "1525642b917872c65eea1cd8c508828c44566f6fb26c131c15bad3de15490c53"
_PACKAGE = __name__.rpartition(".")[0]
type Catalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]


@cache
def source_audit() -> FactionSourceAudit:
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-master-v1008.json")
    if sha256(raw).hexdigest() != _AUDIT:
        raise FactionSourceError("Master of Executions observation drifted.")
    audit = validate_faction_source_audit_bytes(raw)
    if audit.app_version != "1008" or audit.selected_source_ids != (SHEET,):
        raise FactionSourceError("Unexpected Master of Executions source set.")
    return audit


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(
        source_audit(), package_name="december-v1008-we-master-of-executions"
    )


def with_master(base: Catalog) -> Catalog:
    """Extend only the two opt-in rosters. The unit is a native World Eaters leader."""
    if not any(base == mfm_2026_12.roster_catalog(n) for n in ("berzerkers", "vehicle-zerkers")):
        raise SourcePackageArtifactError("Master of Executions requires a World Eaters roster.")
    package = faction_package()
    raw = package_artifact_bytes(_PACKAGE, "december_2026/we-master-catalog-v1008.json")
    if sha256(raw).hexdigest() != _COMPONENT:
        raise SourcePackageArtifactError("Master of Executions component drifted.")
    data = json.loads(raw)
    if (data["audit_sha256"], data["companion_sha256"]) != (_AUDIT, event_companion_2026_12.PDF):
        raise SourcePackageArtifactError("Master of Executions source binding drifted.")
    sheet = DatasheetDefinition.from_payload(data["sheet"])
    gear = tuple(Wargear.from_payload(w) for w in data["gear"])
    (model,) = (ModelGeometryCatalogRecord.from_payload(x) for x in data["models"])
    validate_sheet(sheet, model, source_audit())
    catalog, geometry = base
    return replace(
        catalog,
        catalog_id=catalog.catalog_id + ":master-of-executions:v1008",
        datasheets=(*catalog.datasheets, sheet),
        wargear=(*catalog.wargear, *gear),
        source_ids=tuple(
            sorted(set(catalog.source_ids).union(package.evidence_required_source_ids))
        ),
    ), (*geometry, model)


def validate_sheet(
    sheet: DatasheetDefinition, model: ModelGeometryCatalogRecord, audit: FactionSourceAudit
) -> None:
    (page,) = audit.observations
    price = (
        mfm_2026_12.source_package()
        .faction_by_id("world-eaters")
        .unit_by_record_id("units-master-of-executions")
    )
    leader = price.leader_allowance
    (target,) = sheet.attachment_eligibilities[0].targets
    (cost,) = price.cost_bracket_for_unit_number(1).rows
    if (
        page.source_id != SHEET
        or page.observation_id != ROW
        or page.app_version != "1008"
        or sheet.datasheet_id != UNIT
        or sheet.keywords.faction_keywords != ("WORLD EATERS",)
        or set(sheet.source_ids) != {SHEET, "v1008:sha256:" + page.capture_sha256, price.source_id}
        or (cost.model_count, cost.points) != (1, 60)
        or leader is None
        or leader.allowed_bodyguard_unit_ids != ("khorne-berzerkers",)
        or target.bodyguard_datasheet_id != "000002627"
        or set(target.source_ids)
        != {SHEET, "v1008:sha256:" + page.capture_sha256, leader.source_id}
        or model.model_profile_id != UNIT + ":master-of-executions"
    ):
        raise SourcePackageArtifactError(
            "Master of Executions owner, source, price or bodyguard mismatch."
        )
