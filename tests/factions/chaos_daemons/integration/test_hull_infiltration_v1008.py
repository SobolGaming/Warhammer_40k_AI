"""Opposed December Infiltrators use the nominal Gnarlmaw hull and each Blue base."""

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
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("hull_second", [False, True], ids=["blue-after-hull", "hull-after-blue"])
def test_infiltration_measures_between_base_and_hull(hull_second: bool) -> None:
    caster = daemon_unit("caster", 60, ("000001462:changecaster", 1))
    tree = daemon_unit("tree", 100, ("000001470:feculent-gnarlmaw", 1))
    blue = daemon_unit("blue", 115, ("000002583:blue-horrors", 10))
    first, second = (blue, tree) if hull_second else (tree, blue)
    config = muster_daemon_duel("01", (caster, second), (first,))
    assert config.army_catalog
    for unit, slug in ((tree, "feculent-gnarlmaw"), (blue, "blue-horrors")):
        sheet = config.army_catalog.datasheet_by_id(unit.selection.datasheet_id)
        assert [a.source_id for a in sheet.abilities if a.ability_id == "000008345"] == [
            f"40k-app:v1008:chaos-daemons:{slug}:infiltrators"
        ]
    s = LocalGameSession()
    s.start(config)
    for kind, option in (
        ("select_secondary_missions", "fixed:assassination:bring_it_down"),
        ("select_reserve_declaration", "complete_reserve_declarations"),
    ):
        for actor in ("player-a", "player-b"):
            q = begin(s)
            assert (q.actor_id, q.decision_type) == (actor, kind)
            choose(s, option, result_id=f"{kind}-{actor}")
    assert begin(s).actor_id == "player-b"
    enemy = "army-beta:" + first.selection.unit_selection_id
    defender = choose(s, "deploy:" + enemy, result_id="defender")
    data = deployment_placement_payload_for_request(
        s.lifecycle,
        request=defender,
        pose_factory=lambda i, _p, _m: Pose.at(41.5 + 1.2 * (i % 2), 20.5 - 1.2 * (i // 2)),
    )
    accepted = s.submit_parameterized_payload(
        request_id=defender.request_id, result_id="first", payload=data
    )
    assert accepted.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, accepted.payload
    selector = begin(s)
    assert selector.actor_id == "player-a"
    own = "army-alpha:" + second.selection.unit_selection_id
    req = choose(s, "deploy:" + own, result_id="attacker")
    ctx = DeploymentPlacementRequest.from_decision_request_payload(req.payload)
    assert ctx.unit_instance_id == own
    assert len(ctx.model_instance_ids) == (1 if hull_second else 10)
    s = resume(s)
    state = s.lifecycle.state
    assert state
    assert state.battlefield_state
    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    blocker = state.battlefield_state.unit_placement_by_id(enemy).model_placements[0]
    assert blocker.pose == Pose.at(41.5, 20.5)
    # Unrotated 120 x 90 mm estimated hull, opposing 25 mm circular base.
    # The closest pair shares an x coordinate on the clear east flank.
    for gap in (8.0, 8.01):
        y = 20.5 + (45 + 12.5) / 25.4 + gap

        def placement_pose(i: int, _p: str, _m: str, y: float = y) -> Pose:
            return Pose.at(41.5 - 1.2 * (i % 5), y + 1.2 * (i // 5))

        proposal = deployment_placement_payload_for_request(
            s.lifecycle,
            request=req,
            pose_factory=placement_pose,
        )
        before = s.to_persistence_payload()
        result = s.submit_parameterized_payload(
            request_id=req.request_id, result_id=f"try-{gap}", payload=proposal
        )
        if gap == 8:
            assert result.status_kind is LifecycleStatusKind.INVALID, result.payload
            violations = payload_object(result.payload)["violations"]
            assert isinstance(violations, list)
            (bad,) = violations
            row = payload_object(bad)
            assert row["violation_code"] == "infiltrators_enemy_unit_distance"
            assert row["model_instance_id"] == ctx.model_instance_ids[0]
            assert row["blocker_id"] == blocker.model_instance_id
            assert s.to_persistence_payload() == before
            s = resume(s)
            assert begin(s) == req
        else:
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.payload
    s = resume(s)
    assert begin(s).actor_id == "player-b"
    with pytest.raises(GameLifecycleError, match="does not match pending request"):
        s.submit_option(
            request_id=selector.request_id, option_id="deploy:" + own, result_id="stale"
        )
    assert [event["unit_instance_id"] for event in events(s, "deployment_unit_placed")] == [
        enemy,
        own,
    ]
    assert_replay(s)
