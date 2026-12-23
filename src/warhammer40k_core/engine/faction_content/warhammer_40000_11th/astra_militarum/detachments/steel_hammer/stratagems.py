"""Steel Hammer shooting permissions on the retained generic RuleIR."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

CONTRIBUTION_ID = "warhammer_40000_11th:astra_militarum:detachment:steel_hammer:stratagems:scaffold"


def runtime_contribution() -> RuntimeContentContribution:
    (record,) = (
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == "steel-hammer"
        and row.definition.stratagem_id == "000010788007"
        and row.definition.timing.phase is BattlePhase.SHOOTING
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Accuracy Under Pressure lacks its RuleIR payload.")
    # The printed window applies before each shooter selection. The retained
    # not_selected_to_shoot_unit policy checks the canonical unit history.
    bound = replace(
        definition,
        timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
        target_spec=replace(definition.target_spec, required_faction_keywords=("ASTRA MILITARUM",)),
        effect_payload={**payload, "requires_own_turn": True},
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(replace(record, definition=bound),),
    )
