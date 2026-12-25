"""Move an enemy unit through the ordinary Movement phase facade."""

from tests.support.section04_fixtures import choose
from tests.support.section09_fixtures import propose
from tests.support.section12_fixtures import begin

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.geometry.pose import Pose


def move_enemy(
    game: LocalGameSession,
    dx: float,
    *,
    action: str = "normal_move",
    unit_id: str = "army-beta:enemy",
) -> DecisionRequest:
    request = begin(game)
    assert request.decision_type == "select_movement_unit", request.decision_type
    choose(game, request, unit_id)
    request = begin(game)
    assert request.decision_type == "select_movement_action", request.decision_type
    choose(game, request, action)
    request = begin(game)
    assert request.decision_type == "submit_movement_proposal", request.decision_type
    state = game.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    unit = next(
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == unit_id
    )
    (model,) = state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    pos = model.pose.position
    outcome = propose(
        game,
        request,
        unit,
        (Pose.at(pos.x + dx, pos.y, pos.z),),
        result_id=f"{request.request_id}:path",
    )
    assert outcome.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, outcome
    return begin(game)
