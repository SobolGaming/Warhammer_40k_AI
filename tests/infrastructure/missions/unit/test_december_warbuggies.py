"""The Warbuggy's physical Rivet Kannon replaces both Mek Speshul profiles on that bearer."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.support.december_deployment import mirrored_support_config
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearBearerAssignment,
    WargearSelection,
)
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.base import OvalBase
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_DATA = Path(__file__).parents[3] / "data"
_ID = "draft-sheet:40k-app:v1008:orks/units/warbuggies"


def _load(name: str, pin: str) -> dict[str, Any]:
    raw = (_DATA / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pin
    data: dict[str, Any] = json.loads(raw)
    return data


def _fixture() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], ArmyMusterRequest]:
    # Reuse the War Horde and Beastboss in the registered role scenario.
    base = _load(
        "december-role-controls.json",
        "a39162e31332cdb452b0deaaf3998724ad80ef77f0c2ff1d006d541b5c947b7f",
    )["orks/units/squighog-boyz"]
    row = _load(
        "december-warbuggies.json",
        "d6df2c47cf363c6b379f766bc8e6c7ef184559d5133e424cadcedfee24894525",
    )
    catalog = base["army_catalog"]
    catalog["catalog_id"] = "december-warbuggies"
    catalog["datasheets"].append(row["sheet"])
    catalog["wargear"].extend(row["gear"].values())
    catalog["source_ids"].extend(row["sheet"]["source_ids"])
    catalog["detachments"][0]["unit_datasheet_ids"].append(_ID)
    cat = ArmyCatalog.from_payload(catalog)
    geo = tuple(
        ModelGeometryCatalogRecord.from_payload(g)
        for g in (*base["model_geometries"], *row["geometry"].values())
    )
    return (
        cat,
        geo,
        replace(ArmyMusterRequest.from_payload(base["army"]), catalog_id=cat.catalog_id),
    )


def _choose(cat: ArmyCatalog, n: int, rivets: tuple[int, ...]) -> UnitMusterSelection:
    sheet = cat.datasheet_by_id(_ID)
    (model,) = sheet.model_profiles
    (option,) = [v for v in sheet.wargear_options if v.effects]
    (gear,) = option.allowed_wargear_ids
    assignment = tuple(WargearBearerAssignment(gear, i, 1) for i in rivets)
    mid = model.model_profile_id
    picked = (
        (WargearSelection(option.option_id, mid, (gear,), len(rivets), assignment),)
        if rivets
        else ()
    )
    return UnitMusterSelection("source-one", _ID, (ModelProfileSelection(mid, n),), picked)


def _request(
    cat: ArmyCatalog, source: ArmyMusterRequest, n: int, rivets: tuple[int, ...]
) -> ArmyMusterRequest:
    request = replace(source, unit_selections=(source.unit_selections[0], _choose(cat, n, rivets)))
    quote = calculate_mfm_army_points(catalog=cat, request=request)
    actual = replace(
        request,
        unit_points=quote.roster_unit_point_values(),
        points_source_package_id=prices.roster_prices("orks").source_package_id,
    )
    validate_current_mfm_points(catalog=cat, request=actual)
    return actual


@pytest.mark.parametrize(
    ("n", "rivets"), [(1, ()), (1, (1,)), (2, ()), (2, (1,)), (2, (2,)), (2, (1, 2))]
)
def test_warbuggy_per_model_replacement(n: int, rivets: tuple[int, ...]) -> None:
    cat, geo, source = _fixture()
    req = _request(cat, source, n, rivets)
    (price,) = [x for x in req.unit_points if x.unit_selection_id == "source-one"]
    assert price.points == {1: 70, 2: 130}[n]
    assert price.source_id.split(";")[0] == "gw-11e-mfm-2026-12:faction:orks:unit:units-warbuggies"
    army = muster_army(catalog=cat, request=req, model_geometries=geo)
    assert army.roster_legality_report.is_legal
    (unit,) = [u for u in army.units if u.datasheet_id == _ID]
    assert len(unit.own_models) == n
    for model in unit.own_models:
        ordinal = int(model.model_instance_id.split(":")[-1])
        gun = "Rivet Kannon" if ordinal in rivets else "Mek Speshul"
        assert len(model.wargear_ids) == 3
        profiles = equipped_weapon_profile_instances_for_model(model=model, army_catalog=cat)
        assert len(profiles) == 4
        assert {w.weapon_profile.name for w in profiles} == {
            "Spiked Ram",
            "Extra Dakka",
            f"{gun} (Aimed)",
            f"{gun} (Point Blank)",
        }
    wrong = replace(
        req,
        unit_points=tuple(
            replace(x, points=200 - price.points) if x == price else x for x in req.unit_points
        ),
    )
    with pytest.raises(ArmyPointsError, match="Roster points differ"):
        validate_current_mfm_points(catalog=cat, request=wrong)


def test_warbuggy_rejects_impossible_bearers_and_sizes() -> None:
    cat, geo, source = _fixture()
    req = _request(cat, source, 2, ())
    for n, ordinals, why in [
        (1, (2,), "missing model ordinal"),
        (2, (3,), "missing model ordinal"),
        (3, (), "exceeds datasheet maximum"),
    ]:
        bad = replace(req, unit_selections=(req.unit_selections[0], _choose(cat, n, ordinals)))
        result = validate_roster_legality(catalog=cat, request=bad, model_geometries=geo)
        assert not result.is_legal
        assert any(
            v.violation_code == "unit_selection_invalid" and why in v.message
            for v in result.violations
        )
    with pytest.raises(ListValidationError, match="duplicate wargear/model pairs"):
        _choose(cat, 2, (1, 1))


@pytest.mark.parametrize(("n", "rivets"), [(1, ()), (2, (2,))])
def test_warbuggy_oval_deployment(n: int, rivets: tuple[int, ...]) -> None:
    cat, geo, source = _fixture()
    req = _request(cat, source, n, rivets)
    cfg = mirrored_support_config(req, cat, geo, "matched-warbuggies")
    s = LocalGameSession()
    s.start(cfg)

    def place(index: int, actor: str, model: str) -> Pose:
        x = 3.0 if ":warlord:" in model else 7 + 4.5 * (int(model.split(":")[-1]) - 1)
        y = 51
        if actor == "player-b":
            x, y = 44 - x, 60 - y
        return Pose.at(x, y, facing_degrees=90)

    placements = 0
    for i in range(18):
        pending = s.advance_until_decision_or_terminal().decision_request
        assert pending is not None
        kind = pending.decision_type
        if kind == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                s.lifecycle, request=pending, pose_factory=place
            )
            result = s.submit_parameterized_payload(
                request_id=pending.request_id, result_id=f"buggy:{i}", payload=payload
            )
            placements += 1
        else:
            assert kind in ("select_secondary_missions", "select_deployment_unit")
            choice = (
                "fixed:assassination:bring_it_down"
                if kind == "select_secondary_missions"
                else pending.options[0].option_id
            )
            result = s.submit_option(
                request_id=pending.request_id, result_id=f"buggy:{i}", option_id=choice
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID
        if placements == 4:
            break
    assert placements == 4
    state = s.lifecycle.state
    assert state is not None
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        models = present_geometry_models_for_rules_unit(
            state=state, unit_instance_id=army.army_id + ":source-one"
        )
        assert len(models) == n
        for physical in models:
            assert not physical.measures_every_part
            assert physical.base == OvalBase(150 / 25.4, 95 / 25.4)
            assert physical.volume.height == 68 / 25.4
    saved: dict[str, Any] = json.loads(json.dumps(s.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]
