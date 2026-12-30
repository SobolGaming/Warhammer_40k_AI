from dataclasses import replace

from tests.epic_challenge_helpers import submit_all_melee
from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.hellflayers import lash_config
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import begin, choose, events
from tests.support.section12_fixtures import decline_moves, select_fight
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose


def test_melee_lash() -> None:
    config = lash_config()
    a, b = config.army_muster_requests
    (leader,) = (u for u in a.unit_selections if u.unit_selection_id == "leader")
    (price,) = (t for t in a.unit_points if t.unit_selection_id == "leader")
    a = replace(a, unit_selections=(leader,), unit_points=(price,), attachment_declarations=())
    (enemy,) = b.unit_selections
    (role,) = enemy.model_profile_selections
    assert b.warlord_selection is not None
    caster = "000001462:changecaster"
    b = replace(
        b,
        unit_selections=(
            replace(
                enemy,
                datasheet_id="000001462",
                model_profile_selections=(replace(role, model_profile_id=caster),),
            ),
        ),
        warlord_selection=replace(b.warlord_selection, model_profile_id=caster),
    )
    assert config.army_catalog is not None
    cost = calculate_mfm_army_points(
        catalog=config.army_catalog,
        request=replace(b, unit_points=(), points_source_package_id=None),
    )
    b = replace(b, unit_points=cost.roster_unit_point_values())
    assert all(t.roster_legality_required for t in (a, b))
    life, units = formation_scene(
        config=replace(config, army_muster_requests=(a, b)),
        origins={"leader": Pose.at(25, 55), enemy.unit_selection_id: Pose.at(28.6, 55)},
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    s = formation_session(life)
    uid = units["leader"].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    assert decline_moves(s).decision_type == "select_fight_activation"
    req = select_fight(s, uid)
    if req.decision_type == "select_fight_unit_grant":
        req = choose(s, "decline_fight_unit_grant", result_id="decline")
    assert req.decision_type == "submit_melee_declaration"
    lash = "000004100:lashes-of-torment:2"
    rows = weapon_rows(req)
    assert all(r["weapon_profile_id"] != "000004100:lashes-of-torment:1" for r in rows)
    (row,) = (r for r in rows if r["weapon_profile_id"] == lash)
    assert row["is_extra_attacks"] is True
    assert row["model_instance_id"] == bearer
    submit_all_melee(s, req)
    s = resume(s)
    group = begin(s)
    assert group.decision_type == "select_attack_weapon_group"
    (pick,) = (
        o
        for o in group.options
        if payload_object(payload_object(o.payload)["gathered_group"])["total_attacks"] == 6
    )
    choose(s, pick.option_id, result_id="lashes-first")
    steps = events(s, "attack_sequence_step")
    wounds = [
        payload_object(t["payload"])
        for t in steps
        if t["step"] == "wound" and payload_object(t["payload"])["weapon_profile_id"] == lash
    ]
    assert wounds
    print("melee", [(w["unmodified_roll"], w["critical"]) for w in wounds], flush=True)
    for w in wounds:
        assert w["critical_threshold"] == 3
        assert w["critical_is_threshold"] is True
    s = resume(s)
    rep = ReplayRunner.from_payload(s.replay_artifact(artifact_id="melee-lash")).run()
    assert rep.reproduced_exactly
    print("exact", rep.reproduced_decision_count, rep.final_event_log_hash, flush=True)
