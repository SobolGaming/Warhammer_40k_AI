from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic
from uuid import uuid4

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.army_points import catalog_with_mfm_points
from warhammer40k_core.engine.catalog_rule_consumption import (
    CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID,
)
from warhammer40k_core.engine.catalog_selectable_ability_mode_support import (
    BEGUILING_FORM_MODE_SEMANTIC,
    CATALOG_IR_COMMAND_PHASE_ABILITY_MODE_CONSUMER_ID,
)
from warhammer40k_core.engine.command_phase_start_hooks import (
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.primary_mission_choice_payloads import (
    PUNISHMENT_CHOICE_KIND,
    PrimaryMissionChoiceData,
)
from warhammer40k_core.engine.primary_mission_choices import (
    PUNISHMENT_CHOICE_RULE_ID,
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_07,
    mfm_2026_10,
)

ROSTER = (
    Path(__file__).with_name("integration")
    / "fixtures"
    / ("court-of-slaughter-strike-force-v995.json")
)
LAYOUT = "purge-the-foe-vs-disruption-layout-2"
PLAYERS = ("player-a", "player-b")
MOVING_UNIT = "maulerfiend"

# Player A formation centers, first-row y, base spacing, and columns.
# Player B rotates the same formation into the opposite deployment zone.
_DEPLOYMENT = {
    "fulgrim": (4.0, 55.5, 1.7, 1),
    "daemon-prince-of-slaanesh": (9.0, 56.0, 1.7, 1),
    "maulerfiend": (22.0, 56.0, 1.7, 1),
    "flawless-blades-lucius": (15.0, 55.5, 1.9, 4),
    "flawless-blades-2": (28.0, 55.5, 1.7, 3),
    "flawless-blades-3": (35.0, 54.0, 1.7, 3),
    "infractors": (40.5, 50.5, 1.7, 3),
    "noise-marines-1": (5.0, 47.5, 1.7, 3),
    "noise-marines-2": (15.5, 44.5, 1.7, 3),
}

_OPTIONS = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
    "select_movement_action_grant": "decline_movement_action_grant",
    "select_triggered_movement": "decline_triggered_movement",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charging_unit": "complete_charge_phase",
    "use_stratagem": "decline_stratagem_window",
}


def october_catalog(historical_catalog: ArmyCatalog) -> ArmyCatalog:
    historical = mfm_2026_07.source_package()
    current = mfm_2026_10.source_package()
    return catalog_with_mfm_points(
        catalog=replace(
            historical_catalog,
            enhancements=tuple(
                replace(
                    entry,
                    source_id=entry.source_id.replace(
                        historical.source_package_id, current.source_package_id, 1
                    ),
                )
                if entry.source_id.startswith(
                    f"{historical.source_package_id}:faction:emperors-children:"
                )
                else entry
                for entry in historical_catalog.enhancements
            ),
        ),
        faction_id="emperors-children",
        source_package=current,
    )


def new_session() -> LocalGameSession:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog = october_catalog(package.army_catalog)
    roster = load_player_army_list(ROSTER)
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="disruption",
    )
    session = LocalGameSession()
    session.start(
        GameConfig(
            game_id="court-spectacle-strike-force-v995",
            private_rng_seed="c7" * 32,
            ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
                mission, rules_overlay_ids=()
            ),
            army_catalog=catalog,
            army_muster_requests=tuple(
                army_muster_request_from_player_army_list(
                    catalog=catalog,
                    army_list=replace(
                        roster,
                        force_disposition_id=mission.primary_mission_assignment_for_player(
                            player
                        ).force_disposition_id,
                    ),
                    points_source_package=mfm_2026_10.source_package(),
                    army_id=f"court-{player[-1]}",
                    player_id=player,
                )
                for player in PLAYERS
            ),
            player_ids=PLAYERS,
            turn_order=PLAYERS,
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            model_geometries=package.model_geometries,
            mission_setup=mission,
        )
    )
    return session


def _deployment_pose(request: DeploymentPlacementRequest) -> Callable[[int, str, str], Pose]:
    selection_id = request.unit_instance_id.rsplit(":", 1)[-1]
    x, y, spacing, columns = _DEPLOYMENT[selection_id]

    def pose(index: int, player: str, _model_id: str) -> Pose:
        px = x + spacing * (index % columns - (columns - 1) / 2)
        py = y + spacing * (index // columns)
        if player == PLAYERS[0]:
            return Pose.at(px, py)
        return Pose.at(44 - px, 60 - py, facing_degrees=180)

    return pose


def punishment_option_id(request: DecisionRequest) -> str:
    offered = PrimaryMissionChoiceData.from_payload(request.payload)
    if (
        offered.choice_kind != PUNISHMENT_CHOICE_KIND
        or offered.source_descriptor_id != PUNISHMENT_CHOICE_RULE_ID
        or offered.player_id != request.actor_id
    ):
        raise RuntimeError(f"Unscripted primary mission choice {request.to_payload()!r}")
    ranked_options: list[tuple[int, tuple[str, ...], str]] = []
    for option in request.options:
        choice = PrimaryMissionChoiceData.from_payload(option.payload)
        targets = choice.selected_target_ids
        if not targets or choice != offered.with_selected_targets(targets):
            raise RuntimeError(f"Primary mission option drifted from request {request.request_id}.")
        ranked_options.append((-len(targets), tuple(sorted(targets)), option.option_id))
    if not ranked_options:
        raise RuntimeError(f"Primary mission request {request.request_id} has no options.")
    return min(ranked_options)[2]


def faction_option_id(request: DecisionRequest) -> str:
    offered = request.payload
    if not isinstance(offered, dict) or offered.get("player_id") != request.actor_id:
        raise RuntimeError(f"Invalid faction choice authority {request.to_payload()!r}")
    source_unit = offered.get("source_unit_instance_id")
    hook_id = offered.get("hook_id")
    key: str
    value: str | bool
    if (
        request.decision_type == SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE
        and hook_id == CATALOG_IR_COMMAND_PHASE_ABILITY_MODE_CONSUMER_ID
        and isinstance(source_unit, str)
        and source_unit.endswith(":fulgrim")
    ):
        key, value = "selected_mode_semantic", BEGUILING_FORM_MODE_SEMANTIC
    elif (
        request.decision_type == SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE
        and hook_id == CATALOG_IR_ONCE_PER_BATTLE_ABILITY_CONSUMER_ID
        and offered.get("ability_name") == "Euphoric Strikes"
        and isinstance(source_unit, str)
        and source_unit.endswith(":lord-exultant")
    ):
        key, value = "activate", False
    else:
        raise RuntimeError(f"Unscripted faction choice {request.to_payload()!r}")
    matches = [
        option.option_id
        for option in request.options
        if isinstance(option.payload, dict)
        and option.payload.get("player_id") == request.actor_id
        and option.payload.get("hook_id") == hook_id
        and option.payload.get("source_unit_instance_id") == source_unit
        and option.payload.get(key) == value
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one scripted faction option for {request.request_id}.")
    return matches[0]


def submit_standard_smoke_decision(
    session: LocalGameSession, status: LifecycleStatus, request: DecisionRequest
) -> LifecycleStatus:
    result_id = f"court-smoke:{request.request_id}"
    kind = request.decision_type
    if kind == "submit_deployment_placement":
        deployment = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload=deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_deployment_pose(deployment)
            ),
        )
    if kind == "submit_movement_proposal":
        return submit_default_movement_proposal_if_pending(
            session.lifecycle,
            status,
            result_id=result_id,
            dx=0.0,
            dy=-0.25 if request.actor_id == PLAYERS[0] else 0.25,
        )
    if kind == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload={"submission_kind": "decline_stratagem_window"},
        )

    options = {option.option_id for option in request.options}
    if kind == "select_deployment_unit":
        option = request.options[0].option_id
    elif kind == SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE:
        option = punishment_option_id(request)
    elif kind in {
        SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
        SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    }:
        option = faction_option_id(request)
    elif kind == "select_movement_unit":
        option = next(
            (candidate for candidate in options if candidate.endswith(f":{MOVING_UNIT}")),
            request.options[0].option_id,
        )
    elif kind == "select_movement_action":
        assert isinstance(request.payload, dict)
        unit_id = request.payload["unit_instance_id"]
        assert isinstance(unit_id, str)
        option = "normal_move" if unit_id.endswith(f":{MOVING_UNIT}") else "remain_stationary"
    else:
        option = _OPTIONS.get(kind, "")
    if option not in options:
        raise RuntimeError(f"Unscripted native decision {request.to_payload()!r}")
    return session.submit_option(
        request_id=request.request_id, result_id=result_id, option_id=option
    )


def _write_checkpoint(path: Path, session: LocalGameSession) -> None:
    checkpoint = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    checkpoint.write_text(
        json.dumps(session.to_persistence_payload(), allow_nan=False), encoding="utf-8"
    )
    checkpoint.replace(path)


def play_court_spectacle(
    session: LocalGameSession, *, rounds: int, max_seconds: float, checkpoint: Path | None = None
) -> None:
    deadline = monotonic() + max_seconds
    saved_boundary: tuple[GameLifecycleStage, int | None, int, str | None] | None = None
    for _ in range(800):
        if monotonic() >= deadline:
            raise TimeoutError("The native Court and Spectacle smoke exceeded its time budget.")
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        boundary = (state.stage, state.setup_step_index, state.battle_round, state.active_player_id)
        if checkpoint is not None and boundary != saved_boundary:
            _write_checkpoint(checkpoint, session)
            saved_boundary = boundary
        if status.status_kind is LifecycleStatusKind.TERMINAL:
            assert rounds == state.battle_round == 5, status.to_payload()
            return
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round > rounds:
            assert rounds == 2
            assert state.battle_round == 3
            return
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
        assert status.decision_request is not None
        result = submit_standard_smoke_decision(session, status, status.decision_request)
        if result.status_kind in {LifecycleStatusKind.INVALID, LifecycleStatusKind.UNSUPPORTED}:
            raise RuntimeError(result.to_payload())
    raise RuntimeError("The native Court and Spectacle smoke exceeded its decision budget.")


def phase_progression_evidence(
    session: LocalGameSession,
    rounds: int,
    *,
    expected_enhancements: tuple[int, int] = (5, 5),
) -> dict[str, object]:
    state = session.lifecycle.state
    assert state is not None
    events = session.lifecycle.decision_controller.event_log.records
    completed: set[tuple[object, object, object]] = set()
    for event in events:
        payload = event.payload
        if not isinstance(payload, dict):
            continue
        if event.event_type == "fight_phase_completed":
            completed.add((payload["battle_round"], payload["active_player_id"], payload["phase"]))
        elif event.event_type == "battle_phase_completed" and payload["completed_phase"] != "fight":
            completed.add(
                (payload["battle_round"], payload["active_player_id"], payload["completed_phase"])
            )
    expected = {
        (round_number, player, phase.value)
        for round_number in range(1, rounds + 1)
        for player in PLAYERS
        for phase in BattlePhase
    }
    assert expected <= completed, expected - completed
    moved = [
        event
        for event in events
        if event.event_type == "movement_activation_completed"
        and isinstance(event.payload, dict)
        and event.payload.get("movement_phase_action") == "normal_move"
    ]
    assert moved, "Expected witnessed Normal movement."
    assert tuple(army.player_id for army in state.army_definitions) == PLAYERS
    for army, enhancement_count in zip(state.army_definitions, expected_enhancements, strict=True):
        assert army.roster_legality_report.is_legal
        assert len(army.units) == 13
        assert len(army.attached_units) == 4
        assert len(army.enhancement_assignments) == enhancement_count
    assert state.mission_setup is not None
    return {
        "layout": state.mission_setup.terrain_layout_id,
        "completed_rounds": rounds,
        "scope": "setup_movement_and_phase_progression",
        "completed_player_phases": len(expected),
        "normal_moves": len(moved),
        "terminal": state.stage is GameLifecycleStage.COMPLETE,
        "decision_count": session.decision_record_count(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the strict v995 Court and Spectacle mirror.")
    parser.add_argument("--rounds", type=int, choices=(2, 5), required=True)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--verify-replay", action="store_true")
    args = parser.parse_args()
    checkpoint: Path = args.checkpoint
    if args.resume:
        session = LocalGameSession.from_persistence_payload(json.loads(checkpoint.read_bytes()))
        assert session.lifecycle.config.game_id == "court-spectacle-strike-force-v995"
    else:
        if checkpoint.exists():
            parser.error("Checkpoint exists. Choose another file or pass --resume.")
        session = new_session()
    started = monotonic()
    play_court_spectacle(
        session, rounds=args.rounds, max_seconds=args.max_seconds, checkpoint=checkpoint
    )
    evidence = phase_progression_evidence(session, args.rounds)
    if args.verify_replay:
        checkpoint_payload = session.to_persistence_payload()
        restored = LocalGameSession.from_persistence_payload(checkpoint_payload)
        assert restored.to_persistence_payload() == checkpoint_payload
        result = ReplayRunner.from_payload(
            session.replay_artifact(artifact_id=f"court-spectacle-{args.rounds}-rounds")
        ).run()
        assert result.reproduced_exactly, result.diagnostics
        evidence["replayed_exactly"] = True
    evidence["wall_seconds"] = monotonic() - started
    print(json.dumps(evidence, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
