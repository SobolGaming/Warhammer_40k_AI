"""Real formation choices for tests that stage their own deployed combat positions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.adapters.decisions import result_for_option
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleStage, LifecycleStatusKind, SetupStep
from warhammer40k_core.engine.setup_flow import SetupFlow

if TYPE_CHECKING:
    from tests.support.faction_batch01 import Scene


def through_formations(config: GameConfig) -> GameLifecycle:
    """Stop at DEPLOY_ARMIES before the first placement request, even without reserves."""
    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle

    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    life = session.lifecycle
    state = life.state
    assert state is not None
    decisions = life.decision_controller
    bundle = runtime_content_bundle(life)
    flow = SetupFlow(
        runtime_modifier_registry=bundle.runtime_modifier_registry,
        battle_formation_hooks=bundle.battle_formation_hook_registry,
        start_battle_hooks=bundle.start_battle_hook_registry,
    )
    # The facade would immediately ask for a deployment zone on these compact maps.
    # Use the same validated one-step flow through the last actual formation choice.
    while state.current_setup_step is not SetupStep.DEPLOY_ARMIES:
        assert state.current_setup_step in {
            SetupStep.SELECT_SECONDARY_MISSIONS,
            SetupStep.DECLARE_BATTLE_FORMATIONS,
        }
        assert not life.reaction_queue.frames
        if decisions.queue.pending_requests:
            (request,) = decisions.queue.pending_requests
            assert status.decision_request == request
            assert (
                flow.invalid_pending_request_status(
                    state=state,
                    decisions=decisions,
                    config=config,
                    pending_request=request,
                    reaction_frame_count=0,
                )
                is None
            )
            if request.decision_type == "select_secondary_missions":
                option = "fixed:" + ":".join(config.fixed_secondary_mission_ids[:2])
            else:
                assert request.decision_type == "select_reserve_declaration", request.decision_type
                option = "complete_reserve_declarations"
            result = result_for_option(
                request=request, option_id=option, result_id=f"formation-{len(decisions.records)}"
            )
            decisions.submit_result(result)
            flow.apply_decision(state=state, decisions=decisions, config=config, result=result)
        status = flow.advance(state=state, decisions=decisions, config=config)
        assert status.status_kind in {
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        }, status
    assert not decisions.queue.pending_requests
    assert not life.reaction_queue.frames
    return life


def with_formations(scene: Scene) -> Scene:
    """Use only the unplayed scene's positions and turn as a battle fixture."""
    from tests.support.faction_batch01 import Scene

    original = scene.state
    assert original.stage is GameLifecycleStage.BATTLE
    assert original.battlefield_state is not None
    assert not scene.session.lifecycle.decision_controller.records
    assert not scene.session.lifecycle.decision_controller.event_log.records
    prefix = through_formations(scene.session.lifecycle.config)
    state = prefix.state
    assert state is not None
    assert state.army_definitions == original.army_definitions
    state.replace_battlefield_state(original.battlefield_state)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = original.battle_phase_index
    state.battle_round = original.battle_round
    state.active_player_id = original.active_player_id
    return Scene(
        LocalGameSession(prefix),
        state,
        {u.unit_instance_id: u for army in state.army_definitions for u in army.units},
    )
