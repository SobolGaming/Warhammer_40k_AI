"""A physically engaged leader can bring its entire formation into the first band."""

from copy import deepcopy
from itertools import combinations
from math import isclose

import pytest

from tests.epic_challenge_helpers import submit_all_melee
from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.support.faction_batch01 import events
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import choose
from tests.support.section12_fixtures import begin, decline_moves, select_fight
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.fights_first import FightsFirstRegistry
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.melee_weapon_commitment import budgets_from_commitment
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.physical_engagement import geometry_models_are_physically_engaged
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit,
)
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(
    ("harp", "attached"),
    [(False, True), (False, False), (True, True)],
    ids=["epitome", "detached", "enrapturess"],
)
def test_only_the_engaged_formation_fights_first(harp: bool, attached: bool) -> None:
    if harp:
        config = enrapturess_config(attached=attached, seed="01")
        leader, guard, length = "harp", "claws", 60
    else:
        config = epitome_daemonettes_config(attached=attached)
        leader, guard, length = "epitome", "daemonettes", 75
    life, units = formation_model_scene(
        config=config,
        poses={
            leader: (Pose.at(27.8, 55),),
            guard: tuple(Pose.at(30 + i * 1.3, y) for y in (55, 56.3) for i in range(5)),
            "belakor": (Pose.at(27.8 - (length + 100) / (2 * 25.4) - 0.5, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    figures = {
        m.model_id: m
        for u in units.values()
        for m in placed_alive_geometry_models_for_component_unit(
            state=state, component_unit_instance_id=u.unit_instance_id
        )
    }
    assert len(figures) == 12
    assert not any(a.base_overlaps(b) for a, b in combinations(figures.values(), 2))
    enemy = units["belakor"]
    opposite = figures[enemy.own_model_ids()[0]]
    bearer = figures[units[leader].own_model_ids()[0]]
    assert isclose(bearer.base_distance_to(opposite), 0.5, rel_tol=0, abs_tol=1e-10)
    assert geometry_models_are_physically_engaged(
        first_models=(bearer,),
        second_models=(opposite,),
        ruleset_descriptor=config.ruleset_descriptor,
    )
    assert not geometry_models_are_physically_engaged(
        first_models=tuple(figures[m] for m in units[guard].own_model_ids()),
        second_models=(opposite,),
        ruleset_descriptor=config.ruleset_descriptor,
    )
    group = (
        "attached-unit:" + units[guard].unit_instance_id
        if attached
        else units[leader].unit_instance_id
    )
    registry = FightsFirstRegistry.from_state(state)
    assert registry.has_unit(group)
    assert not registry.has_unit(enemy.unit_instance_id)
    bearer_sheet = "infernal-enrapturess" if harp else "contorted-epitome"
    sources = [v.source_rule_id for v in registry.sources if v.unit_instance_id == group]
    expected = [f"40k-app:v1008:chaos-daemons:{bearer_sheet}:fights-first"]
    if attached:
        expected.append(
            "data-package:core-v2:december-daemons-muster-audit:2026-12:"
            "Datasheets_abilities:000001142:2"
        )
    assert sorted(sources) == sorted(expected)

    session = formation_session(life)
    offer = decline_moves(session)
    shock = events(session, "battle_shock_test_resolved")
    assert len(shock) == int(attached)
    if attached:
        assert shock[0]["target_unit_instance_id"] == enemy.unit_instance_id
        assert "000001142:horrifying-beauty" in str(shock[0]["batch_id"])
    assert offer.decision_type == "select_fight_activation"
    assert offer.actor_id == "player-a"
    assert payload_object(offer.payload)["ordering_band"] == "fights_first"
    assert [o.option_id for o in offer.options] == ["fight:normal:" + group]
    saved = life.to_payload()
    restored = resume(session)
    step = select_fight(restored, group)
    if not harp:
        for index, profile in enumerate(
            ("000001647:ravaging-claws:1", "000001647:coiled-tentacles:1")
        ):
            assert step.decision_type == "select_melee_weapon"
            (copy,) = step.options
            weapon = payload_object(copy.payload)
            assert weapon["model_instance_id"] == bearer.model_id
            assert weapon["weapon_profile_id"] == profile
            step = choose(restored, copy.option_id, result_id=f"weapon-{index}")
    assert step.decision_type == "submit_melee_declaration"
    if attached and not harp:
        (record,) = events(restored, "melee_weapons_committed")
        budgets = budgets_from_commitment(record)
        assert len(budgets) == 2
        weapons = weapon_rows(step)
        assert len(weapons) == 2
        assert {payload_text(row["weapon_instance_id"]) for row in weapons} == budgets.keys()
        for row in weapons:
            budget = budgets[payload_text(row["weapon_instance_id"])]
            assert budget.model_instance_id == row["model_instance_id"] == bearer.model_id
            assert budget.weapon_profile_id == row["weapon_profile_id"]
            extra = budget.weapon_profile_id == "000001647:coiled-tentacles:1"
            assert row["is_extra_attacks"] is extra
            if extra:
                die = budget.source_attack_profile.dice_expression
                assert die is not None
                assert (die.quantity, die.sides, die.modifier) == (1, 6, 0)
                assert budget.roll is not None
                assert 1 <= budget.base_attacks <= 6
            else:
                assert budget.roll is None
                assert budget.base_attacks == 8
        restored = resume(restored)
        submit_all_melee(restored, step)
        assert events(restored, "melee_weapons_committed") == [record]
        (accepted,) = events(restored, "melee_declaration_accepted")
        assert accepted["request_id"] == step.request_id
        declared = payload_object(accepted["proposal"])["declarations"]
        assert isinstance(declared, list)
        assert len(declared) == 2
        assert {
            payload_text(payload_object(d)["weapon_instance_id"]) for d in declared
        } == budgets.keys()
        for d in declared:
            assert payload_object(d)["target_allocations"] == [
                {"target_unit_instance_id": enemy.unit_instance_id}
            ]
        pending = begin(restored)
        assert pending.decision_type == "select_attack_weapon_group"
        assert pending.actor_id == offer.actor_id
        assert len(pending.options) == 2
        restored = resume(restored)
        boundary = restored.lifecycle.to_payload()
        for mutation in ("omit", "actor", "wrong-target", "order", "record"):
            changed = deepcopy(boundary)
            (offered,) = changed["decisions"]["queue"]["pending_requests"]
            (witness,) = [
                e
                for e in changed["decisions"]["event_log"]
                if e["event_type"] == "decision_requested" and e["payload"] == offered
            ]
            payload = payload_object(offered["payload"])
            group_ids = payload["group_ids"]
            assert isinstance(group_ids, list)
            if mutation == "omit":
                offered["options"].pop()
                group_ids.pop()
            elif mutation == "actor":
                offered["actor_id"] = "player-b"
                payload["attacker_player_id"] = "player-b"
            elif mutation == "wrong-target":
                payload["target_unit_instance_id"] = group
            elif mutation == "order":
                group_ids.reverse()
            witness["payload"] = validate_json_value(offered)
            if mutation == "record":
                witness["payload"] = validate_json_value({**offered, "actor_id": "player-b"})
            with pytest.raises(GameLifecycleError, match="Pending attack weapon group"):
                GameLifecycle.from_payload(changed)
            assert restored.lifecycle.to_payload() == boundary

        choose(restored, pending.options[0].option_id, result_id="group-0")
        assert len(events(restored, "attack_sequence_completed")) == 1
        steps = events(restored, "attack_sequence_step")
        hits = [payload_object(s["payload"]) for s in steps if s["step"] == "hit"]
        for committed in budgets.values():
            assert (
                sum(row["weapon_profile_id"] == committed.weapon_profile_id for row in hits)
                == committed.base_attacks
            )
        (critical,) = [s for s in steps if s["step"] == "critical_wound"]
        critical_id = critical["attack_context_id"]
        (wound,) = [
            s for s in steps if s["step"] == "wound" and s["attack_context_id"] == critical_id
        ]
        claws = "000001647:ravaging-claws:1"
        assert payload_object(wound["payload"])["weapon_profile_id"] == claws
        assert payload_object(wound["payload"])["unmodified_roll"] == 6
        assert not any(s["step"] == "save" and s["attack_context_id"] == critical_id for s in steps)
        (damage,) = [
            payload_object(s["payload"])
            for s in steps
            if s["step"] == "damage" and s["attack_context_id"] == critical_id
        ]
        assert damage["saving_throw"] is None
        origin = payload_object(damage["deferred_mortal_wounds"])
        assert origin["source_model_instance_id"] == bearer.model_id
        assert payload_object(origin["source_weapon_profile"])["profile_id"] == claws
        (packet,) = events(restored, "devastating_wounds_mortal_wounds_applied")
        assert packet["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert packet["sequence_id"] == accepted["attack_sequence_id"]
        assert packet["attacking_unit_instance_id"] == group
        assert packet["target_unit_instance_id"] == enemy.unit_instance_id
        assert packet["attack_context_ids"] == [critical_id]
        assert packet["mortal_wounds"] == 1
        (loss,) = events(restored, "mortal_wound_model_allocated")
        assert loss["selected_model_id"] == opposite.model_id
    assert_replay(restored)

    altered = deepcopy(saved)
    decisions = altered["decisions"]
    (request,) = decisions["queue"]["pending_requests"]
    (issued,) = [
        e
        for e in decisions["event_log"]
        if e["event_type"] == "decision_requested" and e["payload"] == request
    ]
    (trigger,) = [
        e
        for e in decisions["event_log"]
        if e["event_type"] == "fight_activation_selection_requested"
        and payload_object(e["payload"])["request_id"] == request["request_id"]
    ]
    if attached and not harp:
        marker = payload_object(trigger["payload"])
        assert marker["eligible_unit_ids"] == [group]
        marker["eligible_unit_ids"] = [units[leader].unit_instance_id]
        with pytest.raises(
            GameLifecycleError, match="Pending Fight activation differs from its issue history"
        ):
            GameLifecycle.from_payload(altered)
        marker["eligible_unit_ids"] = [group]
    detail = payload_object(request["payload"])
    contexts = detail["eligible_contexts"]
    assert isinstance(contexts, list)
    (context,) = contexts
    (option,) = request["options"]
    for row in (
        detail,
        payload_object(context),
        payload_object(option["payload"]),
        payload_object(trigger["payload"]),
    ):
        assert row["ordering_band"] == "fights_first"
        row["ordering_band"] = "remaining_combats"
    issued["payload"] = validate_json_value(request)
    with pytest.raises(GameLifecycleError, match="Pending Fight activation"):
        GameLifecycle.from_payload(altered)
    assert life.to_payload() == saved
