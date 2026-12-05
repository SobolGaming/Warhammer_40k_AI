from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.sorcerer_native import native_request, native_selection
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points, catalog_with_mfm_points
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.court_of_the_phoenician import (  # noqa: E501
    stratagems as court_stratagems,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.spectacle_of_slaughter import (  # noqa: E501
    stratagems as spectacle_stratagems,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import BattleSize
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.stratagems import (
    NOT_SELECTED_TO_CHARGE_TARGET_POLICY_ID,
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_07,
    mfm_2026_10,
)

_ROSTER = Path(__file__).resolve().parents[4] / "data/army_lists/court-of-slaughter.json"


@pytest.mark.parametrize(
    ("records", "expected_costs"),
    [
        (
            court_stratagems.runtime_contribution().stratagem_records,
            {
                "000010655002": 1,
                "000010655003": 2,
                "000010655004": 1,
                "000010655005": 1,
                "000010655006": 1,
                "000010655007": 1,
            },
        ),
        (
            spectacle_stratagems.runtime_contribution().stratagem_records,
            {"000010901002": 1, "000010901003": 1, "000010901004": 1},
        ),
    ],
    ids=("court", "spectacle"),
)
def test_detachment_stratagem_costs_match_september_faction_pack(
    records: tuple[StratagemCatalogRecord, ...], expected_costs: dict[str, int]
) -> None:
    assert {record.definition.stratagem_id for record in records} == expected_costs.keys()
    for record in records:
        assert (
            record.definition.command_point_cost == expected_costs[record.definition.stratagem_id]
        )


@pytest.mark.parametrize(
    ("record_id", "expected_policy"),
    [
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655003",
            NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655004:charge",
            NOT_SELECTED_TO_CHARGE_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:court-of-the-phoenician:000010655005",
            NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
        ),
        (
            "phase17s:stratagem:emperors-children:spectacle-of-slaughter:000010901002",
            SELECTED_TO_FIGHT_TARGET_POLICY_ID,
        ),
    ],
)
def test_detachment_records_bind_native_selected_unit_policies(
    record_id: str, expected_policy: str
) -> None:
    records = (
        *court_stratagems.runtime_contribution().stratagem_records,
        *spectacle_stratagems.runtime_contribution().stratagem_records,
    )
    spec = next(
        record.definition.target_spec for record in records if record.record_id == record_id
    )
    assert spec.target_policy_id == expected_policy


def test_spectacle_targets_the_native_flawless_blades_unit_keyword() -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    blades = catalog.datasheet_by_id("000004089")
    for record in spectacle_stratagems.runtime_contribution().stratagem_records:
        spec = record.definition.target_spec
        assert spec.required_keywords == ("FLAWLESS BLADES",)
        assert set(spec.required_keywords).issubset(blades.keywords.keywords)
        assert set(spec.required_faction_keywords).issubset(blades.keywords.faction_keywords)


def test_court_of_slaughter_mfm_repricing_preserves_native_muster_selections() -> None:
    roster = load_player_army_list(_ROSTER)
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    historical_catalog = package.army_catalog
    historical_source = mfm_2026_07.source_package()
    historical_request = army_muster_request_from_player_army_list(
        catalog=historical_catalog,
        army_list=roster,
        points_source_package=historical_source,
        army_id="court-of-slaughter",
        player_id="player-a",
    )
    original = muster_army(catalog=historical_catalog, request=historical_request)
    historical_prices = calculate_mfm_army_points(
        catalog=historical_catalog, request=historical_request, source_package=historical_source
    )
    assert historical_prices.total_points == roster.declared_total_points == 2000

    current_source = mfm_2026_10.source_package()
    # Bind the October points records explicitly. The July catalog retains its display
    # names and its own authority, including the two parenthetical Upgrade labels.
    current_catalog = catalog_with_mfm_points(
        catalog=replace(
            historical_catalog,
            enhancements=tuple(
                replace(
                    enhancement,
                    source_id=enhancement.source_id.replace(
                        historical_source.source_package_id,
                        current_source.source_package_id,
                        1,
                    ),
                )
                if enhancement.source_id.startswith(
                    f"{historical_source.source_package_id}:faction:emperors-children:"
                )
                else enhancement
                for enhancement in historical_catalog.enhancements
            ),
        ),
        faction_id=roster.faction_id,
        source_package=current_source,
    )
    current_prices = calculate_mfm_army_points(
        catalog=current_catalog, request=historical_request, source_package=current_source
    )
    original_prices = {
        line.unit_selection_id: line.total_points for line in historical_prices.unit_lines
    }
    assert {
        line.unit_selection_id: line.total_points - original_prices[line.unit_selection_id]
        for line in current_prices.unit_lines
        if line.total_points != original_prices[line.unit_selection_id]
    } == {
        "lucius": 10,
        "lord-exultant": 15,
        "infractors": 10,
        "noise-marines-1": 15,
        "noise-marines-2": 15,
        "daemon-prince-of-slaanesh": -5,
        "tormentors": 5,
    }
    assert current_prices.total_points == 2065
    assert {
        (line.enhancement_id, line.target_unit_selection_id): line.points
        for line in current_prices.enhancement_lines
    } == {
        (line.enhancement_id, line.target_unit_selection_id): line.points
        for line in historical_prices.enhancement_lines
    }
    source_by_assignment = {
        (line.enhancement_id, line.target_unit_selection_id): line.source_id
        for line in current_prices.enhancement_lines
    }
    current_request = replace(
        historical_request,
        points_source_package_id=current_source.source_package_id,
        unit_points=current_prices.roster_unit_point_values(),
        enhancement_point_values=current_prices.roster_enhancement_point_values(),
        enhancement_assignments=tuple(
            replace(
                assignment,
                source_id=source_by_assignment[
                    (assignment.enhancement_id, assignment.target_unit_selection_id)
                ],
            )
            for assignment in historical_request.enhancement_assignments
        ),
    )
    with pytest.raises(ArmyMusteringError, match="points_limit_exceeded"):
        muster_army(catalog=current_catalog, request=current_request)

    onslaught = muster_army(
        catalog=current_catalog, request=replace(current_request, battle_size=BattleSize.ONSLAUGHT)
    )
    assert onslaught.roster_legality_report.is_legal
    assert [unit.unit_instance_id for unit in onslaught.units] == [
        unit.unit_instance_id for unit in original.units
    ]
    assert (
        tuple(
            replace(new, attachment_source_ids=old.attachment_source_ids)
            for old, new in zip(original.attached_units, onslaught.attached_units, strict=True)
        )
        == original.attached_units
    )
    assert onslaught.warlord_selection == original.warlord_selection
    assert (
        tuple(
            replace(new, source_id=old.source_id)
            for old, new in zip(
                original.enhancement_assignments, onslaught.enhancement_assignments, strict=True
            )
        )
        == original.enhancement_assignments
    )


@pytest.mark.parametrize(
    ("datasheet_id", "characteristic", "value"),
    [
        ("000004083", Characteristic.TOUGHNESS, 6),
        ("000004084", Characteristic.TOUGHNESS, 6),
        ("000004078", Characteristic.TOUGHNESS, 5),
        ("000004080", Characteristic.TOUGHNESS, 5),
        ("000004079", Characteristic.TOUGHNESS, 5),
        ("000004088", Characteristic.WOUNDS, 3),
    ],
)
def test_court_roster_catalog_matches_september_model_errata(
    datasheet_id: str, characteristic: Characteristic, value: int
) -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    profiles = catalog.datasheet_by_id(datasheet_id).model_profiles
    assert {profile.characteristic(characteristic).base for profile in profiles} == {value}


@pytest.mark.parametrize(
    ("wargear_id", "strength", "armor_penetration", "attacks"),
    [
        ("000004078:bolt-pistol", 5, -1, 1),
        ("000004078:close-combat-weapon", 5, 0, 6),
        ("000004079:bolt-pistol", 5, -1, 1),
        ("000004079:boltgun", 5, -1, 2),
        ("000004079:close-combat-weapon", 5, 0, 3),
        ("000004079:power-sword", 5, -2, 4),
        ("000004080:bolt-pistol", 5, -1, 1),
        ("000004080:duelling-sabre", 5, -1, 4),
        ("000004080:power-sword", 5, -2, 4),
        ("000004084:close-combat-weapon", 5, 0, 6),
        ("000004088:close-combat-weapon", 5, 0, 3),
        ("000004089:blissblade", 6, -3, 4),
        ("000004089:bolt-pistol", 5, -1, 1),
    ],
)
def test_court_roster_catalog_matches_september_weapon_errata(
    wargear_id: str, strength: int, armor_penetration: int, attacks: int
) -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    wargear = next(item for item in catalog.wargear if item.wargear_id == wargear_id)
    (profile,) = wargear.weapon_profiles
    assert (
        profile.strength.base,
        profile.armor_penetration.base,
        profile.attack_profile.fixed_attacks,
    ) == (strength, armor_penetration, attacks)


def test_court_roster_catalog_uses_fulgrims_mobile_keyword() -> None:
    catalog = court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog
    fulgrim = catalog.datasheet_by_id("000004077")
    assert "MOBILE" in fulgrim.keywords.keywords
    assert all(ability.name != "Serpentine" for ability in fulgrim.abilities)


def test_native_runtime_bundle_selects_both_detachments_for_their_owner() -> None:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    owner = native_request(
        player="owner",
        leader_sheet="000004078",
        bodyguard=None,
        attached=False,
        extra_units=(native_selection("000004089", "blades"),),
    )
    owner = replace(
        owner,
        battle_size=BattleSize.STRIKE_FORCE,
        detachment_selection=replace(
            owner.detachment_selection,
            detachment_ids=("court-of-the-phoenician", "spectacle-of-slaughter"),
        ),
    )
    opponent = replace(
        native_request(player="opponent", leader_sheet="000004078", bodyguard=None, attached=False),
        battle_size=BattleSize.STRIKE_FORCE,
    )
    config = GameConfig(
        game_id="court-spectacle-detachment-admission",
        private_rng_seed=fixture_private_rng_seed("court-spectacle-detachment-admission"),
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        army_catalog=package.army_catalog,
        army_muster_requests=(owner, opponent),
        player_ids=("owner", "opponent"),
        turn_order=("owner", "opponent"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down"),
        model_geometries=package.model_geometries,
    )

    bundle = build_runtime_content_bundle(config)
    restored_bundle = build_runtime_content_bundle(GameConfig.from_payload(config.to_payload()))
    assert restored_bundle.activation.to_payload() == bundle.activation.to_payload()

    court_ids = {
        record.definition.stratagem_id
        for record in court_stratagems.runtime_contribution().stratagem_records
    }
    spectacle_ids = {
        record.definition.stratagem_id
        for record in spectacle_stratagems.runtime_contribution().stratagem_records
    }
    for player_id, expected_ids in (("owner", court_ids | spectacle_ids), ("opponent", court_ids)):
        index = bundle.stratagem_indexes_by_player_id[player_id]
        restored_index = restored_bundle.stratagem_indexes_by_player_id[player_id]
        assert restored_index.all_records() == index.all_records()
        records = tuple(
            record
            for record in index.all_records()
            if record.detachment_id in {"court-of-the-phoenician", "spectacle-of-slaughter"}
        )
        assert {record.definition.stratagem_id for record in records} == expected_ids
        (prideful,) = (
            record
            for record in records
            if record.definition.stratagem_id == court_stratagems.PRIDEFUL_SUPERIORITY_ID
        )
        assert prideful.definition.command_point_cost == 2
