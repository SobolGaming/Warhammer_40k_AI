from __future__ import annotations

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

from ..activation import stratagem_record

DETACHMENT_ID = "coterie-of-the-conceited"
MARTIAL_PERFECTION_ID = "000010015005"
ARMOUR_OF_ABHORRENCE_ID = "000010015007"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id="warhammer_40000_11th:emperors_children:coterie-of-the-conceited:stratagems:rule-ir",
        stratagem_records=(
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=MARTIAL_PERFECTION_ID,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.DURING_PHASE,
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=ARMOUR_OF_ABHORRENCE_ID,
                phase=BattlePhase.SHOOTING,
                opponent_turn=True,
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=ARMOUR_OF_ABHORRENCE_ID,
                phase=BattlePhase.FIGHT,
            ),
        ),
    )
