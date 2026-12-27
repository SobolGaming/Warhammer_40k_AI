"""Unit equipment must be validated independently of unrelated formations."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection


@pytest.mark.parametrize("attached", [False, True])
def test_wraithblade_equipment_is_a_unit_selection(attached: bool) -> None:
    package = current_tournament_muster("anvanth-11th", army_id="private", player_id="player-a")
    original = package.request
    assert original.attachment_declarations
    [unit] = [u for u in original.unit_selections if u.datasheet_id == "000000598"]
    [pair] = unit.wargear_selections
    assert set(pair.wargear_ids) == {"000000598:ghostaxe", "000000598:forceshield"}
    for gear in ((pair,), (), *((replace(pair, wargear_ids=(g,)),) for g in pair.wargear_ids)):
        request = replace(
            original,
            unit_selections=tuple(
                replace(u, wargear_selections=gear) if u == unit else u
                for u in original.unit_selections
            ),
            attachment_declarations=original.attachment_declarations if attached else (),
        )
        report = validate_roster_legality(
            catalog=package.catalog, request=request, model_geometries=package.model_geometries
        )
        if not gear or gear == (pair,):
            assert report.is_legal
            army = muster_army(
                catalog=package.catalog, request=request, model_geometries=package.model_geometries
            )
            assert army.roster_legality_report == report
            models = army.unit_by_id(f"{request.army_id}:{unit.unit_selection_id}").own_models
            expected = set(pair.wargear_ids) if gear else {"000000598:ghostswords"}
            assert len(models) == 5
            assert all(set(model.wargear_ids) == expected for model in models)
        else:
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                muster_army(
                    catalog=package.catalog,
                    request=request,
                    model_geometries=package.model_geometries,
                )
            assert [(v.violation_code, v.unit_selection_id) for v in report.violations] == [
                ("unit_selection_invalid", unit.unit_selection_id)
            ]

    # Two individually legal exchanges cannot spend the same physical pistol.
    [autarch] = [u for u in original.unit_selections if u.datasheet_id == "000002759"]
    assert not autarch.wargear_selections
    choices = tuple(
        WargearSelection(
            f"000002759:shuriken-pistol-{weapon}:option-1",
            "000002759:autarch-wayleaper",
            (f"000002759:{weapon}",),
            bearer_assignments=(WargearBearerAssignment(f"000002759:{weapon}", 1, 1),),
        )
        for weapon in ("death-spinner", "dragon-fusion-gun")
    )
    for picks in ((choices[0],), (choices[1],), choices):
        request = replace(
            original,
            unit_selections=tuple(
                replace(u, wargear_selections=picks) if u == autarch else u
                for u in original.unit_selections
            ),
            attachment_declarations=original.attachment_declarations if attached else (),
        )
        report = validate_roster_legality(
            catalog=package.catalog, request=request, model_geometries=package.model_geometries
        )
        if len(picks) == 1:
            assert report.is_legal
            army = muster_army(
                catalog=package.catalog, request=request, model_geometries=package.model_geometries
            )
            [bearer] = army.unit_by_id(f"{request.army_id}:{autarch.unit_selection_id}").own_models
            assert picks[0].wargear_ids[0] in bearer.wargear_ids
            assert "000002759:shuriken-pistol" not in bearer.wargear_ids
        else:
            assert not report.is_legal
            [violation] = [
                v for v in report.violations if v.violation_code == "unit_selection_invalid"
            ]
            assert violation.unit_selection_id == autarch.unit_selection_id
            assert "exceeds the model's effect capacity" in violation.message
            assert all(
                v.violation_code != "attachment_declaration_invalid" for v in report.violations
            )
            with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
                muster_army(
                    catalog=package.catalog,
                    request=request,
                    model_geometries=package.model_geometries,
                )
