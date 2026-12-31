"""Shadow Legion allies retain separate physical Leaders and CHARACTER models."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(
    ("first", "second", "left", "right", "total"),
    [
        ("dark-commune", "cultist-firebrand", "cultist-mob", "accursed-cultists", 665),
        ("dark-commune", "cultist-firebrand", "accursed-cultists", "cultist-mob", 665),
        (
            "traitor-enforcer",
            "chaos-lord-with-jump-pack",
            "traitor-guardsmen-squad",
            "raptors",
            705,
        ),
        (
            "chaos-lord-in-terminator-armour",
            "sorcerer-in-terminator-armour",
            "chaos-terminator-squad",
            "chaos-terminator-squad",
            935,
        ),
    ],
)
def test_thrall_formation_ownership(
    first: str, second: str, left: str, right: str, total: int
) -> None:
    name = "cavalcade-shadow-bloodthirster"
    base = player_army_list_from_json_bytes(prices.roster_bytes(name))
    catalog, geometry = prices.roster_catalog(name)
    ledger = prices.roster_prices("chaos-space-marines").faction_by_id("chaos-space-marines")
    (warlord,) = (u for u in base.units if u.selection.unit_selection_id == "belakor")

    def stock(slug: str, selection_id: str) -> PlayerArmyListUnit:
        sheet = catalog.datasheet_by_id("csm-v1008:" + slug)
        profiles = tuple(
            ModelProfileSelection(c.model_profile_id, c.min_models) for c in sheet.composition
        )
        row = ledger.unit_by_id(slug).cost_brackets[0].rows[0]
        assert row.model_count == sum(p.model_count for p in profiles)
        return PlayerArmyListUnit(
            UnitMusterSelection(selection_id, sheet.datasheet_id, profiles), row.points
        )

    units = (
        warlord,
        stock(first, first),
        stock(second, second),
        stock(left, "left"),
        stock(right, "right"),
    )

    def build(a: str, b: str) -> ArmyDefinition:
        roster = replace(
            base,
            units=units,
            declared_total_points=total,
            detachment_selection=replace(base.detachment_selection, enhancement_ids=()),
            enhancement_assignments=(),
            attachment_declarations=(
                AttachmentDeclaration(first, a),
                AttachmentDeclaration(second, b),
            ),
        )
        request = army_muster_request_from_player_army_list(
            army_list=roster, catalog=catalog, army_id="allies", player_id="owner"
        )
        quote = calculate_mfm_army_points(catalog=catalog, request=request)
        assert quote.total_points == total
        assert quote.matches_roster_points(request)
        return muster_army(catalog=catalog, request=request, model_geometries=geometry)

    army = build("left", "right")
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    assert {
        f.bodyguard_unit_instance_id: f.leader_unit_instance_ids for f in restored.attached_units
    } == {"allies:left": ("allies:" + first,), "allies:right": ("allies:" + second,)}
    for key in (first, second):
        leader = restored.source_unit_by_id("allies:" + key)
        # Only the Demagogue or Enforcer is a CHARACTER within a multi-model Leader.
        assert len(leader.own_models) == {"dark-commune": 5, "traitor-enforcer": 2}.get(key, 1)
        (character,) = (m for m in leader.own_models if "CHARACTER" in m.keywords)
        profile = "cult-demagogue" if key == "dark-commune" else key
        assert character.model_profile_id == f"csm-v1008:{key}:{profile}"
    if first == "traitor-enforcer":
        with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
            build("right", "left")
    else:
        with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
            build("left", "left")
