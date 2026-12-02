"""Authenticate the two witnesses used by a destruction-time objective choice."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlTiming,
)
from warhammer40k_core.engine.objective_control_boundary_history_integrity import (
    completed_phase_objective_control_context,
    objective_control_record_for_boundary_event,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_destruction_evidence import RulesUnitObjectiveProximityWitness

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.sticky_objective_control import StickyObjectiveControlState
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord


DESTRUCTION_OBJECTIVE_EVIDENCE_KEY = "destruction_objective_evidence"


@dataclass(frozen=True, slots=True)
class DestroyedUnitObjectiveEvidence:
    previous_phase_record_id: str
    objective_ids: tuple[str, ...]

    def to_context_payload(self, event_id: str) -> dict[str, JsonValue]:
        return {
            "model_destroyed_event_id": event_id,
            "previous_phase_record_id": self.previous_phase_record_id,
            "objective_ids": list(self.objective_ids),
        }


def destroyed_unit_objective_evidence(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    model_destroyed_event_id: str,
    destroyed_player_id: str,
) -> DestroyedUnitObjectiveEvidence | None:
    """Intersect removal-time geometry with the previous completed phase's control."""
    source_index = _single_source_index(event_records, model_destroyed_event_id)
    event = event_records[source_index]
    consumed_model_destruction_cause_authority_for_event(state=state, event=event)
    payload = event.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Destroyed-unit objective evidence requires a source payload.")
    witness = RulesUnitObjectiveProximityWitness.from_payload(
        payload.get("destroyed_rules_unit_objective_proximity_witness"),
    )
    if witness.rules_unit_instance_id != payload.get("rules_unit_instance_id"):
        raise GameLifecycleError("Destroyed-unit objective witness identity drift.")
    prior = _previous_phase_end_record(state, event_records[:source_index], event)
    if prior is None:
        return None
    in_range = set(witness.objective_marker_ids)
    return DestroyedUnitObjectiveEvidence(
        previous_phase_record_id=prior.record_id,
        objective_ids=tuple(
            result.objective_id
            for result in prior.results
            if result.objective_id in in_range
            and result.controlled_by_player_id == destroyed_player_id
        ),
    )


def _single_source_index(events: tuple[EventRecord, ...], source_event_id: str) -> int:
    matches = tuple(
        index for index, event in enumerate(events) if event.event_id == source_event_id
    )
    if len(matches) != 1:
        raise GameLifecycleError("Destroyed-unit objective evidence requires one source event.")
    return matches[0]


def _previous_phase_end_record(
    state: GameState, prior_events: tuple[EventRecord, ...], destruction: EventRecord
) -> ObjectiveControlRecord | None:
    expected = _previous_phase_context(state, destruction)
    if expected is None:
        return None
    latest = next(
        (
            index
            for index in range(len(prior_events) - 1, -1, -1)
            if prior_events[index].event_type == "battle_phase_completed"
        ),
        None,
    )
    if latest is None:
        return None
    completion = prior_events[latest]
    if completed_phase_objective_control_context(state=state, event=completion) != expected:
        raise GameLifecycleError("Destroyed-unit objective evidence phase history drift.")
    records = tuple(
        record
        for record in state.objective_control_records
        if record.timing is ObjectiveControlTiming.PHASE_END
        and (record.battle_round, record.active_player_id, record.phase) == expected
    )
    if len(records) != 1:
        raise GameLifecycleError("Destroyed-unit objective evidence lacks one prior phase record.")
    (record,) = records
    boundary_events = tuple(
        event
        for event in prior_events[:latest]
        if event.event_type == "end_boundary_objective_control_determined"
        and isinstance(event.payload, dict)
        and event.payload.get("record_ids") == [record.record_id]
    )
    if len(boundary_events) != 1 or not any(
        authority.objective_control_record_id == record.record_id
        for authority in state.objective_control_record_authorities
    ):
        raise GameLifecycleError(
            "Destroyed-unit objective evidence lacks prior boundary authority."
        )
    return objective_control_record_for_boundary_event(event=boundary_events[0], records=records)


def _previous_phase_context(state: GameState, event: EventRecord) -> tuple[int, str, str] | None:
    payload = event.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Destroyed-unit objective evidence requires source phase.")
    phase = payload.get("phase")
    active = payload.get("active_player_id")
    battle_round = payload.get("battle_round")
    phases = tuple(phase.value for phase in state.battle_phase_sequence)
    if (
        payload.get("game_id") != state.game_id
        or type(phase) is not str
        or phase not in phases
        or type(active) is not str
        or active not in state.turn_order
        or type(battle_round) is not int
        or battle_round < 1
    ):
        raise GameLifecycleError("Destroyed-unit objective evidence source context drift.")
    phase_index = phases.index(phase)
    if phase_index:
        return battle_round, active, phases[phase_index - 1]
    turn_index = state.turn_order.index(active)
    if turn_index:
        return battle_round, state.turn_order[turn_index - 1], phases[-1]
    if battle_round == 1:
        return None
    return battle_round - 1, state.turn_order[-1], phases[-1]


def validate_historical_destroyed_unit_objective_choice(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    use: StratagemUseRecord,
    decision: DecisionRecord,
    witness: StickyObjectiveControlState,
) -> None:
    replay = witness.replay_payload
    if not (
        (use.timing_window_id or "").startswith("model-destruction:")
        or (isinstance(replay, dict) and DESTRUCTION_OBJECTIVE_EVIDENCE_KEY in replay)
    ):
        return
    option = decision.request.option_by_id(use.selected_option_id)
    option_payload = option.payload
    context = option_payload.get("context") if isinstance(option_payload, dict) else None
    request_payload = decision.request.payload
    if (
        not isinstance(context, dict)
        or context.get("trigger_kind") != "after_unit_destroyed"
        or not isinstance(request_payload, dict)
        or request_payload.get("stratagem_context") != context
        or not isinstance(option_payload, dict)
        or option_payload.get("target_binding") != use.target_binding.to_payload()
    ):
        raise GameLifecycleError("Secured objective choice lost its source decision context.")
    trigger = context.get("trigger_payload")
    choice_evidence = (
        trigger.get(DESTRUCTION_OBJECTIVE_EVIDENCE_KEY) if isinstance(trigger, dict) else None
    )
    if (
        not isinstance(replay, dict)
        or replay.get("effect_kind") != "secured"
        or not isinstance(choice_evidence, dict)
        or replay.get(DESTRUCTION_OBJECTIVE_EVIDENCE_KEY) != choice_evidence
        or not isinstance(event_id := choice_evidence.get("model_destroyed_event_id"), str)
        or use.timing_window_id != f"model-destruction:{event_id}"
        or context.get("timing_window_id") != use.timing_window_id
        or context.get("active_player_id") != use.active_player_id
        or context.get("phase") != use.phase.value
        or context.get("battle_round") != use.battle_round
        or context.get("player_id") != use.player_id
        or option_payload.get("effect_selection") != use.effect_selection
    ):
        raise GameLifecycleError("Secured objective choice lacks its destruction authority.")
    evidence = destroyed_unit_objective_evidence(
        state=state,
        event_records=event_records,
        model_destroyed_event_id=event_id,
        destroyed_player_id=use.player_id,
    )
    if (
        evidence is None
        or choice_evidence != evidence.to_context_payload(event_id)
        or witness.objective_id not in evidence.objective_ids
        or not any(
            destruction.source_model_destroyed_event_id == event_id
            and destruction.destroyed_unit_instance_id == witness.destroyed_unit_instance_id
            and destruction.destroyed_player_id == use.player_id
            and destruction.battle_round == use.battle_round
            and destruction.phase == use.phase.value
            and destruction.active_player_id == use.active_player_id
            for destruction in state.primary_unit_destruction_states
        )
    ):
        raise GameLifecycleError(
            "Secured objective choice drifted from its prior owner or destruction."
        )
