"""December v1008 attack-target reroll permission."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase

from ...target_status_rerolls import target_status_rerolls

CONTRIBUTION_ID = ":".join(
    (
        "warhammer_40000_11th",
        "chaos_space_marines",
        "detachment",
        "dread_talons",
        "stratagems",
        "scaffold",
    )
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=target_status_rerolls(
            detachment="dread-talons",
            card="000008973004",
            phases=(BattlePhase.SHOOTING,),
            original_hash="b4800607772c7fa96bfbc5996ef38330fdfa1ee3b09cf38bb5adb6908bc946a3",
        ),
    )
