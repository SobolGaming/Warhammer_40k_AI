"""Cult of Blood. December MFM owns price, composition and leader permissions.

The v1008 card was reviewed at https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood
during Queue 7 intake. It is outside the 56-page closed December observation package.
The retained Detachment_abilities mirror is secondary evidence for the Idol numbers.
"""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

FACTION = "world-eaters"
DETACHMENT = "cult-of-blood"
SOURCE = "40k.app:1008:world-eaters:cult-of-blood"
BUTCHER = "butcher-lord"
BUTCHER_SOURCE = f"{SOURCE}:{BUTCHER}"
KEYWORDS = f"{SOURCE}:keywords"
IDOLS = f"{SOURCE}:idols-of-khorne"
CULTISTS = ("JAKHALS", "GOREMONGERS")
RAGE = "idol-of-infinite-rage"
WRATH = "idol-of-burning-wrath"
BLOOD = "idol-of-blessed-blood"
OPTIONS = (
    (RAGE, "Idol of Infinite Rage"),
    (WRATH, "Idol of Burning Wrath"),
    (BLOOD, "Idol of Blessed Blood"),
)


def with_cult_of_blood(catalog: ArmyCatalog) -> ArmyCatalog:
    """Register this detachment without granting its keywords to the entire catalog."""
    (row,) = (
        detachment
        for faction in mfm_2026_12.source_package().factions
        if faction.faction_id == FACTION
        for detachment in faction.detachments
        if detachment.detachment_id == DETACHMENT
    )
    sheets = tuple(
        s.datasheet_id for s in catalog.datasheets if "WORLD EATERS" in s.keywords.faction_keywords
    )
    if not sheets:
        raise ValueError("Cult of Blood requires a World Eaters catalog.")
    if (
        row.force_disposition_ids is None
        or row.force_disposition_ids != ("priority-assets",)
        or row.detachment_point_cost != 2
    ):
        raise ValueError("Cult of Blood cost or force disposition drifted.")
    (butcher,) = (e for e in row.enhancements if e.enhancement_id == BUTCHER)
    if butcher.leader_allowance is None or set(
        butcher.leader_allowance.allowed_bodyguard_names
    ) != set(CULTISTS):
        raise ValueError("Butcher Lord bodyguard evidence drifted.")
    grant = EnhancementDefinition(
        enhancement_id=BUTCHER,
        name=butcher.name,
        source_id=BUTCHER_SOURCE,
        points=butcher.points,
        target_required_faction_keywords=("WORLD EATERS",),
        target_required_keywords=("INFANTRY",),
    )
    detachment = DetachmentDefinition(
        detachment_id=row.detachment_id,
        name=row.name,
        faction_id=FACTION,
        canonical_detachment_id=row.detachment_id,
        detachment_point_cost=row.detachment_point_cost,
        force_disposition_ids=row.force_disposition_ids,
        unit_datasheet_ids=sheets,
        rule_source_ids=(KEYWORDS, IDOLS),
        enhancement_ids=(BUTCHER,),
        source_ids=(row.source_id, SOURCE),
    )
    return replace(
        catalog,
        detachments=(*catalog.detachments, detachment),
        enhancements=(*catalog.enhancements, grant),
    )
