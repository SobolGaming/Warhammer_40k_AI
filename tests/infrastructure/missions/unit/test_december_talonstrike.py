"""Deathwatch Gladius default roster. Optional Watch Master remains unattached."""

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Any

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.support.december_deployment import mirrored_support_config
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    validate_roster_legality,
)
from warhammer40k_core.engine.army_points import (
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

_DATA = Path(__file__).parents[3] / "data"


def _load(name: str, pin: str) -> dict[str, Any]:
    raw = (_DATA / name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == pin
    data: dict[str, Any] = json.loads(raw)
    return data


def _fixture() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...], ArmyMusterRequest]:
    # The test catalog only offers printed default equipment and the two selected units.
    base = _load(
        "december-watch-master-default.json",
        "4cffc0d3d9a6d1264fdd3ea1547b49360bc00a51ea3c86236a09a0ab4d5d0229",
    )
    row = _load(
        "december-talonstrike.json",
        "5271286aaf9bc6cdcbf9f09b7c1d05d56ddc243da657bbdf1bc4337777564877",
    )
    catalog = base["catalog"]
    catalog["datasheets"][1].update(
        model_profiles=row["profiles"], wargear_options=row["default_options"]
    )
    catalog["wargear"].extend(row["wargear"])
    cat = ArmyCatalog.from_payload(catalog)
    geo = tuple(
        ModelGeometryCatalogRecord.from_payload(g) for g in (*base["geometry"], *row["geometry"])
    )
    request = ArmyMusterRequest.from_payload(base["army"])
    ledger = prices.roster_prices("deathwatch")
    (det,) = [
        d
        for d in ledger.faction_by_id("deathwatch").detachments
        if d.detachment_id == "gladius-task-force"
    ]
    assert det.detachment_point_cost == 3
    assert det.force_disposition_ids is not None
    assert set(det.force_disposition_ids) == {"priority-assets", "take-and-hold"}
    assert catalog["detachments"][0]["source_ids"] == [det.source_id]
    quote = calculate_mfm_army_points(catalog=cat, request=request)
    req = replace(
        request,
        unit_points=quote.roster_unit_point_values(),
        points_source_package_id=ledger.source_package_id,
    )
    validate_current_mfm_points(catalog=cat, request=req)
    assert {(x.points, x.source_id.split(";")[0]) for x in req.unit_points} == {
        (105, "gw-11e-mfm-2026-12:faction:deathwatch:unit:units-watch-master"),
        (280, "gw-11e-mfm-2026-12:faction:deathwatch:unit:units-talonstrike-kill-team"),
    }
    return cat, geo, req


def test_talonstrike_ten_does_not_allow_role_transfers() -> None:
    cat, geo, req = _fixture()
    leader, squad = req.unit_selections
    assert tuple(m.model_count for m in squad.model_profile_selections) == (1, 5, 4)
    for counts, reason in [
        ((1, 4, 5), "below datasheet minimum"),
        ((1, 6, 3), "exceeds datasheet maximum"),
        ((0, 6, 4), "required composition"),
        ((2, 4, 4), "exceeds datasheet maximum"),
    ]:
        changed = replace(
            squad,
            model_profile_selections=tuple(
                replace(m, model_count=n)
                for m, n in zip(squad.model_profile_selections, counts, strict=True)
                if n
            ),
        )
        result = validate_roster_legality(
            catalog=cat,
            model_geometries=geo,
            request=replace(req, unit_selections=(leader, changed)),
        )
        assert not result.is_legal
        assert any(
            v.violation_code == "unit_selection_invalid" and reason in v.message
            for v in result.violations
        )


def test_talonstrike_default_deployment() -> None:
    cat, geo, req = _fixture()
    cfg = mirrored_support_config(req, cat, geo, "matched-talonstrike")
    s = LocalGameSession()
    s.start(cfg)

    def place(index: int, actor: str, model: str) -> Pose:
        x, y = (3, 55) if ":warlord:" in model else (3 + 2 * (index % 5), 50 + 2 * (index // 5))
        if actor == "player-b":
            x, y = 44 - x, 60 - y
        return Pose.at(x, y)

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
                request_id=pending.request_id, result_id=f"talon:{i}", payload=payload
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
                request_id=pending.request_id, result_id=f"talon:{i}", option_id=choice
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

        assert len(models) == 10
        by_id = {model.model_id: model for model in models}
        squad = req.unit_selections[1]
        (unit,) = [u for u in army.units if u.datasheet_id == squad.datasheet_id]
        assert set(by_id) == {m.model_instance_id for m in unit.own_models}
        gear = {x.wargear_id: x.name for x in cat.wargear}
        for role, (count, mm, h) in zip(
            squad.model_profile_selections, ((1, 32, 54), (5, 32, 54), (4, 40, 68)), strict=True
        ):
            bearers = [m for m in unit.own_models if m.model_profile_id == role.model_profile_id]
            assert len(bearers) == count
            expected = (
                ["assault bolters", "ceramite fists"]
                if count == 4
                else ["chainsword", "heavy bolt pistol"]
            )
            for m in bearers:
                physical = by_id[m.model_instance_id]
                assert not physical.measures_every_part
                assert physical.base == CircularBase(mm / 50.8)
                assert physical.volume.height == h / 25.4
                assert sorted(gear[k] for k in m.wargear_ids) == expected
    saved: dict[str, Any] = json.loads(json.dumps(s.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]
