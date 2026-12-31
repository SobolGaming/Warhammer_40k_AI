"""December Warlord restrictions apply to the physical bearer across registered armies."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    ArmyMusteringError,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


@pytest.mark.parametrize(
    ("name", "bearer", "alternate"),
    [
        ("berzerkers", "angron", "kharn-the-betrayer"),
        ("court-of-slaughter", "fulgrim", "lucius"),
        ("monster-mash", "belakor", "kairos-fateweaver"),
        ("anvanth-11th", "autarch-wayleaper", "solitaire"),
    ],
)
def test_december_warlord_restriction_and_physical_bearer(
    name: str, bearer: str, alternate: str
) -> None:
    catalog, geometry = prices.roster_catalog(name)
    original = player_army_list_from_json_bytes(prices.roster_bytes(name))
    request = army_muster_request_from_player_army_list(
        army_list=original, catalog=catalog, army_id="side", player_id="owner"
    )
    assert request.roster_legality_required
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    selected = request.warlord_selection
    assert selected is not None
    assert selected.unit_selection_id == bearer
    army = muster_army(catalog=catalog, request=request, model_geometries=geometry)
    restored = ArmyDefinition.from_payload(army.to_payload())
    assert restored == army
    assert restored.roster_legality_report.is_legal
    (model,) = restored.source_unit_by_id("side:" + bearer).own_models
    assert "CHARACTER" in model.keywords
    assert model.model_profile_id == selected.model_profile_id
    assert [m for u in restored.units for m in u.own_models if "WARLORD" in m.keywords] == [model]
    (other,) = restored.source_unit_by_id("side:" + alternate).own_models
    assert "CHARACTER" in other.keywords
    reason = (
        {"warlord_forbidden", "warlord_faction_keyword_required"}
        if alternate == "solitaire"
        else {"supreme_commander_warlord_required"}
    )
    for choice, code in (
        (
            replace(selected, unit_selection_id=alternate, model_profile_id=other.model_profile_id),
            reason,
        ),
        (replace(selected, model_index=2), {"warlord_invalid_model_selection"}),
        (None, {"missing_warlord_selection"}),
    ):
        bad = replace(request, warlord_selection=choice)
        report = validate_roster_legality(catalog=catalog, request=bad, model_geometries=geometry)
        assert {v.violation_code for v in report.violations} == code
        with pytest.raises(ArmyMusteringError):
            muster_army(catalog=catalog, request=bad, model_geometries=geometry)
