"""Stock FRAME assemblies, with no public roster or combat registration."""

import hashlib
import json
from dataclasses import replace
from math import cos, isclose, radians, sin
from pathlib import Path
from typing import Any

import pytest

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.fitted_geometry import apply_fit
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitFactoryError, UnitInstance
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
    WargearSelection,
)
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.physical_model import models_overlap_physically, physical_top
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume

_RAW = (Path(__file__).parents[1] / "data" / "stock-vehicles.json").read_bytes()
assert (
    hashlib.sha256(_RAW).hexdigest()
    == "24c0ed5ab446dd5d43edd8e5374247095dcd5ea759eaba5e2ef44b4eae6f2217"
)
_ROWS: dict[str, Any] = json.loads(_RAW)


@pytest.mark.parametrize(
    ("route", "style", "parts", "total"),
    [
        ("astra-militarum/units/leman-russ-battle-tank", "bare", 3, 18),
        ("astra-militarum/units/leman-russ-battle-tank", "paired", 5, 72),
        ("astra-militarum/units/leman-russ-commander", "bare", 3, 1),
        ("ynnari/units/ynnari-raider", "raider", 6, 2),
        ("drukhari/units/raider", "raider", 6, 2),
        ("drukhari/units/ravager", "ravager", 8, 4),
    ],
)
def test_stock_frame_loadouts(route: str, style: str, parts: int, total: int) -> None:
    row = _ROWS[route]
    catalog = ArmyCatalog.from_payload(row["catalog"])
    (sheet,) = catalog.datasheets
    assert sheet.source_ids == (f"40k-app:v1008:{route}",)
    tank = style in {"bare", "paired"}
    fit = row["fits"][style]
    record = ModelGeometryCatalogRecord.from_payload(fit["record"])
    anchor = (
        ModelGeometryCatalogRecord.from_payload(row["fits"]["bare"]["record"]) if tank else record
    )
    factory = UnitFactory(catalog, (anchor,))
    choices = {o.option_id: o for o in sheet.wargear_options}
    assert len(fit["options"]) == total
    accepted = 0
    for counts in fit["options"]:
        selected: list[WargearSelection] = []
        for key, n in counts.items():
            option = choices[key]
            (gear,) = option.allowed_wargear_ids
            bearer = (WargearBearerAssignment(gear, 1, n),) if n > 1 else ()
            selected.append(WargearSelection(key, option.model_profile_id, (gear,), n, bearer))
        profile = ModelProfileSelection(
            record.model_profile_id, 1, record.stable_identity() if tank else None
        )
        pick = UnitMusterSelection("stock", sheet.datasheet_id, (profile,), tuple(selected))

        def build(proposal: UnitMusterSelection) -> UnitInstance:
            return factory.instantiate_unit(
                army_id="fixture",
                selection=UnitMusterSelection.from_payload(proposal.to_payload()),
                datasheet=sheet,
            )

        if len(counts) != int(style == "paired"):
            with pytest.raises(UnitFactoryError, match="loadout" if tank else "No approved hull"):
                build(pick)
            continue
        unit = build(pick)
        restored = UnitInstance.from_payload(unit.to_payload())
        assert apply_fit(factory, restored) == unit
        (model,) = restored.own_models
        assert model.geometry.geometry_source_id == record.stable_identity()
        if style == "raider":
            # Shared hull, separate model and equipment sources.
            yn = route == "ynnari/units/ynnari-raider"
            other = "drukhari/units/raider" if yn else "ynnari/units/ynnari-raider"
            assert sheet.keywords.faction_keywords == (("YNNARI",) if yn else ("DRUKHARI",))
            weapons = {w.wargear_id: w.name for w in catalog.wargear}
            assert {weapons[key] for key in model.wargear_ids} == {
                "dark lance",
                "bladevanes" if yn else "bladevanes and chainsnares",
            }
            foreign = ModelGeometryCatalogRecord.from_payload(
                _ROWS[other]["fits"]["raider"]["record"]
            )
            with pytest.raises(UnitFactoryError, match="unknown model profiles"):
                UnitFactory(catalog, (foreign,)).instantiate_unit(
                    army_id="fixture", selection=pick, datasheet=sheet
                )
        placed = geometry_model_at_pose(model=model, pose=Pose.at(20, 22, 0, 37))
        assert Model.from_payload(placed.to_payload()) == placed
        assert placed.measures_every_part
        assert len(placed.rules_distance_subjects()) == parts
        assert isclose(physical_top(placed) * 25.4, 78 if tank else 115)
        assert isclose(placed.volume.height * 25.4, 52 if tank else 3)
        if tank:
            altered = unit.to_payload()
            altered["own_models"][0]["wargear_ids"].pop()
            with pytest.raises(UnitFactoryError, match="Registered hull loadout"):
                UnitInstance.from_payload(altered)
            rejected: list[tuple[str | None, str]] = [(None, "explicit")]
            if route == "astra-militarum/units/leman-russ-commander":
                assert {"CHARACTER", "OFFICER"} <= set(sheet.keywords.keywords)
                sibling = _ROWS["astra-militarum/units/leman-russ-battle-tank"]["fits"]["bare"]
                foreign = ModelGeometryCatalogRecord.from_payload(sibling["record"])
                with pytest.raises(UnitFactoryError, match="unknown model profiles"):
                    UnitFactory(catalog, (foreign,))
            else:
                other = row["fits"]["bare" if style == "paired" else "paired"]
                other_key = ModelGeometryCatalogRecord.from_payload(
                    other["record"]
                ).stable_identity()
                rejected.append((other_key, "loadout"))
            for layout, reason in rejected:
                with pytest.raises(UnitFactoryError, match=reason):
                    build(
                        replace(
                            pick,
                            model_profile_selections=(
                                replace(profile, geometry_variant_id=layout),
                            ),
                        )
                    )
        checks = (
            [(99, 0, 60, True), (99, 0, 56, False), (101, 0, 60, False)]
            if tank
            else [
                (93, 0, 17, True),
                (96, 0, 17, False),
                (80, 0, 17, False),
                (-85, 0, 28, True),
                (-87, 0, 28, False),
                (0, 0, 20, False),
            ]
        )
        for side in (-1, 1):
            checks.append((0, 48 * side, 40, style in {"paired", "ravager"}))
            checks.append((0, 48 * side, 16, False))
        c, s = cos(radians(37)), sin(radians(37))
        for x, y, z, blocked in checks:
            pose = Pose.at(20 + (x * c - y * s) / 25.4, 22 + (x * s + y * c) / 25.4, z / 25.4)
            probe = Model("probe", pose, CircularBase(0.25 / 25.4), ModelVolume(0.25 / 25.4))
            assert models_overlap_physically(placed, probe) is blocked
            assert models_overlap_physically(probe, placed) is blocked
        accepted += 1
    assert accepted == (4 if style == "paired" else 1)
