"""Physical position witnesses only. No inferred kit or warlord eligibility."""

import json
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
from pathlib import Path

import pytest

from warhammer40k_core.core.datasheet import DatasheetWargearOption, ModelProfileDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.unit_coherency import UnitCoherencyContext
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.physical_model import models_overlap_physically
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.event_companion_2026_06 import (
    base_size_source_rows,
)


def test_talonstrike_physical_group() -> None:
    b = (Path(__file__).parents[3] / "data" / "december-talonstrike.json").read_bytes()
    assert (
        sha256(b).hexdigest() == "5271286aaf9bc6cdcbf9f09b7c1d05d56ddc243da657bbdf1bc4337777564877"
    )
    data = json.loads(b)
    geo = {
        a["model_profile_id"]: ModelGeometry.from_catalog_record(
            ModelGeometryCatalogRecord.from_payload(a)
        )
        for a in data["geometry"]
    }
    names = {gear["wargear_id"]: gear["name"] for gear in data["wargear"]}
    default = tuple(DatasheetWargearOption.from_payload(v) for v in data["default_options"])
    models: list[Model] = []
    for row, (n, mm, h) in zip(
        data["profiles"], ((1, 32, 54), (5, 32, 54), (4, 40, 68)), strict=True
    ):
        profile = ModelProfileDefinition.from_payload(row)
        mid = profile.model_profile_id
        geometry = geo[mid]
        assert profile.base_size.diameter_mm == mm
        assert geometry.base_shape() == CircularBase(mm / 50.8)
        assert geometry.height_inches == h / 25.4
        assert sorted(
            names[g] for x in default if x.model_profile_id == mid for g in x.default_wargear_ids
        ) == (
            ["assault bolters", "ceramite fists"] if n == 4 else ["chainsword", "heavy bolt pistol"]
        )
        for j in range(n):
            k = len(models)
            x = 2 + (k % 5) * (1.35 if k < 5 else 1.62)
            y = 4 if k < 5 else 5.7
            models.append(
                Model(
                    f"{mid}:{j + 1:03}",
                    Pose.at(x, y),
                    geometry.base_shape(),
                    ModelVolume(geometry.height_inches),
                )
            )
    restored = tuple(Model.from_payload(json.loads(json.dumps(m.to_payload()))) for m in models)
    assert restored == tuple(models)
    assert len(restored) == 10
    descriptor = RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27()
    ctx = UnitCoherencyContext.from_ruleset_descriptor(
        descriptor, unit_instance_id="role:talonstrike"
    )
    assert not any(models_overlap_physically(a, b) for a, b in combinations(restored, 2))
    assert ctx.validate_models(restored).is_coherent
    assert ctx.validate_models(restored) == ctx.validate_models(tuple(models))
    assert not models_overlap_physically(models[0], models[1])
    first_heavy = replace(models[6], pose=models[1].pose)
    assert models_overlap_physically(models[0], first_heavy)
    left = replace(models[-1], pose=Pose.at(14, 5.7))
    denied = ctx.validate_models((*restored[:-1], left))
    assert not denied.is_coherent
    assert left.model_id in denied.offending_model_instance_ids
    faction = prices.roster_prices("deathwatch").faction_by_id("deathwatch")
    (gladius,) = (d for d in faction.detachments if d.detachment_id == "gladius-task-force")
    assert (
        gladius.source_id == "gw-11e-mfm-2026-12:faction:deathwatch:detachment:gladius-task-force"
    )
    assert gladius.detachment_point_cost == 3
    assert gladius.allowed_force_disposition_ids == ("take-and-hold", "priority-assets")
    record = faction.unit_by_id("talonstrike-kill-team")
    assert (
        record.source_id == "gw-11e-mfm-2026-12:faction:deathwatch:unit:units-talonstrike-kill-team"
    )
    for number, amount in enumerate((280, 280, 300), 1):
        (row,) = record.cost_bracket_for_unit_number(number).rows
        assert row.model_count == len(restored)
        assert row.points == amount


def test_warboss_kit_does_not_change_other_bosses() -> None:
    roles = {
        v.unit_name: v.canonical_base_size
        for v in base_size_source_rows()
        if v.source_page in (82, 83)
    }
    expect = {
        "Warboss": 40,
        "Warboss (Armageddon)": 50,
        "Bigboss": 40,
        "Boyz": 32,
        "Boyz: Boss Nob (Armageddon)": 40,
        "Nobz": 32,
        "Breaka Boyz": 32,
        "Breaka Boyz: Boss Nob": 40,
    }

    def diameter(role: str) -> float:
        size = roles[role]
        assert size is not None
        assert size.diameter_mm is not None
        return size.diameter_mm

    assert {k: diameter(k) for k in expect} == expect
    a = Pose.at(0, 0)
    b = Pose.at(1.70, 0)
    body = CircularBase(diameter("Bigboss") / 50.8)
    assert not body.overlaps(a, CircularBase(diameter("Warboss") / 50.8), b)
    assert body.overlaps(a, CircularBase(diameter("Warboss (Armageddon)") / 50.8), b)


@pytest.mark.parametrize(
    ("route", "size", "cost", "warlord", "stop"),
    [
        ("orks/units/squighog-boyz", 4, 120, 85, "select_faction_rule_command_phase_start_option"),
        ("orks/units/squighog-boyz", 8, 240, 85, "select_faction_rule_command_phase_start_option"),
        ("tau-empire/units/kroot-farstalkers", 12, 75, 45, "select_movement_unit"),
    ],
)
def test_role_overlap_and_checkpoint(
    route: str, size: int, cost: int, warlord: int, stop: str
) -> None:
    from copy import deepcopy
    from typing import Any

    from tests.deployment_submission_helpers import (
        DeploymentPoseFactory,
        deployment_placement_payload_for_request,
    )
    from tests.support.december_deployment import mirrored_support_config
    from warhammer40k_core.adapters.local_session import LocalGameSession
    from warhammer40k_core.core.army_catalog import ArmyCatalog
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.army_points import (
        calculate_mfm_army_points,
        validate_current_mfm_points,
    )
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
    from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit

    raw = (Path(__file__).parents[3] / "data" / "december-role-controls.json").read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "a39162e31332cdb452b0deaaf3998724ad80ef77f0c2ff1d006d541b5c947b7f"
    )
    row = json.loads(raw)[route]
    cat = ArmyCatalog.from_payload(row["army_catalog"])
    geo = tuple(ModelGeometryCatalogRecord.from_payload(v) for v in row["model_geometries"])
    original = ArmyMusterRequest.from_payload(row["army"])
    if size == 8:
        boss, squad = original.unit_selections
        doubled = tuple(
            replace(m, model_count=2 * m.model_count) for m in squad.model_profile_selections
        )
        original = replace(
            original, unit_selections=(boss, replace(squad, model_profile_selections=doubled))
        )
    quote = calculate_mfm_army_points(catalog=cat, request=original)
    first = replace(
        original,
        unit_points=quote.roster_unit_point_values(),
        points_source_package_id=prices.roster_prices(
            original.detachment_selection.faction_id
        ).source_package_id,
    )
    assert {x.unit_selection_id: x.points for x in first.unit_points} == {
        "source-one": cost,
        "warlord": warlord,
    }
    validate_current_mfm_points(catalog=cat, request=first)
    cfg = mirrored_support_config(first, cat, geo, row["game_id"])
    session = LocalGameSession()
    session.start(cfg)
    lead, regular = row["lead"], row["regular"]

    def layout(swap: bool) -> DeploymentPoseFactory:
        points: dict[str, tuple[float, float]] = deepcopy(row["placement"])
        if size == 8:
            points = {lead + ":001": (5.5, 58), lead + ":002": (8.9 if swap else 9.1, 58)}
            for j, pos in enumerate(
                ((2, 58), (12.6, 58), (2, 55.8), (5.5, 55.8), (9.1, 55.8), (12.6, 55.8)), 1
            ):
                points[f"{regular}:{j:03d}"] = pos
        elif swap:
            a, b = lead + ":001", regular + ":001"
            points[a], points[b] = points[b], points[a]

        def pose(_index: int, actor: str, model: str) -> Pose:
            leader_pos = (19, 57) if size == 8 else (9.5, 53)
            x, y = leader_pos if ":warlord:" in model else points[model.split(":source-one:")[1]]
            return Pose.at(x, y) if actor == "player-a" else Pose.at(44 - x, 60 - y)

        return pose

    rejected: list[str] = []
    restored = False
    for index in range(11):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        if req.decision_type == stop:
            break
        rid = "muster" if index == 0 else f"role:{index - 1}"
        if req.decision_type == "submit_deployment_placement":
            good = deployment_placement_payload_for_request(
                session.lifecycle, request=req, pose_factory=layout(False)
            )
            if ":source-one:" in json.dumps(good):
                snap = session.to_persistence_payload()
                failure = session.submit_parameterized_payload(
                    request_id=req.request_id,
                    result_id=f"reject:{index - 1}",
                    payload=deployment_placement_payload_for_request(
                        session.lifecycle, request=req, pose_factory=layout(True)
                    ),
                )
                assert failure.status_kind is LifecycleStatusKind.INVALID
                detail = json.loads(json.dumps(failure.payload))
                assert detail["invalid_reason"] == "deployment_placement_invalid"
                (violation,) = detail["violations"]
                assert violation["violation_code"] == "model_overlap"
                assert req.actor_id is not None
                prefix = f"army-{req.actor_id[-1]}:source-one:"
                assert {violation["model_instance_id"], violation["blocker_id"]} == {
                    prefix + lead + ":001",
                    prefix + (lead if size == 8 else regular) + ":002",
                }
                assert session.to_persistence_payload() == snap
                rejected.append(req.actor_id)
            result = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=rid, payload=good
            )
            if len(rejected) == 2 and not restored:
                checkpoint = session.to_persistence_payload()
                session = LocalGameSession.from_persistence_payload(deepcopy(checkpoint))
                assert session.to_persistence_payload() == checkpoint
                restored = True
        else:
            assert req.decision_type in ("select_secondary_missions", "select_deployment_unit")
            option = (
                "fixed:assassination:bring_it_down"
                if req.decision_type == "select_secondary_missions"
                else req.options[0].option_id
            )
            result = session.submit_option(
                request_id=req.request_id, result_id=rid, option_id=option
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID
    else:
        pytest.fail("Expected the next phase choice after deployment")
    assert restored
    assert sorted(rejected) == ["player-a", "player-b"]
    assert len(session.lifecycle.decision_controller.records) == 10
    state = session.lifecycle.state
    assert state is not None
    for army in state.army_definitions:
        (unit,) = [u for u in army.units if u.datasheet_id == "draft-sheet:40k-app:v1008:" + route]
        for profile, j, expected in row["expected"]:
            (bearer,) = [
                m
                for m in unit.own_models
                if m.model_profile_id == profile and m.model_instance_id.endswith(f":{j:03d}")
            ]
            assert bearer.base_size.to_payload() == expected
        models = present_geometry_models_for_rules_unit(
            state=state, unit_instance_id=army.army_id + ":source-one"
        )
        assert len(models) == size
        if size == 8:
            left, right = sorted(
                (m for m in models if lead in m.model_id), key=lambda m: m.model_id
            )
            assert abs(left.rules_horizontal_distance_to(right) - (3.6 - 90 / 25.4)) < 1e-7
            assert right.base == left.base
            special = left
        else:
            (special,) = [m for m in models if lead in m.model_id]
        (ordinary,) = [m for m in models if m.model_id.endswith(regular + ":001")]
        center, diameters = (3.5, 165) if size in (4, 8) else (1.4, 60.5)
        assert abs(special.pose.distance_2d_to(ordinary.pose) - center) < 1e-8
        assert (
            abs(special.rules_horizontal_distance_to(ordinary) - (center - diameters / 50.8)) < 1e-7
        )
    saved: dict[str, Any] = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]
