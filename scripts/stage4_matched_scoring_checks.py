"""Outcome-free protocol checks and synthetic ledger arithmetic."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from tests.shared.category_migration.phase11e_mission_scoring_cleanup_mission_lifecycle import (
    _battle_lifecycle,
)
from tests.shared.category_migration.phase17n_primary_scoring_boundary_lifecycle_bindings import (
    ObjectiveMarkerRole,
)
from tests.shared.category_migration.phase17n_primary_scoring_conditions_common_fixtures import (
    _phase17n_event_setup,
)
from tests.shared.category_migration.primary_boundary_scoring_builders import (
    _battlefield_dominance_lifecycle,
)
from tests.shared.category_migration.primary_boundary_state_and_geometry import (
    _place_player_on_role,
    _queue_pending_window,
)

from scripts import stage4_matched_scoring as pilot
from scripts.stage4_native_admission_checks import _noncandidate_inputs
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlResult,
    ObjectiveControlTiming,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.primary_scoring_boundary import (
    score_primary_objective_control_boundary,
)
from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
    PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED,
    PrimaryScoringBoundaryLifecycle,
)
from warhammer40k_core.engine.primary_scoring_state_evidence import PrimaryScoringBoundaryKind
from warhammer40k_core.engine.turn_end_boundary import determine_turn_end_control


def _checkpoint(*, end: bool, a: int = 0, b: int = 0) -> pilot.Row:
    record = ObjectiveControlRecord(
        record_id="synthetic-turn-end",
        game_id="synthetic-no-game",
        battlefield_id="synthetic-board",
        battle_round=2,
        active_player_id="player-a",
        phase="fight",
        timing=ObjectiveControlTiming.TURN_END,
        results=(
            ObjectiveControlResult.from_contributors(
                objective_id="synthetic-objective", contributors=()
            ),
        ),
    )
    resolved = PrimaryScoringBoundaryLifecycle.resolved(
        record=record,
        scoring_boundary_kind=PrimaryScoringBoundaryKind.ORDINARY,
        scoring_player_id="player-a",
        scoring_commit_checkpoint_id="synthetic-commit",
        scoring_commit_checkpoint_hash="a" * 64,
        evidence_id="synthetic-evidence",
        primary_transaction_ids=("synthetic-player-a",) if a else (),
    )
    return {
        "lifecycle": {
            "config": {"game_id": "synthetic-no-game"},
            "decisions": {"event_log": [{"event_id": "synthetic-commit-event"}] if end else []},
            "state": {
                "objective_control_records": [record.to_payload()] if end else [],
                "primary_scoring_boundary_lifecycles": [resolved.to_payload()] if end else [],
                "victory_point_ledgers": [
                    {
                        "player_id": player,
                        "victory_points": points,
                        "transactions": [
                            {
                                "transaction_id": "synthetic-" + player,
                                "source_kind": "primary" if player == "player-a" else "secondary",
                                "battle_round": 2,
                                "phase": "fight",
                                "scoring_timing": "turn_end",
                                "amount": points,
                                "metadata": {"objective_control_record_id": record.record_id},
                            }
                        ]
                        if points
                        else [],
                    }
                    for player, points in (("player-a", a), ("player-b", b))
                ],
            },
        },
    }


def _synthetic_snapshot(endpoint: pilot.Row) -> pilot._A2PrimarySnapshot:
    events = endpoint["lifecycle"]["decisions"]["event_log"]
    state = endpoint["lifecycle"]["state"]
    return pilot._A2PrimarySnapshot(
        lifecycle=PrimaryScoringBoundaryLifecycle.from_payload(
            state["primary_scoring_boundary_lifecycles"][0]
        ),
        commit_event_id="synthetic-commit-event",
        event_count=len(events),
        event_prefix_sha256=pilot.native.payload_digest(events),
        ledgers=tuple(deepcopy(state["victory_point_ledgers"])),
    )


class _SyntheticFork:
    def __init__(self, start: pilot.Row, endpoint: pilot.Row):
        self.start = start
        self.endpoint = endpoint

    def to_persistence_payload(self) -> pilot.Row:
        return deepcopy(self.start)


@pytest.fixture
def synthetic_pair(monkeypatch) -> pilot.Row:
    origin = _checkpoint(end=False)
    origin["rng_state"] = {"seed": "synthetic-seed"}
    pending = {
        "request_id": "synthetic-origin-request",
        "actor_id": "player-a",
        "decision_type": pilot.native.bench.MOVE_ACTION,
        "payload": {"unit_instance_id": pilot.native.S},
    }
    visible_id = "synthetic-view-request"
    restored = SimpleNamespace(
        lifecycle=SimpleNamespace(
            pending_decision_request=lambda: SimpleNamespace(**pending, to_payload=lambda: pending)
        ),
        context=SimpleNamespace(request={"request_id": visible_id}),
    )

    def restore(payload):
        assert payload == origin
        return restored

    monkeypatch.setattr(pilot.LocalGameSession, "from_persistence_payload", restore)
    monkeypatch.setattr(pilot.native.bench, "actor", lambda session: session.context)
    origin["lifecycle"]["decisions"] = {
        "records": [],
        "event_log": [{"event_type": "synthetic-origin"}],
        "queue": {"pending_requests": [pending]},
    }
    origin["content_hash"] = pilot.native.payload_digest(origin)
    config_sha = pilot.native.payload_digest(origin["lifecycle"]["config"])
    proof = {
        "status": "eligible",
        "origin_commitments": {"checkpoint_sha256": origin["content_hash"]},
        "origin_request_id": visible_id,
        "config_sha256": config_sha,
        "arms": {},
    }
    forks = {}
    for arm, option in pilot.ARM_OPTIONS.items():
        start = deepcopy(origin)
        del start["content_hash"]
        decisions = start["lifecycle"]["decisions"]
        decisions["queue"]["pending_requests"] = []
        decisions["records"].append({"request": pending, "result": {"selected_option_id": option}})
        if arm == "screen":
            decisions["records"].append({"request": {"decision_type": pilot.native.CHILD}})
        decisions["event_log"].append({"event_type": "synthetic-" + arm})
        start["content_hash"] = pilot.native.payload_digest(start)
        endpoint = deepcopy(start)
        endpoint["lifecycle"]["decisions"]["event_log"].append(
            {"event_id": "synthetic-commit-event"}
        )
        points = (4, 1) if arm == "hold" else (6, 2)
        endpoint["lifecycle"]["state"] = _checkpoint(end=True, a=points[0], b=points[1])[
            "lifecycle"
        ]["state"]
        forks[arm] = _SyntheticFork(start, endpoint)
        proof["arms"][arm] = {
            "checkpoint_sha256": start["content_hash"],
            "restored_from_sha256": origin["content_hash"],
        }
    return {
        "fixture_id": "synthetic-no-game",
        "seed": "synthetic-seed",
        "config_sha256": config_sha,
        "origin": origin,
        "forks": forks,
        "proof": proof,
    }


def test_pair_runner_reports_only_paired_boundary_gain(monkeypatch, synthetic_pair) -> None:
    selected = synthetic_pair
    observed = []

    def continue_fixture(fork):
        observed.append(fork)
        return fork.endpoint, _synthetic_snapshot(fork.endpoint)

    monkeypatch.setattr(pilot, "_continue_arm", continue_fixture)
    difference = pilot.run_pair(**selected)
    assert observed == list(selected["forks"].values())
    assert difference == 1


@pytest.mark.parametrize(
    ("drift", "reason"),
    [
        ("later_transaction", "pilot_ledger_boundary_drift"),
        ("later_turn_end", "pilot_scoring_boundary_drift"),
        ("other_config", "pilot_endpoint_config_drift"),
        ("other_player", "pilot_scoring_boundary_unresolved"),
        ("other_control_hash", "pilot_scoring_lifecycle_control_drift"),
        ("other_transaction", "pilot_scoring_lifecycle_transactions_drift"),
        ("snapshot_events", "pilot_scoring_snapshot_event_drift"),
        ("snapshot_ledger", "pilot_scoring_snapshot_ledger_drift"),
    ],
)
def test_metric_refuses_out_of_boundary_or_unpaired_evidence(drift: str, reason: str) -> None:
    origin = _checkpoint(end=False)
    screen = _checkpoint(end=True, a=4)
    state = screen["lifecycle"]["state"]
    snapshot = _synthetic_snapshot(screen)
    if drift == "later_transaction":
        state["victory_point_ledgers"][0]["transactions"][0]["scoring_timing"] = "phase_end"
    elif drift == "later_turn_end":
        later = deepcopy(state["objective_control_records"][0])
        later["active_player_id"] = "player-b"
        state["objective_control_records"].append(later)
    elif drift == "other_config":
        screen["lifecycle"]["config"]["game_id"] = "other-fixture"
    elif drift == "other_player":
        record = ObjectiveControlRecord.from_payload(state["objective_control_records"][0])
        state["primary_scoring_boundary_lifecycles"] = [
            PrimaryScoringBoundaryLifecycle.resolved(
                record=record,
                scoring_boundary_kind=PrimaryScoringBoundaryKind.ORDINARY,
                scoring_player_id="player-b",
                scoring_commit_checkpoint_id="synthetic-commit",
                scoring_commit_checkpoint_hash="a" * 64,
                evidence_id="synthetic-evidence",
                primary_transaction_ids=(),
            ).to_payload()
        ]
    elif drift == "other_control_hash":
        state["objective_control_records"][0]["battlefield_id"] = "other-battlefield"
    elif drift == "snapshot_events":
        screen["lifecycle"]["decisions"]["event_log"][0]["event_id"] = "other-event"
    else:
        state["victory_point_ledgers"][0]["transactions"][0]["transaction_id"] = "other-tx"
    if drift in {"later_transaction", "other_transaction"}:
        snapshot = _synthetic_snapshot(screen)
    with pytest.raises(pilot.native.intake.IntakeGap, match=reason):
        pilot._boundary_margin_gain(origin, screen, snapshot)


@pytest.mark.parametrize(
    ("drift", "reason"),
    [
        ("unadmitted", "pilot_pair_admission_required"),
        ("duplicate", "pilot_fork_order_or_duplicate"),
        ("reversed_order", "pilot_fork_order_or_duplicate"),
        ("swapped_forks", "pilot_named_fork_binding"),
        ("swapped_forks_with_proofs", "pilot_named_fork_binding"),
        ("other_checkpoint", "pilot_pair_origin_binding"),
        ("other_request", "pilot_pair_origin_request"),
        ("fork_uses_projected_request", "pilot_named_fork_binding"),
        ("other_origin_history", "pilot_named_fork_binding"),
        ("other_seed", "pilot_pair_origin_binding"),
        ("other_fixture", "pilot_pair_origin_binding"),
    ],
)
def test_pair_runner_rejects_unbound_forks_before_continuation(
    monkeypatch, synthetic_pair, drift: str, reason: str
) -> None:
    args = synthetic_pair
    forks = args["forks"]
    if drift == "unadmitted":
        args["proof"]["status"] = "ineligible"
    elif drift == "duplicate":
        forks["screen"] = forks["hold"]
    elif drift == "reversed_order":
        args["forks"] = dict(reversed(tuple(forks.items())))
    elif drift in {"swapped_forks", "swapped_forks_with_proofs"}:
        forks["hold"], forks["screen"] = forks["screen"], forks["hold"]
        if drift == "swapped_forks_with_proofs":
            arms = args["proof"]["arms"]
            arms["hold"], arms["screen"] = arms["screen"], arms["hold"]
    elif drift == "other_checkpoint":
        args["proof"]["origin_commitments"]["checkpoint_sha256"] = "other-checkpoint"
    elif drift == "other_request":
        args["proof"]["origin_request_id"] = "other-request"
    elif drift in {"other_origin_history", "fork_uses_projected_request"}:
        start = forks["screen"].start
        decisions = start["lifecycle"]["decisions"]
        if drift == "other_origin_history":
            decisions["event_log"].pop(0)
        else:
            decisions["records"][0]["request"] = {
                **decisions["records"][0]["request"],
                "request_id": args["proof"]["origin_request_id"],
            }
        del start["content_hash"]
        start["content_hash"] = pilot.native.payload_digest(start)
        args["proof"]["arms"]["screen"]["checkpoint_sha256"] = start["content_hash"]
    elif drift == "other_seed":
        args["seed"] = "other-seed"
    else:
        args["fixture_id"] = "other-fixture"
    monkeypatch.setattr(pilot, "_continue_arm", lambda _: pytest.fail("Unbound pair continued."))
    with pytest.raises(pilot.native.AdmissionIntegrityGap, match=reason):
        pilot.run_pair(**args)


@pytest.mark.parametrize("mode", ["duplicate", "reversed", "event_history_drift"])
def test_pair_runner_rejects_incorrect_endpoint_history(
    monkeypatch, synthetic_pair, mode: str
) -> None:
    args = synthetic_pair
    hold, screen = args["forks"].values()
    if mode == "duplicate":
        screen.endpoint = hold.endpoint
    elif mode == "reversed":
        hold.endpoint, screen.endpoint = screen.endpoint, hold.endpoint
    else:
        screen.endpoint["lifecycle"]["decisions"]["event_log"].pop(0)
    monkeypatch.setattr(
        pilot, "_continue_arm", lambda fork: (fork.endpoint, _synthetic_snapshot(fork.endpoint))
    )
    with pytest.raises(pilot.native.AdmissionIntegrityGap, match="pilot_endpoint_fork_drift"):
        pilot.run_pair(**args)


def test_native_noncandidate_rejects_different_case_family_before_mustering() -> None:
    config, row, game, seed = _noncandidate_inputs()
    config_sha = pilot.native.payload_digest(config.to_payload())
    mismatched = {**row, "family": "different-noncandidate-family", "a2_screen": [19.25, 36.5]}

    with pytest.raises(pilot.native.AdmissionIntegrityGap, match=r"^config_family_drift$") as exc:
        pilot.native.admit_seed(config, mismatched, game, pilot.CAPS, seed, config_sha)

    assert exc.value.details["diagnostics"] == {
        "stage": "config_binding",
        "last_accepted_decision": None,
        "failing_request": None,
    }


def test_native_noncandidate_pair_binds_distinct_request_ids(monkeypatch) -> None:
    config, row, game, seed = _noncandidate_inputs()
    assert config.game_id == "noncandidate-page-nine-a2-control"
    config_sha = pilot.native.payload_digest(config.to_payload())
    origin, forks, proof = pilot.native.admit_seed(config, row, game, pilot.CAPS, seed, config_sha)
    assert origin is not None
    assert proof["status"] == "eligible"
    projected_id = proof["origin_request_id"]
    decisions = origin["lifecycle"]["decisions"]
    request = decisions["queue"]["pending_requests"][0]
    assert projected_id.startswith("view-request-")
    assert request["request_id"].startswith("decision-request-")
    assert projected_id != request["request_id"]

    observed = []

    def stop_at_immediate_fork(session):
        checkpoint = session.to_persistence_payload()
        first = checkpoint["lifecycle"]["decisions"]["records"][len(decisions["records"])]
        assert first["request"]["request_id"] == request["request_id"]
        observed.append(session)
        return checkpoint, None

    def check_unscored_endpoint(start, endpoint, snapshot):
        assert snapshot is None
        assert start == origin
        assert (
            start["lifecycle"]["state"]["victory_point_ledgers"]
            == endpoint["lifecycle"]["state"]["victory_point_ledgers"]
        )
        return 0

    # Exercise native admission, restoration and both bindings without continuing to a score.
    monkeypatch.setattr(pilot, "_continue_arm", stop_at_immediate_fork)
    monkeypatch.setattr(pilot, "_boundary_margin_gain", check_unscored_endpoint)
    args = {
        "fixture_id": config.game_id,
        "seed": seed,
        "config_sha256": config_sha,
        "origin": origin,
        "forks": forks,
    }
    with pytest.raises(pilot.native.AdmissionIntegrityGap, match="pilot_pair_origin_request"):
        pilot.run_pair(**args, proof={**proof, "origin_request_id": request["request_id"]})
    assert observed == []
    assert pilot.run_pair(**args, proof=proof) == 0
    assert observed == [forks["hold"], forks["screen"]]


def test_native_noncandidate_turn_end_requires_resolved_player_a_lifecycle(monkeypatch) -> None:
    lifecycle = _battlefield_dominance_lifecycle(phase=BattlePhase.FIGHT, battle_round=2)
    state = lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    assert state.game_id == "phase11c-game"
    assert (
        state.mission_setup.primary_mission_assignment_for_player("player-a").primary_mission_id
        == "primary-battlefield-dominance"
    )
    session = SimpleNamespace(lifecycle=lifecycle)
    monkeypatch.setattr(pilot.native.bench, "actor", lambda _: None)
    monkeypatch.setattr(
        pilot.native.split, "coordinates", lambda _: (*pilot.native.A2, "select_movement_unit")
    )
    monkeypatch.setitem(pilot.CAPS, "continuation_submissions_per_arm", 0)
    decisions = lifecycle.decision_controller
    origin = {"lifecycle": lifecycle.to_payload()}
    record = determine_turn_end_control(
        state=state,
        decisions=decisions,
        completed_phase=BattlePhase.FIGHT,
        runtime_modifier_registry=None,
    )
    assert (
        pilot._resolved_primary_boundary(record, state.primary_scoring_boundary_lifecycles) is None
    )
    _queue_pending_window(
        lifecycle=lifecycle,
        pending_window=PRIMARY_SCORING_PENDING_WINDOW_PHASE_END_UNIT_DESTROYED,
    )
    (pending,) = state.primary_scoring_boundary_lifecycles
    assert pending.status.value == "pending"
    assert not pending.primary_transaction_ids
    assert (
        pilot._resolved_primary_boundary(record, state.primary_scoring_boundary_lifecycles) is None
    )

    with pytest.raises(pilot.native.intake.IntakeGap, match="pilot_continuation_cap"):
        pilot._continue_to_a2_primary(session, [])

    request = decisions.queue.peek_next()
    decisions.submit_result(
        DecisionResult.for_request(
            result_id="native-noncandidate-window-resolved",
            request=request,
            selected_option_id="continue",
        )
    )
    with pilot._observe_a2_primary(state.game_id) as snapshots:
        score_primary_objective_control_boundary(
            state=state, record=record, end_of_battle=False, event_log=decisions.event_log
        )
    (resolved,) = state.primary_scoring_boundary_lifecycles
    assert resolved.status.value == "resolved"
    assert resolved.scoring_player_id == "player-a"
    assert not resolved.primary_transaction_ids
    (snapshot,) = snapshots
    assert pilot._boundary_margin_gain(origin, {"lifecycle": lifecycle.to_payload()}, snapshot) == 0


@pytest.mark.parametrize(
    ("home_owner", "role", "a2_gain"),
    [
        ("player-b", ObjectiveMarkerRole.DEFENDER_HOME, 0),
        ("player-a", ObjectiveMarkerRole.ATTACKER_HOME, 2),
    ],
)
def test_native_a2_ledger_replays_before_any_b2_award(
    monkeypatch, home_owner, role, a2_gain
) -> None:
    setup = _phase17n_event_setup(
        layout_id="take-and-hold-vs-take-and-hold-layout-1",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="take-and-hold",
    )
    lifecycle = _battle_lifecycle(mission_setup=setup)
    state = lifecycle.state
    assert state is not None
    assert state.game_id == "phase11e-game"
    state.battle_round = 2
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    _place_player_on_role(state, player_id=home_owner, role=role)
    # Bind the historical Intercessor roster to the local policy's Screen role.
    (a_unit,) = [
        unit
        for army in state.army_definitions
        if army.player_id == "player-a"
        for unit in army.units
    ]
    monkeypatch.setattr(pilot.native, "S", a_unit.unit_instance_id)
    lifecycle = GameLifecycle.from_payload(lifecycle.to_payload())
    session = pilot.LocalGameSession(lifecycle=lifecycle)
    assert (
        session.advance_until_decision_or_terminal().status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    origin = session.to_persistence_payload()

    commit = pilot.native.bench.commit
    seen = []

    def record_facade_events(session, context, action):
        events = session.lifecycle.decision_controller.event_log
        before = len(events.records)
        commit(session, context, action)
        seen.append(
            [
                event.payload["objective_control_record_id"]
                for event in events.records[before:]
                if event.event_type == "primary_scoring_commit_checkpoint_recorded"
            ]
        )

    monkeypatch.setattr(pilot.native.bench, "commit", record_facade_events)
    scorer = pilot.primary.score_primary_player_boundary
    endpoint, snapshot = pilot._continue_arm(session)
    assert pilot.primary.score_primary_player_boundary is scorer
    assert pilot.mission_turn_end_sequencing.score_primary_player_boundary is scorer
    assert snapshot.lifecycle.scoring_player_id == "player-a"
    assert (
        snapshot.lifecycle.objective_control_record_id
        == "objective-control:round-02:player-a:fight:turn_end"
    )
    assert pilot._boundary_margin_gain(origin, endpoint, snapshot) == a2_gain
    assert len(snapshot.lifecycle.primary_transaction_ids) == bool(a2_gain)
    if home_owner == "player-b":
        a2 = snapshot.lifecycle.objective_control_record_id
        b2 = "objective-control:round-02:player-b:command:phase_end"
        assert [a2, b2] in seen
        (later,) = [
            transaction
            for ledger in endpoint["lifecycle"]["state"]["victory_point_ledgers"]
            for transaction in ledger["transactions"]
            if transaction["metadata"].get("objective_control_record_id") == b2
        ]
        assert later["amount"] > 0
        assert snapshot.ledgers == tuple(origin["lifecycle"]["state"]["victory_point_ledgers"])


def test_missing_a2_snapshot_on_independent_replay_blocks(monkeypatch) -> None:
    endpoint = _checkpoint(end=True)
    snapshot = _synthetic_snapshot(endpoint)
    session = SimpleNamespace(lifecycle=SimpleNamespace(state=SimpleNamespace(game_id="synthetic")))
    monkeypatch.setattr(
        pilot, "_continue_to_a2_primary", lambda _, observed: observed.append(snapshot)
    )
    monkeypatch.setattr(pilot.native.bench, "strict_checkpoint", lambda _: endpoint)
    with pytest.raises(
        pilot.native.AdmissionIntegrityGap, match="pilot_scoring_snapshot_replay_drift"
    ):
        pilot._continue_arm(session)


def test_resolved_zero_is_a_complete_pair(monkeypatch, synthetic_pair) -> None:
    args = synthetic_pair
    empty_endpoint = _checkpoint(end=True)["lifecycle"]["state"]
    for fork in args["forks"].values():
        fork.endpoint["lifecycle"]["state"] = deepcopy(empty_endpoint)
    monkeypatch.setattr(
        pilot, "_continue_arm", lambda fork: (fork.endpoint, _synthetic_snapshot(fork.endpoint))
    )
    assert pilot.run_pair(**args) == 0
