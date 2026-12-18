"""Ordinary December Terminator Shooting."""

from dataclasses import replace
from typing import Any, cast

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase13b_shooting_declaration_helpers import (
    _proposal_from_declarations,
    _proposal_from_request,
)
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import WarlordSelection
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_butchers_v1008 as source,
)

A = "player-a"
B = "player-b"
FRONT = "army-alpha:terminators"

UID = "000002629"
DET = "butchers-of-khorne"


def obj(value: object) -> dict[str, Any]:
    assert isinstance(value, dict)
    return cast(dict[str, Any], value)


def configuration(gear: str) -> GameConfig:
    cat, geo = prices.roster_catalog("berzerkers", detachment_id=DET)
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    units = {u.selection.unit_selection_id: u for u in base.units}
    lord = units["angron"]
    front = PlayerArmyListUnit(
        UnitMusterSelection(
            "terminators",
            UID,
            (
                ModelProfileSelection(UID + ":terminator-champion", 1),
                ModelProfileSelection(UID + ":chaos-terminators", 4),
            ),
        ),
        175,
    )
    from warhammer40k_core.engine.wargear_selections import WargearSelection

    alt = WargearSelection(
        UID + ":chaos-terminators:replace:" + gear,
        UID + ":chaos-terminators",
        (UID + ":" + gear,),
    )
    front = replace(front, selection=replace(front.selection, wargear_selections=(alt,)))
    a = replace(
        base,
        army_list_id="avalanche-ordinary-a",
        units=(lord, front),
        declared_total_points=525,
        detachment_selection=DetachmentSelection("world-eaters", (DET,)),
        force_disposition_id="take-and-hold",
        enhancement_assignments=(),
        attachment_declarations=(),
        dedicated_transport_manifests=(),
        provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
    )
    other = replace(lord, selection=replace(lord.selection, unit_selection_id="other"))
    b = replace(
        a,
        army_list_id="target-ordinary-b",
        units=(
            other,
            replace(front, selection=replace(front.selection, unit_selection_id="near")),
            units["forgefiend-1"],
            units["forgefiend-2"],
        ),
        declared_total_points=835,
        warlord_selection=WarlordSelection(
            other.selection.model_profile_selections[0].model_profile_id,
            1,
            "other",
            "ordinary-avalanche:warlord",
        ),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=cat, army_list=roster, army_id=aid, player_id=pid
        )
        for roster, aid, pid in ((a, "army-alpha", A), (b, "army-beta", B))
    )
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id="take-and-hold",
        defender_force_disposition_id="take-and-hold",
    )
    # The shared Fight fixture is an open board, with its own geometry and no tournament terrain.
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="butchers-open",
        deployment_map_id="butchers-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    return GameConfig(
        game_id="q7-terminator-torrent",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        mission_setup=mission,
        army_catalog=cat,
        model_geometries=geo,
        army_muster_requests=requests,
        player_ids=("player-a", "player-b"),
        turn_order=(B, A),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )


FIRST = "army-beta:forgefiend-1"
NEAR = "army-beta:near"
PROFILE = UID + ":heavy-flamer:standard"
CAPTURE = "15eef2aec189856742aa250f88a402e4762138836799b07955cd9f9be3faf4e6"


def fixture(gear: str) -> GameLifecycle:
    cfg = configuration(gear)
    lc, _ = fight_lifecycle(
        config=cfg,
        game_id=cfg.game_id,
        alpha_unit_ids=("angron", "terminators"),
        enemy_unit_ids=("other", "near", "forgefiend-1", "forgefiend-2"),
        origins={},
        poses_by_unit_key={
            "angron": (Pose.at(5, 45),),
            "other": (Pose.at(35, 29),),
            "near": tuple(Pose.at(17, y) for y in (16, 18, 20, 22, 24)),
            "terminators": tuple(
                Pose.at(x, y) for x, y in ((10, 16), (10, 18), (10, 20), (10, 22), (10, 24))
            ),
            "forgefiend-1": (Pose.at(27, 15),),
            "forgefiend-2": (Pose.at(28, 26),),
        },
        battle_phase=BattlePhase.SHOOTING,
        record_deployment=True,
        turn_player_id=A,
    )
    assert lc.state is not None
    assert all(a.roster_legality_report.is_legal for a in lc.state.army_definitions)
    return lc


def choose(g: LocalGameSession, q: DecisionRequest, opt: str, key: str) -> DecisionRequest:
    result = g.submit_option(request_id=q.request_id, result_id=key, option_id=opt)
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    return pending_request(g)


def test_terminator_torrent() -> None:
    sheet, _ = source.source_audit().observations
    assert sheet.app_version == "1008"
    assert sheet.capture_sha256 == CAPTURE
    assert 'Heavy flamer\nIGNORES COVER\nTORRENT\n12"\nD6\n-\n5\n-1\n1' in sheet.operative_text
    assert (
        "For every 5 models in this unit, 1 Chaos Terminator\u2019s combi-bolter "
        "can be replaced with one of the following: ◦ 1 heavy flamer ◦ 1 reaper autocannon"
        in sheet.operative_text
    )
    g = session_from_casualty_checkpoint(fixture("heavy-flamer"))
    q = choose(g, pending_request(g), FRONT, "shoot")
    if q.decision_type == "select_shooting_type":
        q = choose(g, q, "normal", "normal")
    req = obj(obj(q.payload)["proposal_request"])
    (weapon,) = [w for w in req["available_weapons"] if w["weapon_profile_id"] == PROFILE]
    assert len(req["available_weapons"]) == 5
    rows = [
        r
        for r in req["target_candidates"]
        if r["weapon_instance_id"] == weapon["weapon_instance_id"]
    ]
    assert {r["target_unit_instance_id"] for r in rows if r["is_legal"]} == {NEAR}
    assert any(
        r["target_unit_instance_id"] == FIRST and r["is_legal"] for r in req["target_candidates"]
    )
    p = _proposal_from_request(request=q, target_unit_id=NEAR, weapon_profile_id=PROFILE)
    (decl,) = p.declarations
    assert decl.attacker_model_instance_id == weapon["model_instance_id"]
    wrong = _proposal_from_declarations(
        request=q, declarations=(replace(decl, target_unit_instance_id=FIRST),)
    )
    fork = LocalGameSession.from_persistence_payload(g.to_persistence_payload())
    invalid = fork.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="wrong-target",
        payload=validate_json_value(wrong.to_payload()),
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert [
        v["violation_code"] for v in obj(invalid.payload)["proposal_validation"]["violations"]
    ] == ["target_out_of_range"]
    assert not events(fork, "shooting_declaration_accepted")
    assert not events(fork, "attack_sequence_step")
    result = g.submit_parameterized_payload(
        request_id=q.request_id, result_id="torrent", payload=validate_json_value(p.to_payload())
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    for _ in range(20):
        request = pending_request(g)
        if events(g, "attack_sequence_completion_state_recorded"):
            break
        submit_gameplay_request(g, request)
    (completion,) = events(g, "attack_sequence_completion_state_recorded")
    ctl = g.lifecycle.decision_controller
    es = ctl.event_log.records
    seq = completed_attack_sequence(event_records=es, sequence_id=str(completion["sequence_id"]))
    (pool,) = seq.attack_pools
    assert seq.attacking_unit_instance_id == FRONT
    assert pool.weapon_profile_id == PROFILE
    assert pool.target_unit_instance_id == NEAR
    steps = events(g, "attack_sequence_step")
    hits = [obj(r["payload"]) for r in steps if r["step"] == "hit"]
    assert 1 <= pool.attacks <= 6
    assert len(hits) == pool.attacks == sum(r["step"] == "wound" for r in steps)
    assert all(
        r["skipped"] is True
        and r["successful"] is True
        and r["critical"] is False
        and r["roll_state"] is None
        for r in hits
    )
    assert not any(
        obj(r["spec"])["roll_type"] == "attack_sequence.hit" for r in events(g, "dice_rolled")
    )
    (index,) = [i for i, e in enumerate(es) if e.event_type == "shooting_declaration_accepted"]
    ev = obj(es[index].payload)
    from warhammer40k_core.engine.ranged_attack_count_gathering import RANGED_ATTACK_COUNTS_GATHERED

    (roll,) = [
        r
        for r in events(g, "dice_rolled")
        if obj(r["spec"])["roll_type"] == "number_of_attacks_roll"
    ]
    (count,) = events(g, RANGED_ATTACK_COUNTS_GATHERED)
    assert count["sequence_id"] == seq.sequence_id
    assert count["counts"] == [
        {"pool_index": 0, "roll_id": roll["roll_id"], "attacks": pool.attacks}
    ]
    assert isinstance(roll["values"], list)
    assert pool.attacks == roll["values"][0]
    assert pool.pending_attack_count_bonus is None
    assert ev["attack_pools"] == [
        replace(pool, attacks=0, pending_attack_count_bonus=0).to_payload()
    ]
    assert ev["unit_instance_id"] == FRONT
    assert ev["active_player_id"] == A
    assert seq.sequence_id == "attack-sequence:" + ev["result_id"]
    decisions = tuple(ctl.records)
    record = validate_mutation_decision_closure(
        event_records=es,
        decision_records=decisions,
        mutation_index=index,
        request_id=ev["request_id"],
        result_id=ev["result_id"],
    )
    assert record.request.to_payload() == q.to_payload()
    assert record.result.payload == p.to_payload()
    assert ev["visibility_cache_key"] == req["visibility_cache_key"]
    assert ev["proposal_request_id"] == req["request_id"]
    assert_exact_replay(g)
    print("exact default replay", obj(g.to_persistence_payload())["event_log_hash"])


def test_terminator_rapid_fire() -> None:
    """Core 24.30 checks half range at Select Targets. Use the same weapon in both forks."""
    sheet, _ = source.source_audit().observations
    assert sheet.app_version == "1008"
    assert sheet.capture_sha256 == CAPTURE
    assert (
        "Reaper autocannon\nDEVASTATING WOUNDS\nRAPID FIRE 2\n"
        'SUSTAINED HITS 1\n36"\n4\n4+\n7\n-1\n1' in sheet.operative_text
    )
    profile = UID + ":reaper-autocannon:standard"
    game = session_from_casualty_checkpoint(fixture("reaper-autocannon"))
    q = choose(game, pending_request(game), FRONT, "shoot")
    if q.decision_type == "select_shooting_type":
        q = choose(game, q, "normal", "normal")
    req = obj(obj(q.payload)["proposal_request"])
    (weapon,) = [w for w in req["available_weapons"] if w["weapon_profile_id"] == profile]
    # F1 is within 18 inches of the gunner. The opposing Angron is beyond 18 but within 36.
    for g, target, expected in ((game.fork(), FIRST, 6), (game, "army-beta:other", 4)):
        proposal = _proposal_from_request(
            request=q, target_unit_id=target, weapon_profile_id=profile
        )
        (decl,) = proposal.declarations
        assert decl.weapon_instance_id == weapon["weapon_instance_id"]
        assert decl.attacker_model_instance_id == weapon["model_instance_id"]
        status = g.submit_parameterized_payload(
            request_id=q.request_id,
            result_id="reaper",
            payload=validate_json_value(proposal.to_payload()),
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status
        (accepted,) = events(g, "shooting_declaration_accepted")
        (planned,) = obj(accepted)["attack_pools"]
        assert planned["attacks"] == expected
        assert ("weapon-ability:rapid-fire:2" in planned["targeting_rule_ids"]) == (expected == 6)
        for _ in range(30):
            request = pending_request(g)
            if events(g, "attack_sequence_completion_state_recorded"):
                break
            submit_gameplay_request(g, request)
        (completion,) = events(g, "attack_sequence_completion_state_recorded")
        seq = completed_attack_sequence(
            event_records=g.lifecycle.decision_controller.event_log.records,
            sequence_id=str(completion["sequence_id"]),
        )
        (pool,) = seq.attack_pools
        assert pool.weapon_profile_id == profile
        assert pool.weapon_instance_id == decl.weapon_instance_id
        assert pool.target_unit_instance_id == target
        assert pool.attacks == expected
        hits = [obj(r["payload"]) for r in events(g, "attack_sequence_step") if r["step"] == "hit"]
        assert len(hits) == expected
        assert all(hit["skipped"] is False for hit in hits)
        assert_exact_replay(g)
        print(target, pool.attacks, obj(g.to_persistence_payload())["event_log_hash"])
