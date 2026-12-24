"""Darkflight Pursuit responds to targeting at enemy Shooting completion, including misses."""

import pytest

from tests.support.reactive_movement import MOVE, TARGET, accept_move
from tests.support.section04_fixtures import (
    body,
    choose,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tests.support.section09_fixtures import events
from tests.support.section10_fixtures import submit
from tests.support.section12_fixtures import begin
from tests.support.selected_target_defence import A, B, Defence, defence_session
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.engine.battle_shock_state import apply_direct_battle_shock_state
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import current_rules_unit_is_physically_engaged
from warhammer40k_core.engine.stratagems_model import TARGETED_UNIT_CONTEXT_KEY
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    profiles,
)

PROFILE = next(p for p in profiles() if p.detachment == "darkflight-pursuit")
SHOOTER = "army-beta:enemy"
OPTION = f"use-stratagem:{PROFILE.card.stratagem_id}:target:{TARGET}"


def _component(case: str) -> LocalGameSession:
    # The idle friendly unit keeps both keywords even when the targeted unit lacks one.
    spec = Defence(
        "darkflight21",  # Both shot rolls miss.
        PROFILE.owner,
        "ADEPTUS ASTARTES",
        PROFILE.parent,
        PROFILE.detachment,
        PROFILE.card.stratagem_id,
        None,
        (),
        PROFILE.rule().ir_hash(),
        other_keywords=("RAVENWING", "FLY", "VEHICLE"),
    )
    game = defence_session(
        spec,
        BattlePhase.SHOOTING,
        profile=PROFILE,
        second_attacker=True,
        second_origin=Pose.at(19, 12) if case == "engaged" else None,
        initial_cp=0 if case == "unfunded" else 1,
        alternate=DatasheetKeywordSet(
            keywords=tuple(k for k in spec.other_keywords if k != case),
            faction_keywords=(spec.faction_keyword,),
        ),
    )
    state = game.lifecycle.state
    assert state is not None
    assert current_rules_unit_is_physically_engaged(state=state, unit_instance_id=TARGET) == (
        case == "engaged"
    )
    if case == "shocked":
        apply_direct_battle_shock_state(
            state=state,
            player_id=A,
            unit_instance_id=TARGET,
            source_result_id="fixture:prior-shock",
            battle_round=state.battle_round,
        )
    return game


def _shoot(game: LocalGameSession, *, restore: bool = True) -> LocalGameSession:
    if begin(game).decision_type == "start_mission_action":
        choose(game, begin(game), "continue_to_shooting")
    declaration = shooting_request(game, SHOOTER)
    saved = (
        LocalGameSession.from_persistence_payload(game.to_persistence_payload())
        if restore
        else game
    )
    assert begin(saved) == declaration
    status = submit(saved, [weapon_rows(declaration)[0]], [TARGET], "normal")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    finish_attacks(saved)
    assert len(events(saved, "attack_sequence_completed")) == 1
    return saved


def _pay_and_move(game: LocalGameSession) -> None:
    offer = begin(game)
    assert offer.actor_id == A
    assert [o.option_id for o in offer.options if PROFILE.card.stratagem_id in o.option_id] == [
        OPTION
    ]
    context = body(offer)["stratagem_context"]
    assert isinstance(context, dict)
    trigger = context["trigger_payload"]
    assert isinstance(trigger, dict)
    assert trigger[TARGETED_UNIT_CONTEXT_KEY] == [TARGET]
    assert trigger["hit_target_unit_instance_ids"] == []
    (completed,) = (
        e
        for e in game.lifecycle.decision_controller.event_log.records
        if e.event_type == "attack_sequence_completed"
    )
    assert trigger["attack_sequence_completed_event_id"] == completed.event_id
    assert not events(game, MOVE)

    declined = game.fork()
    choose(declined, offer, "decline_stratagem_window")
    assert not events(declined, "command_points_spent")
    assert not events(declined, MOVE)
    restored = accept_move(game, PROFILE)
    (selected,) = events(restored, "triggered_movement_unit_selected")
    timing = selected["trigger_timing"]
    assert isinstance(timing, dict)
    assert timing["source_event_id"] == completed.event_id
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total(A) == 0
    assert state.active_player_id == B
    assert len(events(restored, MOVE)) == 1


def test_original_target_alone_can_move_after_a_miss() -> None:
    game = _shoot(_component("eligible"))
    _pay_and_move(game)


@pytest.mark.parametrize("case", ["RAVENWING", "FLY", "unfunded", "shocked", "engaged"])
def test_ineligible_target_does_not_redirect_to_eligible_bystander(case: str) -> None:
    game = _shoot(_component(case), restore=False)
    assert begin(game).decision_type == (
        "select_charging_unit" if case == "engaged" else "select_shooting_unit"
    )
    assert not events(game, "command_points_spent")
    assert not events(game, MOVE)
