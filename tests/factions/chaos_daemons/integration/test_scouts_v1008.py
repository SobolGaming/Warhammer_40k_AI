"""December Scouts distances, pre-battle order and mixed-component exclusion."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    daemon_unit,
    muster_daemon_duel,
    resume,
)
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.prebattle import PreBattleProposalRequest, ScoutMoveProposal
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

BEAST = "army-alpha:solo"
SEEKERS = "army-alpha:seekers"
DONE = "complete_prebattle_actions"


def _pose(i: int, _player: str, mid: str) -> Pose:
    key = mid.split(":")[1]
    if key == "seekers":
        return Pose.at(24 + 2.5 * (i % 3), 55 + 1.6 * (i // 3))
    return Pose.at(
        *{
            "handler": (3.0, 54.0),
            "guard": (6.6, 54.0),
            "solo": (11.0, 57.0),
            "belakor": (40.8, 2.4),
        }[key]
    )


def _deploy() -> LocalGameSession:
    handler = daemon_unit("handler", 120, ("000001466:horticulous-slimux", 1))
    beasts = tuple(
        daemon_unit(name, 80, ("000001134:beasts-of-nurgle", 1)) for name in ("guard", "solo")
    )
    seekers = daemon_unit("seekers", 85, ("000001145:heartseeker", 1), ("000001145:seekers", 4))
    config = muster_daemon_duel("01", (handler, *beasts, seekers), ())
    ours, theirs = config.army_muster_requests
    ours = replace(ours, attachment_declarations=(AttachmentDeclaration("handler", "guard"),))
    s = LocalGameSession()
    s.start(replace(config, army_muster_requests=(ours, theirs)))
    req = begin(s)
    for i in range(14):
        kind = req.decision_type
        if kind == "select_prebattle_action":
            break
        if kind == "submit_deployment_placement":
            status = s.submit_parameterized_payload(
                request_id=req.request_id,
                result_id=f"deploy-{i}",
                payload=deployment_placement_payload_for_request(
                    s.lifecycle, request=req, pose_factory=_pose
                ),
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
            assert status.decision_request
            req = status.decision_request
        else:
            option = (
                req.options[0].option_id
                if kind == "select_deployment_unit"
                else {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                }[kind]
            )
            req = choose(s, option, result_id=f"setup-{i}")
    assert req.decision_type == "select_prebattle_action"
    state = s.lifecycle.state
    assert state
    assert all(army.roster_legality_report.is_legal for army in state.army_definitions)
    (group,) = state.army_definitions[0].attached_units
    assert group.leader_unit_instance_ids == ("army-alpha:handler",)
    assert group.bodyguard_unit_instance_id == "army-alpha:guard"
    return s


def _move(s: LocalGameSession, req: DecisionRequest, uid: str, limit: int) -> None:
    assert req.decision_type == "submit_scout_move"
    assert req.actor_id == "player-a"
    ctx = PreBattleProposalRequest.from_decision_request_payload(req.payload)
    assert ctx.unit_instance_id == uid
    assert ctx.scout_distance_inches == limit
    state = s.lifecycle.state
    assert state
    board = state.battlefield_state
    assert board
    starts = board.unit_placement_by_id(uid).model_placements
    assert set(ctx.model_instance_ids) == {m.model_instance_id for m in starts}
    assert len(starts) == (5 if uid == SEEKERS else 1)
    for dx in (limit + 0.1, float(limit)):
        paths = tuple(
            (p.model_instance_id, (p.pose, Pose.at(p.pose.position.x + dx, p.pose.position.y)))
            for p in starts
        )
        proposal = ScoutMoveProposal(
            ctx.request_id,
            ctx.proposal_kind,
            ctx.game_id,
            ctx.ruleset_descriptor_hash,
            ctx.setup_step,
            ctx.player_id,
            ctx.unit_instance_id,
            ctx.action_kind,
            ctx.source_rule_id,
            limit,
            PathWitness.for_paths(leading_first_translation_paths(paths, dx=dx)),
            ctx.context,
        )
        before = s.to_persistence_payload()
        status = s.submit_parameterized_payload(
            request_id=req.request_id,
            result_id=f"{uid}-{dx}",
            payload=validate_json_value(proposal.to_payload()),
        )
        if dx > limit:
            assert status.status_kind is LifecycleStatusKind.INVALID
            assert s.to_persistence_payload() == before
        else:
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
    assert state.battlefield_state
    for p in starts:
        end = state.battlefield_state.model_placement_by_id(p.model_instance_id)
        assert end.pose.position.x == p.pose.position.x + limit
    saved = s.to_persistence_payload()
    with pytest.raises(GameLifecycleError, match="does not match pending request"):
        s.submit_parameterized_payload(
            request_id=req.request_id,
            result_id="stale",
            payload=validate_json_value(proposal.to_payload()),
        )
    assert s.to_persistence_payload() == saved


def test_stock_scouts_move_once_or_pass_before_turn_one() -> None:
    (beast,) = sources.source_audit(
        "december-v1008-daemons-beasts-of-nurgle-2026-12-16"
    ).observations
    (handler,) = [
        o
        for o in sources.source_audit(sources.BOUNDED_ID).observations
        if o.source_id.endswith(":horticulous-slimux")
    ]
    (seekers,) = [o for o in prices.source_audit().observations if o.source_id.endswith(":seekers")]
    assert (
        beast.source_observation_sha256
        == "137c1b0ea63e50ea4bcef427381b47cbc96c3724331aca7ad60278c4c44378ae"
    )
    assert (
        handler.source_observation_sha256
        == "487f448df3d15e2db07c0b71f24eefd637094420a8f96e7c370818380d88307b"
    )
    assert (
        seekers.source_observation_sha256
        == "927b0d5aba605c5b8bfa86271baa283dbae87b5cd37fbac073a3c129eebdbcc2"
    )
    assert 'SCOUTS 6"' in beast.operative_text.splitlines()
    assert 'SCOUTS 9"' in seekers.operative_text.splitlines()
    assert "SCOUTS" not in handler.operative_text
    s = _deploy()
    first = begin(s)
    assert first.actor_id == "player-a"
    assert {o.option_id for o in first.options} == {
        DONE,
        "scout_move:" + BEAST,
        "scout_move:" + SEEKERS,
    }
    with pytest.raises(DecisionError, match="not in the finite action space"):
        s.submit_option(
            request_id=first.request_id,
            option_id="scout_move:attached-unit:army-alpha:guard",
            result_id="mixed",
        )
    decline = s.fork()
    choose(decline, DONE, result_id="pass")
    assert not events(decline, "prebattle_scout_move_completed")
    assert_replay(decline)
    for index, (uid, limit) in enumerate(((BEAST, 6), (SEEKERS, 9))):
        proposal = choose(s, "scout_move:" + uid, result_id=f"scout-{index}")
        s = resume(s)
        _move(s, proposal, uid, limit)
        assert len(events(s, "prebattle_scout_move_completed")) == index + 1
        if index == 0:
            again = begin(s)
            if again.actor_id == "player-b":
                assert [o.option_id for o in again.options] == [DONE]
                again = choose(s, DONE, result_id="pass-enemy")
            assert again.actor_id == "player-a"
            assert {o.option_id for o in again.options} == {DONE, "scout_move:" + SEEKERS}
    assert_replay(resume(s))
