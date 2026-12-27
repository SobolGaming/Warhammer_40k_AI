"""December Tormentbringer using the solo profile and provisional geometry."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
from tests.factions.chaos_daemons.hellflayers import leave_one_wound
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section11_fixtures import choose
from tests.support.section12_fixtures import declare, decline_moves, select_fight
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)

ROOT = Path("data/source_audits/tormentbringer_2026_12")
SHEET = "40k-app:v1008:chaos-daemons:tormentbringer"
AURA = SHEET + ":000004100:tormentbringer"


def _config(seed: str) -> GameConfig:
    base = enrapturess_config(attached=False, solo=True, seed=seed)
    assert base.model_geometries is not None
    catalog = base.army_catalog
    assert catalog is not None
    stock = json.loads((ROOT / "solo-v1008.json").read_bytes())
    shape = ModelGeometryCatalogRecord.from_payload(
        json.loads((ROOT / "geometry.json").read_bytes())["geometry"]
    )
    sheet = DatasheetDefinition.from_payload(stock["datasheet"])
    assert sheet.source_ids == (SHEET,)
    assert sheet.datasheet_id == "000004100"
    assert not sheet.attachment_eligibilities
    text = (
        sources.source_package(sources.BOUNDED_ID)
        .source_catalog.source_text_by_id(stock["source_id"])
        .raw_text
    )
    assert "Tormentbringer 120 x 92mm Oval Base" in text
    assert "Leads\nHELLFLAYERS" in text
    assert [a.source_id for a in sheet.abilities if a.effect_description in text] == [
        SHEET + ":000004100:hysterical-frenzy",
        AURA,
    ]
    ours, theirs = base.army_muster_requests
    issued = catalog.datasheet_by_id(sheet.datasheet_id)
    (role,) = issued.attachment_eligibilities
    assert role.role.value == "leader"
    (target,) = role.targets
    assert target.bodyguard_datasheet_id == "000001144"
    assert not target.required_wargear_ids
    assert target.source_ids == (
        "40k-app:v1008:chaos-daemons:hellflayers",
        SHEET,
        "gw-11e-mfm-2026-12:faction:chaos-daemons:unit:units-tormentbringer:leader",
    )
    (frenzy,) = (a for a in issued.abilities if a.ability_id == "000004100:hysterical-frenzy")
    (printed,) = (a for a in sheet.abilities if a.ability_id == frenzy.ability_id)
    assert frenzy.rule_ir_payload is not None
    assert replace(frenzy, support=printed.support, rule_ir_payload=None) == printed
    assert (
        replace(
            issued,
            attachment_eligibilities=(),
            abilities=tuple(printed if a is frenzy else a for a in issued.abilities),
        )
        == sheet
    )
    assert shape in base.model_geometries
    assert all(Wargear.from_payload(w) in catalog.wargear for w in stock["wargear"])
    solo = UnitMusterSelection(
        unit_selection_id="chariot",
        datasheet_id=sheet.datasheet_id,
        model_profile_selections=(ModelProfileSelection(shape.model_profile_id, 1),),
    )
    selection = replace(
        ours,
        unit_selections=(*ours.unit_selections, solo),
        unit_points=(),
        points_source_package_id=None,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=selection)
    assert {v.unit_selection_id: v.points for v in cost.roster_unit_point_values()} == {
        "harp": 60,
        "chariot": 135,
    }
    ours = replace(
        selection,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=ours.points_source_package_id,
    )
    return replace(
        base,
        army_catalog=catalog,
        army_muster_requests=(ours, theirs),
    )


# Each legal setup must generate a critical hit through native rolls.
@pytest.mark.parametrize(("gap", "seed"), [(5.99, "05"), (6.0, "06"), (6.01, "08")])
def test_tormentbringer_grants_sustained_hits_to_nearby_melee(gap: float, seed: str) -> None:
    # Both long axes parallel to the line of centres. Measure from oval edges.
    inside = gap <= 6.0
    distance = 90 / 25.4 + gap
    life, units = formation_scene(
        config=_config(seed),
        origins={
            "chariot": Pose.at(26 - distance, 55),
            "harp": Pose.at(26, 55),
            "belakor": Pose.at(29.8, 55),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    session = formation_session(life)
    activation = decline_moves(session)
    assert activation.decision_type == "select_fight_activation"
    declaration = select_fight(session, units["harp"].unit_instance_id)
    if declaration.decision_type == "select_fight_unit_grant":
        declaration = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert declaration.decision_type == "submit_melee_declaration"
    weapon = next(
        row for row in weapon_rows(declaration) if row["engaged_target_unit_instance_ids"]
    )
    profile = payload_object(weapon["weapon_profile"])
    assert profile["profile_id"] == "000001589:ravaging-claws:1"
    expected = [AbilityDescriptor.devastating_wounds().to_payload()]
    if inside:
        expected.append(AbilityDescriptor.sustained_hits(1).to_payload())
    assert profile["abilities"] == [AbilityDescriptor.devastating_wounds().to_payload()]
    context = payload_object(weapon["weapon_ability_selection_context"])
    targets = context["target_profiles"]
    assert isinstance(targets, list)
    (target,) = targets
    assert payload_object(target)["target_unit_instance_id"] == units["belakor"].unit_instance_id
    resolved = payload_object(payload_object(target)["weapon_profile"])
    assert resolved["abilities"] == expected, resolved
    sources = resolved.get("ability_sources", [])
    assert isinstance(sources, list)
    grants = [
        payload_object(src)["source_instance_id"]
        for src in sources
        if payload_object(src)["source_id"] == AURA
    ]
    assert grants == (list(units["chariot"].own_model_ids()) if inside else [])
    session = resume(session)
    result = declare(session)
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    assert events(session.lifecycle, "attack_sequence_completed")
    steps = [payload_object(e.payload) for e in events(session.lifecycle, "attack_sequence_step")]
    hits = [payload_object(step["payload"]) for step in steps if step["step"] == "hit"]
    assert len(hits) == 5
    assert any(hit["critical"] for hit in hits), hits
    for hit in hits:
        assert hit["generated_hits"] == (2 if inside and hit["critical"] else 1)
    assert_replay(session)


def _eligibility_scene_config() -> GameConfig:
    base = _config("05")
    catalog = base.army_catalog
    assert catalog is not None
    ours, theirs = base.army_muster_requests
    harp, chariot = (
        next(u for u in ours.unit_selections if u.unit_selection_id == key)
        for key in ("harp", "chariot")
    )
    caster = UnitMusterSelection(
        unit_selection_id="caster",
        datasheet_id="000001462",
        model_profile_selections=(ModelProfileSelection("000001462:changecaster", 1),),
    )
    enemy = replace(harp, unit_selection_id="enemy")
    own = replace(
        ours,
        unit_selections=(harp, chariot, replace(chariot, unit_selection_id="second"), caster),
        unit_points=(),
        points_source_package_id=None,
    )
    other = replace(
        theirs,
        unit_selections=(*theirs.unit_selections, enemy),
        unit_points=(),
        points_source_package_id=None,
    )
    return replace(
        base,
        army_muster_requests=tuple(
            replace(
                request,
                points_source_package_id=ours.points_source_package_id,
                unit_points=calculate_mfm_army_points(
                    catalog=catalog, request=request
                ).roster_unit_point_values(),
            )
            for request in (own, other)
        ),
    )


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_tormentbringer_equipped_weapon_eligibility(phase: BattlePhase) -> None:
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.core.weapon_profiles import RangeProfileKind
    from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
    from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
    from warhammer40k_core.engine.weapon_instances import (
        equipped_weapon_profile_instances_for_model,
    )

    config = _eligibility_scene_config()
    assert config.army_catalog is not None
    life, units = formation_scene(
        config=config,
        origins={
            "chariot": Pose.at(14, 55),
            "second": Pose.at(26, 55),
            "harp": Pose.at(20, 55),
            "caster": Pose.at(17, 51),
            "enemy": Pose.at(20, 52),
            "belakor": Pose.at(33, 55),
        },
        battle_phase=phase,
        turn_player_id="player-a",
    )
    assert life.state is not None
    registry = runtime_content_bundle(life).runtime_modifier_registry
    (binding,) = (b for b in registry.all_weapon_profile_bindings() if b.source_id == AURA)
    bearers = {units[name].own_model_ids()[0] for name in ("chariot", "second")}
    assert "SLAANESH" in units["enemy"].keywords
    assert "SLAANESH" not in units["caster"].keywords
    for name in ("harp", "caster", "enemy"):
        assert rules_units_within(
            life.state, units["chariot"].unit_instance_id, units[name].unit_instance_id, 6.0
        )
    assert rules_units_within(
        life.state, units["second"].unit_instance_id, units["harp"].unit_instance_id, 6.0
    )
    checked: set[str] = set()
    for name, unit in units.items():
        if name == "belakor":
            continue
        (model,) = unit.own_models
        for equipped in equipped_weapon_profile_instances_for_model(
            model=model, army_catalog=config.army_catalog
        ):
            profile = equipped.weapon_profile
            melee = profile.range_profile.kind is RangeProfileKind.MELEE
            if melee != (phase is BattlePhase.FIGHT):
                continue
            checked.add(name)
            context = WeaponProfileModifierContext(
                state=life.state,
                source_phase=phase,
                attacking_unit_instance_id=unit.unit_instance_id,
                attacker_model_instance_id=model.model_instance_id,
                target_unit_instance_id=units[
                    "harp" if name == "enemy" else "enemy"
                ].unit_instance_id,
                weapon_profile=profile,
            )
            result = binding.handler(context)
            if not melee or name in ("enemy", "caster"):
                assert result == profile
                continue
            (grant,) = (s for s in result.ability_sources if s.source_id == AURA)
            assert grant.source_instance_id in bearers
            if name != "harp":
                assert grant.source_instance_id == model.model_instance_id
            assert result.abilities.count(AbilityDescriptor.sustained_hits(1)) == 1
            assert binding.handler(replace(context, weapon_profile=result)) == result
    assert checked == {"harp", "chariot", "second", "enemy", "caster"}


def test_tormentbringer_self_aura_on_primary_and_extra_attacks() -> None:
    from tests.epic_challenge_helpers import submit_all_melee
    from tests.support.section02_consumers import payload_text
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.engine.lethal_hits import (
        AUTO_WOUND_OPTION_ID,
        ROLL_TO_WOUND_OPTION_ID,
        SELECT_LETHAL_HIT_WOUND_DECISION_TYPE,
    )

    life, units = formation_scene(
        config=_config("04"),
        origins={"chariot": Pose.at(25, 55), "harp": Pose.at(15, 55), "belakor": Pose.at(30, 55)},
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-a",
    )
    session = formation_session(life)
    assert decline_moves(session).decision_type == "select_fight_activation"
    chariot = units["chariot"]
    (bearer,) = chariot.own_model_ids()
    enemy = units["belakor"].unit_instance_id
    declaration = select_fight(session, chariot.unit_instance_id)
    if declaration.decision_type == "select_fight_unit_grant":
        declaration = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert declaration.decision_type == "submit_melee_declaration"
    assert declaration.actor_id == "player-a"
    claws = "000004100:slashing-claws:1"
    lashes = "000004100:lashes-of-torment:2"
    tongues = "000004100:seeker-tongues:1"
    counts = {claws: 8, lashes: 6, tongues: 4}
    rows = weapon_rows(declaration)
    issued = {payload_text(r["weapon_profile_id"]): r for r in rows}
    assert len(rows) == len(issued) == 3
    assert issued.keys() == counts.keys()
    for key, r in issued.items():
        assert r["model_instance_id"] == bearer
        assert r["engaged_target_unit_instance_ids"] == [enemy]
        assert r["is_extra_attacks"] is (key != claws)
        assert r["fixed_attacks"] == counts[key]
        context = payload_object(r["weapon_ability_selection_context"])
        targets = context["target_profiles"]
        assert isinstance(targets, list)
        (target,) = targets
        assert payload_object(target)["target_unit_instance_id"] == enemy
        profile = payload_object(payload_object(target)["weapon_profile"])
        abilities = profile["abilities"]
        assert isinstance(abilities, list)
        sustained = AbilityDescriptor.sustained_hits(1).to_payload()
        assert sum(a == sustained for a in abilities) == 1
        assert (AbilityDescriptor.lethal_hits().to_payload() in abilities) is (key == tongues)
        assert (AbilityDescriptor.devastating_wounds().to_payload() in abilities) is (key == claws)
        sources = profile["ability_sources"]
        assert isinstance(sources, list)
        assert [
            payload_object(s)["source_instance_id"]
            for s in sources
            if payload_object(s)["source_id"] == AURA
        ] == [bearer]
    submit_all_melee(session, declaration)
    (accepted,) = events(life, "melee_declaration_accepted")
    record = payload_object(accepted.payload)
    assert record["request_id"] == declaration.request_id
    declarations = payload_object(record["proposal"])["declarations"]
    assert isinstance(declarations, list)
    assert sorted(
        payload_text(payload_object(d)["weapon_profile_id"]) for d in declarations
    ) == sorted(counts)
    assert len({payload_text(r["weapon_instance_id"]) for r in rows}) == 3
    for value in declarations:
        declared = payload_object(value)
        assert declared["attacker_model_instance_id"] == bearer
        weapon = issued[payload_text(declared["weapon_profile_id"])]
        assert declared["weapon_instance_id"] == weapon["weapon_instance_id"]
        assert declared["target_allocations"] == [{"target_unit_instance_id": enemy}]

    lethal: set[str] = set()
    for i in range(32):
        if events(life, "attack_sequence_completed"):
            break
        q = begin(session)
        if q.decision_type == SELECT_LETHAL_HIT_WOUND_DECISION_TYPE:
            assert q.actor_id == "player-a"
            data = payload_object(q.payload)
            assert data["sequence_id"] == record["attack_sequence_id"]
            assert data["attacker_model_instance_id"] == bearer
            assert data["target_unit_instance_id"] == enemy
            assert data["weapon_profile_id"] == tongues
            assert {o.option_id for o in q.options} == {
                AUTO_WOUND_OPTION_ID,
                ROLL_TO_WOUND_OPTION_ID,
            }
            aid = payload_text(data["attack_context_id"])
            assert aid not in lethal
            if not lethal:
                session = resume(session)
                life = session.lifecycle
            lethal.add(aid)
            option = AUTO_WOUND_OPTION_ID
        else:
            assert q.decision_type in {
                "select_attack_weapon_group",
                "select_attack_allocation_order",
                "select_resolve_target_unit",
            }, q.decision_type
            option = q.options[0].option_id
        choose(session, option, result_id=f"chariot-{i}")
    assert len(events(life, "attack_sequence_completed")) == 1
    steps = [payload_object(e.payload) for e in events(life, "attack_sequence_step")]
    hits = {
        payload_text(s["attack_context_id"]): payload_object(s["payload"])
        for s in steps
        if s["step"] == "hit"
    }
    wounds = {
        payload_text(s["attack_context_id"]): payload_object(s["payload"])
        for s in steps
        if s["step"] == "wound"
    }
    assert len(hits) == sum(s["step"] == "hit" for s in steps)
    assert len(wounds) == sum(s["step"] == "wound" for s in steps)
    assert {payload_text(h["weapon_profile_id"]) for h in hits.values() if h["critical"]} == {
        claws,
        tongues,
    }
    for aid, hit in hits.items():
        assert hit["generated_hits"] == (2 if hit["critical"] else 1)
        if hit["critical"]:
            # The additional hit doesn't inherit the original's Lethal Hits choice.
            extra = wounds[f"{aid}:generated-hit-002"]
            assert extra["skipped"] is False
            assert extra["unmodified_roll"] in range(1, 7)
    assert len(hits) == sum(counts.values())
    for key, count in counts.items():
        assert sum(h["weapon_profile_id"] == key for h in hits.values()) == count
    assert lethal
    assert lethal == {
        k for k, h in hits.items() if h["weapon_profile_id"] == tongues and h["critical"]
    }
    assert lethal == {k for k, w in wounds.items() if w["skipped"]}
    for aid in lethal:
        assert hits[aid]["generated_hits"] == 2
        assert wounds[aid]["successful"] is True
        assert wounds[aid]["unmodified_roll"] is None
    assert_replay(session)


@pytest.mark.parametrize(
    ("already_fought", "shooting"),
    [(False, False), (True, False), (False, True)],
    ids=["unfought", "already-fought", "shooting"],
)
def test_solo_frenzy_fights_from_original_base_after_attack_or_declines(
    already_fought: bool,
    shooting: bool,
) -> None:
    """A shooting casualty may also retain, but cannot start a fight in Shooting."""
    from tests.psychic_modifier_helpers import submit_fixture_request
    from tests.support.section10_fixtures import submit
    from tests.support.section11_fixtures import begin
    from tests.support.section12_fixtures import melee_payload
    from warhammer40k_core.engine.damage_allocation import (
        DECLINE_DESTRUCTION_REACTION_OPTION_ID,
        model_by_id,
    )
    from warhammer40k_core.engine.model_attack_history import model_has_attacked_this_phase
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash
    from warhammer40k_core.engine.retained_destruction_state import retained_destructions
    from warhammer40k_core.engine.retained_destruction_trigger_history import (
        validate_retention_trigger_history,
    )

    life, units = formation_scene(
        config=_config("01"),
        origins={
            "chariot": Pose.at(25, 55),
            "harp": Pose.at(15, 55),
            "belakor": Pose.at(36 if shooting else 30, 55),
        },
        battle_phase=BattlePhase.SHOOTING if shooting else BattlePhase.FIGHT,
        turn_player_id="player-a" if already_fought else "player-b",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    target = units["chariot"].unit_instance_id
    attacker = units["belakor"].unit_instance_id
    (victim,) = units["chariot"].own_model_ids()
    pose = state.battlefield_state.unit_placement_by_id(target)
    leave_one_wound(life, target, victim, initial=12, key="fixture:prior-damage")
    session = formation_session(life)
    if shooting:
        assert begin(session).decision_type == "select_shooting_unit"
        choose(session, attacker, result_id="attacker")
        choose(session, "decline_shooting_unit_grant", result_id="decline")
        declaration = choose(session, "normal", result_id="normal")
        (shot,) = (
            w
            for w in weapon_rows(declaration)
            if w["weapon_profile_id"] == "000001148:betraying-shades:witchfire"
        )
        fired = submit(session, [shot], [target], "normal")
        assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
        for _ in range(32):
            offer = begin(session)
            if offer.decision_type == "select_destruction_reaction":
                break
            assert offer.decision_type != "select_shooting_unit", "No lethal shot"
            submit_fixture_request(session, offer)
        else:
            pytest.fail("Missing ranged retention offer")
        assert offer.actor_id == "player-a"
        (trigger_event,) = events(life, "fight_on_death_retention_trigger_resolved")
        hit = payload_object(trigger_event.payload)
        assert hit["trigger_roll"] is None
        assert hit["applicable"] is True
        assert hit["triggered"] is True
        ranged_grant = payload_object(hit["source"])
        assert ranged_grant["source_rule_id"] == SHEET + ":000004100:hysterical-frenzy"
        option = ranged_grant["source_id"]
        assert isinstance(option, str)
        shooting_game = resume(session)
        choose(shooting_game, option, result_id="retain-after-volley")
        for _ in range(24):
            if events(shooting_game.lifecycle, "fight_on_death_destruction_completed"):
                break
            next_choice = begin(shooting_game)
            assert next_choice.decision_type not in (
                "submit_melee_declaration",
                "select_destruction_reaction",
            )
            if next_choice.decision_type == "select_shooting_unit":
                mid_state = shooting_game.lifecycle.state
                assert mid_state is not None
                assert mid_state.battlefield_state is not None
                assert mid_state.battlefield_state.model_placement_or_none(victim) is not None
                shooting_game = resume(shooting_game)
                choose(shooting_game, "complete_shooting_phase", result_id="end-shooting")
            else:
                submit_fixture_request(shooting_game, next_choice)
        (closed,) = events(shooting_game.lifecycle, "fight_on_death_destruction_completed")
        assert payload_object(closed.payload)["cause_id"] == hit["cause_id"]
        assert payload_object(closed.payload)["reason"] == "phase_end"
        (dead,) = events(shooting_game.lifecycle, "model_destroyed")
        assert payload_object(dead.payload)["model_instance_id"] == victim
        assert not events(shooting_game.lifecycle, "fight_activation_selected")
        assert_replay(resume(shooting_game))
        return
    checkpoint = GameLifecycle.from_payload(life.to_payload())
    opening = decline_moves(session)
    assert opening.decision_type == "select_fight_activation"
    if already_fought:
        assert opening.actor_id == "player-a"
        own = select_fight(session, target)
        for _ in range(64):
            if own.decision_type == "select_fight_activation":
                break
            submit_fixture_request(session, own)
            own = begin(session)
        else:
            pytest.fail("Chariot did not finish its own fight")
        assert own.actor_id == "player-b"
        assert model_has_attacked_this_phase(
            event_records=life.decision_controller.event_log.records,
            model_instance_id=victim,
            battle_round=1,
            active_player_id="player-a",
            phase="fight",
            attack_phase="fight",
        )
    else:
        assert opening.actor_id == "player-b"
    request = choose(session, "fight:normal:" + attacker, result_id="select-belakor")
    assert request.decision_type == "select_fight_unit_grant"
    assert request.actor_id == "player-b"
    request = choose(session, "decline_fight_unit_grant", result_id="no-grant")
    assert request.decision_type == "submit_melee_declaration"
    (strike,) = [
        row
        for row in weapon_rows(request)
        if row["weapon_profile_id"] == "000001148:the-blade-of-shadows:strike"
    ]
    assert strike["engaged_target_unit_instance_ids"] == [target]
    payload = payload_object(melee_payload(request))
    rows = payload["declarations"]
    assert isinstance(rows, list)
    (row,) = rows
    attack = payload_object(row)
    assert attack["weapon_instance_id"] == strike["weapon_instance_id"]
    attack["weapon_profile_id"] = strike["weapon_profile_id"]
    status = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="strike", payload=payload
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
    if already_fought:
        for _ in range(48):
            if events(life, "model_destroyed"):
                break
            pending = begin(session)
            assert pending.decision_type != "select_destruction_reaction"
            submit_fixture_request(session, pending)
        else:
            pytest.fail("Missing casualty after an earlier fight")
        (removed,) = events(life, "model_destroyed")
        assert payload_object(removed.payload)["model_instance_id"] == victim
        (ineligible,) = events(life, "fight_on_death_retention_trigger_resolved")
        details = payload_object(ineligible.payload)
        assert details["applicable"] is False
        assert details["triggered"] is False
        assert details["trigger_roll"] is None
        assert (
            payload_object(details["source"])["source_rule_id"]
            == SHEET + ":000004100:hysterical-frenzy"
        )
        assert not events(life, "fight_on_death_retention_selected")
        assert life.state is not None
        assert life.state.battlefield_state is not None
        assert life.state.battlefield_state.model_placement_or_none(victim) is None
        assert not retained_destructions(state=life.state)
        assert_replay(resume(session))
        return
    for _ in range(48):
        request = begin(session)
        if request.decision_type == "select_destruction_reaction":
            break
        assert not events(life, "model_destroyed"), "Physical removal before retention"
        assert not events(life, "attack_sequence_completed"), "No lethal strike or no grant"
        submit_fixture_request(session, request)
    else:
        pytest.fail("Missing retention request")
    assert request.actor_id == "player-a"
    context = payload_object(payload_object(request.payload)["destruction_context"])
    assert context["context_kind"] == "fight_on_death_retention"
    assert context["model_instance_id"] == victim
    assert context["target_unit_instance_id"] == target
    (trigger,) = events(life, "fight_on_death_retention_trigger_resolved")
    result = payload_object(trigger.payload)
    from copy import deepcopy

    for field, changed_scope in (
        ("phase", BattlePhase.SHOOTING.value),
        ("battle_round", 2),
        ("active_player_id", "player-a"),
    ):
        stale = deepcopy(life.to_payload())
        (event,) = [
            item
            for item in stale["decisions"]["event_log"]
            if item["event_type"] == "fight_on_death_retention_opened"
        ]
        scope = payload_object(event["payload"])
        assert scope[field] != changed_scope
        scope[field] = changed_scope
        with pytest.raises(GameLifecycleError, match="Fight On Death opening timing drift"):
            GameLifecycle.from_payload(stale)
    assert result["logical_death_event_id"] == context["logical_death_event_id"]
    assert result["cause_id"] == context["cause_id"]
    assert result["applicable"] is True
    assert result["triggered"] is True
    assert result["trigger_roll"] is None
    source = payload_object(result["source"])
    assert source["source_rule_id"] == SHEET + ":000004100:hysterical-frenzy"
    detail = payload_object(source["payload"])
    assert detail["bearer_model_instance_id"] == detail["model_instance_id"] == victim
    assert detail["requires_not_shot_or_fought_this_phase"] is True
    assert "trigger_roll_threshold" not in detail
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    (retained,) = retained_destructions(state=state)
    (cause,) = (
        item
        for item in state.model_destruction_cause_authorities
        if item.cause_id == retained.cause_id
    )
    (opening_event,) = events(life, "fight_on_death_retention_opened")
    log = life.decision_controller.event_log.records
    with pytest.raises(GameLifecycleError, match="Unit retention requires physical bearer history"):
        validate_retention_trigger_history(
            record=retained,
            cause=cause,
            battle_round=state.battle_round,
            active_player_id="player-b",
            phase="fight",
            event_records=log[: log.index(opening_event)],
        )
    assert len(request.options) == 2
    (decline,) = (
        o for o in request.options if o.option_id == DECLINE_DESTRUCTION_REACTION_OPTION_ID
    )
    (use,) = (o for o in request.options if o.option_id == source["source_id"])
    assert decline.option_id == DECLINE_DESTRUCTION_REACTION_OPTION_ID
    assert use.option_id == source["source_id"]
    assert payload_object(use.payload)["action"] == "fight"
    assert not model_by_id(state=state, model_instance_id=victim).is_alive
    assert state.battlefield_state.unit_placement_by_id(target) == pose
    assert not events(life, "attack_sequence_completed")

    from tests.retained_attack_helpers import assert_unanswered_retention_owns_attack
    from warhammer40k_core.adapters.access_control import (
        ROLE_POLICY_BY_ROLE,
        PrincipalRole,
        ViewerContext,
    )
    from warhammer40k_core.engine.event_log import JsonValue

    assert_unanswered_retention_owns_attack(session, victim=victim, deferred=False)
    # Both serialized copies in the effect, the original trigger, and the
    # raw per-model registration must not authenticate one another.
    saved_fork = deepcopy(life.to_payload())
    changed: list[dict[str, JsonValue]] = []

    def rewrite_same_source(row: dict[str, JsonValue]) -> dict[str, JsonValue]:
        if row == source:
            payload_object(row["payload"])["rule_ir_hash"] = "f" * 64
            changed.append(row)
        return row

    for section in ("state", "decisions"):
        if section == "state":
            saved_fork["state"] = json.loads(
                json.dumps(saved_fork["state"]), object_hook=rewrite_same_source
            )
            assert len(changed) >= 3
        else:
            state_changes = len(changed)
            saved_fork["decisions"] = json.loads(
                json.dumps(saved_fork["decisions"]), object_hook=rewrite_same_source
            )
            assert len(changed) > state_changes
    assert saved_fork["config"] == life.to_payload()["config"]
    # The pending request also authenticates the original source digest.
    with pytest.raises(
        GameLifecycleError, match="Fight On Death retention lost its pending source"
    ):
        GameLifecycle.from_payload(saved_fork)

    viewer = ViewerContext.for_player("player-a")
    observer = ViewerContext(
        principal_id="observer",
        role=PrincipalRole.DELAYED_SPECTATOR,
        viewer_player_id=None,
        policy=ROLE_POLICY_BY_ROLE[PrincipalRole.DELAYED_SPECTATOR],
    )
    projected = session.view_for_context(viewer=viewer)["pending_decision"]
    assert projected is not None
    assert projected["decision_type"] == request.decision_type
    assert len(projected["options"]) == 2
    (projected_decline,) = (o for o in projected["options"] if o["option_id"] == decline.option_id)
    (projected_accept,) = (o for o in projected["options"] if o["option_id"] == use.option_id)
    assert payload_object(projected_accept["payload"])["action"] == "fight"
    from tests.support.section02_consumers import payload_text
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.adapters.local_session import LocalGameSession

    opponent = ViewerContext.for_player("player-b")
    other = session.view_for_context(viewer=opponent)["pending_decision"]
    assert other is not None
    assert len({request.request_id, projected["request_id"], other["request_id"]}) == 3
    perspectives = ((viewer, projected), (opponent, other))
    internal = (
        '"cause_id"',
        '"logical_death_event_id"',
        '"owner_context"',
        '"owner_progress"',
        '"retention_sha256"',
        '"fight_on_death_retention_opened"',
        '"fight_on_death_retention_trigger_resolved"',
    )
    for recipient, offered in perspectives:
        assert offered["actor_id"] == "player-a"
        assert offered["decision_type"] == request.decision_type
        assert offered["options"] == projected["options"]
        history = session.events_since_for_context(EventStreamCursor(), viewer=recipient)
        public = json.dumps([offered, history])
        for token in internal:
            assert token not in public
        (request_event,) = [
            payload_object(e["payload"])
            for e in history["events"]
            if e["event_type"] == "decision_requested"
            and payload_object(e["payload"])["request_id"] == offered["request_id"]
        ]
        assert request_event["actor_id"] == "player-a"
        assert json.dumps(request_event["options"], sort_keys=True) == json.dumps(
            offered["options"], sort_keys=True
        )
    snapshot = session.to_persistence_payload()
    for who, issued, reason in (
        (ViewerContext.for_player("player-b"), projected["request_id"], "does not own"),
        (opponent, other["request_id"], "does not own"),
        (viewer, other["request_id"], "stale or unissued"),
        (observer, projected["request_id"], "not permitted"),
        (viewer, "invalidated-request", "stale or unissued"),
    ):
        with pytest.raises(GameLifecycleError, match=reason):
            session.submit_viewer_option(
                viewer=who,
                request_id=issued,
                option_id=projected_accept["option_id"],
                result_id="unauthorized",
            )
        assert session.to_persistence_payload() == snapshot
        assert session.view_for_context(viewer=viewer)["pending_decision"] == projected
        assert session.view_for_context(viewer=opponent)["pending_decision"] == other

    for accept in (False, True):
        branch = resume(session)
        assert begin(branch) == request
        branch_life = branch.lifecycle
        assert branch.view_for_context(viewer=viewer)["pending_decision"] == projected
        assert branch.view_for_context(viewer=opponent)["pending_decision"] == other
        used = branch.submit_viewer_option(
            viewer=viewer,
            request_id=projected["request_id"],
            option_id=(projected_accept if accept else projected_decline)["option_id"],
            result_id="retain" if accept else "decline",
        )
        assert used.status_kind in {
            LifecycleStatusKind.WAITING_FOR_DECISION,
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.TERMINAL,
        }, used.message
        retained_profiles: set[str] = set()
        for _ in range(64):
            if events(
                branch_life,
                "fight_on_death_destruction_completed" if accept else "attack_sequence_completed",
            ):
                break
            pending = begin(branch)
            assert pending.decision_type != "select_destruction_reaction"
            if pending.decision_type == "submit_melee_declaration":
                assert accept
                assert pending.actor_id == "player-a"
                assert {payload_text(r["model_instance_id"]) for r in weapon_rows(pending)} == {
                    victim
                }
                for weapon in weapon_rows(pending):
                    selected_profile = payload_text(weapon["weapon_profile_id"])
                    assert selected_profile not in retained_profiles
                    retained_profiles.add(selected_profile)
                    choice = payload_object(weapon["weapon_ability_selection_context"])
                    candidates = choice["target_profiles"]
                    assert isinstance(candidates, list)
                    (sole,) = candidates
                    assert payload_object(sole)["target_unit_instance_id"] == attacker
                    profile = payload_object(payload_object(sole)["weapon_profile"])
                    keywords = profile["abilities"]
                    assert isinstance(keywords, list)
                    sustained = AbilityDescriptor.sustained_hits(1).to_payload()
                    assert sum(entry == sustained for entry in keywords) == 1
                    origins = profile["ability_sources"]
                    assert isinstance(origins, list)
                    assert [
                        payload_object(item)["source_instance_id"]
                        for item in origins
                        if payload_object(item)["source_id"] == AURA
                    ] == [victim]
            submit_fixture_request(branch, pending)
        else:
            pytest.fail("Pending retained attack never closed")
        if accept:
            assert retained_profiles == {
                "000004100:slashing-claws:1",
                "000004100:lashes-of-torment:2",
                "000004100:seeker-tongues:1",
            }
        else:
            assert not retained_profiles
        records = branch_life.decision_controller.event_log.records
        (end,) = [
            i
            for i, e in enumerate(records)
            if e.event_type == "attack_sequence_completed"
            and payload_object(e.payload)["attacking_unit_instance_id"] == attacker
        ]
        (answer,) = events(branch_life, "fight_on_death_retention_selected")
        assert payload_object(answer.payload)["cause_id"] == context["cause_id"]
        assert payload_object(answer.payload)["selected_action"] == ("fight" if accept else None)
        assert (
            model_has_attacked_this_phase(
                event_records=records[end + 1 :],
                model_instance_id=victim,
                battle_round=1,
                active_player_id="player-b",
                phase="fight",
                attack_phase="fight",
            )
            is accept
        )
        removals = events(branch_life, "fight_on_death_destruction_completed")
        if accept:
            (removed,) = removals
            assert payload_object(removed.payload)["cause_id"] == context["cause_id"]
            assert payload_object(removed.payload)["reason"] == "unit_fight_completed"
            (activation, completion) = [
                i
                for i, e in enumerate(records)
                if e.event_type in {"fight_activation_selected", "unit_has_fought"}
                and payload_object(payload_object(e.payload)["activation_selection"])[
                    "unit_instance_id"
                ]
                == target
            ]
            assert end < activation < completion < records.index(removed)
        else:
            assert not removals
        current = branch_life.state
        assert current is not None
        assert current.battlefield_state is not None
        assert victim not in current.battlefield_state.placed_model_ids()
        from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit

        (former,) = (
            unit
            for army in current.army_definitions
            for unit in army.units
            if unit.unit_instance_id == target
        )
        assert active_ability_model_ids_for_unit(state=current, unit=former) == ()
        assert len(events(branch_life, "fight_on_death_retention_trigger_resolved")) == 1
        restored_life = GameLifecycle.from_payload(branch_life.to_payload())
        assert restored_life.to_payload() == branch_life.to_payload()
        recovered = LocalGameSession(lifecycle=restored_life)
        event_ids = {answer.event_id}
        result_ids = {"retain" if accept else "decline"}
        for recipient, offered in perspectives:
            stream = branch.events_since_for_context(EventStreamCursor(), viewer=recipient)
            assert (
                recovered.events_since_for_context(EventStreamCursor(), viewer=recipient) == stream
            )
            encoded = json.dumps(stream)
            for token in internal:
                assert token not in encoded
            (selected,) = [
                e
                for e in stream["events"]
                if e["event_type"] == "fight_on_death_retention_selected"
            ]
            event_ids.add(selected["event_id"])
            detail_view = payload_object(selected["payload"])
            alias = offered["request_id"]
            assert detail_view["request_id"] == alias
            assert detail_view["model_instance_id"] == victim
            assert detail_view["selected_action"] == ("fight" if accept else None)
            assert detail_view["selected_source_id"] == (use.option_id if accept else None)
            (recorded,) = [
                e
                for e in stream["events"]
                if e["event_type"] == "decision_recorded"
                and payload_object(payload_object(e["payload"])["request"])["request_id"] == alias
            ]
            assert stream["events"].index(recorded) < stream["events"].index(selected)
            response = payload_object(payload_object(recorded["payload"])["result"])
            assert response["actor_id"] == "player-a"
            assert response["request_id"] == alias
            assert response["result_id"] == detail_view["result_id"]
            result_ids.add(payload_text(response["result_id"]))
            expected_option = projected_accept if accept else projected_decline
            assert response["selected_option_id"] == expected_option["option_id"]
        assert len(event_ids) == 3
        assert len(result_ids) == 3
        artifact = branch.replay_artifact(artifact_id="frenzy")
        replay = ReplayRunner.from_payload(artifact).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == len(artifact["decision_records"])
        assert replay.final_event_log_hash == replay_event_log_hash(branch_life)

    # The unopened formation checkpoint is authenticated independently of an offer.
    for change in ("missing", "wrong-recipient", "invented-roll", "wrong-hash"):
        saved = checkpoint.to_payload()
        registry = saved["state"]["destruction_reaction_sources_by_model_id"]
        (grant,) = registry.pop(victim)
        if change == "wrong-recipient":
            (wrong_model,) = units["harp"].own_model_ids()
            registry[wrong_model] = [grant]
        elif change == "invented-roll":
            descriptor = payload_object(grant["payload"])
            descriptor["trigger_roll_threshold"] = 4
            registry[victim] = [grant]
        elif change == "wrong-hash":
            payload_object(grant["payload"])["rule_ir_hash"] = "f" * 64
            registry[victim] = [grant]
        with pytest.raises(GameLifecycleError, match="Unit retention registry drift"):
            GameLifecycle.from_payload(saved)


@pytest.mark.parametrize(("seed", "passed"), [("01", True), ("02", False)])
def test_terror_in_command_preserves_frenzy_until_its_owner_answers(
    seed: str, passed: bool
) -> None:
    from copy import deepcopy

    from tests.support.section11_fixtures import begin
    from tests.support.sorcerer_native import native_choice
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        army_rule,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.retained_destruction_state import retained_destructions

    life, units = formation_scene(
        config=_config(seed),
        origins={
            "chariot": Pose.at(23.2, 5.25),
            "harp": Pose.at(15, 55),
            "belakor": Pose.at(36, 55),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-a",
    )
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    target = units["chariot"].unit_instance_id
    (victim,) = units["chariot"].own_model_ids()
    pose = state.battlefield_state.model_placement_by_id(victim)
    leave_one_wound(life, target, victim, initial=12, key="fixture:prior-damage")
    assert army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="player-b", unit_instance_id=target
    )
    assert not army_rule.unit_within_shadow_of_chaos(
        state=state, player_id="player-a", unit_instance_id=target
    )
    session = formation_session(life)
    for decision_type, owner in (
        ("resolve_sequencing_order", "player-b"),
        ("select_faction_rule_battle_round_option", "player-b"),
        ("submit_stratagem_target_proposal", "player-a"),
    ):
        pending = begin(session)
        assert pending.decision_type == decision_type
        assert pending.actor_id == owner
        native_choice(session)
    request = begin(session)
    (test,) = events(life, "battle_shock_test_resolved")
    result = payload_object(payload_object(test.payload)["battle_shock_result"])
    assert result["passed"] is passed
    assert payload_object(result["request"])["unit_instance_id"] == target
    applied = "chaos_daemons_daemonic_terror_mortal_wounds_applied"
    marker = "chaos_daemons_daemonic_terror_mortal_wounds_pending"
    if passed:
        assert request.decision_type == "select_movement_unit"
        assert not events(life, marker)
        assert not events(life, applied)
        assert not events(life, "fight_on_death_retention_trigger_resolved")
        assert not events(life, "model_destroyed")
        assert state.battlefield_state.model_placement_by_id(victim) == pose
        assert_replay(session)
        return
    assert request.decision_type == "select_destruction_reaction"
    assert request.actor_id == "player-a"
    assert state.current_battle_phase is BattlePhase.COMMAND
    assert state.battlefield_state.model_placement_by_id(victim) == pose
    assert not events(life, "model_destroyed")
    assert not events(life, applied)
    (pending_event,) = events(life, marker)
    proof = payload_object(pending_event.payload)
    assert proof["decision_request_id"] == request.request_id
    assert proof["battle_shock_result_id"] == result["result_id"]
    assert proof["player_id"] == "player-b"
    assert proof["target_unit_instance_id"] == target
    (trigger,) = events(life, "fight_on_death_retention_trigger_resolved")
    rule = payload_object(payload_object(trigger.payload)["source"])
    assert rule["source_rule_id"] == SHEET + ":000004100:hysterical-frenzy"
    assert payload_object(rule["payload"])["bearer_model_instance_id"] == victim
    accept = rule["source_id"]
    assert isinstance(accept, str)
    decline = DECLINE_DESTRUCTION_REACTION_OPTION_ID
    assert {o.option_id for o in request.options} == {accept, decline}
    altered = deepcopy(life.to_payload())
    (saved,) = [
        event for event in altered["decisions"]["event_log"] if event["event_type"] == marker
    ]
    payload_object(saved["payload"])["player_id"] = "player-a"
    with pytest.raises(
        GameLifecycleError, match="Daemonic Terror pending marker authority drifted"
    ):
        GameLifecycle.from_payload(altered)
    from warhammer40k_core.engine.decision_result import DecisionResult

    broken = resume(session).lifecycle
    log = broken.decision_controller.event_log
    log.replace_records(
        tuple(
            replace(event, event_type="renamed_marker") if event.event_type == marker else event
            for event in log.records
        )
    )
    before = deepcopy(broken.to_payload())
    with pytest.raises(
        GameLifecycleError, match="Daemonic Terror pending marker authority drifted"
    ):
        GameLifecycle.from_payload(before)
    answer = DecisionResult.for_request(
        request=request, result_id="broken", selected_option_id=accept
    )
    with pytest.raises(
        GameLifecycleError, match="Daemonic Terror pending marker authority drifted"
    ):
        broken.submit_decision(answer)
    assert broken.to_payload() == before
    for option in (accept, decline):
        branch = resume(session)
        next_request = choose(branch, option, result_id="answer-frenzy")
        assert next_request.decision_type == "select_movement_unit"
        assert [o.option_id for o in next_request.options if o.option_id == target] == []
        game = branch.lifecycle
        assert game.state is not None
        assert game.state.current_battle_phase is BattlePhase.MOVEMENT
        assert game.state.battlefield_state is not None
        assert game.state.battlefield_state.model_placement_or_none(victim) is None
        assert not retained_destructions(state=game.state)
        assert not events(game, "fight_activation_selected")
        assert not events(game, "attack_sequence_step")
        (removed,) = events(game, "model_destroyed")
        damage = payload_object(removed.payload)
        assert damage["model_instance_id"] == victim
        assert damage["destroying_player_id"] == "player-b"
        assert damage["attacking_unit_instance_id"] is None
        (done,) = events(game, applied)
        report = payload_object(done.payload)
        assert report["d3_result"] == proof["d3_result"]
        assert report["battle_shock_result_id"] == result["result_id"]
        (boundary,) = events(game, "battle_phase_completed")
        history = game.decision_controller.event_log.records
        assert (
            history.index(test)
            < history.index(trigger)
            < history.index(removed)
            < history.index(boundary)
        )
        assert history.index(pending_event) < history.index(done) < history.index(boundary)
        assert_replay(branch)


def test_terror_after_horrifying_beauty_links_both_frenzy_offers_to_one_roll() -> None:
    from copy import deepcopy

    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config
    from tests.support.section11_fixtures import begin
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.phase import GameLifecycleError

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
            "leader": (Pose.at(23.2, 5.25),),
            "guard": (Pose.at(28.2, 5.25),),
            "belakor": (Pose.at(36, 55),),
            "claws": tuple(Pose.at(31.4 + i * 1.30, y) for y in (5.25, 6.55) for i in range(5)),
        },
        battle_phase=BattlePhase.FIGHT,
        turn_player_id="player-b",
    )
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
    first = offer.request_id
    second = first
    marker = "chaos_daemons_daemonic_terror_mortal_wounds_pending"
    applied = "chaos_daemons_daemonic_terror_mortal_wounds_applied"
    for i, model in enumerate((victim, bearer)):
        assert offer.decision_type == "select_destruction_reaction"
        assert offer.actor_id == "player-a"
        assert (
            payload_object(payload_object(offer.payload)["destruction_context"])[
                "model_instance_id"
            ]
            == model
        )
        (origin,) = events(session.lifecycle, marker)
        assert payload_object(origin.payload)["decision_request_id"] == first
        assert payload_object(payload_object(origin.payload)["d3_result"])["value"] == 3
        assert len(events(session.lifecycle, "model_destroyed")) == i
        assert not events(session.lifecycle, applied)
        if i:
            second = offer.request_id
            assert first != second
            altered = deepcopy(session.lifecycle.to_payload())
            (event,) = [e for e in altered["decisions"]["event_log"] if e["event_type"] == marker]
            payload_object(event["payload"])["decision_request_id"] = offer.request_id
            with pytest.raises(
                GameLifecycleError, match="Daemonic Terror pending marker authority drifted"
            ):
                GameLifecycle.from_payload(altered)
        session = resume(session)
        offer = choose(session, DECLINE_DESTRUCTION_REACTION_OPTION_ID, result_id=f"answer-{i}")
    game = session.lifecycle
    assert [
        payload_object(event.payload)["model_instance_id"]
        for event in events(game, "model_destroyed")
    ] == [victim, bearer]
    assert len(events(game, "battle_shock_test_resolved")) == 1
    assert len(events(game, "fight_on_death_retention_trigger_resolved")) == 2
    (origin,) = events(game, marker)
    (done,) = events(game, applied)
    assert payload_object(done.payload)["d3_result"] == payload_object(origin.payload)["d3_result"]
    assert not events(game, "fight_activation_selected")
    assert_replay(session)
    changed = deepcopy(game.to_payload())
    (closed,) = [row for row in changed["decisions"]["event_log"] if row["event_type"] == applied]
    payload_object(closed["payload"])["player_id"] = "player-a"
    with pytest.raises(
        GameLifecycleError, match="Daemonic Terror completed damage authority drifted"
    ):
        GameLifecycle.from_payload(changed)
    complete = game.to_payload()
    assert GameLifecycle.from_payload(complete).to_payload() == complete
    for damage in ("wrong-offer", "missing-marker", "wrong-roll"):
        altered = deepcopy(complete)
        history = altered["decisions"]["event_log"]
        (original,) = [row for row in history if row["event_type"] == marker]
        if damage == "wrong-roll":
            (die,) = [
                payload_object(row["payload"])
                for row in history
                if row["event_type"] == "dice_rolled"
                and payload_object(payload_object(row["payload"])["spec"])["roll_type"]
                == "chaos_daemons.daemonic_terror_mortal_wounds_d3"
            ]
            die["roll_id"] = "roll-999999"
        elif damage == "missing-marker":
            original["event_type"] = "renamed_marker"
        else:
            payload_object(original["payload"])["decision_request_id"] = second
        expected = (
            "Daemonic Terror physical roll drift"
            if damage == "wrong-roll"
            else "Daemonic Terror pending marker authority drifted"
        )
        with pytest.raises(GameLifecycleError, match=expected):
            GameLifecycle.from_payload(altered)
