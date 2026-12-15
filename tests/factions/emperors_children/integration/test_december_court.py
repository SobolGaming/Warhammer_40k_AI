"""Court of Slaughter through the December tournament entry point."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import (
    LAYOUT,
    PLAYERS,
    submit_standard_smoke_decision,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.primary_mission_choice_payloads import PrimaryMissionChoiceData
from warhammer40k_core.engine.primary_mission_choices import (
    PRIMARY_MISSION_CHOICE_RESOLVED_EVENT,
    PUNISHMENT_CHOICE_RULE_ID,
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
)
from warhammer40k_core.engine.primary_mission_state_validation import (
    validate_primary_mission_progress_state,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12


def _tormentors(index: int, player: str, _model_id: str) -> Pose:
    x, y = 38 + 1.7 * (index % 3), 56 + 1.7 * (index // 3)
    return Pose.at(x, y) if player == PLAYERS[0] else Pose.at(44 - x, 60 - y, facing_degrees=180)


def _court_session(*, warlords_only: bool = False) -> LocalGameSession:
    attacker, defender = (
        current_tournament_muster("court-of-slaughter", army_id=f"court-{p[-1]}", player_id=p)
        for p in PLAYERS
    )
    mission = MissionSetup.from_mission_pack(
        mission_pack=attacker.mission_pack,
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="disruption",
    )
    requests: tuple[ArmyMusterRequest, ...] = (
        attacker.request,
        replace(defender.request, force_disposition_id="disruption"),
    )
    for request in requests:
        assert request.roster_legality_required
        assert request.points_source_package_id == "gw-11e-mfm-2026-12"
        prices = calculate_mfm_army_points(catalog=attacker.catalog, request=request)
        assert prices.total_points == 2000
        assert len(prices.unit_lines) == 14
        assert len(request.attachment_declarations) == 4
        assert request.warlord_selection is not None
        assert request.warlord_selection.unit_selection_id == "fulgrim"
    if warlords_only:
        base = player_army_list_from_json_bytes(mfm_2026_12.roster_bytes("court-of-slaughter"))
        (warlord,) = (u for u in base.units if u.selection.unit_selection_id == "fulgrim")
        roster = replace(
            base,
            army_list_id="court-punishment",
            units=(warlord,),
            declared_total_points=315,
            attachment_declarations=(),
            enhancement_assignments=(),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests = tuple(
            army_muster_request_from_player_army_list(
                catalog=attacker.catalog,
                army_list=replace(roster, force_disposition_id=r.force_disposition_id),
                army_id=r.army_id,
                player_id=r.player_id,
                points_source_package=mfm_2026_12.source_package(),
            )
            for r in requests
        )
    config = GameConfig(
        game_id="december-court-of-slaughter",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=attacker.catalog,
        army_muster_requests=requests,
        player_ids=PLAYERS,
        turn_order=PLAYERS,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=attacker.model_geometries,
        mission_setup=mission,
    )
    session = LocalGameSession()
    session.start(config)
    return session


def _verify_views_and_replay(session: LocalGameSession, artifact_id: str) -> None:
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for player in PLAYERS:
        view = session.view(viewer_player_id=player)
        assert view["viewer_player_id"] == player
        assert restored.view(viewer_player_id=player) == view
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id=artifact_id)).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]


def test_december_court_setup_views_and_replay() -> None:
    session = _court_session()
    pending = session.advance_until_decision_or_terminal()
    assert pending.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    state = session.lifecycle.state
    assert state is not None
    assert tuple(army.player_id for army in state.army_definitions) == PLAYERS
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        assert len(army.units) == 14
        assert len(army.attached_units) == 4
        assert len(army.enhancement_assignments) == 4
    _verify_views_and_replay(session, "december-court-setup")


def test_december_court_of_slaughter_two_rounds_and_replay() -> None:
    session = _court_session()
    for _ in range(800):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        pending = status.decision_request
        assert pending is not None
        result_id = f"court-december:{pending.request_id}"
        if (
            pending.decision_type == "submit_deployment_placement"
            and DeploymentPlacementRequest.from_decision_request_payload(
                pending.payload
            ).unit_instance_id.endswith(":tormentors")
        ):
            result = session.submit_parameterized_payload(
                request_id=pending.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=pending, pose_factory=_tormentors
                ),
            )
        elif is_select_next_sequencing_participant_request(pending):
            result = session.submit_option(
                request_id=pending.request_id,
                result_id=result_id,
                option_id=pending.options[0].option_id,
            )
        else:
            result = submit_standard_smoke_decision(session, status, pending)
        assert result.status_kind not in (
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        ), (pending.decision_type, result.message, result.payload)
    else:
        raise AssertionError("Court did not finish two rounds within the decision budget.")

    events = session.lifecycle.decision_controller.event_log.records
    phases = [
        (
            row["battle_round"],
            row["active_player_id"],
            row["phase"] if event.event_type == "fight_phase_completed" else row["completed_phase"],
        )
        for event in events
        if isinstance(row := event.payload, dict)
        and (
            event.event_type == "fight_phase_completed"
            or (
                event.event_type == "battle_phase_completed"
                and row["completed_phase"] != BattlePhase.FIGHT.value
            )
        )
    ]
    assert phases == [(r, p, phase.value) for r in (1, 2) for p in PLAYERS for phase in BattlePhase]
    _verify_views_and_replay(session, "december-court-two-rounds")


def test_december_punishment_through_first_turn_and_exact_replay() -> None:
    session = _court_session(warlords_only=True)
    source = current_tournament_mission_pack().source_id
    expected = f"{source}:primary-choice-rule:{PUNISHMENT_CHOICE_RULE_ID}"
    request_ids: list[str] = []
    for _ in range(72):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.battle_round == 1 and state.active_player_id == PLAYERS[1]:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        pending = status.decision_request
        assert pending is not None
        if pending.decision_type == SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE:
            choice = PrimaryMissionChoiceData.from_payload(pending.payload)
            assert choice.source_rule_id == expected
            assert choice.legal_target_ids
            request_ids.append(pending.request_id)
        if is_select_next_sequencing_participant_request(pending):
            result = session.submit_option(
                request_id=pending.request_id,
                result_id=f"punishment:{pending.request_id}",
                option_id=pending.options[0].option_id,
            )
        else:
            result = submit_standard_smoke_decision(session, status, pending)
        assert result.status_kind not in (
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        ), result.message
    else:
        raise AssertionError("Punishment failed to reach the opponent turn.")
    controller = session.lifecycle.decision_controller
    events = controller.event_log.records
    (resolved,) = (e for e in events if e.event_type == PRIMARY_MISSION_CHOICE_RESOLVED_EVENT)
    assert isinstance(resolved.payload, dict)
    assert resolved.payload["automatic"] is False
    assert request_ids == [resolved.payload["request_id"]]
    selected = PrimaryMissionChoiceData.from_payload(resolved.payload["choice"])
    assert selected.selected_target_ids
    assert selected.source_rule_id == expected
    (condemned,) = state.primary_mission_progress_state.condemned_selections
    assert condemned.source_rule_id == expected
    assert condemned.selection_result_id == resolved.payload["result_id"]
    (evidence,) = (
        entry
        for entry in state.primary_scoring_state_evidence_records
        if entry.scoring_player_id == PLAYERS[0] and entry.timing is ObjectiveControlTiming.TURN_END
    )
    assert evidence.primary_mission_progress_state.condemned_selections == (condemned,)
    assert any(
        b.evidence_id == evidence.evidence_id
        and b.scoring_commit_checkpoint_id == evidence.scoring_commit_checkpoint_id
        for b in state.primary_scoring_boundary_lifecycles
    )
    july = warhammer_event_companion_2026_07_mission_pack()
    forged = replace(
        resolved,
        payload={
            **resolved.payload,
            "choice": validate_json_value(
                replace(
                    selected,
                    source_rule_id=f"{july.source_id}:primary-choice-rule:{PUNISHMENT_CHOICE_RULE_ID}",
                ).to_payload()
            ),
        },
    )
    with pytest.raises(GameLifecycleError, match="provenance drift"):
        validate_primary_mission_progress_state(
            state,
            event_records=tuple(forged if e is resolved else e for e in events),
            decision_records=controller.records,
        )
    _verify_views_and_replay(session, "december-punishment")
