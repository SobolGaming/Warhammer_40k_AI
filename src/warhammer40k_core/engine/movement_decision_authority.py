"""Shared accepted movement choices, proposal provenance and capability commitments."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battlefield_state import (
    BattlefieldTransitionBatch,
    BattlefieldTransitionBatchPayload,
    ModelDisplacementKind,
)
from warhammer40k_core.engine.battlefield_transition_history import (
    prior_fall_back_applied_transition_for_payload_or_none,
)
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionRequest, DecisionRequestPayload
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue
from warhammer40k_core.engine.flight_decision_authority import (
    invalid_flight_authority,
    validate_restored_flight,
)
from warhammer40k_core.engine.move_keyword_authority import (
    invalid_move_keyword_authority,
    validate_restored_move_keywords,
)
from warhammer40k_core.engine.movement_proposals import (
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalPayload,
    MovementProposalPayloadPayload,
    MovementProposalRequest,
    ProposalKind,
    ProposalValidationResult,
    ProposalValidationResultPayload,
)
from warhammer40k_core.engine.mutation_decision_authority import (
    authoritative_decision_records,
    validate_mutation_decision_closure,
    validate_record_event_closure,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.phases.movement_model import SELECT_MOVEMENT_ACTION_DECISION_TYPE
from warhammer40k_core.geometry.pathing import PathWitness

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState


_LIVE_MOVEMENT_HISTORY: ContextVar[EventLog | None] = ContextVar(
    "live_movement_history", default=None
)


@contextmanager
def reuse_live_movement_history(event_log: EventLog) -> Generator[None]:
    """Reuse certificates from the engine-owned event log during live play."""
    token = _LIVE_MOVEMENT_HISTORY.set(event_log)
    try:
        yield
    finally:
        _LIVE_MOVEMENT_HISTORY.reset(token)


def is_live_movement_history(index: int, event: EventRecord) -> bool:
    event_log = _LIVE_MOVEMENT_HISTORY.get()
    return event_log is not None and event_log.owns_record_at(index, event)


def invalid_movement_authority(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    return invalid_flight_authority(
        state=state, decisions=decisions, request=request, result=result
    ) or invalid_move_keyword_authority(
        state=state,
        decisions=decisions,
        request=request,
        result=result,
    )


def validate_restored_movement(*, state: GameState, decisions: DecisionController) -> None:
    validate_restored_flight(state=state, decisions=decisions)
    validate_restored_move_keywords(state=state, decisions=decisions)
    from warhammer40k_core.engine.move_keyword_completion import validate_move_keyword_history

    validate_move_keyword_history(state=state, decisions=decisions)
    _validate_deferred_movement_budgets(decisions)


def _validate_deferred_movement_budgets(decisions: DecisionController) -> None:
    from warhammer40k_core.engine.desperate_escape_mortal_wounds import RESOLVED, STARTED
    from warhammer40k_core.engine.phases.movement_model import (
        SELECT_DESPERATE_ESCAPE_MODEL_DECISION_TYPE,
        SELECT_EMBARK_TRANSPORT_DECISION_TYPE,
    )
    from warhammer40k_core.geometry.movement_envelope import reuse_movement_certificates
    from warhammer40k_core.geometry.path_validation_result import (
        PathValidationResult,
        PathValidationResultPayload,
    )

    path_sources: list[JsonValue] = []
    for request in decisions.queue.pending_requests:
        if not isinstance(request.payload, dict):
            continue
        if request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE:
            from warhammer40k_core.engine.phases.movement_escape_mortals import (
                forced_survivor_retry,
            )

            forced_survivor_retry(
                decision_records=decisions.records,
                event_records=decisions.event_log.records,
                proposal=MovementProposalRequest.from_decision_request_payload(request.payload),
            )
        elif request.decision_type == SELECT_EMBARK_TRANSPORT_DECISION_TYPE:
            context = request.payload.get("movement_context")
            if isinstance(context, dict):
                path_sources.append(context.get("movement_payload"))
        elif request.decision_type == SELECT_DESPERATE_ESCAPE_MODEL_DECISION_TYPE:
            context = request.payload.get("fall_back_context")
            if isinstance(context, dict):
                path_sources.append(context.get("fall_back_result"))
    for event in decisions.event_log.records:
        if event.event_type in {STARTED, RESOLVED} and isinstance(event.payload, dict):
            path_sources.append(event.payload.get("fall_back_result"))
    with reuse_movement_certificates():
        for source in path_sources:
            if not isinstance(source, dict) or not isinstance(
                results := source.get("path_validation_results"), list
            ):
                raise GameLifecycleError("Deferred movement is missing certified path evidence.")
            for result in results:
                PathValidationResult.from_payload(cast(PathValidationResultPayload, result))


_MOVING_ACTION_KINDS = frozenset({"normal_move", "advance", "fall_back"})
_DISPLACEMENT_KIND_BY_ACTION = {
    "normal_move": ModelDisplacementKind.NORMAL_MOVE,
    "advance": ModelDisplacementKind.ADVANCE,
    "fall_back": ModelDisplacementKind.FALL_BACK,
}


@dataclass(frozen=True, slots=True)
class MovementCompletionAuthority:
    """The accepted proposal and its authenticated post-hazard physical paths."""

    proposal: MovementProposalPayload
    witness: PathWitness | None


@dataclass(frozen=True, slots=True)
class EmbarkMovementCompletion:
    """An accepted move at its Embark choice and an optional later completion."""

    request_event_id: str
    completion_event_id: str | None
    transition_at_request: BattlefieldTransitionBatch | None
    movement_payload: dict[str, JsonValue]


def validated_embark_movement_completions(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
) -> tuple[EmbarkMovementCompletion, ...]:
    """Bind accepted movement at its canonical Embark request, before any choice."""
    records = authoritative_decision_records(decision_records)
    completed: set[int] = set()
    bindings: list[EmbarkMovementCompletion] = []
    for index, event in enumerate(event_records):
        if (
            event.event_type != "decision_requested"
            or not isinstance(event.payload, dict)
            or event.payload.get("decision_type") != "select_embark_transport"
        ):
            continue
        request = DecisionRequest.from_payload(cast(DecisionRequestPayload, event.payload))
        request_payload = request.payload
        if not isinstance(request_payload, dict):
            raise GameLifecycleError("Embark decision authority drift.")
        if "source_context" in request_payload:
            from warhammer40k_core.engine.transport_source_embark_history import (
                validate_source_embark_request,
            )

            validate_source_embark_request(request)
            continue
        if request.actor_id != request_payload.get("active_player_id"):
            raise GameLifecycleError("Embark decision authority drift.")
        context = request_payload.get("movement_context")
        if not isinstance(context, dict):
            raise GameLifecycleError("Embark movement context is invalid.")
        movement_payload = context.get("movement_payload")
        if not isinstance(movement_payload, dict):
            raise GameLifecycleError("Embark movement context is invalid.")
        expected = {
            **{
                key: request_payload.get(key)
                for key in (
                    "game_id",
                    "battle_round",
                    "active_player_id",
                    "phase",
                    "unit_instance_id",
                )
            },
            "request_id": _payload_string(context, "action_request_id"),
            "result_id": _payload_string(context, "action_result_id"),
            "movement_phase_action": context.get("movement_phase_action"),
            "witness": context.get("witness"),
            "displacement_kind": context.get("displacement_kind"),
            "transition_batch": context.get("transition_batch"),
            **movement_payload,
        }
        proposal = validate_movement_completion_decision_authority(
            event_records=event_records,
            decision_records=decision_records,
            mutation_index=index,
            payload=expected,
        )
        if proposal is None:
            raise GameLifecycleError("Embark movement transition authority is missing.")
        transition: BattlefieldTransitionBatch | None = validated_movement_transition(
            payload=expected,
            action=_payload_string(expected, "movement_phase_action"),
            witness=proposal.witness,
        )
        matches = tuple(
            (terminal_index, terminal)
            for terminal_index, terminal in enumerate(event_records)
            if terminal.event_type == "movement_activation_completed"
            and isinstance(terminal.payload, dict)
            and terminal.payload.get("request_id") == expected["request_id"]
            and terminal.payload.get("result_id") == expected["result_id"]
        )
        if len(matches) > 1 or (matches and (matches[0][0] <= index or matches[0][0] in completed)):
            raise GameLifecycleError("Embark completion identity drift.")
        choice_records = tuple(
            record for record in records if record.request.request_id == request.request_id
        )
        if len(choice_records) > 1:
            raise GameLifecycleError("Embark decision authority drift.")
        completion_id = None
        if matches:
            terminal_index, terminal = matches[0]
            terminal_payload = terminal.payload
            if not isinstance(terminal_payload, dict) or any(
                terminal_payload.get(key) != value for key, value in expected.items()
            ):
                raise GameLifecycleError("Embark completion context drift.")
            if not choice_records:
                raise GameLifecycleError("Embark decision authority drift.")
            record = validate_mutation_decision_closure(
                event_records=event_records,
                decision_records=decision_records,
                mutation_index=terminal_index,
                request_id=request.request_id,
                result_id=choice_records[0].result.result_id,
            )
            if record.request != request:
                raise GameLifecycleError("Embark decision authority drift.")
            completion_id = terminal.event_id
            completed.add(terminal_index)
        if (
            prior_fall_back_applied_transition_for_payload_or_none(
                event_records=event_records,
                event_index=index,
                payload=expected,
                transition=transition,
            )
            is not None
        ):
            transition = None
        bindings.append(
            EmbarkMovementCompletion(event.event_id, completion_id, transition, movement_payload)
        )
    _validate_embark_events(
        event_records=event_records, decision_records=decision_records, bindings=tuple(bindings)
    )
    return tuple(bindings)


def _validate_embark_events(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    bindings: tuple[EmbarkMovementCompletion, ...],
) -> None:
    for index, event in enumerate(event_records):
        if event.event_type != "unit_embarked":
            continue
        payload = event.payload
        if not isinstance(payload, dict):
            raise GameLifecycleError("Embark event payload is invalid.")
        record = validate_mutation_decision_closure(
            event_records=event_records,
            decision_records=decision_records,
            mutation_index=index,
            request_id=_payload_string(payload, "request_id"),
            result_id=_payload_string(payload, "result_id"),
        )
        request_payload = record.request.payload
        if (
            record.request.decision_type != "select_embark_transport"
            or record.result.selected_option_id != payload.get("transport_unit_instance_id")
            or (
                isinstance(request_payload, dict)
                and "source_context" not in request_payload
                and record.request.actor_id != payload.get("active_player_id")
            )
            or not isinstance(request_payload, dict)
        ):
            raise GameLifecycleError("Embark decision authority drift.")
        if any(
            request_payload.get(key) != payload.get(key)
            for key in ("game_id", "battle_round", "active_player_id", "phase", "unit_instance_id")
        ):
            raise GameLifecycleError("Embark request context drift.")
        if "source_context" in request_payload:
            from warhammer40k_core.engine.transport_source_embark_history import (
                validate_source_embark_event,
            )

            validate_source_embark_event(record, payload)
            continue
        request_event = next(
            candidate
            for candidate in event_records[:index]
            if candidate.event_type == "decision_requested"
            and candidate.payload == record.request.to_payload()
        )
        binding = next(
            (row for row in bindings if row.request_event_id == request_event.event_id), None
        )
        if (
            binding is None
            or binding.completion_event_id is None
            or not any(
                candidate.event_id == binding.completion_event_id
                for candidate in event_records[index + 1 :]
            )
        ):
            raise GameLifecycleError("Embark completion identity drift.")


def movement_event_key(event: EventRecord) -> tuple[str, str]:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Physical movement event payload is invalid.")
    request_id = event.payload.get("request_id")
    result_id = event.payload.get("result_id")
    if type(request_id) is not str or not request_id or type(result_id) is not str or not result_id:
        raise GameLifecycleError("Physical movement event decision identity is invalid.")
    return request_id, result_id


def validated_movement_transition(
    *,
    payload: dict[str, JsonValue],
    action: str,
    witness: PathWitness | None,
) -> BattlefieldTransitionBatch:
    raw_transition = payload.get("transition_batch")
    if not isinstance(raw_transition, dict):
        raise GameLifecycleError("Primary mission movement transition authority is missing.")
    transition = BattlefieldTransitionBatch.from_payload(
        cast(BattlefieldTransitionBatchPayload, raw_transition)
    )
    if transition.placements:
        raise GameLifecycleError("Primary mission movement transition cannot place models.")
    expected_kind = _DISPLACEMENT_KIND_BY_ACTION[action]
    removal_ids = {row.model_instance_id for row in transition.removals}
    paths = () if witness is None else witness.model_paths
    witness_paths = dict(paths)
    if not removal_ids <= set(witness_paths):
        raise GameLifecycleError("Primary mission movement removal witness drifted.")
    expected_displaced_ids = {
        model_id
        for model_id, poses in paths
        if poses[0] != poses[-1] and model_id not in removal_ids
    }
    if {row.model_instance_id for row in transition.displacements} != expected_displaced_ids:
        raise GameLifecycleError("Primary mission movement transition inventory drifted.")
    for displacement in transition.displacements:
        poses = witness_paths[displacement.model_instance_id]
        if (
            displacement.displacement_kind is not expected_kind
            or displacement.start_pose != poses[0]
            or displacement.end_pose != poses[-1]
            or displacement.path_witness
            != PathWitness.for_paths(((displacement.model_instance_id, poses),))
            or displacement.source_phase != BattlePhase.MOVEMENT.value
            or displacement.source_step != "move_units"
            or displacement.source_rule_id is not None
            or displacement.source_event_id is not None
        ):
            raise GameLifecycleError("Primary mission movement transition witness drifted.")
    raw_kind = payload.get("displacement_kind")
    if transition.displacements and raw_kind != expected_kind.value:
        raise GameLifecycleError("Primary mission movement displacement kind drifted.")
    if not transition.displacements and raw_kind not in {None, expected_kind.value}:
        raise GameLifecycleError("Primary mission movement displacement kind drifted.")
    return transition


def validate_movement_completion_decision_authority(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    mutation_index: int,
    payload: dict[str, JsonValue],
) -> MovementCompletionAuthority | None:
    """Authenticate ordinary movement classification and its accepted proposal chain."""
    action_record = validate_mutation_decision_closure(
        event_records=event_records,
        decision_records=decision_records,
        mutation_index=mutation_index,
        request_id=_payload_string(payload, "request_id"),
        result_id=_payload_string(payload, "result_id"),
    )
    action = _payload_string(payload, "movement_phase_action")
    unit_id = _payload_string(payload, "unit_instance_id")
    _validate_action_record(record=action_record, payload=payload, action=action, unit_id=unit_id)
    if action not in _MOVING_ACTION_KINDS:
        if payload.get("witness") is not None or payload.get("transition_batch") is not None:
            raise GameLifecycleError("Primary mission stationary movement mutation drifted.")
        return None

    proposal_records = tuple(
        record
        for record in authoritative_decision_records(decision_records)
        if record.request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
        and (
            record.request.request_id == payload.get("proposal_request_id")
            if action != "fall_back" or payload.get("proposal_request_id") is not None
            else _movement_proposal_request_sources(record)
            == (action_record.request.request_id, action_record.result.result_id)
        )
    )
    rejected = _rejected_movement_proposal_pairs(
        event_records=event_records,
        decision_records=decision_records,
        mutation_index=mutation_index,
        proposal_records=proposal_records,
    )
    if action == "fall_back" and payload.get("desperate_escape_mortal_application_id") is not None:
        proposal_records = _hazard_completion_proposal_records(
            event_records=event_records[:mutation_index],
            proposal_records=proposal_records,
            rejected=rejected,
            payload=payload,
        )
    else:
        proposal_records = tuple(
            record
            for record in proposal_records
            if (record.request.request_id, record.result.result_id) not in rejected
        )
    if len(proposal_records) != 1:
        raise GameLifecycleError("Primary mission movement proposal authority drifted.")
    proposal_record = proposal_records[0]
    validate_record_event_closure(
        event_records=event_records,
        mutation_index=mutation_index,
        record=proposal_record,
    )
    if proposal_record.request.decision_type != MOVEMENT_PROPOSAL_DECISION_TYPE:
        raise GameLifecycleError("Primary mission movement proposal type drifted.")
    proposal_request = MovementProposalRequest.from_decision_request_payload(
        proposal_record.request.payload
    )
    if _movement_proposal_request_sources(proposal_record) != (
        action_record.request.request_id,
        action_record.result.result_id,
    ) or (
        action == "normal_move"
        and (
            proposal_request.proposal_kind is not ProposalKind.NORMAL_MOVE
            or proposal_request.context is None
            or proposal_request.context.get("source_selected_option_id")
            != action_record.result.selected_option_id
        )
    ):
        raise GameLifecycleError("Normal Move proposal source action authority drifted.")
    if action == "normal_move":
        proposal_request_index = next(
            index
            for index, event in enumerate(event_records[:mutation_index])
            if event.event_type == "decision_requested"
            and event.payload == proposal_record.request.to_payload()
        )
        validate_record_event_closure(
            event_records=event_records, mutation_index=proposal_request_index, record=action_record
        )
    result_payload = proposal_record.result.payload
    if not isinstance(result_payload, dict):
        raise GameLifecycleError("Primary mission movement proposal result is invalid.")
    proposal = MovementProposalPayload.from_payload(
        cast(MovementProposalPayloadPayload, result_payload)
    )
    validation = proposal.validation_result_for_request(proposal_request)
    if not validation.is_valid:
        raise GameLifecycleError("Primary mission movement proposal/result authority drifted.")
    witness = _completion_witness(
        event_records=event_records,
        mutation_index=mutation_index,
        payload=payload,
        proposal_record=proposal_record,
        proposal=proposal,
        decision_records=decision_records,
    )
    if (
        proposal_record.request.actor_id != payload.get("active_player_id")
        or proposal_record.result.actor_id != payload.get("active_player_id")
        or proposal_request.game_id != payload.get("game_id")
        or proposal_request.battle_round != payload.get("battle_round")
        or proposal_request.phase != payload.get("phase")
        or proposal_request.actor_id != payload.get("active_player_id")
        or proposal_request.unit_instance_id != unit_id
        or proposal_request.movement_phase_action != action
        or proposal.unit_instance_id != unit_id
        or proposal.movement_phase_action != action
        or payload.get("movement_mode") != proposal.movement_mode
        or payload.get("witness") != (None if witness is None else witness.to_payload())
    ):
        raise GameLifecycleError("Primary mission movement proposal semantics drifted.")
    return MovementCompletionAuthority(proposal=proposal, witness=witness)


def _completion_witness(
    *,
    event_records: tuple[EventRecord, ...],
    mutation_index: int,
    payload: dict[str, JsonValue],
    proposal_record: DecisionRecord,
    proposal: MovementProposalPayload,
    decision_records: tuple[DecisionRecord, ...],
) -> PathWitness | None:
    application_id = payload.get("desperate_escape_mortal_application_id")
    if application_id is None:
        if proposal.movement_phase_action != "fall_back":
            return proposal.witness
        from warhammer40k_core.engine.phases.movement_escape_mortals import forced_survivor_retry

        forced_survivor_retry(
            decision_records=decision_records,
            event_records=event_records[:mutation_index],
            proposal=MovementProposalRequest.from_decision_request_payload(
                proposal_record.request.payload
            ),
        )
        casualties = _forced_escape_casualties_for_proposal(
            event_records=event_records[:mutation_index],
            record=proposal_record,
            proposal=proposal,
            completion=payload,
        )
        if not casualties:
            return proposal.witness
        survivors = tuple(
            path for path in proposal.witness.model_paths if path[0] not in casualties
        )
        return PathWitness.for_paths(survivors) if survivors else None
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplication,
        MortalWoundApplicationPayload,
    )
    from warhammer40k_core.engine.desperate_escape_mortal_wounds import (
        CONTINUED,
        RESOLVED,
        SOURCE_KIND,
    )
    from warhammer40k_core.engine.model_logical_death import (
        MODEL_LOGICAL_DEATH_RECORDED_EVENT,
        DamageApplicationLogicalDeathTransition,
        model_logical_death_record_from_event,
    )
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        completion_events_for_authority,
        mortal_wound_application_authority_inventory,
    )

    if proposal.movement_phase_action != "fall_back" or type(application_id) is not str:
        raise GameLifecycleError("Movement survivor witness requires its Fall Back hazard packet.")
    prior = event_records[:mutation_index]
    inventory = mortal_wound_application_authority_inventory(
        event_records=prior, game_id=_payload_string(payload, "game_id")
    )
    if application_id not in inventory:
        raise GameLifecycleError("Movement survivor hazard authority is missing.")
    started, authority = inventory[application_id]
    source = authority.source_context
    if not isinstance(source, dict):
        raise GameLifecycleError("Movement survivor hazard source is invalid.")
    action = source.get("action_result")
    resolution = source.get("fall_back_result")
    originals = [
        record
        for record in authoritative_decision_records(decision_records)
        if record.request.request_id == source.get("movement_proposal_request_id")
        and record.request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    ]
    if len(originals) != 1 or not isinstance(originals[0].result.payload, dict):
        raise GameLifecycleError("Movement survivor original proposal is missing.")
    original_record = originals[0]
    validate_record_event_closure(
        event_records=event_records, mutation_index=prior.index(started), record=original_record
    )
    original = MovementProposalPayload.from_payload(
        cast(MovementProposalPayloadPayload, original_record.result.payload)
    )
    original_request = MovementProposalRequest.from_decision_request_payload(
        original_record.request.payload
    )
    if not original.validation_result_for_request(original_request).is_valid:
        raise GameLifecycleError("Movement survivor original proposal context drifted.")
    current_request = MovementProposalRequest.from_decision_request_payload(
        proposal_record.request.payload
    )
    if proposal_record != original_record and (
        current_request.context is None
        or current_request.context.get("desperate_escape_completed_packet_id") != application_id
        or payload.get("prior_battle_shock_casualty_ids") is not None
        or _movement_proposal_request_sources(proposal_record)
        != _movement_proposal_request_sources(original_record)
    ):
        raise GameLifecycleError("Movement survivor retry packet attribution drifted.")
    if (
        source.get("source_kind") != SOURCE_KIND
        or source.get("unit_instance_id") != proposal.unit_instance_id
        or authority.target_unit_instance_id != proposal.unit_instance_id
        or authority.defender_player_id != proposal_record.request.actor_id
        or not isinstance(action, dict)
        or action.get("request_id") != payload.get("request_id")
        or action.get("result_id") != payload.get("result_id")
        or not isinstance(resolution, dict)
        or resolution.get("witness") != original.witness.to_payload()
    ):
        raise GameLifecycleError("Movement survivor hazard proposal attribution drifted.")
    resolved = [
        event
        for event in prior
        if event.event_type == RESOLVED
        and isinstance(event.payload, dict)
        and event.payload.get("application_id") == application_id
    ]
    continued = [
        event
        for event in prior
        if event.event_type == CONTINUED
        and isinstance(event.payload, dict)
        and event.payload.get("application_id") == application_id
    ]
    completed = completion_events_for_authority(authority=authority, event_records=prior)
    if len(resolved) != 1 or len(continued) != 1 or len(completed) != 1:
        raise GameLifecycleError("Movement survivor hazard completion authority drifted.")
    terminal = resolved[0].payload
    assert isinstance(terminal, dict)
    if (
        {
            key: value
            for key, value in terminal.items()
            if key not in {"application_id", "mortal_application"}
        }
        != source
        or continued[0].payload
        != {
            "application_id": application_id,
            "movement_proposal_request_id": original_record.request.request_id,
        }
        or not prior.index(started)
        < prior.index(completed[0])
        < prior.index(resolved[0])
        < prior.index(continued[0])
    ):
        raise GameLifecycleError("Movement survivor hazard continuation drifted.")
    raw_application = terminal.get("mortal_application")
    if (
        not isinstance(raw_application, dict)
        or not isinstance(completed[0].payload, dict)
        or completed[0].payload.get("application") != raw_application
    ):
        raise GameLifecycleError("Movement survivor hazard damage evidence is missing.")
    application = MortalWoundApplication.from_payload(
        cast(MortalWoundApplicationPayload, raw_application)
    )
    destroyed = tuple(row for row in application.applications if row.destroyed)
    destroyed_ids = tuple(row.model_instance_id for row in destroyed)
    if (
        application.target_unit_instance_id != proposal.unit_instance_id
        or application.mortal_wounds != authority.mortal_wounds
        or application.spill_over != authority.spill_over
        or payload.get("destroyed_model_ids") != list(destroyed_ids)
        or len(set(destroyed_ids)) != len(destroyed_ids)
        or not set(destroyed_ids) <= {model_id for model_id, _poses in original.witness.model_paths}
    ):
        raise GameLifecycleError("Movement survivor casualty inventory drifted.")
    deaths = [
        (event, model_logical_death_record_from_event(event))
        for event in prior
        if event.event_type == MODEL_LOGICAL_DEATH_RECORDED_EVENT
    ]
    owned_deaths = [(event, row) for event, row in deaths if row.producer_id == application_id]
    if {row.model_instance_id for _event, row in owned_deaths} != set(destroyed_ids) or len(
        owned_deaths
    ) != len(destroyed):
        raise GameLifecycleError("Movement survivor logical-death inventory drifted.")
    by_model = {row.model_instance_id: row for row in destroyed}
    for event, death in owned_deaths:
        if (
            not prior.index(started) < prior.index(event) < prior.index(completed[0])
            or death.rules_unit_instance_id != proposal.unit_instance_id
            or death.cause_kind is not authority.initial_logical_death_cause_binding.cause_kind
            or not isinstance(death.transition, DamageApplicationLogicalDeathTransition)
            or death.transition.damage_application != by_model[death.model_instance_id].to_payload()
            or death.destroyed_model_placement.pose
            != original.witness.poses_for_model(death.model_instance_id)[0]
        ):
            raise GameLifecycleError("Movement survivor logical-death attribution drifted.")
    prior_outcome_ids = _forced_escape_casualties_for_proposal(
        event_records=prior[: prior.index(started)],
        record=original_record,
        proposal=original,
        completion=None if proposal_record != original_record else payload,
    )
    surviving_ids = set(original.witness.model_ids()).difference(destroyed_ids, prior_outcome_ids)
    if proposal_record != original_record and (
        {model_id for model_id, _poses in proposal.witness.model_paths} != surviving_ids
        or any(
            poses[0] != original.witness.poses_for_model(model_id)[0]
            for model_id, poses in proposal.witness.model_paths
        )
    ):
        raise GameLifecycleError("Movement survivor retry model inventory drifted.")
    surviving = tuple(path for path in proposal.witness.model_paths if path[0] in surviving_ids)
    return PathWitness.for_paths(surviving) if surviving else None


def _forced_escape_casualties_for_proposal(
    *,
    event_records: tuple[EventRecord, ...],
    record: DecisionRecord,
    proposal: MovementProposalPayload,
    completion: dict[str, JsonValue] | None,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.phases.movement_escape_mortals import (
        forced_escape_outcome_casualties,
    )

    context = MovementProposalRequest.from_decision_request_payload(record.request.payload).context
    casualties = (
        forced_escape_outcome_casualties(
            event_records=event_records,
            proposal_request_id=record.request.request_id,
            unit_instance_id=proposal.unit_instance_id,
            witness=proposal.witness,
        )
        if context is not None and "forced_desperate_escape_sources" in context
        else ()
    )
    if completion is not None and completion.get("prior_battle_shock_casualty_ids") != (
        list(casualties) if casualties else None
    ):
        raise GameLifecycleError("Movement survivor prior outcome casualty inventory drifted.")
    return casualties


def _hazard_completion_proposal_records(
    *,
    event_records: tuple[EventRecord, ...],
    proposal_records: tuple[DecisionRecord, ...],
    rejected: frozenset[tuple[str, str]],
    payload: dict[str, JsonValue],
) -> tuple[DecisionRecord, ...]:
    """Authenticate deferred coherency rejection and every emitted survivor retry link."""
    candidates = tuple(
        record
        for record in proposal_records
        if (record.request.request_id, record.result.result_id) not in rejected
    )
    if len(candidates) <= 1:
        return candidates
    from warhammer40k_core.engine.desperate_escape_mortal_wounds import (
        RETRY_PACKET_KEY,
        completed_escape_hazard_chain,
    )

    by_request = {record.request.request_id: record for record in proposal_records}
    application_id = _payload_string(payload, "desperate_escape_mortal_application_id")
    chain = completed_escape_hazard_chain(
        application_id=application_id,
        event_records=event_records,
        requests={key: record.request for key, record in by_request.items()},
    )
    # The original packet roots the retry chain even if a later witness
    # produced new damage. _completion_witness authenticates the last packet.
    root_id = _payload_string(chain[-1], "movement_proposal_request_id")
    packet_ids = {_payload_string(packet, "application_id") for packet in chain}
    root_requests = [
        index
        for index, event in enumerate(event_records)
        if event.event_type == "decision_requested"
        and event.payload == by_request[root_id].request.to_payload()
    ]
    if len(root_requests) != 1:
        raise GameLifecycleError("Movement survivor retry original request drifted.")
    root_index = root_requests[0]
    links: dict[str, str] = {}
    requested_at: dict[str, int] = {}
    for index, event in enumerate(event_records):
        row = event.payload
        if event.event_type != "movement_proposal_requested" or not isinstance(row, dict):
            continue
        request_id = row.get("request_id")
        previous = row.get("previous_proposal_request_id")
        if not isinstance(request_id, str) or request_id not in by_request:
            continue
        if request_id in requested_at:
            raise GameLifecycleError("Movement survivor proposal request is duplicated.")
        requested_at[request_id] = index
        if previous is None:
            continue
        if (
            not isinstance(previous, str)
            or previous not in requested_at
            or requested_at[previous] == index
        ):
            raise GameLifecycleError("Movement survivor retry chain drifted.")
        record = by_request[request_id]
        predecessor = by_request[previous]
        request = MovementProposalRequest.from_decision_request_payload(record.request.payload)
        if (
            _movement_proposal_request_sources(record)
            != _movement_proposal_request_sources(predecessor)
            or row.get("source_decision_request_id") != request.source_decision_request_id
            or row.get("source_decision_result_id") != request.source_decision_result_id
        ):
            raise GameLifecycleError("Movement survivor retry source drifted.")
        validate_record_event_closure(
            event_records=event_records, mutation_index=index, record=predecessor
        )
        predecessor_rejected = (
            predecessor.request.request_id,
            predecessor.result.result_id,
        ) in rejected
        if request_id == root_id or index < root_index:
            if not predecessor_rejected or row.get("rejected_result_id") != (
                predecessor.result.result_id
            ):
                raise GameLifecycleError("Movement survivor ordinary retry prefix drifted.")
            continue
        packet_id = (request.context or {}).get(RETRY_PACKET_KEY)
        if not isinstance(packet_id, str) or packet_id not in packet_ids:
            raise GameLifecycleError("Movement survivor retry packet context drifted.")
        if predecessor_rejected:
            predecessor_context = MovementProposalRequest.from_decision_request_payload(
                predecessor.request.payload
            ).context
            if (predecessor_context or {}).get(RETRY_PACKET_KEY) != packet_id:
                raise GameLifecycleError("Movement survivor retry changed its completed packet.")
        if not predecessor_rejected:
            failures = [
                e
                for e in event_records[requested_at[previous] + 1 : index]
                if e.event_type == "movement_action_invalid"
                and isinstance(e.payload, dict)
                and e.payload.get("request_id") == request.source_decision_request_id
                and e.payload.get("result_id") == request.source_decision_result_id
                and e.payload.get("unit_instance_id") == request.unit_instance_id
                and e.payload.get("violation_code")
                in ("unit_coherency_broken", "retained_model_blocks_path")
                and e.payload.get("desperate_escape_mortal_application_id") == packet_id
            ]
            if (
                len(failures) != 1
                or row.get("rejected_result_id") != request.source_decision_result_id
            ):
                raise GameLifecycleError("Movement survivor deferred rejection authority drifted.")
        elif row.get("rejected_result_id") != predecessor.result.result_id:
            raise GameLifecycleError("Movement survivor rejected retry result drifted.")
        links[request_id] = previous
    terminal = [record for record in candidates if record.request.request_id not in links.values()]
    if len(terminal) != 1:
        raise GameLifecycleError("Movement survivor retry lacks one terminal proposal.")
    visited = {terminal[0].request.request_id}
    cursor = terminal[0].request.request_id
    while cursor in links:
        cursor = links[cursor]
        if cursor in visited:
            raise GameLifecycleError("Movement survivor retry chain is cyclic.")
        visited.add(cursor)
    if cursor != root_id:
        raise GameLifecycleError("Movement survivor retry chain has the wrong hazard root.")
    if any(record.request.request_id not in visited for record in candidates):
        raise GameLifecycleError("Movement survivor retry chain omits an accepted proposal.")
    return (terminal[0],)


def _rejected_movement_proposal_pairs(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    mutation_index: int,
    proposal_records: tuple[DecisionRecord, ...],
) -> frozenset[tuple[str, str]]:
    """Keep authenticated rejected attempts distinct from the accepted completion."""
    rejected: set[tuple[str, str]] = set()
    for index, event in enumerate(event_records[:mutation_index]):
        if event.event_type != "movement_proposal_invalid" or not isinstance(event.payload, dict):
            continue
        matches = tuple(
            record
            for record in proposal_records
            if record.request.request_id == event.payload.get("request_id")
            and record.result.result_id == event.payload.get("result_id")
        )
        if not matches:
            continue
        record = validate_mutation_decision_closure(
            event_records=event_records,
            decision_records=decision_records,
            mutation_index=index,
            request_id=matches[0].request.request_id,
            result_id=matches[0].result.result_id,
        )
        request = MovementProposalRequest.from_decision_request_payload(record.request.payload)
        raw_validation = event.payload.get("proposal_validation")
        if not isinstance(raw_validation, dict):
            raise GameLifecycleError("Movement proposal rejection validation is invalid.")
        validation = ProposalValidationResult.from_payload(
            cast(ProposalValidationResultPayload, raw_validation)
        )
        expected_context: dict[str, JsonValue] = {
            "game_id": request.game_id,
            "battle_round": request.battle_round,
            "active_player_id": request.actor_id,
            "phase": request.phase,
            "unit_instance_id": request.unit_instance_id,
            "movement_phase_action": request.movement_phase_action,
            "proposal_request_id": request.request_id,
        }
        if (
            validation.is_valid
            or validation.status != "invalid"
            or validation.proposal_request_id != request.request_id
            or validation.proposal_kind is not request.proposal_kind
            or len(validation.violations) != 1
            or validation.violations[0].violation_code != event.payload.get("violation_code")
            or any(event.payload.get(key) != value for key, value in expected_context.items())
        ):
            raise GameLifecycleError("Movement proposal rejection authority drifted.")
        rejected.add((record.request.request_id, record.result.result_id))
    return frozenset(rejected)


def _movement_proposal_request_sources(record: DecisionRecord) -> tuple[str, str]:
    proposal_request = MovementProposalRequest.from_decision_request_payload(record.request.payload)
    return (
        proposal_request.source_decision_request_id,
        proposal_request.source_decision_result_id,
    )


def _validate_action_record(
    *,
    record: DecisionRecord,
    payload: dict[str, JsonValue],
    action: str,
    unit_id: str,
) -> None:
    request_payload = record.request.payload
    result_payload = record.result.payload
    if not isinstance(request_payload, dict) or not isinstance(result_payload, dict):
        raise GameLifecycleError("Primary mission movement action decision payload is invalid.")
    selected = record.request.option_by_id(record.result.selected_option_id)
    if (
        record.request.decision_type != SELECT_MOVEMENT_ACTION_DECISION_TYPE
        or record.result.decision_type != SELECT_MOVEMENT_ACTION_DECISION_TYPE
        or record.request.actor_id != payload.get("active_player_id")
        or record.result.actor_id != payload.get("active_player_id")
        or request_payload.get("game_id") != payload.get("game_id")
        or request_payload.get("battle_round") != payload.get("battle_round")
        or payload.get("phase") != BattlePhase.MOVEMENT.value
        or request_payload.get("phase") != BattlePhase.MOVEMENT.value
        or request_payload.get("active_player_id") != payload.get("active_player_id")
        or request_payload.get("unit_instance_id") != unit_id
        or result_payload.get("unit_instance_id") != unit_id
        or result_payload.get("movement_phase_action") != action
        or selected.payload != result_payload
    ):
        raise GameLifecycleError("Primary mission movement action decision semantics drifted.")


def _payload_string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str or not value:
        raise GameLifecycleError(f"Movement completion {key} is invalid.")
    return value
