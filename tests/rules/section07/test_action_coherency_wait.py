"""Retain movement evidence across a Mission Action and turn cleanup."""

from copy import copy, deepcopy
from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.movement import move_formation
from tests.phase11c_command_phase_helpers import (
    default_unit_selection,
    destroy_models_with_recorded_mortal_wounds,
    phase11c_config,
    with_model_offsets,
)
from tests.phase17n_primary_mission_helpers import phase17n_event_setup, phase17n_state_with_setup
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.missions import ObjectiveMarkerRole
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_decisions import DECLINE_MISSION_ACTION_START_OPTION_ID
from warhammer40k_core.engine.mission_terrain import (
    logical_terrain_area_within_player_territory,
    mission_logical_terrain_areas,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
    PrimaryMissionBoundaryCheckpoint,
)
from warhammer40k_core.engine.primary_mission_boundary_unit_history_authority import (
    validate_primary_mission_boundary_unit_history_authority,
)


def _movement_session(*, vanguard: bool) -> LocalGameSession:
    attacker = "reconnaissance" if vanguard else "take-and-hold"
    mission = phase17n_event_setup(
        layout_id=f"{attacker}-vs-priority-assets-layout-1",
        attacker_force_disposition_id=attacker,
        defender_force_disposition_id="priority-assets",
    )
    units = tuple(default_unit_selection("intercessor-unit-" + i) for i in ("3", "4"))
    state = phase17n_state_with_setup(
        setup=mission,
        active_player_id="player-b",
        phase=BattlePhase.MOVEMENT,
        battle_round=2,
        player_b_units=units,
    )
    # The Section 07 fixture uses the canonical non-strict roster with this layout.
    config = phase11c_config(game_id=state.game_id, player_b_units=units)
    requests = tuple(
        replace(
            r,
            force_disposition_id=mission.primary_mission_assignment_for_player(
                r.player_id
            ).force_disposition_id,
        )
        for r in config.army_muster_requests
    )
    catalog = config.army_catalog
    assert catalog is not None
    (detachment,) = catalog.detachments
    detachment = replace(
        detachment, force_disposition_ids=(*detachment.force_disposition_ids, "priority-assets")
    )
    if vanguard:
        detachment = replace(
            detachment, force_disposition_ids=(*detachment.force_disposition_ids, attacker)
        )
    config = replace(
        config,
        army_catalog=replace(catalog, detachments=(detachment,)),
        army_muster_requests=requests,
        mission_setup=mission,
    )
    opponent, active = state.army_definitions
    board = state.battlefield_state
    assert board is not None
    enemy = opponent.units[0]
    for unit, role in zip(
        (enemy, *active.units),
        (
            ObjectiveMarkerRole.DEFENDER_HOME,
            ObjectiveMarkerRole.CENTRAL,
            ObjectiveMarkerRole.ATTACKER_HOME,
        ),
        strict=True,
    ):
        marker = next(o for o in mission.objective_markers if o.objective_role == role)
        if vanguard and role is ObjectiveMarkerRole.CENTRAL:
            area = next(
                a
                for a in mission_logical_terrain_areas(mission)
                if logical_terrain_area_within_player_territory(
                    a, mission_setup=mission, player_id="player-a"
                )
            )
            x_min, y_min, x_max, y_max = area.bounds()
            marker = replace(marker, x_inches=(x_min + x_max) / 2, y_inches=(y_min + y_max) / 2)
        offsets = (
            tuple((x, 0.0) for x in (-4.0, -2.0, 0.0, 2.0, 4.0))
            if unit == enemy
            else ((-1.5, -1.0), (0.0, -1.0), (1.5, -1.0), (-1.5, 1.0), (0.0, 1.0))
        )
        board = board.with_unit_placement(
            with_model_offsets(
                board.unit_placement_by_id(unit.unit_instance_id), marker, offsets=offsets
            )
        )
    state.battlefield_state = board
    decisions = DecisionController()
    record_current_battlefield_placements_for_fixture(state, decisions=decisions)
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    if not vanguard:
        destroy_models_with_recorded_mortal_wounds(
            state=state,
            decisions=decisions,
            unit_instance_id=enemy.unit_instance_id,
            model_instance_ids=(enemy.own_model_ids()[2],),
            application_id="checkpoint-cut",
            destroying_player_id="player-b",
        )
    game = GameLifecycle(state=state, decision_controller=decisions, _config=config)
    return LocalGameSession(GameLifecycle.from_payload(game.to_payload()))


def _action_choice(*, vanguard: bool, decline: bool = False) -> LocalGameSession:
    session = _movement_session(vanguard=vanguard)
    action_id = "vanguard-operation" if vanguard else "secure-asset"
    assert begin(session).decision_type == "select_movement_unit"
    moved = "army-beta:intercessor-unit-4"
    acting = "army-beta:intercessor-unit-3"
    choose(session, moved, result_id="move")
    advance = choose(session, "advance", result_id="adv")
    assert (
        move_formation(session, advance, 0.2).status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    choose(session, acting, result_id="move2")
    action = choose(session, "remain_stationary", result_id="stationary")
    assert action.decision_type == "start_mission_action"
    (started,) = (
        o.option_id
        for o in action.options
        if o.option_id.startswith(f"start:{action_id}:{acting}:")
    )
    before = session.lifecycle.to_payload()
    (checkpoint,) = (
        payload_object(e["payload"])
        for e in before["decisions"]["event_log"]
        if isinstance(e["payload"], dict) and e["payload"].get("boundary_kind") == "action_request"
    )
    rows = checkpoint["advanced_unit_state_jsons"]
    assert isinstance(rows, list)
    assert len(rows) == 1
    assert isinstance(rows[0], str)
    assert moved in rows[0]
    game = GameLifecycle.from_payload(before)
    assert game.to_payload() == before
    session = LocalGameSession(game)
    selected = DECLINE_MISSION_ACTION_START_OPTION_ID if decline else started
    shooting = choose(session, selected, result_id="test0")
    assert shooting.decision_type == "select_shooting_unit"
    return session


@pytest.mark.parametrize("decline", [False, True], ids=["start", "decline"])
def test_action_history_during_coherency_wait(decline: bool) -> None:
    session = _action_choice(vanguard=False, decline=decline)
    game = session.lifecycle
    wait = choose(session, "complete_shooting_phase", result_id="test1")
    assert wait.decision_type == "select_coherency_casualty"
    assert wait.actor_id == "player-a"
    state = game.state
    assert state is not None
    assert not state.advanced_unit_states
    assert not state.end_turn_cleanup_states
    assert len(state.mission_action_states) == int(not decline)
    saved = game.to_payload()
    restored = GameLifecycle.from_payload(saved)
    assert restored.to_payload() == saved
    assert restored.pending_decision_request() == wait
    forged = deepcopy(saved)
    (roll,) = (
        e for e in forged["decisions"]["event_log"] if e["event_type"] == "advance_roll_resolved"
    )
    payload_object(
        payload_object(payload_object(roll["payload"])["advance_roll"])["modified_roll"]
    )["final_value"] = -1
    with pytest.raises(GameLifecycleError, match="Advance roll drifted"):
        GameLifecycle.from_payload(forged)
    assert game.to_payload() == saved


def test_vanguard_checkpoint_after_completed_cleanup() -> None:
    session = _action_choice(vanguard=True)
    order = choose(session, "complete_shooting_phase", result_id="test1")
    assert order.decision_type == "resolve_sequencing_order"
    (action,) = tuple(
        o.option_id for o in order.options if o.option_id.startswith("next:primary-action:")
    )
    following = choose(session, action, result_id="take-vanguard")
    assert following.decision_type == "select_movement_unit"
    game = session.lifecycle
    state = game.state
    assert state is not None
    assert state.active_player_id == "player-a"
    records = game.decision_controller.event_log.records
    (cutoff,) = tuple(
        i
        for i, e in enumerate(records)
        if isinstance(e.payload, dict) and e.payload.get("boundary_kind") == "turn_end"
    )
    checkpoint = PrimaryMissionBoundaryCheckpoint.from_payload(records[cutoff].payload)
    assert checkpoint.active_player_id == "player-b"
    assert not checkpoint.advanced_unit_state_jsons
    assert not checkpoint.fell_back_unit_state_jsons
    (cleanup,) = tuple(
        row
        for row in state.end_turn_cleanup_states
        if row.completes_boundary
        and row.active_player_id == checkpoint.active_player_id
        and row.battle_round == checkpoint.battle_round
        and row.phase == checkpoint.phase
    )
    saved = game.to_payload()
    assert GameLifecycle.from_payload(saved).to_payload() == saved
    incomplete = copy(state)
    incomplete.end_turn_cleanup_states = [
        row for row in state.end_turn_cleanup_states if row != cleanup
    ]
    with pytest.raises(GameLifecycleError, match="Advance state lacks exact authority"):
        validate_primary_mission_boundary_unit_history_authority(
            state=incomplete,
            event_records=records,
            decision_records=game.decision_controller.records,
            checkpoint_index=cutoff,
            checkpoint=checkpoint,
        )
    assert game.to_payload() == saved
