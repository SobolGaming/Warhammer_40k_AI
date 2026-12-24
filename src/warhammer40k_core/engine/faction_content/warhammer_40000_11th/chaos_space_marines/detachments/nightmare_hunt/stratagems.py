"""December v1008 attack-target reroll permission."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase

from ...target_status_rerolls import target_status_rerolls

CONTRIBUTION_ID = ":".join(
    (
        "warhammer_40000_11th",
        "chaos_space_marines",
        "detachment",
        "nightmare_hunt",
        "stratagems",
        "scaffold",
    )
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=target_status_rerolls(
            detachment="nightmare-hunt",
            card="000010642003",
            phases=(BattlePhase.SHOOTING, BattlePhase.FIGHT),
            original_hash="e6175ea7acf970461c3a572ae95ab2932f7f8e4f84215943fabb921f9aec7828",
        ),
    )
