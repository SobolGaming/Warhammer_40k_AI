"""Goretrack Onslaught Fight-start enhancement."""

from warhammer40k_core.engine.faction_content.fight_start_bearer import FightStartBearerGrant
from warhammer40k_core.engine.fight_phase_start_hooks import FightPhaseStartHookBinding
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as source,
)

SOURCE_ID = source.INFERNAL_INFUSION_SOURCE_ID
RESOLVED_EVENT = "infernal_infusion_resolved"


def infernal_infusion_binding() -> FightPhaseStartHookBinding:
    return FightStartBearerGrant(
        detachment_id=source.DETACHMENT_ID,
        enhancement_id=source.INFERNAL_INFUSION_ID,
        label="Infernal Infusion",
        rule=source.infernal_infusion_rule_ir(),
        resolved_event=RESOLVED_EVENT,
    ).binding()
