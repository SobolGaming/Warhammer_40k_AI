"""Two full headless turns per player with the native Strike Force mission."""

from time import monotonic

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.brazen_butchers_v995 import LAYOUT, pair_session
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose

_DEPLOYMENT = {
    "khorne-lord-of-skulls": (4.0, 5.0),
    "forgefiend-1": (2.5, 13.0),
    "forgefiend-2": (3.5, 20.0),
    "forgefiend-3": (3.0, 25.0),
    "maulerfiend-1": (2.8, 31.7),
    "maulerfiend-2": (3.0, 37.0),
    "chaos-rhino": (9.05, 41.5),
    "chaos-terminators-1": (3.5, 42.0),
    "chaos-terminators-2": (10.8, 56.0),
}

_OPTIONS = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
    "select_faction_rule_battle_round_option": "world_eaters:blessings:none",
    "start_mission_action": "continue_to_shooting",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charging_unit": "complete_charge_phase",
    "use_stratagem": "decline_stratagem_window",
    "select_movement_action_grant": "decline_movement_action_grant",
}


def test_daemon_engine_terminator_strike_force_plays_two_rounds() -> None:
    session = pair_session()
    deadline = monotonic() + 180
    for _ in range(500):
        assert monotonic() < deadline, "Two-round Strike Force smoke exceeded 180 seconds."
        status = session.advance_until_decision_or_terminal()
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
        state = session.lifecycle.state
        assert state is not None
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round == 3:
            break
        request = status.decision_request
        assert request is not None
        outcome = _submit(session, status, request)
        assert outcome.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, (request.decision_type, request.request_id, outcome.to_payload())
    else:
        raise AssertionError("Two-round Strike Force smoke exceeded 500 decisions.")

    assert state.mission_setup is not None
    assert state.mission_setup.terrain_layout_id == LAYOUT
    assert tuple(army.force_disposition_id for army in state.army_definitions) == (
        "take-and-hold",
        "disruption",
    )
    for army, muster_request in zip(
        state.army_definitions, session.lifecycle.config.army_muster_requests, strict=True
    ):
        assert army.roster_legality_report.is_legal
        assert (
            sum(row.points for row in army.unit_points)
            + sum(row.points for row in muster_request.enhancement_point_values)
            == 2_000
        )
    records = session.lifecycle.decision_controller.records
    assert (
        sum(record.request.decision_type == "submit_deployment_placement" for record in records)
        == 18
    )
    assert (
        sum(record.request.decision_type == "submit_movement_proposal" for record in records) == 4
    )
    assert {row.battle_round for row in state.objective_control_records} >= {1, 2}
    artifact = session.replay_artifact(artifact_id="brazen-butchers-two-rounds")
    assert ReplayRunner.from_payload(artifact).run().reproduced_exactly


def _submit(
    session: LocalGameSession, status: LifecycleStatus, request: DecisionRequest
) -> LifecycleStatus:
    result_id = f"brazen-butchers:{request.request_id}"
    family = request.decision_type
    if family == "submit_deployment_placement":
        # The proposal helper validates the full request before it calls the pose factory.
        assert isinstance(request.payload, dict)
        proposal = request.payload["proposal_request"]
        assert isinstance(proposal, dict)
        unit_instance_id = proposal["unit_instance_id"]
        assert isinstance(unit_instance_id, str)
        unit = unit_instance_id.rsplit(":", 1)[-1]
        x, y = _DEPLOYMENT[unit]

        def pose(index: int, player_id: str, _model_id: str) -> Pose:
            if unit.startswith("chaos-terminators"):
                model_x = x + (index % 3 - 1) * 1.7
                model_y = y + (index // 3) * 1.7
            else:
                model_x, model_y = x, y
            if player_id == "player-a":
                return Pose.at(model_x, model_y)
            return Pose.at(44 - model_x, 60 - model_y, facing_degrees=180)

        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload=deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=pose
            ),
        )
    if family == "submit_movement_proposal":
        return submit_default_movement_proposal_if_pending(
            session.lifecycle,
            status,
            result_id=result_id,
            dx=0.25 if request.actor_id == "player-a" else -0.25,
            dy=0.0,
        )
    if family == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload={"submission_kind": "decline_stratagem_window"},
        )
    if family == "select_deployment_unit":
        option_id = request.options[0].option_id
    elif family == "select_movement_unit":
        option_id = next(
            (
                option.option_id
                for option in request.options
                if option.option_id.endswith(":maulerfiend-1")
            ),
            request.options[0].option_id,
        )
    elif family == "select_movement_action":
        assert isinstance(request.payload, dict)
        unit_id = request.payload["unit_instance_id"]
        assert isinstance(unit_id, str)
        option_id = "normal_move" if unit_id.endswith(":maulerfiend-1") else "remain_stationary"
    else:
        option_id = _OPTIONS[family]
    assert option_id in {option.option_id for option in request.options}, request.to_payload()
    return session.submit_option(
        request_id=request.request_id, option_id=option_id, result_id=result_id
    )
