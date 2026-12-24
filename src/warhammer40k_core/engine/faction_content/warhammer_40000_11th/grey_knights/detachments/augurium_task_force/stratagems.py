"""December selected-target restrictions for the shared Hit modifier."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.selected_target_defence import (
    selected_target_defence_records,
)

CONTRIBUTION_ID = ":".join(
    (
        "warhammer_40000_11th",
        "grey_knights",
        "detachment",
        "augurium_task_force",
        "stratagems",
        "scaffold",
    )
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=selected_target_defence_records(
            detachment_id="augurium-task-force",
            stratagem_id="000010365004",
            keyword="WALKER",
            faction_keywords=("GREY KNIGHTS",),
        ),
    )
