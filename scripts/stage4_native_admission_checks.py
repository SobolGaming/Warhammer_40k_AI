"""Opt-in checks using synthetic controls and a fixed noncandidate roster."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from tests.shared.category_migration.phase11e_mission_scoring_cleanup_mission_lifecycle import (
    _battle_lifecycle,
    _place_unit_near_objective,
)

from scripts import stage4_native_admission as native
from warhammer40k_core.adapters.access_control import (
    ROLE_POLICY_BY_ROLE,
    PrincipalRole,
    ViewerContext,
)
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.viewer_identity import ViewerIdentityError
from warhammer40k_core.ai.player_policy import PlayerDecisionContext
from warhammer40k_core.engine.event_log import canonical_json
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.primary_mission_boundary_checkpoint import (
    capture_primary_mission_boundary_checkpoint,
    record_primary_mission_boundary_checkpoint,
)
from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
    PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT,
    PrimaryMissionBoundaryCheckpoint,
)
from warhammer40k_core.engine.primary_mission_choices import _new_marker
from warhammer40k_core.engine.primary_mission_state import MarkerAnchorKind
from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
    PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


def _noncandidate_inputs():
    seed = "a5" * 32
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    pairing = ["take-and-hold", "take-and-hold"]
    row = {
        "family": "noncandidate-page-nine-a2-control",
        "profiles_s_e_b": ["L"] * 3,
        "force_dispositions_a_b": pairing,
        "deployment_s_e_b": [[19.25, 41.5], [16.75, 41.5], [24.75, 18.5]],
        "a1_ally": [16.75, 40.5],
        "b1_opponent": [24.75, 19.5],
        "a2_screen": [19.25, 37.0],
        "target_objective_id": layout + "-central",
        "proposed_origin": "empty",
        "expected_a2_controller": None,
        "expected_a2_contact_oc_a_b": [0, 0],
    }
    game = {
        "profiles": [{"symbol": "L", "native_sheet_profile": "core-character-leader"}],
        "turn_order": [native.bench.A, native.bench.B],
        "fixed_secondaries": native.bench.ISSUED_CHOICES["select_secondary_missions"],
    }
    setup = native.intake.mission(layout, pairing)
    config = native.make_config(row, game, seed, setup)
    return config, row, game, seed


def test_invalid_standalone_support_is_rejected_before_setup() -> None:
    config, row, game, seed = _noncandidate_inputs()
    alpha, beta = config.army_muster_requests
    support = native._unit_selection(
        unit_selection_id="opponent",
        datasheet_id="core-character-support",
        model_profile_id="core-character-support",
        model_count=1,
    )
    config = replace(
        config, army_muster_requests=(alpha, replace(beta, unit_selections=(support,)))
    )
    _, _, result = native.admit_seed(
        config, row, game, {}, seed, native.payload_digest(config.to_payload())
    )
    assert result == {
        "status": "ineligible",
        "reason": "roster_mustering_rejected",
        "config_sha256": native.payload_digest(config.to_payload()),
        "prefix_submissions": 0,
        "diagnostics": {
            "stage": "roster_validation",
            "roster_player_id": "player-b",
            "last_accepted_decision": None,
            "failing_request": None,
        },
    }


def test_prefix_failure_retains_accepted_decision_and_pending_request() -> None:
    config, row, game, seed = _noncandidate_inputs()
    caps = {"prefix_submissions_per_seed": 1}
    _, _, result = native.admit_seed(
        config, row, game, caps, seed, native.payload_digest(config.to_payload())
    )
    assert result["status"] == "ineligible"
    assert result["reason"] == "prefix_submission_cap"
    assert result["prefix_submissions"] == 1
    diagnostics = result["diagnostics"]
    assert diagnostics["stage"] == "prefix"
    accepted = diagnostics["last_accepted_decision"]
    failing = diagnostics["failing_request"]
    assert set(failing) == {"actor_id", "request_id", "decision_type"}
    assert set(accepted) == set(failing) | {"record_id", "result_id"}
    assert accepted["record_id"] == "decision-record-000001"
    assert failing["request_id"] != accepted["request_id"]


def _native_mission_offer() -> tuple[LocalGameSession, PlayerDecisionContext]:
    lifecycle = _battle_lifecycle(player_a_fixed_mission_ids=("bring-it-down", "cleanse"))
    state = lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    _place_unit_near_objective(
        state, unit_instance_id="army-alpha:intercessor-unit-1", target_suffix="center"
    )
    session = LocalGameSession(lifecycle=lifecycle)
    assert (
        session.advance_until_decision_or_terminal().status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    context = native.bench.actor(session)
    assert context.route.decision_type == native.START_MISSION_ACTION_DECISION_TYPE
    assert context.route.actor_id == "player-a"
    return session, context


def test_native_actor_projection_redacts_primary_marker_checkpoint_authority() -> None:
    session, _ = _native_mission_offer()
    state = session.lifecycle.state
    assert state is not None
    log = session.lifecycle.decision_controller.event_log
    source_event = log.append("synthetic_primary_marker_source", {})
    marker = _new_marker(
        state=state,
        owner_player_id="player-b",
        mission_id="synthetic-primary",
        source_rule_id="synthetic-rule",
        source_descriptor_id="synthetic-descriptor",
        marker_kind="operation",
        anchor_kind=MarkerAnchorKind.OBJECTIVE,
        objective_marker_id="synthetic-objective",
        terrain_feature_id=None,
        source_event_id=source_event.event_id,
        source_result_id="synthetic-marker-result",
    )
    state.primary_mission_progress_state = state.primary_mission_progress_state.add_marker(marker)
    before = native.bench.actor(session)
    [public_marker] = before.observation["primary_mission_progress_state"]["markers"]
    assert public_marker["marker_id"] == marker.marker_id
    assert public_marker["source_event_id"].startswith("view-event-")
    registry = RuntimeModifierRegistry()
    record_primary_mission_boundary_checkpoint(
        state=state,
        event_log=log,
        boundary_kind="action_request",
        player_id="player-a",
        runtime_modifier_registry=registry,
    )
    boundary_event = log.records[-1]
    scoring_checkpoint = capture_primary_mission_boundary_checkpoint(
        state=state,
        boundary_kind="primary_scoring_commit",
        player_id="player-a",
        runtime_modifier_registry=registry,
    )
    scoring_event = log.append(
        PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
        {
            "objective_control_record_id": "synthetic-objective-control-record",
            "scoring_boundary_kind": "ordinary",
            "scoring_player_id": "player-a",
            "checkpoint": scoring_checkpoint.to_payload(),
        },
    )

    after = native.bench.actor(session)
    assert after.observation == before.observation
    assert native._ordinary(after) == native._ordinary(before)

    role = PrincipalRole.ADMINISTRATOR
    admin = ViewerContext(
        principal_id="synthetic-admin",
        role=role,
        viewer_player_id=None,
        policy=ROLE_POLICY_BY_ROLE[role],
    )
    for viewer in (ViewerContext.for_player("player-a"), admin):
        events = session.events_since_for_context(EventStreamCursor(), viewer=viewer)["events"]
        projected_boundary, projected_commit = events[-2:]
        assert projected_boundary["event_type"] == PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT
        assert projected_commit["event_type"] == PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT
        assert all(row["event_id"].startswith("view-event-") for row in events[-2:])
        assert marker.source_event_id not in canonical_json(events[-2:])
        assert marker.marker_id not in canonical_json(events[-2:])

        commit_payload = projected_commit["payload"]
        assert isinstance(commit_payload, dict)
        for public, private in (
            (
                projected_boundary["payload"],
                PrimaryMissionBoundaryCheckpoint.from_payload(boundary_event.payload),
            ),
            (commit_payload["checkpoint"], scoring_checkpoint),
        ):
            projected = PrimaryMissionBoundaryCheckpoint.from_payload(public)
            assert projected.active_primary_marker_jsons == ()
            assert private.active_primary_marker_jsons == (canonical_json(marker.to_payload()),)
            assert projected.checkpoint_hash != private.checkpoint_hash

    opponent_events = session.events_since_for_context(
        EventStreamCursor(), viewer=ViewerContext.for_player("player-b")
    )["events"]
    assert not {
        PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT,
        PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
    }.intersection(row["event_type"] for row in opponent_events)
    assert scoring_event.payload == {
        "objective_control_record_id": "synthetic-objective-control-record",
        "scoring_boundary_kind": "ordinary",
        "scoring_player_id": "player-a",
        "checkpoint": scoring_checkpoint.to_payload(),
    }

    log.append("synthetic_undeclared_identity", {"undeclared": marker.source_event_id})
    with pytest.raises(
        ViewerIdentityError, match="undeclared authoritative identity field: undeclared"
    ):
        native.bench.actor(session)


def test_native_actor_declines_mission_action_without_scoring() -> None:
    session, context = _native_mission_offer()
    state = session.lifecycle.state
    assert state is not None
    ledgers = state.to_payload()["victory_point_ledgers"]
    action = native._ordinary(context)
    assert action.option_id == native.DECLINE_MISSION_ACTION_START_OPTION_ID
    diagnostics: native.Row = {"stage": "prefix"}
    native._submit(session, context, action, diagnostics, immediate=False)
    assert native.bench.actor(session).route.decision_type == "select_shooting_unit"
    assert state.shooting_phase_state is not None
    assert state.shooting_phase_state.mission_action_opportunity_declined
    assert state.to_payload()["victory_point_ledgers"] == ledgers
    assert diagnostics == {
        "stage": "prefix",
        "last_accepted_decision": {
            "actor_id": context.route.actor_id,
            "decision_type": context.route.decision_type,
            "request_id": context.request["request_id"],
            "record_id": "decision-record-000001",
            "result_id": "stage4-native-a2-admission-v1:0",
        },
        "failing_request": None,
    }


@pytest.mark.parametrize(
    ("kind", "decline_issued", "reason"),
    [
        (native.START_MISSION_ACTION_DECISION_TYPE, False, "mission_action_decline_not_issued"),
        ("submit_stratagem_target_proposal", True, "mandatory_stratagem_target"),
        ("unknown_mandatory_route", True, "unsupported_prefix_route"),
    ],
)
def test_prefix_refuses_missing_decline_mandatory_and_unknown_routes(
    kind: str, decline_issued: bool, reason: str
) -> None:
    session, context = _native_mission_offer()
    synthetic_view = context.observation
    request = synthetic_view["pending_decision"]
    assert request is not None
    request["decision_type"] = kind
    if not decline_issued:
        request["options"] = [
            option
            for option in request["options"]
            if option["option_id"] != native.DECLINE_MISSION_ACTION_START_OPTION_ID
        ]
    synthetic = PlayerDecisionContext.from_view(synthetic_view, choice_seed=context.choice_seed)
    count = session.decision_record_count()
    with pytest.raises(native.intake.IntakeGap, match=reason):
        native._ordinary(synthetic)
    assert session.decision_record_count() == count


def test_rejected_submission_receipt_omits_native_details(monkeypatch) -> None:
    session, context = _native_mission_offer()
    state = session.lifecycle.state
    assert state is not None
    diagnostics: native.Row = {"stage": "prefix", "last_accepted_decision": None}
    monkeypatch.setattr(
        native.bench,
        "submit",
        lambda *args, **kwargs: LifecycleStatus.invalid(
            stage=state.stage,
            message="private-test-token",
            payload={"private": "private-test-token"},
        ),
    )
    with pytest.raises(native.intake.IntakeGap, match="prefix_submission_rejected") as caught:
        native._submit(session, context, native._ordinary(context), diagnostics, immediate=False)
    assert caught.value.details == {}
    assert diagnostics == {
        "stage": "prefix",
        "last_accepted_decision": None,
        "failing_request": {
            "actor_id": context.route.actor_id,
            "decision_type": context.route.decision_type,
            "request_id": context.request["request_id"],
        },
        "rejection_status": "invalid",
    }
    assert session.decision_record_count() == 0


@pytest.mark.parametrize("failure", ["unsupported", "invalid", "exception"])
def test_receipt_retains_native_record_when_advancement_fails(monkeypatch, failure: str) -> None:
    session, context = _native_mission_offer()
    state = session.lifecycle.state
    assert state is not None
    diagnostics: native.Row = {"stage": "prefix"}
    submit = native.bench.submit

    def submit_then_fail(*args, **kwargs) -> LifecycleStatus:
        assert submit(*args, **kwargs).status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        if failure == "exception":
            raise GameLifecycleError("synthetic continuation failure")
        return LifecycleStatus(
            stage=state.stage,
            status_kind=LifecycleStatusKind(failure),
            message="synthetic continuation failure",
        )

    monkeypatch.setattr(native.bench, "submit", submit_then_fail)
    if failure != "exception":
        with pytest.raises(native.intake.IntakeGap, match="prefix_advance_failed"):
            native._submit(
                session, context, native._ordinary(context), diagnostics, immediate=False
            )
        assert diagnostics["rejection_status"] == failure
    else:
        with pytest.raises(GameLifecycleError, match="synthetic continuation failure"):
            native._submit(
                session, context, native._ordinary(context), diagnostics, immediate=False
            )
    assert diagnostics["failing_request"] is None
    (record,) = session.lifecycle.decision_controller.records
    assert diagnostics["last_accepted_decision"] == {
        "actor_id": context.route.actor_id,
        "decision_type": context.route.decision_type,
        "request_id": context.request["request_id"],
        "record_id": record.record_id,
        "result_id": record.result.result_id,
    }


def test_native_recorded_prefix_rejection_preserves_previous_acceptance(monkeypatch) -> None:
    config, row, game, seed = _noncandidate_inputs()
    row = {**row, "a1_ally": [40.0, 30.0]}
    submit = native.bench.submit
    rejected = {}

    def observe_native_move(session, context, action, *, probe_id) -> LifecycleStatus:
        if context.route.decision_type != native.CHILD:
            return submit(session, context, action, probe_id=probe_id)
        start_pose = native._pose(context, native.E)
        status = submit(session, context, action, probe_id=probe_id)
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(status.payload, dict)
        assert status.payload["phase_body_status"] == "movement_proposal_invalid"
        assert status.payload["violation_code"] == "movement_distance_exceeded"
        accepted, attempt = session.lifecycle.decision_controller.records[-2:]
        assert attempt.record_id == "decision-record-000013"
        assert attempt.result.result_id == probe_id
        retry = native.bench.actor(session)
        assert retry.request["request_id"] != context.request["request_id"]
        assert native._pose(retry, native.E) == start_pose
        rejected.update(
            last_accepted_id=accepted.record_id,
            failed_request_id=context.request["request_id"],
            retry_request_id=retry.request["request_id"],
        )
        return status

    monkeypatch.setattr(native.bench, "submit", observe_native_move)
    caps = {"prefix_submissions_per_seed": 16}
    _, _, result = native.admit_seed(
        config, row, game, caps, seed, native.payload_digest(config.to_payload())
    )
    assert result["status"] == "ineligible"
    assert result["reason"] == "prefix_submission_rejected"
    assert result["prefix_submissions"] == 12
    assert "prefix_witness_sha256" not in result
    witness = result["constructed_prefix_witness"]
    assert witness["unit_id"] == native.E
    assert len(witness["sha256"]) == 64
    assert all(character in "0123456789abcdef" for character in witness["sha256"])
    trace = result["diagnostics"]
    assert (
        trace["last_accepted_decision"]["record_id"]
        == rejected["last_accepted_id"]
        == ("decision-record-000012")
    )
    assert trace["last_accepted_decision"]["decision_type"] == native.bench.MOVE_ACTION
    assert trace["failing_request"] == {
        "request_id": rejected["failed_request_id"],
        "actor_id": native.bench.A,
        "decision_type": native.CHILD,
    }
    assert trace["rejection_status"] == "invalid"
    assert trace["rejection_kind"] == "movement_proposal_invalid"
    assert trace["rejection_code"] == "movement_distance_exceeded"
    serialized = json.dumps(result)
    assert rejected["retry_request_id"] not in serialized
    assert "decision-record-000013" not in serialized
    assert "proposal_validation" not in serialized


def test_applied_prefix_move_survives_failure_before_next_boundary(monkeypatch) -> None:
    config, row, game, seed = _noncandidate_inputs()
    submit = native.bench.submit

    def fail_after_native_move(session, context, action, *, probe_id) -> LifecycleStatus:
        status = submit(session, context, action, probe_id=probe_id)
        if context.route.decision_type == native.CHILD:
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            raise GameLifecycleError("synthetic failure after accepted movement")
        return status

    monkeypatch.setattr(native.bench, "submit", fail_after_native_move)
    caps = {"prefix_submissions_per_seed": 16}
    _, _, result = native.admit_seed(
        config, row, game, caps, seed, native.payload_digest(config.to_payload())
    )
    assert result["status"] == "ineligible"
    assert result["reason"] == "GameLifecycleError"
    assert result["prefix_submissions"] == 13
    assert set(result["prefix_witness_sha256"]) == {native.E}
    assert "constructed_prefix_witness" not in result
    trace = result["diagnostics"]
    assert trace["last_accepted_decision"]["record_id"] == "decision-record-000013"
    assert trace["last_accepted_decision"]["decision_type"] == native.CHILD
    assert trace["failing_request"] is None
    assert "synthetic failure" not in json.dumps(result)


@pytest.mark.parametrize("failure", ["exception", "unsupported"])
def test_first_secondary_choice_survives_native_advance_failure(monkeypatch, failure: str) -> None:
    config, row, game, seed = _noncandidate_inputs()
    advance = GameLifecycle.advance_until_decision_or_terminal
    confirmed = []

    def fail_after_setup_choice(lifecycle: GameLifecycle) -> LifecycleStatus:
        records = lifecycle.decision_controller.records
        if not records:
            return advance(lifecycle)
        (record,) = records
        assert record.request.decision_type == "select_secondary_missions"
        assert record.record_id == "decision-record-000001"
        state = lifecycle.state
        assert state is not None
        assert record.result.actor_id is not None
        assert state.secondary_mission_choice_for_player(record.result.actor_id) is not None
        assert any(
            event.event_type == "secondary_mission_choice_recorded"
            and isinstance(event.payload, dict)
            and event.payload.get("player_id") == record.result.actor_id
            for event in lifecycle.decision_controller.event_log.records
        )
        confirmed.append(record.record_id)
        if failure == "exception":
            raise GameLifecycleError("synthetic setup advance sentinel")
        return LifecycleStatus.unsupported(
            stage=state.stage, message="synthetic setup advance sentinel"
        )

    monkeypatch.setattr(
        GameLifecycle, "advance_until_decision_or_terminal", fail_after_setup_choice
    )
    _, _, result = native.admit_seed(
        config,
        row,
        game,
        {"prefix_submissions_per_seed": 1},
        seed,
        native.payload_digest(config.to_payload()),
    )
    assert confirmed == ["decision-record-000001"]
    assert result["status"] == "ineligible"
    assert result["reason"] == (
        "GameLifecycleError" if failure == "exception" else "prefix_advance_failed"
    )
    assert result["prefix_submissions"] == 1
    diagnostics = result["diagnostics"]
    assert diagnostics["failing_request"] is None
    assert diagnostics["last_accepted_decision"]["decision_type"] == "select_secondary_missions"
    assert diagnostics["last_accepted_decision"]["record_id"] == confirmed[0]
    assert diagnostics.get("rejection_status") == (
        None if failure == "exception" else "unsupported"
    )
    assert "synthetic setup advance sentinel" not in json.dumps(result)
