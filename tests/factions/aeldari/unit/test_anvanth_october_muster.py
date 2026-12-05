"""Native mustering of the original Anvanth export under the frozen October MFM."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tests.factions.aeldari.anvanth_v995 import (
    ROSTER_PATH,
    october_muster_request,
    pinned_anvanth,
)
from warhammer40k_core.engine.army_mustering import (
    ArmyDefinition,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.player_army_list import load_player_army_list
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_10,
)

_OCTOBER_POINT_CHANGES = {
    "kharseth": (85, 80),
    "solitaire": (115, 105),
    "fire-dragons": (120, 110),
    "night-spinner": (170, 165),
    "shroud-runners-2": (190, 180),
}


@pytest.mark.parametrize("player_id", ["player-a", "player-b"])
def test_anvanth_strictly_musters_with_october_points(player_id: str) -> None:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    historical = load_player_army_list(ROSTER_PATH)
    catalog, repriced = pinned_anvanth(package.army_catalog)
    assert historical.provenance.data_version == "v925"
    assert historical.declared_total_points == 1995
    assert historical.provenance.points_source_package_id == "gw-11e-mfm-2026-07"
    assert mfm_2026_10.SOURCE_VERSION == "v1.6"
    assert repriced.declared_total_points == 1955

    assert repriced.detachment_selection == historical.detachment_selection
    assert repriced.attachment_declarations == historical.attachment_declarations
    assert repriced.warlord_selection == historical.warlord_selection
    assert tuple(row.selection for row in repriced.units) == tuple(
        row.selection for row in historical.units
    )
    assert {
        before.selection.unit_selection_id: (before.declared_points, after.declared_points)
        for before, after in zip(historical.units, repriced.units, strict=True)
        if before.declared_points != after.declared_points
    } == _OCTOBER_POINT_CHANGES
    assert tuple(
        (row.enhancement_id, row.target_unit_selection_id, row.model_profile_id, row.model_index)
        for row in repriced.enhancement_assignments
    ) == tuple(
        (row.enhancement_id, row.target_unit_selection_id, row.model_profile_id, row.model_index)
        for row in historical.enhancement_assignments
    )

    request = october_muster_request(
        catalog, repriced, army_id=f"anvanth-{player_id}", player_id=player_id
    )
    army = muster_army(catalog=catalog, request=request, model_geometries=package.model_geometries)
    assert request.roster_legality_required
    assert army.roster_legality_report.is_legal
    assert len(army.units) == 18
    assert sum(len(unit.own_models) for unit in army.units) == 62
    assert len(army.attached_units) == 3
    assert sum(record.points for record in army.unit_points) == 1900
    assert {record.enhancement_id: record.points for record in army.enhancement_point_values} == {
        "aeldari:path-of-the-outcast:assassins-eye-upgrade": 15,
        "voidstone": 15,
        "webway-pathstone": 25,
    }
    assert ArmyDefinition.from_payload(army.to_payload()) == army


@pytest.mark.parametrize(
    ("upgrade", "unit_id", "legal"),
    [
        ("assassins-eye", "rangers-1", True),
        ("assassins-eye", "shroud-runners-2", True),
        ("assassins-eye", "wraithblades", False),
        ("camouflaged-snipers", "rangers-2", True),
        ("camouflaged-snipers", "shroud-runners-1", False),
    ],
)
def test_outcast_upgrade_native_bearer_eligibility(upgrade: str, unit_id: str, legal: bool) -> None:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog, repriced = pinned_anvanth(package.army_catalog)
    request = october_muster_request(catalog, repriced, army_id="anvanth", player_id="player-a")
    current_id = "aeldari:path-of-the-outcast:assassins-eye-upgrade"
    upgrade_id = f"aeldari:path-of-the-outcast:{upgrade}-upgrade"
    (enhancement,) = (row for row in catalog.enhancements if row.enhancement_id == upgrade_id)
    assert enhancement.points is not None
    (selection,) = (row for row in request.unit_selections if row.unit_selection_id == unit_id)
    request = replace(
        request,
        detachment_selection=replace(
            request.detachment_selection,
            enhancement_ids=tuple(
                upgrade_id if value == current_id else value
                for value in request.detachment_selection.enhancement_ids
            ),
        ),
        enhancement_assignments=tuple(
            replace(
                row,
                enhancement_id=upgrade_id,
                target_unit_selection_id=unit_id,
                model_profile_id=selection.model_profile_selections[-1].model_profile_id,
                model_index=1,
                source_id=enhancement.source_id,
            )
            if row.enhancement_id == current_id
            else row
            for row in request.enhancement_assignments
        ),
        enhancement_point_values=tuple(
            replace(
                row,
                enhancement_id=upgrade_id,
                target_unit_selection_id=unit_id,
                points=enhancement.points,
                source_id=enhancement.source_id,
            )
            if row.enhancement_id == current_id
            else row
            for row in request.enhancement_point_values
        ),
    )
    report = validate_roster_legality(
        catalog=catalog, request=request, model_geometries=package.model_geometries
    )
    assert report.is_legal is legal
    if not legal:
        (violation,) = report.violations
        assert violation.violation_code == "enhancement_target_unit_keyword_required"
        assert violation.unit_selection_id == unit_id
        assert violation.source_id == enhancement.source_id
