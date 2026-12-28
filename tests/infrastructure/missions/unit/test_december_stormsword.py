"""Stormsword prices follow occurrence order and physical mounts follow model identity."""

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
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, muster_army
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    calculate_mfm_army_points,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.geometry.physical_model import physical_prisms, physical_top
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm

_DATA = Path(__file__).resolve().parents[3] / "data"


@pytest.mark.parametrize(
    ("layouts", "loadouts"),
    [
        (("front", "rear"), ((), ())),
        (("rear", "both"), ((0,), (1,))),
        (("both", "front"), ((0, 2), ())),
    ],
)
def test_stormsword_occurrence_and_physical_mounts(
    layouts: tuple[str, str], loadouts: tuple[tuple[int, ...], tuple[int, ...]]
) -> None:
    raw = json.loads((_DATA / "december-fitted-bases.json").read_bytes())
    r = raw["routes"]["ratlings"]
    p = json.loads((_DATA / "registered_hull_v1.json").read_bytes())
    rows = {k: ModelGeometryCatalogRecord.from_payload(v) for k, v in p["records"].items()}
    commander = ModelGeometryCatalogRecord.from_payload(raw["geometries"][r["shapes"][1]])
    t = p["catalog"]
    base = deepcopy(r["catalog"])
    comm = base["datasheets"][0]
    tank = t["datasheets"][0]
    base["datasheets"] = [comm, tank]
    base["wargear"] = [
        w
        for w in base["wargear"]
        if w["wargear_id"]
        in (
            "draft-gear:8fe56aa5f3240d9f10b92656f8f7e46f0793069fb7adc451d46fde15bc1a3f51",
            "draft-gear:b719bd1060e90e5cab39ca3760b2bf491dcda95878b7f7a98ffde44073ee4242",
        )
    ] + t["wargear"]
    base["detachments"][0]["unit_datasheet_ids"] = [s["datasheet_id"] for s in base["datasheets"]]
    base["source_ids"] = base["factions"][0]["source_ids"] = comm["source_ids"] + tank["source_ids"]
    base["catalog_id"] = (
        "p02-test:" + hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()
    )
    cat = ArmyCatalog.from_payload(base)
    req = ArmyMusterRequest.from_payload(r["request"])
    opts = tuple(WargearSelection.from_payload(o) for o in p["options"])
    tanks = tuple(
        UnitMusterSelection(
            f"tank-{i}",
            tank["datasheet_id"],
            (
                ModelProfileSelection(
                    rows[name].model_profile_id, 1, geometry_variant_id=rows[name].stable_identity()
                ),
            ),
            tuple(opts[n] for n in loadouts[i]),
        )
        for i, name in enumerate(layouts)
    )
    core = replace(
        req,
        catalog_id=cat.catalog_id,
        unit_selections=(req.unit_selections[0], *tanks),
        unit_points=(),
        points_source_package_id=None,
        roster_legality_required=False,
    )
    u = (
        mfm.roster_prices("astra-militarum")
        .faction_by_id("astra-militarum")
        .unit_by_id("stormsword")
    )
    anchor = (commander, rows["both"])
    for reverse in (False, True):
        selections = tanks[::-1] if reverse else tanks
        draft = replace(core, unit_selections=(core.unit_selections[0], *selections))
        bill = calculate_mfm_army_points(catalog=cat, request=draft)
        lines = tuple(entry.roster_unit_point_value() for entry in bill.unit_lines)
        assert [x.points for x in lines] == [30, 430, 465]
        for i, line in enumerate(bill.unit_lines[1:], 1):
            bracket = u.cost_bracket_for_unit_number(i)
            assert line.unit_selection_id == selections[i - 1].unit_selection_id
            assert line.source_ids[:3] == (
                u.source_id,
                bracket.source_id,
                bracket.rows[0].source_id,
            )
            assert line.unit_number == i
            assert line.model_count == 1
        actual = replace(
            draft,
            unit_points=lines,
            points_source_package_id=mfm.source_package().source_package_id,
            roster_legality_required=True,
        )
        validate_current_mfm_points(catalog=cat, request=actual)
        with pytest.raises(ArmyPointsError, match="Roster points differ"):
            validate_current_mfm_points(
                catalog=cat,
                request=replace(
                    actual, unit_selections=(draft.unit_selections[0], *selections[::-1])
                ),
            )
        army = muster_army(catalog=cat, model_geometries=anchor, request=actual)
        assert army.roster_legality_report.is_legal
        for idx, name in enumerate(layouts):
            unit = next(x for x in army.units if x.unit_instance_id == f"{army.army_id}:tank-{idx}")
            (actor,) = unit.own_models
            assert actor.geometry.geometry_source_id == rows[name].stable_identity()
            assert actor.geometry.geometry_source_id in actor.source_ids
        if not reverse:
            cfg = mirrored_support_config(actual, cat, anchor, "guard-heavy")
            index = 1 if layouts[0] == "both" else 0
            alternate = rows["rear" if layouts[index] == "front" else "front"]
            _deploy(cfg, layouts, index, alternate.stable_identity())


def _deploy(cfg: GameConfig, layouts: tuple[str, str], index: int, alternate: str) -> None:
    s = LocalGameSession()
    s.start(cfg)

    def place(index: int, actor: str, mid: str) -> Pose:
        who = mid.split(":")[1]
        x, y = {"warlord": (20, 56), "tank-0": (6, 55), "tank-1": (36, 56)}[who]
        if actor == "player-b":
            return Pose.at(44 - x, 60 - y, facing_degrees=180)
        assert actor == "player-a"
        return Pose.at(x, y)

    placements = 0
    for i in range(24):
        pending = s.advance_until_decision_or_terminal().decision_request
        assert pending is not None
        kind = pending.decision_type
        if kind == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                s.lifecycle, request=pending, pose_factory=place
            )
            result = s.submit_parameterized_payload(
                request_id=pending.request_id, result_id=f"guard:{i}", payload=payload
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
                request_id=pending.request_id, result_id=f"guard:{i}", option_id=choice
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID
        if placements == 2 * (1 + len(layouts)):
            break
    assert placements == 2 * (1 + len(layouts))
    state = s.lifecycle.state
    assert state is not None
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        for idx, n in enumerate(layouts):
            (model,) = present_geometry_models_for_rules_unit(
                state=state, unit_instance_id=army.army_id + f":tank-{idx}"
            )
            assert not model.measures_every_part
            assert abs(physical_top(model) * 25.4 - 100) < 1e-8
            assert abs(model.volume.height * 25.4 - 58) < 1e-8
            assert len(physical_prisms(model)) == 4 + (4 if n == "both" else 2)
    saved: dict[str, Any] = json.loads(json.dumps(s.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]
    payload = json.loads(json.dumps(cfg.to_payload()))
    # A legal mount on its own is still wrong for this deployed copy.
    item = next(
        x
        for x in payload["army_muster_requests"][0]["unit_selections"]
        if x["unit_selection_id"] == f"tank-{index}"
    )
    item["model_profile_selections"][0]["geometry_variant_id"] = alternate
    changed = GameConfig.from_payload(payload)
    restored = json.loads(json.dumps(s.lifecycle.to_payload()))
    assert GameLifecycle.from_payload(deepcopy(restored)).to_payload() == restored
    restored["config"] = changed.to_payload()
    with pytest.raises(GameLifecycleError, match="army definitions do not match config"):
        GameLifecycle.from_payload(restored)
