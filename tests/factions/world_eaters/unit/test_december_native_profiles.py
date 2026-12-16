"""December source parity and ordinary Berzerkers admission for the Lord and Princes."""

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest
from tools.generate_berzerkers_development_catalog import SNAPSHOT

from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules import core_deep_strike_successor
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_abilities,
    core_abilities_2026_09,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

GEOMETRY = Path("data/source_audits/world_eaters_2026_12/geometry.json")
FOOT = december.WORLD_EATERS_FOOT_PRINCE_ID
PRINCE = "daemon-prince-of-khorne"


def test_ordinary_prince_in_december_berzerkers_with_provisional_height() -> None:
    named = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    catalog, geometry = named.catalog, named.model_geometries
    sheet = catalog.datasheet_by_id(FOOT)
    (profile,) = sheet.model_profiles
    assert profile.model_profile_id == FOOT + ":" + PRINCE
    assert profile.requires_geometry_record
    prince = PlayerArmyListUnit(
        selection=UnitMusterSelection(
            PRINCE, FOOT, (ModelProfileSelection(profile.model_profile_id, 1),)
        ),
        declared_points=180,
    )
    diameter = sheet.model_profiles[0].base_size.diameter_mm
    assert diameter is not None
    assert math.isclose(diameter, 60, rel_tol=0, abs_tol=1e-12)
    assert not any(a.ability_id == FOOT + ":direct-the-slaughter" for a in sheet.abilities)
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    # Keep Angron, all three attachments and the Rhino manifest intact.
    variant = replace(
        roster,
        army_list_id="december-prince-berzerkers",
        units=(
            *(
                u
                for u in roster.units
                if u.selection.unit_selection_id not in {"eightbound-2", "jakhals"}
            ),
            prince,
        ),
        declared_total_points=1980,
        provenance=replace(
            roster.provenance, source_format="december-prince-test", game_result=None
        ),
    )
    request = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=variant, army_id="we", player_id="player-a"
    )
    assert request.roster_legality_required
    (record,) = (g for g in geometry if g.model_profile_id == profile.model_profile_id)
    (z,) = (e for e in record.evidence if e.measurement_kind == GeometryMeasurementKind.HEIGHT)
    assert z.reviewer_status == GeometryReviewStatus.PROVISIONAL_ESTIMATE
    assert z.evidence_kind == GeometryEvidenceKind.USER_SUPPLIED_ESTIMATE
    assert z.document_reference == GEOMETRY.as_posix()
    army = muster_army(catalog=catalog, model_geometries=geometry, request=request)
    assert army.roster_legality_report.is_legal
    assert sum(p.points for p in army.unit_points) == 1980
    assert len(army.attached_units) == 3
    assert army.dedicated_transport_manifests == roster.dedicated_transport_manifests
    assert {p.unit_selection_id: p.points for p in army.unit_points}[PRINCE] == 180
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored.to_payload() == army.to_payload()
    admitted = restored.unit_by_id("we:" + PRINCE)
    source_id = "faction-app:world-eaters:datasheet:" + PRINCE
    assert {
        a.ability_id: a.source_id
        for a in admitted.datasheet_abilities
        if a.ability_id.startswith(FOOT + ":")
    } == {
        FOOT + ":strategic-commander": "faction-app:world-eaters:army-rules",
        FOOT + ":tactical-leader": source_id,
        FOOT + ":lord-of-murder": source_id,
        FOOT + ":devastating-assault": source_id,
    }
    (model,) = admitted.own_models
    assert model.geometry.height_inches == 80 / 25.4
    assert set(model.wargear_ids) == {FOOT + ":infernal-cannon", FOOT + ":hellforged-weapons"}
    with pytest.raises(ArmyMusteringError) as missing:
        muster_army(
            catalog=catalog,
            model_geometries=tuple(g for g in geometry if g != record),
            request=request,
        )
    assert "explicit model geometry record" in str(missing.value.__cause__)
    assert "000008428" in {
        a.ability_id
        for a in admitted.datasheet_abilities
        if a.source_id == "faction-app:world-eaters:army-rules"
    }
    underpriced = replace(
        variant,
        declared_total_points=1975,
        units=(*variant.units[:-1], replace(variant.units[-1], declared_points=175)),
    )
    with pytest.raises(PlayerArmyListError, match="declared unit points do not match MFM"):
        army_muster_request_from_player_army_list(
            catalog=catalog, army_list=underpriced, army_id="we", player_id="player-a"
        )


def test_ordinary_lord_and_winged_prince_in_december_berzerkers() -> None:
    named = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    catalog, geometry = named.catalog, named.model_geometries
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    lord = "000002625"
    wings = december.WORLD_EATERS_WINGED_PRINCE_ID
    lord_slug = "lord-on-juggernaut"
    wing_slug = PRINCE + "-with-wings"

    def character(uid: str, slug: str, points: int) -> PlayerArmyListUnit:
        return PlayerArmyListUnit(
            UnitMusterSelection(slug, uid, (ModelProfileSelection(uid + ":" + slug, 1),)),
            declared_points=points,
        )

    # Swap the mounted Leader and exchange the two unled units for the winged Prince.
    variant = replace(
        roster,
        army_list_id="december-mounted-lord-and-wings",
        units=(
            *(
                u
                for u in roster.units
                if u.selection.unit_selection_id
                not in {"lord-invocatus", "eightbound-2", "jakhals"}
            ),
            character(lord, lord_slug, 105),
            character(wings, wing_slug, 170),
        ),
        attachment_declarations=tuple(
            replace(a, source_unit_selection_id=lord_slug)
            if a.source_unit_selection_id == "lord-invocatus"
            else a
            for a in roster.attachment_declarations
        ),
        declared_total_points=1975,
        provenance=replace(
            roster.provenance, source_format="december-native-test", game_result=None
        ),
    )
    request = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=variant, army_id="we", player_id="player-a"
    )
    assert request.roster_legality_required
    army = muster_army(catalog=catalog, model_geometries=geometry, request=request)
    assert army.roster_legality_report.is_legal
    points = {p.unit_selection_id: p.points for p in army.unit_points}
    assert sum(points.values()) == 1975
    assert (points[lord_slug], points[wing_slug]) == (105, 170)
    assert army.dedicated_transport_manifests == roster.dedicated_transport_manifests
    assert len(army.attached_units) == 3
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored.to_payload() == army.to_payload()
    bearer = restored.source_unit_by_id("we:" + lord_slug)
    assert bearer.faction_keywords == ("WORLD EATERS",)
    sheet = catalog.datasheet_by_id(lord)
    assert sheet.source_ids == (
        "faction-app:world-eaters:datasheet:" + lord_slug,
        "v1008:sha256:" + _CARDS[lord][4],
    )
    (eligibility,) = sheet.attachment_eligibilities
    assert {a.bodyguard_datasheet_id for a in eligibility.targets} == {
        "000002627",
        "000002630",
        "000002631",
    }
    assert all(
        "gw-11e-mfm-2026-12:faction:world-eaters:unit:units-lord-on-juggernaut:leader"
        in a.source_ids
        for a in eligibility.targets
    )
    winged = restored.source_unit_by_id("we:" + wing_slug)
    (predator,) = (
        a for a in winged.datasheet_abilities if a.ability_id == wings + ":swooping-predator"
    )
    assert (
        predator
        == december.bindings_from_source_package(prices.faction_package()).swooping_predator
    )
    for unit, height, base, gear in (
        (
            bearer,
            85,
            {"length": 90.0, "width": 52.5},
            {"plasma-pistol", "bladed-horn", "exalted-chainblade"},
        ),
        (winged, 127, {"diameter": 60.0}, {"infernal-cannon", "hellforged-weapons"}),
    ):
        (model,) = unit.own_models
        assert model.geometry.height_inches == height / 25.4
        assert set(model.wargear_ids) == {unit.datasheet_id + ":" + w for w in gear}
        (record,) = (g for g in geometry if g.model_profile_id == model.model_profile_id)
        (footprint,) = (
            e for e in record.evidence if e.measurement_kind == GeometryMeasurementKind.FOOTPRINT
        )
        assert footprint.evidence_kind == GeometryEvidenceKind.OFFICIAL_BASE_SIZE
        assert dict(footprint.source_dimensions) == base
        assert {
            a.ability_id
            for a in unit.datasheet_abilities
            if a.source_id == "faction-app:world-eaters:army-rules"
        } == {"000008428", unit.datasheet_id + ":strategic-commander"}
        with pytest.raises(ArmyMusteringError) as missing:
            muster_army(
                catalog=catalog,
                model_geometries=tuple(g for g in geometry if g != record),
                request=request,
            )
        assert "explicit model geometry record" in str(missing.value.__cause__)


# IDs in the retained bridge are matched to reviewed faction pages, never inferred
# from a display name or borrowed from a different faction's Defiler or Lord.
_CARDS = {
    FOOT: (
        PRINCE,
        (180,),
        80,
        3,
        "bfd3de56ca6f6710963a5c119669267e674800a866ac3a761598f64ee007d94d",
    ),
    "000002757": (
        PRINCE + "-with-wings",
        (170,),
        127,
        3,
        "9b2c8c8730a73badd0079dc31c055399072fa28ab9b9577b2233aea4a021a843",
    ),
    "000002625": (
        "lord-on-juggernaut",
        (105,),
        85,
        4,
        "33370c7b6c5f04c0c6bf6d4e424ba97ac259dd4d65e6e4b75d28a841736f0d26",
    ),
    "000004207": (
        "defiler",
        (270, 310),
        120,
        12,
        "cab32b6fb8943b45de92d7988fc9dbe02b632939237d57d5f3840e4995d91b44",
    ),
}


def _retained(table: str) -> list[dict[str, str]]:
    rows = json.loads((SNAPSHOT / (table + ".json")).read_bytes())["rows"]
    return [
        r["fields"]
        for r in rows
        if r["fields"].get("datasheet_id", r["fields"].get("id")) in _CARDS
    ]


def test_december_native_profile_reuse_boundaries() -> None:
    pages = {p.source_id: p for p in prices.source_audit().observations}
    faction = prices.source_package().faction_by_id("world-eaters")
    evidence = json.loads(GEOMETRY.read_bytes())
    heights = {
        **evidence["height_only_mm"],
        **{r["unit_id"]: r["height_mm"] for r in evidence["profiles"].values()},
    }
    models = _retained("Datasheets_models")
    gear = _retained("Datasheets_wargear")
    abilities = _retained("Datasheets_abilities")
    assert {s["id"]: s["faction_id"] for s in _retained("Datasheets")} == dict.fromkeys(
        _CARDS, "WE"
    )
    catalog, _ = prices.roster_catalog("berzerkers")
    changed: set[tuple[str, str]] = set()
    for uid, (slug, costs, height, count, digest) in _CARDS.items():
        card = pages["faction-app:world-eaters:datasheet:" + slug]
        assert card.app_version == "1008"
        assert card.source_url == "https://www.40k.app/1008/factions/world-eaters/units/" + slug
        assert card.capture_sha256 == digest
        (unit,) = (u for u in faction.units if u.record_id == "units-" + slug)
        assert tuple(b.rows[0].points for b in unit.cost_brackets) == costs
        assert heights[slug] == height
        if uid == "000004207":
            assert {w.wargear_id: w.points_per_item for w in unit.wargear_costs} == {
                "hades-lascannon": 10,
                "heavy-reaper-autocannon": 15,
            }
        (m,) = (r for r in models if r["datasheet_id"] == uid)
        text = card.operative_text
        sheet = catalog.datasheet_by_id(uid)
        assert sheet.keywords.faction_keywords == ("WORLD EATERS",)
        assert set(sheet.keywords.keywords) == set(
            text.split("\nKEYWORDS\n")[1].split("\nCOSTS\n")[0].splitlines()
        )
        grants = {a.ability_id: a for a in sheet.abilities}
        if uid == "000002625":
            (leader,) = (
                r for r in core_abilities.core_ability_rows() if r.ability_id == "core-leader"
            )
            assert grants["000008346"].source_id == leader.source_id
            assert grants["000008346"].effect_description == leader.effect_descriptor
        else:
            demise = core_abilities_2026_09.source_rule_record()
            assert grants["000008339"].source_id == demise.source_id
            assert grants["000008339"].effect_description == demise.source_text
            assert grants["000008339"].parameter_tokens == ("D6" if uid == "000004207" else "D3",)
        if uid == "000002757":
            strike = grants[core_deep_strike_successor.ABILITY_ID]
            assert strike.source_id == core_deep_strike_successor.SOURCE_ID
            assert strike.effect_description == core_deep_strike_successor.CURRENT_TEXT
            assert 'more than 8" horizontally' in strike.effect_description
            assert core_deep_strike_successor.DEPENDENCY_ID in catalog.source_ids
        assert card.source_id in sheet.source_ids
        assert card.source_id in sheet.model_profiles[0].source_ids
        assert all(card.source_id in opt.source_ids for opt in sheet.wargear_options)
        for link in sheet.attachment_eligibilities:
            for target in link.targets:
                assert card.source_id in target.source_ids
        profiles = [
            p
            for item in catalog.wargear
            if item.wargear_id.startswith(uid + ":")
            for p in item.weapon_profiles
        ]
        assert len(profiles) == count
        assert all(card.source_id in p.source_ids for p in profiles)
        statline = "\n".join(m[k] for k in ("M", "T", "Sv", "W", "Ld", "OC"))
        assert f"Invulnerable save: {m['inv_sv']}+\n\n{statline}\nRANGED WEAPONS" in text
        if uid == "000002625":
            assert m["base_size"] == "90 x 52mm"
            assert "World Eaters Lord on Juggernaut 90x52.5mm Oval Base\n" in text
        else:
            assert f"{m['name']} {m['base_size']}\n" in text
        weapons = [r for r in gear if r["datasheet_id"] == uid]
        assert len(weapons) == count
        for w in weapons:
            name, _, mode = w["name"].partition(" - ")
            header = f"➤ {name} ({mode})" if mode else name
            tags = w["description"].upper().split(", ") if w["description"] else []
            reach = [w["range"] + '"'] if w["type"] == "Ranged" else []
            skill = w["BS_WS"] + "+" if w["BS_WS"].isdigit() else "-"
            block = "\n".join([header, *tags, *reach, w["A"], skill, w["S"], w["AP"], w["D"]])
            assert "\n" + block + "\n" in text, (uid, header)
        for rule in abilities:
            if rule["datasheet_id"] == uid and rule["name"]:
                clause = rule["description"].replace("'", "\u2019")
                if (rule["name"] + "\n\n" + clause).casefold() not in text.casefold():
                    changed.add((uid, rule["name"]))
    assert changed == {
        (FOOT, "Direct the Slaughter"),
        (FOOT, "Devastating Assault"),
        ("000002757", "Swooping Predator"),
        ("000004207", "Unleash Wrath"),
    }
