"""Retained Hellflayer and Tormentbringer resolve only their own critical wounds."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import (
    formation_model_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import (
    enrapturess_config,
    resume,
)
from tests.factions.chaos_daemons.hellflayers import (
    attached_hellflayers_config,
    leave_one_wound,
)
from tests.psychic_modifier_helpers import submit_fixture_request
from tests.support.section02_consumers import payload_int, payload_object, payload_text
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import (
    DECLINE_DESTRUCTION_REACTION_OPTION_ID,
)
from warhammer40k_core.engine.decision_request import DecisionOption
from warhammer40k_core.engine.lethal_hits import AUTO_WOUND_OPTION_ID
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.retained_model_presence import retained_model_ids
from warhammer40k_core.engine.return_placement_legality import (
    validate_model_placement_endpoints,
)
from warhammer40k_core.engine.unit_coherency import (
    assert_battlefield_rules_units_in_coherency,
)
from warhammer40k_core.geometry.pose import Pose


def _pool(option: DecisionOption) -> int:
    group = payload_object(payload_object(option.payload)["gathered_group"])
    parts = group["contributions"]
    assert isinstance(parts, list)
    (part,) = parts
    return payload_int(payload_object(part)["pool_index"])


def _retained_pair() -> tuple[LocalGameSession, str, str]:
    config = attached_hellflayers_config(1)
    ours, theirs = config.army_muster_requests
    catalog = config.army_catalog
    assert catalog is not None
    dancers = enrapturess_config(attached=False, seed="01").army_muster_requests[0]
    (guard,) = (u for u in dancers.unit_selections if u.unit_selection_id == "claws")
    chosen = replace(
        theirs,
        unit_selections=(*theirs.unit_selections, guard),
        unit_points=(),
        points_source_package_id=None,
    )
    theirs = replace(
        chosen,
        unit_points=calculate_mfm_army_points(
            catalog=catalog, request=chosen
        ).roster_unit_point_values(),
        points_source_package_id=theirs.points_source_package_id,
    )
    life, units = formation_model_scene(
        config=replace(config, army_muster_requests=(ours, theirs), private_rng_seed="04" * 32),
        poses={
            "harp": (Pose.at(5, 55),),
            "other": (Pose.at(10, 55),),
            "leader": (Pose.at(28.2, 1.95),),
            "guard": (Pose.at(28.2, 5.75),),
            "belakor": (Pose.at(36, 55),),
            "claws": tuple(Pose.at(x, 2.0 + i * 1.30) for x in (31.4, 32.7) for i in range(5)),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
    assert life.state is not None
    scenario = battlefield_scenario_for_state(state=life.state)
    descriptor = life.state.ruleset_descriptor_for_runtime_policy()
    board = scenario.battlefield_state
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=descriptor,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Frenzy",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    assert ours.roster_legality_required
    assert theirs.roster_legality_required
    group = "attached-unit:" + units["guard"].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    (victim,) = units["guard"].own_model_ids()
    for mid, initial in ((victim, 7), (bearer, 12)):
        leave_one_wound(life, group, mid, initial=initial, key="fixture:prior:" + mid)
    session = formation_session(life)
    offer = begin(session)
    (resolved,) = events(life, "battle_shock_test_resolved")
    assert "000001142:horrifying-beauty" in str(payload_object(resolved.payload)["batch_id"])
    assert (
        payload_object(payload_object(resolved.payload)["battle_shock_result"])["passed"] is False
    )

    assert not config.allow_legacy_non_strict_rosters
    for mid, answer in ((victim, "response-0"), (bearer, "leader-response")):
        assert offer.decision_type == "select_destruction_reaction"
        assert offer.actor_id == "player-a"
        context = payload_object(payload_object(offer.payload)["destruction_context"])
        assert context["model_instance_id"] == mid
        (action,) = (
            o.option_id
            for o in offer.options
            if o.option_id != DECLINE_DESTRUCTION_REACTION_OPTION_ID
        )
        session = resume(session)
        choose(session, action, result_id=answer)
        expected = "select_destruction_reaction" if mid == victim else "submit_melee_declaration"
        for _ in range(40):
            offer = begin(session)
            if offer.decision_type == expected:
                break
            submit_fixture_request(session, offer)
        else:
            pytest.fail("Missing retained reaction or melee declaration")
        session = resume(session)
        state = session.lifecycle.state
        assert state is not None
        assert set(retained_model_ids(state=state)) == (
            {victim} if mid == victim else {victim, bearer}
        )
        assert not events(session.lifecycle, "model_destroyed")
    assert offer.actor_id == "player-a"
    submit_fixture_request(session, offer)
    return resume(session), victim, bearer


def test_retained_claws_do_not_defer_critical_lash_damage() -> None:
    session, guard, bearer = _retained_pair()
    request = begin(session)
    assert request.decision_type == "select_attack_weapon_group"
    seq = payload_text(payload_object(request.payload)["sequence_id"])
    assert sorted(_pool(o) for o in request.options) == list(range(6))
    for option in request.options:
        group = payload_object(payload_object(option.payload)["gathered_group"])
        parts = group["contributions"]
        assert isinstance(parts, list)
        part = payload_object(parts[0])
        index = _pool(option)
        assert part["attacker_model_instance_id"] == (guard if index < 3 else bearer)
        if index in (0, 3):
            assert ":lashes-of-torment:" in payload_text(part["weapon_profile_id"])
        if index in (2, 5):
            assert ":slashing-claws:" in payload_text(part["weapon_profile_id"])
    order: list[int] = []
    for i in range(80):
        if any(
            payload_object(event.payload)["sequence_id"] == seq
            for event in events(session.lifecycle, "attack_sequence_completed")
        ):
            break
        request = begin(session)
        if request.decision_type == "select_attack_weapon_group":
            chosen = min(request.options, key=lambda opt: (2, 5, 0, 3, 1, 4).index(_pool(opt)))
            order.append(_pool(chosen))
            if len(order) == 2:
                session = resume(session)
                assert begin(session) == request
            option_id = chosen.option_id
        else:
            ids = [opt.option_id for opt in request.options]
            option_id = AUTO_WOUND_OPTION_ID if AUTO_WOUND_OPTION_ID in ids else ids[0]
        choose(session, option_id, result_id=f"resolve-{i}")
    else:
        pytest.fail("Retained attacks did not complete")
    assert order[:2] == [2, 5]
    steps = [
        payload_object(event.payload)
        for event in events(session.lifecycle, "attack_sequence_step")
        if payload_object(event.payload)["sequence_id"] == seq
    ]
    critical = {
        payload_text(step["attack_context_id"]): payload_int(step["pool_index"])
        for step in steps
        if step["step"] == "wound" and payload_object(step["payload"])["critical"]
    }
    assert list(critical.values()) == [2, 5, 0, 3, 3]
    eligible = {key for key, pool in critical.items() if pool in (2, 5)}
    assert not any(
        step["step"] == "save" and payload_text(step["attack_context_id"]) in eligible
        for step in steps
    )
    deferred = events(session.lifecycle, "devastating_wounds_deferred")
    applied = events(session.lifecycle, "devastating_wounds_mortal_wounds_applied")
    assert len(deferred) == len(applied) == 2
    for event in (*deferred, *applied):
        record = payload_object(event.payload)
        assert record["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert record["sequence_id"] == seq
    packets: set[str] = set()
    for step in steps:
        if step["step"] != "damage" or payload_text(step["attack_context_id"]) not in eligible:
            continue
        packets.add(payload_text(step["attack_context_id"]))
        packet = payload_object(payload_object(step["payload"])["deferred_mortal_wounds"])
        assert packet["source_model_instance_id"] == (guard if step["pool_index"] == 2 else bearer)
    assert packets == eligible
    assert {
        payload_text(payload_object(event.payload)["attack_context_id"]) for event in deferred
    } == eligible
    for event in applied:
        contexts = payload_object(event.payload)["attack_context_ids"]
        assert isinstance(contexts, list)
        (context,) = contexts
        eligible.remove(payload_text(context))
    assert not eligible
    restored = resume(session)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="retained-claws")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 40
    assert (
        replay.final_event_log_hash
        == payload_object(restored.to_persistence_payload())["event_log_hash"]
    )
    print(
        "exact",
        replay.reproduced_decision_count,
        replay.final_event_log_hash,
        flush=True,
    )
