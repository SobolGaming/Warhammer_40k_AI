from __future__ import annotations

from functools import partial

from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.sequencing import SequencingConflictContext
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
from warhammer40k_core.engine.stratagems import StratagemCatalogIndex, StratagemEligibilityContext
from warhammer40k_core.engine.stratagems_requests import request_during_command_stratagem
from warhammer40k_core.engine.timing_rule_candidates import (
    TimingRuleCandidate,
    resolve_timing_rule_candidates,
)
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)


def resolve_command_boundary_stratagem(
    *,
    state: GameState,
    decisions: DecisionController,
    stratagem_index: StratagemCatalogIndex,
    cost_modifiers: StratagemCostModifierRegistry,
    boundary: str,
) -> LifecycleStatus | None:
    if boundary == "before_battle_shock":
        status = resolve_command_stratagems(
            state=state, decisions=decisions, index=stratagem_index, costs=cost_modifiers
        )
        if status is not None:
            return status
    return request_during_command_stratagem(
        state=state,
        decisions=decisions,
        stratagem_index=stratagem_index,
        cost_modifiers=cost_modifiers,
        boundary=boundary,
    )


def resolve_command_stratagems(
    *,
    state: GameState,
    decisions: DecisionController,
    index: StratagemCatalogIndex,
    costs: StratagemCostModifierRegistry,
) -> LifecycleStatus | None:
    """Poll legal Command phase uses after Command Points are granted."""
    trigger = TimingTriggerKind.DURING_PHASE
    if not any(
        record.definition.timing.phase is BattlePhase.COMMAND
        for record in index.records_for(trigger)
    ):
        return None
    active = state.active_player_id
    if active is None or state.current_battle_phase is not BattlePhase.COMMAND:
        raise GameLifecycleError("Command phase Stratagems require an active Command phase.")
    window_id = f"command-stratagems:{state.game_id}:{state.battle_round}:{active}"
    context = SequencingConflictContext(
        conflict_id=window_id,
        game_id=state.game_id,
        player_ids=state.player_ids,
        active_player_id=active,
        timing_window=TimingWindow(
            window_id=window_id,
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=active,
            descriptor=TimingWindowDescriptor(
                descriptor_id=f"{window_id}:descriptor",
                trigger_kind=trigger,
                phase=BattlePhase.COMMAND,
                source_rule_id="core-rules-lifecycle-timing",
                source_step="command",
            ),
            phase=BattlePhase.COMMAND,
        ),
    )
    outcome = resolve_timing_rule_candidates(
        decisions=decisions,
        context=context,
        discover=partial(
            _candidates,
            state=state,
            decisions=decisions,
            index=index,
            costs=costs,
            window_id=window_id,
        ),
        next_request_id=state.next_decision_request_id,
    )
    if isinstance(outcome, DecisionRequest):
        decisions.request_decision(outcome)
        return LifecycleStatus.waiting_for_decision(stage=state.stage, decision_request=outcome)
    return outcome


def _candidates(
    *,
    state: GameState,
    decisions: DecisionController,
    index: StratagemCatalogIndex,
    costs: StratagemCostModifierRegistry,
    window_id: str,
) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        candidate
        for player_id in state.player_ids
        for candidate in stratagem_timing_candidates(
            state=state,
            decisions=decisions,
            index=index,
            context=StratagemEligibilityContext.from_state(
                state=state,
                player_id=player_id,
                trigger_kind=TimingTriggerKind.DURING_PHASE,
                timing_window_id=window_id,
            ),
            cost_modifiers=costs,
            requested_event_type="command_phase_stratagem_requested",
        )
    )
