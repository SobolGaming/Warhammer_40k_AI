from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

CHARGE_AFTER_ADVANCE_EFFECT_KIND = "charge_after_advance_allowed"


def charge_after_advance_allowed_by_effects(
    *,
    state: GameState,
    unit_instance_id: str,
) -> bool:
    for effect in state.persisting_effects_for_unit(unit_instance_id):
        payload = effect.effect_payload
        if not isinstance(payload, dict):
            continue
        if payload.get("effect_kind") == CHARGE_AFTER_ADVANCE_EFFECT_KIND:
            return True
    return False


REQUIRES_NORMAL_TRANSPORT = "requires_disembark_from_normal_move_transport"
CHARGE_AFTER_DISEMBARK = "charge_after_disembark_allowed"


def disembarked_from_normal_move_transport(state: GameState, player_id: str, unit_id: str) -> bool:
    from warhammer40k_core.engine.phase import BattlePhase
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if player_id != state.active_player_id or state.current_battle_phase is not BattlePhase.CHARGE:
        return False
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    return any(
        (
            entry := state.disembarked_unit_state_for_unit(
                player_id=player_id, battle_round=state.battle_round, unit_instance_id=identity
            )
        )
        is not None
        and entry.turn_player_id == player_id
        and state.normal_move_states_for_unit_phase(
            player_id=player_id,
            battle_round=state.battle_round,
            phase=BattlePhase.MOVEMENT,
            unit_instance_id=entry.transport_unit_instance_id,
        )
        for identity in {view.unit_instance_id, *view.component_unit_instance_ids}
    )


def charge_after_disembark_allowed(state: GameState, unit_id: str, player_id: str) -> bool:
    return any(
        effect.owner_player_id == player_id
        and effect.started_battle_round == state.battle_round
        and isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == CHARGE_AFTER_DISEMBARK
        for effect in state.persisting_effects_for_unit(unit_id)
    ) and disembarked_from_normal_move_transport(state, player_id, unit_id)
