"""Stratagem opportunities between ordinary Charge activations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems_model import (
    StratagemCatalogIndex,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.stratagems_requests import request_phase_preselection_stratagem
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry


def charge_preselection_context(state: GameState) -> StratagemEligibilityContext | None:
    charge = state.charge_phase_state
    if (
        state.current_battle_phase is not BattlePhase.CHARGE
        or charge is None
        or charge.phase_complete
        or charge.active_selection is not None
        or charge.interruption is not None
        or charge.active_player_id != state.active_player_id
        or charge.battle_round != state.battle_round
    ):
        return None
    return StratagemEligibilityContext.from_state(
        state=state,
        player_id=charge.active_player_id,
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id=(
            f"charge-preselection:round-{charge.battle_round}:"
            f"player-{charge.active_player_id}:selected-{len(charge.selected_unit_ids)}"
        ),
    )


def not_selected_to_charge_target_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext | None,
    unit_id: str,
) -> str | None:
    charge = state.charge_phase_state
    if context is None or charge is None or context != charge_preselection_context(state):
        return "not_selected_to_charge_requires_current_preselection"
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if unit_id != unit.unit_instance_id:
        return "target_not_canonical_rules_unit"
    if unit_id in charge.selected_unit_ids:
        return "unit_already_selected_to_charge"
    if not unit.alive_models():
        return "target_unit_destroyed"
    return None


def request_charge_preselection_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
) -> LifecycleStatus | None:
    context = charge_preselection_context(state)
    if context is None:
        return None
    return request_phase_preselection_stratagem(
        state=state,
        decisions=decisions,
        stratagem_index=stratagem_index,
        cost_modifiers=cost_modifiers,
        context=context,
    )
