"""Validate roster, weapon ownership and continuous body placement separately."""

import json
import math
from copy import deepcopy
from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.support.december_deployment import mirrored_support_config
from tests.support.december_projected_hulls import continuous_subject, projected_roster
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import (
    ArmyMusteringError,
    muster_army,
    validate_roster_legality,
)
from warhammer40k_core.engine.list_validation import resolve_wargear_selections
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.phases.movement_geometry import _enemy_model_ids_crossed_by_witness
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.unit_factory import UnitFactoryError, profile_wargear_loadouts
from warhammer40k_core.engine.weapon_instances import equipped_weapon_profile_instances_for_model
from warhammer40k_core.geometry.base import CircularBase, OvalBase
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume


@pytest.mark.parametrize(
    ("faction", "pyrecannon"),
    [("space-marines", False), ("space-marines", True), ("tyranids", False)],
)
def test_projected_kit_cannot_use_support_as_complete_geometry(
    faction: str, pyrecannon: bool
) -> None:
    cat, req, commander = projected_roster(faction, pyrecannon=pyrecannon)
    tyr = faction == "tyranids"
    ledger = f"gw-11e-mfm-2026-12:faction:{faction}:unit:"
    expected_points = (
        {(210, ledger + "units-the-swarmlord"), (145, ledger + "units-sporocyst")}
        if tyr
        else {(90, ledger + "salamanders-adrax-agatone"), (115, ledger + "units-land-speeder")}
    )
    assert {(x.points, x.source_id.split(";")[0]) for x in req.unit_points} == expected_points
    assert req.roster_legality_required
    assert not req.attachment_declarations
    assert validate_roster_legality(
        catalog=cat, request=req, model_geometries=(commander,)
    ).is_legal
    leader, subject = req.unit_selections
    assert req.warlord_selection is not None
    assert req.warlord_selection.unit_selection_id == leader.unit_selection_id
    sheet = cat.datasheet_by_id(subject.datasheet_id)
    selected = resolve_wargear_selections(
        catalog=cat,
        datasheet=sheet,
        requested_selections=subject.wargear_selections,
        model_profile_selections=subject.model_profile_selections,
    )
    (gear,) = profile_wargear_loadouts(
        datasheet=sheet,
        model_selections=subject.model_profile_selections,
        wargear_selections=selected,
        selected_mustering_options=(),
    ).values()
    expected = (
        ["Flensing whips", "Sporocyst bio-weapons"]
        if tyr
        else [
            "Multi-melta",
            "Stormfury Missile Launcher",
            "Armoured Impact",
            "Pyrecannon" if pyrecannon else "Onslaught Gatling Cannon",
        ]
    )
    assert len(gear) == len(expected)
    assert sorted(
        p.name for item in cat.wargear if item.wargear_id in gear for p in item.weapon_profiles
    ) == sorted(expected)
    bad = replace(req, force_disposition_id="take-and-hold" if tyr else "purge-the-foe")
    result = validate_roster_legality(catalog=cat, request=bad, model_geometries=(commander,))
    assert not result.is_legal
    assert any(x.violation_code == "detachment_selection_invalid" for x in result.violations)
    with pytest.raises(ArmyMusteringError) as caught:
        muster_army(catalog=cat, request=req, model_geometries=(commander,))
    assert isinstance(caught.value.__cause__, UnitFactoryError)
    assert "requires an explicit model geometry record" in str(caught.value.__cause__)


@pytest.mark.parametrize(
    ("faction", "pyrecannon"),
    [("space-marines", False), ("space-marines", True), ("tyranids", False)],
)
def test_continuous_body_deployment(faction: str, pyrecannon: bool) -> None:
    subject = continuous_subject(faction)
    cat, first, commander = projected_roster(faction, pyrecannon=pyrecannon)
    leader, kit = first.unit_selections
    warlord = first.warlord_selection
    assert warlord is not None
    mid = kit.model_profile_selections[0].model_profile_id
    assert subject.model_profile_id == mid
    geo = (commander, subject)
    bad = replace(
        first,
        warlord_selection=replace(
            warlord,
            unit_selection_id=kit.unit_selection_id,
            model_profile_id=mid,
            source_id=cat.datasheet_by_id(kit.datasheet_id).source_ids[0],
        ),
    )
    refused = validate_roster_legality(catalog=cat, request=bad, model_geometries=geo)
    assert not refused.is_legal
    assert any(x.violation_code == "warlord_character_required" for x in refused.violations), (
        refused.violations
    )
    cfg = mirrored_support_config(first, cat, geo, "projected-" + faction)
    session = LocalGameSession()
    session.start(cfg)

    def pose(i: int, player: str, model: str) -> Pose:
        x, y = (3.0, 57.0) if ":warlord:" in model else (14.0, 56.9)
        return (
            Pose.at(x, y, facing_degrees=90)
            if player == "player-a"
            else Pose.at(44 - x, 60 - y, facing_degrees=270)
        )

    # 55.88 mm from the edge. Both support bases clear it, while the
    # 67 mm nose and the forward rib face at 59.395 mm extend beyond it.
    def overhang(i: int, player: str, model: str) -> Pose:
        return (
            Pose.at(14, 57.8, facing_degrees=90)
            if player == "player-a"
            else Pose.at(30, 2.2, facing_degrees=270)
        )

    placed = 0
    rejected: list[str] = []
    for i in range(12):
        req = session.advance_until_decision_or_terminal().decision_request
        assert req is not None
        if req.decision_type == "submit_deployment_placement":
            good = deployment_placement_payload_for_request(
                session.lifecycle, request=req, pose_factory=pose
            )
            if ":subject:" in json.dumps(good):
                prior = session.to_persistence_payload()
                wrong = deployment_placement_payload_for_request(
                    session.lifecycle, request=req, pose_factory=overhang
                )
                failure = session.submit_parameterized_payload(
                    request_id=req.request_id, result_id=f"overhang:{i}", payload=wrong
                )
                assert failure.status_kind is LifecycleStatusKind.INVALID
                detail = json.loads(json.dumps(failure.payload))
                assert detail["invalid_reason"] == "deployment_placement_invalid"
                (edge,) = [
                    v
                    for v in detail["violations"]
                    if v["violation_code"] == "battlefield_edge_crossed"
                ]
                assert (
                    edge["message"] == "Avoidable model-body overhang crosses the battlefield edge."
                )
                assert req.actor_id in ("player-a", "player-b")
                army_id = "army-a" if req.actor_id == "player-a" else "army-b"
                assert edge["model_instance_id"] == f"{army_id}:subject:{mid}:001"
                assert {v["violation_code"] for v in detail["violations"]} <= {
                    "battlefield_edge_crossed",
                    "deployment_zone_violation",
                }
                assert session.to_persistence_payload() == prior
                session = LocalGameSession.from_persistence_payload(deepcopy(prior))
                assert session.to_persistence_payload() == prior
                assert req.actor_id is not None
                rejected.append(req.actor_id)
            result = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=f"kit:{i}", payload=good
            )
            placed += 1
        else:
            assert req.decision_type in ("select_secondary_missions", "select_deployment_unit")
            choice = (
                "fixed:assassination:bring_it_down"
                if req.decision_type == "select_secondary_missions"
                else req.options[0].option_id
            )
            result = session.submit_option(
                request_id=req.request_id, result_id=f"kit:{i}", option_id=choice
            )
        assert result.status_kind is not LifecycleStatusKind.INVALID, result.payload
        if placed == 4:
            break
    assert placed == 4
    assert set(rejected) == {"player-a", "player-b"}
    state = session.lifecycle.state
    assert state is not None
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        for pick in (kit, leader):
            (unit,) = [u for u in army.units if u.datasheet_id == pick.datasheet_id]
            (bearer,) = unit.own_models
            (real,) = present_geometry_models_for_rules_unit(
                state=state, unit_instance_id=army.army_id + ":" + pick.unit_selection_id
            )
            assert real.model_id == bearer.model_instance_id
            profiles = equipped_weapon_profile_instances_for_model(model=bearer, army_catalog=cat)
            assert {p.model_instance_id for p in profiles} == {real.model_id}
            if pick == leader:
                expected = (
                    ["Bone sabres", "Synaptic pulse"]
                    if faction == "tyranids"
                    else ["Drakkis", "Malleus Noctum"]
                )
                assert "WARLORD" in bearer.keywords
            else:
                expected = (
                    ["Sporocyst bio-weapons", "Flensing whips"]
                    if faction == "tyranids"
                    else [
                        "Armoured Impact",
                        "Multi-melta",
                        "Stormfury Missile Launcher",
                        "Pyrecannon" if pyrecannon else "Onslaught Gatling Cannon",
                    ]
                )
                assert "WARLORD" not in bearer.keywords
                assert bearer.model_profile_id == subject.model_profile_id
                assert len(real.body_parts) == (5 if faction == "space-marines" else 18)
                if faction == "space-marines":
                    assert "FRAME" in bearer.keywords
                    assert real.measures_every_part
                    assert isinstance(real.base, OvalBase)
                    assert abs(real.base.length * 25.4 - 105) < 1e-7
                    assert abs(real.base.width * 25.4 - 70) < 1e-7
                    assert len(real.rules_distance_subjects()) == len(real.body_parts) + 1
                else:
                    assert "FRAME" not in bearer.keywords
                    assert not real.measures_every_part
                    assert isinstance(real.base, CircularBase)
                    assert abs(real.base.radius * 25.4 - 50) < 1e-7
                    assert real.rules_distance_subjects() == (real,)
            assert sorted(p.weapon_profile.name for p in profiles) == sorted(expected)
    saved = json.loads(json.dumps(session.to_persistence_payload()))
    assert (
        LocalGameSession.from_persistence_payload(deepcopy(saved)).to_persistence_payload() == saved
    )
    replay = ReplayRunner(ReplayArtifact.from_payload(saved["replay_artifact"])).run()
    assert replay.reproduced_exactly
    assert replay.final_event_log_hash == saved["event_log_hash"]


@pytest.mark.parametrize("yaw", [0, 90])
@pytest.mark.parametrize("continuous", [False, True])
def test_path_crossing_uses_inset_rib_face(yaw: int, continuous: bool) -> None:
    geometry = ModelGeometry.from_catalog_record(continuous_subject("tyranids"))

    def pose(x: float, y: float) -> Pose:
        dx, dy = (x, y) if yaw == 0 else (-y, x)
        return Pose.at(12 + dx / 25.4, 12 + dy / 25.4, 0, yaw)

    blocker = Model(
        "spore",
        pose(0, 0),
        geometry.base_shape(),
        ModelVolume(geometry.root_height_inches),
        geometry.body_parts,
        False,
    )
    # The 17 mm rib's corners reach the 60 mm radius. Its face is inset.
    limit = math.sqrt(60**2 - 8.5**2) + 16
    for x in (limit - 0.01, limit + 0.01, 75.7, 76.1):
        start, end = pose(x, -56), pose(x, 56)
        moving = Model("moving", start, CircularBase(16 / 25.4), ModelVolume(38 / 25.4))
        witness = PathWitness.for_straight_line_endpoints(((moving.model_id, start, end),))
        restored = PathWitness.from_payload(witness.to_payload())
        assert restored == witness
        crossed = _enemy_model_ids_crossed_by_witness(
            moving_model=moving,
            witness=restored,
            enemy_models=(blocker,),
            check_continuous_motion=continuous,
        )
        assert crossed == ((blocker.model_id,) if x < limit else ())
