"""Isolated December solo muster. Hellflayers and Hysterical Frenzy are outside this proof."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import assert_replay, enrapturess_config, resume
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
    catalog = replace(
        catalog,
        datasheets=(*catalog.datasheets, sheet),
        wargear=(*catalog.wargear, *(Wargear.from_payload(w) for w in stock["wargear"])),
        source_ids=tuple(sorted((*catalog.source_ids, SHEET))),
        detachments=tuple(
            replace(d, unit_datasheet_ids=(*d.unit_datasheet_ids, sheet.datasheet_id))
            if d.detachment_id == "daemonic-incursion"
            else d
            for d in catalog.detachments
        ),
    )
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
        model_geometries=(*base.model_geometries, shape),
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
