"""Registered December Leader pairs through one public deployment and exact replay."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    daemon_unit,
    muster_daemon_duel,
    resume,
)
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusteringError, validate_roster_legality
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

# The first army deliberately fields three different Leaders and identical Bodyguards.
PAIRS = (
    ("contorted-epitome", "000001647", 100, "daemonettes", "000001142", 10),
    ("infernal-enrapturess", "000001589", 60, "daemonettes", "000001142", 10),
    ("syllesske", "000001649", 120, "daemonettes", "000001142", 10),
    ("skullmaster", "000001456", 85, "bloodcrushers", "000001115", 6),
    ("horticulous-slimux", "000001466", 120, "beasts-of-nurgle", "000001134", 1),
    ("epidemius", "000001129", 80, "plaguebearers", "000001132", 10),
)


@pytest.fixture(scope="module")
def paired() -> GameConfig:
    bodies = (
        *(
            daemon_unit(f"guard{i}", 90, ("000001142:alluress", 1), ("000001142:daemonettes", 9))
            for i in range(3)
        ),
        daemon_unit("guard3", 210, ("000001115:bloodhunter", 1), ("000001115:bloodcrushers", 5)),
        daemon_unit("guard4", 80, ("000001134:beasts-of-nurgle", 1)),
        daemon_unit("guard5", 105, ("000001132:plagueridden", 1), ("000001132:plaguebearers", 9)),
    )
    leaders = tuple(
        daemon_unit(name, cost, (f"{sheet}:{name}", 1)) for name, sheet, cost, *_ in PAIRS
    )
    cfg = muster_daemon_duel("01", leaders[:3] + bodies[:3], leaders[3:] + bodies[3:])
    assert not cfg.allow_legacy_non_strict_rosters
    assert cfg.army_catalog is not None
    pack = prices.source_package().faction_by_id("chaos-daemons")
    sheets = {row.datasheet_id: row for row in cfg.army_catalog.datasheets}
    for name, leader, _, body, target, _count in PAIRS:
        allowance = pack.unit_by_id(name).leader_allowance
        assert allowance is not None
        assert allowance.allowed_bodyguard_unit_ids == (body,)
        (edge,) = sheets[leader].attachment_eligibilities
        (guard,) = edge.targets
        assert guard.bodyguard_datasheet_id == target
        assert not guard.required_wargear_ids
        assert allowance.source_id in guard.source_ids
        assert edge.role.value == "leader"
    layout = "take-and-hold-vs-take-and-hold-layout-1"
    return replace(
        cfg,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id="mission-" + layout,
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            defender_player_id="player-b",
            attacker_force_disposition_id="take-and-hold",
            defender_force_disposition_id="take-and-hold",
        ),
        army_muster_requests=tuple(
            replace(
                army,
                force_disposition_id="take-and-hold",
                detachment_selection=cfg.army_muster_requests[0].detachment_selection,
                attachment_declarations=tuple(
                    AttachmentDeclaration(PAIRS[i][0], f"guard{i}") for i in range(3 * j, 3 * j + 3)
                ),
            )
            for j, army in enumerate(cfg.army_muster_requests)
        ),
    )


def test_invalid_bodyguard_and_reused_leader(paired: GameConfig) -> None:
    assert paired.army_catalog is not None
    first, second = paired.army_muster_requests
    for request in (first, second):
        for edge in request.attachment_declarations:
            with pytest.raises(ArmyMusteringError, match="unique source unit IDs"):
                replace(
                    request,
                    attachment_declarations=(
                        edge,
                        replace(
                            edge,
                            bodyguard_unit_selection_id=next(
                                other.bodyguard_unit_selection_id
                                for other in request.attachment_declarations
                                if other != edge
                            ),
                        ),
                    ),
                )
            wrong = next(
                other.source_unit_selection_id
                for other in request.attachment_declarations
                if other != edge
            )
            report = validate_roster_legality(
                catalog=paired.army_catalog,
                request=replace(
                    request,
                    attachment_declarations=(replace(edge, bodyguard_unit_selection_id=wrong),),
                ),
                model_geometries=paired.model_geometries,
            )
            assert not report.is_legal
            (error,) = report.violations
            assert error.violation_code == "attachment_declaration_invalid"
            assert "not allowed by source datasheet" in error.message
    one, two, _ = first.attachment_declarations
    disputed = replace(two, bodyguard_unit_selection_id=one.bodyguard_unit_selection_id)
    report = validate_roster_legality(
        catalog=paired.army_catalog,
        request=replace(first, attachment_declarations=(one, disputed)),
        model_geometries=paired.model_geometries,
    )
    (error,) = report.violations
    assert error.violation_code == "attachment_declaration_invalid"
    assert "exceeds one Leader" in error.message


def test_six_separate_joined_deployments(paired: GameConfig) -> None:
    session = LocalGameSession()
    session.start(paired)
    req = begin(session)
    state = session.lifecycle.state
    assert state
    expected: dict[str, set[str]] = {}
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        assert len(army.attached_units) == 3
        for group in army.attached_units:
            guard = group.bodyguard_unit_instance_id
            i = int(guard[-1])
            name, leader, _, _, sheet, count = PAIRS[i]
            uid = f"{army.army_id}:{name}"
            assert group.leader_unit_instance_ids == (uid,)
            assert group.attached_unit_instance_id == "attached-unit:" + guard
            assert army.unit_by_id(uid).datasheet_id == leader
            assert army.unit_by_id(guard).datasheet_id == sheet
            ids = set(army.unit_by_id(uid).own_model_ids() + army.unit_by_id(guard).own_model_ids())
            assert len(ids) == 1 + count
            expected[group.attached_unit_instance_id] = ids
    assert len(expected) == 6
    seen: set[str] = set()
    for step in range(22):
        kind = req.decision_type
        if kind == "submit_deployment_placement":
            ctx = DeploymentPlacementRequest.from_decision_request_payload(req.payload)
            uid = ctx.unit_instance_id
            if uid in expected:
                assert set(ctx.model_instance_ids) == expected[uid]
                assert uid not in seen
                seen.add(uid)
                if len(seen) == 1:
                    session = resume(session)
            else:
                assert uid == "army-beta:belakor"
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=req, pose_factory=_pose
            )
            if uid in expected and len(seen) == 1:
                placements = payload["model_placements"]
                assert isinstance(placements, list)
                (leader_row,) = [
                    row
                    for row in placements
                    if isinstance(row, dict) and ":guard" not in str(row["unit_instance_id"])
                ]
                before = session.to_persistence_payload()
                refused = session.submit_parameterized_payload(
                    request_id=req.request_id,
                    result_id="duplicate-leader",
                    payload={**payload, "model_placements": [*placements, leader_row]},
                )
                assert refused.status_kind is LifecycleStatusKind.INVALID
                assert session.to_persistence_payload() == before
            status = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=f"place-{step}", payload=payload
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
            if len(seen) == 6:
                break
            assert status.decision_request
            req = status.decision_request
        else:
            option = (
                req.options[0].option_id
                if kind == "select_deployment_unit"
                else {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                }[kind]
            )
            req = choose(session, option, result_id=f"select-{step}")
    assert seen == set(expected)
    session = resume(session)
    state = session.lifecycle.state
    assert state
    assert state.battlefield_state
    for mids in expected.values():
        assert all(state.battlefield_state.model_placement_or_none(mid) for mid in mids)
    assert_replay(session)


def _pose(i: int, _owner: str, mid: str) -> Pose:
    key = mid.split(":")[1]
    if key == "belakor":
        return Pose.at(40.8, 2.4)
    group = (
        int(key[-1])
        if key.startswith("guard")
        else next(idx for idx, row in enumerate(PAIRS) if row[0] == key)
    )
    if group == 3:
        return Pose.at(2.1 + 3.75 * (i % 4), 1.3 + 2.3 * (i // 4))
    if group == 4:
        return Pose.at(18 + 3.6 * i, 2)
    x, y = (3 + 11 * group, 54.7) if group < 3 else (27, 1.4)
    if not key.startswith("guard"):
        return Pose.at(x + 3, y + 3.55)
    index = int(mid.split(":")[-1]) - 1 if ":daemonettes:" in mid or ":plaguebearers:" in mid else 9
    return Pose.at(x + 1.5 * (index % 5), y + 1.5 * (index // 5))
