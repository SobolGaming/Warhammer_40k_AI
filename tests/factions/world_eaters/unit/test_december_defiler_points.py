"""World Eaters Defiler under December v1008 and the v1.7 MFM."""

from collections import Counter
from dataclasses import replace
from typing import cast

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.catalog_rule_consumption import setup_charge_suppression
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListError,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_december_v1008 as december,
)

UID = december.WORLD_EATERS_DEFILER_ID
PROFILE = UID + ":defiler"


def _walker(key: str, points: int, *weapons: str) -> PlayerArmyListUnit:
    slots = ("heavy-baleflamer-", "heavy-missile-launcher-")
    return PlayerArmyListUnit(
        UnitMusterSelection(
            key,
            UID,
            (ModelProfileSelection(PROFILE, 1),),
            wargear_selections=tuple(
                WargearSelection(
                    option_id=f"{UID}:{slots[i]}{weapon}:option-{i + 3}",
                    model_profile_id=PROFILE,
                    wargear_ids=(UID + ":" + weapon,),
                )
                for i, weapon in enumerate(weapons)
            ),
        ),
        declared_points=points,
    )


def test_defiler_repeat_cost_and_both_paid_slots_in_ordinary_muster() -> None:
    named = current_tournament_muster("berzerkers", army_id="we", player_id="player-a")
    catalog = named.catalog
    # Check the executable charge variant, independently of whether a given
    # native 2D6 roll permits a move at the twelve-inch boundary.
    (ability,) = (
        a for a in catalog.datasheet_by_id(UID).abilities if a.ability_id == UID + ":unleash-wrath"
    )
    assert ability == december.bindings_from_source_package(prices.faction_package()).unleash_wrath
    (clause,) = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload)).clauses
    assert setup_charge_suppression(clause) is False
    sheet = catalog.datasheet_by_id(UID)
    (scuttling,) = (a for a in sheet.abilities if a.ability_id == UID + ":scuttling-walker")
    (damage,) = sheet.damaged_effects
    rule = RuleIR.from_payload(cast(RuleIRPayload, scuttling.rule_ir_payload))
    assert scuttling.source_id == rule.source_id == damage.source_id == december.DEFILER_SOURCE
    assert rule.rule_id == december.DEFILER_SOURCE + ":scuttling-walker"
    assert rule.is_supported
    assert rule.normalized_text == scuttling.effect_description
    assert (damage.wounds_min, damage.wounds_max, damage.modifier) == (1, 6, -1)
    roster = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    omitted = {
        "eightbound-1",
        "eightbound-2",
        "exalted-eightbound-2",
        "forgefiend-1",
        "forgefiend-2",
    }
    kept = tuple(u for u in roster.units if u.selection.unit_selection_id not in omitted)
    stock = _walker("stock", 270)
    las = "hades-lascannon"
    reaper = "heavy-reaper-autocannon"
    for first, second, extra_a, extra_b in (
        (stock, _walker("second", 335, las, reaper), 0, 25),
        (_walker("first", 290, las, las), _walker("second", 340, reaper, reaper), 20, 30),
    ):
        variant = replace(
            roster,
            army_list_id="defiler-berzerkers",
            units=(*kept, first, second),
            declared_total_points=1875 + extra_a + extra_b,
        )
        req = army_muster_request_from_player_army_list(
            catalog=catalog,
            army_list=variant,
            army_id="we",
            player_id="player-a",
        )
        calc = calculate_mfm_army_points(
            catalog=catalog, request=req, source_package=prices.source_package()
        )
        assert [
            (r.unit_number, r.base_points, r.wargear_points)
            for r in calc.unit_lines
            if r.datasheet_id == UID
        ] == [(1, 270, extra_a), (2, 310, extra_b)]
        army = muster_army(catalog=catalog, model_geometries=named.model_geometries, request=req)
        assert army.roster_legality_report.is_legal
        assert (
            sum(r.points for r in army.unit_points)
            == calc.total_points
            == variant.declared_total_points
        )
        restored = ArmyDefinition.from_payload(army.to_payload())
        assert restored.to_payload() == army.to_payload()
        assert restored.dedicated_transport_manifests == roster.dedicated_transport_manifests
        for unit in (first, second):
            walker = restored.unit_by_id("we:" + unit.selection.unit_selection_id)
            (model,) = walker.own_models
            expected = Counter(
                w for option in unit.selection.wargear_selections for w in option.wargear_ids
            )
            gear = Counter(model.wargear_ids)
            assert gear[UID + ":excruciator-cannon"] == 2
            for slug in (las, reaper):
                assert gear[UID + ":" + slug] == expected[UID + ":" + slug]
            assert not any(
                a.ability_id.endswith(":strategic-commander") for a in walker.datasheet_abilities
            )
    for invalid, reason in (
        (_walker("second", 295, las, reaper), "declared unit points do not match MFM"),
        (_walker("second", 310, las, reaper), "declared unit points do not match MFM"),
        (
            _walker("second", 310, "electroscourge", "electroscourge"),
            "points could not be resolved",
        ),
    ):
        assert invalid.declared_points is not None
        with pytest.raises(
            PlayerArmyListError,
            match=reason,
        ):
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_id="we",
                player_id="player-a",
                army_list=replace(
                    roster,
                    units=(*kept, stock, invalid),
                    declared_total_points=1565 + invalid.declared_points,
                ),
            )
