"""December player-list variants against the two actual Vehicle Zerkers upgrades.

These are loadout checks on the source catalog. No alternate hull dimensions are assumed.
"""

from collections import Counter
from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection
from warhammer40k_core.engine.weapon_abilities import (
    blast_attack_bonus_for_profile,
    melta_damage_bonus,
    rapid_fire_attack_bonus,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

RAIDER = "000002634"
MAULER = "000002639"
LORD = "000002642"
CARDS = {
    RAIDER: (
        "chaos-land-raider",
        "c4105c4d299e7136137f65d4543c2d0a78a95e457dc04b70ae32a33861193b91",
    ),
    MAULER: ("maulerfiend", "be1b7c6e0b043d62691d0bb53908525110df10c3013af9016adb2e4ff1fe090f"),
    LORD: (
        "khorne-lord-of-skulls",
        "c073298e03be463c4b3cc7fe3fb9e65f4169cb247747ca28c49b5332786977de",
    ),
}


def _equip(uid: str, slot: str, gear: str) -> WargearSelection:
    item = uid + ":" + gear
    return WargearSelection(
        uid + ":" + slot,
        uid + ":" + CARDS[uid][0],
        (item,),
        bearer_assignments=(WargearBearerAssignment(item, 1, 1),),
    )


BOLTER = _equip(RAIDER, "equipment-choice:option-1", "combi-bolter")
COMBI = _equip(RAIDER, "equipment-choice:option-1", "combi-weapon")
HAVOC = _equip(RAIDER, "havoc-launcher:option-2", "havoc-launcher")
DAEMONGORE = _equip(LORD, "gorestorm-cannon-daemongore-cannon:option-1", "daemongore-cannon")
ICHOR = _equip(LORD, "gorestorm-cannon-ichor-cannon:option-1", "ichor-cannon")
SKULLHURLER = _equip(LORD, "skullhurler:option-2", "skullhurler")
CUTTERS = _equip(MAULER, "magma-cutters:option-1", "magma-cutter")


def _muster(
    raider: tuple[WargearSelection, ...] = (),
    lord: tuple[WargearSelection, ...] = (),
    mauler: tuple[WargearSelection, ...] = (),
) -> ArmyDefinition:
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    catalog, geometry = prices.roster_catalog("vehicle-zerkers")
    choices = {RAIDER: raider, LORD: lord, MAULER: mauler}
    variant = replace(
        base,
        army_list_id="we-december-variant",
        units=tuple(
            replace(
                unit,
                selection=replace(
                    unit.selection, wargear_selections=choices[unit.selection.datasheet_id]
                ),
            )
            if unit.selection.datasheet_id in choices
            else unit
            for unit in base.units
        ),
        provenance=replace(
            base.provenance, source_format="december-variant-test", game_result=None
        ),
    )
    request = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=variant, army_id="we", player_id="player-a"
    )
    assert request.roster_legality_required
    return muster_army(catalog=catalog, model_geometries=geometry, request=request)


def test_december_vehicle_loadouts_keep_prices_equipment_and_bearers() -> None:
    pages = {o.source_id: o for o in prices.vehicle_audit().observations}
    for slug, digest in CARDS.values():
        card = pages["faction-app:world-eaters:datasheet:" + slug]
        assert card.app_version == "1008"
        assert card.capture_sha256 == digest
    # Six combined lists cover each individual sheet's complete option matrix.
    # The two independent Raider slots and the two Lord slots may coexist.
    for combi, cannon in ((None, None), (BOLTER, DAEMONGORE), (COMBI, ICHOR)):
        for extra in (False, True):
            raider = (() if combi is None else (combi,)) + ((HAVOC,) if extra else ())
            lord = (() if cannon is None else (cannon,)) + ((SKULLHURLER,) if extra else ())
            cutters = extra
            army = _muster(raider, lord, (CUTTERS,) if cutters else ())
            assert army.roster_legality_report.is_legal
            assert sum(row.points for row in army.unit_points) == 1955
            assert {
                (row.enhancement_id, row.target_unit_selection_id, row.points)
                for row in army.enhancement_point_values
            } == {
                ("murder-forged-entity", "chaos-land-raider", 15),
                ("talons-of-butchery", "maulerfiend-1", 20),
            }
            equipped = {
                u.datasheet_id: Counter(u.own_models[0].wargear_ids)
                for u in army.units
                if u.datasheet_id in CARDS
            }
            assert equipped[RAIDER] == Counter(
                [
                    RAIDER + ":soulshatter-lascannon",
                    RAIDER + ":soulshatter-lascannon",
                    RAIDER + ":armoured-tracks",
                    RAIDER + ":twin-heavy-bolter",
                    *(choice.wargear_ids[0] for choice in raider),
                ]
            )
            assert equipped[LORD] == Counter(
                [
                    LORD + ":great-cleaver-of-khorne",
                    LORD + ":gorestorm-cannon" if cannon is None else cannon.wargear_ids[0],
                    LORD + (":skullhurler" if extra else ":hades-gatling-cannon"),
                ]
            )
            assert equipped[MAULER] == Counter(
                [
                    MAULER + ":maulerfiend-fists",
                    *([MAULER + ":magma-cutter"] * 2 if cutters else [MAULER + ":lasher-tendrils"]),
                ]
            )
            assert len(army.attached_units) == 1
            assert army.attached_units[0].leader_unit_instance_ids == ("we:kharn-the-betrayer",)


def test_december_vehicle_conflicting_replacements_rejected() -> None:
    with pytest.raises(ListValidationError, match="option_ids must be unique"):
        _muster(raider=(BOLTER, COMBI))
    both = replace(
        BOLTER,
        wargear_ids=BOLTER.wargear_ids + COMBI.wargear_ids,
        bearer_assignments=BOLTER.bearer_assignments + COMBI.bearer_assignments,
    )
    with pytest.raises(PlayerArmyListError, match="points could not be resolved"):
        _muster(raider=(both,))
    with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
        _muster(lord=(DAEMONGORE, ICHOR))
    with pytest.raises(ListValidationError, match="option_ids must be unique"):
        _muster(mauler=(CUTTERS, CUTTERS))


def test_december_vehicle_repeat_prices_and_stale_declared_costs() -> None:
    base = player_army_list_from_json_bytes(prices.roster_bytes("vehicle-zerkers"))
    catalog, geometry = prices.roster_catalog("vehicle-zerkers")
    (angron,) = (u for u in base.units if u.selection.unit_selection_id == "angron")
    for sheet, costs in ((RAIDER, (200, 200, 220)), (MAULER, (140, 140, 150)), (LORD, (505, 535))):
        (unit,) = (u for u in base.units if u.selection.datasheet_id == sheet)
        copies = tuple(
            replace(
                unit,
                selection=replace(unit.selection, unit_selection_id=f"vehicle-{i}"),
                declared_points=points,
            )
            for i, points in enumerate(costs, 1)
        )
        variant = replace(
            base,
            army_list_id="we-repeat-" + sheet,
            units=(angron, *copies),
            attachment_declarations=(),
            enhancement_assignments=(),
            detachment_selection=replace(base.detachment_selection, enhancement_ids=()),
            declared_total_points=350 + sum(costs),
            provenance=replace(
                base.provenance, source_format="december-variant-test", game_result=None
            ),
        )
        request = army_muster_request_from_player_army_list(
            catalog=catalog, army_list=variant, army_id="we", player_id="player-a"
        )
        army = muster_army(catalog=catalog, model_geometries=geometry, request=request)
        assert army.roster_legality_report.is_legal
        by_id = {line.unit_selection_id: line.points for line in army.unit_points}
        assert tuple(by_id[u.selection.unit_selection_id] for u in copies) == costs
        # Keep the declared total internally consistent, isolating the ordinal price check.
        stale = replace(
            variant,
            units=(angron, *copies[:-1], replace(copies[-1], declared_points=costs[0])),
            declared_total_points=350 + len(costs) * costs[0],
        )
        with pytest.raises(PlayerArmyListError, match="declared unit points do not match MFM"):
            army_muster_request_from_player_army_list(
                catalog=catalog, army_list=stale, army_id="we", player_id="player-a"
            )


def test_december_alternate_guns_retain_card_stats_and_range_bonuses() -> None:
    catalog, _ = prices.roster_catalog("vehicle-zerkers")
    pages = {o.source_id: o for o in prices.vehicle_audit().observations}
    profiles = {p.profile_id: p for w in catalog.wargear for p in w.weapon_profiles}
    for uid, weapon, rapid, melta, blast in (
        (RAIDER, "combi-bolter", 4, 0, 0),
        (RAIDER, "combi-weapon", 1, 0, 0),
        (RAIDER, "havoc-launcher", 0, 0, 1),
        (LORD, "daemongore-cannon", 3, 0, 1),
        (LORD, "ichor-cannon", 4, 0, 1),
        (LORD, "hades-gatling-cannon", 6, 0, 0),
        (MAULER, "magma-cutter", 1, 2, 0),
    ):
        p = profiles[f"{uid}:{weapon}:standard"]
        source = "faction-app:world-eaters:datasheet:" + CARDS[uid][0]
        assert source in p.source_ids
        card = pages[source]
        assert card.app_version == "1008"
        assert card.capture_sha256 == CARDS[uid][1]
        attacks = p.attack_profile
        damage = p.damage_profile
        stats = (
            f'{p.range_profile.distance_inches}"',
            attacks.dice_expression.canonical()
            if attacks.dice_expression
            else str(attacks.fixed_attacks),
            f"{p.skill.final}+",
            str(p.strength.final),
            str(p.armor_penetration.final),
            damage.dice_expression.canonical()
            if damage.dice_expression
            else str(damage.fixed_damage),
        )
        lines = card.operative_text.splitlines()
        start = lines.index(p.name) + 1
        end = lines.index(stats[0], start)
        assert tuple(lines[end : end + 6]) == stats
        tags = lines[start:end]
        assert [tag for tag in tags if tag.startswith("RAPID FIRE")] == (
            [f"RAPID FIRE {rapid}"] if rapid else []
        )
        assert [tag for tag in tags if tag.startswith("MELTA")] == (
            [f"MELTA {melta}"] if melta else []
        )
        assert ("BLAST" in tags) == bool(blast)
        assert rapid_fire_attack_bonus(p, target_within_half_range=True) == rapid
        assert rapid_fire_attack_bonus(p, target_within_half_range=False) == 0
        assert melta_damage_bonus(p, target_within_half_range=True) == melta
        assert melta_damage_bonus(p, target_within_half_range=False) == 0
        assert blast_attack_bonus_for_profile(p, target_model_count=4) == 0
        assert blast_attack_bonus_for_profile(p, target_model_count=5) == blast
