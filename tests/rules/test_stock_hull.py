"""Private v1008 chassis projections, without faction or transport admission."""

import hashlib
import json
from collections import Counter
from dataclasses import replace
from itertools import product
from pathlib import Path
from typing import TypedDict, cast

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog, ArmyCatalogPayload
from warhammer40k_core.core.model_geometry_catalog import (
    ModelGeometryCatalogRecord,
    ModelGeometryCatalogRecordPayload,
)
from warhammer40k_core.engine import fitted_geometry
from warhammer40k_core.engine.list_validation import (
    UnitMusterSelection,
    UnitMusterSelectionPayload,
    resolve_wargear_selections,
)
from warhammer40k_core.engine.unit_factory import (
    UnitFactory,
    UnitFactoryError,
    profile_wargear_loadouts,
)
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection
from warhammer40k_core.geometry import model_geometry
from warhammer40k_core.geometry.pose import GeometryError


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
    assert sum(len(case["alternates"]) for case in cases) == 23
    inferno = cast(HullCase, json.loads(data.with_name("stock-hull-inferno-v1.json").read_bytes()))
    assert len(inferno["alternates"]) == 8
    assert (
        inferno["selection"]["datasheet_id"]
        == "draft-sheet:40k-app:v1008:thousand-sons/units/chaos-rhino"
    )
    assert inferno["card"] not in {case["card"] for case in cases}
    by_id = {w.wargear_id: w.name for w in ArmyCatalog.from_payload(inferno["catalog"]).wargear}
    assert Counter(by_id[key] for key in inferno["gear"]) == {
        "armoured tracks": 1,
        "inferno combi-bolter": 2,
        "havoc launcher": 1,
    }
    cases.append(inferno)
    hover_data = data.with_name("stock-marine-hover.json").read_bytes()
    assert (
        hashlib.sha256(hover_data).hexdigest()
        == "d688f73165459101d8f16efa72fbf777434ac1638c3cbc765b550981abd449a0"
    )
    hover = cast(list[HullCase], json.loads(hover_data))
    assert len({item["card"] for item in hover}) == len(hover) == 6
    assert {item["card"] for item in hover}.isdisjoint(case["card"] for case in cases)
    cases.extend(hover)
    mounted_data = data.with_name("stock-mounted.json").read_bytes()
    assert (
        hashlib.sha256(mounted_data).hexdigest()
        == "4a68f0da28cd722b9dbc12b29a19aa830f20e5c692a3d2f0bc7585f39e9a75cf"
    )
    mounted = cast(list[HullCase], json.loads(mounted_data))
    assert len({item["card"] for item in mounted}) == len(mounted) == 4
    assert {item["card"] for item in mounted}.isdisjoint(case["card"] for case in cases)
    cases.extend(mounted)
    imperial_data = data.with_name("stock-imperial.json").read_bytes()
    assert (
        hashlib.sha256(imperial_data).hexdigest()
        == "9c44517143d5f75b39da381ac8ac09f66fb5440a70f7f8d953642fc2a836dbe4"
    )
    imperial = cast(list[HullCase], json.loads(imperial_data))
    assert len({item["card"] for item in imperial}) == len(imperial) == 6
    assert {item["card"] for item in imperial}.isdisjoint(case["card"] for case in cases)
    cases.extend(imperial)
    fleet_data = data.with_name("stock-fleet.json").read_bytes()
    assert (
        hashlib.sha256(fleet_data).hexdigest()
        == "934340dad0bab968b74a675be4831d27e3ea4ba7ed5c9f38665bf22d325f1f2c"
    )
    fleet = cast(list[HullCase], json.loads(fleet_data))
    assert len({item["card"] for item in fleet}) == len(fleet) == 78
    assert {item["card"] for item in fleet}.isdisjoint(case["card"] for case in cases)
    cases.extend(fleet)
    table = Path(fitted_geometry.__file__).with_name("stock_hull_v1.json")
    pins = cast(dict[str, dict[str, str]], json.loads(table.read_bytes())["bindings"])
    constructs = json.loads(data.with_name("stock-necron-constructs.json").read_bytes())
    expected = {case["selection"]["datasheet_id"]: case["card"] for case in cases}
    assert len(constructs["cases"]) == 3
    for entry in constructs["cases"].values():
        key = entry["request"]["unit_selections"][1]["datasheet_id"]
        assert key not in expected
        expected[key] = entry["card"]
    vehicles = json.loads(data.with_name("stock-vehicles.json").read_bytes())
    for route in ("drukhari/units/raider", "drukhari/units/ravager", "ynnari/units/ynnari-raider"):
        expected[f"draft-sheet:40k-app:v1008:{route}"] = vehicles[route]["card"]
    assert expected == {key: row["card"] for key, row in pins.items()}
    assert pins.keys().isdisjoint(fitted_geometry.read_registry())
    audit = Path(__file__).parents[2] / "data/source_audits/december_v1008"
    routes = json.loads((audit / "routes.json").read_bytes())
    profiles = json.loads((audit / "models.json").read_bytes())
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
        if "/units/" in sheet.datasheet_id and (
            "v1008:adeptus-custodes/" in sheet.datasheet_id
            or sheet.datasheet_id.endswith("/invader-atvs")
        ):
            # Only the current card and model role are eligible. Retired occurrences
            # are separate identities, even when the miniature shares a name.
            (owner,) = sheet.source_ids
            route = owner.removeprefix("40k-app:v1008:")
            assert sheet.datasheet_id == "stock-sheet:" + owner
            current = routes[route]
            assert current["raw_main_sha256"] == case["card"]
            review = current["scope_review"]
            assert review["publisher_scope_evidence"]
            assert all(
                key not in json.dumps(case) for key in review["b329_excluded_occurrence_ids"]
            )
            role = model.model_profile_id.removeprefix("draft-model:")
            metadata = profiles[role]
            assert metadata["route"] == route
            assert metadata["printed_FRAME_marker_on_datasheet"]
            if route.endswith("/invader-atvs"):
                assert record.support_base is None
                assert record.rules_footprint_policy.value == "use_hull"
            else:
                assert record.support_base is not None
                (oval,) = record.support_base.parts
                assert oval.footprint_kind.value == "oval"
                major = oval.radius_x_inches * 50.8
                minor = oval.radius_y_inches * 50.8
                assert metadata["printed_base_label"] == f"{major:g}x{minor:g}mm Oval Base"
        if "/storm-speeder-" in sheet.datasheet_id:
            # Event Companion p. 85 specifies the round support. The body is estimated.
            assert record.support_base is not None
            (support,) = record.support_base.parts
            assert support.footprint_kind.value == "circular"
            assert support.radius_x_inches == support.radius_y_inches == 90 / 50.8
            assert model.base_size.diameter_mm == 90
        if case in fleet:
            foreign = next(
                item["catalog"]["datasheets"][0]["model_profiles"][0]["base_size"]
                for item in fleet
                if item["catalog"]["datasheets"][0]["model_profiles"][0]["base_size"]
                != model.base_size.to_payload()
            )
            swapped_base = unit.to_payload()
            swapped_base["own_models"][0]["base_size"] = foreign
            with pytest.raises(UnitFactoryError, match="base size"):
                fitted_geometry.apply_fit(factory, type(unit).from_payload(swapped_base))
            if sheet.datasheet_id.endswith("/convergence-of-dominion"):
                (profile,) = selection.model_profile_selections
                multiple = replace(
                    selection, model_profile_selections=(replace(profile, model_count=2),)
                )
                with pytest.raises(UnitFactoryError, match="source or count"):
                    factory.instantiate_unit(army_id="fixture", selection=multiple, datasheet=sheet)
        if sheet.datasheet_id.endswith("/gladiator-valiant"):
            (paired,) = (key for key, count in Counter(case["gear"]).items() if count == 2)
            missing = unit.to_payload()
            missing["own_models"][0]["wargear_ids"].remove(paired)
            with pytest.raises(UnitFactoryError, match="No approved hull"):
                fitted_geometry.apply_fit(factory, type(unit).from_payload(missing))
        # A trusted catalog record cannot validate a different saved projection.
        damaged = unit.to_payload()
        geometry = damaged["own_models"][0]["geometry"]
        geometry["height_inches"] += 1 / 25.4
        if len(geometry["parts"]) > 1:
            with pytest.raises(GeometryError, match="Compound hull projection"):
                type(unit).from_payload(damaged)
            assert "body_parts" in geometry
            for body_part in geometry["body_parts"]:
                body_part["height_inches"] = geometry["height_inches"]
        with pytest.raises(UnitFactoryError, match="geometry"):
            fitted_geometry.apply_fit(factory, type(unit).from_payload(damaged))
        substituted = unit.to_payload()
        substituted["own_models"][0]["geometry"]["height_source_id"] = "other:height"
        with pytest.raises(UnitFactoryError, match="geometry projection"):
            fitted_geometry.apply_fit(factory, type(unit).from_payload(substituted))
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
        if not case["gear"]:
            assert not sheet.wargear_options
            assert "FORTIFICATION" in sheet.keywords.keywords
            assert sheet.datasheet_id.endswith("/skull-altar")
            with pytest.raises(UnitFactoryError, match="unarmed sheet"):
                fitted_geometry.apply_fit(factory, replace(unit, datasheet_abilities=()))
            (unassigned,) = catalog.wargear
            armed = unit.to_payload()
            armed["own_models"][0]["wargear_ids"].append(unassigned.wargear_id)
            with pytest.raises(UnitFactoryError, match="No approved hull"):
                fitted_geometry.apply_fit(factory, type(unit).from_payload(armed))
            changed_sheet = replace(sheet, name="Changed sheet")
            with pytest.raises(UnitFactoryError, match="unarmed sheet"):
                UnitFactory(
                    replace(catalog, datasheets=(changed_sheet,)), (record,)
                ).instantiate_unit(army_id="fixture", selection=selection, datasheet=changed_sheet)
        else:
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
            "draft-sheet:40k-app:v1008:thousand-sons/units/chaos-rhino": (
                115,
                75,
                75,
                10,
                116.0,
                76.0,
            ),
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


def test_stock_equipment_under_source_keywords() -> None:
    """Check the printed keywords independently of the original chassis fixtures."""
    data = Path(__file__).parents[1] / "data"
    raw = (data / "stock-hull-sources.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "aaa6d8b85de83ed49b9056b40958baaeac4d9f6754da29976e7064d16d26ec29"
    )
    sources = json.loads(raw)
    cases = cast(list[HullCase], json.loads((data / "stock-hull-v1.json").read_bytes()))
    cases.append(json.loads((data / "stock-hull-inferno-v1.json").read_bytes()))
    for case in cases:
        payload = case["catalog"]
        (raw_sheet,) = payload["datasheets"]
        route = raw_sheet["datasheet_id"].removeprefix("draft-sheet:40k-app:v1008:")
        source = sources.pop(route)
        assert case["card"] == source["card"]
        payload["factions"] = [source["faction"]]
        raw_sheet["keywords"] = source["keywords"]
        catalog = ArmyCatalog.from_payload(payload)
        (sheet,) = catalog.datasheets
        assert fitted_geometry.digest(sheet.to_payload()) == source["sheet"]
        record = ModelGeometryCatalogRecord.from_payload(case["record"])
        factory = UnitFactory(catalog, (record,))
        base = UnitMusterSelection.from_payload(case["selection"])
        groups: dict[str, list[WargearSelection | None]] = {}
        for option in sheet.wargear_options:
            if not option.effects:
                continue
            limit = option.selection_limit
            assert limit is not None
            (gear,) = option.allowed_wargear_ids
            choices = groups.setdefault(limit.selection_group_id, [None])
            for count in range(1, limit.max_option_selections_per_increment + 1):
                assignments = () if count == 1 else (WargearBearerAssignment(gear, 1, count),)
                choices.append(
                    WargearSelection(
                        option.option_id,
                        option.model_profile_id,
                        (gear,),
                        bearer_assignments=assignments,
                    )
                )
        seen = Counter[tuple[str, ...]]()
        approved = tuple(sorted(case["gear"]))
        for items in product(*groups.values()):
            options = tuple(item for item in items if item is not None)
            resolved = resolve_wargear_selections(
                catalog=catalog,
                datasheet=sheet,
                requested_selections=options,
                model_profile_selections=base.model_profile_selections,
            )
            (equipment,) = profile_wargear_loadouts(
                datasheet=sheet,
                model_selections=base.model_profile_selections,
                wargear_selections=resolved,
                selected_mustering_options=(),
            ).values()
            actual = tuple(sorted(equipment))
            seen[actual] += 1
            selection = replace(base, wargear_selections=options[::-1])
            if actual != approved:
                with pytest.raises(UnitFactoryError, match="No approved hull"):
                    factory.instantiate_unit(
                        army_id="fixture", selection=selection, datasheet=sheet
                    )
                continue
            unit = factory.instantiate_unit(army_id="fixture", selection=selection, datasheet=sheet)
            assert tuple(sorted(unit.own_models[0].wargear_ids)) == approved
            assert type(unit).from_payload(unit.to_payload()) == unit
        assert approved in seen
        assert (seen.total(), len(seen)) == (source["selections"], source["distinct"])
    assert not sources


def test_grounded_stock_hull_preserves_plow_clearance_and_explicit_loadout() -> None:
    raw = (Path(__file__).parents[1] / "data" / "stock-klos.json").read_bytes()
    data = json.loads(raw)
    catalog = ArmyCatalog.from_payload(data["catalog"])
    (sheet,) = catalog.datasheets
    record = ModelGeometryCatalogRecord.from_payload(data["record"])
    factory = UnitFactory(catalog, (record,))
    selection = UnitMusterSelection.from_payload(data["selection"])
    unit = factory.instantiate_unit(army_id="section02", selection=selection, datasheet=sheet)
    (model,) = unit.own_models
    assert sorted(model.wargear_ids) == data["selected"]
    assert model.geometry.root_height_inches == 180 / 25.4
    extension, rear, plow = model.geometry.body_parts
    assert (extension.bottom_inches, rear.bottom_inches) == (0, 0)
    assert (extension.height_inches, rear.height_inches) == (180 / 25.4, 130 / 25.4)
    assert plow.bottom_inches == 4 / 25.4
    assert plow.height_inches == 48 / 25.4 - 4 / 25.4
    assert type(unit).from_payload(unit.to_payload()) == unit
    saved = unit.to_payload()
    geometry = saved["own_models"][0]["geometry"]
    assert "body_parts" in geometry
    geometry["body_parts"][-1]["bottom_inches"] = 0.0
    with pytest.raises(GeometryError, match="projection drift"):
        type(unit).from_payload(saved)
    for other in (
        replace(selection, wargear_selections=()),
        replace(
            selection,
            model_profile_selections=(
                replace(selection.model_profile_selections[0], geometry_variant_id=None),
            ),
        ),
    ):
        with pytest.raises(UnitFactoryError, match=r"loadout differs|explicit layout"):
            factory.instantiate_unit(army_id="section02", selection=other, datasheet=sheet)
    for invalid in (
        {"body_top": 130.0, "body_height": 129.0},
        {"body_top": 130.0, "body_height": 130.0, "body_bottom": 1.0},
        {"body_top": 130.0},
        {"body_bottom": 4.0},
    ):
        altered = record.to_payload()
        (evidence,) = (e for e in altered["evidence"] if e["evidence_id"] == rear.evidence_id)
        for dims, factor in (
            (evidence["source_dimensions"], 1.0),
            (evidence["canonical_dimensions"], 25.4),
        ):
            for key in ("body_top", "body_height"):
                del dims[key]
            dims.update({key: value / factor for key, value in invalid.items()})
        drift = ModelGeometryCatalogRecord.from_payload(altered)
        with pytest.raises(GeometryError, match="catalog drift"):
            model_geometry.ModelGeometry.from_catalog_record(drift)
