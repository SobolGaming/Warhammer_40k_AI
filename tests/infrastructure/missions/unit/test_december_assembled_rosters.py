"""December roster witnesses verify legal stock selection independently of fieldability."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_DATA = Path(__file__).parents[3] / "data" / "december-assembled-rosters.json"


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def test_assembled_roster_inventory() -> None:
    raw = _DATA.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f48eeb95112258795836b7446aa3a7d8003122f694cb402bc489f7241960fae1"
    )
    data = json.loads(raw)
    assert data["version"] == 1
    sheets = data["sheets"]
    lists = data["lists"]
    assert len(lists) == 56
    assert sum(row["request"] is None for row in lists.values()) == 6
    assert len({v[0] for v in sheets.values()}) == len(sheets) == 107
    assert {route for row in lists.values() for route in row["sheets"]} == set(sheets)
    assert sum(row["physical"] for row in lists.values()) == 494
    assert sum(name in sheets for name in lists) == 24


@pytest.mark.parametrize("name", sorted(json.loads(_DATA.read_bytes())["lists"]))
def test_assembled_roster(name: str) -> None:
    data = json.loads(_DATA.read_bytes())
    row = data["lists"][name]
    sheets = data["sheets"]
    roster, _, detachment = row["catalog"].partition("/")
    catalog, geometries = prices.roster_catalog(roster, detachment_id=detachment or None)
    if row["request"] is None:
        request = current_tournament_muster(name, army_id="sample", player_id="player-a").request
    else:
        request = ArmyMusterRequest.from_payload(row["request"])
    assert request.roster_legality_required
    assert _digest(request.to_payload()) == row["sha256"]
    assert ArmyMusterRequest.from_payload(request.to_payload()) == request
    assert calculate_mfm_army_points(catalog=catalog, request=request).matches_roster_points(
        request
    )
    army = muster_army(catalog=catalog, model_geometries=geometries, request=request)
    assert army.roster_legality_report.is_legal
    expected = {sheets[route][0]: sheets[route][1] for route in row["sheets"]}
    assert {unit.datasheet_id for unit in army.units} == set(expected)
    assert sum(len(unit.own_models) for unit in army.units) == row["physical"]
    for unit in army.units:
        assert unit.own_models
        assert all(m.datasheet_id == unit.datasheet_id for m in unit.own_models)
        assert (
            _digest(catalog.datasheet_by_id(unit.datasheet_id).to_payload())
            == expected[unit.datasheet_id]
        )
    if name not in sheets:
        return
    leader, subject, *others = request.unit_selections
    assert army.unit_by_id("stock:subject").datasheet_id == sheets[name][0]
    profile, *rest = subject.model_profile_selections
    sheet = catalog.datasheet_by_id(sheets[name][0])
    (role,) = (x for x in sheet.composition if x.model_profile_id == profile.model_profile_id)
    for invalid, reason in (
        (
            replace(profile, model_count=role.max_models + 1),
            "ModelProfileSelection model_count exceeds datasheet maximum.",
        ),
        (
            leader.model_profile_selections[0],
            "UnitMusterSelection model_profile_selections must match required composition.",
        ),
    ):
        changed = replace(subject, model_profile_selections=(invalid, *rest))
        with pytest.raises(ArmyMusteringError, match="unit selection is invalid") as error:
            muster_army(
                catalog=catalog,
                model_geometries=geometries,
                request=replace(request, unit_selections=(leader, changed, *others)),
            )
        cause = error.value.__cause__
        assert cause is not None
        assert str(cause.__cause__) == reason


def test_shadow_legion_prices_match_primary_chaos_space_marine_records() -> None:
    from warhammer40k_core.engine.list_validation import DetachmentSelection

    data = json.loads(_DATA.read_bytes())
    catalog, _ = prices.roster_catalog("monster-mash")
    members = {
        s[0] for route, s in data["sheets"].items() if route.startswith("chaos-space-marines/")
    }
    observed: set[str] = set()
    for row in data["lists"].values():
        if row["catalog"] != "monster-mash" or row["request"] is None:
            continue
        request = ArmyMusterRequest.from_payload(row["request"])
        allied = calculate_mfm_army_points(catalog=catalog, request=request)
        for unit, line in zip(request.unit_selections, allied.unit_lines, strict=True):
            if unit.datasheet_id not in members:
                continue
            native = ArmyMusterRequest(
                "stock",
                "player-a",
                catalog.catalog_id,
                catalog.source_package_id,
                catalog.ruleset_id,
                DetachmentSelection("chaos-space-marines", ("devotees-of-destruction",)),
                "take-and-hold",
                (unit,),
            )
            (primary,) = calculate_mfm_army_points(catalog=catalog, request=native).unit_lines
            assert primary.unit_number == line.unit_number == 1
            assert primary.source_ids[0].startswith(
                "gw-11e-mfm-2026-12:faction:chaos-space-marines:unit:"
            )
            assert primary.source_ids == line.source_ids
            assert primary.total_points == line.total_points
            observed.add(unit.datasheet_id)
    assert len(observed) == 21
    assert observed == members


@pytest.mark.parametrize("size", [7, 8, 9, 10])
def test_troupe_price_tier_preserves_actual_strength_and_transport_limit(size: int) -> None:
    data = json.loads(_DATA.read_bytes())
    original = ArmyMusterRequest.from_payload(data["lists"]["twilight"]["request"])
    catalog, geometries = prices.roster_catalog("anvanth-11th", detachment_id="twilight-flickers")
    leader, troupe, transport = original.unit_selections
    lead_player, players = troupe.model_profile_selections
    troupe = replace(
        troupe, model_profile_selections=(lead_player, replace(players, model_count=size - 1))
    )
    loaded = replace(original, unit_selections=(leader, troupe, transport))
    quote = calculate_mfm_army_points(catalog=catalog, request=loaded)
    loaded = replace(loaded, unit_points=quote.roster_unit_point_values())
    with pytest.raises(ArmyMusteringError, match="transport_manifest_capacity_exceeded"):
        muster_army(catalog=catalog, model_geometries=geometries, request=loaded)
    walking = replace(
        original,
        unit_selections=(leader, troupe),
        dedicated_transport_manifests=(),
        unit_points=tuple(
            p for p in original.unit_points if p.unit_selection_id != transport.unit_selection_id
        ),
    )
    with pytest.raises(ArmyMusteringError, match="source_backed_points_invalid"):
        muster_army(catalog=catalog, model_geometries=geometries, request=walking)
    priced = calculate_mfm_army_points(catalog=catalog, request=walking)
    (line,) = (x for x in priced.unit_lines if x.unit_selection_id == troupe.unit_selection_id)
    assert (line.model_count, line.total_points) == (size, 175)
    army = muster_army(
        catalog=catalog,
        model_geometries=geometries,
        request=replace(walking, unit_points=priced.roster_unit_point_values()),
    )
    assert army.roster_legality_report.is_legal
    (unit,) = (u for u in army.units if u.datasheet_id == troupe.datasheet_id)
    assert len(unit.own_models) == size
