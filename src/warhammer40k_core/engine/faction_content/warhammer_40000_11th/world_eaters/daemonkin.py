"""Bind the same immutable allied membership independently of the supplied roster."""

from functools import cache

from warhammer40k_core.engine.datasheet_faction_access import (
    DetachmentAllyAccess,
    DetachmentAllyProvider,
)


@cache
def ally_access() -> DetachmentAllyAccess:
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_daemonkin_v1008 as pact,
    )

    from .disciple import disciple_cap_disposition

    catalog, _ = mfm_2026_12.roster_catalog("berzerkers", detachment_id=pact.DETACHMENT)
    (detachment,) = (d for d in catalog.detachments if d.detachment_id == pact.DETACHMENT)
    (enhancement,) = (e for e in catalog.enhancements if e.enhancement_id == pact.DISCIPLE)
    (permission,) = detachment.rule_source_ids
    return DetachmentAllyAccess(
        permission,
        detachment,
        pact.KEYWORD,
        tuple(catalog.datasheet_by_id(uid) for uid in pact.ALLIES),
        mfm_2026_12.source_package().source_package_id,
        (("incursion", 500), ("strike_force", 1000), ("onslaught", 1500)),
        (enhancement, catalog.datasheet_by_id(pact.LORD)),
        conversion_cap=disciple_cap_disposition,
    )


CLAIM = DetachmentAllyProvider(
    faction_id="world-eaters",
    detachment_id="khorne-daemonkin",
    source_id="v1008:sha256:b0b5e9cd004ed9168f6e8a6784db93d21f744ffe0ae4df0a6eb4d7213870e254",
    ally_keyword="BLOOD LEGIONS",
    member_ids=("000004104", "000004105", "000004106", "000004107", "000004108"),
    load=ally_access,
)
