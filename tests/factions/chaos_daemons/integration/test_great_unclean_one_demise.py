"""The real 6+ destruction reaction includes both armies and excludes distant models."""

from __future__ import annotations

from dataclasses import replace
from math import hypot

from tests.factions.chaos_daemons.december_formation import (
    FORMATION_DECISIONS,
    formation_scene,
    formation_session,
)
from tests.factions.chaos_daemons.december_game import december_config
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import choose
from tests.support.section12_fixtures import decline_moves, melee_payload
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm

_GUO = "army-alpha:guo"
_RULE = "faction-app:chaos-daemons:datasheet:great-unclean-one:deadly-demise"
_PROFILE = "000001130:great-unclean-one"


def _unit(key: str, profile: str, price: int) -> PlayerArmyListUnit:
    return PlayerArmyListUnit(
        declared_points=price,
        selection=UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=profile.split(":")[0],
            model_profile_selections=(ModelProfileSelection(profile, 1),),
        ),
    )


def _scene(label: str) -> LocalGameSession:
    positions = {
        "guo": (20, 57),
        "caster1": (29.185, 57),
        "caster2": (34.985, 57),
        "caster3": (32.085, 54.1),
        "bloodthirster": (14.90, 57),
        "axe2": (25.10, 57),
        "axe3": (20, 51.95),
        "belakor": (32.085, 57),
    }
    cfg = december_config()
    own, opp = cfg.army_muster_requests
    mash = player_army_list_from_json_bytes(mfm.roster_bytes("monster-mash"))
    ally = player_army_list_from_json_bytes(mfm.roster_bytes("cavalcade-shadow-bloodthirster"))
    assert mash.warlord_selection is not None
    army = replace(
        mash,
        army_list_id="guo-fight",
        provenance=replace(mash.provenance, source_format="test-variant-of-december-monster-mash"),
        detachment_selection=replace(own.detachment_selection, enhancement_ids=()),
        force_disposition_id=own.force_disposition_id,
        units=(
            _unit("guo", _PROFILE, 255),
            *(_unit(k, "000001462:changecaster", 60) for k in ("caster1", "caster2", "caster3")),
        ),
        declared_total_points=435,
        warlord_selection=replace(
            mash.warlord_selection,
            unit_selection_id="guo",
            model_profile_id=_PROFILE,
            source_id="player-army-list:guo-fight:warlord",
        ),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    printed = {u.selection.unit_selection_id: u for u in ally.units}
    enemies = (
        printed["belakor"],
        printed["bloodthirster"],
        _unit("axe2", "000002582:bloodthirster", 310),
        _unit("axe3", "000002582:bloodthirster", 325),
    )
    beta = replace(
        ally,
        army_list_id="legion-fight",
        provenance=replace(ally.provenance, source_format="test-variant-of-cavalcade"),
        detachment_selection=replace(opp.detachment_selection, enhancement_ids=()),
        units=enemies,
        declared_total_points=sum(u.declared_points for u in enemies),
        attachment_declarations=(),
        enhancement_assignments=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=cfg.army_catalog, army_list=roster, army_id=key, player_id=pl
        )
        for roster, key, pl in ((army, "army-alpha", "player-a"), (beta, "army-beta", "player-b"))
    )
    cfg = replace(
        cfg,
        army_muster_requests=requests,
        private_rng_seed=fixture_private_rng_seed(label),
    )
    assert cfg.mission_setup is not None
    assert len(cfg.mission_setup.terrain_features) == 30
    for row in (*army.units, *beta.units):
        x, y = positions[row.selection.unit_selection_id]
        profile = cfg.army_catalog.datasheet_by_id(row.selection.datasheet_id).model_profiles[0]
        base = profile.base_size
        # Use the bounding circle of each real base for a conservative clearance check.
        diameter = base.diameter_mm
        if diameter is None:
            assert base.kind.value == "oval"
            assert base.length_mm is not None
            assert base.width_mm is not None
            diameter = max(base.length_mm, base.width_mm)
        radius = diameter / 50.8
        assert radius < min(x, y, 44 - x, 60 - y)
        for f in cfg.mission_setup.terrain_features:
            dx = abs(x - f.footprint_center_x_inches) - f.footprint_width_inches / 2
            dy = abs(y - f.footprint_center_y_inches) - f.footprint_depth_inches / 2
            assert hypot(max(0, dx), max(0, dy)) > radius
    life, units = formation_scene(
        config=cfg,
        origins={k: Pose.at(*v) for k, v in positions.items()},
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert all(x.roster_legality_report.is_legal for x in state.army_definitions)
    geo = {
        k: placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=u.unit_instance_id
        )[0]
        for k, u in units.items()
    }
    assert all(geo[x].range_to(geo[y]) > 0 for x in geo for y in geo if x != y)
    assert 5.99 < geo["guo"].range_to(geo["caster1"]) <= 6
    assert {k for k, m in geo.items() if k != "guo" and geo["guo"].range_to(m) <= 6} == {
        "caster1",
        "bloodthirster",
        "axe2",
        "axe3",
    }
    return formation_session(life)


def _strike(s: LocalGameSession, key: str, victim: str, weapon: str) -> None:
    r = decline_moves(s)
    actor = "player-a" if key.startswith("army-alpha:") else "player-b"
    assert r.actor_id == actor
    assert r.decision_type == "select_fight_activation"
    (opt,) = (
        o.option_id
        for o in r.options
        if isinstance(o.payload, dict) and o.payload.get("unit_instance_id") == key
    )
    choose(s, opt, result_id="activate-" + key)
    req = decline_moves(s)
    assert req.actor_id == actor
    assert req.decision_type == "submit_melee_declaration"
    (row,) = (v for v in weapon_rows(req) if v["weapon_profile_id"] == weapon)
    engaged = row["engaged_target_unit_instance_ids"]
    assert isinstance(engaged, list)
    assert victim in engaged
    proposal = melee_payload(req, attack=False)
    assert isinstance(proposal, dict)
    declaration: dict[str, JsonValue] = {
        "attacker_model_instance_id": row["model_instance_id"],
        "wargear_id": row["wargear_id"],
        "weapon_profile_id": weapon,
        "weapon_instance_id": row["weapon_instance_id"],
        "selected_weapon_ability_ids": [],
        "target_allocations": [{"target_unit_instance_id": victim}],
    }
    proposal["declarations"] = [declaration]
    result = s.submit_parameterized_payload(
        request_id=req.request_id, result_id="attack-" + key, payload=proposal
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message


def _wounds(state: GameState) -> dict[str, int]:
    return {
        u.unit_instance_id: u.own_models[0].current_wounds
        for army in state.army_definitions
        for u in army.units
    }


def _obj(value: JsonValue) -> dict[str, JsonValue]:
    assert isinstance(value, dict)
    return value


def test_great_unclean_one_deadly_demise_hits_each_nearby_unit_once() -> None:
    _check_demise(
        label="daemons-e1-guo-collateral-4",
        third_attack=True,
        trigger_face=6,
        damage={
            "army-alpha:caster1": 1,
            "army-beta:axe2": 6,
            "army-beta:axe3": 1,
            "army-beta:bloodthirster": 3,
        },
    )


def test_great_unclean_one_deadly_demise_below_six() -> None:
    _check_demise(
        label="daemons-e1-guo-collateral-5",
        third_attack=False,
        trigger_face=2,
        damage={},
    )


def _check_demise(
    *, label: str, third_attack: bool, trigger_face: int, damage: dict[str, int]
) -> None:
    session = _scene(label)
    caster = "000001462:herald-combat-weapon:1"
    axe = "000002582:great-axe-of-khorne:strike"
    _strike(session, "army-alpha:caster1", "army-beta:belakor", caster)
    _strike(session, "army-beta:bloodthirster", _GUO, axe)
    _strike(session, "army-alpha:caster2", "army-beta:belakor", caster)
    state = session.lifecycle.state
    assert state is not None
    finisher = "army-beta:axe2"
    if third_attack:
        assert 0 < _wounds(state)[_GUO] < 20
        _strike(session, finisher, _GUO, axe)
        assert decline_moves(session).decision_type == "select_fight_activation"
        _strike(session, "army-alpha:caster3", "army-beta:belakor", caster)
        finisher = "army-beta:axe3"
    before = _wounds(state)
    assert 0 < before[_GUO] < 20
    assert not any(
        e.event_type == "destruction_reaction_resolved"
        for e in session.lifecycle.decision_controller.event_log.records
    )
    _strike(session, finisher, _GUO, axe)
    assert decline_moves(session).decision_type == "select_fight_activation"
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    after = _wounds(state)
    assert after[_GUO] == 0
    events = restored.lifecycle.decision_controller.event_log.records
    (trigger,) = (e for e in events if e.event_type == "destruction_reaction_resolved")
    source = _obj(trigger.payload)
    assert source["target_unit_instance_id"] == _GUO
    assert source["resolution_kind"] == "mandatory"
    triggered = trigger_face == 6
    assert source["execution_status"] == ("resolved" if triggered else "resolved_no_effect")
    assert _obj(source["selected_source"])["source_rule_id"] == _RULE
    model = source["model_instance_id"]
    assert isinstance(model, str)
    assert model in state.battlefield_state.removed_model_ids
    assert not placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=_GUO)
    (death,) = (e for e in events if e.event_type == "model_destroyed")
    assert _obj(_obj(death.payload)["destroyed_model_placement"])["model_instance_id"] == model
    demise = _obj(source["deadly_demise"])
    assert demise["triggered"] is triggered
    assert demise["descriptor"] == {
        "trigger_roll_threshold": 6,
        "range_inches": 6.0,
        "mortal_wounds": {"kind": "d6"},
    }
    die = _obj(_obj(demise["trigger_roll"])["original_result"])
    assert die["values"] == [trigger_face]
    assert die["source"] == "rng"
    assert _obj(die["spec"])["actor_id"] == "player-a"
    (rolled,) = (e for e in events if e.event_type == "dice_rolled" and e.payload == die)
    assert events.index(rolled) < events.index(trigger) < events.index(death)
    assert demise["affected_target_unit_ids"] == sorted(damage)
    applied = [
        _obj(e.payload) for e in events if e.event_type == "deadly_demise_mortal_wounds_applied"
    ]
    assert [row["target_unit_instance_id"] for row in applied] == sorted(damage)
    distinct: set[str] = set()
    for row in applied:
        target = row["target_unit_instance_id"]
        assert isinstance(target, str)
        assert row["source_rule_id"] == _RULE
        roll = _obj(_obj(row["mortal_wound_roll"])["original_result"])
        assert roll["source"] == "rng"
        assert roll["values"] == [damage[target]]
        assert row["mortal_wounds"] == damage[target] == before[target] - after[target]
        assert any(e.event_type == "dice_rolled" and e.payload == roll for e in events)
        rid = roll["roll_id"]
        assert isinstance(rid, str)
        distinct.add(rid)
    assert len(distinct) == (4 if triggered else 0)
    assert all(after[u] == before[u] for u in before if u not in damage and u != _GUO)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=label)).run()
    assert replay.reproduced_exactly
    assert (
        replay.reproduced_decision_count == restored.decision_record_count() - FORMATION_DECISIONS
    )
