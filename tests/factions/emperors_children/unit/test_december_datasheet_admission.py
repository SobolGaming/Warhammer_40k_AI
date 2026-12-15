"""December matched-play identities. EC allied entries have their own MFM and sheet IDs."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import (
    UnitMusterSelection,
    validate_unit_selection_for_army,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as december

EC = "emperors-children"
NATIVE = {
    "000004077": "fulgrim",
    "000004078": "lord-exultant",
    "000004079": "tormentors",
    "000004080": "infractors",
    "000004081": "chaos-terminators",
    "000004082": "chaos-land-raider",
    "000004083": "lucius-the-eternal",
    "000004084": "lord-kakophonist",
    "000004085": "sorcerer",
    "000004086": "daemon-prince-of-slaanesh",
    "000004087": "daemon-prince-of-slaanesh-with-wings",
    "000004088": "noise-marines",
    "000004089": "flawless-blades",
    "000004090": "chaos-spawn",
    "000004091": "maulerfiend",
    "000004092": "heldrake",
    "000004093": "chaos-rhino",
    "000004208": "defiler",
}
# EC sheet, Daemons sheet, shared unit slug, bracket prices in the EC host.
ALLIES = (
    ("000004094", "000001648", "shalaxi-helbane", ((315,),)),
    ("000004095", "000001142", "daemonettes", ((90,),)),
    ("000004096", "000001143", "fiends", ((90, 180),)),
    ("000004097", "000001137", "keeper-of-secrets", ((265,), (280,))),
    ("000004098", "000001145", "seekers", ((85, 155),)),
)


def test_december_host_prices_attachments_and_fielded_profiles() -> None:
    current = current_tournament_muster("court-of-slaughter", army_id="court", player_id="a")
    package = december.source_package()
    faction = package.faction_by_id(EC)
    assert {u.record_id for u in faction.units} == {
        *(f"units-{slug}" for slug in NATIVE.values()),
        *(f"legions-of-excess-{slug}" for _, _, slug, _ in ALLIES),
    }
    prices = calculate_mfm_army_points(catalog=current.catalog, request=current.request)
    for line in prices.unit_lines:
        assert line.mfm_unit_record_id == f"units-{NATIVE[line.datasheet_id]}"
        record = faction.unit_by_record_id(line.mfm_unit_record_id)
        bracket = record.cost_bracket_for_unit_number(line.unit_number)
        assert bracket.points_for_model_count(line.model_count) == line.base_points
    profiles = {g.model_profile_id for g in current.model_geometries}
    assert {u.datasheet_id for u in current.request.unit_selections} <= NATIVE.keys()
    assert {
        s.datasheet_id
        for s in current.catalog.datasheets
        if "EMPEROR'S CHILDREN" in s.keywords.faction_keywords
    } <= NATIVE.keys()
    for sheet in current.catalog.datasheets:
        if sheet.datasheet_id not in NATIVE:
            continue
        assert {p.model_profile_id for p in sheet.model_profiles} <= profiles
        record = faction.unit_by_record_id(f"units-{NATIVE[sheet.datasheet_id]}")
        targets = {
            NATIVE[t.bodyguard_datasheet_id]
            for eligibility in sheet.attachment_eligibilities
            for t in eligibility.targets
        }
        assert targets == (
            set(record.leader_allowance.allowed_bodyguard_unit_ids)
            if record.leader_allowance is not None
            else set()
        )


@pytest.mark.parametrize(("sheet_id", "daemon_id", "slug", "prices"), ALLIES)
def test_court_does_not_admit_a_legions_sheet_by_price(
    sheet_id: str, daemon_id: str, slug: str, prices: tuple[tuple[int, ...], ...]
) -> None:
    current = current_tournament_muster("court-of-slaughter", army_id="court", player_id="a")
    package = december.source_package()
    entry = package.faction_by_id(EC).unit_by_record_id(f"legions-of-excess-{slug}")
    daemon = package.faction_by_id("chaos-daemons").unit_by_record_id(f"units-{slug}")
    assert entry.unit_id == daemon.unit_id == slug
    assert daemon_id not in NATIVE
    assert sheet_id not in NATIVE
    assert entry.source_id == f"{package.source_package_id}:faction:{EC}:unit:{entry.record_id}"
    assert daemon.source_id == (
        f"{package.source_package_id}:faction:chaos-daemons:unit:{daemon.record_id}"
    )
    assert tuple(tuple(r.points for r in b.rows) for b in entry.cost_brackets) == prices
    count = entry.cost_brackets[0].rows[0].model_count
    assert count is not None
    profiles = {
        "000004094": (("shalaxi-helbane-epic-hero", 1),),
        "000004095": (("alluress", 1), ("daemonettes", 9)),
        "000004096": (("blissbringer", 1), ("fiends", 2)),
        "000004097": (("keeper-of-secrets", 1),),
        "000004098": (("heartseeker", 1), ("seekers", 4)),
    }[sheet_id]
    assert sum(n for _, n in profiles) == count
    selection = UnitMusterSelection(
        unit_selection_id=slug,
        datasheet_id=sheet_id,
        model_profile_selections=tuple(
            ModelProfileSelection(f"{sheet_id}:{role}", n) for role, n in profiles
        ),
    )
    with pytest.raises(ListValidationError, match=r"not found|not legal for faction"):
        validate_unit_selection_for_army(
            catalog=current.catalog,
            selection=selection,
            faction=current.catalog.faction_by_id(EC),
            detachment_selection=current.request.detachment_selection,
        )


def test_court_rejects_native_daemons_even_when_their_real_profiles_are_loaded() -> None:
    court = current_tournament_muster("court-of-slaughter", army_id="court", player_id="a")
    monster = current_tournament_muster("monster-mash", army_id="monster", player_id="b")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cavalry", player_id="b"
    )
    ec, cd = court.catalog, monster.catalog
    combined = replace(
        ec,
        factions=ec.factions + cd.factions,
        datasheets=ec.datasheets + cd.datasheets,
        wargear=ec.wargear + cd.wargear,
        army_rules=ec.army_rules + cd.army_rules,
        detachments=ec.detachments + cd.detachments,
        enhancements=ec.enhancements + cd.enhancements,
        stratagems=ec.stratagems + cd.stratagems,
        model_keyword_assignments=ec.model_keyword_assignments + cd.model_keyword_assignments,
    )
    for native, key in ((monster, "000001648"), (monster, "000001142"), (cavalry, "000001145")):
        (selection,) = (u for u in native.request.unit_selections if u.datasheet_id == key)
        accepted = validate_unit_selection_for_army(
            catalog=native.catalog,
            selection=selection,
            faction=native.catalog.faction_by_id("chaos-daemons"),
            detachment_selection=native.request.detachment_selection,
        )
        assert accepted == combined.datasheet_by_id(key)
        with pytest.raises(ListValidationError, match="not legal for faction"):
            validate_unit_selection_for_army(
                catalog=combined,
                selection=selection,
                faction=combined.faction_by_id(EC),
                detachment_selection=court.request.detachment_selection,
            )


def test_winged_prince_card_and_repeat_price_are_independent_of_the_foot_profile() -> None:
    faction = december.source_package().faction_by_id(EC)
    winged = NATIVE["000004087"]
    foot = NATIVE["000004086"]
    (card,) = (
        row
        for row in december.source_audit().observations
        if row.source_id == f"faction-app:{EC}:datasheet:{winged}"
    )
    assert card.source_url == f"https://www.40k.app/1008/factions/{EC}/units/{winged}"
    assert card.app_version == "1008"
    (geometry,) = card.geometry
    assert geometry.base_statement == "Daemon Prince of Slaanesh with Wings 60mm"
    assert geometry.height_status == "not_observed"
    assert not geometry.fieldability_certified
    assert '14"\n9\n2+\n10\n6+\n3\n' in card.operative_text
    assert (
        "This model is equipped with: infernal cannon; hellforged weapons." in card.operative_text
    )
    assert "THRILL SEEKERS\nSTRATEGIC COMMANDER" in card.operative_text
    assert "remaining wounds: for each 4+" in card.operative_text
    assert "to a maximum of 6 mortal wounds" in card.operative_text
    for slug, prices in ((winged, (190, 210)), (foot, (165, 180))):
        sheet = faction.unit_by_record_id(f"units-{slug}")
        assert sheet.leader_allowance is None
        assert (
            tuple(
                sheet.cost_bracket_for_unit_number(number).points_for_model_count(1)
                for number in (1, 2)
            )
            == prices
        )


def test_december_vehicles_spawn_and_defiler_options() -> None:
    faction = december.source_package().faction_by_id(EC)
    for key, count, prices in (
        ("000004082", 1, (210, 210, 230)),
        ("000004092", 1, (155, 155, 155)),
        ("000004090", 2, (70, 70, 70)),
        ("000004208", 1, (300, 350, 350)),
    ):
        entry = faction.unit_by_record_id(f"units-{NATIVE[key]}")
        assert (
            tuple(
                entry.cost_bracket_for_unit_number(number).points_for_model_count(count)
                for number in (1, 2, 3)
            )
            == prices
        )
    defiler = faction.unit_by_record_id("units-defiler")
    assert {cost.wargear_id: cost.points_per_item for cost in defiler.wargear_costs} == {
        "hades-lascannon": 10,
        "heavy-reaper-autocannon": 15,
    }
