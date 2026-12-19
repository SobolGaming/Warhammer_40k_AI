"""Config-started native combat sessions paused at real engine-issued windows.

The reference server starts these sessions from the posted ``GameConfig``. Every
decision before the window uses the ordinary session submission path, so HTTP
tests begin from authentic history, replay and persistence state.
"""

from __future__ import annotations

from dataclasses import dataclass

from tests.order135_counteroffensive_helpers import (
    native_combat_config,
    proposal_from_native_request,
    submit_native_combat_choice,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import LifecycleStatus

CHARGE_MOVE_WINDOW = "charge_move"
FIRE_OVERWATCH_WINDOW = "fire-overwatch"
COUNTEROFFENSIVE_WINDOW = "counteroffensive"


def ranged_native_combat_config(*, first_player: str) -> GameConfig:
    """One 48-inch-gun vehicle per army, so round-one Overwatch has a legal shooter."""
    return native_combat_config(
        first_player=first_player,
        datasheet_id="core-vehicle-monster",
        model_profile_id="core-vehicle-monster",
        unit_names=("one",),
    )


def native_window(request: DecisionRequest) -> str | None:
    if request.decision_type == "submit_stratagem_target_proposal":
        return proposal_from_native_request(request).stratagem_id
    if request.decision_type == "submit_movement_proposal":
        move = MovementProposalRequest.from_decision_request_payload(request.payload)
        if move.proposal_kind is ProposalKind.CHARGE_MOVE:
            return CHARGE_MOVE_WINDOW
    return None


@dataclass(slots=True)
class NativeWindowSession(LocalGameSession):
    window: str = ""
    actor_id: str = ""

    def start(self, config: GameConfig) -> LifecycleStatus:
        status = super().start(config)
        for _ in range(200):
            status = self.advance_until_decision_or_terminal()
            request = status.decision_request
            assert request is not None, status
            if native_window(request) == self.window and request.actor_id == self.actor_id:
                return status
            submit_native_combat_choice(self, request, first_player=config.turn_order[0])
        raise AssertionError(f"Native combat did not reach {self.window}.")
