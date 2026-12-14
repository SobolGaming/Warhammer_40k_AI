"""Distinguish one activation from an entire Fight phase when targeting models."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.effects import EffectExpirationKind, PersistingEffect
from warhammer40k_core.engine.fight_activation_abilities import (
    FIGHT_ACTIVATION_MELEE_TARGETING_EFFECT_KIND,
)
from warhammer40k_core.engine.phase import BattlePhase

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

PHASE_MELEE_TARGETING_DISTANCE = "phase_melee_targeting_distance"


def melee_distance_applies(state: GameState, effect: PersistingEffect, activation_id: str) -> bool:
    data = effect.effect_payload
    if not isinstance(data, dict):
        return False
    kind = data.get("effect_kind")
    if kind == FIGHT_ACTIVATION_MELEE_TARGETING_EFFECT_KIND:
        return data.get("activation_result_id") == activation_id
    return (
        kind == PHASE_MELEE_TARGETING_DISTANCE
        and effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
        and effect.started_phase is BattlePhase.FIGHT
        and effect.started_battle_round == state.battle_round
        and state.current_battle_phase is BattlePhase.FIGHT
        and state.active_player_id == effect.expiration.player_id
    )
