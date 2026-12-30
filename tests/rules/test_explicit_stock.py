"""Bind stock chassis to explicit physical choices after allocating equipment."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.list_validation import UnitMusterSelection, resolve_wargear_selections
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.unit_factory import (
    UnitFactory,
    UnitFactoryError,
    UnitInstance,
    profile_wargear_loadouts,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.base import CircularBase, RectangularBase
from warhammer40k_core.geometry.physical_model import models_overlap_physically
from warhammer40k_core.geometry.pose import GeometryError, Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume

_RAW = (Path(__file__).parents[1] / "data" / "land-raider-stock.json").read_bytes()
assert (
    hashlib.sha256(_RAW).hexdigest()
    == "977524d0ae4b2078715d2d2b630678b49ecfa58298a9eac125eb169d8066662e"
)
_CASES: dict[str, Any] = json.loads(_RAW)


_BARE_RAW = (Path(__file__).parents[1] / "data" / "predator-bare.json").read_bytes()
assert (
    hashlib.sha256(_BARE_RAW).hexdigest()
    == "afb2a3bc18db3c10c7541d062da9cd8e74698a6846d533bb2c6e07b0bfffafff"
)
_BARE: dict[str, Any] = json.loads(_BARE_RAW)


def _stock(route: str, row: dict[str, Any], expected: int) -> UnitInstance:
    catalog = ArmyCatalog.from_payload(row["catalog"])
    (sheet,) = catalog.datasheets
    assert sheet.source_ids == (f"40k-app:v1008:{route}",)
    record = ModelGeometryCatalogRecord.from_payload(row["record"])
    key = record.stable_identity()
    role = ModelProfileSelection(record.model_profile_id, 1, key)
    factory = UnitFactory(catalog, (record,))
    pick = UnitMusterSelection("stock", sheet.datasheet_id, (role,))

    def build(selection: UnitMusterSelection) -> UnitInstance:
        return factory.instantiate_unit(army_id="army", selection=selection, datasheet=sheet)

    stock = build(pick)
    restored = UnitInstance.from_payload(json.loads(json.dumps(stock.to_payload())))
    assert stock == restored
    (model,) = restored.own_models
    assert sorted(model.wargear_ids) == row["stock"]
    with pytest.raises(UnitFactoryError, match="explicit layout"):
        build(replace(pick, model_profile_selections=(replace(role, geometry_variant_id=None),)))
    for other in (*_CASES.values(), *_BARE.values()):
        if other is not row:
            with pytest.raises(ListValidationError, match="geometry variant"):
                ModelProfileSelection(other["record"]["model_profile_id"], 1, key)
    assert len(row["alternates"]) == expected
    for plan in row["alternates"]:
        extra = tuple(WargearSelection.from_payload(w) for w in plan)
        resolved = resolve_wargear_selections(
            catalog=catalog,
            datasheet=sheet,
            requested_selections=extra,
            model_profile_selections=(role,),
        )
        (allocated,) = profile_wargear_loadouts(
            datasheet=sheet,
            model_selections=(role,),
            wargear_selections=resolved,
            selected_mustering_options=(),
        ).values()
        gear = sorted(allocated)
        assert len(gear) > len(model.wargear_ids)
        with pytest.raises(UnitFactoryError, match="loadout"):
            build(replace(pick, wargear_selections=extra))
        altered = stock.to_payload()
        altered["own_models"][0]["wargear_ids"] = gear
        altered["wargear_selections"] = [w.to_payload() for w in resolved]
        with pytest.raises(UnitFactoryError, match="loadout"):
            UnitInstance.from_payload(altered)
    return restored


@pytest.mark.parametrize(
    "faction", ["chaos-space-marines", "death-guard", "emperors-children", "thousand-sons"]
)
def test_raised_stock_layout(faction: str) -> None:
    row = _CASES[faction]
    restored = _stock(f"{faction}/units/chaos-land-raider", row, 5)
    (model,) = restored.own_models
    damaged = restored.to_payload()
    geometry = damaged["own_models"][0]["geometry"]
    assert "body_parts" in geometry
    parts = geometry["body_parts"]
    (left,) = (p for p in parts if p["part_id"] == "exhaust-left")
    left["offset_y_inches"] = 0.0
    with pytest.raises((UnitFactoryError, GeometryError), match=r"physical|projection|hull"):
        UnitInstance.from_payload(damaged)
    for yaw in (0, 90):
        hull = geometry_model_at_pose(model=model, pose=Pose.at(0, 0, facing_degrees=yaw))
        assert len(hull.rules_distance_subjects()) == 6
        for x, y, z, blocked in (
            (-68, -25, 75, True),
            (-68, 0, 75, False),
            (-68, 25, 75, True),
            (22, 0, 84, True),
            (22, 0, 86, False),
            (16, -46, 17, False),
            (16, -46, 19, True),
            (16, 46, 57, True),
            (16, 46, 59, False),
        ):
            u, v = (-y, x) if yaw else (x, y)
            marker = Model(
                "probe",
                Pose.at(u / 25.4, v / 25.4, z / 25.4),
                CircularBase(0.1 / 25.4),
                ModelVolume(0.1 / 25.4),
            )
            assert models_overlap_physically(hull, marker) is blocked
            assert models_overlap_physically(marker, hull) is blocked


@pytest.mark.parametrize(
    "faction", ["chaos-space-marines", "death-guard", "thousand-sons", "world-eaters"]
)
@pytest.mark.parametrize("variant", ["annihilator", "destructor"])
def test_explicit_bare_layout(faction: str, variant: str) -> None:
    route = f"{faction}/units/chaos-predator-{variant}"
    unit = _stock(route, _BARE[route], 17)
    (model,) = unit.own_models
    hull = geometry_model_at_pose(model=model, pose=Pose.at(0, 0))
    assert hull.base == RectangularBase(115 / 25.4, 75 / 25.4)
    assert hull.volume.height == 78 / 25.4
    assert not hull.body_parts
    assert len(hull.rules_distance_subjects()) == 1
    # An unarmed mounting plate would occupy the gap at 40 mm.
    for y in (-40, 40):
        marker = Model("plate", Pose.at(0, y / 25.4), CircularBase(1 / 25.4), ModelVolume(1))
        assert not models_overlap_physically(hull, marker)
    changed = unit.to_payload()
    changed["own_models"][0]["geometry"]["height_inches"] += 1 / 25.4
    with pytest.raises(GeometryError, match="projection drift"):
        UnitInstance.from_payload(changed)
