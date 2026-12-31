"""December Court formations bind repeated upgrades and Leaders to physical selections."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(
    ("blades", "exultant", "sorcerer", "first", "second"),
    [
        (
            "flawless-blades-lucius",
            "infractors",
            "tormentors",
            "noise-marines-1",
            "noise-marines-2",
        ),
        ("flawless-blades-2", "tormentors", "infractors", "noise-marines-2", "chaos-terminators"),
        (
            "flawless-blades-2",
            "infractors",
            "noise-marines-1",
            "chaos-terminators",
            "noise-marines-2",
        ),
    ],
)
def test_court_leader_ownership(
    blades: str, exultant: str, sorcerer: str, first: str, second: str
) -> None:
    name = "court-of-slaughter"
    catalog, geometry = prices.roster_catalog(name)
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    # Trade the Maulerfiend and three unenhanced Blades for a Sorcerer and five Terminators.
    units = (
        *(
            u
            for u in original.units
            if u.selection.unit_selection_id not in {"maulerfiend", "flawless-blades-3"}
        ),
        PlayerArmyListUnit(
            UnitMusterSelection(
                "sorcerer", "000004085", (ModelProfileSelection("000004085:sorcerer", 1),)
            ),
            55,
        ),
        PlayerArmyListUnit(
            UnitMusterSelection(
                "chaos-terminators",
                "000004081",
                (
                    ModelProfileSelection("000004081:chaos-terminators", 4),
                    ModelProfileSelection("000004081:terminator-champion", 1),
                ),
            ),
            155,
        ),
    )
    links = {
        "lucius": blades,
        "lord-exultant": exultant,
        "sorcerer": sorcerer,
        "lord-kakophonist-1": first,
        "lord-kakophonist-2": second,
    }
    declarations = tuple(AttachmentDeclaration(k, v) for k, v in links.items())

    def build(attachments: tuple[AttachmentDeclaration, ...]) -> ArmyDefinition:
        value = replace(
            original, units=units, declared_total_points=1995, attachment_declarations=attachments
        )
        request = army_muster_request_from_player_army_list(
            army_list=value, catalog=catalog, army_id="court", player_id="owner"
        )
        quote = calculate_mfm_army_points(catalog=catalog, request=request)
        assert quote.total_points == 1995
        assert quote.matches_roster_points(request)
        return muster_army(catalog=catalog, request=request, model_geometries=geometry)

    army = build(declarations)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    assert {
        u.leader_unit_instance_ids: u.bodyguard_unit_instance_id for u in restored.attached_units
    } == {("court:" + leader,): "court:" + target for leader, target in links.items()}

    # Eager Patrons is bought twice. Moving Lucius must not move either physical bearer.
    bearers = assigned_enhancement_bearer_model_ids(restored, enhancement_id="000010900003")
    assert len(bearers) == 2
    assert set(bearers) == {
        restored.source_unit_by_id("court:" + key).own_models[0].model_instance_id
        for key in ("flawless-blades-lucius", "flawless-blades-2")
    }
    assert (
        assigned_enhancement_bearer_model_ids(restored, enhancement_id="000010654002")
        == restored.source_unit_by_id("court:lord-exultant").own_model_ids()
    )

    # The other Blades are eligible but Lucius cannot lead both.
    other = "flawless-blades-2" if blades == "flawless-blades-lucius" else "flawless-blades-lucius"
    with pytest.raises(ArmyMusteringError, match="unique source unit IDs"):
        build((*declarations, AttachmentDeclaration("lucius", other)))
    with pytest.raises(ArmyMusteringError, match="exceeds one Leader"):
        build((*declarations[:-1], AttachmentDeclaration("lord-kakophonist-2", first)))
    # Exchange two recipients without duplicating either source or destination.
    wrong = {**links, "lucius": sorcerer, "sorcerer": blades}
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        build(tuple(AttachmentDeclaration(k, v) for k, v in wrong.items()))
