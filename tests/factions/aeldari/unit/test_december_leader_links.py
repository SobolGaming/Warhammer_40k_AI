"""Anvanth Leaders retain their own December grants across changes of bodyguard."""

from dataclasses import replace

import pytest

from warhammer40k_core.core.attachment_eligibility import AttachmentRole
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
    ("wayleaper", "lhykhis", "kharseth", "invalid"),
    [
        (
            "warp-spiders-1",
            "warp-spiders-2",
            "corsair-voidreavers-1",
            {"lhykhis": "swooping-hawks"},
        ),
        ("warp-spiders-2", "warp-spiders-1", "corsair-voidscarred", {"kharseth": "swooping-hawks"}),
        (
            "swooping-hawks",
            "warp-spiders-2",
            "corsair-voidreavers-2",
            {"autarch-wayleaper": "corsair-voidreavers-1"},
        ),
    ],
)
def test_anvanth_leader_grants(
    wayleaper: str, lhykhis: str, kharseth: str, invalid: dict[str, str]
) -> None:
    name = "anvanth-11th"
    catalog, geometry = prices.roster_catalog(name)
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    # Keep the original enhanced Corsairs even when Kharseth moves to the Voidscarred.
    voidscarred = PlayerArmyListUnit(
        UnitMusterSelection(
            "corsair-voidscarred",
            "000002532",
            (
                ModelProfileSelection("000002532:corsair-voidscarred", 4),
                ModelProfileSelection("000002532:voidscarred-felarch", 1),
            ),
        ),
        70,
    )
    units = (*original.units, voidscarred)
    ledger = prices.source_package().faction_by_id("aeldari")
    stock = {u.selection.unit_selection_id: u.selection.datasheet_id for u in units}
    recipients = {
        "warp-spiders": stock["warp-spiders-1"],
        "swooping-hawks": stock["swooping-hawks"],
        "corsair-voidreavers": stock["corsair-voidreavers-1"],
        "corsair-voidscarred": stock["corsair-voidscarred"],
    }
    links = {"autarch-wayleaper": wayleaper, "lhykhis": lhykhis, "kharseth": kharseth}
    for leader in links:
        sheet = catalog.datasheet_by_id(stock[leader])
        allowance = ledger.unit_by_id(leader).leader_allowance
        assert allowance is not None
        (grant,) = (g for g in sheet.attachment_eligibilities if g.role is AttachmentRole.LEADER)
        assert all(allowance.source_id in target.source_ids for target in grant.targets)
        assert {target.bodyguard_datasheet_id for target in grant.targets} == {
            recipients[key] for key in prices.matched_play_bodyguard_ids(allowance)
        }

    def build(assignments: dict[str, str]) -> ArmyDefinition:
        roster = replace(
            original,
            units=units,
            declared_total_points=1985,
            attachment_declarations=tuple(
                AttachmentDeclaration(k, v) for k, v in assignments.items()
            ),
        )
        req = army_muster_request_from_player_army_list(
            army_list=roster, catalog=catalog, army_id="side", player_id="owner"
        )
        quote = calculate_mfm_army_points(catalog=catalog, request=req)
        assert quote.total_points == 1985
        assert quote.matches_roster_points(req)
        return muster_army(catalog=catalog, request=req, model_geometries=geometry)

    army = build(links)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    assert {
        u.leader_unit_instance_ids: u.bodyguard_unit_instance_id for u in restored.attached_units
    } == {("side:" + key,): "side:" + target for key, target in links.items()}
    with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
        build({**links, "autarch-wayleaper": lhykhis})
    # Isolate a different forbidden edge in each row while retaining three distinct squads.
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        build({**links, **invalid})
