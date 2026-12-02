"""Favoured of Khorne from the supplied 40k.app v995 Berzerker Warband cards."""

from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    world_eaters_faction_pack_2026_09,
)

# The owner identified Library libfile_02302abfd6048191b16d486f69a08a9c as v995.
# The approved Berzerker Warband mirror corroborates the per-roll wording;
# the October MFM supplies the cost.
ENHANCEMENT_ID = "000008432004"
SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:favoured-of-khorne"
MAX_REROLL_DICE = 2
BERZERKER_WARBAND_ID = world_eaters_faction_pack_2026_09.BERZERKER_WARBAND_ID


def favoured_of_khorne_definition() -> EnhancementDefinition:
    (record,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(
            world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_ID
        ).detachments
        if detachment.detachment_id == BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == "favoured-of-khorne"
    )
    return EnhancementDefinition(
        enhancement_id=ENHANCEMENT_ID,
        name=record.name,
        source_id=SOURCE_ID,
        points=record.points,
        target_required_faction_keywords=(
            world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD,
        ),
    )
