"""Physical defaults and native MFM pricing. These CORE requests do not admit armies."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points
from warhammer40k_core.engine.list_validation import (
    DetachmentSelection,
    UnitMusterSelection,
    resolve_model_profile_selections,
    resolve_wargear_selections,
)
from warhammer40k_core.engine.unit_factory import profile_wargear_loadouts
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection

_DATA = Path(__file__).parents[3] / "data/december-component-prices.json"


def test_physical_stock_price_inventory() -> None:
    raw = _DATA.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "95fde55e7b00023cf109f507c5e236150c195680b780845500a2c152a0394617"
    )
    cases = json.loads(raw)
    routes = json.loads(
        (Path(__file__).parents[4] / "data/source_audits/december_v1008/routes.json").read_bytes()
    )
    assert len(cases) == 19
    assert sum(len(c["valid"]) for c in cases.values()) == 136
    assert sum(len(c["invalid"]) for c in cases.values()) == 13
    for route, case in cases.items():
        assert routes[route]["raw_main_sha256"] == case["card"]
        assert {row[1] for row in case["valid"]} == {1, 2, 3, 4}


@pytest.mark.parametrize("route", sorted(json.loads(_DATA.read_bytes())))
def test_physical_stock_price(route: str) -> None:
    case = json.loads(_DATA.read_bytes())[route]
    catalog = ArmyCatalog.from_payload(case["catalog"])
    (sheet,) = catalog.datasheets
    (faction,) = catalog.factions
    assert sheet.source_ids == ("40k-app:v1008:" + route,)
    assert {p.model_profile_id for p in sheet.model_profiles} == set(case["models"])

    def request(counts: list[int], occurrence: int) -> ArmyMusterRequest:
        models = tuple(
            ModelProfileSelection(mid, n)
            for mid, n in zip(case["models"], counts, strict=True)
            if n
        )
        unit = UnitMusterSelection("subject", sheet.datasheet_id, models)
        return ArmyMusterRequest(
            "stock",
            "player-a",
            catalog.catalog_id,
            catalog.source_package_id,
            catalog.ruleset_id,
            DetachmentSelection(faction.faction_id, (case["detachment"],)),
            "take-and-hold",
            tuple(replace(unit, unit_selection_id=f"unit-{idx}") for idx in range(occurrence)),
        )

    for counts, occurrence, total, gear, ids, pin in case["valid"]:
        army = request(counts, occurrence)
        assert ArmyMusterRequest.from_payload(army.to_payload()) == army
        selection = army.unit_selections[-1]
        models = resolve_model_profile_selections(
            datasheet=sheet, selections=selection.model_profile_selections
        )
        options = resolve_wargear_selections(
            catalog=catalog,
            datasheet=sheet,
            requested_selections=(),
            model_profile_selections=models,
        )
        loadouts = profile_wargear_loadouts(
            datasheet=sheet,
            model_selections=models,
            wargear_selections=options,
            selected_mustering_options=(),
        )
        assert len(loadouts) == sum(counts)
        payload = json.dumps(
            {key: sorted(value) for key, value in loadouts.items()},
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        assert hashlib.sha256(payload.encode()).hexdigest() == pin
        line = calculate_mfm_army_points(catalog=catalog, request=army).unit_lines[-1]
        assert (line.unit_number, line.model_count) == (occurrence, sum(counts))
        assert (line.total_points, line.wargear_points) == (total, gear)
        assert line.source_ids == tuple(ids)
        assert case["label"] in line.source_ids
    for counts, occurrence in case["invalid"]:
        invalid = request(counts, occurrence)
        with pytest.raises(ArmyPointsError, match="exactly one base row"):
            calculate_mfm_army_points(catalog=catalog, request=invalid)


def test_canonical_price_belongs_to_knight_and_not_linked_pilot() -> None:
    raw = _DATA.with_name("december-knight-selection.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "27be5004ffc40009106ab4025b4ef53c5743614a38844f7560c3b7a1165b2596"
    )
    catalog = ArmyCatalog.from_payload(json.loads(raw))
    knight, pilot = catalog.datasheets
    assert knight.source_ids == ("40k-app:v1008:imperial-knights/units/canis-rex",)
    assert pilot.source_ids == ("40k-app:v1008:imperial-knights/units/sir-hekhtur",)
    selections = tuple(
        UnitMusterSelection(
            sheet.datasheet_id,
            sheet.datasheet_id,
            (ModelProfileSelection(sheet.composition[0].model_profile_id, 1),),
        )
        for sheet in catalog.datasheets
    )
    request = ArmyMusterRequest(
        "army",
        "player-a",
        catalog.catalog_id,
        catalog.source_package_id,
        catalog.ruleset_id,
        DetachmentSelection("imperial-knights", ("dominus-foebreakers",)),
        "take-and-hold",
        selections[:1],
    )
    (line,) = calculate_mfm_army_points(catalog=catalog, request=request).unit_lines
    assert (line.model_count, line.total_points) == (1, 415)
    source = "gw-11e-mfm-2026-12:faction:imperial-knights:unit:units-canis-rex"
    bracket = f"{source}:cost:your-unit-costs"
    assert line.source_ids == (source, bracket, f"{bracket}:1")
    for invalid in (selections[1:], selections):
        with pytest.raises(ArmyPointsError, match="datasheet mapping did not resolve to one unit"):
            calculate_mfm_army_points(
                catalog=catalog, request=replace(request, unit_selections=invalid)
            )


@pytest.mark.parametrize(
    ("owner", "detachment", "stock", "legal"),
    [
        ("adeptus-mechanicus", "lords-of-the-forge", (("tech-priest-enginseer", 65),), True),
        ("astra-militarum", "abhuman-auxiliaries", (("commissar", 30),), True),
        (
            "astra-militarum",
            "abhuman-auxiliaries",
            (("tech-priest-enginseer", 45), ("commissar", 30)),
            False,
        ),
    ],
)
def test_enginseer_price_does_not_grant_faction_access(
    owner: str, detachment: str, stock: tuple[tuple[str, int], ...], legal: bool
) -> None:
    from warhammer40k_core.engine.army_mustering import (
        ArmyMusteringError,
        WarlordSelection,
        muster_army,
        validate_roster_legality,
    )
    from warhammer40k_core.engine.list_validation import BattleSize
    from warhammer40k_core.engine.player_army_list import (
        PlayerArmyList,
        PlayerArmyListProvenance,
        PlayerArmyListUnit,
        army_muster_request_from_player_army_list,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
        stock_control,
    )

    catalog, geometries, package = stock_control()
    assert catalog.datasheet_by_id("tech-priest-enginseer").keywords.faction_keywords == (
        "ADEPTUS MECHANICUS",
    )
    units = tuple(
        PlayerArmyListUnit(
            UnitMusterSelection(
                name,
                name,
                tuple(
                    ModelProfileSelection(row.model_profile_id, row.min_models)
                    for row in catalog.datasheet_by_id(name).composition
                ),
            ),
            points,
        )
        for name, points in stock
    )
    leader = units[-1].selection
    (definition,) = (x for x in catalog.detachments if x.detachment_id == detachment)
    army_list = PlayerArmyList(
        detachment,
        detachment,
        owner,
        DetachmentSelection(owner, (detachment,)),
        definition.force_disposition_ids[0],
        BattleSize.INCURSION,
        sum(n for _, n in stock),
        units,
        PlayerArmyListProvenance("stock-control", "40k.app", "1008", package.source_package_id),
        warlord_selection=WarlordSelection(
            leader.model_profile_selections[0].model_profile_id,
            1,
            leader.unit_selection_id,
            "core:muster-warlord-selection",
        ),
    )
    request = army_muster_request_from_player_army_list(
        catalog=catalog, army_list=army_list, army_id="army", player_id="player-a"
    )
    assert request.roster_legality_required
    assert ArmyMusterRequest.from_payload(request.to_payload()) == request
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    assert cost.matches_roster_points(request)
    for line, (name, points) in zip(cost.unit_lines, stock, strict=True):
        assert line.total_points == points
        assert f"gw-11e-mfm-2026-12:faction:{owner}:unit:units-{name}" in line.source_ids
    report = validate_roster_legality(catalog=catalog, request=request, model_geometries=geometries)
    assert report.is_legal is legal
    if legal:
        army = muster_army(catalog=catalog, request=request, model_geometries=geometries)
        assert army.roster_legality_report.is_legal
    else:
        (violation,) = report.violations
        assert (violation.violation_code, violation.unit_selection_id) == (
            "unit_selection_invalid",
            "tech-priest-enginseer",
        )
        with pytest.raises(ArmyMusteringError) as exc:
            muster_army(catalog=catalog, request=request, model_geometries=geometries)
        assert (
            str(exc.value.__cause__)
            == violation.message
            == "UnitMusterSelection datasheet is not legal for faction."
        )
