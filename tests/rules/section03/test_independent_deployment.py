"""Strict December Convergence cohorts, separate from singleton geometry."""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from tests.deployment_submission_helpers import (
    deployment_placement_payload_for_request,
    deployment_proposal_for_request,
)
from tests.support.december_deployment import mirrored_support_config
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    ArmyMusterRequest,
    muster_army,
)
from warhammer40k_core.engine.army_points import (
    ArmyPointsError,
    mfm_roster_unit_point_values,
    validate_current_mfm_points,
)
from warhammer40k_core.engine.battlefield_state import BattlefieldScenario, PlacementError
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.first_placement import transition
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.reserves import ReserveUnitPointValue, StrategicReserveDeclaration
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.mfm_2026_12 import roster_prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.necron_constructs_v1008 import (
    construct_geometry,
)


def _data(name: str, pin: str) -> Any:
    raw = (Path(__file__).parents[2] / "data" / f"{name}.json").read_bytes()
    assert sha256(raw).hexdigest() == pin
    return json.loads(raw)


def test_original_price_brackets() -> None:
    unit = (
        roster_prices("necrons")
        .faction_by_id("necrons")
        .unit_by_record_id("units-convergence-of-dominion")
    )
    assert [(row.model_count, row.points) for row in unit.cost_bracket_for_unit_number(1).rows] == [
        (1, 60),
        (2, 120),
        (3, 180),
    ]


def _configuration(n: int) -> GameConfig:
    (r,) = [
        x
        for x in _data(
            "stock-fleet", "934340dad0bab968b74a675be4831d27e3ea4ba7ed5c9f38665bf22d325f1f2c"
        )
        if x["selection"]["datasheet_id"].endswith("/convergence-of-dominion")
    ]
    d = _data(
        "stock-necron-constructs",
        "c48d35185a7afd7ee5f6dcabc9d28ac5657de980ae7cb01a04c3370f1db1892f",
    )
    prior = ArmyCatalog.from_payload(d["catalog"])
    stock = ArmyCatalog.from_payload(r["catalog"])
    (sheet,) = stock.datasheets
    (group,) = sheet.composition
    assert (group.min_models, group.max_models) == (1, 3)
    multi = replace(sheet, composition=(replace(group, min_models=2),))
    (det,) = prior.detachments
    assert det.faction_id == "necrons"
    assert det.detachment_id == "hand-of-the-dynasty"
    assert stock.ruleset_id == prior.ruleset_id
    assert stock.source_package_id == prior.source_package_id
    assert sheet.keywords.faction_keywords == prior.datasheets[0].keywords.faction_keywords
    assert not any(s.datasheet_id == sheet.datasheet_id for s in prior.datasheets)
    cat = replace(
        prior,
        catalog_id="private:convergence-2-3",
        datasheets=(*prior.datasheets, multi),
        wargear=(*prior.wargear, *stock.wargear),
        source_ids=tuple(dict.fromkeys(prior.source_ids + stock.source_ids)),
    )
    geos = (
        ModelGeometryCatalogRecord.from_payload(d["warden"]),
        *(construct_geometry(k) for k in d["cases"]),
        ModelGeometryCatalogRecord.from_payload(r["record"]),
    )
    template = ArmyMusterRequest.from_payload(d["cases"]["monolith"]["request"])
    pick = UnitMusterSelection.from_payload(r["selection"])
    assert template.roster_legality_required
    assert not template.attachment_declarations

    unit = replace(
        pick,
        unit_selection_id="source-one",
        model_profile_selections=(replace(pick.model_profile_selections[0], model_count=n),),
    )
    req = replace(
        template, catalog_id=cat.catalog_id, unit_selections=(template.unit_selections[0], unit)
    )
    points = mfm_roster_unit_point_values(catalog=cat, request=req)
    req = replace(req, unit_points=points)
    validate_current_mfm_points(catalog=cat, request=req)
    assert len(points) == 2
    byid = {i.unit_selection_id: i for i in points}
    vehicle, warden = byid["source-one"], byid["warlord"]
    assert (vehicle.points, warden.points) == (n * 60, 50)
    assert vehicle.source_id.startswith(
        "gw-11e-mfm-2026-12:faction:necrons:unit:units-convergence-of-dominion;"
    )
    assert ArmyMusterRequest.from_payload(req.to_payload()) == req
    for wrong in [
        replace(req, points_source_package_id=None),
        replace(req, unit_points=(replace(vehicle, points=vehicle.points + 1), warden)),
        replace(req, unit_points=(replace(vehicle, source_id=warden.source_id), warden)),
    ]:
        with pytest.raises(ArmyPointsError):
            validate_current_mfm_points(catalog=cat, request=wrong)
    return mirrored_support_config(req, cat, geos, "stele-" + str(n))


@pytest.mark.parametrize("n", [2, 3])
def test_muster_and_reserve_authority(n: int) -> None:
    cfg = _configuration(n)
    req = cfg.army_muster_requests[0]
    assert cfg.army_catalog is not None
    army = muster_army(catalog=cfg.army_catalog, request=req, model_geometries=cfg.model_geometries)
    assert not army.attached_units
    (stele,) = [u for u in army.units if len(u.own_models) == n]
    (warden,) = [u for u in army.units if len(u.own_models) == 1]
    for bad in (
        replace(
            req,
            detachment_selection=replace(
                req.detachment_selection, detachment_ids=("skyshroud-spearhead",)
            ),
        ),
        replace(req, attachment_declarations=(AttachmentDeclaration("warlord", "source-one"),)),
        replace(req, attachment_declarations=(AttachmentDeclaration("source-one", "warlord"),)),
    ):
        with pytest.raises(ArmyMusteringError):
            muster_army(
                catalog=cfg.army_catalog, request=bad, model_geometries=cfg.model_geometries
            )
    with pytest.raises(GameLifecycleError, match="FORTIFICATIONS"):
        StrategicReserveDeclaration.for_unit(
            unit=stele,
            player_id=req.player_id,
            unit_points=n * 60,
            embarked_unit_points=0,
            points_limit=500,
        )
    allowed = StrategicReserveDeclaration.for_unit(
        unit=warden,
        player_id=req.player_id,
        unit_points=50,
        embarked_unit_points=0,
        points_limit=500,
    )
    assert allowed.unit_instance_id == warden.unit_instance_id


def _pose(gap: float) -> Callable[[int, str, str], Pose]:
    def pose(i: int, player: str, mid: str) -> Pose:
        x = 35.0 if "warlord" in mid else 6.0 + gap * i
        return Pose.at(x, 57.0) if player == "player-a" else Pose.at(44.0 - x, 3.0)

    return pose


@pytest.mark.parametrize("n", [2, 3])
def test_atomic_deployment(n: int) -> None:
    cfg = _configuration(n)
    assert not cfg.allow_legacy_non_strict_rosters
    session = LocalGameSession()
    session.start(cfg)
    places = rejects = 0
    for step in range(10):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        kind = req.decision_type
        if kind == "submit_deployment_placement":
            original = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(deepcopy(original))
            assert session.to_persistence_payload() == original
            context = DeploymentPlacementRequest.from_decision_request_payload(req.payload)
            if context.unit_instance_id.endswith(":source-one"):
                if n == 3:
                    (unsplit,) = deployment_proposal_for_request(
                        session.lifecycle, request=req, pose_factory=_pose(6.0)
                    ).grouped_unit_placements()
                    current = session.lifecycle.state
                    assert current is not None
                    field = current.battlefield_state
                    assert field is not None
                    split = transition(
                        BattlefieldScenario(tuple(current.army_definitions), field),
                        unsplit,
                        req.request_id,
                    )
                    wrong_field = replace(
                        split.battlefield_state,
                        battlefield_width_inches=field.battlefield_width_inches + 1,
                    )
                    with pytest.raises(
                        GameLifecycleError, match="geometry drifted from MissionSetup"
                    ):
                        current.replace_armies_after_unit_split(
                            list(split.armies), battlefield_state=wrong_field
                        )
                    assert session.to_persistence_payload() == original
                    with pytest.raises(
                        PlacementError, match="must reference an existing UnitInstance"
                    ):
                        current.replace_armies_after_unit_split(
                            list(split.armies),
                            battlefield_state=field.with_added_unit_placement(unsplit),
                        )
                    assert session.to_persistence_payload() == original
                    for altered in (
                        field.with_added_unit_placement(unsplit),
                        field.with_unplaced_models_marked_removed(
                            (unsplit.model_placements[0].model_instance_id,)
                        ),
                        field.with_unplaced_models_marked_removed(
                            tuple(p.model_instance_id for p in unsplit.model_placements)
                        ),
                    ):
                        injected = session.lifecycle.to_payload()
                        assert injected["state"] is not None
                        injected["state"]["battlefield_state"] = altered.to_payload()
                        with pytest.raises(GameLifecycleError, match="Independent placement"):
                            GameLifecycle.from_payload(injected)
                bad = session.submit_parameterized_payload(
                    request_id=req.request_id,
                    result_id="invalid" + str(step),
                    payload=deployment_placement_payload_for_request(
                        session.lifecycle, request=req, pose_factory=_pose(13.0)
                    ),
                )
                assert bad.status_kind is LifecycleStatusKind.INVALID
                assert "distinct model" in json.dumps(bad.payload)
                assert session.to_persistence_payload() == original
                rejects += 1
            status = session.submit_parameterized_payload(
                request_id=req.request_id,
                result_id="place" + str(step),
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=req, pose_factory=_pose(9.0)
                ),
            )
            places += 1
        else:
            assert kind in ("select_secondary_missions", "select_deployment_unit")
            status = session.submit_option(
                request_id=req.request_id,
                result_id="pick" + str(step),
                option_id="fixed:assassination:bring_it_down"
                if kind == "select_secondary_missions"
                else req.options[0].option_id,
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID
    if n == 2:
        missing = session.lifecycle.to_payload()
        missing["config"] = None
        with pytest.raises(GameLifecycleError, match="GameLifecycle config is unavailable"):
            GameLifecycle.from_payload(missing)
    assert places == 4
    assert rejects == 2
    assert session.lifecycle.state is not None
    for a in session.lifecycle.state.army_definitions:
        assert len(a.units) == n + 1
        assert len(a.unit_splits) == 1
        children = [u for u in a.units if u.split_origin is not None]
        assert len(children) == n
        assert all(len(u.own_models) == 1 for u in children)
        assert len({u.unit_instance_id for u in children}) == n
        assert a.warlord_selection is not None
    final = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(final)).to_persistence_payload() == final
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(deepcopy(final["replay_artifact"]))).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == final["event_log_hash"]


def test_strategic_reserve_eligible_unit_only() -> None:
    cfg = _configuration(2)
    army = cfg.army_muster_requests[0]
    cfg = replace(
        cfg,
        reserve_unit_points=tuple(
            ReserveUnitPointValue(
                unit_instance_id=f"{army.army_id}:{p.unit_selection_id}",
                points=p.points,
                source_id=p.source_id,
            )
            for p in army.unit_points
        ),
    )
    session = LocalGameSession()
    session.start(cfg)
    for step in range(2):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        assert req.decision_type == "select_secondary_missions"
        session.submit_option(
            request_id=req.request_id,
            result_id=f"pick-{step}",
            option_id="fixed:assassination:bring_it_down",
        )
    req = session.advance_until_decision_or_terminal().decision_request
    assert req is not None
    options = [opt.option_id for opt in req.options]
    option = f"declare_strategic_reserves:{army.army_id}:warlord"
    assert option in options
    assert f"declare_strategic_reserves:{army.army_id}:source-one" not in options
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(deepcopy(saved))
    assert session.to_persistence_payload() == saved
    status = session.submit_option(
        request_id=req.request_id, result_id="reserve-warden", option_id=option
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    final = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(final)).to_persistence_payload() == final
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(deepcopy(final["replay_artifact"]))).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == final["event_log_hash"]

    # A coordinated saved catalog and army edit must not authorize a forbidden declaration.
    catalog = cfg.army_catalog
    assert catalog is not None
    warden = next(u.datasheet_id for u in army.unit_selections if u.unit_selection_id == "warlord")
    changed = replace(
        catalog,
        datasheets=tuple(
            replace(
                s, keywords=replace(s.keywords, keywords=(*s.keywords.keywords, "FORTIFICATION"))
            )
            if s.datasheet_id == warden
            else s
            for s in catalog.datasheets
        ),
    )
    forged = session.lifecycle.to_payload()
    assert forged["config"] is not None
    assert forged["state"] is not None
    forged["config"]["army_catalog"] = changed.to_payload()
    forged["state"]["army_definitions"] = [
        muster_army(catalog=changed, request=r, model_geometries=cfg.model_geometries).to_payload()
        for r in cfg.army_muster_requests
    ]
    with pytest.raises(GameLifecycleError, match="FORTIFICATIONS"):
        GameLifecycle.from_payload(forged)
