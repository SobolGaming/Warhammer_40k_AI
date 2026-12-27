"""Private v1008 chassis projections, without faction or transport admission."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import TypedDict, cast

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog, ArmyCatalogPayload
from warhammer40k_core.core.model_geometry_catalog import (
    ModelGeometryCatalogRecord,
    ModelGeometryCatalogRecordPayload,
)
from warhammer40k_core.engine import fitted_geometry
from warhammer40k_core.engine.list_validation import UnitMusterSelection, UnitMusterSelectionPayload
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitFactoryError


class HullCase(TypedDict):
    card: str
    catalog: ArmyCatalogPayload
    record: ModelGeometryCatalogRecordPayload
    selection: UnitMusterSelectionPayload
    alternates: list[UnitMusterSelectionPayload]
    gear: list[str]


def test_stock_hull_requires_exact_source_and_equipment() -> None:
    data = Path(__file__).parents[1] / "data" / "stock-hull-v1.json"
    cases = cast(list[HullCase], json.loads(data.read_bytes()))
    assert len({case["card"] for case in cases}) == len(cases) == 10
    table = Path(fitted_geometry.__file__).with_name("stock_hull_v1.json")
    pins = cast(dict[str, dict[str, str]], json.loads(table.read_bytes())["bindings"])
    assert {case["selection"]["datasheet_id"]: case["card"] for case in cases} == {
        key: row["card"] for key, row in pins.items()
    }
    assert pins.keys().isdisjoint(fitted_geometry.read_registry())
    assert sum(len(case["alternates"]) for case in cases) == 23
    for case in cases:
        catalog = ArmyCatalog.from_payload(case["catalog"])
        (sheet,) = catalog.datasheets
        record = ModelGeometryCatalogRecord.from_payload(case["record"])
        selection = UnitMusterSelection.from_payload(case["selection"])
        factory = UnitFactory(catalog, (record,))
        unit = factory.instantiate_unit(army_id="fixture", selection=selection, datasheet=sheet)
        (model,) = unit.own_models
        assert model.geometry.geometry_source_id == record.stable_identity()
        assert Counter(model.wargear_ids) == Counter(case["gear"])
        assert type(unit).from_payload(unit.to_payload()) == unit
        for other in case["alternates"]:
            with pytest.raises(UnitFactoryError, match="No approved hull"):
                factory.instantiate_unit(
                    army_id="fixture",
                    selection=UnitMusterSelection.from_payload(other),
                    datasheet=sheet,
                )
        for variant, reason in (
            (replace(sheet, source_ids=("other:source",)), "source or count"),
            (
                replace(
                    sheet,
                    model_profiles=(replace(sheet.model_profiles[0], name="Changed profile"),),
                ),
                "model source",
            ),
        ):
            with pytest.raises(UnitFactoryError, match=reason):
                UnitFactory(replace(catalog, datasheets=(variant,)), (record,)).instantiate_unit(
                    army_id="fixture", selection=selection, datasheet=variant
                )
        gear = tuple(
            replace(w, source_ids=("other:gear",)) if w.wargear_id == case["gear"][0] else w
            for w in catalog.wargear
        )
        with pytest.raises(UnitFactoryError, match="equipment source"):
            UnitFactory(replace(catalog, wargear=gear), (record,)).instantiate_unit(
                army_id="fixture", selection=selection, datasheet=sheet
            )
        shifted = record.to_payload()
        (height,) = (r for r in shifted["evidence"] if r["measurement_kind"] == "height")
        height["source_dimensions"]["height"] += 1
        shifted["height"]["height_inches"] = height["canonical_dimensions"]["height"] = (
            height["source_dimensions"]["height"] / 25.4
        )
        raised = ModelGeometryCatalogRecord.from_payload(shifted)
        assert raised.stable_identity() == record.stable_identity()
        changes = [raised, replace(record, model_geometry_id="other:geometry")]
        if sheet.datasheet_id == "draft-sheet:40k-app:v1008:orks/units/gunwagon":
            (donor,) = (
                item["record"]
                for item in cases
                if item["selection"]["datasheet_id"]
                == "draft-sheet:40k-app:v1008:orks/units/battlewagon"
            )
            swapped = record.to_payload()
            assert swapped["evidence"] != donor["evidence"]
            assert {v["measurement_kind"]: v["source_dimensions"] for v in swapped["evidence"]} == {
                v["measurement_kind"]: v["source_dimensions"] for v in donor["evidence"]
            }
            swapped["footprint"] = donor["footprint"]
            swapped["height"] = donor["height"]
            swapped["evidence"] = donor["evidence"]
            changes.append(ModelGeometryCatalogRecord.from_payload(swapped))
        dimensions = {
            "draft-sheet:40k-app:v1008:orks/units/gunwagon": (170, 95, 108, 16, 200.0, 96.0),
            "draft-sheet:40k-app:v1008:orks/units/battlewagon": (170, 95, 108, 16, 200.0, 96.0),
            "draft-sheet:40k-app:v1008:grey-knights/units/razorback": (
                115,
                75,
                72,
                10,
                116.0,
                76.0,
            ),
        }
        if sheet.datasheet_id in dimensions:
            length, width, tall, wounds, bad_length, bad_width = dimensions[sheet.datasheet_id]
            (part,) = model.geometry.parts
            assert (
                part.radius_x_inches * 2,
                part.radius_y_inches * 2,
                model.geometry.height_inches,
            ) == (length / 25.4, width / 25.4, tall / 25.4)
            assert model.starting_wounds == wounds
            for axis, mm in (("length", bad_length), ("width", bad_width)):
                altered = record.to_payload()
                (footprint,) = (
                    row for row in altered["evidence"] if row["measurement_kind"] == "footprint"
                )
                footprint["source_dimensions"][axis] = mm
                footprint["canonical_dimensions"][axis] = mm / 25.4
                (shape,) = altered["footprint"]["parts"]
                if axis == "length":
                    shape["radius_x_inches"] = mm / 50.8
                else:
                    shape["radius_y_inches"] = mm / 50.8
                changes.append(ModelGeometryCatalogRecord.from_payload(altered))
        for changed in changes:
            with pytest.raises(UnitFactoryError, match="geometry source"):
                UnitFactory(catalog, (changed,)).instantiate_unit(
                    army_id="fixture", selection=selection, datasheet=sheet
                )
