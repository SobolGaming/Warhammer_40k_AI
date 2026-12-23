"""A Heroic Intervention charge belongs to the interrupting player."""

from typing import cast

import pytest

from tests.heroic_intervention_helpers import start_heroic
from tests.shared.category_migration.phase18f_session_commands import _field_list
from tests.support.section02_consumers import payload_object, payload_text
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.ai.player_policy import PlayerDecisionContext, PolicyError
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
from warhammer40k_core.geometry.pathing import ModelPath, PathWitness
from warhammer40k_core.geometry.pose import Pose, PosePayload


def _advance_four(context: PlayerDecisionContext, unit_id: str) -> PathWitness:
    board = payload_object(context.observation["battlefield_state"])
    (unit,) = (
        payload_object(u)
        for army in _field_list(board, "placed_armies")
        for u in _field_list(payload_object(army), "unit_placements")
        if payload_object(u)["unit_instance_id"] == unit_id
    )
    paths: list[ModelPath] = []
    for raw in _field_list(unit, "model_placements"):
        model = payload_object(raw)
        p = Pose.from_payload(cast(PosePayload, model["pose"]))
        x, y = p.position.x, p.position.y
        paths.append(
            (payload_text(model["model_instance_id"]), (p, Pose.at(x, y + 2), Pose.at(x, y + 4)))
        )
    return PathWitness.for_paths(tuple(paths))


def test_intervening_player_owns_charge_on_opponents_turn() -> None:
    session, unit, declaration = start_heroic(delta=20)
    owner = ViewerContext.for_player("player-a")
    opponent = ViewerContext.for_player("player-b")
    state = session.lifecycle.state
    assert state is not None
    assert state.active_player_id == "player-b"
    assert declaration.actor_id == "player-a"

    def actor() -> PlayerDecisionContext:
        return PlayerDecisionContext.from_view(
            session.view_for_context(viewer=owner), choice_seed=0
        )

    def choose(option_id: str, result_id: str) -> str:
        request = actor().request
        assert option_id in {o["option_id"] for o in request["options"]}
        status = session.submit_viewer_option(
            viewer=owner, request_id=request["request_id"], option_id=option_id, result_id=result_id
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        return request["request_id"]

    source = choose(unit, "intervene-unit")
    (target,) = (
        o for o in actor().request["options"] if o["option_id"] != "decline_charge_targets"
    )
    targets = _field_list(payload_object(target["payload"]), "target_ids")
    stale = choose(target["option_id"], "intervene-target")
    context = actor()
    move = MovementProposalRequest.from_decision_request_payload(context.request["payload"])
    assert move.actor_id == "player-a"
    assert move.source_decision_request_id == source
    assert move.request_id == context.request["request_id"]
    assert move.unit_instance_id == unit
    witness = _advance_four(context, unit)
    proposal = ChargeMoveProposal(
        proposal_request_id=move.request_id,
        proposal_kind=ProposalKind.CHARGE_MOVE,
        unit_instance_id=unit,
        movement_phase_action="charge_move",
        movement_mode=MovementMode.CHARGE,
        charge_target_unit_instance_ids=tuple(payload_text(t) for t in targets),
        witness=witness,
    )
    payload = validate_json_value(proposal.to_payload())
    before = session.to_persistence_payload()
    with pytest.raises(PolicyError, match="own pending actor request"):
        PlayerDecisionContext.from_view(session.view_for_context(viewer=opponent), choice_seed=0)
    for principal, request_id, reason in (
        (opponent, move.request_id, "does not own"),
        (owner, stale, "stale or unissued"),
    ):
        with pytest.raises(GameLifecycleError, match=reason):
            session.submit_viewer_parameterized_payload(
                viewer=principal, request_id=request_id, result_id="intervene-move", payload=payload
            )
        assert session.to_persistence_payload() == before
        assert actor() == context
    result = session.submit_viewer_parameterized_payload(
        viewer=owner, request_id=move.request_id, result_id="intervene-move", payload=payload
    )
    assert result.status_kind in (
        LifecycleStatusKind.ADVANCED,
        LifecycleStatusKind.WAITING_FOR_DECISION,
    )
    (done,) = (
        payload_object(event.payload)
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "charge_move_completed"
    )
    assert done["unit_instance_id"] == unit
    assert done["result_id"] == "intervene-move"
    (record,) = (
        r
        for r in session.lifecycle.decision_controller.records
        if r.result.result_id == "intervene-move"
    )
    assert record.request.actor_id == record.result.actor_id == "player-a"
    assert payload_object(record.result.payload)["witness"] == witness.to_payload()
    movements = _field_list(done, "model_movements")
    assert len(movements) == len(witness.model_paths)
    assert {payload_text(payload_object(m)["model_instance_id"]) for m in movements} == set(
        witness.model_ids()
    )
    for raw in movements:
        model = payload_object(raw)
        path = witness.poses_for_model(payload_text(model["model_instance_id"]))
        assert model["start_pose"] == path[0].to_payload()
        assert model["end_pose"] == path[-1].to_payload()
    (effect,) = (
        e
        for e in state.persisting_effects_for_unit(unit)
        if isinstance(e.effect_payload, dict)
        and e.effect_payload.get("effect_kind") == "charge_grants_fights_first"
    )
    assert effect.owner_player_id == "player-a"
    assert effect.expiration.player_id == "player-b"
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="heroic-actor")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count()
    assert replay.final_event_log_hash == replay_event_log_hash(session.lifecycle)
