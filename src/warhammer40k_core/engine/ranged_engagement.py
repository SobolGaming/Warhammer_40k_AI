"""Source-scoped exceptions to Engagement Range when resolving ranged attacks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.phase import BattlePhase

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

DISREGARD_RANGED_ENGAGEMENT_KEY = "disregard_ranged_engagement"
TARGET_REQUIRES_ENGAGEMENT_KEY = "target_requires_engagement_range"


def disregarded_ranged_engagement_unit_ids(state: GameState, player_id: str) -> tuple[str, ...]:
    if (
        state.current_battle_phase is not BattlePhase.SHOOTING
        or state.active_player_id != player_id
    ):
        return ()
    return tuple(
        sorted(
            {
                unit_id
                for use in state.stratagem_use_records
                if use.effects_resolved
                and use.phase is BattlePhase.SHOOTING
                and use.battle_round == state.battle_round
                and use.active_player_id == use.player_id == player_id
                and isinstance(use.effect_payload, dict)
                and use.effect_payload.get(DISREGARD_RANGED_ENGAGEMENT_KEY) is True
                for unit_id in use.affected_unit_instance_ids
            }
        )
    )
