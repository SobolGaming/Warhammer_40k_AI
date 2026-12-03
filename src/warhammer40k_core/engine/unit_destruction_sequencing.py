from __future__ import annotations

from functools import partial

from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.sequencing import SequencingConflictContext
from warhammer40k_core.engine.timing_rule_candidates import resolve_timing_rule_candidates
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)
from warhammer40k_core.engine.unit_destroyed_hooks import (
    ModelDestroyedContext,
    UnitDestroyedContext,
    UnitDestroyedHookRegistry,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.core_sequencing_2026_09 import (
    RULES_SEQUENCING_SOURCE_ID,
)


def unit_destruction_timing_context(context: UnitDestroyedContext) -> SequencingConflictContext:
    return _destruction_timing_context(
        state=context.state,
        phase=context.completed_phase,
        active=context.sequencing_active_player_id,
        source_event_id=context.model_destroyed_event_id,
        trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED,
    )


def model_destruction_timing_context(
    context: ModelDestroyedContext,
) -> SequencingConflictContext:
    active = context.state.effective_active_player_id()
    if active is None:
        raise GameLifecycleError("Model destruction timing requires an active player.")
    return _destruction_timing_context(
        state=context.state,
        phase=context.phase,
        active=active,
        source_event_id=context.event.event_id,
        trigger_kind=TimingTriggerKind.AFTER_MODEL_DESTROYED,
    )


def _destruction_timing_context(
    *,
    state: GameState,
    phase: BattlePhase,
    active: str,
    source_event_id: str,
    trigger_kind: TimingTriggerKind,
) -> SequencingConflictContext:
    identifier = f"model-destruction:{source_event_id}"
    return SequencingConflictContext(
        conflict_id=identifier,
        game_id=state.game_id,
        player_ids=state.player_ids,
        active_player_id=active,
        timing_window=TimingWindow(
            window_id=identifier,
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=active,
            phase=phase,
            trigger_event_id=source_event_id,
            descriptor=TimingWindowDescriptor(
                descriptor_id=(
                    "unit-destruction-sequencing"
                    if trigger_kind is TimingTriggerKind.AFTER_UNIT_DESTROYED
                    else "model-destruction-sequencing"
                ),
                trigger_kind=trigger_kind,
                phase=phase,
                source_rule_id=RULES_SEQUENCING_SOURCE_ID,
                source_step="model_destroyed",
            ),
        ),
    )


def resolve_unit_destroyed_candidates(
    *, context: UnitDestroyedContext, registry: UnitDestroyedHookRegistry
) -> LifecycleStatus | None:
    if context.decisions.queue.pending_requests:
        raise GameLifecycleError(
            "Unit-destroyed resolution requires the pending decision to finish."
        )
    outcome = resolve_timing_rule_candidates(
        decisions=context.decisions,
        context=unit_destruction_timing_context(context),
        discover=partial(registry.candidates_for, context),
        next_request_id=context.state.next_decision_request_id,
    )
    if isinstance(outcome, DecisionRequest):
        context.decisions.request_decision(outcome)
        return LifecycleStatus.waiting_for_decision(
            stage=context.state.stage,
            decision_request=outcome,
            payload={"phase_body_status": "unit_destroyed_rule_pending"},
        )
    return outcome
