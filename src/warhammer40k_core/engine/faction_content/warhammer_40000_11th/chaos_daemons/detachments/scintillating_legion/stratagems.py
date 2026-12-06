from __future__ import annotations

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_stratagems import terrain_transit_records

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=terrain_transit_records(source.FATEBORNE_NIGHTMARES),
    )
