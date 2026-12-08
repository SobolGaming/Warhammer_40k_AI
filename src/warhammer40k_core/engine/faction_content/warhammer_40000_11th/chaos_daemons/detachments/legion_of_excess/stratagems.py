from __future__ import annotations

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_stratagems import bind_record, retained_records, terrain_transit_records
from . import archagonists, cavalcade_of_blades, sensory_excruciation
from .rapturous_agony import handler_binding, records, wound_modifier_binding

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.OVERWHELMING_EXCESS
    defense = tuple(
        bind_record(
            record,
            rule,
            trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            metadata={
                "requires_opponent_turn": record.definition.timing.phase is BattlePhase.SHOOTING
            },
        )
        for record in retained_records(rule, (BattlePhase.SHOOTING, BattlePhase.FIGHT))
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            *terrain_transit_records(source.PHANTASMAL_LONGING),
            archagonists.stratagem_record(),
            cavalcade_of_blades.stratagem_record(),
            sensory_excruciation.stratagem_record(),
            *defense,
            *records(),
        ),
        stratagem_handler_bindings=(
            handler_binding(),
            cavalcade_of_blades.handler_binding(),
            sensory_excruciation.handler_binding(),
        ),
        battle_shock_hook_bindings=(sensory_excruciation.battle_shock_binding(),),
        mortal_wound_feel_no_pain_hook_bindings=(cavalcade_of_blades.continuation_binding(),),
        wound_roll_modifier_bindings=(wound_modifier_binding(),),
    )
