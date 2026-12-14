"""Submit a uniform translation for every component of a single rules unit."""

from tests.sequential_translation_helpers import leading_first_translation_paths
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose


def move_formation(
    session: LocalGameSession, request: DecisionRequest, dx: float
) -> LifecycleStatus:
    context = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert context.movement_phase_action is not None
    assert context.context is not None
    mode = context.context["movement_mode"]
    assert isinstance(mode, str)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    paths = tuple(
        (m.model_instance_id, (m.pose, Pose.at(m.pose.position.x + dx, m.pose.position.y)))
        for uid in unit.component_unit_instance_ids
        for m in state.battlefield_state.unit_placement_by_id(uid).model_placements
    )
    witness = PathWitness.for_paths(leading_first_translation_paths(paths, dx=dx))
    move = MovementProposalPayload(
        request.request_id,
        context.proposal_kind,
        context.unit_instance_id,
        context.movement_phase_action,
        witness,
        movement_mode=mode,
    )
    return session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=f"{request.request_id}:proposal",
        payload=validate_json_value(move.to_payload()),
    )
