"""Reviewed December Daemon profiles and the solo Shadow Legion Sorcerer.

The stock Blue bodyguard is a muster component. Its replacement models and
Fight ability have separate gameplay requirements. Geometry retains the
owner's provisional estimates, including the diameter of the Large Flying Base.
"""

from __future__ import annotations

import json
from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor, DatasheetDefinition
from warhammer40k_core.core.faction import ArmyRuleDefinition, FactionDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_december as prince
from . import chaos_daemons_great_unclean_v1008 as unclean
from . import chaos_daemons_hellflayers_v1008 as chariots
from . import chaos_daemons_sources_v1008 as sources
from . import chaos_daemons_thralls_2026_12 as thralls
from . import shadow_legion_allies_v1008

_PROFILES = "c3f856aae4bedf6c9aa3d2ac1a9df9598434a8f628f51b6421d53b0582b70688"

type RosterCatalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]

_GNARLMAW_PAGE = "faction-app:chaos-daemons:datasheet:feculent-gnarlmaw"
_GNARLMAW_DATASHEET = "000001470"
GNARLMAW_CATALOG_IDS = (
    "core-v2:chaos-daemons-monster-mash:2026-11-v995",
    "core-v2:chaos-daemons-cavalcade:2026-11-v995",
)
DISEASED_COVER_SOURCE_ID = "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:diseased-cover"
DISEASED_COVER_IR_HASH = "6538bc40ea26688aa278ec2fb0177928993bb2f982dd78437e04ac212493f1f8"


def component_package_id(page: str, datasheet_id: str) -> str:
    """Require both the registered page and physical datasheet ID for singleton audits."""
    for expected_page, expected_id, audit_id in (
        (
            "faction-app:chaos-daemons:datasheet:hellflayers",
            "000001144",
            sources.HELLFLAYERS_ID,
        ),
        (
            "faction-app:chaos-daemons:datasheet:beasts-of-nurgle",
            "000001134",
            "december-v1008-daemons-beasts-of-nurgle-2026-12-16",
        ),
        (
            "faction-app:chaos-daemons:datasheet:pink-horrors",
            "000002584",
            "december-v1008-daemons-pink-horrors-2026-12-16",
        ),
    ):
        if page == expected_page and datasheet_id == expected_id:
            return audit_id
        if page == expected_page or datasheet_id == expected_id:
            raise SourcePackageArtifactError("Daemon page and datasheet must match.")
    if page == _GNARLMAW_PAGE and datasheet_id == _GNARLMAW_DATASHEET:
        return sources.GNARLMAW_ID
    if page == _GNARLMAW_PAGE or datasheet_id == _GNARLMAW_DATASHEET:
        raise SourcePackageArtifactError("Gnarlmaw page and datasheet must match.")
    return sources.BOUNDED_ID


@cache
def expanded_catalog() -> RosterCatalog:
    from .mfm_2026_12 import retained_roster_catalog

    base, geometry = retained_roster_catalog("monster-mash")
    package = sources.source_package(sources.BOUNDED_ID)
    catalog = package.source_catalog
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "december_2026/daemons-reviewed-profiles.json"
    )
    if sha256(raw).hexdigest() != _PROFILES:
        raise SourcePackageArtifactError("Reviewed December Daemon components changed.")
    data = json.loads(raw)
    sheets: list[DatasheetDefinition] = []
    gear: list[Wargear] = []
    footprints: list[ModelGeometryCatalogRecord] = []
    for row in data["components"]:
        sheet = DatasheetDefinition.from_payload(row["datasheet"])
        (source_id,) = sheet.source_ids
        page = row["source_id"]
        slug = page.removeprefix("faction-app:chaos-daemons:datasheet:")
        if source_id != "40k-app:v1008:chaos-daemons:" + slug:
            raise SourcePackageArtifactError("Daemon profile does not own its source page.")
        package_id = component_package_id(page, sheet.datasheet_id)
        row_catalog = (
            catalog
            if package_id == sources.BOUNDED_ID
            else sources.source_package(package_id).source_catalog
        )
        text = row_catalog.source_text_by_id(page).raw_text
        for ability in sheet.abilities:
            if ability.ability_id.startswith(sheet.datasheet_id + ":") and (
                ability.source_id != source_id + ":" + ability.ability_id
                or ability.effect_description not in text
            ):
                raise SourcePackageArtifactError("Daemon ability does not match the reviewed page.")
        if sheet.datasheet_id == "000001649":
            from .chaos_daemons_syllesske_v1008 import bind_prince

            sheet = bind_prince(sheet)
        if sheet.datasheet_id == "000002583":
            from warhammer40k_core.core.datasheet import CatalogAbilitySupport

            (sacrifice,) = (
                a for a in sheet.abilities if a.ability_id == "000002583:exploding-horrors"
            )
            if (
                sacrifice.support is not CatalogAbilitySupport.UNSUPPORTED
                or sha256(sacrifice.effect_description.encode()).hexdigest()
                != "4f0ad1119f772845fb10beba3df93a9b39e7abfbf8087a20fa93d89acffe3e2c"
            ):
                raise SourcePackageArtifactError(
                    "Reviewed selected-to-fight model sacrifice changed."
                )
            sheet = replace(
                sheet,
                abilities=tuple(
                    replace(a, support=CatalogAbilitySupport.DESCRIPTOR_ONLY)
                    if a == sacrifice
                    else a
                    for a in sheet.abilities
                ),
            )
        if sheet.datasheet_id == "000001118":
            from warhammer40k_core.core.datasheet import CatalogAbilitySupport

            protected = tuple(
                a for a in sheet.abilities if a.ability_id == "000001118:formless-horror"
            )
            if (
                len(protected) != 1
                or protected[0].support is not CatalogAbilitySupport.UNSUPPORTED
                or sha256(protected[0].effect_description.encode()).hexdigest()
                != "032d8530e092c135042a0f0aa00089a24f4adb9870c72fb5565f10dfaa5209fe"
            ):
                raise SourcePackageArtifactError("Reviewed target restriction changed.")
            sheet = replace(
                sheet,
                abilities=tuple(
                    replace(a, support=CatalogAbilitySupport.DESCRIPTOR_ONLY)
                    if a == protected[0]
                    else a
                    for a in sheet.abilities
                ),
            )
        sheets.append(sheet)
        gear.extend(Wargear.from_payload(w) for w in row["wargear"])
        footprints.append(ModelGeometryCatalogRecord.from_payload(row["geometry"]))
        if sheet.datasheet_id == "000002584":
            # Split-only models use the Blue Horrors 25 mm footprint, not the
            # Pink card's 32 mm listing (owner ruling, 16 December 2026).
            materialized = ModelGeometryCatalogRecord.from_payload(row["materialization_geometry"])
            if materialized.model_profile_id != "000002584:blue-horror-brimstone-horror":
                raise SourcePackageArtifactError("Pink Split geometry profile changed.")
            footprints.append(materialized)

    # The Prince belongs to the MFM audit, outside the bounded card supplement.
    foot = data["foot_prince"]
    stock = DatasheetDefinition.from_payload(foot["datasheet"])
    bindings = prince.reviewed_rules()
    if stock.datasheet_id != bindings.datasheet_id or stock.composition != bindings.composition:
        raise SourcePackageArtifactError("Foot Prince does not match its audited rules.")
    sheets.append(
        replace(stock, abilities=bindings.abilities, mustering_options=bindings.mustering_options)
    )
    gear.extend(Wargear.from_payload(item) for item in foot["wargear"])
    footprints.append(ModelGeometryCatalogRecord.from_payload(foot["geometry"]))

    pair, equipment, shapes = chariots.linked_components()
    if component_package_id(chariots.PAGE, pair[1].datasheet_id) != sources.HELLFLAYERS_ID:
        raise SourcePackageArtifactError("The Hellflayers page requires its own December audit.")
    sheets.extend(pair)
    gear.extend(equipment)
    footprints.extend(shapes)

    greater_daemon, arms, shape = unclean.component()
    sheets.append(greater_daemon)
    gear.extend(arms)
    footprints.append(shape)

    sorcerer, weapons, footprint, _ = thralls.component()
    text = catalog.source_text_by_id("faction-app:chaos-space-marines:datasheet:sorcerer").raw_text
    if text != thralls.reviewed_text():
        raise SourcePackageArtifactError("Sorcerer component differs from its reviewed CSM page.")
    allies = shadow_legion_allies_v1008.assemblies().allies
    csm_sources = tuple(sorted((thralls.SOURCE_ID, *(a.sheet.source_ids[0] for a in allies))))
    csm = FactionDefinition(
        faction_id="chaos-space-marines",
        name="Chaos Space Marines",
        faction_keywords=("HERETIC ASTARTES",),
        army_rule_ids=("000008359",),
        source_ids=csm_sources,
    )
    pacts = ArmyRuleDefinition(rule_id="000008359", name="Dark Pacts", source_id=thralls.SOURCE_ID)
    additions = {
        "shadow-legion": (
            sorcerer.datasheet_id,
            greater_daemon.datasheet_id,
            *(a.sheet.datasheet_id for a in allies),
        ),
        "daemonic-incursion": tuple(sheet.datasheet_id for sheet in sheets),
    }
    return replace(
        base,
        factions=(*base.factions, csm),
        army_rules=(*base.army_rules, pacts),
        datasheets=(*base.datasheets, sorcerer, *sheets, *(a.sheet for a in allies)),
        model_keyword_assignments=(
            *base.model_keyword_assignments,
            *(m for a in allies for m in a.assignments),
        ),
        wargear=(*base.wargear, *weapons, *gear, *(w for a in allies for w in a.wargear)),
        source_ids=tuple(
            sorted({*base.source_ids, *csm_sources, *(sheet.source_ids[0] for sheet in sheets)})
        ),
        detachments=tuple(
            replace(
                det, unit_datasheet_ids=(*det.unit_datasheet_ids, *additions[det.detachment_id])
            )
            if det.detachment_id in additions
            else det
            for det in base.detachments
        ),
    ), (*geometry, footprint, *footprints, *(g for a in allies for g in a.geometry))


def with_reviewed_daemons(original: RosterCatalog) -> RosterCatalog:
    """Both owner rosters use one superset, retaining the caller's catalog identity."""
    base, geometry = original
    catalog, records = expanded_catalog()
    if not all(sheet in catalog.datasheets for sheet in base.datasheets) or not all(
        record in records for record in geometry
    ):
        raise SourcePackageArtifactError("Reviewed December Daemon owner inventory drifted.")
    return replace(catalog, catalog_id=base.catalog_id), records


def is_reviewed_diseased_cover(ability: DatasheetAbilityDescriptor) -> bool:
    """Restrict the existing pre-hit convention to the exact reviewed December ability."""
    if ability.source_id != DISEASED_COVER_SOURCE_ID:
        return False
    catalog, _ = expanded_catalog()
    return ability in catalog.datasheet_by_id(_GNARLMAW_DATASHEET).abilities
