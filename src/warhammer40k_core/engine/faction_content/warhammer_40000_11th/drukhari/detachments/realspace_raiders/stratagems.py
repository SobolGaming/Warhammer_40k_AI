"""December selected-target restrictions for the shared Hit modifier."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.selected_target_defence import (
    selected_target_defence_records,
)

CONTRIBUTION_ID = "warhammer_40000_11th:drukhari:detachment:realspace_raiders:stratagems:scaffold"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=selected_target_defence_records(
            detachment_id="realspace-raiders",
            stratagem_id="000010575003",
            keyword=None,
            faction_keywords=("DRUKHARI",),
        ),
    )
