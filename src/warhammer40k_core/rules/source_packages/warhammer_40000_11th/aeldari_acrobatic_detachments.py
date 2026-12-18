"""December pack Acrobatic tag. One such detachment may be selected.

The 9 December 2026 Aeldari faction pack v1.5 prints the tag on Fateful
Performance, Ghosts of the Webway, Serpent's Brood, and Twilight Flickers.
Closed v1008 observations do not include those detachment pages. The pack
states that its cards are the app text for this release.
"""

from warhammer40k_core.core.construction_constraints import (
    ConstructionConstraint,
    ConstructionConstraintKind,
    DetachmentSelector,
)

FACTION_ID = "aeldari"
SOURCE_ID = "gw-11e-aeldari-faction-pack-2026-12-acrobatic"
ACROBATIC_DETACHMENT_IDS = (
    "fateful-performance",
    "ghosts-of-the-webway",
    "serpents-brood",
    "twilight-flickers",
)


def construction_constraints_for(
    *,
    faction_id: str,
    detachment_id: str,
) -> tuple[ConstructionConstraint, ...]:
    if faction_id != FACTION_ID or detachment_id not in ACROBATIC_DETACHMENT_IDS:
        return ()
    prohibited = tuple(item for item in ACROBATIC_DETACHMENT_IDS if item != detachment_id)
    return (
        ConstructionConstraint(
            constraint_id=f"aeldari-acrobatic-unique-{detachment_id}",
            source_id=SOURCE_ID,
            kind=ConstructionConstraintKind.PROHIBITED_OTHER_DETACHMENT,
            detachment_selector=DetachmentSelector(detachment_ids=prohibited),
        ),
    )
