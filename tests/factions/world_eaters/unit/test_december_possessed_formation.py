"""Lord of the Eightbound gives the selected Slaughterbound two separate Core grants."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import ArmyDefinition, ArmyMusteringError, muster_army
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_from_armies
from warhammer40k_core.engine.unit_abilities import (
    scouts_ability_descriptors_for_unit,
    scouts_distance_inches_from_descriptor,
    unit_has_deep_strike,
)
from warhammer40k_core.engine.while_leading_rule_effects import rules_unit_has_deep_strike
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize("guard", ["eightbound-1", "exalted-eightbound-1"])
def test_possessed_formation_grants_stay_on_the_selected_leader(guard: str) -> None:
    name = "berzerkers"
    catalog, geometry = prices.roster_catalog(name)
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    # Replace the unenhanced Forgefiend with a second Slaughterbound as a detached control.
    units = {u.selection.unit_selection_id: u for u in original.units}
    leader = units["slaughterbound"]
    removed = units.pop("forgefiend-2")
    units["solo"] = replace(leader, selection=replace(leader.selection, unit_selection_id="solo"))
    retained = tuple(
        a
        for a in original.attachment_declarations
        if a.source_unit_selection_id != "slaughterbound"
    )

    def build(target: str) -> ArmyDefinition:
        roster = replace(
            original,
            units=tuple(units.values()),
            declared_total_points=original.declared_total_points
            - removed.declared_points
            + leader.declared_points,
            attachment_declarations=(*retained, AttachmentDeclaration("slaughterbound", target)),
        )
        request = army_muster_request_from_player_army_list(
            army_list=roster, catalog=catalog, army_id="side", player_id="owner"
        )
        return muster_army(catalog=catalog, request=request, model_geometries=geometry)

    army = build(guard)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    joined = restored.source_unit_by_id("side:slaughterbound")
    solo = restored.source_unit_by_id("side:solo")
    assert joined.datasheet_id == solo.datasheet_id
    assert not unit_has_deep_strike(solo)
    assert scouts_ability_descriptors_for_unit(solo) == ()
    assert unit_has_deep_strike(joined)
    (scout,) = scouts_ability_descriptors_for_unit(joined)
    assert scouts_distance_inches_from_descriptor(scout) == 6
    (deep,) = tuple(a for a in joined.datasheet_abilities if a.name == "Deep Strike")
    assert (
        deep.source_id
        == scout.source_id
        == "40k.app:world-eaters:slaughterbound:lord-of-the-eightbound"
    )
    body = restored.source_unit_by_id("side:" + guard)
    twin = restored.source_unit_by_id("side:" + guard.removesuffix("-1") + "-2")
    assert body.datasheet_abilities == twin.datasheet_abilities
    exalted = guard.startswith("exalted-")
    assert unit_has_deep_strike(body) is exalted
    assert bool(scouts_ability_descriptors_for_unit(body)) is not exalted
    view = rules_unit_view_from_armies(armies=(restored,), unit_instance_id=joined.unit_instance_id)
    assert view.unit_instance_id == "attached-unit:side:" + guard
    assert rules_unit_has_deep_strike(view) is exalted
    with pytest.raises(ArmyMusteringError, match="bodyguard datasheet is not allowed"):
        build("jakhals")
