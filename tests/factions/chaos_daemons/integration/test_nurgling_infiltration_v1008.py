"""Physical edge distances for opposing December Nurgling Swarms during deployment."""

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    daemon_unit,
    muster_daemon_duel,
    resume,
)
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import player_army_list_from_json_bytes
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

A = "army-alpha:nurglings"
B = "army-beta:nurglings"
RADIUS = 20 / 25.4


def _deploy(s: LocalGameSession, uid: str, x: float, y: float, step: float) -> None:
    q = begin(s)
    assert q.decision_type == "select_deployment_unit"
    r = choose(s, "deploy:" + uid, result_id="place-" + uid)
    assert r.decision_type == "submit_deployment_placement"
    data = deployment_placement_payload_for_request(
        s.lifecycle, request=r, pose_factory=lambda i, _p, _m: Pose.at(x, y + i * step)
    )
    result = s.submit_parameterized_payload(
        request_id=r.request_id, result_id="poses-" + uid, payload=data
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.payload


def test_nurgling_infiltration_requires_every_base_beyond_both_limits() -> None:
    obs = next(o for o in prices.source_audit().observations if o.source_id.endswith(":nurglings"))
    assert obs.source_observation_sha256 == (
        "f9c3c64190b1c97c220a8c47b9606fb6605176be7c1239d7c68fcecf2e53d3ce"
    )
    assert "Nurgling Swarm 40mm" in obs.operative_text
    assert "INFILTRATORS" in obs.operative_text.splitlines()
    (swarm,) = [
        u
        for u in player_army_list_from_json_bytes(prices.roster_bytes("monster-mash")).units
        if u.selection.datasheet_id == "000001133"
    ]
    assert swarm.declared_points == 40
    caster = daemon_unit("caster", 60, ("000001462:changecaster", 1))
    s = LocalGameSession()
    s.start(muster_daemon_duel("01", (caster, swarm), (swarm,)))
    for i in range(4):
        q = begin(s)
        option = {
            "select_secondary_missions": "fixed:assassination:bring_it_down",
            "select_reserve_declaration": "complete_reserve_declarations",
        }[q.decision_type]
        choose(s, option, result_id=f"setup-{i}")
    assert begin(s).actor_id == "player-b"
    _deploy(s, B, 1.25, 22, -1.8)
    selector = begin(s)
    assert selector.actor_id == "player-a"
    r = choose(s, "deploy:" + A, result_id="place-swarm")
    context = DeploymentPlacementRequest.from_decision_request_payload(r.payload)
    assert context.unit_instance_id == A
    assert len(context.model_instance_ids) == 3
    s = resume(s)
    state = s.lifecycle.state
    assert state
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    assert state.battlefield_state
    (blocker, *_) = state.battlefield_state.unit_placement_by_id(B).model_placements
    assert blocker.pose == Pose.at(1.25, 22)
    assert state.mission_setup
    (zone,) = state.mission_setup.enemy_deployment_zones_for_player("player-a")
    # The defender zone ends at y=18. On the opposite flank the nearest
    # deployed base extends toward the attacker by one additional radius.
    for rule, x, edge, obstacle in (
        ("zone", 42.75, 18.0, zone.deployment_zone_id),
        ("unit", 1.25, 22 + RADIUS, blocker.model_instance_id),
    ):
        game = s.fork()
        for gap in (8.0, 8.01):
            first_y = edge + gap + RADIUS

            def placement_pose(i: int, _p: str, _m: str, x: float = x, y: float = first_y) -> Pose:
                return Pose.at(x, y + i * 1.8)

            data = deployment_placement_payload_for_request(
                game.lifecycle,
                request=r,
                pose_factory=placement_pose,
            )
            before = game.lifecycle.to_payload()
            result = game.submit_parameterized_payload(
                request_id=r.request_id, result_id=f"{rule}-{gap}", payload=data
            )
            if gap == 8:
                assert result.status_kind is LifecycleStatusKind.INVALID
                violations = payload_object(result.payload)["violations"]
                assert isinstance(violations, list)
                (bad,) = violations
                violation = payload_object(bad)
                assert violation["violation_code"] == f"infiltrators_enemy_{rule}_distance"
                assert violation["model_instance_id"] == context.model_instance_ids[0]
                assert violation["blocker_id"] == obstacle
                assert game.lifecycle.to_payload() == before
                assert begin(game) == r
            else:
                assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, (
                    result.payload
                )
        assert begin(game).actor_id == "player-b"
        with pytest.raises(GameLifecycleError, match="does not match pending request"):
            game.submit_option(
                request_id=selector.request_id, option_id="deploy:" + A, result_id="stale"
            )
        _deploy(game, "army-beta:belakor", 40.8, 2.4, 0)
        again = begin(game)
        assert [o.option_id for o in again.options] == ["deploy:army-alpha:caster"]
        _deploy(game, "army-alpha:caster", 4, 57, 0)
        assert len(events(game, "deployment_unit_placed")) == 4
        restored = resume(game)
        final = restored.lifecycle.state
        assert final
        assert final.battlefield_state
        placed = final.battlefield_state.unit_placement_by_id(A).model_placements
        assert [m.pose for m in placed] == [
            Pose.at(x, edge + 8.01 + RADIUS + i * 1.8) for i in range(3)
        ]
        assert_replay(restored)
