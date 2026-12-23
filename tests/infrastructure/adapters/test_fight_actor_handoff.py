"""Fight handoffs after ordinary and Heroic charges with constructed roll bonuses."""

import json
from typing import cast

import pytest

from tests.charge_distance_helpers import add_modifier, select_source, select_targets
from tests.heroic_intervention_helpers import start_heroic
from tests.phase15a_charge_declaration_helpers import charge_lifecycle, compact_test_unit_poses
from tests.shared.category_migration.phase18f_session_commands import _field_list
from tests.support.section02_consumers import payload_object, payload_text
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.ground_charge_candidates import generate_ground_charge_candidates
from warhammer40k_core.ai.player_policy import PlayerDecisionContext, PolicyAction, PolicyError
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.fight_resolution import FightMovementProposal
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.geometry.pathing import ModelPath, PathWitness
from warhammer40k_core.geometry.pose import Pose, PosePayload


def _positions(view: PlayerDecisionContext) -> dict[str, dict[str, Pose]]:
    board = payload_object(view.observation["battlefield_state"])
    return {
        payload_text(unit["unit_instance_id"]): {
            payload_text(model["model_instance_id"]): Pose.from_payload(
                cast(PosePayload, model["pose"])
            )
            for model in map(payload_object, _field_list(unit, "model_placements"))
        }
        for army in map(payload_object, _field_list(board, "placed_armies"))
        for unit in map(payload_object, _field_list(army, "unit_placements"))
    }


def _pile_in(view: PlayerDecisionContext) -> tuple[PolicyAction, PathWitness, str, str]:
    m = MovementProposalRequest.from_decision_request_payload(view.request["payload"])
    assert m.actor_id == view.route.actor_id == "player-b"
    assert m.proposal_kind is ProposalKind.PILE_IN
    assert m.request_id == view.request["request_id"]
    own = m.unit_instance_id
    board = _positions(view)
    (enemy,) = set(board) - {own}
    assert view.observation["unit_display_by_id"][enemy]["owner_player_id"] == "player-a"
    paths: list[ModelPath] = []
    assert len(board[own]) == len(board[enemy]) == 5
    for model_id, p in board[own].items():
        x, y = p.position.x, p.position.y
        (target,) = [v.position for v in board[enemy].values() if v.position.x == x]
        assert y - target.y == 2
        assert target.z == p.position.z == 0
        assert p.facing.degrees == 0
        paths.append((model_id, (p, Pose.at(x, y - 0.125), Pose.at(x, y - 0.25))))
    witness = PathWitness.for_paths(tuple(paths))
    assert m.movement_phase_action == "pile_in"
    proposal = FightMovementProposal(
        m.request_id,
        m.proposal_kind,
        own,
        m.movement_phase_action,
        MovementMode.PILE_IN,
        pile_in_target_unit_instance_ids=(enemy,),
        witness=witness,
    )
    return view.propose(validate_json_value(proposal.to_payload())), witness, own, enemy


def test_heroic_charge_hands_pile_in_to_active_player_then_back() -> None:
    game, unit, declaration = start_heroic(delta=20)
    a, b = ViewerContext.for_player("player-a"), ViewerContext.for_player("player-b")
    assert declaration.actor_id == "player-a"

    def actor(viewer: ViewerContext) -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(game.view_for_context(viewer=viewer), choice_seed=0)

    def choose(option: str) -> None:
        request = actor(a).request
        assert option in {o["option_id"] for o in request["options"]}
        status = game.submit_viewer_option(
            viewer=a,
            request_id=request["request_id"],
            option_id=option,
            result_id=request["request_id"] + ":select",
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION

    choose(unit)
    (target,) = (
        o for o in actor(a).request["options"] if o["option_id"] != "decline_charge_targets"
    )
    choose(target["option_id"])
    charge = actor(a)
    (candidate,) = generate_ground_charge_candidates(charge, raw_limit=1).candidates
    action = candidate.action
    assert action.actor_id == "player-a"
    assert action.observation_hash == charge.observation_hash
    assert action.proposal_json is not None
    status = game.submit_viewer_parameterized_payload(
        viewer=a,
        request_id=action.request_id,
        result_id="heroic-charge",
        payload=json.loads(action.proposal_json),
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION

    checkpoint = game.to_persistence_payload()
    view = actor(b)
    plan, witness, own, enemy = _pile_in(view)
    assert plan.observation_hash == view.observation_hash
    assert plan.actor_id == "player-b"
    assert enemy == unit
    assert plan.proposal_json is not None
    payload = validate_json_value(json.loads(plan.proposal_json))
    with pytest.raises(PolicyError, match="own pending actor request"):
        actor(a)
    with pytest.raises(GameLifecycleError, match="does not own"):
        game.submit_viewer_parameterized_payload(
            viewer=a, request_id=plan.request_id, result_id="pile-in-b", payload=payload
        )
    assert game.to_persistence_payload() == checkpoint
    assert actor(b) == view
    status = game.submit_viewer_parameterized_payload(
        viewer=b, request_id=plan.request_id, result_id="pile-in-b", payload=payload
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    (record,) = (
        r for r in game.lifecycle.decision_controller.records if r.result.result_id == "pile-in-b"
    )
    assert record.request.actor_id == record.result.actor_id == "player-b"
    assert payload_object(record.result.payload)["witness"] == witness.to_payload()
    current = actor(a)
    next_move = MovementProposalRequest.from_decision_request_payload(current.request["payload"])
    assert next_move.actor_id == "player-a"
    assert next_move.unit_instance_id == unit
    assert next_move.proposal_kind is ProposalKind.PILE_IN
    with pytest.raises(PolicyError, match="own pending actor request"):
        actor(b)
    assert _positions(current)[own] == {
        i: witness.poses_for_model(i)[-1] for i in witness.model_ids()
    }
    assert _positions(current)[enemy] == _positions(view)[enemy]
    for viewer in (a, b):
        events = game.events_since_for_context(EventStreamCursor(), viewer=viewer)["events"]
        (event,) = (
            payload_object(e["payload"])
            for e in events
            if e["event_type"] == "fight_movement_completed"
        )
        assert event["unit_instance_id"] == own
        assert event["active_player_id"] == "player-b"
        endpoint = payload_object(payload_object(event["resolution"])["endpoint_witness"])
        assert set(map(payload_text, _field_list(endpoint, "moved_model_instance_ids"))) == set(
            witness.model_ids()
        )
        assert (
            endpoint["target_unit_instance_ids"]
            == endpoint["engaged_before_unit_ids"]
            == endpoint["engaged_after_unit_ids"]
            == [enemy]
        )
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id="heroic-fight")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == game.decision_record_count()
    assert replay.final_event_log_hash == replay_event_log_hash(game.lifecycle)


def test_ordinary_charge_paths_preserve_formation_and_pile_in_authority() -> None:
    life, _ = charge_lifecycle(
        alpha_unit_ids=("source",),
        enemy_model_poses=compact_test_unit_poses(origin=Pose.at(10, 26), model_count=5),
        game_id="five-ground-charge",
    )
    # Constructed +10 charge roll isolates movement and handoff from natural roll reach.
    assert life.state is not None
    add_modifier(life.state, effect_id="fixture", kind="modify_dice_roll", delta=10)
    game = LocalGameSession(life)
    unit = "army-alpha:source"
    enemy = "army-beta:enemy"
    viewer = ViewerContext.for_player("player-a")
    request = select_targets(game, select_source(game), (enemy,))
    assert request.decision_type == "submit_movement_proposal"

    def actor(session: LocalGameSession) -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(
            session.view_for_context(viewer=viewer), choice_seed=1
        )

    before = actor(game)
    starts = _positions(before)[unit]
    assert len(starts) == 5
    move = MovementProposalRequest.from_decision_request_payload(before.request["payload"])
    assert move.proposal_kind is ProposalKind.CHARGE_MOVE
    assert move.actor_id == "player-a"
    assert move.unit_instance_id == unit
    checkpoint = game.to_persistence_payload()
    candidates = generate_ground_charge_candidates(before, raw_limit=2).candidates
    assert len(candidates) == 2
    formations: list[dict[str, Pose]] = []
    for candidate in candidates:
        action = candidate.action
        assert action.request_id == move.request_id == before.request["request_id"]
        assert action.observation_hash == before.observation_hash
        assert action.proposal_json is not None
        payload = json.loads(action.proposal_json)
        assert payload["charge_target_unit_instance_ids"] == [enemy]
        witness = PathWitness.from_payload(payload["witness"])
        assert set(witness.model_ids()) == set(starts)
        ends = {key: witness.poses_for_model(key)[-1] for key in starts}
        assert ends not in formations
        formations.append(ends)
        branch = LocalGameSession.from_persistence_payload(checkpoint)
        assert branch.to_persistence_payload() == checkpoint
        assert actor(branch) == before
        status = branch.submit_viewer_parameterized_payload(
            viewer=viewer,
            request_id=action.request_id,
            result_id="ordinary-charge",
            payload=payload,
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        controller = branch.lifecycle.decision_controller
        (record,) = (r for r in controller.records if r.result.result_id == "ordinary-charge")
        assert record.request.actor_id == record.result.actor_id == "player-a"
        assert payload_object(record.result.payload)["witness"] == witness.to_payload()
        (done,) = (
            payload_object(e.payload)
            for e in controller.event_log.records
            if e.event_type == "charge_move_completed"
        )
        assert done["unit_instance_id"] == unit
        assert done["result_id"] == "ordinary-charge"
        movements = _field_list(done, "model_movements")
        assert len(movements) == 5
        assert {payload_text(payload_object(m)["model_instance_id"]) for m in movements} == set(
            starts
        )
        for model in map(payload_object, movements):
            key = payload_text(model["model_instance_id"])
            assert (
                model["start_pose"]
                == starts[key].to_payload()
                == witness.poses_for_model(key)[0].to_payload()
            )
            assert model["end_pose"] == ends[key].to_payload()
        after = actor(branch)
        assert _positions(after)[unit] == ends
        pile = MovementProposalRequest.from_decision_request_payload(after.request["payload"])
        assert pile.actor_id == "player-a"
        assert pile.proposal_kind is ProposalKind.PILE_IN
        assert pile.unit_instance_id == unit
        assert pile.context is not None
        assert pile.context["legal_target_unit_instance_ids"] == [enemy]
        replay = ReplayRunner.from_payload(branch.replay_artifact(artifact_id="charge")).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == branch.decision_record_count() == 4
        assert replay.final_event_log_hash == replay_event_log_hash(branch.lifecycle)
        assert game.to_persistence_payload() == checkpoint
