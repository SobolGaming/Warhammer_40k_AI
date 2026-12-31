"""December Daemon squads keep icons and instruments on separate physical models."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_NAME = "monster-mash"
_PAIRS = [
    ("bloodletters", "blue-horrors", "000002583", 10, 115),
    ("daemonettes", "flamers", "000001125", 6, 130),
    ("plaguebearers", "beasts-of-nurgle", "000001134", 2, 150),
    ("bloodcrushers", "hellflayers", "000001144", 2, 160),
]


def _request(squad: str, partner: str, sheet_id: str, count: int, points: int) -> ArmyMusterRequest:
    catalog, _ = prices.roster_catalog(_NAME)
    original = player_army_list_from_json_bytes(prices.roster_bytes(_NAME))
    (warlord,) = (u for u in original.units if u.selection.unit_selection_id == "belakor")
    source = original
    key = squad
    if squad == "bloodcrushers":
        source = player_army_list_from_json_bytes(
            prices.roster_bytes("cavalcade-shadow-bloodthirster")
        )
        key = "bloodcrushers-1"
    (unit,) = (u for u in source.units if u.selection.unit_selection_id == key)
    selection = unit.selection
    icon, instrument = selection.wargear_selections
    (regular,) = (
        p for p in selection.model_profile_selections if p.model_profile_id == icon.model_profile_id
    )
    # The final two eligible models carry the items, independently of profile order.
    assignments = tuple(
        replace(
            w,
            bearer_assignments=(
                WargearBearerAssignment(w.wargear_ids[0], regular.model_count - i, 1),
            ),
        )
        for i, w in enumerate((icon, instrument))
    )
    row = prices.roster_prices("chaos-daemons").faction_by_id("chaos-daemons").unit_by_id(squad)
    (cost,) = (
        r.points for r in row.cost_brackets[0].rows if r.model_count == regular.model_count + 1
    )
    equipped = PlayerArmyListUnit(
        replace(selection, unit_selection_id=squad, wargear_selections=assignments), cost
    )
    profiles = tuple(
        ModelProfileSelection(c.model_profile_id, c.max_models)
        for c in catalog.datasheet_by_id(sheet_id).composition
    )
    assert sum(p.model_count for p in profiles) == count
    second = PlayerArmyListUnit(UnitMusterSelection(partner, sheet_id, profiles), points)
    army = replace(
        original,
        units=(warlord, equipped, second),
        declared_total_points=warlord.declared_points + cost + points,
    )
    return army_muster_request_from_player_army_list(
        army_list=army, catalog=catalog, army_id="army-a", player_id="player-a"
    )


@pytest.mark.parametrize(("squad", "partner", "sheet_id", "count", "points"), _PAIRS)
def test_daemon_stock_and_distinct_bearers(
    squad: str, partner: str, sheet_id: str, count: int, points: int
) -> None:
    catalog, geometry = prices.roster_catalog(_NAME)
    request = _request(squad, partner, sheet_id, count, points)
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
    assert army.roster_legality_report.is_legal
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    warlord, selected, other = request.unit_selections
    icon, instrument = selected.wargear_selections
    unit = restored.source_unit_by_id("army-a:" + squad)
    eligible = [m for m in unit.own_models if m.model_profile_id == icon.model_profile_id]
    (champion,) = (m for m in unit.own_models if m.model_profile_id != icon.model_profile_id)
    for item, bearer in (("daemonic-icon", eligible[-1]), ("instrument-of-chaos", eligible[-2])):
        assert [m for m in unit.own_models if unit.datasheet_id + ":" + item in m.wargear_ids] == [
            bearer
        ]
    assert len(restored.source_unit_by_id("army-a:" + partner).own_models) == count
    (original,) = instrument.bearer_assignments
    for invalid in (
        replace(
            instrument,
            model_profile_id=champion.model_profile_id,
            bearer_assignments=(replace(original, model_ordinal=1),),
        ),
        replace(
            instrument, bearer_assignments=(replace(original, model_ordinal=len(eligible) + 1),)
        ),
        replace(instrument, bearer_assignments=(replace(original, model_ordinal=len(eligible)),)),
    ):
        bad = replace(selected, wargear_selections=(icon, invalid))
        # Cross-option conflicts are checked when physical models are assembled.
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
            muster_army(
                catalog=catalog,
                request=replace(request, unit_selections=(warlord, bad, other)),
                model_geometries=geometry,
            )
    first, *rest = other.model_profile_selections
    wrong = replace(
        other, model_profile_selections=(replace(first, model_count=first.model_count + 1), *rest)
    )
    with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
        calculate_mfm_army_points(
            catalog=catalog, request=replace(request, unit_selections=(warlord, selected, wrong))
        )
