"""December Coterie dice replacement through actual attached-unit shots."""

from dataclasses import replace

import pytest

from tests.factions.emperors_children.december_muster import unholy_fortune_config
from tests.formation_setup_helpers import through_formations
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.phase15c_fight_order_helpers import unit_placement_at
from tests.setup_completion_helpers import record_current_battlefield_placements_for_fixture
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import declare_shooting, shooting_request, weapon_rows
from tests.support.section11_fixtures import begin, events
from tests.support.sorcerer_native import native_choice
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.boundary_sequencing import start_turn_context
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.timing_window_events import record_timing_window_boundary
from warhammer40k_core.geometry.pose import Pose

LORD = "ec-a:lord-kakophonist-1"
GUARD = "ec-a:noise-marines-1"
PRINCE = "ec-b:daemon-prince-of-slaanesh"
GROUP = "attached-unit:" + GUARD


def _shooting(*, shocked: bool) -> LocalGameSession:
    from tests.setup_completion_helpers import enter_battle_for_fixture

    config = unholy_fortune_config()
    if shocked:
        config = replace(config, private_rng_seed="03" * 32)
    life = through_formations(config)
    state = life.state
    assert state is not None
    poses = {
        GUARD: tuple(Pose.at(30 + 1.6 * i, y) for y in (54, 55.6) for i in range(3)),
        LORD: (Pose.at(28, 55),),
        PRINCE: (Pose.at(40, 55),),
    }
    board = state.battlefield_state
    assert board is not None
    for army in state.army_definitions:
        assert army.roster_legality_report.is_legal
        for unit in army.units:
            board = board.with_added_unit_placement(
                unit_placement_at(
                    unit,
                    army_id=army.army_id,
                    player_id=army.player_id,
                    poses=poses[unit.unit_instance_id],
                )
            )
    state.replace_battlefield_state(board)
    decisions = life.decision_controller
    record_current_battlefield_placements_for_fixture(state, decisions=decisions)
    enter_battle_for_fixture(state, decisions=decisions)
    if shocked:
        active_army = state.army_definition_for_player("player-a")
        assert active_army is not None
        destroy_models_with_recorded_mortal_wounds(
            state=state,
            decisions=decisions,
            unit_instance_id=GROUP,
            model_instance_ids=active_army.unit_by_id(GUARD).own_model_ids()[-4:],
            application_id="fortune:prior-casualties",
            destroying_player_id="player-b",
        )
    else:
        state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
        for closed in (False, True):
            record_timing_window_boundary(
                decisions=decisions,
                window=start_turn_context(state).timing_window,
                completed=closed,
            )
    return session_from_casualty_checkpoint(life)


def _fire(session: LocalGameSession, source: str, target: str, profile: str) -> str:
    request = shooting_request(session, source)
    row = next(r for r in weapon_rows(request) if r["weapon_profile_id"] == profile)
    declare_shooting(session, request, [row], [target])
    return payload_text(row["model_instance_id"])


def _use(session: LocalGameSession, *, turn: str, die: str, model: str) -> None:
    request = begin(session)
    assert request.decision_type == "select_dice_result_override"
    assert request.actor_id == "player-a"
    state = session.lifecycle.state
    assert state is not None
    assert (state.battle_round, state.active_player_id) == (1, turn)
    army = state.army_definition_for_player("player-a")
    assert army is not None
    (bearer,) = army.unit_by_id(LORD).own_model_ids()
    assert model in army.unit_by_id(GUARD).own_model_ids()
    assert model != bearer
    data = payload_object(request.payload)
    assert (data["unit_id"], data["model_id"], data["roll_type"]) == (GROUP, model, die)
    assert "model_override" not in data
    owner = payload_object(data["enhancement_override"])
    assert owner["enhancement_id"] == "000010014005"
    assert owner["bearer_model_id"] == bearer
    assert (owner["battle_round"], owner["turn_player_id"]) == (1, turn)
    for player in state.player_ids:
        visible = session.view(viewer_player_id=player)["pending_decision"]
        assert visible is not None
        assert visible["actor_id"] == "player-a"
        assert visible["decision_type"] == request.decision_type
    before = session.lifecycle.to_payload()
    with pytest.raises(GameLifecycleError, match="does not own"):
        session.submit_viewer_option(
            viewer=ViewerContext.for_player("player-b"),
            request_id=request.request_id,
            option_id="use",
            result_id="foreign-pledge",
        )
    assert session.lifecycle.to_payload() == before
    native_choice(session, option_id="use")
    receipt = events(session, "dice_result_overridden")[-1]
    assert receipt["enhancement_override"] == owner
    updated = payload_object(receipt["updated_roll_state"])
    original = payload_object(data["roll_state"])
    assert updated["original_result"] == original["original_result"]
    assert original["current_total"] != 6
    assert updated["current_total"] == 6


def test_pledge_reopens_for_a_bodyguard_save_in_the_same_round() -> None:
    session = _shooting(shocked=False)
    assert begin(session).decision_type == "select_shooting_unit"
    shooter = _fire(session, GROUP, PRINCE, "000004088:sonic-blaster:standard")
    _use(session, turn="player-a", die="hit", model=shooter)
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    for _ in range(14):
        current = begin(session)
        if current.decision_type == "select_shooting_unit":
            assert current.actor_id == "player-b"
            break
        assert current.decision_type in {
            "select_catalog_post_shoot_hit_target_effect",
            "select_charging_unit",
            "use_stratagem",
            "select_movement_unit",
            "select_movement_action",
            "submit_stratagem_target_proposal",
        }
        native_choice(session)
    else:
        pytest.fail("Missing opponent Shooting phase")
    assert len(events(session, "dice_result_overridden")) == 1
    _fire(session, PRINCE, GROUP, "000004086:infernal-cannon:standard")
    for _ in range(16):
        current = begin(session)
        if current.decision_type == "select_damage_allocation_model":
            native_choice(session, option_id=shooter)
        elif current.decision_type == "use_stratagem":
            native_choice(session)
        else:
            break
    _use(session, turn="player-b", die="save", model=shooter)
    assert len(events(session, "dice_result_overridden")) == 2
    (save,) = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["step"] == "save" and payload_object(e["payload"])["allocated_model_id"] == shooter
    ]
    assert save["unmodified_roll"] == 6
    assert save["successful"] is True
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="ec-fortune")).run()
    assert replay.reproduced_exactly, replay.diagnostics


def test_battle_shock_blocks_the_pledge_for_a_living_bearers_unit() -> None:
    session = _shooting(shocked=True)
    pledge = begin(session)
    assert pledge.decision_type == "submit_faction_rule_battle_round_quantity"
    status = session.submit_parameterized_payload(
        request_id=pledge.request_id,
        result_id="pledge",
        payload={"submission_kind": pledge.decision_type, "quantity": 1},
    )
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for _ in range(12):
        current = begin(session)
        if current.decision_type == "select_shooting_unit":
            break
        assert current.decision_type in {
            "use_stratagem",
            "select_movement_unit",
            "select_movement_action",
            "submit_stratagem_target_proposal",
        }
        native_choice(session)
    else:
        pytest.fail("Missing Shooting after Battle-shock")
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_shocked_unit_ids == [GROUP]
    group = rules_unit_view_by_id(state=state, unit_instance_id=LORD)
    assert group.unit_instance_id == GROUP
    assert len(group.alive_models()) == 3
    assert any(m.model_instance_id.startswith(LORD + ":") for m in group.alive_models())
    (event,) = events(session, "battle_shock_test_resolved")
    assert payload_object(event["battle_shock_result"])["passed"] is False
    shooter = _fire(session, GROUP, PRINCE, "000004088:sonic-blaster:standard")
    assert shooter.startswith(GUARD + ":")
    assert begin(session).decision_type == "use_stratagem"
    hits = [
        payload_object(e["payload"])
        for e in events(session, "attack_sequence_step")
        if e["step"] == "hit"
    ]
    assert [h["unmodified_roll"] for h in hits] == [1, 4, 6]
    assert not events(session, "dice_result_overridden")
    assert not any(
        r.request.decision_type == "select_dice_result_override"
        for r in session.lifecycle.decision_controller.records
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="ec-fortune-shocked")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics


def test_declining_one_bodyguard_hit_preserves_the_pledge_for_the_next_hit() -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.lifecycle import GameLifecycle

    session = _shooting(shocked=False)
    assert begin(session).decision_type == "select_shooting_unit"
    shooter = _fire(session, GROUP, PRINCE, "000004088:sonic-blaster:standard")
    first = begin(session)
    assert first.decision_type == "select_dice_result_override"
    assert first.actor_id == "player-a"
    left = payload_object(first.payload)
    assert (left["roll_type"], left["model_id"], left["unit_id"]) == ("hit", shooter, GROUP)
    native_choice(session, option_id="decline")
    second = begin(session)
    assert second.decision_type == first.decision_type
    assert second.request_id != first.request_id
    right = payload_object(second.payload)
    assert right["roll_id"] != left["roll_id"]
    assert right["enhancement_override"] == left["enhancement_override"]
    (declined,) = events(session, "dice_result_override_declined")
    assert declined["request_id"] == first.request_id
    assert declined["roll_id"] == left["roll_id"]
    assert not events(session, "dice_result_overridden")

    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    assert begin(session) == second
    _use(session, turn="player-a", die="hit", model=shooter)
    (spent,) = events(session, "dice_result_overridden")
    assert spent["request_id"] == second.request_id
    assert spent["roll_id"] == right["roll_id"]
    assert begin(session).decision_type == "select_catalog_post_shoot_hit_target_effect"
    assert [
        record.result.selected_option_id
        for record in session.lifecycle.decision_controller.records
        if record.request.decision_type == first.decision_type
    ] == ["decline", "use"]

    original = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(original).to_payload() == original
    changed = deepcopy(original)
    (row,) = [
        e["payload"]
        for e in changed["decisions"]["event_log"]
        if e["event_type"] == "dice_result_override_declined"
    ]
    assert isinstance(row, dict)
    row["roll_id"] = right["roll_id"]
    with pytest.raises(GameLifecycleError, match="override event order drifted"):
        GameLifecycle.from_payload(changed)
    assert session.lifecycle.to_payload() == original
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="decline-then-pledge")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    final = session.to_persistence_payload()
    assert isinstance(final, dict)
    assert replay.final_event_log_hash == final["event_log_hash"]
