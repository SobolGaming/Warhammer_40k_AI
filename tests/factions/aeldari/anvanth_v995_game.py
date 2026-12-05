"""Scripted native Anvanth decisions for the official Reconnaissance mirror."""

from __future__ import annotations

from collections.abc import Callable
from time import monotonic

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.geometry.pose import Pose

# All anchors are Player A coordinates in the 44 x 60 inch official terrain layout.
# Each row gives central x, initial y, base spacing, and formation columns.
_DEPLOYMENT = {
    "night-spinner": (4.0, 55.0, 1.6, 1),
    "war-walkers": (10.0, 55.0, 2.8, 2),
    "wraithlord": (21.0, 55.0, 1.6, 1),
    "shroud-runners-2": (27.0, 55.0, 2.5, 3),
    "corsair-voidreavers-2": (16.0, 55.0, 1.6, 3),
    "fire-dragons": (38.0, 55.0, 1.6, 3),
    "rangers-1": (33.0, 55.0, 1.6, 3),
    "rangers-2": (4.0, 49.0, 1.6, 3),
    "shroud-runners-1": (4.0, 45.0, 2.5, 3),
    "solitaire": (21.0, 49.0, 1.6, 1),
    "swooping-hawks": (32.0, 49.0, 1.6, 3),
    "wraithblades": (40.0, 50.0, 2.2, 3),
    "corsair-voidreavers-1": (4.0, 41.0, 1.6, 3),
    "warp-spiders-1": (17.0, 44.0, 1.6, 3),
    "warp-spiders-2": (11.0, 58.5, 1.6, 6),
}

_OPTION_BY_DECISION = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
    "select_movement_action_grant": "decline_movement_action_grant",
    "select_triggered_movement": "decline_triggered_movement",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charging_unit": "complete_charge_phase",
    "use_stratagem": "decline_stratagem_window",
}


def play_anvanth_mirror(
    session: LocalGameSession,
    *,
    through_round: int,
    max_seconds: float,
    checkpoint: Callable[[LocalGameSession], None] | None = None,
) -> None:
    """Run from setup or a saved decision boundary to a round boundary or terminal result."""
    deadline = monotonic() + max_seconds
    current_boundary: tuple[GameLifecycleStage, int | None, int, str | None] | None = None
    for _ in range(1_200):
        assert monotonic() < deadline, "Anvanth mirror exceeded its wall-time limit."
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        boundary = (state.stage, state.setup_step_index, state.battle_round, state.active_player_id)
        if checkpoint is not None and boundary != current_boundary:
            checkpoint(session)
        current_boundary = boundary
        if status.status_kind is LifecycleStatusKind.TERMINAL:
            assert state.battle_round == through_round, status.to_payload()
            return
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round > through_round:
            return
        request = status.decision_request
        assert request is not None
        status = _submit_decision(session, status, request)
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, (request.decision_type, request.request_id, status.to_payload())
    raise AssertionError("Anvanth mirror exceeded its decision limit.")


def _submit_decision(
    session: LocalGameSession, status: LifecycleStatus, request: DecisionRequest
) -> LifecycleStatus:
    result_id = f"anvanth-mirror:{request.request_id}"
    if request.decision_type == "submit_deployment_placement":
        deployment = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        # The attached rules unit is identified by its bodyguard selection.
        selection_id = deployment.unit_instance_id.rsplit(":", 1)[-1]
        x, y, spacing, columns = _DEPLOYMENT[selection_id]

        def pose(index: int, player_id: str, _model_id: str) -> Pose:
            model_x = x + spacing * (index % columns - (columns - 1) / 2)
            model_y = y + spacing * (index // columns)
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
    if request.decision_type == "submit_movement_proposal":
        return submit_default_movement_proposal_if_pending(
            session.lifecycle,
            status,
            result_id=result_id,
            dx=0.0,
            dy=-0.25 if request.actor_id == "player-a" else 0.25,
        )
    if request.decision_type == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload={"submission_kind": "decline_stratagem_window"},
        )
    if request.decision_type in {"select_deployment_unit", "select_movement_unit"}:
        option_id = request.options[0].option_id
    elif request.decision_type == "select_movement_action":
        assert isinstance(request.payload, dict)
        unit_id = request.payload["unit_instance_id"]
        assert isinstance(unit_id, str)
        option_id = "normal_move" if unit_id.endswith(":night-spinner") else "remain_stationary"
    elif request.decision_type == "select_faction_rule_setup_option":
        assert isinstance(request.payload, dict)
        assert request.payload.get("submission_kind") == "catalog_start_battle_keyword_choice"
        unit_id = request.payload.get("source_unit_instance_id")
        assert isinstance(unit_id, str), request.to_payload()
        assert unit_id.endswith(":wraithlord"), request.to_payload()
        (option_id,) = (
            option.option_id
            for option in request.options
            if isinstance(option.payload, dict)
            and option.payload.get("selected_keyword") == "INFANTRY"
        )
    elif request.decision_type == "select_faction_rule_turn_end_option":
        (option_id,) = (
            option.option_id for option in request.options if option.option_id.endswith(":decline")
        )
    else:
        option_id = _OPTION_BY_DECISION[request.decision_type]
    assert option_id in {option.option_id for option in request.options}, request.to_payload()
    return session.submit_option(
        request_id=request.request_id, option_id=option_id, result_id=result_id
    )
