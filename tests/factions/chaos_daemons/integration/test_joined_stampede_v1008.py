"""Brass Stampede with a joined Skullmaster and two engaged enemies."""

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    daemon_unit,
    muster_daemon_duel,
    resume,
)
from tests.support.faction_batch01 import selection
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose, events, propose, roll, targets, witness
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import PlayerArmyListUnit
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def test_joined_stampede() -> None:
    (page,) = (
        o for o in prices.source_audit().observations if o.source_id.endswith(":bloodcrushers")
    )
    assert (
        page.source_observation_sha256
        == "9bed114b743e1e1f87a75ebf58ef03917868ee500448b9412bc3dbc4081c2b18"
    )
    assert "roll one D6 for each model in this unit: for each 4+" in page.operative_text
    leader = daemon_unit("harp", 85, ("000001456:skullmaster", 1))
    squad = PlayerArmyListUnit(
        declared_points=95, selection=selection(december_definitions(), "000001115", "claws")
    )
    enemy = daemon_unit("rival", 85, ("000001456:skullmaster", 1))
    cfg = muster_daemon_duel("01", (leader, squad), (enemy,), attached=True)

    life, units = formation_model_scene(
        config=cfg,
        poses={
            "harp": (Pose.at(9, 1.12),),
            "claws": (Pose.at(9, 3.3), Pose.at(9, 5.48), Pose.at(12.7, 3.3)),
            "belakor": (Pose.at(3, 2.05),),
            "rival": (Pose.at(3, 5.45),),
        },
        battle_phase=BattlePhase.CHARGE,
        turn_player_id="player-a",
    )
    state = life.state
    assert state
    scenario = battlefield_scenario_for_state(state=state)
    desc = state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=desc,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="stampede",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=desc)
    group = "attached-unit:" + units["claws"].unit_instance_id
    s = formation_session(life)

    assert all(a.roster_legality_report.is_legal for a in state.army_definitions)
    assert begin(s).decision_type == "select_charging_unit"
    r = choose(s, group, result_id="charge")
    assert r.decision_type == "select_charge_targets"
    assert roll(s).value == 4
    decline = s.fork()
    choose(decline, "decline_charge_targets", result_id="decline")
    assert not events(decline, "charge_move_completed")
    assert not events(decline, "catalog_unit_move_completed_mortal_wounds_target_requested")
    ids = tuple(units[k].unit_instance_id for k in ("belakor", "rival"))
    targets(s, ids)
    status = propose(s, group, ids, witness(state, group, -2.0))
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    r = begin(s)
    assert r.actor_id == "player-a"
    assert r.decision_type == "resolve_sequencing_order"
    (first,) = (o.option_id for o in r.options if o.option_id.startswith("next:catalog-move-rule:"))
    r = choose(s, first, result_id="stampede-first")
    assert r.decision_type == "select_catalog_unit_move_completed_mortal_wounds_target"
    assert r.actor_id == "player-a"
    body = payload_object(r.payload)
    assert body["source_rules_unit_instance_id"] == group
    assert body["source_unit_instance_id"] == units["claws"].unit_instance_id
    assert body["ability_id"] == "000001115:brass-stampede"
    assert body["optional"] is False
    assert body["available_target_unit_instance_ids"] == list(ids)
    assert len(r.options) == 2
    models = {*units["harp"].own_model_ids(), *units["claws"].own_model_ids()}
    assert len(models) == 4
    issued = body["roll_model_instance_ids"]
    assert isinstance(issued, list)
    assert sorted(models) == sorted(str(mid) for mid in issued)
    s = resume(s)
    for target in ids:
        branch = s.fork()
        (opt,) = (o.option_id for o in r.options if o.option_id.endswith(":target-" + target))
        next_request = choose(branch, opt, result_id="stampede")
        assert next_request.decision_type == "submit_movement_proposal"
        assert len(events(branch, "charge_move_completed")) == 1
        assert len(events(branch, "catalog_unit_move_completed_mortal_wounds_target_selected")) == 1
        rolls = events(branch, "unit_move_completed_mortal_wounds_rolled")
        assert len(rolls) == 4
        assert {
            str(payload_object(row["replay_payload"])["roll_model_instance_id"]) for row in rolls
        } == models
        assert all(row["target_unit_instance_id"] == target for row in rolls)
        successes: list[object] = []
        for row in rolls:
            assert row["rolling_player_id"] == "player-a"
            face = payload_object(row["trigger_roll"])["current_total"]
            assert type(face) is int
            if face >= 4:
                successes.append(row["effect_key"])
        applied = events(branch, "unit_move_completed_mortal_wounds_resolved")
        assert len(successes) == 2
        assert [item["effect_key"] for item in applied] == successes
        rolls_used: set[str] = set()
        for item in applied:
            assert item["target_unit_instance_id"] == target
            die = payload_object(payload_object(item["damage_roll"])["original_result"])
            assert payload_object(payload_object(die["spec"])["expression"])["sides"] == 3
            assert die["source"] == "rng"
            assert die["values"] == [item["mortal_wounds"]]
            rolls_used.add(str(die["roll_id"]))
        assert len(rolls_used) == 2
        shocks = events(branch, "unit_move_completed_battle_shock_resolved")
        assert sorted(str(x["target_unit_instance_id"]) for x in shocks) == list(ids)
        checkpoint = branch.to_persistence_payload()
        with pytest.raises(GameLifecycleError, match="request_id does not match pending request"):
            branch.submit_option(request_id=r.request_id, option_id=opt, result_id="again")
        assert branch.to_persistence_payload() == checkpoint
        if target == ids[0]:
            assert_replay(branch)


@pytest.mark.parametrize("charged", [True, False])
def test_skullmaster_lance(charged: bool) -> None:
    from tests.epic_challenge_helpers import submit_all_melee
    from tests.support.section02_consumers import payload_text
    from tests.support.section04_fixtures import weapon_rows
    from tests.support.section12_fixtures import decline_moves, melee_payload
    from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
    from warhammer40k_core.engine.weapon_abilities import LANCE_RULE_ID

    (page,) = (
        o for o in prices.source_audit().observations if o.source_id.endswith(":skullmaster")
    )
    assert (
        page.source_observation_sha256
        == "174685163c6c968ff11ec068d0e02467272c405d40f6fa3ce1344a971a50d8a1"
    )
    assert (
        "Juggernaut\u2019s bladed horn\nEXTRA ATTACKS\nLANCE\n4\n4+\n6\n-1\n1"
        in page.operative_text
    )
    leader = daemon_unit("rider", 85, ("000001456:skullmaster", 1))
    life, units = formation_model_scene(
        config=muster_daemon_duel("01", (leader,), ()),
        poses={"rider": (Pose.at(9 if charged else 7, 2.05),), "belakor": (Pose.at(3, 2.05),)},
        battle_phase=BattlePhase.CHARGE if charged else BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state
    group = units["rider"].unit_instance_id
    target = units["belakor"].unit_instance_id
    s = formation_session(life)
    if charged:
        assert begin(s).decision_type == "select_charging_unit"
        r = choose(s, group, result_id="charge")
        assert r.decision_type == "select_charge_targets"
        targets(s, (target,))
        status = propose(s, group, (target,), witness(state, group, -2.0))
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    assert len(events(s, "charge_move_completed")) == int(charged)
    r = decline_moves(s)
    assert r.decision_type == "select_fight_activation", (
        r.decision_type,
        [o.option_id for o in r.options],
    )
    assert r.actor_id == "player-a"
    (fight,) = [o for o in r.options if payload_object(o.payload).get("unit_instance_id") == group]
    req = choose(s, fight.option_id, result_id="fight")
    assert req.decision_type == "submit_melee_declaration", req.decision_type
    horns = {"000001456:juggernauts-bladed-horn:standard"}
    rows = [row for row in weapon_rows(req) if row["engaged_target_unit_instance_ids"]]
    assert {
        payload_text(row["weapon_profile_id"]) for row in rows if row["is_extra_attacks"]
    } == horns
    before = s.to_persistence_payload()
    rejected = s.submit_parameterized_payload(
        request_id=req.request_id, result_id="omit", payload=melee_payload(req)
    )
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert before == s.to_persistence_payload()
    s = resume(s)
    submit_all_melee(s, req)
    for i in range(8):
        if events(s, "attack_sequence_completed"):
            break
        q = begin(s)
        assert q.decision_type == "select_attack_weapon_group", (
            q.actor_id,
            q.decision_type,
            [o.option_id for o in q.options],
        )
        assert q.actor_id == "player-a"
        available: list[tuple[bool, str]] = []
        for opt in q.options:
            contributions = payload_object(payload_object(opt.payload)["gathered_group"])[
                "contributions"
            ]
            assert isinstance(contributions, list)
            profile = payload_text(payload_object(contributions[0])["weapon_profile_id"])
            available.append((profile not in horns, opt.option_id))
        choose(s, min(available)[1], result_id=f"resolve-{i}")
    (record,) = events(s, "attack_sequence_completion_state_recorded")
    seq = completed_attack_sequence(
        event_records=s.lifecycle.decision_controller.event_log.records,
        sequence_id=payload_text(record["sequence_id"]),
    )
    assert len(seq.attack_pools) == 2
    for pool in seq.attack_pools:
        assert pool.attacker_model_instance_id == units["rider"].own_model_ids()[0]
        horn = pool.weapon_profile_id in horns
        assert pool.target_unit_instance_id == target
        assert pool.targeting_rule_ids.count(LANCE_RULE_ID) == int(horn and charged)
        if horn:
            assert pool.attacks == 4
    wounds = [
        payload_object(e["payload"])
        for e in events(s, "attack_sequence_step")
        if e["step"] == "wound"
    ]
    assert horns <= {payload_text(w["weapon_profile_id"]) for w in wounds}
    for wound in wounds:
        horn = payload_text(wound["weapon_profile_id"]) in horns
        expected = int(horn and charged)
        assert wound["modifier"] == wound["capped_modifier"] == expected
    assert_replay(resume(s))
