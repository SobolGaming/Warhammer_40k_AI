"""December selected-target restrictions for the shared Hit modifier."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.selected_target_defence import (
    selected_target_defence_records,
)

CONTRIBUTION_ID = ":".join(
    (
        "warhammer_40000_11th",
        "chaos_space_marines",
        "detachment",
        "creations_of_bile",
        "stratagems",
        "scaffold",
    )
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=selected_target_defence_records(
            detachment_id="creations-of-bile",
            stratagem_id="000009774002",
            keyword="INFANTRY",
            faction_keywords=("HERETIC ASTARTES",),
        ),
    )
