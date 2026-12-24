"""December selected-target restrictions for the shared Hit modifier."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.selected_target_defence import (
    selected_target_defence_records,
)

CONTRIBUTION_ID = "warhammer_40000_11th:necrons:detachment:cursed_legion:stratagems:scaffold"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=selected_target_defence_records(
            detachment_id="cursed-legion",
            stratagem_id="000010669003",
            keyword="DESTROYER CULT",
            faction_keywords=(),
        ),
    )
