"""Ordinary December formations followed by the fixed, already-placed ability scenes."""

from __future__ import annotations

from tests.factions.chaos_daemons.december_game import exact_restore
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import unit_placement_at
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from warhammer40k_core.adapters.decisions import result_for_option
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatusKind,
    SetupStep,
)
from warhammer40k_core.engine.setup_flow import SetupFlow
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.pose import Pose

_CHOICES = (
    ("select_secondary_missions", "fixed:assassination:bring_it_down"),
    ("select_reserve_declaration", "complete_reserve_declarations"),
)
FORMATION_DECISIONS = 2 * len(_CHOICES)


def before_deployment(
    config: GameConfig, *, deep_strike_units: int = 0, reserve_id: str | None = None
) -> GameLifecycle:
    """Finish actual muster, terrain, formation hooks and reserve declarations."""
    assert deep_strike_units in (0, 1, 2)
    session = LocalGameSession()
    session.start(config)
    life = session.lifecycle
    core_choices = 0
    for i in range(FORMATION_DECISIONS):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        kind, option = _CHOICES[i // 2]
        for _ in range((4, 1, 2, 1)[i] * deep_strike_units):
            assert request.decision_type == "select_core_ability_instance"
            assert {option.label for option in request.options} == {
                "Deep Strike",
                "core-deep-strike",
            }
            assert request.actor_id == "player-b"
            core_choices += 1
            core = session.submit_option(
                request_id=request.request_id,
                option_id=min(option.option_id for option in request.options),
                result_id=f"deep-strike-{session.decision_record_count()}",
            )
            assert core.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            request = core.decision_request
            assert request is not None
        assert request.decision_type == kind, (
            i,
            request.decision_type,
            request.actor_id,
            request.options[:2],
        )
        assert request.actor_id == config.player_ids[i % 2]
        if reserve_id is not None and i == 2:
            status = session.submit_option(
                request_id=request.request_id,
                option_id="declare_deep_strike:" + reserve_id,
                result_id="formation-reserve",
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            request = status.decision_request
            assert request is not None
            assert request.decision_type == kind
            assert request.actor_id == config.player_ids[0]
        result_id = f"formation-{i}"
        if i + 1 < FORMATION_DECISIONS:
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            continue

        # The facade normally advances straight to the first deployment request.
        # Stop at the preceding completed step so that no request needs discarding.
        state = life.state
        assert state is not None
        original_step = state.current_setup_step
        assert original_step is SetupStep.DECLARE_BATTLE_FORMATIONS
        assert not life.reaction_queue.frames
        bundle = runtime_content_bundle(life)
        flow = SetupFlow(
            runtime_modifier_registry=bundle.runtime_modifier_registry,
            battle_formation_hooks=bundle.battle_formation_hook_registry,
            start_battle_hooks=bundle.start_battle_hook_registry,
        )
        decisions = life.decision_controller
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
        result = result_for_option(request=request, option_id=option, result_id=result_id)
        decisions.submit_result(result)
        flow.apply_decision(state=state, decisions=decisions, config=config, result=result)
        done = flow.advance(state=state, decisions=decisions, config=config)
        assert done.status_kind is LifecycleStatusKind.ADVANCED
        assert state.current_setup_step is SetupStep.DEPLOY_ARMIES
        assert not decisions.queue.pending_requests
        assert core_choices == 8 * deep_strike_units
        assert len(decisions.records) == FORMATION_DECISIONS + core_choices + int(
            reserve_id is not None
        )
    return life


def formation_scene(
    *, config: GameConfig, origins: dict[str, Pose], battle_phase: BattlePhase, turn_player_id: str
) -> tuple[GameLifecycle, dict[str, UnitInstance]]:
    """Retain the original one-model placements and phase, with genuine setup history."""
    return formation_model_scene(
        config=config,
        poses={key: (pose,) for key, pose in origins.items()},
        battle_phase=battle_phase,
        turn_player_id=turn_player_id,
    )


def formation_model_scene(
    *,
    config: GameConfig,
    poses: dict[str, tuple[Pose, ...]],
    deep_strike_units: int = 0,
    reserve_id: str | None = None,
    battle_phase: BattlePhase,
    turn_player_id: str,
) -> tuple[GameLifecycle, dict[str, UnitInstance]]:
    """Keep the authenticated formation prefix for units with multiple physical models."""
    life = before_deployment(config, deep_strike_units=deep_strike_units, reserve_id=reserve_id)
    state = life.state
    assert state is not None
    assert state.battlefield_state is not None
    battlefield = state.battlefield_state
    reserve_models: tuple[str, ...] = ()
    units: dict[str, UnitInstance] = {}
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        for unit in army.units:
            if unit.unit_instance_id == reserve_id:
                reserve_models = unit.own_model_ids()
                assert set(reserve_models) == set(state.unarrived_reserve_model_ids())
                continue
            key = unit.unit_instance_id.split(":", 1)[1]
            assert key not in units
            assert len(unit.own_models) == len(poses[key])
            units[key] = unit
            battlefield = battlefield.with_added_unit_placement(
                unit_placement_at(
                    unit, army_id=army.army_id, player_id=army.player_id, poses=poses[key]
                )
            )
    assert units.keys() == poses.keys()
    state.replace_battlefield_state(battlefield)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(battle_phase)
    state.battle_round = 1
    state.active_player_id = turn_player_id
    record_current_battlefield_placements_for_fixture(
        state, decisions=life.decision_controller, reserve_model_ids=reserve_models
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=life.decision_controller)
    return exact_restore(life), units


def formation_session(life: GameLifecycle) -> LocalGameSession:
    # Shared checkpoint helper preserves prior decisions and anchors replay at
    # the strict scene snapshot. Its implementation does not require casualties.
    assert len(life.decision_controller.records) == FORMATION_DECISIONS
    return session_from_casualty_checkpoint(life)
