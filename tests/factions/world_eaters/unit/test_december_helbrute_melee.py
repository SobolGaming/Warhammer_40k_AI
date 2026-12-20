"""December Helbrute melee replacements. One choice per printed source weapon."""

from dataclasses import replace

import pytest

from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters import devoted
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_helbrute_v1008 as source,
)


def _swap(slot: str, key: str) -> WargearSelection:
    return WargearSelection(slot + ":replace:" + key, "000002632:helbrute", (key,))


@pytest.mark.parametrize("name", ["berzerkers", "vehicle-zerkers"])
def test_helbrute_melee_replacements(name: str) -> None:
    catalog, geometry = prices.roster_catalog(name, detachment_id="berzerker-warband")
    uid = "000002632"
    kharn = "000002622:kharn-the-betrayer-epic-hero"
    (page,) = source.source_audit().observations
    lines = page.operative_text.splitlines()
    start = lines.index("Helbrute fist")
    assert lines[start : start + 18] == [
        "Helbrute fist",
        "6",
        "3+",
        "12",
        "-2",
        "3",
        "Helbrute hammer",
        "6",
        "4+",
        "14",
        "-3",
        "D6+1",
        "Power scourge",
        "10",
        "3+",
        "7",
        "-1",
        "2",
    ]
    assert any(
        line.startswith("This model\u2019s multi-melta can be replaced")
        and line.endswith("◦ 1 Helbrute fist")
        for line in lines
    )
    assert (
        "This model\u2019s missile launcher can be replaced with one of the following: "
        "◦ 1 Helbrute fist ◦ 1 Helbrute hammer ◦ 1 power scourge"
    ) in lines

    def request(*options: WargearSelection) -> ArmyMusterRequest:
        choices = (
            UnitMusterSelection("kharn", "000002622", (ModelProfileSelection(kharn, 1),)),
            UnitMusterSelection(
                "walker",
                uid,
                (ModelProfileSelection(uid + ":helbrute", 1),),
                wargear_selections=options,
            ),
        )
        req = ArmyMusterRequest(
            army_id="side",
            player_id="owner",
            catalog_id=catalog.catalog_id,
            source_package_id=catalog.source_package_id,
            ruleset_id=catalog.ruleset_id,
            detachment_selection=DetachmentSelection("world-eaters", ("berzerker-warband",)),
            force_disposition_id="purge-the-foe",
            unit_selections=choices,
            warlord_selection=WarlordSelection(kharn, 1, "kharn", "fixture:warlord"),
            battle_size=BattleSize.STRIKE_FORCE,
            roster_legality_required=True,
        )
        cost = calculate_mfm_army_points(catalog=catalog, request=req)
        assert {x.unit_selection_id: x.points for x in cost.roster_unit_point_values()} == {
            "kharn": 115,
            "walker": 120,
        }
        return replace(
            req,
            unit_points=cost.roster_unit_point_values(),
            points_source_package_id=prices.source_package().source_package_id,
        )

    left = _swap(source.MELTA, source.FIST)
    fist = _swap(source.LAUNCHER, source.FIST)
    hammer = _swap(source.LAUNCHER, source.HAMMER)
    scourge = _swap(source.LAUNCHER, source.SCOURGE)
    expected = {
        source.FIST: (6, 3, 12, -2, 3, None),
        source.HAMMER: (6, 4, 14, -3, None, DiceExpression(1, 6, 1)),
        source.SCOURGE: (10, 3, 7, -1, 2, None),
    }
    single = muster_army(catalog=catalog, request=request(left), model_geometries=geometry)
    assert not devoted.bindings((single,))
    for right in (fist, hammer, scourge):
        army = muster_army(catalog=catalog, request=request(left, right), model_geometries=geometry)
        assert army.roster_legality_report.is_legal
        (binding,) = devoted.bindings((army,))
        assert binding.source_id == "000002632:devoted-to-destruction"
        (actor,) = army.source_unit_by_id("side:walker").own_models
        assert actor.is_alive
        assert sorted(actor.wargear_ids) == sorted(
            (uid + ":close-combat-weapon", source.FIST, right.wargear_ids[0])
        )
        weapons = equipped_weapon_profile_instances_for_model(model=actor, army_catalog=catalog)
        assert len(weapons) == 3
        assert len({w.weapon_instance_id for w in weapons}) == 3
        for item in weapons:
            key = item.weapon_instance.wargear_id
            if key == uid + ":close-combat-weapon":
                continue
            p = item.weapon_profile
            assert source.SHEET in p.source_ids
            assert p.profile_id == key + ":standard"
            assert (
                p.attack_profile.fixed_attacks,
                p.skill.final,
                p.strength.final,
                p.armor_penetration.final,
                p.damage_profile.fixed_damage,
                p.damage_profile.dice_expression,
            ) == expected[key]
    for illegal in (
        (hammer, scourge),
        (left, fist, hammer),
        (replace(left, selection_count=2),),
        (replace(left, wargear_ids=(source.HAMMER,)),),
    ):
        with pytest.raises(ArmyPointsError, match="invalid wargear selections") as err:
            request(*illegal)
        assert isinstance(err.value.__cause__, ListValidationError)
    with pytest.raises(ListValidationError, match="option_ids must be unique"):
        request(hammer, hammer)
