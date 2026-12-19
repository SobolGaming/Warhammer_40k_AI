"""December v1008 Twilight Flickers catalog supplement for the Anvanth roster.

The pinned Anvanth catalog does not contain Twilight Flickers, Troupe, or
Starweaver. This supplement adds the December detachment card and the v1008
default-loadout datasheets without rewriting the retained roster bytes.
"""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    EnhancementSubtype,
    StratagemDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.mfm_source import MfmFactionRecord
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError

from . import aeldari_acrobatic_detachments as acrobatic
from . import aeldari_harlequins_v1008 as harlequins
from . import mfm_2026_12

DETACHMENT = "twilight-flickers"
PACK = "gw-11e-aeldari-faction-pack-2026-12"
RULE = f"{PACK}:twilight-flickers:dance-of-distortion"
STRATAGEMS = (
    ("presaged-rehearsal", "Presaged Rehearsal"),
    ("captivating-performance", "Captivating Performance"),
    ("phantasmal-mirage", "Phantasmal Mirage"),
)
DETACHMENT_NAMES = {
    "fateful-performance": "Fateful Performance",
    "ghosts-of-the-webway": "Ghosts of the Webway",
    "serpents-brood": "Serpent's Brood",
    "twilight-flickers": "Twilight Flickers",
}
type Catalog = tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]


def with_twilight_flickers(base: Catalog) -> Catalog:
    if base != mfm_2026_12.roster_catalog("anvanth-11th"):
        raise SourcePackageArtifactError("Twilight Flickers requires the reviewed Anvanth roster.")
    faction = mfm_2026_12.source_package().faction_by_id("aeldari")
    row = next(item for item in faction.detachments if item.detachment_id == DETACHMENT)
    if row.detachment_point_cost != 1 or row.force_disposition_id != "take-and-hold":
        raise SourcePackageArtifactError("December Twilight Flickers price or disposition drifted.")
    if {item.enhancement_id: item.points for item in row.enhancements} != {
        "prelude-performer": 20,
        "shadowfall-masks": 15,
    }:
        raise SourcePackageArtifactError("December Twilight Flickers enhancement prices drifted.")
    catalog, geometry = base
    enhancements = (
        EnhancementDefinition(
            "prelude-performer",
            "Prelude Performer",
            next(
                item.source_id
                for item in row.enhancements
                if item.enhancement_id == "prelude-performer"
            ),
            points=20,
            target_required_faction_keywords=("HARLEQUINS",),
        ),
        EnhancementDefinition(
            "shadowfall-masks",
            "Shadowfall Masks (Upgrade)",
            next(
                item.source_id
                for item in row.enhancements
                if item.enhancement_id == "shadowfall-masks"
            ),
            points=15,
            subtypes=(EnhancementSubtype.UPGRADE,),
            target_required_keywords=("TROUPE",),
        ),
    )
    stratagems = tuple(
        StratagemDefinition(
            stratagem_id,
            name,
            f"{PACK}:twilight-flickers:{stratagem_id}",
            1,
        )
        for stratagem_id, name in STRATAGEMS
    )
    datasheets = (*catalog.datasheets, harlequins.troupe_sheet(), harlequins.starweaver_sheet())
    aeldari_ids = tuple(
        sheet.datasheet_id
        for sheet in datasheets
        if set(sheet.keywords.faction_keywords) & {"ASURYANI", "HARLEQUINS", "YNNARI"}
    )
    detachments = tuple(
        _acrobatic_detachment(
            faction,
            detachment_id,
            aeldari_ids,
            enhancements=enhancements if detachment_id == DETACHMENT else (),
            stratagems=stratagems if detachment_id == DETACHMENT else (),
        )
        for detachment_id in acrobatic.ACROBATIC_DETACHMENT_IDS
    )
    known_gear = {item.wargear_id for item in catalog.wargear}
    factions = tuple(
        replace(
            item,
            faction_keywords=tuple(dict.fromkeys((*item.faction_keywords, "HARLEQUINS"))),
        )
        if item.faction_id == "aeldari"
        else item
        for item in catalog.factions
    )
    return (
        replace(
            catalog,
            catalog_id=catalog.catalog_id + ":twilight-flickers:v1008",
            datasheets=datasheets,
            wargear=(
                *catalog.wargear,
                *(item for item in harlequins.wargear() if item.wargear_id not in known_gear),
            ),
            factions=factions,
            enhancements=(*catalog.enhancements, *enhancements),
            stratagems=(*catalog.stratagems, *stratagems),
            detachments=(*catalog.detachments, *detachments),
            source_ids=tuple(
                sorted(
                    {
                        *catalog.source_ids,
                        PACK,
                        row.source_id,
                        harlequins.TROUPE_URL,
                        harlequins.STARWEAVER_URL,
                    }
                )
            ),
        ),
        (*geometry, *harlequins.geometries()),
    )


def _acrobatic_detachment(
    faction: MfmFactionRecord,
    detachment_id: str,
    datasheet_ids: tuple[str, ...],
    *,
    enhancements: tuple[EnhancementDefinition, ...],
    stratagems: tuple[StratagemDefinition, ...],
) -> DetachmentDefinition:
    row = next(item for item in faction.detachments if item.detachment_id == detachment_id)
    disposition = row.force_disposition_id
    if disposition is None:
        raise SourcePackageArtifactError("December Acrobatic detachment disposition is missing.")
    return DetachmentDefinition(
        detachment_id=detachment_id,
        name=DETACHMENT_NAMES[detachment_id],
        faction_id="aeldari",
        canonical_detachment_id=detachment_id,
        detachment_point_cost=row.detachment_point_cost,
        unit_datasheet_ids=datasheet_ids,
        force_disposition_ids=(disposition,),
        rule_source_ids=(RULE,) if detachment_id == DETACHMENT else (row.source_id,),
        enhancement_ids=tuple(item.enhancement_id for item in enhancements),
        stratagem_ids=tuple(item.stratagem_id for item in stratagems),
        source_ids=(PACK, row.source_id),
        construction_constraints=acrobatic.construction_constraints_for(
            faction_id="aeldari",
            detachment_id=detachment_id,
        ),
    )
