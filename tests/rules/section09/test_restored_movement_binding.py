"""A reissued viewer request cannot authorize a proposal from its predecessor."""

import json
from typing import cast

from tests.phase15a_charge_declaration_helpers import charge_lifecycle, compact_test_unit_poses
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.shared.category_migration.phase18f_session_commands import _invalid_distance_witness
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.player_policy import PlayerDecisionContext
from warhammer40k_core.ai.screen_movement_candidates import generate_normal_move_proposals
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.geometry.pose import Pose


def _south(context: PlayerDecisionContext) -> dict[str, JsonValue]:
    for action in generate_normal_move_proposals(context):
        assert action.observation_hash == context.observation_hash
        assert action.proposal_json is not None
        payload = json.loads(action.proposal_json)
        assert action.request_id == context.request["request_id"] == payload["proposal_request_id"]
        start, end = payload["witness"]["model_paths"][0]["poses"]
        if (
            start["position"]["x"] == end["position"]["x"]
            and start["position"]["y"] > end["position"]["y"]
        ):
            return cast(dict[str, JsonValue], payload)
    raise AssertionError("Missing southbound candidate on the open fixture")


def test_restored_move_requires_new_inner_viewer_binding() -> None:
    lifecycle, units = charge_lifecycle(
        game_id="restored-move-binding",
        alpha_unit_ids=("moving", "spare"),
        enemy_model_poses=compact_test_unit_poses(origin=Pose.at(40, 40), model_count=5),
        battle_round=4,
    )
    state = lifecycle.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lifecycle.decision_controller)
    session = LocalGameSession(lifecycle)
    session.advance_until_decision_or_terminal()
    viewer = ViewerContext.for_player("player-a")
    unit = units["moving"].unit_instance_id

    def actor(current: LocalGameSession) -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(
            current.view_for_context(viewer=viewer), choice_seed=0
        )

    for option in (unit, "normal_move"):
        status = session.submit_viewer_option(
            viewer=viewer,
            request_id=actor(session).request["request_id"],
            option_id=option,
            result_id=option,
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    initial = actor(session)
    old = _south(initial)
    count = session.decision_record_count()
    invalid = _invalid_distance_witness(
        projection=cast(dict[str, JsonValue], initial.observation), unit_instance_id=unit
    )
    rejected = session.submit_viewer_parameterized_payload(
        viewer=viewer,
        request_id=initial.request["request_id"],
        payload={**old, "witness": invalid},
        result_id="too-far",
    )
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert session.decision_record_count() == count + 1
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(json.loads(json.dumps(saved)))
    assert restored.to_persistence_payload() == saved
    current = actor(restored)
    assert current == actor(session)
    assert current.observation_hash != initial.observation_hash
    issued = current.request["request_id"]
    assert issued != initial.request["request_id"]
    fresh = _south(current)
    assert fresh == {**old, "proposal_request_id": issued}
    stale = restored.submit_viewer_parameterized_payload(
        viewer=viewer, request_id=issued, payload=old, result_id="old-binding"
    )
    assert stale.status_kind is LifecycleStatusKind.INVALID
    assert isinstance(stale.payload, dict)
    validation = stale.payload["proposal_validation"]
    assert isinstance(validation, dict)
    assert validation["status"] == "stale"
    violations = validation["violations"]
    assert isinstance(violations, list)
    (issue,) = violations
    assert isinstance(issue, dict)
    assert issue["violation_code"] == "stale_proposal_request"
    assert issue["field"] == "proposal_request_id"
    assert restored.to_persistence_payload() == saved
    assert actor(restored) == current
    accepted = restored.submit_viewer_parameterized_payload(
        viewer=viewer, request_id=issued, payload=fresh, result_id="fresh-binding"
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    assert restored.decision_record_count() == count + 2
    final = restored.to_persistence_payload()
    assert isinstance(final, dict)
    replay = ReplayRunner.from_payload(cast(ReplayArtifactPayload, final["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == final["event_log_hash"]
