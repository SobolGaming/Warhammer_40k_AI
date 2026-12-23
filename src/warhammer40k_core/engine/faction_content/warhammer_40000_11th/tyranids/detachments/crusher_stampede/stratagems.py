"""Crusher Stampede permissions through the existing generic RuleIR."""

from dataclasses import replace

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

CONTRIBUTION_ID = "warhammer_40000_11th:tyranids:detachment:crusher_stampede:stratagems:scaffold"


def runtime_contribution() -> RuntimeContentContribution:
    (record,) = (
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == "crusher-stampede"
        and row.definition.stratagem_id == "000008422003"
        and row.definition.timing.phase is BattlePhase.FIGHT
    )
    definition = record.definition
    # Either player's Fight phase. The existing not_selected_to_fight_unit
    # policy checks the current phase's unit history for every opportunity.
    bound = replace(
        definition,
        timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
        target_spec=replace(definition.target_spec, required_faction_keywords=("TYRANIDS",)),
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(replace(record, definition=bound),),
    )
