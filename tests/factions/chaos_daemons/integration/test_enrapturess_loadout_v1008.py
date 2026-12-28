"""December v1008 stock Infernal Enrapturess weapons and printed AP across detachments."""

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import (
    PROFILE,
    assert_replay,
    death_hex_config,
    enrapturess_config,
    resume,
)
from tests.factions.chaos_daemons.movement import move_formation
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import melee_payload, move_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.attributes import CharacteristicValueKind
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike, unit_has_fights_first
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose

LYRE = "000001589:heartstring-lyre"
CLAWS = "000001589:ravaging-claws"
TARGET = "army-beta:belakor"
HARP = "army-alpha:harp"


def _session(
    seed: str, enemy_x: float, *, phase: BattlePhase = BattlePhase.SHOOTING
) -> LocalGameSession:
    life, units = formation_model_scene(
        config=enrapturess_config(attached=False, solo=True, seed=seed),
        poses={"harp": (Pose.at(25, 55),), "belakor": (Pose.at(enemy_x, 55),)},
        battle_phase=phase,
        turn_player_id="player-b" if phase is BattlePhase.FIGHT else "player-a",
    )
    harp = units["harp"]
    (model,) = harp.own_models
    assert model.model_profile_id == PROFILE
    assert set(model.wargear_ids) == {LYRE, CLAWS}
    assert model.current_wounds == 3
    assert unit_has_deep_strike(harp)
    assert unit_has_fights_first(harp)
    assert not unit_has_fights_first(units["belakor"])
    assert units["belakor"].own_models[0].current_wounds == 20
    return formation_session(life)


def _steps(s: LocalGameSession, step: str) -> list[dict[str, JsonValue]]:
    return [
        payload_object(data["payload"])
        for e in events(s.lifecycle, "attack_sequence_step")
        if (data := payload_object(e.payload))["step"] == step
    ]


def _check_damage(s: LocalGameSession, damage: int) -> None:
    state = s.lifecycle.state
    assert state
    (target,) = (
        u for army in state.army_definitions for u in army.units if u.unit_instance_id == TARGET
    )
    assert target.own_models[0].current_wounds == 20 - damage
    assert_replay(s)


@pytest.mark.parametrize("blast", [False, True], ids=["cacophonous-melody", "euphonic-blast"])
def test_heartstring_lyre(blast: bool) -> None:
    # The 22-inch centre separation leaves over 18 inches between these two bases.
    s = _session("09" if blast else "05", 47 if blast else 41.5)
    assert begin(s).decision_type == "select_shooting_unit"
    choose(s, HARP, result_id="w0")
    declaration = choose(s, "normal", result_id="w1")
    assert declaration.decision_type == "submit_shooting_declaration"
    rows = weapon_rows(declaration)
    melody, single = sorted(rows, key=lambda row: str(row["weapon_profile_id"]))
    assert [r["weapon_profile_id"] for r in (melody, single)] == [LYRE + ":1", LYRE + ":2"]
    assert melody["weapon_instance_id"] == single["weapon_instance_id"]
    # At close range the same weapon cannot fire twice. At long range only the blast reaches.
    invalid = [melody] if blast else [melody, single]
    before = s.lifecycle.to_payload()
    bad = submit(s, invalid, [TARGET] * len(invalid), "normal", result_id="reject")
    assert bad.status_kind is LifecycleStatusKind.INVALID
    assert s.lifecycle.to_payload() == before
    s = resume(s)
    chosen = single if blast else melody
    result = submit(s, [chosen], [TARGET], "normal")
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    (pool,) = accepted_pools(s)
    assert pool["weapon_instance_id"] == chosen["weapon_instance_id"]
    assert pool["target_unit_instance_id"] == TARGET
    assert pool["weapon_profile_id"] == chosen["weapon_profile_id"]
    profile = payload_object(pool["weapon_profile"])
    assert profile["keywords"] == ["Assault"]
    assert payload_object(profile["range_profile"])["distance_inches"] == (24 if blast else 18)
    assert payload_object(profile["skill"])["final"] == 3
    assert payload_object(profile["armor_penetration"])["final"] == (-3 if blast else 0)
    assert len(_steps(s, "hit")) == pool["attacks"] == (1 if blast else 6)
    wounds = _steps(s, "wound")
    assert len(wounds) == (1 if blast else 4)
    assert all(w["strength"] == (12 if blast else 6) for w in wounds)
    assert all(w["target_number"] == (3 if blast else 5) for w in wounds)
    saves = _steps(s, "save")
    assert len(saves) == (1 if blast else 2)
    assert all(v["successful"] is False for v in saves)
    if blast:
        assert saves[0]["unmodified_roll"] == 2
    else:
        assert [v["unmodified_roll"] for v in saves].count(1) == 1
        assert [v["unmodified_roll"] for v in saves].count(2) == 1
    if blast:
        die = payload_object(events(s.lifecycle, "dice_rolled")[-1].payload)
        assert payload_object(die["spec"])["expression"] == {
            "quantity": 1,
            "sides": 6,
            "modifier": 1,
        }
        assert die["values"] == [3]
        assert die["total"] == 4
    else:
        assert payload_object(profile["damage_profile"])["fixed_damage"] == 1
    _check_damage(s, 4 if blast else 2)


def test_ravaging_claws_fight_first_and_bypass_saves_on_critical_wounds() -> None:
    s = _session("02", 29.1, phase=BattlePhase.FIGHT)
    # Neither unit charged. The defender with Fights First activates before Be'lakor.
    for i in range(2):
        r = begin(s)
        assert r.decision_type == "submit_movement_proposal"
        result = s.submit_parameterized_payload(
            request_id=r.request_id, result_id=f"w{i}", payload=move_payload(r)
        )
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    activation = begin(s)
    assert activation.decision_type == "select_fight_activation"
    assert activation.actor_id == "player-a"
    assert payload_object(activation.payload)["ordering_band"] == "fights_first"
    declaration = choose(s, "fight:normal:" + HARP, result_id="w2")
    assert declaration.decision_type == "submit_melee_declaration"
    (row,) = weapon_rows(declaration)
    assert row["weapon_profile_id"] == CLAWS + ":1"
    profile = payload_object(row["weapon_profile"])
    assert profile["keywords"] == ["Devastating Wounds"]
    assert payload_object(profile["armor_penetration"])["final"] == -1
    assert payload_object(profile["damage_profile"])["fixed_damage"] == 1
    s = resume(s)
    result = s.submit_parameterized_payload(
        request_id=declaration.request_id, result_id="w3", payload=melee_payload(declaration)
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    hits = _steps(s, "hit")
    assert len(hits) == 5
    assert all(h["target_number"] == 2 for h in hits)
    wounds = _steps(s, "wound")
    assert [w["unmodified_roll"] for w in wounds] == [5, 3, 6, 6, 4]
    assert all(w["strength"] == 4 and w["target_number"] == 6 for w in wounds)
    assert not _steps(s, "save")
    first, second = _steps(s, "damage")
    for damage in (first, second):
        assert damage["saving_throw"] is None
        source = payload_object(damage["deferred_mortal_wounds"])
        assert source["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert source["source_model_instance_id"] == row["model_instance_id"]
        assert payload_object(source["source_weapon_profile"])["profile_id"] == CLAWS + ":1"
    assert len(events(s.lifecycle, "mortal_wound_model_allocated")) == 2
    _check_damage(s, 2)


@pytest.mark.parametrize("profile_id", [LYRE + ":1", LYRE + ":2"])
def test_both_lyre_profiles_allow_assault_after_advancing(profile_id: str) -> None:
    s = _session("05", 41.5, phase=BattlePhase.MOVEMENT)
    assert begin(s).decision_type == "select_movement_unit"
    choose(s, HARP, result_id="move-harp")
    move = choose(s, "advance", result_id="advance-harp")
    assert move.decision_type == "submit_movement_proposal"
    moved = move_formation(s, move, 1)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    assert len(events(s.lifecycle, "advance_roll_resolved")) == 1
    assert begin(s).decision_type == "select_shooting_unit"
    kind = choose(s, HARP, result_id="advanced-shooter")
    assert [o.option_id for o in kind.options] == ["assault"]
    declaration = choose(s, "assault", result_id="use-assault")
    (selected,) = (
        row for row in weapon_rows(declaration) if row["weapon_profile_id"] == profile_id
    )
    s = resume(s)
    fired = submit(s, [selected], [TARGET], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    (pool,) = accepted_pools(s)
    assert pool["shooting_type"] == "assault"
    assert pool["weapon_profile_id"] == profile_id
    assert len(_steps(s, "hit")) == (6 if profile_id == LYRE + ":1" else 1)
    assert_replay(s)


def test_draught_of_terror_preserves_the_printed_dash_on_an_attached_lyre() -> None:
    group = "attached-unit:army-alpha:claws"
    life, _ = formation_model_scene(
        config=enrapturess_config(attached=True, seed="01"),
        poses={
            "harp": (Pose.at(25, 55),),
            "claws": tuple(
                Pose.at(x, y) for y in (55, 56.06) for x in (27, 28.1, 29.2, 30.3, 31.4)
            ),
            "belakor": (Pose.at(39, 55),),
        },
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="fixture:initial",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
        cap_exempt=True,
    )
    session = formation_session(life)
    assert begin(session).decision_type == "use_stratagem"
    shooter = choose(session, "use-stratagem:000008437004:target:" + group, result_id="draught")
    assert shooter.decision_type == "select_shooting_unit"
    assert state.command_point_total("player-a") == 0
    assert len(events(life, "rule_execution_effect_applied")) == 2
    kind = choose(session, group, result_id="attached")
    assert [option.option_id for option in kind.options] == ["normal"]
    declaration = choose(session, "normal", result_id="normal")
    assert declaration.decision_type == "submit_shooting_declaration"
    melody, blast = sorted(weapon_rows(declaration), key=lambda r: str(r["weapon_profile_id"]))
    assert [r["weapon_profile_id"] for r in (melody, blast)] == [LYRE + ":1", LYRE + ":2"]
    for row, kind_expected in (
        (melody, CharacteristicValueKind.SOURCE_DASH),
        (blast, CharacteristicValueKind.NUMERIC),
    ):
        live = resume(session)
        fired = submit(live, [row], [TARGET], "normal")
        assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
        (pool,) = accepted_pools(live)
        ap = payload_object(payload_object(pool["weapon_profile"])["armor_penetration"])
        assert ap["value_kind"] == kind_expected.value
        if kind_expected is CharacteristicValueKind.SOURCE_DASH:
            assert ap["applied_modifier_ids"] == []
            assert "modifier_trace" not in ap
        else:
            assert (ap["raw"], ap["final"]) == (-3, -4)
        assert_replay(live)


@pytest.mark.parametrize(("psyker_y", "d6"), [(55, 5), (58, 6)], ids=["blocked", "clear"])
def test_death_hex_preserves_dash_and_improves_only_numeric_lyre_ap(psyker_y: int, d6: int) -> None:
    slug = "sorcerer-in-terminator-armour"
    life, units = formation_model_scene(
        config=death_hex_config(),
        poses={
            "caster": (Pose.at(30, 55),),
            "harp": (Pose.at(18, 55),),
            slug: (Pose.at(25, psyker_y),),
            "belakor": (Pose.at(39, 55),),
        },
        deep_strike_units=1,
        battle_phase=BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert life.state is not None
    scenario = battlefield_scenario_for_state(state=life.state)
    board = scenario.battlefield_state
    descriptor = life.state.ruleset_descriptor_for_runtime_policy()
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=descriptor,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Death Hex",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=descriptor)
    session = session_from_casualty_checkpoint(life)

    def resolve_grants(request: DecisionRequest) -> DecisionRequest:
        for _ in range(3):
            if request.decision_type != "select_core_ability_instance":
                return request
            assert request.actor_id == "player-b"
            assert {o.label for o in request.options} == {"Deep Strike", "core-deep-strike"}
            request = choose(
                session,
                min(o.option_id for o in request.options),
                result_id=f"allied-{session.decision_record_count()}",
            )
        raise AssertionError("Repeated Deep Strike prompt")

    target = units["caster"].unit_instance_id
    (source,) = units[slug].own_model_ids()
    initial = resolve_grants(begin(session))
    assert initial.decision_type == "select_faction_rule_shooting_phase_start_option"
    shooter = resolve_grants(choose(session, f"hex:{source}:{target}", result_id="death-hex"))
    assert shooter.decision_type == "select_shooting_unit"
    (effect,) = events(life, "shadow_legion_death_hex_resolved")
    data = payload_object(effect.payload)
    assert data["target_unit_instance_id"] == target
    assert data["source_rule_id"] == "40k-app:v1008:chaos-space-marines:" + slug + ":death-hex"
    assert data["d6"] == d6
    kind = resolve_grants(choose(session, units["harp"].unit_instance_id, result_id="lyre"))
    assert [o.option_id for o in kind.options] == ["normal"]
    declaration = resolve_grants(choose(session, "normal", result_id="normal"))
    if psyker_y == 55:
        # The Sorcerer stands between the lyre and its only possible target.
        assert declaration.decision_type == "select_shooting_unit"
        assert len(events(life, "shooting_without_attacks_completed")) == 1
        assert not events(life, "attack_sequence_step")
        assert_replay(session)
        return
    assert declaration.decision_type == "submit_shooting_declaration"
    melody, blast = sorted(weapon_rows(declaration), key=lambda r: str(r["weapon_profile_id"]))
    assert [r["weapon_profile_id"] for r in (melody, blast)] == [LYRE + ":1", LYRE + ":2"]
    for row in (melody, blast):
        branch = resume(session)
        fired = submit(branch, [row], [target], "normal")
        assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
        (pool,) = accepted_pools(branch)
        profile = payload_object(pool["weapon_profile"])
        ap = payload_object(profile["armor_penetration"])
        sources = profile["source_ids"]
        assert isinstance(sources, list)
        if row is melody:
            assert ap["value_kind"] == CharacteristicValueKind.SOURCE_DASH.value
            assert ap["applied_modifier_ids"] == []
            assert data["source_rule_id"] not in sources
        else:
            assert (ap["raw"], ap["final"]) == (-3, -4)
            assert sources.count(data["source_rule_id"]) == 1
        assert_replay(branch)
