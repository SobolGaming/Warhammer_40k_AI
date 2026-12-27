"""Resolve current target status through its owning army-rule provider."""

from warhammer40k_core.engine.faction_content.warhammer_40000_11th.tau_empire.army_rule import (
    for_the_greater_good_spotted_unit_ids_for_player,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext


def attack_target_is_spotted(context: AttackRerollPermissionContext) -> bool:
    state = context.state
    if (
        state.current_battle_phase is not BattlePhase.SHOOTING
        or state.active_player_id != context.player_id
        or context.source_phase is not BattlePhase.SHOOTING
    ):
        return False
    target = rules_unit_view_by_id(state=state, unit_instance_id=context.target_unit_instance_id)
    return target.unit_instance_id in for_the_greater_good_spotted_unit_ids_for_player(
        state, player_id=context.player_id
    )
