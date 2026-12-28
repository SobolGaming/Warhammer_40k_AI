"""Check ordinary and alternative stock-price authority independently of list admission."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
)
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.mfm_source import MfmSourcePackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)

_INPUTS = Path(__file__).parents[3] / "data" / "december-detachment-prices.json"


@pytest.mark.parametrize("route", sorted(json.loads(_INPUTS.read_bytes())))
def test_detachment_unit_overrides_require_authority(route: str) -> None:
    raw = _INPUTS.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "7544452820d292465ca1782a797d79a64d6197583eb51cf5ea1ac5335ee46304"
    )
    cases = json.loads(raw)
    assert len(cases) == 7
    case = cases[route]
    catalog = ArmyCatalog.from_payload(case["catalog"])
    request = ArmyMusterRequest.from_payload(case["request"])
    assert catalog.datasheets[0].source_ids == ("40k-app:v1008:" + route,)
    chosen = request.detachment_selection
    (restricted,) = chosen.detachment_ids
    ordinary = case["ordinary"]
    base = replace(request, detachment_selection=replace(chosen, detachment_ids=(ordinary,)))
    (line,) = calculate_mfm_army_points(catalog=catalog, request=base).unit_lines
    assert line.source_ids[0] == case["primary"]
    assert line.total_points == case["points"]
    for ids in ((restricted,), (ordinary, restricted), (restricted, ordinary)):
        altered = replace(request, detachment_selection=replace(chosen, detachment_ids=ids))
        with pytest.raises(ArmyPointsError, match="detachment-specific cost"):
            calculate_mfm_army_points(catalog=catalog, request=altered)


def _quoted_source(record: str, ledger: MfmSourcePackage) -> tuple[str, int]:
    case = json.loads(_INPUTS.read_bytes())["imperial-agents/units/callidus-assassin"]
    catalog = ArmyCatalog.from_payload(case["catalog"])
    request = ArmyMusterRequest.from_payload(case["request"])
    (sheet,) = catalog.datasheets
    (unit,) = request.unit_selections
    request = replace(
        request,
        unit_selections=(replace(unit, datasheet_id=record),),
        detachment_selection=replace(
            request.detachment_selection, detachment_ids=(case["ordinary"],)
        ),
    )
    catalog = replace(catalog, datasheets=(replace(sheet, datasheet_id=record),))
    (line,) = calculate_mfm_army_points(
        catalog=catalog, request=request, source_package=ledger
    ).unit_lines
    return line.source_ids[0], line.total_points


def test_missing_section_record_cannot_borrow_same_named_price() -> None:
    ledger = prices.roster_prices("imperial-agents")
    primary = ledger.faction_by_id("imperial-agents").unit_by_record_id("units-callidus-assassin")
    assert _quoted_source(primary.record_id, ledger) == (primary.source_id, 90)
    assert _quoted_source("card:assassin", ledger) == (primary.source_id, 90)
    with pytest.raises(ArmyPointsError, match="explicit MFM record"):
        _quoted_source("every-model-has-the-imperium-keyword-callidus-assassin", ledger)


def _breachers_control() -> bytes:
    raw = _INPUTS.with_name("december-breachers-price.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "47098efa55d6f97a133a97bb4aaa0f06a8821f5aa3d5c990f9f72c5d9d0257b7"
    )
    return raw


def test_complete_section_records_and_unaffected_units_keep_their_prices() -> None:
    from warhammer40k_core.rules.mfm_source import MfmUnitRecord

    raw = _INPUTS.with_name("december-context-controls.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "db9a9af69c68376620f5d9a4059a894224a8e28bfa53721b02d55c31e947405e"
    )
    controls = json.loads(raw)
    primary = prices.roster_prices("imperial-agents").faction_by_id("imperial-agents")
    supplements = tuple(MfmUnitRecord.from_payload(row) for row in controls["records"])
    assert len(supplements) == 23
    breachers = MfmUnitRecord.from_payload(json.loads(_breachers_control())["alternate"])
    assert breachers.record_id == "every-model-has-the-imperium-keyword-imperial-navy-breachers"
    supplements += (breachers,)
    assert len(supplements) == 24
    assert {row.unit_id for row in supplements} == {row.unit_id for row in primary.units}
    complete = replace(primary, units=primary.units + supplements)
    for row in supplements:
        assert prices.requires_explicit_price_record(primary.source_id, row.record_id)
    alternate = complete.unit_by_record_id("every-model-has-the-imperium-keyword-callidus-assassin")
    package = replace(prices.roster_prices("imperial-agents"), factions=(complete,))
    assert _quoted_source(alternate.record_id, package) == (alternate.source_id, 100)
    assert set(controls["ordinary"]) == {
        "necrons/units/canoptek-doomstalker",
        "imperial-agents/units/corvus-blackstar",
    }
    for control in controls["ordinary"].values():
        cat = ArmyCatalog.from_payload(control["catalog"])
        request = ArmyMusterRequest.from_payload(control["request"])
        (line,) = calculate_mfm_army_points(catalog=cat, request=request).unit_lines
        assert line.total_points == control["points"]
        assert line.source_ids == tuple(control["source"])


_STRENGTH = _INPUTS.with_name("december-starting-strength.json")


@pytest.mark.parametrize("route", sorted(json.loads(_STRENGTH.read_bytes())))
def test_legal_strength_charges_next_printed_size_within_copy_bracket(route: str) -> None:
    """December ruling on gaps only. A charge never adds models or grants a legal army."""
    raw = _STRENGTH.read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "ee1eb4e0a0c1afb4ad9282d6074b71416242d57beb0209874e5c392921123807"
    )
    case = json.loads(raw)[route]
    catalog = (
        ArmyCatalog.from_payload(case["catalog"])
        if "catalog" in case
        else prices.roster_catalog("anvanth-11th", detachment_id="twilight-flickers")[0]
    )
    sheet = catalog.datasheet_by_id(case["id"])
    (variable,) = (x for x in sheet.composition if x.min_models != x.max_models)
    fixed = sum(x.min_models for x in sheet.composition if x != variable)

    def request(size: int, occurrence: int) -> ArmyMusterRequest:
        models = tuple(
            ModelProfileSelection(
                x.model_profile_id, size - fixed if x == variable else x.min_models
            )
            for x in sheet.composition
        )
        return ArmyMusterRequest(
            "stock",
            "player-a",
            catalog.catalog_id,
            catalog.source_package_id,
            catalog.ruleset_id,
            DetachmentSelection(case["faction"], (case["detachment"],)),
            "take-and-hold",
            tuple(
                UnitMusterSelection(f"unit-{i}", sheet.datasheet_id, models)
                for i in range(occurrence)
            ),
        )

    for size, occurrence in case["invalid"]:
        if size == 0:
            with pytest.raises(ListValidationError, match="must be at least 1"):
                request(size, occurrence)
        else:
            with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
                calculate_mfm_army_points(catalog=catalog, request=request(size, occurrence))
    if route == "anathema-psykana/units/prosecutor-squad":
        with pytest.raises(ArmyPointsError, match="invalid model profile selections"):
            calculate_mfm_army_points(catalog=catalog, request=request(2, 1))
    for size, occurrence, charged, points, bracket, row in case["valid"]:
        army = request(size, occurrence)
        result = calculate_mfm_army_points(catalog=catalog, request=army)
        line = result.unit_lines[-1]
        assert len(result.unit_lines) == occurrence
        assert all(x.model_count == size for x in result.unit_lines)
        assert line.unit_number == occurrence
        assert charged == min(
            n
            for n, copy, limit, *_ in case["valid"]
            if n == limit and copy == occurrence and n >= size
        )
        assert line.base_points == points
        assert line.source_ids[:3] == (case["unit"], bracket, row)
        assert ArmyMusterRequest.from_payload(army.to_payload()) == army


def test_breachers_and_navigator_price_section_identity() -> None:
    from warhammer40k_core.rules.mfm_source import MfmUnitRecord

    data = json.loads(_breachers_control())
    catalog = ArmyCatalog.from_payload(data["catalog"])
    request = ArmyMusterRequest.from_payload(data["request"])
    primary = prices.roster_prices("imperial-agents")
    faction = primary.faction_by_id("imperial-agents")
    controls = json.loads(_INPUTS.with_name("december-context-controls.json").read_bytes())
    extra = tuple(MfmUnitRecord.from_payload(x) for x in (*controls["records"], data["alternate"]))
    full = replace(primary, factions=(replace(faction, units=(*faction.units, *extra)),))
    ordinary = calculate_mfm_army_points(catalog=catalog, request=request)
    assert ordinary.total_points == 140
    assert sorted(line.total_points for line in ordinary.unit_lines) == [60, 80]
    for sheet in catalog.datasheets:
        record = "every-model-has-the-imperium-keyword-" + sheet.datasheet_id.rsplit("/", 1)[1]
        alternate = full.faction_by_id("imperial-agents").unit_by_record_id(record)
        (selected,) = (u for u in request.unit_selections if u.datasheet_id == sheet.datasheet_id)
        changed = replace(
            catalog, datasheets=(*catalog.datasheets, replace(sheet, datasheet_id=record))
        )
        single = replace(
            request,
            unit_selections=(replace(selected, datasheet_id=record),),
            unit_points=(),
            points_source_package_id=None,
        )
        with pytest.raises(ArmyPointsError, match="explicit MFM record"):
            calculate_mfm_army_points(catalog=changed, request=single)
        (line,) = calculate_mfm_army_points(
            catalog=changed, request=single, source_package=full
        ).unit_lines
        assert line.source_ids[0] == alternate.source_id
        assert (
            line.total_points == {"navigator": 75, "imperial-navy-breachers": 90}[alternate.unit_id]
        )
