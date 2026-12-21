"""40k.app v1008, Infernal Enrapturess p. 92. No rule, roll or casualty is staged."""

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    enrapturess_config,
    psychic_melee_config,
    resume,
)
from tests.factions.chaos_daemons.movement import move_formation
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import declare, decline_moves, select_fight
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.rules_unit_geometry import (
    placed_alive_geometry_models_for_component_unit as placed,
)
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose

SOURCE = "40k-app:v1008:chaos-daemons:infernal-enrapturess:000001589:discordant-disruption"
SHOOTER = "army-beta:belakor"
HARP = "army-alpha:harp"
WITCHFIRE = "000001148:betraying-shades:"
# The oval's long axis is parallel to the line of centres. Both radii in mm.
BOUNDARY = 25 + 12 + (30 + 50) / 25.4


def _distance(s: LocalGameSession) -> float:
    state = s.lifecycle.state
    assert state
    (source,) = placed(state=state, component_unit_instance_id=HARP)
    (psyker,) = placed(state=state, component_unit_instance_id=SHOOTER)
    return DistanceMeasurementContext.from_models(source, psyker).closest_distance_inches()


@pytest.mark.parametrize(
    ("x", "mode", "grant"),
    [
        (41.5, "far", False),
        (39.5, "close", True),
        (BOUNDARY, "edge", True),
        (39.5, "leave", False),
        (39.5, "focused", False),
        (39.5, "targetless", True),
        (41.5, "bodyguard", False),
    ],
    ids=[
        "outside",
        "inside",
        "exactly-12",
        "move-away",
        "already-hazardous",
        "weapon-only",
        "only-guard-near",
    ],
)
def test_disruption(x: float, mode: str, grant: bool) -> None:
    attached = mode == "bodyguard"
    life, units = formation_model_scene(
        config=enrapturess_config(attached=attached, seed="01"),
        poses={
            "harp": (Pose.at(25, 55),),
            "belakor": (Pose.at(x, 55),),
            "claws": tuple(Pose.at(27 + i * 1.1, y) for y in (55, 56.06) for i in range(5)),
        },
        battle_phase=BattlePhase.MOVEMENT if mode == "leave" else BattlePhase.SHOOTING,
        turn_player_id="player-b",
    )
    assert "PSYKER" in units["belakor"].keywords
    (bearer,) = units["harp"].own_model_ids()
    s = formation_session(life)
    if mode == "leave":
        assert _distance(s) < 12
        assert begin(s).decision_type == "select_movement_unit"
        choose(s, SHOOTER, result_id="move")
        move = choose(s, "normal_move", result_id="leave")
        result = move_formation(s, move, 2)
        assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    if mode == "edge":
        assert abs(_distance(s) - 12) < 1e-10
    else:
        assert (_distance(s) < 12) == (mode in {"close", "focused", "targetless"})
    if attached:
        state = s.lifecycle.state
        assert state
        (psyker,) = placed(state=state, component_unit_instance_id=SHOOTER)
        guard = placed(state=state, component_unit_instance_id="army-alpha:claws")
        assert any(m.range_to(psyker) < 12 for m in guard)
    assert begin(s).decision_type == "select_shooting_unit"
    r = choose(s, SHOOTER, result_id="shooter")
    if r.decision_type == "select_shooting_unit_grant":
        choose(s, "decline_shooting_unit_grant", result_id="no-grant")
    decl = choose(s, "normal", result_id="normal")
    focused = mode == "focused"
    profile_id = WITCHFIRE + ("focused-witchfire" if focused else "witchfire")
    (weapon,) = [w for w in weapon_rows(decl) if w["weapon_profile_id"] == profile_id]
    s = resume(s)
    # The grant is on the equipped weapon even when no attack target is named.
    target = "attached-unit:army-alpha:claws" if attached else "army-alpha:claws"
    status = submit(s, [weapon], [None if mode == "targetless" else target], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    profile = payload_object(weapon["weapon_profile"])
    if mode == "targetless":
        assert not accepted_pools(s)
    else:
        (pool,) = accepted_pools(s)
        assert pool["weapon_profile"] == profile
    keywords = profile["keywords"]
    assert isinstance(keywords, list)
    assert "Psychic" in keywords
    assert keywords.count("Hazardous") == int(grant or focused)
    sources = profile.get("ability_sources", [])
    assert isinstance(sources, list)
    assert [
        a["source_instance_id"]
        for row in sources
        if (a := payload_object(row))["source_id"] == SOURCE
    ] == ([bearer] if grant else [])
    for n in range(16):
        req = begin(s)
        if req.decision_type not in {"select_damage_allocation_model", "select_mortal_wound_model"}:
            break
        if n == 0:
            s = resume(s)
        choose(s, req.options[0].option_id, result_id=f"allocate-{n}")
    assert begin(s).decision_type == "select_charging_unit", begin(s).decision_type
    state = s.lifecycle.state
    assert state
    assert state.battlefield_state
    assert bearer not in state.battlefield_state.removed_model_ids
    tests = events(s.lifecycle, "hazardous_test_resolved")
    assert len(tests) == int(grant or focused)
    if tests:
        hazard = payload_object(tests[0].payload)
        assert hazard["attacking_unit_instance_id"] == SHOOTER
        assert hazard["hazardous_weapon_instance_ids"] == [weapon["weapon_instance_id"]]
        assert hazard["hazardous_weapon_profile_ids"] == [profile_id]
        roll = payload_object(hazard["roll_state"])
        values = roll["current_values"]
        assert isinstance(values, list)
        (die,) = values
        assert isinstance(die, int)
        assert die == {"edge": 2, "focused": 2, "close": 5, "targetless": 3}[mode]
        assert hazard["successful"] is (die > 2)
        assert hazard["mortal_wounds"] == (3 if die <= 2 else 0)
        (shooter,) = (
            u
            for army in state.army_definitions
            for u in army.units
            if u.unit_instance_id == SHOOTER
        )
        assert shooter.own_models[0].current_wounds == (17 if die <= 2 else 20)
    assert_replay(s)


@pytest.mark.parametrize("mode", ["enemy", "friendly", "non-psychic"])
def test_melee_weapon(mode: str) -> None:
    # Changecaster (A) and Be'lakor (B) are both Psykers. Only the Herald's
    # combat weapon is Psychic. The harp is within 12 inches of both models.
    psychic = mode != "non-psychic"
    player = "player-a" if psychic else "player-b"
    life, units = formation_model_scene(
        config=psychic_melee_config(friendly=mode != "enemy"),
        poses={
            "harp": (Pose.at(18, 55),),
            "caster": (Pose.at(25, 55),),
            "belakor": (Pose.at(28.3, 55),),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id=player,
    )
    s = formation_session(life)
    activation = decline_moves(s)
    assert activation.decision_type == "select_fight_activation"
    assert activation.actor_id == player
    attacker = units["caster" if psychic else "belakor"]
    assert "PSYKER" in attacker.keywords
    declaration = select_fight(s, attacker.unit_instance_id)
    if declaration.decision_type == "select_fight_unit_grant":
        declaration = choose(s, "decline_fight_unit_grant", result_id="no-grant")
    assert declaration.decision_type == "submit_melee_declaration", declaration.decision_type
    weapon = next(
        row for row in weapon_rows(declaration) if row["engaged_target_unit_instance_ids"]
    )
    if psychic:
        assert weapon["weapon_profile_id"] == "000001462:herald-combat-weapon:1"
    else:
        assert str(weapon["weapon_profile_id"]).startswith("000001148:the-blade-of-shadows:")
    keywords = payload_object(weapon["weapon_profile"])["keywords"]
    assert isinstance(keywords, list)
    assert ("Psychic" in keywords) == psychic
    s = resume(s)
    result = declare(s)
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    assert events(s.lifecycle, "attack_sequence_completed"), begin(s).decision_type
    tests = events(s.lifecycle, "hazardous_test_resolved")
    assert len(tests) == int(mode == "enemy")
    if tests:
        hazard = payload_object(tests[0].payload)
        assert hazard["source_phase"] == "fight"
        assert hazard["attacking_unit_instance_id"] == attacker.unit_instance_id
        assert hazard["hazardous_weapon_instance_ids"] == [weapon["weapon_instance_id"]]
        assert hazard["hazardous_weapon_profile_ids"] == [weapon["weapon_profile_id"]]
    assert_replay(s)
