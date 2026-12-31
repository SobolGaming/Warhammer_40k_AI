"""Court of Slaughter through the December tournament entry point."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import (
    PLAYERS,
    submit_standard_smoke_decision,
)
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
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
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)

from .december_permissions import court_session, verify_views_and_replay


def _tormentors(index: int, player: str, _model_id: str) -> Pose:
    x, y = 38 + 1.7 * (index % 3), 56 + 1.7 * (index // 3)
    return Pose.at(x, y) if player == PLAYERS[0] else Pose.at(44 - x, 60 - y, facing_degrees=180)


def test_december_court_setup_views_and_replay() -> None:
    session = court_session()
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
    verify_views_and_replay(session, "december-court-setup")


def test_december_court_of_slaughter_two_rounds_and_replay() -> None:
    session = court_session()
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
    verify_views_and_replay(session, "december-court-two-rounds")


def test_december_punishment_through_first_turn_and_exact_replay() -> None:
    session = court_session(warlords_only=True)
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
    verify_views_and_replay(session, "december-punishment")
