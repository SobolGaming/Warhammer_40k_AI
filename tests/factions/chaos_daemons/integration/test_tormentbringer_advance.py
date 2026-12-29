"""Physical Lash profiles use their own mode and target keywords."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.hellflayers import lash_config
from tests.factions.chaos_daemons.movement import move_formation
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose


def test_advance_lash_before_turn_cleanup() -> None:
    config = lash_config()
    a, b = config.army_muster_requests
    (leader,) = tuple(u for u in a.unit_selections if u.unit_selection_id == "leader")
    (price,) = tuple(t for t in a.unit_points if t.unit_selection_id == "leader")
    assert price.points == 135
    # Keep a second activation available to isolate shooting from turn cleanup.
    a = replace(
        a,
        unit_selections=(leader, replace(leader, unit_selection_id="second")),
        unit_points=(price, replace(price, unit_selection_id="second")),
        attachment_declarations=(),
    )
    config = replace(config, army_muster_requests=(a, b))
    foe = "harp"
    assert all(r.roster_legality_required for r in config.army_muster_requests)
    life, units = formation_scene(
        config=config,
        origins={"leader": Pose.at(25, 55), foe: Pose.at(35, 55), "second": Pose.at(15, 55)},
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    s = formation_session(life)
    uid = units["leader"].unit_instance_id
    tid = units[foe].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    assert begin(s).decision_type == "select_movement_unit"
    choose(s, units["second"].unit_instance_id, result_id="idle")
    choose(s, "remain_stationary", result_id="hold")
    choose(s, uid, result_id="move")
    advance = choose(s, "advance", result_id="advance")
    moved = move_formation(s, advance, 1)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    assert len(events(s, "advance_roll_resolved")) == 1
    assert begin(s).decision_type == "select_shooting_unit"
    mode = choose(s, uid, result_id="shoot")
    assert [o.option_id for o in mode.options] == ["assault"]
    req = choose(s, "assault", result_id="mode")
    (weapon,) = weapon_rows(req)
    assert weapon["model_instance_id"] == bearer
    assert weapon["weapon_profile_id"] == "000004100:lashes-of-torment:1"
    s = resume(s)
    before = s.to_persistence_payload()
    invalid = submit(s, [weapon], [tid], "normal", result_id="wrong-mode")
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert s.to_persistence_payload() == before
    fired = submit(s, [weapon], [tid], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    (pool,) = accepted_pools(s)
    assert pool["shooting_type"] == "assault"
    assert pool["attacker_model_instance_id"] == bearer
    steps = events(s, "attack_sequence_step")
    wounds = [payload_object(t["payload"]) for t in steps if t["step"] == "wound"]
    print(
        "rolls",
        [(w["unmodified_roll"], w["critical_threshold"], w["critical"]) for w in wounds],
        flush=True,
    )
    assert wounds
    assert any(w["critical"] and w["unmodified_roll"] in (3, 4, 5) for w in wounds)
    for w in wounds:
        assert w["weapon_profile_id"] == weapon["weapon_profile_id"]
        assert w["critical_threshold"] == 3
        assert w["critical_is_threshold"] is True
    assert begin(s).decision_type == "select_shooting_unit"
    s = resume(s)
    replay = ReplayRunner.from_payload(s.replay_artifact(artifact_id="assault")).run()
    assert replay.reproduced_exactly
    print("exact", replay.reproduced_decision_count, replay.final_event_log_hash, flush=True)
