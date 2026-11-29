"""Run the strict Monster Mash Exalted deployment through public local-session decisions."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from tests.support.monster_mash_v995 import monster_mash_vs_cavalcade_config

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
)
from warhammer40k_core.engine.battlefield_state import ModelPlacement
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementRequest,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.phase import (
    GameLifecycleError,
    LifecycleStatus,
    LifecycleStatusKind,
    SetupStep,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_exalted_2026_11 as stock,
)

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "data/source_audits/exalted_flamer_2026_11"
ROSTER = AUDIT / "monster-mash-exalted-flamer-roster-v1.json"
GAME_ID = "monster-mash-v995-exalted-vs-cavalcade"


def stock_config() -> GameConfig:
    ordinary = monster_mash_vs_cavalcade_config()
    package = stock.catalog_package()
    attacker, defender = ordinary.army_muster_requests
    derived = army_muster_request_from_player_army_list(
        catalog=package.army_catalog,
        army_list=load_player_army_list(ROSTER),
        points_source_package=mfm_2026_10.source_package(),
        army_id=attacker.army_id,
        player_id=attacker.player_id,
    )
    return replace(
        ordinary,
        game_id=GAME_ID,
        army_catalog=package.army_catalog,
        model_geometries=package.model_geometries,
        army_muster_requests=(
            derived,
            replace(
                defender,
                catalog_id=package.army_catalog.catalog_id,
                source_package_id=package.army_catalog.source_package_id,
            ),
        ),
    )


def verify_missing_geometry_rejected() -> None:
    config = stock_config()
    geometries = config.model_geometries
    assert geometries is not None
    missing = tuple(
        row
        for row in geometries
        if row.model_profile_id != f"{stock.EXALTED_FLAMER_ID}:exalted-flamer"
    )
    assert len(missing) == len(geometries) - 1
    session = LocalGameSession()
    session.start(replace(config, model_geometries=missing))
    try:
        session.advance_until_decision_or_terminal()
    except GameLifecycleError as exc:
        if (
            str(exc) != "MUSTER_ARMIES failed during army mustering."
            or exc.__cause__ is None
            or str(exc.__cause__.__cause__)
            != "Model profile requires an explicit model geometry record."
        ):
            raise
    else:
        raise AssertionError(
            "Strict native setup accepted a missing Exalted Flamer geometry record."
        )
    assert all(
        event.event_type != "army_mustered"
        for event in session.lifecycle.decision_controller.event_log.records
    )


def _select(
    session: LocalGameSession, status: LifecycleStatus, decision_type: str, option_id: str
) -> LifecycleStatus:
    request = status.decision_request
    assert request is not None
    assert request.actor_id is not None
    assert request.decision_type == decision_type
    viewer = ViewerContext.for_player(request.actor_id)
    pending = session.view_for_context(viewer=viewer)["pending_decision"]
    assert pending is not None
    assert pending["decision_type"] == decision_type
    assert option_id in {row["option_id"] for row in pending["options"]}
    return session.submit_viewer_option(
        viewer=viewer,
        request_id=pending["request_id"],
        option_id=option_id,
        result_id=f"stock-exalted:{request.request_id}",
    )


def _place(
    session: LocalGameSession,
    status: LifecycleStatus,
    unit_id: str,
    placements: tuple[ModelPlacement, ...],
) -> LifecycleStatus:
    status = _select(session, status, "select_deployment_unit", f"deploy:{unit_id}")
    request = status.decision_request
    assert request is not None
    assert request.actor_id is not None
    viewer = ViewerContext.for_player(request.actor_id)
    pending = session.view_for_context(viewer=viewer)["pending_decision"]
    assert pending is not None
    assert pending["decision_type"] == "submit_deployment_placement"
    deployment = DeploymentPlacementRequest.from_decision_request_payload(pending["payload"])
    assert deployment.unit_instance_id == unit_id
    assert set(deployment.model_instance_ids) == {p.model_instance_id for p in placements}
    proposal = DeploymentPlacementProposal(
        proposal_request_id=deployment.request_id,
        proposal_kind=deployment.proposal_kind,
        game_id=deployment.game_id,
        ruleset_descriptor_hash=deployment.ruleset_descriptor_hash,
        setup_step=SetupStep.DEPLOY_ARMIES,
        player_id=request.actor_id,
        unit_instance_id=unit_id,
        placement_kind=deployment.placement_kind,
        model_placements=placements,
        context=deployment.context,
    )
    result = session.submit_viewer_parameterized_payload(
        viewer=viewer,
        request_id=pending["request_id"],
        payload=validate_json_value(proposal.to_payload()),
        result_id=f"stock-exalted:{request.request_id}",
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
    return result


def run_scenario() -> str:
    config = stock_config()
    package = stock.catalog_package()
    profile_id = f"{stock.EXALTED_FLAMER_ID}:exalted-flamer"
    (geometry,) = tuple(
        row for row in package.model_geometries if row.model_profile_id == profile_id
    )
    (height,) = tuple(
        row for row in geometry.evidence if row.measurement_kind is GeometryMeasurementKind.HEIGHT
    )
    assert height.evidence_kind is GeometryEvidenceKind.UNVERIFIED_ESTIMATE
    assert height.reviewer_status is GeometryReviewStatus.PROVISIONAL_ESTIMATE
    assert dict(height.source_dimensions) == {"height": 50.0}
    (footprint,) = tuple(
        row for row in geometry.evidence if row.evidence_id == geometry.footprint.evidence_id
    )
    assert footprint.reviewer_status is GeometryReviewStatus.ACCEPTED
    assert footprint.source_id.endswith(":base-size:page-65-chaos-daemons-exalted-flamer")
    retained = chaos_daemons_monster_mash_2026_11.catalog_package()
    assert (
        tuple(row for row in package.model_geometries if row != geometry)
        == retained.model_geometries
    )

    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    for decision_type, option_id in (
        ("select_secondary_missions", "fixed:assassination:bring_it_down"),
        ("select_secondary_missions", "fixed:assassination:bring_it_down"),
        ("select_reserve_declaration", "complete_reserve_declarations"),
        ("select_reserve_declaration", "complete_reserve_declarations"),
    ):
        status = _select(session, status, decision_type, option_id)
    state = session.lifecycle.state
    assert state is not None
    own, opponent = state.army_definitions
    assert own.roster_legality_report.is_legal
    assert sum(row.points for row in own.unit_points) == 1950
    assert own.warlord_selection is not None
    assert own.warlord_selection.unit_selection_id == "belakor"
    assert not own.enhancement_assignments
    (formation,) = own.attached_units
    assert formation.bodyguard_unit_instance_id == f"{own.army_id}:flamers"
    assert formation.leader_unit_instance_ids == (f"{own.army_id}:exalted-flamer",)

    anchor = opponent.unit_by_id(f"{opponent.army_id}:belakor")
    (anchor_model,) = anchor.own_model_ids()
    status = _place(
        session,
        status,
        anchor.unit_instance_id,
        (
            ModelPlacement(
                opponent.army_id,
                opponent.player_id,
                anchor.unit_instance_id,
                anchor_model,
                Pose.at(41, 57),
            ),
        ),
    )
    component_models = tuple(
        (unit_id, model.model_instance_id)
        for unit_id in formation.component_unit_instance_ids
        for model in own.unit_by_id(unit_id).own_models
    )
    placements = tuple(
        ModelPlacement(own.army_id, own.player_id, unit_id, model_id, Pose.at(x, y))
        for (unit_id, model_id), (x, y) in zip(
            component_models, ((3, 3), (5.25, 3), (3, 5.25), (5.25, 5.25)), strict=True
        )
    )
    _place(session, status, formation.attached_unit_instance_id, placements)
    assert state.battlefield_state is not None
    for placement in placements:
        assert (
            state.battlefield_state.model_placement_by_id(placement.model_instance_id) == placement
        )

    stored = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(stored)
    assert restored.to_persistence_payload() == stored
    assert restored.authoritative_history_payload() == session.authoritative_history_payload()
    for player_id in config.player_ids:
        assert restored.view(viewer_player_id=player_id) == session.view(viewer_player_id=player_id)
    assert restored.lifecycle.config.model_geometries == config.model_geometries
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id=GAME_ID)).run()
    assert replay.reproduced_exactly, replay.to_payload()
    assert replay.reproduced_decision_count == session.decision_record_count() == 8
    return (
        f"1950 points, placement of {len(placements)} attached models, exact replay of 8 decisions"
    )


if __name__ == "__main__":
    verify_missing_geometry_rejected()
    print("Missing Exalted Flamer geometry rejected before muster")
    print(run_scenario())
