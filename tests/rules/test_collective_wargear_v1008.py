import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from tests.support.collective_muster import replay_muster
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear_selection_limits import (
    DatasheetWargearSelectionLimit,
    WargearSelectionLimitError,
)
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.structured_wargear_allocation import allocate_structured_wargear
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment


def test_necron_whole_profile_exchange() -> None:
    """Batch 20 cards 56 and 59. Printed 5/10 endpoints, ordinary and collective loadouts."""
    data = (Path(__file__).parents[1] / "data/collective-wargear-v1008.json").read_bytes()
    assert (
        sha256(data).hexdigest()
        == "9d991472eabe5506fe774e1b41cc4111735d32278ec77ed9e97befa780a5b5ee"
    )
    raw = json.loads(data)
    catalog = ArmyCatalog.from_payload(raw["army_catalog"])
    geo = tuple(ModelGeometryCatalogRecord.from_payload(v) for v in raw["model_geometries"])
    requests = tuple(ArmyMusterRequest.from_payload(v) for v in raw["army_muster_requests"])
    five, ten = requests
    session = replay_muster(catalog, geo, requests, "collective")
    state = session.lifecycle.state
    assert state is not None
    for index, source in enumerate(
        (
            "a3dce2ebca3236123d734fb8608c60ac19f13c151ee228b1d2c5d3a98ce9fd9b",
            "6ee810811fbc18d8842d6f800ca596b1b046829b93f2ffda6d251441af053851",
        ),
        start=1,
    ):
        unit = ten.unit_selections[index]
        (selection,) = unit.wargear_selections
        sheet = catalog.datasheet_by_id(unit.datasheet_id)
        (option,) = [o for o in sheet.wargear_options if o.option_id == selection.option_id]
        assert option.source_ids == ("40k-app:v1008:" + source,)
        limit = option.selection_limit
        assert limit is not None
        _check_limit(limit)
        stock = next(e.replaced_wargear_id for e in option.effects if e.replaced_wargear_id)
        weapon = next(g for g in catalog.wargear if g.wargear_id == stock)
        assert len(weapon.weapon_profiles) == index
        marks = tuple(
            WargearBearerAssignment(model_ordinal=i, wargear_id=g, selection_count=1)
            for i in range(1, 11)
            for g in selection.wargear_ids
        )
        for n, req in ((10, ten), (5, five)):
            guard = req.unit_selections[index]
            full = replace(selection, selection_count=None, bearer_assignments=marks[: 2 * n])
            partials = [
                partial
                for k in range(1, n)
                for partial in (
                    replace(selection, selection_count=k),
                    replace(full, bearer_assignments=marks[: 2 * k]),
                )
            ]
            partials.extend(
                (
                    replace(
                        full,
                        bearer_assignments=tuple(
                            replace(m, selection_count=2) if m.model_ordinal == 1 else m
                            for m in marks[: 2 * n - 2]
                        ),
                    ),
                    replace(full, bearer_assignments=marks[: 2 * n - 1]),
                    replace(
                        full,
                        bearer_assignments=(
                            *marks[: 2 * n - 1],
                            replace(marks[2 * n - 1], model_ordinal=n + 1),
                        ),
                    ),
                    replace(selection, selection_count=n + 1),
                )
            )
            for partial in partials:
                wrong = replace(
                    req,
                    unit_selections=tuple(
                        replace(u, wargear_selections=(partial,)) if u == guard else u
                        for u in req.unit_selections
                    ),
                )
                before = wrong.to_payload()
                report = validate_roster_legality(
                    catalog=catalog, request=wrong, model_geometries=geo
                )
                assert not report.is_legal
                with pytest.raises(ArmyMusteringError):
                    muster_army(catalog=catalog, request=wrong, model_geometries=geo)
                assert wrong.to_payload() == before
            legal = replace(
                req,
                unit_selections=tuple(
                    replace(u, wargear_selections=(full,)) if u == guard else u
                    for u in req.unit_selections
                ),
            )
            army = muster_army(catalog=catalog, request=legal, model_geometries=geo)
            group = next(u for u in army.units if u.datasheet_id == sheet.datasheet_id)
            assert len(group.own_models) == n
            assert all(
                sorted(m.wargear_ids) == sorted(selection.wargear_ids) for m in group.own_models
            )
        ids = tuple(str(i) for i in range(10))
        stocks = {i: [stock] for i in ids}
        half = replace(selection, selection_count=5)
        with pytest.raises(ListValidationError, match="every model"):
            allocate_structured_wargear(
                selections=((option, half),),
                model_ids_by_profile={option.model_profile_id: ids},
                stocks=stocks,
                error_type=ListValidationError,
            )
        assert stocks == {i: [stock] for i in ids}
        free = replace(option, selection_limit=replace(limit, require_all_profile_models=False))
        allocate_structured_wargear(
            selections=((free, half),),
            model_ids_by_profile={option.model_profile_id: ids},
            stocks=stocks,
            error_type=ListValidationError,
        )
        assert sum(v == [stock] for v in stocks.values()) == 5
        for restored, n, gear in zip(
            state.army_definitions, (5, 10), ((stock,), selection.wargear_ids), strict=True
        ):
            body = next(u for u in restored.units if u.datasheet_id == sheet.datasheet_id)
            assert len(body.own_models) == n
            assert all(sorted(m.wargear_ids) == sorted(gear) for m in body.own_models)


def _check_limit(limit: DatasheetWargearSelectionLimit) -> None:
    assert limit.require_all_profile_models
    assert DatasheetWargearSelectionLimit.from_payload(limit.to_payload()) == limit
    assert (
        "require_all_profile_models"
        not in replace(limit, require_all_profile_models=False).to_payload()
    )
    with pytest.raises(WargearSelectionLimitError, match="one physical"):
        replace(limit, max_option_selections_per_increment=2, max_group_selections_per_increment=2)
    with pytest.raises(WargearSelectionLimitError, match="one physical"):
        replace(limit, unit_resource_kind="counter", unit_resource_amount_per_selection=1)
    for value in (1, None):
        bad = json.loads(json.dumps(limit.to_payload()))
        bad["require_all_profile_models"] = value
        with pytest.raises(WargearSelectionLimitError, match="boolean"):
            DatasheetWargearSelectionLimit.from_payload(bad)
