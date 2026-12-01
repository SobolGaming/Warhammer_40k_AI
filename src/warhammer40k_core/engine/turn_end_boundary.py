"""Separate the first turn-end control snapshot from later turn cleanup."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.effects import EffectExpirationBoundary
from warhammer40k_core.engine.event_log import EventLog
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlTiming,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.timing_batch_state import TimingBatch


def require_turn_end_mission_ready(*, state: GameState, event_log: EventLog | None) -> None:
    """Keep mission resolution behind the current Fight and turn-end non-mission rules."""
    if (
        state.stage is not GameLifecycleStage.BATTLE
        or state.current_battle_phase is not BattlePhase.FIGHT
        or state.battle_phase_index != len(state.battle_phase_sequence) - 1
        or state.mission_setup is None
    ):
        return

    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.coherency_cleanup_decisions import next_coherency_request
    from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
        require_primary_scoring_wait_consumed,
    )
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    for record in state.objective_control_records:
        if (
            record.battle_round == state.battle_round
            and record.active_player_id == state.active_player_id
            and record.phase == BattlePhase.FIGHT.value
            and record.timing in {ObjectiveControlTiming.PHASE_END, ObjectiveControlTiming.TURN_END}
        ):
            require_primary_scoring_wait_consumed(
                state=state, record=record, event_log=event_log, include_mission_wait=False
            )
    if state.battlefield_state is not None and next_coherency_request(state=state) is not None:
        raise GameLifecycleError(
            "Turn-end mission resolution requires coherency cleanup to finish."
        )
    for trigger in (TimingTriggerKind.END_PHASE, TimingTriggerKind.END_TURN):
        context = boundary_context(state, trigger)
        batch = _latest_timing_batch(event_log=event_log, conflict_id=context.conflict_id)
        if batch is not None and (not batch.current_batch_complete or batch.deferred_participants):
            raise GameLifecycleError(
                "Turn-end mission resolution requires earlier non-mission rules to finish."
            )


def mission_action_participant_id(action_id: str, *, primary: bool) -> str:
    kind = "primary" if primary else "secondary"
    return f"{kind}-action:{action_id}"


def primary_scoring_participant_id(player_id: str, record_id: str) -> str:
    return f"primary-scoring:{player_id}:{record_id}"


def secondary_scoring_participant_id(player_id: str, secondary_id: str, record_id: str) -> str:
    return f"secondary-scoring:{player_id}:{secondary_id}:{record_id}"


def require_mission_sequence_authority(
    *,
    state: GameState,
    event_log: EventLog | None,
    record: ObjectiveControlRecord | None = None,
    participant_ids: tuple[str, ...] | None = None,
    allow_selected: bool = False,
) -> None:
    """Preserve the native menu's unresolved candidates, including deferred rules."""
    if (
        state.stage is not GameLifecycleStage.BATTLE
        or state.current_battle_phase is not BattlePhase.FIGHT
        or state.battle_phase_index != len(state.battle_phase_sequence) - 1
        or state.mission_setup is None
    ):
        return

    def current_turn_end(candidate: ObjectiveControlRecord) -> bool:
        return (
            candidate.game_id == state.game_id
            and candidate.timing is ObjectiveControlTiming.TURN_END
            and candidate.phase == BattlePhase.FIGHT.value
            and candidate.battle_round == state.battle_round
            and candidate.active_player_id == state.active_player_id
        )

    if record is not None and not current_turn_end(record):
        return
    from warhammer40k_core.engine.mission_turn_end_sequencing import mission_turn_end_context
    from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
        PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END,
        PrimaryScoringBoundaryStatus,
        require_primary_scoring_wait_consumed,
    )

    context = mission_turn_end_context(state)
    batch = _latest_timing_batch(event_log=event_log, conflict_id=context.conflict_id)
    if batch is None:
        current_records = {
            candidate.record_id
            for candidate in state.objective_control_records
            if current_turn_end(candidate)
        }
        if (event_log is None and record is None and current_records) or any(
            row.objective_control_record_id in current_records
            and (
                (
                    row.status is PrimaryScoringBoundaryStatus.PENDING
                    and row.pending_window == PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END
                )
                or (
                    event_log is None
                    and row.status
                    in {
                        PrimaryScoringBoundaryStatus.ACTION_DEFERRED,
                        PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED,
                    }
                )
            )
            for row in state.primary_scoring_boundary_lifecycles
        ):
            raise GameLifecycleError(
                "Turn-end resolution requires its active mission sequence authority."
            )
        return

    unfinished = {
        member.participant_id for member in (*batch.participants, *batch.deferred_participants)
    }.difference(batch.completed_participant_ids)
    owned = unfinished if participant_ids is None else unfinished.intersection(participant_ids)
    if not owned:
        return
    if (
        not allow_selected
        or record is None
        or batch.selected_participant_id is None
        or owned != {batch.selected_participant_id}
    ):
        raise GameLifecycleError("Turn-end resolution is owned by its active mission sequence.")
    require_primary_scoring_wait_consumed(state=state, record=record, event_log=event_log)


def _latest_timing_batch(*, event_log: EventLog | None, conflict_id: str) -> TimingBatch | None:
    if event_log is None:
        return None
    from warhammer40k_core.engine.timing_batch_runtime import (
        TIMING_BATCH_EVENT_TYPE,
        timing_batch_from_event,
    )

    for event in reversed(event_log.records):
        payload = event.payload
        if event.event_type != TIMING_BATCH_EVENT_TYPE or not isinstance(payload, dict):
            continue
        batch = payload.get("batch")
        if not isinstance(batch, dict):
            continue
        context = batch.get("context")
        if isinstance(context, dict) and context.get("conflict_id") == conflict_id:
            return timing_batch_from_event(event)
    return None


def determine_turn_end_control(
    *,
    state: GameState,
    decisions: DecisionController | None = None,
    completed_phase: BattlePhase,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> ObjectiveControlRecord:
    """Freeze control after the final phase, before any turn-end rule can mutate it."""
    player_id = _validate_boundary(state, completed_phase)
    existing = tuple(
        record
        for record in state.objective_control_records
        if record.timing is ObjectiveControlTiming.TURN_END
        and record.battle_round == state.battle_round
        and record.active_player_id == state.active_player_id
        and record.phase == completed_phase.value
    )
    if len(existing) > 1:
        raise GameLifecycleError("Turn-end preparation found duplicate objective records.")
    if existing:
        return existing[0]
    # Phase-end rules have finished. Their expiring effects must not reach the
    # distinct turn boundary; the already-retained phase record stays unchanged.
    expire_completed_phase_effects(
        state=state, completed_phase=completed_phase, player_id=player_id
    )
    return state.record_objective_control_boundary(
        decisions=decisions,
        completed_phase=completed_phase,
        timing=ObjectiveControlTiming.TURN_END,
        runtime_modifier_registry=runtime_modifier_registry,
    )


def prepare_turn_end_boundary(
    *,
    state: GameState,
    decisions: DecisionController | None = None,
    completed_phase: BattlePhase,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> ObjectiveControlRecord:
    """Finish non-mission cleanup once, preserving the earlier control snapshot."""
    record = determine_turn_end_control(
        decisions=decisions,
        state=state,
        completed_phase=completed_phase,
        runtime_modifier_registry=runtime_modifier_registry,
    )
    completed_cleanup = tuple(
        cleanup
        for cleanup in state.end_turn_cleanup_states
        if cleanup.completes_boundary
        and cleanup.battle_round == state.battle_round
        and cleanup.active_player_id == state.active_player_id
        and cleanup.phase == completed_phase.value
    )
    if len(completed_cleanup) > 1:
        raise GameLifecycleError("Turn-end preparation found duplicate cleanup records.")
    if completed_cleanup:
        return record
    state.clear_turn_action_states(
        player_id=record.active_player_id, battle_round=state.battle_round
    )
    pending = state.resolve_end_turn_cleanup_boundary(
        completed_phase=completed_phase, decisions=decisions
    )
    if pending is not None:
        raise GameLifecycleError("Turn-end boundary requires controlling-player coherency choices.")
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(
            battle_round=state.battle_round, player_id=record.active_player_id
        )
    )
    return record


def expire_completed_phase_effects(
    *, state: GameState, completed_phase: BattlePhase, player_id: str
) -> None:
    boundary = EffectExpirationBoundary.phase_end(
        battle_round=state.battle_round, phase=completed_phase, player_id=player_id
    )
    # A modifier-choice continuation or later phase advance can revisit this
    # boundary. Query the current inventory so newly created effects still expire,
    # without repeating mutation work for an already empty matching set.
    if not any(effect.expires_at(boundary) for effect in state.persisting_effects):
        return
    state.expire_persisting_effects_at_boundary(boundary)


def _validate_boundary(state: GameState, completed_phase: BattlePhase) -> str:
    if state.stage is not GameLifecycleStage.BATTLE:
        raise GameLifecycleError("Turn-end preparation requires battle stage.")
    if state.active_player_id is None or state.battle_phase_index is None:
        raise GameLifecycleError("Turn-end preparation requires an active battle turn.")
    if state.battle_phase_index + 1 != len(state.battle_phase_sequence):
        raise GameLifecycleError("Turn-end preparation requires the final battle phase.")
    if completed_phase is not state.current_battle_phase:
        raise GameLifecycleError("Turn-end preparation phase drifted.")
    return state.active_player_id
