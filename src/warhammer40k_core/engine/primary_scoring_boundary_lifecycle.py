from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.descriptor_hash import (
    canonical_payload_sha256,
    validate_sha256_hex,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.actions import MissionActionStatus
from warhammer40k_core.engine.decision_record import DecisionRecord, DecisionRecordPayload
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.objective_control import ObjectiveControlRecord
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_scoring_action_conditions import (
    primary_scoring_dependency_actions,
)
from warhammer40k_core.engine.primary_scoring_boundary_inventory import (
    required_primary_scoring_boundaries,
)
from warhammer40k_core.engine.primary_scoring_state_evidence import PrimaryScoringBoundaryKind
from warhammer40k_core.engine.scoring import VictoryPointSourceKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mission_scoring_policies import MissionScoringPolicies


PRIMARY_SCORING_BOUNDARY_LIFECYCLE_SCHEMA = "primary-scoring-boundary-lifecycle-v2"
_PRIMARY_SCORING_BOUNDARY_LIFECYCLE_ID_PREFIX = "primary-scoring-boundary-lifecycle"
_OBJECTIVE_CONTROL_BOUNDARY_EVENT_TYPE = "end_boundary_objective_control_determined"

PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED = "phase_end_unit_destroyed_rule_required"
PRIMARY_SCORING_PENDING_WINDOW_RETURN_ON_DEATH = "return_on_death_placement_required"
PRIMARY_SCORING_PENDING_WINDOW_TURN_END_FACTION_RULE = "turn_end_faction_rule_required"
PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE = "primary_mission_turn_end_choice_required"
PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END = "mission_turn_end_rule_required"
PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY = "coherency_casualty_required"
LEGAL_PRIMARY_SCORING_PENDING_WINDOWS = frozenset(
    {
        PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED,
        PRIMARY_SCORING_PENDING_WINDOW_RETURN_ON_DEATH,
        PRIMARY_SCORING_PENDING_WINDOW_TURN_END_FACTION_RULE,
        PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE,
        PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END,
        PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY,
    }
)
_PENDING_WINDOW_PROVENANCE_EVENT_TYPES = {
    PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY: "decision_requested",
    PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END: "decision_requested",
    PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED: "decision_requested",
    PRIMARY_SCORING_PENDING_WINDOW_RETURN_ON_DEATH: "return_on_death_set_back_up_requested",
    PRIMARY_SCORING_PENDING_WINDOW_TURN_END_FACTION_RULE: "turn_end_faction_rule_requested",
    PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE: "primary_mission_choice_requested",
}


class PrimaryScoringBoundaryStatus(StrEnum):
    PENDING = "pending"
    ACTION_DEFERRED = "action_deferred"
    BATTLE_END_DEFERRED = "battle_end_deferred"
    RESOLVED = "resolved"


class PrimaryScoringBoundaryLifecyclePayload(TypedDict):
    schema_version: str
    objective_control_record_id: str
    objective_control_record_hash: str
    scoring_boundary_kind: str
    scoring_player_id: str
    status: str
    pending_window: str | None
    pending_decision_request_id: str | None
    scoring_commit_checkpoint_id: str | None
    scoring_commit_checkpoint_hash: str | None
    evidence_id: str | None
    primary_transaction_ids: list[str]
    lifecycle_id: str
    lifecycle_hash: str
    pending_action_ids: NotRequired[list[str]]


@dataclass(frozen=True, slots=True)
class PrimaryScoringBoundaryLifecycle:
    """Typed OC-capture → scoring-commit lifecycle for one required boundary."""

    schema_version: str
    objective_control_record_id: str
    objective_control_record_hash: str
    scoring_boundary_kind: PrimaryScoringBoundaryKind
    scoring_player_id: str
    status: PrimaryScoringBoundaryStatus
    pending_window: str | None
    pending_decision_request_id: str | None
    scoring_commit_checkpoint_id: str | None
    scoring_commit_checkpoint_hash: str | None
    evidence_id: str | None
    primary_transaction_ids: tuple[str, ...]
    lifecycle_id: str
    lifecycle_hash: str
    pending_action_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "schema_version",
            _identifier("PrimaryScoringBoundaryLifecycle schema_version", self.schema_version),
        )
        if self.schema_version != PRIMARY_SCORING_BOUNDARY_LIFECYCLE_SCHEMA:
            raise GameLifecycleError("Primary scoring boundary lifecycle schema is unsupported.")
        object.__setattr__(
            self,
            "objective_control_record_id",
            _identifier(
                "PrimaryScoringBoundaryLifecycle objective_control_record_id",
                self.objective_control_record_id,
            ),
        )
        object.__setattr__(
            self,
            "objective_control_record_hash",
            validate_sha256_hex(
                self.objective_control_record_hash,
                field_name="PrimaryScoringBoundaryLifecycle objective_control_record_hash",
                error_type=GameLifecycleError,
            ),
        )
        object.__setattr__(
            self, "scoring_player_id", _identifier("Primary scoring player", self.scoring_player_id)
        )
        if type(self.scoring_boundary_kind) is not PrimaryScoringBoundaryKind:
            raise GameLifecycleError(
                "PrimaryScoringBoundaryLifecycle scoring_boundary_kind must be typed."
            )
        if type(self.status) is not PrimaryScoringBoundaryStatus:
            raise GameLifecycleError("PrimaryScoringBoundaryLifecycle status must be typed.")
        object.__setattr__(
            self,
            "pending_window",
            _optional_identifier(
                "PrimaryScoringBoundaryLifecycle pending_window",
                self.pending_window,
            ),
        )
        object.__setattr__(
            self,
            "pending_decision_request_id",
            _optional_identifier(
                "PrimaryScoringBoundaryLifecycle pending_decision_request_id",
                self.pending_decision_request_id,
            ),
        )
        object.__setattr__(
            self,
            "scoring_commit_checkpoint_id",
            _optional_identifier(
                "PrimaryScoringBoundaryLifecycle scoring_commit_checkpoint_id",
                self.scoring_commit_checkpoint_id,
            ),
        )
        if self.scoring_commit_checkpoint_hash is not None:
            object.__setattr__(
                self,
                "scoring_commit_checkpoint_hash",
                validate_sha256_hex(
                    self.scoring_commit_checkpoint_hash,
                    field_name="PrimaryScoringBoundaryLifecycle scoring_commit_checkpoint_hash",
                    error_type=GameLifecycleError,
                ),
            )
        object.__setattr__(
            self,
            "evidence_id",
            _optional_identifier("PrimaryScoringBoundaryLifecycle evidence_id", self.evidence_id),
        )
        object.__setattr__(
            self,
            "primary_transaction_ids",
            _identifier_tuple(
                "PrimaryScoringBoundaryLifecycle primary_transaction_ids",
                self.primary_transaction_ids,
            ),
        )
        object.__setattr__(
            self,
            "lifecycle_hash",
            validate_sha256_hex(
                self.lifecycle_hash,
                field_name="PrimaryScoringBoundaryLifecycle lifecycle_hash",
                error_type=GameLifecycleError,
            ),
        )
        object.__setattr__(
            self,
            "lifecycle_id",
            _identifier("PrimaryScoringBoundaryLifecycle lifecycle_id", self.lifecycle_id),
        )
        expected_hash = canonical_payload_sha256(self._content_payload())
        if self.lifecycle_hash != expected_hash:
            raise GameLifecycleError("Primary scoring boundary lifecycle hash drifted.")
        if self.lifecycle_id != f"{_PRIMARY_SCORING_BOUNDARY_LIFECYCLE_ID_PREFIX}:{expected_hash}":
            raise GameLifecycleError("Primary scoring boundary lifecycle identity drifted.")
        self._validate_status_fields()

    def _validate_status_fields(self) -> None:
        action_ids = _identifier_tuple("pending_action_ids", self.pending_action_ids)
        if self.status is PrimaryScoringBoundaryStatus.ACTION_DEFERRED:
            if (
                self.scoring_boundary_kind is not PrimaryScoringBoundaryKind.ORDINARY
                or not action_ids
                or action_ids != tuple(sorted(set(action_ids)))
                or self.pending_window is not None
                or self.pending_decision_request_id is not None
                or self.scoring_commit_checkpoint_id is not None
                or self.scoring_commit_checkpoint_hash is not None
                or self.evidence_id is not None
                or self.primary_transaction_ids
            ):
                raise GameLifecycleError(
                    "Action-deferred Primary scoring lifecycle fields are inconsistent."
                )
            return
        if action_ids:
            raise GameLifecycleError("Only Action-deferred Primary scoring can retain Action IDs.")
        if self.status is PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED:
            if (
                self.scoring_boundary_kind is not PrimaryScoringBoundaryKind.END_OF_BATTLE
                or self.pending_window is not None
                or self.pending_decision_request_id is not None
                or self.scoring_commit_checkpoint_id is not None
                or self.scoring_commit_checkpoint_hash is not None
                or self.evidence_id is not None
                or self.primary_transaction_ids
            ):
                raise GameLifecycleError(
                    "Battle-end deferred Primary scoring lifecycle fields are inconsistent."
                )
            return
        if self.status is PrimaryScoringBoundaryStatus.PENDING:
            if (
                self.pending_window not in LEGAL_PRIMARY_SCORING_PENDING_WINDOWS
                or self.pending_decision_request_id is None
                or self.scoring_commit_checkpoint_id is not None
                or self.scoring_commit_checkpoint_hash is not None
                or self.evidence_id is not None
                or self.primary_transaction_ids
            ):
                raise GameLifecycleError(
                    "Pending Primary scoring boundary lifecycle fields are inconsistent."
                )
            return
        if (
            self.pending_window is not None
            or self.pending_decision_request_id is not None
            or self.scoring_commit_checkpoint_id is None
            or self.scoring_commit_checkpoint_hash is None
            or self.evidence_id is None
        ):
            raise GameLifecycleError(
                "Resolved Primary scoring boundary lifecycle fields are inconsistent."
            )

    @classmethod
    def pending(
        cls,
        *,
        record: ObjectiveControlRecord,
        scoring_boundary_kind: PrimaryScoringBoundaryKind,
        scoring_player_id: str,
        pending_window: str,
        pending_decision_request_id: str,
    ) -> Self:
        if type(record) is not ObjectiveControlRecord:
            raise GameLifecycleError(
                "Pending Primary scoring boundary requires an ObjectiveControlRecord."
            )
        if type(scoring_boundary_kind) is not PrimaryScoringBoundaryKind:
            raise GameLifecycleError(
                "Pending Primary scoring boundary requires a typed boundary kind."
            )
        return cls.create(
            objective_control_record_id=record.record_id,
            objective_control_record_hash=_record_hash(record),
            scoring_boundary_kind=scoring_boundary_kind,
            scoring_player_id=scoring_player_id,
            status=PrimaryScoringBoundaryStatus.PENDING,
            pending_window=pending_window,
            pending_decision_request_id=pending_decision_request_id,
            scoring_commit_checkpoint_id=None,
            scoring_commit_checkpoint_hash=None,
            evidence_id=None,
            primary_transaction_ids=(),
        )

    @classmethod
    def resolved(
        cls,
        *,
        record: ObjectiveControlRecord,
        scoring_boundary_kind: PrimaryScoringBoundaryKind,
        scoring_player_id: str,
        scoring_commit_checkpoint_id: str,
        scoring_commit_checkpoint_hash: str,
        evidence_id: str,
        primary_transaction_ids: tuple[str, ...],
    ) -> Self:
        if type(record) is not ObjectiveControlRecord:
            raise GameLifecycleError(
                "Resolved Primary scoring boundary requires an ObjectiveControlRecord."
            )
        if type(scoring_boundary_kind) is not PrimaryScoringBoundaryKind:
            raise GameLifecycleError(
                "Resolved Primary scoring boundary requires a typed boundary kind."
            )
        return cls.create(
            objective_control_record_id=record.record_id,
            objective_control_record_hash=_record_hash(record),
            scoring_boundary_kind=scoring_boundary_kind,
            scoring_player_id=scoring_player_id,
            status=PrimaryScoringBoundaryStatus.RESOLVED,
            pending_window=None,
            pending_decision_request_id=None,
            scoring_commit_checkpoint_id=scoring_commit_checkpoint_id,
            scoring_commit_checkpoint_hash=scoring_commit_checkpoint_hash,
            evidence_id=evidence_id,
            primary_transaction_ids=primary_transaction_ids,
        )

    @classmethod
    def create(
        cls,
        *,
        objective_control_record_id: str,
        objective_control_record_hash: str,
        scoring_boundary_kind: PrimaryScoringBoundaryKind,
        scoring_player_id: str,
        status: PrimaryScoringBoundaryStatus,
        pending_window: str | None,
        pending_decision_request_id: str | None,
        scoring_commit_checkpoint_id: str | None,
        scoring_commit_checkpoint_hash: str | None,
        evidence_id: str | None,
        primary_transaction_ids: tuple[str, ...],
        pending_action_ids: tuple[str, ...] = (),
    ) -> Self:
        content = _content_payload(
            schema_version=PRIMARY_SCORING_BOUNDARY_LIFECYCLE_SCHEMA,
            objective_control_record_id=objective_control_record_id,
            objective_control_record_hash=objective_control_record_hash,
            scoring_boundary_kind=scoring_boundary_kind,
            scoring_player_id=scoring_player_id,
            status=status,
            pending_window=pending_window,
            pending_decision_request_id=pending_decision_request_id,
            scoring_commit_checkpoint_id=scoring_commit_checkpoint_id,
            scoring_commit_checkpoint_hash=scoring_commit_checkpoint_hash,
            evidence_id=evidence_id,
            primary_transaction_ids=primary_transaction_ids,
            pending_action_ids=pending_action_ids,
        )
        digest = canonical_payload_sha256(content)
        return cls(
            schema_version=PRIMARY_SCORING_BOUNDARY_LIFECYCLE_SCHEMA,
            objective_control_record_id=objective_control_record_id,
            objective_control_record_hash=objective_control_record_hash,
            scoring_boundary_kind=scoring_boundary_kind,
            scoring_player_id=scoring_player_id,
            status=status,
            pending_window=pending_window,
            pending_decision_request_id=pending_decision_request_id,
            scoring_commit_checkpoint_id=scoring_commit_checkpoint_id,
            scoring_commit_checkpoint_hash=scoring_commit_checkpoint_hash,
            evidence_id=evidence_id,
            primary_transaction_ids=primary_transaction_ids,
            lifecycle_id=f"{_PRIMARY_SCORING_BOUNDARY_LIFECYCLE_ID_PREFIX}:{digest}",
            lifecycle_hash=digest,
            pending_action_ids=pending_action_ids,
        )

    def _content_payload(self) -> dict[str, object]:
        return _content_payload(
            schema_version=self.schema_version,
            objective_control_record_id=self.objective_control_record_id,
            objective_control_record_hash=self.objective_control_record_hash,
            scoring_boundary_kind=self.scoring_boundary_kind,
            scoring_player_id=self.scoring_player_id,
            status=self.status,
            pending_window=self.pending_window,
            pending_decision_request_id=self.pending_decision_request_id,
            scoring_commit_checkpoint_id=self.scoring_commit_checkpoint_id,
            scoring_commit_checkpoint_hash=self.scoring_commit_checkpoint_hash,
            evidence_id=self.evidence_id,
            primary_transaction_ids=self.primary_transaction_ids,
            pending_action_ids=self.pending_action_ids,
        )

    def to_payload(self) -> PrimaryScoringBoundaryLifecyclePayload:
        payload = {
            **self._content_payload(),
            "lifecycle_id": self.lifecycle_id,
            "lifecycle_hash": self.lifecycle_hash,
        }
        return cast(PrimaryScoringBoundaryLifecyclePayload, validate_json_value(payload))

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        raw = _payload_object(payload)
        pending_action_ids = raw.get("pending_action_ids", [])
        if not isinstance(pending_action_ids, list) or (
            "pending_action_ids" in raw and not pending_action_ids
        ):
            raise GameLifecycleError("Primary scoring lifecycle pending Action IDs are invalid.")
        return cls(
            schema_version=cast(str, raw["schema_version"]),
            objective_control_record_id=cast(str, raw["objective_control_record_id"]),
            objective_control_record_hash=cast(str, raw["objective_control_record_hash"]),
            scoring_boundary_kind=_boundary_kind_from_token(raw["scoring_boundary_kind"]),
            scoring_player_id=cast(str, raw["scoring_player_id"]),
            status=_status_from_token(raw["status"]),
            pending_window=cast(str | None, raw["pending_window"]),
            pending_decision_request_id=cast(str | None, raw["pending_decision_request_id"]),
            scoring_commit_checkpoint_id=cast(str | None, raw["scoring_commit_checkpoint_id"]),
            scoring_commit_checkpoint_hash=cast(str | None, raw["scoring_commit_checkpoint_hash"]),
            evidence_id=cast(str | None, raw["evidence_id"]),
            primary_transaction_ids=tuple(
                cast(str, value) for value in cast(list[object], raw["primary_transaction_ids"])
            ),
            lifecycle_id=cast(str, raw["lifecycle_id"]),
            lifecycle_hash=cast(str, raw["lifecycle_hash"]),
            pending_action_ids=tuple(cast(list[str], pending_action_ids)),
        )


def defer_primary_scoring_boundary_for_actions(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    action_ids: tuple[str, ...],
) -> None:
    """Bind a bundled Secondary commit's open ordinary Primary boundary to its Actions."""
    if any(
        state.mission_action_state_by_id(action_id).status is not MissionActionStatus.STARTED
        for action_id in action_ids
    ):
        raise GameLifecycleError("A new Primary scoring deferral requires unresolved Actions.")
    row = PrimaryScoringBoundaryLifecycle.create(
        objective_control_record_id=record.record_id,
        objective_control_record_hash=_record_hash(record),
        scoring_boundary_kind=PrimaryScoringBoundaryKind.ORDINARY,
        scoring_player_id=record.active_player_id,
        status=PrimaryScoringBoundaryStatus.ACTION_DEFERRED,
        pending_window=None,
        pending_decision_request_id=None,
        scoring_commit_checkpoint_id=None,
        scoring_commit_checkpoint_hash=None,
        evidence_id=None,
        primary_transaction_ids=(),
        pending_action_ids=tuple(sorted(action_ids)),
    )
    retained = tuple(
        stored
        for stored in state.primary_scoring_boundary_lifecycles
        if not (
            stored.objective_control_record_id == record.record_id
            and stored.scoring_boundary_kind is row.scoring_boundary_kind
            and stored.scoring_player_id == row.scoring_player_id
        )
    )
    state.replace_primary_scoring_boundary_lifecycles(_sorted_lifecycles((*retained, row)))
    validate_primary_scoring_boundary_lifecycles(state=state, require_complete_inventory=False)


def require_primary_scoring_wait_consumed(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    event_log: EventLog | None,
    include_mission_wait: bool = True,
) -> None:
    """Keep a queue-owned scoring boundary intact until its native decision is consumed."""
    waiting = next(
        (
            row
            for row in state.primary_scoring_boundary_lifecycles
            if row.objective_control_record_id == record.record_id
            and row.status is PrimaryScoringBoundaryStatus.PENDING
            and (
                include_mission_wait
                or row.pending_window
                not in {
                    PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END,
                    PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE,
                }
            )
        ),
        None,
    )
    if waiting is None:
        return
    _require_scoring_wait_receipt(
        state=state, waiting=waiting, events=None if event_log is None else event_log.records
    )


def _require_scoring_wait_receipt(
    *,
    state: GameState,
    waiting: PrimaryScoringBoundaryLifecycle,
    events: tuple[EventRecord, ...] | None,
) -> None:
    request_id = waiting.pending_decision_request_id
    pending_window = waiting.pending_window
    if request_id is None or pending_window is None or events is None:
        raise GameLifecycleError(
            "Primary scoring requires the pending boundary decision to resolve."
        )
    for index, event in enumerate(events):
        body = event.payload
        if event.event_type != "decision_recorded" or not isinstance(body, dict):
            continue
        request = body.get("request")
        if not isinstance(request, dict) or request.get("request_id") != request_id:
            continue
        try:
            decision = DecisionRecord.from_payload(cast(DecisionRecordPayload, body))
        except (DecisionError, KeyError, TypeError) as exc:
            raise GameLifecycleError(
                "Primary scoring wait has an invalid decision receipt."
            ) from exc
        _validate_pending_window_decision_authority(
            pending_window=pending_window,
            queue_head=decision.request,
            event_records=events[:index],
        )
        if pending_window == PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY:
            _require_applied_coherency_wait(
                state=state, decision=decision, events=events[index + 1 :]
            )
        return
    raise GameLifecycleError("Primary scoring requires the pending boundary decision to resolve.")


def _require_applied_coherency_wait(
    *, state: GameState, decision: DecisionRecord, events: tuple[EventRecord, ...]
) -> None:
    from warhammer40k_core.engine.coherency_cleanup_decisions import COHERENCY_CASUALTY_EVENT

    cleanup = next(
        (
            row
            for row in state.end_turn_cleanup_states
            if row.cleanup_id == decision.request.request_id and not row.completes_boundary
        ),
        None,
    )
    if (
        cleanup is None
        or cleanup.game_id != state.game_id
        or cleanup.battle_round != state.battle_round
        or cleanup.active_player_id != state.active_player_id
        or state.current_battle_phase is None
        or cleanup.phase != state.current_battle_phase.value
        or cleanup.removed_model_instance_ids != (decision.result.selected_option_id,)
    ):
        raise GameLifecycleError(
            "Primary scoring requires the pending coherency casualty to apply."
        )
    expected = validate_json_value(
        {
            "cleanup_id": cleanup.cleanup_id,
            "decision_record_id": decision.record_id,
            "cleanup": cleanup.to_payload(),
        }
    )
    receipts: list[JsonValue] = []
    for event in events:
        body = event.payload
        if event.event_type != COHERENCY_CASUALTY_EVENT or not isinstance(body, dict):
            continue
        history = body.get("cleanup")
        if (
            isinstance(history, dict)
            and history.get("game_id") == cleanup.game_id
            and history.get("battle_round") == cleanup.battle_round
            and history.get("active_player_id") == cleanup.active_player_id
            and history.get("phase") == cleanup.phase
        ):
            receipts.append(body)
    if not receipts or receipts[-1] != expected or receipts.count(expected) != 1:
        raise GameLifecycleError(
            "Primary scoring requires the pending coherency casualty to apply."
        )


def retain_end_of_battle_primary_boundaries(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    policies: MissionScoringPolicies,
    event_log: EventLog,
) -> None:
    """Keep the final checkpoint saveable between a direct Secondary and battle end."""
    require_primary_scoring_wait_consumed(state=state, record=record, event_log=event_log)
    existing = {
        (row.scoring_boundary_kind, row.scoring_player_id)
        for row in state.primary_scoring_boundary_lifecycles
        if row.objective_control_record_id == record.record_id
        and row.status is not PrimaryScoringBoundaryStatus.PENDING
    }
    waiting = tuple(
        PrimaryScoringBoundaryLifecycle.create(
            objective_control_record_id=record.record_id,
            objective_control_record_hash=_record_hash(record),
            scoring_boundary_kind=kind,
            scoring_player_id=player_id,
            status=PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED,
            pending_window=None,
            pending_decision_request_id=None,
            scoring_commit_checkpoint_id=None,
            scoring_commit_checkpoint_hash=None,
            evidence_id=None,
            primary_transaction_ids=(),
        )
        for kind, player_id in required_primary_scoring_boundaries(
            policies=policies, record=record, turn_order=state.turn_order
        )
        if kind is PrimaryScoringBoundaryKind.END_OF_BATTLE and (kind, player_id) not in existing
    )
    if waiting:
        waiting_players = {row.scoring_player_id for row in waiting}
        retained = tuple(
            row
            for row in state.primary_scoring_boundary_lifecycles
            if not (
                row.objective_control_record_id == record.record_id
                and row.scoring_boundary_kind is PrimaryScoringBoundaryKind.END_OF_BATTLE
                and row.scoring_player_id in waiting_players
            )
        )
        state.replace_primary_scoring_boundary_lifecycles(_sorted_lifecycles((*retained, *waiting)))
        validate_primary_scoring_boundary_lifecycles(state=state)


def mark_pending_primary_scoring_boundaries(
    *,
    state: GameState,
    pending_window: str,
    pending_decision_request_id: str,
) -> None:
    """Record every currently unscoreed required boundary as pending for one wait."""
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Pending Primary scoring boundaries require GameState.")
    if pending_window not in LEGAL_PRIMARY_SCORING_PENDING_WINDOWS:
        raise GameLifecycleError("Primary scoring pending window is not a legal lifecycle wait.")
    request_id = _identifier("pending_decision_request_id", pending_decision_request_id)
    required = _required_boundary_keys(state=state)
    evidenced = {
        (
            evidence.objective_control_record_id,
            evidence.scoring_boundary_kind,
            evidence.scoring_player_id,
        )
        for evidence in state.primary_scoring_state_evidence_records
    }
    unresolved = required - evidenced
    resolved_rows = tuple(
        row
        for row in state.primary_scoring_boundary_lifecycles
        if row.status is PrimaryScoringBoundaryStatus.RESOLVED
    )
    resolved_keys = {
        (row.objective_control_record_id, row.scoring_boundary_kind, row.scoring_player_id)
        for row in resolved_rows
    }
    stale_pending = resolved_keys & unresolved
    if stale_pending:
        raise GameLifecycleError(
            "Primary scoring boundary remains unclosed after the lifecycle has advanced."
        )
    deferred_rows = tuple(
        row
        for row in state.primary_scoring_boundary_lifecycles
        if row.status
        in {
            PrimaryScoringBoundaryStatus.ACTION_DEFERRED,
            PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED,
        }
    )
    deferred_keys = {
        (row.objective_control_record_id, row.scoring_boundary_kind, row.scoring_player_id)
        for row in deferred_rows
    }
    records_by_id = {record.record_id: record for record in state.objective_control_records}
    pending_rows = tuple(
        PrimaryScoringBoundaryLifecycle.pending(
            record=records_by_id[record_id],
            scoring_boundary_kind=kind,
            scoring_player_id=player_id,
            pending_window=pending_window,
            pending_decision_request_id=request_id,
        )
        for record_id, kind, player_id in sorted(
            unresolved - deferred_keys,
            key=lambda item: (item[0], item[1].value, item[2]),
        )
    )
    state.replace_primary_scoring_boundary_lifecycles(
        _sorted_lifecycles((*resolved_rows, *deferred_rows, *pending_rows))
    )
    validate_primary_scoring_boundary_lifecycles(state=state)


def resolve_primary_scoring_boundary_lifecycle(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    scoring_boundary_kind: PrimaryScoringBoundaryKind,
    scoring_player_id: str,
    scoring_commit_checkpoint_id: str,
    scoring_commit_checkpoint_hash: str,
    evidence_id: str,
) -> None:
    """Mark one required boundary resolved after evidence and transactions commit."""
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Resolved Primary scoring boundary requires GameState.")
    if type(record) is not ObjectiveControlRecord:
        raise GameLifecycleError(
            "Resolved Primary scoring boundary requires an ObjectiveControlRecord."
        )
    if type(scoring_boundary_kind) is not PrimaryScoringBoundaryKind:
        raise GameLifecycleError("Resolved Primary scoring boundary requires a typed kind.")
    transaction_ids = _primary_transaction_ids_for_evidence(
        state=state,
        evidence_id=evidence_id,
    )
    resolved = PrimaryScoringBoundaryLifecycle.resolved(
        record=record,
        scoring_boundary_kind=scoring_boundary_kind,
        scoring_player_id=scoring_player_id,
        scoring_commit_checkpoint_id=scoring_commit_checkpoint_id,
        scoring_commit_checkpoint_hash=scoring_commit_checkpoint_hash,
        evidence_id=evidence_id,
        primary_transaction_ids=transaction_ids,
    )
    retained = tuple(
        row
        for row in state.primary_scoring_boundary_lifecycles
        if not (
            row.objective_control_record_id == record.record_id
            and row.scoring_boundary_kind is scoring_boundary_kind
            and row.scoring_player_id == scoring_player_id
        )
    )
    state.replace_primary_scoring_boundary_lifecycles(_sorted_lifecycles((*retained, resolved)))
    validate_primary_scoring_boundary_lifecycles(
        state=state,
        require_complete_inventory=False,
    )


def pending_primary_scoring_boundary_keys(
    *,
    state: GameState,
) -> frozenset[tuple[str, PrimaryScoringBoundaryKind, str]]:
    return frozenset(
        (row.objective_control_record_id, row.scoring_boundary_kind, row.scoring_player_id)
        for row in state.primary_scoring_boundary_lifecycles
        if row.status is not PrimaryScoringBoundaryStatus.RESOLVED
    )


def validate_primary_scoring_boundary_lifecycles(
    *,
    state: GameState,
    require_complete_inventory: bool = True,
) -> None:
    """Require lifecycle rows to match OC inventory, evidence, and current battle context."""
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError(
            "Primary scoring boundary lifecycle validation requires GameState."
        )
    rows = tuple(state.primary_scoring_boundary_lifecycles)
    if any(type(row) is not PrimaryScoringBoundaryLifecycle for row in rows):
        raise GameLifecycleError(
            "GameState primary_scoring_boundary_lifecycles must contain typed rows."
        )
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, PrimaryScoringBoundaryKind, str]] = set()
    pending_windows: set[str] = set()
    pending_request_ids: set[str] = set()
    records_by_id = {record.record_id: record for record in state.objective_control_records}
    evidence_by_key = {
        (
            evidence.objective_control_record_id,
            evidence.scoring_boundary_kind,
            evidence.scoring_player_id,
        ): evidence
        for evidence in state.primary_scoring_state_evidence_records
    }
    required = _required_boundary_keys(state=state)
    for row in rows:
        if row.lifecycle_id in seen_ids:
            raise GameLifecycleError("Primary scoring boundary lifecycle identity is duplicated.")
        key = (row.objective_control_record_id, row.scoring_boundary_kind, row.scoring_player_id)
        if key in seen_keys:
            raise GameLifecycleError("Primary scoring boundary lifecycle key is duplicated.")
        seen_ids.add(row.lifecycle_id)
        seen_keys.add(key)
        record = records_by_id.get(row.objective_control_record_id)
        if record is None:
            raise GameLifecycleError(
                "Primary scoring boundary lifecycle references a missing Objective Control record."
            )
        if _record_hash(record) != row.objective_control_record_hash:
            raise GameLifecycleError(
                "Primary scoring boundary lifecycle Objective Control hash drifted."
            )
        if key not in required:
            raise GameLifecycleError(
                "Primary scoring boundary lifecycle is not required for the stored record."
            )
        evidence = evidence_by_key.get(key)
        if row.status is not PrimaryScoringBoundaryStatus.RESOLVED:
            if evidence is not None:
                raise GameLifecycleError(
                    "Pending Primary scoring boundary must not have committed evidence."
                )
            _validate_pending_matches_current_battle(state=state, record=record)
            if row.status is PrimaryScoringBoundaryStatus.ACTION_DEFERRED:
                _validate_action_deferral(state=state, record=record, row=row)
            if row.status is PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED and not (
                _has_committed_secondary_at_record(
                    state=state, record=record, record_hash=row.objective_control_record_hash
                )
            ):
                raise GameLifecycleError(
                    "Deferred end-of-battle Primary scoring requires a committed "
                    "Secondary at this checkpoint."
                )
            if row.pending_window is not None:
                pending_windows.add(row.pending_window)
            if row.pending_decision_request_id is not None:
                pending_request_ids.add(row.pending_decision_request_id)
            continue
        if evidence is None:
            raise GameLifecycleError(
                "Resolved Primary scoring boundary requires committed evidence."
            )
        if (
            row.evidence_id != evidence.evidence_id
            or row.scoring_commit_checkpoint_id != evidence.scoring_commit_checkpoint_id
            or row.scoring_commit_checkpoint_hash != evidence.scoring_commit_checkpoint_hash
        ):
            raise GameLifecycleError(
                "Resolved Primary scoring boundary lifecycle drifted from committed evidence."
            )
        expected_transaction_ids = _primary_transaction_ids_for_evidence(
            state=state,
            evidence_id=evidence.evidence_id,
        )
        if row.primary_transaction_ids != expected_transaction_ids:
            raise GameLifecycleError(
                "Resolved Primary scoring boundary transactions drifted from the ledger."
            )
    if len(pending_windows) > 1 or len(pending_request_ids) > 1:
        raise GameLifecycleError(
            "Pending Primary scoring boundaries must share one lifecycle window and request."
        )
    pending_keys = set(pending_primary_scoring_boundary_keys(state=state))
    resolved_keys = {
        (row.objective_control_record_id, row.scoring_boundary_kind, row.scoring_player_id)
        for row in rows
        if row.status is PrimaryScoringBoundaryStatus.RESOLVED
    }
    evidenced_keys = set(evidence_by_key)
    if pending_keys & resolved_keys:
        raise GameLifecycleError(
            "Primary scoring boundary lifecycle cannot be both pending and resolved."
        )
    if pending_keys & evidenced_keys:
        raise GameLifecycleError("Pending Primary scoring boundary also has committed evidence.")
    if require_complete_inventory and (
        pending_keys | resolved_keys != required or seen_keys != required
    ):
        raise GameLifecycleError(
            "Primary scoring boundary lifecycle registry is incomplete or unexpected."
        )
    if resolved_keys != evidenced_keys:
        raise GameLifecycleError(
            "Resolved Primary scoring boundary lifecycle registry drifted from committed evidence."
        )


def validate_pending_primary_scoring_boundary_restore_authority(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    pending_decision_requests: tuple[DecisionRequest, ...],
) -> None:
    """Prove a pending scoreable boundary from queue head and append-only OC events."""
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Pending Primary scoring restore requires GameState.")
    if type(event_records) is not tuple or any(
        type(event) is not EventRecord for event in event_records
    ):
        raise GameLifecycleError("Pending Primary scoring restore requires typed event records.")
    if type(pending_decision_requests) is not tuple or any(
        type(request) is not DecisionRequest for request in pending_decision_requests
    ):
        raise GameLifecycleError(
            "Pending Primary scoring restore requires typed pending decision requests."
        )
    battle_end_rows = tuple(
        row
        for row in state.primary_scoring_boundary_lifecycles
        if row.status is PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED
    )
    if battle_end_rows:
        from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
            PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
        )

        _validate_pending_objective_control_events(
            state=state,
            event_records=event_records,
            record_ids={row.objective_control_record_id for row in battle_end_rows},
        )
        waiting = {
            (row.objective_control_record_id, row.scoring_player_id) for row in battle_end_rows
        }
        if any(
            event.event_type == PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT
            and isinstance(event.payload, dict)
            and event.payload.get("scoring_boundary_kind")
            == PrimaryScoringBoundaryKind.END_OF_BATTLE.value
            and any(
                event.payload.get("objective_control_record_id") == record_id
                and event.payload.get("scoring_player_id") == player_id
                for record_id, player_id in waiting
            )
            for event in event_records
        ):
            raise GameLifecycleError("Deferred end-of-battle Primary has already committed.")
    pending_rows = tuple(
        row
        for row in state.primary_scoring_boundary_lifecycles
        if row.status is PrimaryScoringBoundaryStatus.PENDING
    )
    if not pending_rows:
        return
    request_ids = {row.pending_decision_request_id for row in pending_rows}
    windows = {row.pending_window for row in pending_rows}
    if len(request_ids) != 1 or len(windows) != 1:
        raise GameLifecycleError(
            "Pending Primary scoring restore requires one window and request identity."
        )
    pending_request_id = next(iter(request_ids))
    if pending_request_id is None:
        raise GameLifecycleError("Pending Primary scoring restore requires a decision request.")
    pending_window = next(iter(windows))
    if pending_window is None:
        raise GameLifecycleError("Pending Primary scoring restore requires a pending window.")
    if pending_decision_requests:
        queue_head = pending_decision_requests[0]
        if queue_head.request_id != pending_request_id:
            raise GameLifecycleError(
                "Pending Primary scoring boundary request does not match the queue head."
            )
        _validate_pending_window_decision_authority(
            pending_window=pending_window,
            queue_head=queue_head,
            event_records=event_records,
        )
    elif pending_window == PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY:
        # One native casualty may already be applied while the next is not enqueued.
        _require_scoring_wait_receipt(state=state, waiting=pending_rows[0], events=event_records)
    else:
        raise GameLifecycleError(
            "Pending Primary scoring boundary has no corresponding queue authority."
        )
    _validate_pending_objective_control_events(
        state=state,
        event_records=event_records,
        record_ids={row.objective_control_record_id for row in pending_rows},
    )


def _validate_pending_objective_control_events(
    *, state: GameState, event_records: tuple[EventRecord, ...], record_ids: set[str]
) -> None:
    for record_id in record_ids:
        matches = tuple(
            event
            for event in event_records
            if event.event_type == _OBJECTIVE_CONTROL_BOUNDARY_EVENT_TYPE
            and isinstance(event.payload, dict)
            and event.payload.get("record_ids") == [record_id]
        )
        if len(matches) != 1:
            raise GameLifecycleError(
                "Pending Primary scoring boundary has no corresponding event authority."
            )
        payload = matches[0].payload
        if not isinstance(payload, dict):
            raise GameLifecycleError(
                "Pending Primary scoring Objective Control event payload is invalid."
            )
        record = next(
            stored for stored in state.objective_control_records if stored.record_id == record_id
        )
        if (
            payload.get("game_id") != record.game_id
            or payload.get("battle_round") != record.battle_round
            or payload.get("phase") != record.phase
        ):
            raise GameLifecycleError(
                "Pending Primary scoring Objective Control event context drifted."
            )


def _validate_pending_window_decision_authority(
    *,
    pending_window: str,
    queue_head: DecisionRequest,
    event_records: tuple[EventRecord, ...],
) -> None:
    allowed_decision_types = _pending_window_decision_types(pending_window)
    if queue_head.decision_type not in allowed_decision_types:
        raise GameLifecycleError(
            "Pending Primary scoring window does not match the queue-head decision family."
        )
    event_type = _PENDING_WINDOW_PROVENANCE_EVENT_TYPES[pending_window]
    matches = tuple(
        event
        for event in event_records
        if event.event_type == event_type
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == queue_head.request_id
    )
    if len(matches) != 1:
        raise GameLifecycleError("Pending Primary scoring window lacks exact event provenance.")
    payload = matches[0].payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Pending Primary scoring window provenance payload is invalid.")
    if event_type == "decision_requested":
        if payload != queue_head.to_payload():
            raise GameLifecycleError(
                "Pending Primary scoring window decision request provenance drifted."
            )
        return
    decision_type = payload.get("decision_type")
    if decision_type is not None and decision_type != queue_head.decision_type:
        raise GameLifecycleError("Pending Primary scoring window event decision type drifted.")
    actor_id = payload.get("actor_id")
    if actor_id is not None and actor_id != queue_head.actor_id:
        raise GameLifecycleError("Pending Primary scoring window event actor drifted.")


def _pending_window_decision_types(pending_window: str) -> frozenset[str]:
    from warhammer40k_core.engine.catalog_any_phase_once_per_battle import (
        SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE,
    )
    from warhammer40k_core.engine.coherency_cleanup_decisions import (
        SELECT_COHERENCY_CASUALTY_DECISION_TYPE,
    )
    from warhammer40k_core.engine.damage_allocation import (
        SELECT_DESTRUCTION_REACTION_DECISION_TYPE,
    )
    from warhammer40k_core.engine.healing import SELECT_HEALING_MODEL_DECISION_TYPE
    from warhammer40k_core.engine.healing_revival import (
        SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE,
    )
    from warhammer40k_core.engine.mission_decisions import TACTICAL_SECONDARY_SCORE_DECISION_TYPE
    from warhammer40k_core.engine.primary_mission_choices import (
        SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
    )
    from warhammer40k_core.engine.return_on_death import (
        SUBMIT_RETURN_ON_DEATH_PLACEMENT_DECISION_TYPE,
    )
    from warhammer40k_core.engine.sequencing import SEQUENCING_DECISION_TYPE
    from warhammer40k_core.engine.turn_end_hooks import (
        SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE,
    )

    families = {
        PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY: frozenset(
            {SELECT_COHERENCY_CASUALTY_DECISION_TYPE}
        ),
        PRIMARY_SCORING_PENDING_WINDOW_MISSION_TURN_END: frozenset(
            {
                SEQUENCING_DECISION_TYPE,
                SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
                TACTICAL_SECONDARY_SCORE_DECISION_TYPE,
            }
        ),
        PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED: frozenset(
            {
                SELECT_CATALOG_ANY_PHASE_ONCE_PER_BATTLE_DECISION_TYPE,
                SELECT_HEALING_MODEL_DECISION_TYPE,
                SUBMIT_HEALING_REVIVAL_PLACEMENT_DECISION_TYPE,
                SELECT_DESTRUCTION_REACTION_DECISION_TYPE,
            }
        ),
        PRIMARY_SCORING_PENDING_WINDOW_RETURN_ON_DEATH: frozenset(
            {SUBMIT_RETURN_ON_DEATH_PLACEMENT_DECISION_TYPE}
        ),
        PRIMARY_SCORING_PENDING_WINDOW_TURN_END_FACTION_RULE: frozenset(
            {SEQUENCING_DECISION_TYPE, SELECT_FACTION_RULE_TURN_END_OPTION_DECISION_TYPE}
        ),
        PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE: frozenset(
            {SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE}
        ),
    }
    allowed = families.get(pending_window)
    if allowed is None:
        raise GameLifecycleError("Pending Primary scoring window is not a legal pending window.")
    return allowed


def _required_boundary_keys(
    *,
    state: GameState,
) -> set[tuple[str, PrimaryScoringBoundaryKind, str]]:
    if state.mission_setup is None:
        if state.objective_control_records or state.primary_scoring_boundary_lifecycles:
            raise GameLifecycleError(
                "Primary scoring boundary lifecycle requires MissionSetup when records exist."
            )
        return set()
    from warhammer40k_core.engine.missions import mission_scoring_policies_from_setup

    policies = mission_scoring_policies_from_setup(state.mission_setup)
    return {
        (record.record_id, kind, player_id)
        for record in state.objective_control_records
        for kind, player_id in required_primary_scoring_boundaries(
            policies=policies,
            record=record,
            turn_order=state.turn_order,
        )
    }


def _validate_action_deferral(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    row: PrimaryScoringBoundaryLifecycle,
) -> None:
    from warhammer40k_core.engine.missions import mission_scoring_policies_from_setup
    from warhammer40k_core.engine.primary_mission_boundary_checkpoint import (
        mission_action_prior_uses_from_checkpoint,
    )

    if state.mission_setup is None:
        raise GameLifecycleError("Action-deferred Primary scoring requires a mission.")
    policy = mission_scoring_policies_from_setup(state.mission_setup).policy_for_player(
        row.scoring_player_id
    )
    actions = primary_scoring_dependency_actions(state=state, policy=policy, record=record)
    applicable_ids = {
        action.action_id
        for action in actions
        if action.status is not MissionActionStatus.COMPLETED
        or (
            action.completed_battle_round == record.battle_round
            and action.completed_phase == record.phase
        )
    }
    started_ids = {
        action.action_id for action in actions if action.status is MissionActionStatus.STARTED
    }
    authority = next(
        (
            value
            for value in state.objective_control_record_authorities
            if value.objective_control_record_id == record.record_id
        ),
        None,
    )
    checkpoint_action_ids: set[str] = (
        set()
        if authority is None
        else {
            entry.action_id
            for entry in mission_action_prior_uses_from_checkpoint(authority.boundary_checkpoint)
        }
    )
    pending_ids = set(row.pending_action_ids)
    if not started_ids <= pending_ids or not pending_ids <= applicable_ids & checkpoint_action_ids:
        raise GameLifecycleError(
            "Action-deferred Primary scoring requires exact checkpoint Actions."
        )
    if not _has_committed_secondary_at_record(
        state=state,
        record=record,
        record_hash=row.objective_control_record_hash,
        action_ids=row.pending_action_ids,
    ):
        raise GameLifecycleError(
            "Action-deferred Primary scoring requires a Secondary commit "
            "bound to these pending Actions."
        )


def _has_committed_secondary_at_record(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    record_hash: str,
    action_ids: tuple[str, ...] | None = None,
) -> bool:
    from warhammer40k_core.engine.secondary_scoring_state_evidence import (
        SECONDARY_SCORING_STATE_EVIDENCE_ID_KEY,
    )

    evidence_ids = tuple(
        evidence.evidence_id
        for evidence in state.secondary_scoring_state_evidence_records
        if evidence.objective_control_record_id == record.record_id
        and evidence.objective_control_record_hash == record_hash
        and evidence.active_player_id == record.active_player_id
        and (action_ids is None or evidence.deferred_primary_action_ids == action_ids)
    )
    return any(
        tx.source_kind
        in {VictoryPointSourceKind.FIXED_SECONDARY, VictoryPointSourceKind.TACTICAL_SECONDARY}
        and isinstance(tx.metadata, dict)
        and tx.metadata.get(SECONDARY_SCORING_STATE_EVIDENCE_ID_KEY) in evidence_ids
        for ledger in state.victory_point_ledgers
        for tx in ledger.transactions
    )


def _validate_pending_matches_current_battle(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
) -> None:
    current_phase = state.current_battle_phase
    if (
        state.active_player_id is None
        or current_phase is None
        or record.battle_round != state.battle_round
        or record.active_player_id != state.active_player_id
        or record.phase != current_phase.value
    ):
        raise GameLifecycleError(
            "Primary scoring boundary remains unclosed after the lifecycle has advanced."
        )


def _primary_transaction_ids_for_evidence(
    *,
    state: GameState,
    evidence_id: str,
) -> tuple[str, ...]:
    requested = _identifier("evidence_id", evidence_id)
    transaction_ids: list[str] = []
    for ledger in state.victory_point_ledgers:
        for transaction in ledger.transactions:
            if transaction.source_kind is not VictoryPointSourceKind.PRIMARY:
                continue
            if not isinstance(transaction.metadata, dict):
                raise GameLifecycleError("Primary VP transaction metadata must be an object.")
            if transaction.metadata.get("primary_scoring_state_evidence_id") != requested:
                continue
            transaction_ids.append(transaction.transaction_id)
    return tuple(sorted(transaction_ids))


def _sorted_lifecycles(
    rows: tuple[PrimaryScoringBoundaryLifecycle, ...],
) -> list[PrimaryScoringBoundaryLifecycle]:
    return sorted(
        rows,
        key=lambda row: (
            row.objective_control_record_id,
            row.scoring_boundary_kind.value,
            row.scoring_player_id,
            row.lifecycle_id,
        ),
    )


def _record_hash(record: ObjectiveControlRecord) -> str:
    from warhammer40k_core.engine.primary_scoring_spatial_evidence import (
        objective_control_record_hash,
    )

    return objective_control_record_hash(record)


def _content_payload(
    *,
    schema_version: str,
    objective_control_record_id: str,
    objective_control_record_hash: str,
    scoring_boundary_kind: PrimaryScoringBoundaryKind,
    scoring_player_id: str,
    status: PrimaryScoringBoundaryStatus,
    pending_window: str | None,
    pending_decision_request_id: str | None,
    scoring_commit_checkpoint_id: str | None,
    scoring_commit_checkpoint_hash: str | None,
    evidence_id: str | None,
    primary_transaction_ids: tuple[str, ...],
    pending_action_ids: tuple[str, ...],
) -> dict[str, object]:
    content: dict[str, object] = {
        "schema_version": schema_version,
        "objective_control_record_id": objective_control_record_id,
        "objective_control_record_hash": objective_control_record_hash,
        "scoring_boundary_kind": scoring_boundary_kind.value,
        "scoring_player_id": scoring_player_id,
        "status": status.value,
        "pending_window": pending_window,
        "pending_decision_request_id": pending_decision_request_id,
        "scoring_commit_checkpoint_id": scoring_commit_checkpoint_id,
        "scoring_commit_checkpoint_hash": scoring_commit_checkpoint_hash,
        "evidence_id": evidence_id,
        "primary_transaction_ids": list(primary_transaction_ids),
    }
    if pending_action_ids:
        content["pending_action_ids"] = list(pending_action_ids)
    return content


def _payload_object(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise GameLifecycleError("Primary scoring boundary lifecycle payload must be an object.")
    raw = cast(dict[str, object], payload)
    expected = tuple(PrimaryScoringBoundaryLifecyclePayload.__annotations__)
    missing = [key for key in expected if key not in raw and key != "pending_action_ids"]
    if missing:
        raise GameLifecycleError(
            f"Primary scoring boundary lifecycle payload missing field: {missing[0]}."
        )
    unexpected = [key for key in raw if key not in expected]
    if unexpected:
        raise GameLifecycleError(
            "Primary scoring boundary lifecycle payload contains unexpected field: "
            f"{unexpected[0]}."
        )
    return raw


def _boundary_kind_from_token(value: object) -> PrimaryScoringBoundaryKind:
    if value == PrimaryScoringBoundaryKind.ORDINARY.value:
        return PrimaryScoringBoundaryKind.ORDINARY
    if value == PrimaryScoringBoundaryKind.END_OF_BATTLE.value:
        return PrimaryScoringBoundaryKind.END_OF_BATTLE
    raise GameLifecycleError("Primary scoring boundary lifecycle kind is invalid.")


def _status_from_token(value: object) -> PrimaryScoringBoundaryStatus:
    if value == PrimaryScoringBoundaryStatus.PENDING.value:
        return PrimaryScoringBoundaryStatus.PENDING
    if value == PrimaryScoringBoundaryStatus.ACTION_DEFERRED.value:
        return PrimaryScoringBoundaryStatus.ACTION_DEFERRED
    if value == PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED.value:
        return PrimaryScoringBoundaryStatus.BATTLE_END_DEFERRED
    if value == PrimaryScoringBoundaryStatus.RESOLVED.value:
        return PrimaryScoringBoundaryStatus.RESOLVED
    raise GameLifecycleError("Primary scoring boundary lifecycle status is invalid.")


def _optional_identifier(field_name: str, value: object) -> str | None:
    if value is None:
        return None
    return _identifier(field_name, value)


def _identifier_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    return tuple(_identifier(field_name, value) for value in cast(tuple[object, ...], values))


_identifier = IdentifierValidator(GameLifecycleError)


__all__ = (
    "LEGAL_PRIMARY_SCORING_PENDING_WINDOWS",
    "PRIMARY_SCORING_BOUNDARY_LIFECYCLE_SCHEMA",
    "PRIMARY_SCORING_PENDING_WINDOW_COHERENCY_CASUALTY",
    "PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED",
    "PRIMARY_SCORING_PENDING_WINDOW_PRIMARY_MISSION_CHOICE",
    "PRIMARY_SCORING_PENDING_WINDOW_RETURN_ON_DEATH",
    "PRIMARY_SCORING_PENDING_WINDOW_TURN_END_FACTION_RULE",
    "PrimaryScoringBoundaryLifecycle",
    "PrimaryScoringBoundaryLifecyclePayload",
    "PrimaryScoringBoundaryStatus",
    "defer_primary_scoring_boundary_for_actions",
    "mark_pending_primary_scoring_boundaries",
    "pending_primary_scoring_boundary_keys",
    "require_primary_scoring_wait_consumed",
    "resolve_primary_scoring_boundary_lifecycle",
    "retain_end_of_battle_primary_boundaries",
    "validate_pending_primary_scoring_boundary_restore_authority",
    "validate_primary_scoring_boundary_lifecycles",
)
