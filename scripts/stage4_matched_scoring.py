"""Matched Stage 4 Hold/Screen continuations through the resolved A2 Primary boundary."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from threading import get_ident
from unittest.mock import patch

from scripts import stage4_native_admission as native
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine import mission_turn_end_sequencing
from warhammer40k_core.engine import primary_scoring_boundary as primary
from warhammer40k_core.engine.event_log import EventLog
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.objective_control import ObjectiveControlRecord
from warhammer40k_core.engine.objective_control_record_authority import (
    objective_control_record_hash,
)
from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
    PrimaryScoringBoundaryLifecycle,
    PrimaryScoringBoundaryStatus,
)
from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
    primary_scoring_commit_checkpoint_from_events,
)
from warhammer40k_core.engine.primary_scoring_state_evidence import PrimaryScoringBoundaryKind
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry

BOUNDARY = (2, native.bench.A, "fight", "turn_end")
ARM_OPTIONS = {"hold": native.bench.HOLD, "screen": native.bench.NORMAL}
CAPS = {
    "prefix_submissions_per_seed": 96,
    "immediate_submissions_per_fork": 2,
    "continuation_submissions_per_arm": 48,
    "wall_seconds_per_pair": 360,
}

Row = native.Row
need = native.need


def _resolved_primary_boundary(
    record: ObjectiveControlRecord,
    lifecycles: Iterable[PrimaryScoringBoundaryLifecycle],
) -> PrimaryScoringBoundaryLifecycle | None:
    matches = [
        row
        for row in lifecycles
        if row.objective_control_record_id == record.record_id
        and row.scoring_player_id == BOUNDARY[1]
        and row.scoring_boundary_kind is PrimaryScoringBoundaryKind.ORDINARY
    ]
    native._require_integrity(len(matches) <= 1, "pilot_scoring_lifecycle_duplicate")
    if not matches:
        return None
    (lifecycle,) = matches
    native._require_integrity(
        lifecycle.objective_control_record_hash == objective_control_record_hash(record),
        "pilot_scoring_lifecycle_control_drift",
    )
    if lifecycle.status is PrimaryScoringBoundaryStatus.RESOLVED:
        return lifecycle
    return None


@dataclass(frozen=True, slots=True)
class _A2PrimarySnapshot:
    lifecycle: PrimaryScoringBoundaryLifecycle
    commit_event_id: str
    event_count: int
    event_prefix_sha256: str
    ledgers: tuple[Row, ...]


@contextmanager
def _observe_a2_primary(game_id: str) -> Iterator[list[_A2PrimarySnapshot]]:
    """Observe the native scorer return only for this worker and game."""
    snapshots: list[_A2PrimarySnapshot] = []
    score = primary.score_primary_player_boundary
    owner = get_ident()

    def observe(
        *,
        state: GameState,
        record: ObjectiveControlRecord,
        scoring_player_id: str,
        end_of_battle: bool,
        event_log: EventLog | None = None,
        runtime_modifier_registry: RuntimeModifierRegistry | None = None,
    ) -> None:
        watch = (
            get_ident() == owner
            and state.game_id == record.game_id == game_id
            and (record.battle_round, record.active_player_id, record.phase, record.timing.value)
            == BOUNDARY
            and scoring_player_id == BOUNDARY[1]
            and not end_of_battle
            and _resolved_primary_boundary(record, state.primary_scoring_boundary_lifecycles)
            is None
        )
        score(
            state=state,
            record=record,
            scoring_player_id=scoring_player_id,
            end_of_battle=end_of_battle,
            event_log=event_log,
            runtime_modifier_registry=runtime_modifier_registry,
        )
        if not watch:
            return
        lifecycle = _resolved_primary_boundary(record, state.primary_scoring_boundary_lifecycles)
        native._require_integrity(
            lifecycle is not None and event_log is not None,
            "pilot_scoring_snapshot_unresolved",
        )
        assert lifecycle is not None
        assert event_log is not None
        index, commit = primary_scoring_commit_checkpoint_from_events(
            event_records=event_log.records,
            objective_control_record_id=lifecycle.objective_control_record_id,
            scoring_boundary_kind=lifecycle.scoring_boundary_kind.value,
            scoring_player_id=lifecycle.scoring_player_id,
        )
        native._require_integrity(
            commit.checkpoint_id == lifecycle.scoring_commit_checkpoint_id
            and commit.checkpoint_hash == lifecycle.scoring_commit_checkpoint_hash,
            "pilot_scoring_snapshot_commit_drift",
        )
        events = event_log.to_payload()
        snapshots.append(
            _A2PrimarySnapshot(
                lifecycle=lifecycle,
                commit_event_id=events[index]["event_id"],
                event_count=len(events),
                event_prefix_sha256=native.payload_digest(events),
                ledgers=tuple(
                    deepcopy(ledger.to_payload()) for ledger in state.victory_point_ledgers
                ),
            )
        )

    # Mission turn-end sequencing keeps a separate import of the same scorer.
    native._require_integrity(
        mission_turn_end_sequencing.score_primary_player_boundary is score,
        "pilot_scoring_observer_binding",
    )
    with (
        patch.object(primary, "score_primary_player_boundary", observe),
        patch.object(mission_turn_end_sequencing, "score_primary_player_boundary", observe),
    ):
        yield snapshots


def _continue_arm(session: LocalGameSession) -> tuple[Row, _A2PrimarySnapshot]:
    """Apply the fixed policy and independently reproduce the resolved A2 ledger."""
    state = session.lifecycle.state
    assert state is not None
    with _observe_a2_primary(state.game_id) as snapshots:
        _continue_to_a2_primary(session, snapshots)
    native._require_integrity(len(snapshots) == 1, "pilot_scoring_snapshot_count")
    with _observe_a2_primary(state.game_id) as replayed:
        endpoint = native.bench.strict_checkpoint(session)
    # Strict restore replays the checkpoint before the independent replay check.
    native._require_integrity(
        bool(replayed) and all(snapshot == snapshots[0] for snapshot in replayed),
        "pilot_scoring_snapshot_replay_drift",
    )
    return endpoint, snapshots[0]


def _continue_to_a2_primary(session: LocalGameSession, snapshots: list[_A2PrimarySnapshot]) -> None:
    bench = native.bench
    need(
        native.split.coordinates(bench.actor(session)) == (*native.A2, "select_movement_unit"),
        "pilot_continuation_start",
    )
    for step in range(CAPS["continuation_submissions_per_arm"] + 1):
        if snapshots:
            return
        need(step < CAPS["continuation_submissions_per_arm"], "pilot_continuation_cap")
        context = bench.actor(session)
        round_id, player, phase, kind = native.split.coordinates(context)
        need(
            (round_id, player) == native.A2[:2]
            and phase in {"movement", "shooting", "charge", "fight"},
            "pilot_scoring_boundary_missed",
        )
        if kind == bench.MOVE_ACTION:
            action = bench.finite(context, bench.HOLD)
        else:
            need(
                kind
                in {
                    "select_movement_unit",
                    "select_shooting_unit",
                    "select_charging_unit",
                    "start_mission_action",
                    "use_stratagem",
                    "submit_stratagem_target_proposal",
                },
                "pilot_unsupported_continuation",
            )
            action = native._ordinary(context)
        bench.commit(session, context, action)
    raise native.intake.IntakeGap("pilot_continuation_cap")


def _boundary_margin_gain(origin: Row, endpoint: Row, snapshot: _A2PrimarySnapshot) -> int:
    need(
        origin["lifecycle"]["config"] == endpoint["lifecycle"]["config"],
        "pilot_endpoint_config_drift",
    )
    start = origin["lifecycle"]["state"]
    end = endpoint["lifecycle"]["state"]
    prior_controls = start["objective_control_records"]
    controls = end["objective_control_records"]
    need(controls[: len(prior_controls)] == prior_controls, "pilot_objective_history_drift")
    turn_ends = [row for row in controls[len(prior_controls) :] if row["timing"] == "turn_end"]
    need(
        len(turn_ends) == 1
        and tuple(
            turn_ends[0][key] for key in ("battle_round", "active_player_id", "phase", "timing")
        )
        == BOUNDARY,
        "pilot_scoring_boundary_drift",
    )
    record = ObjectiveControlRecord.from_payload(turn_ends[0])
    lifecycles = (
        PrimaryScoringBoundaryLifecycle.from_payload(row)
        for row in end["primary_scoring_boundary_lifecycles"]
    )
    resolved = _resolved_primary_boundary(record, lifecycles)
    need(resolved is not None, "pilot_scoring_boundary_unresolved")
    assert resolved is not None
    native._require_integrity(
        resolved == snapshot.lifecycle, "pilot_scoring_snapshot_lifecycle_drift"
    )
    origin_events = origin["lifecycle"]["decisions"]["event_log"]
    events = endpoint["lifecycle"]["decisions"]["event_log"]
    prefix = events[: snapshot.event_count]
    native._require_integrity(
        len(origin_events) < snapshot.event_count <= len(events)
        and prefix[: len(origin_events)] == origin_events
        and native.payload_digest(prefix) == snapshot.event_prefix_sha256,
        "pilot_scoring_snapshot_event_drift",
    )
    before = {row["player_id"]: row for row in start["victory_point_ledgers"]}
    after = {row["player_id"]: row for row in snapshot.ledgers}
    endpoint_ledgers = {row["player_id"]: row for row in end["victory_point_ledgers"]}
    need(
        set(before) == set(after) == set(endpoint_ledgers) == {native.bench.A, native.bench.B},
        "pilot_ledger_owners",
    )
    gains = {}
    for player, prior in before.items():
        final = after[player]
        initial = prior["transactions"]
        transactions = final["transactions"]
        need(transactions[: len(initial)] == initial, "pilot_ledger_prefix_drift")
        native._require_integrity(
            endpoint_ledgers[player]["transactions"][: len(transactions)] == transactions,
            "pilot_scoring_snapshot_ledger_drift",
        )
        delta = transactions[len(initial) :]
        need(
            all(
                (tx["battle_round"], tx["phase"], tx["scoring_timing"])
                == (BOUNDARY[0], BOUNDARY[2], BOUNDARY[3])
                and isinstance(tx["metadata"], dict)
                and tx["metadata"].get("objective_control_record_id") == turn_ends[0]["record_id"]
                for tx in delta
            ),
            "pilot_ledger_boundary_drift",
        )
        if player == BOUNDARY[1]:
            primary_ids = tuple(
                sorted(tx["transaction_id"] for tx in delta if tx["source_kind"] == "primary")
            )
            native._require_integrity(
                resolved.primary_transaction_ids == primary_ids,
                "pilot_scoring_lifecycle_transactions_drift",
            )
        gains[player] = final["victory_points"] - prior["victory_points"]
        need(gains[player] == sum(tx["amount"] for tx in delta), "pilot_ledger_delta_drift")
    return int(gains[native.bench.A] - gains[native.bench.B])


def run_pair(
    *,
    fixture_id: str,
    seed: str,
    config_sha256: str,
    origin: Row,
    forks: dict[str, LocalGameSession],
    proof: Row,
) -> int:
    """Continue the ordered native admission forks and return their one paired difference."""
    native._require_integrity(proof.get("status") == "eligible", "pilot_pair_admission_required")
    arms = proof["arms"]
    native._require_integrity(
        tuple(forks) == tuple(arms) == tuple(ARM_OPTIONS) and forks["hold"] is not forks["screen"],
        "pilot_fork_order_or_duplicate",
    )
    config = origin["lifecycle"]["config"]
    origin_hash = origin["content_hash"]
    native._require_integrity(
        config["game_id"] == fixture_id
        and origin["rng_state"]["seed"] == seed
        and native.payload_digest(config) == proof["config_sha256"] == config_sha256
        and native.payload_digest({k: v for k, v in origin.items() if k != "content_hash"})
        == proof["origin_commitments"]["checkpoint_sha256"]
        == origin_hash,
        "pilot_pair_origin_binding",
    )
    origin_decisions = origin["lifecycle"]["decisions"]
    origin_records = origin_decisions["records"]
    origin_events = origin_decisions["event_log"]
    try:
        restored = LocalGameSession.from_persistence_payload(origin)
        pending = restored.lifecycle.pending_decision_request()
        visible_id = native.bench.actor(restored).request["request_id"] if pending else None
    except native.intake.NATIVE_PREFLIGHT_ERRORS as exc:
        raise native.AdmissionIntegrityGap("pilot_pair_origin_restore") from exc
    native._require_integrity(
        pending is not None
        and visible_id == proof["origin_request_id"]
        and pending.decision_type == native.bench.MOVE_ACTION
        and pending.actor_id == BOUNDARY[1]
        and pending.payload["unit_instance_id"] == native.S,
        "pilot_pair_origin_request",
    )
    assert pending is not None
    authoritative_request = pending.to_payload()
    starts = {}
    for arm, expected_option in ARM_OPTIONS.items():
        start = forks[arm].to_persistence_payload()
        assert isinstance(start, dict)
        decisions = start["lifecycle"]["decisions"]
        records = decisions["records"]
        added = records[len(origin_records) :]
        native._require_integrity(
            start["content_hash"] == arms[arm]["checkpoint_sha256"]
            and arms[arm]["restored_from_sha256"] == origin_hash
            and start["lifecycle"]["config"] == config
            and start["rng_state"]["seed"] == seed
            and records[: len(origin_records)] == origin_records
            and decisions["event_log"][: len(origin_events)] == origin_events
            and len(added) == (1 if arm == "hold" else 2)
            and added[0]["request"] == authoritative_request
            and added[0]["result"]["selected_option_id"] == expected_option
            and (arm == "hold" or added[1]["request"]["decision_type"] == native.CHILD),
            "pilot_named_fork_binding",
        )
        starts[arm] = decisions
    native._require_integrity(
        arms["hold"]["checkpoint_sha256"] != arms["screen"]["checkpoint_sha256"],
        "pilot_fork_order_or_duplicate",
    )
    gains = {}
    for arm, session in forks.items():
        endpoint, snapshot = _continue_arm(session)
        decisions = endpoint["lifecycle"]["decisions"]
        start = starts[arm]
        native._require_integrity(
            endpoint["rng_state"]["seed"] == seed
            and decisions["records"][: len(start["records"])] == start["records"]
            and decisions["event_log"][: len(start["event_log"])] == start["event_log"],
            "pilot_endpoint_fork_drift",
        )
        gains[arm] = _boundary_margin_gain(origin, endpoint, snapshot)
    return gains["screen"] - gains["hold"]
