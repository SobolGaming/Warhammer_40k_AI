from __future__ import annotations

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_stratagems import bind_record, retained_records, terrain_transit_records
from . import fever_visions, foetid_resurgence, plague_of_woes
from .murkshadows import movement_modifier_binding, normal_move_grant_binding, stratagem_record

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.SEEPING_VIRULENCE
    (fight_record,) = retained_records(rule, (BattlePhase.FIGHT,))
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            *terrain_transit_records(source.ROT_AND_RENEWAL),
            bind_record(fight_record, rule, trigger=TimingTriggerKind.DURING_PHASE),
            stratagem_record(),
            *fever_visions.records(),
            foetid_resurgence.stratagem_record(),
            plague_of_woes.stratagem_record(),
        ),
        stratagem_handler_bindings=(
            fever_visions.handler_binding(),
            foetid_resurgence.handler_binding(),
            plague_of_woes.handler_binding(),
        ),
        attack_sequence_completed_hook_bindings=(fever_visions.attack_binding(),),
        battle_shock_hook_bindings=(fever_visions.battle_shock_binding(),),
        hit_roll_modifier_bindings=(fever_visions.modifier_binding(),),
        movement_budget_modifier_bindings=(movement_modifier_binding(),),
        advance_move_hook_bindings=(normal_move_grant_binding(),),
    )
