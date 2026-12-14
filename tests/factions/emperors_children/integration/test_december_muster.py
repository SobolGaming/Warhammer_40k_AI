"""Deployment, command grants and replay controls, independent of detachment effects."""

from functools import partial

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.emperors_children.court_spectacle_v995 import submit_standard_smoke_decision
from tests.factions.emperors_children.december_muster import (
    LAYOUT,
    PEERLESS_LAYOUT,
    PLAYERS,
    RAPID_LAYOUT,
    muster_config,
    paired_config,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.sequencing import is_select_next_sequencing_participant_request
from warhammer40k_core.geometry.pose import Pose

# First base of each formation on the attacker side of layout 1. Rotate for the defender.
_FORMATIONS = {
    "fulgrim": (3.4, 56.6, 1),
    "maulerfiend": (3.4, 51.0, 1),
    "daemon-prince-of-slaanesh": (2.0, 46.0, 1),
    "flawless-blades-lucius": (8.0, 57.0, 4),
    "noise-marines-1": (16.0, 57.0, 4),
    "noise-marines-2": (24.0, 57.0, 4),
    "infractors": (32.0, 57.0, 3),
    "tormentors": (38.0, 57.0, 3),
    "terminators-1": (22.0, 53.0, 3),
    "terminators-2": (28.0, 53.0, 3),
    "flawless-blades-2": (22.0, 53.0, 3),
    "infractors-2": (28.0, 53.0, 3),
    "flawless-blades-3": (34.0, 53.0, 3),
}


_SECOND_LAYOUT = "take-and-hold-vs-reconnaissance-layout-2"
_SECOND_FORMATIONS = {
    "fulgrim": (3.4, 56.6, 1),
    "maulerfiend": (2.5, 50.4, 1),
    "daemon-prince-of-slaanesh": (3.0, 32.2, 1),
    "flawless-blades-lucius": (7.4, 56.9, 4),
    "noise-marines-1": (15.0, 56.9, 4),
    "noise-marines-2": (14.8, 52.9, 4),
    "infractors": (15.0, 48.5, 3),
    "tormentors": (1.2, 42.4, 2),
    "terminators-1": (1.2, 36.5, 2),
    "terminators-2": (15.0, 39.7, 3),
    "flawless-blades-2": (1.2, 36.5, 2),
    "infractors-2": (15.0, 39.7, 3),
    "flawless-blades-3": (7.5, 54.5, 3),
}


_PAIRED_FORMATIONS = {
    "fulgrim": (40.6, 56.6, 1),
    "maulerfiend": (40.5, 50.8, 1),
    "daemon-prince-of-slaanesh": (2.2, 52.8, 1),
    "flawless-blades-lucius": (1.2, 56.7, 4),
    "noise-marines-1": (9.0, 56.7, 4),
    "noise-marines-2": (16.8, 56.7, 4),
    "infractors": (24.6, 56.7, 3),
    "tormentors": (30.6, 56.7, 3),
    "flawless-blades-2": (1.3, 41.3, 3),
    "flawless-blades-3": (1.3, 45.5, 1),
}


def _pose(layout: str, unit: str, index: int, player: str, _model: str) -> Pose:
    x, y, columns = {
        LAYOUT: _FORMATIONS,
        _SECOND_LAYOUT: _SECOND_FORMATIONS,
        PEERLESS_LAYOUT: _PAIRED_FORMATIONS,
        RAPID_LAYOUT: _PAIRED_FORMATIONS,
    }[layout][unit]
    x += 1.9 * (index % columns)
    y += 1.9 * (index // columns)
    if player == PLAYERS[0]:
        return Pose.at(x, y)
    return Pose.at(44 - x, 60 - y, facing_degrees=180)


def test_december_ec_muster_two_rounds_and_exact_replay() -> None:
    _play_two_rounds(LAYOUT)


def test_december_ec_second_layout_restore_and_replay() -> None:
    _play_two_rounds(_SECOND_LAYOUT)


def test_rapid_two_round_restore_and_replay() -> None:
    _play_two_rounds(RAPID_LAYOUT)


def test_peerless_two_round_restore_and_replay() -> None:
    _play_two_rounds(PEERLESS_LAYOUT)


def _play_two_rounds(layout: str) -> None:
    paired = layout in (RAPID_LAYOUT, PEERLESS_LAYOUT)
    config = paired_config(layout) if paired else muster_config(layout=layout)
    assert config.mission_setup is not None
    assert config.mission_setup.source_version == "1.4"
    assert config.mission_setup.source_id == "gw-11e-warhammer-event-companion-v1-4-2026-12"
    assert config.mission_setup.terrain_layout_id == layout
    session = LocalGameSession()
    session.start(config)
    restored = False
    warp_windows: set[int] = set()
    for _ in range(800):
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 2 and not restored:
            snapshot = session.to_persistence_payload()
            session = LocalGameSession.from_persistence_payload(snapshot)
            assert session.to_persistence_payload() == snapshot
            assert session.advance_until_decision_or_terminal().decision_request == request
            restored = True
        if any(opt.label == "WARP PLUNGE" for opt in request.options):
            assert request.decision_type == "use_stratagem"
            assert request.actor_id == PLAYERS[0]
            assert state.active_player_id == PLAYERS[1]
            warp_windows.add(state.battle_round)
        result_id = f"ec-control:{request.request_id}"
        if request.decision_type == "submit_deployment_placement":
            placement = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
            unit = placement.unit_instance_id.rsplit(":", 1)[-1]
            result = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=deployment_placement_payload_for_request(
                    session.lifecycle, request=request, pose_factory=partial(_pose, layout, unit)
                ),
            )
        elif is_select_next_sequencing_participant_request(request):
            result = session.submit_option(
                request_id=request.request_id,
                result_id=result_id,
                option_id=request.options[0].option_id,
            )
        elif request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE:
            (decline,) = (
                opt
                for opt in request.options
                if isinstance(opt.payload, dict) and opt.payload.get("activate") is False
            )
            result = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=decline.option_id
            )
        else:
            result = submit_standard_smoke_decision(session, status, request)
        assert result.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, (request.decision_type, result.message, result.payload)
    else:
        raise AssertionError("Two-round control exceeded its decision budget.")

    assert restored
    assert warp_windows == (set() if paired else {1, 2})
    events = session.lifecycle.decision_controller.event_log.records
    # The general boundary event carries the next active player after Fight.
    completed = [
        (
            p["battle_round"],
            p["active_player_id"],
            p["phase"] if event.event_type == "fight_phase_completed" else p["completed_phase"],
        )
        for event in events
        if isinstance(p := event.payload, dict)
        and (
            event.event_type == "fight_phase_completed"
            or (
                event.event_type == "battle_phase_completed"
                and p["completed_phase"] != BattlePhase.FIGHT.value
            )
        )
    ]
    assert completed == [
        (number, player, phase.value)
        for number in (1, 2)
        for player in PLAYERS
        for phase in BattlePhase
    ]
    assert any(
        event.event_type == "movement_activation_completed"
        and isinstance(event.payload, dict)
        and event.payload.get("movement_phase_action") == "normal_move"
        for event in events
    )
    grants = [
        (p["player_id"], p["battle_round"], p["applied_amount"])
        for event in events
        if event.event_type in {"command_points_gained", "command_points_gain_capped"}
        and isinstance(p := event.payload, dict)
        and p.get("source_id") == "faction-app:emperors-children:army-rules"
        and p["battle_round"] in (1, 2)
    ]
    assert sorted(grants, key=str) == [(player, n, 1) for player in PLAYERS for n in (1, 2)]
    checkpoint = session.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="december-ec-control")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]
