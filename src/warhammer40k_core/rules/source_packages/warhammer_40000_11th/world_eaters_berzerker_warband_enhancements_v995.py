"""Berzerker Warband Enhancement evidence from the supplied 40k.app v995 cards."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    world_eaters_faction_pack_2026_09,
)

# The v995 enhancement card (Library libfile_02302abfd6048191b16d486f69a08a9c)
# and the approved 40k.app mirror agree. The October MFM supplies the price.
BERZERKER_GLAIVE_ID = "000008432002"
BERZERKER_GLAIVE_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:berzerker-glaive"
BERZERKER_GLAIVE_RANGE_KIND = RangeProfileKind.MELEE
BERZERKER_GLAIVE_EXCLUDED_KEYWORD = WeaponKeyword.EXTRA_ATTACKS
BERZERKER_GLAIVE_DELTAS = ((Characteristic.ATTACKS, 1), (Characteristic.DAMAGE, 1))

HELM_OF_BRAZEN_IRE_ID = "000008432003"
HELM_OF_BRAZEN_IRE_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:helm-of-brazen-ire"
HELM_OF_BRAZEN_IRE_DAMAGE_DELTA = -1

BERZERKER_WARBAND_ID = world_eaters_faction_pack_2026_09.BERZERKER_WARBAND_ID
WORLD_EATERS_FACTION_ID = world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_ID
WORLD_EATERS_FACTION_KEYWORD = world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD


def berzerker_glaive_definition() -> EnhancementDefinition:
    return _enhancement_definition(
        mfm_id="berzerker-glaive",
        enhancement_id=BERZERKER_GLAIVE_ID,
        source_id=BERZERKER_GLAIVE_SOURCE_ID,
    )


def helm_of_brazen_ire_definition() -> EnhancementDefinition:
    return _enhancement_definition(
        mfm_id="helm-of-brazen-ire",
        enhancement_id=HELM_OF_BRAZEN_IRE_ID,
        source_id=HELM_OF_BRAZEN_IRE_SOURCE_ID,
    )


def _enhancement_definition(
    *, mfm_id: str, enhancement_id: str, source_id: str
) -> EnhancementDefinition:
    (record,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(WORLD_EATERS_FACTION_ID).detachments
        if detachment.detachment_id == BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == mfm_id
    )
    return EnhancementDefinition(
        enhancement_id=enhancement_id,
        name=record.name,
        source_id=source_id,
        points=record.points,
        target_required_faction_keywords=(WORLD_EATERS_FACTION_KEYWORD,),
    )
