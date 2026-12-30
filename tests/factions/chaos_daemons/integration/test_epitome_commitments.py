from collections import Counter
from copy import deepcopy

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import resume
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.random_melee_helpers import single_target_commitment_payload
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import body, choose, pending, weapon_rows
from tests.support.section11_fixtures import begin, events
from tests.support.section12_fixtures import decline_moves, select_fight
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.fight_resolution import melee_declaration_proposal_from_payload
from warhammer40k_core.engine.melee_weapon_commitment import COMMITMENT_KEY, budgets_from_commitment
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("attached", [True, False])
def test_epitome(attached: bool) -> None:
    cfg = epitome_daemonettes_config(attached=attached)
    life, u = formation_model_scene(
        config=cfg,
        poses={
            "epitome": (Pose.at(27.8, 55),),
            "daemonettes": tuple(Pose.at(30 + 1.30 * i, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(23.9, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    scenario = battlefield_scenario_for_state(state=state)
    board = scenario.battlefield_state
    desc = state.ruleset_descriptor_for_runtime_policy()
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=desc,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="engagement",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=desc)
    s = formation_session(life)
    first = decline_moves(s)
    assert first.actor_id == "player-a"
    assert payload_object(first.payload)["ordering_band"] == "fights_first"
    (leader,) = u["epitome"].own_model_ids()
    uid = (
        "attached-unit:" + u["daemonettes"].unit_instance_id
        if attached
        else u["epitome"].unit_instance_id
    )
    req = select_fight(s, uid)
    assert req.decision_type == "select_melee_weapon"
    for expected in ("000001647:ravaging-claws:1", "000001647:coiled-tentacles:1"):
        assert req.decision_type == "select_melee_weapon"
        (option,) = req.options
        assert payload_object(option.payload)["weapon_profile_id"] == expected
        assert payload_object(option.payload)["model_instance_id"] == leader
        choose(s, req, req.options[0].option_id)
        req = pending(s)
    assert req.decision_type == "submit_melee_declaration"
    costs = {
        v.weapon_profile_id: v
        for v in budgets_from_commitment(body(req)[COMMITMENT_KEY]).values()
        if v.model_instance_id == leader
    }
    assert costs["000001647:ravaging-claws:1"].base_attacks == 8
    assert 1 <= costs["000001647:coiled-tentacles:1"].base_attacks <= 6
    rows = weapon_rows(req)
    attacks = {
        payload_text(r["weapon_profile_id"]): r for r in rows if r["model_instance_id"] == leader
    }
    assert set(attacks) == {"000001647:coiled-tentacles:1", "000001647:ravaging-claws:1"}
    for key, r in attacks.items():
        extra = key == "000001647:coiled-tentacles:1"
        assert r["is_extra_attacks"] is extra
        assert r["engaged_target_unit_instance_ids"] == [u["belakor"].unit_instance_id]
        assert payload_object(r["weapon_profile"])["keywords"] == (
            ["Extra Attacks"] if extra else ["Devastating Wounds"]
        )
    bad = single_target_commitment_payload(req)
    ds = bad["declarations"]
    assert isinstance(ds, list)
    ds.append(deepcopy(ds[0]))
    before = s.lifecycle.to_payload()
    rejected = s.submit_parameterized_payload(
        request_id=req.request_id, result_id="duplicate", payload=bad
    )
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert payload_object(rejected.payload)["invalid_reason"] == "melee_commitment_drift"
    assert s.lifecycle.to_payload() == before
    s = resume(s)
    assert pending(s).history_token() == req.history_token()
    result = s.submit_parameterized_payload(
        request_id=req.request_id, result_id="valid", payload=single_target_commitment_payload(req)
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result.message
    (accepted,) = events(s, "melee_declaration_accepted")
    assert (
        accepted["proposal"]
        == melee_declaration_proposal_from_payload(
            single_target_commitment_payload(req)
        ).to_payload()
    )
    group = begin(s)
    assert group.decision_type == "select_attack_weapon_group"
    submit_fixture_request(s, group)
    assert begin(s).decision_type == "select_fight_activation"
    steps = events(s, "attack_sequence_step")
    hits = {
        payload_text(t["attack_context_id"]): payload_text(
            payload_object(t["payload"])["weapon_profile_id"]
        )
        for t in steps
        if t["step"] == "hit"
    }
    assert Counter(hits.values()) == {key: v.base_attacks for key, v in costs.items()}
    critical = {
        payload_text(t["attack_context_id"])
        for t in steps
        if t["step"] == "wound"
        and payload_object(t["payload"])["critical"]
        and hits[payload_text(t["attack_context_id"])] == "000001647:ravaging-claws:1"
    }
    assert len(critical) == (0 if attached else 2)
    assert not any(
        payload_text(t["attack_context_id"]) in critical for t in steps if t["step"] == "save"
    )
    deferred = events(s, "devastating_wounds_deferred")
    assert len(deferred) == len(critical)
    assert {payload_text(row["attack_context_id"]) for row in deferred} == critical
    damage_sources: list[str] = []
    for t in steps:
        if t["step"] == "damage" and payload_text(t["attack_context_id"]) in critical:
            damage_sources.append(payload_text(t["attack_context_id"]))
            src = payload_object(payload_object(t["payload"])["deferred_mortal_wounds"])
            assert src["source_model_instance_id"] == leader
            assert (
                payload_object(src["source_weapon_profile"])["profile_id"]
                == "000001647:ravaging-claws:1"
            )
    applied = events(s, "devastating_wounds_mortal_wounds_applied")
    assert sorted(damage_sources) == sorted(critical)
    assert len(applied) == len(critical)
    applied_ids: list[str] = []
    for row in applied:
        assert row["target_unit_instance_id"] == u["belakor"].unit_instance_id
        assert row["attacking_unit_instance_id"] == uid
        ids = row["attack_context_ids"]
        assert isinstance(ids, list)
        (packet_id,) = ids
        applied_ids.append(payload_text(packet_id))
        assert row["source_rule_id"] == "weapon-ability:devastating-wounds"
    assert sorted(applied_ids) == sorted(critical)
    after = resume(s)
    rep = ReplayRunner.from_payload(after.replay_artifact(artifact_id="epitome")).run()
    assert rep.reproduced_exactly
    assert rep.reproduced_decision_count == 9
    print("exact", attached, rep.reproduced_decision_count, rep.final_event_log_hash, flush=True)
