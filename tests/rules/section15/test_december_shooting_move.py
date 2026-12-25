"""Darkflight Pursuit responds to targeting at enemy Shooting completion, including misses."""

import pytest

from tests.support.reactive_movement import MOVE, TARGET, accept_move
from tests.support.section04_fixtures import (
    body,
    choose,
    finish_attacks,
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


def _shoot(
    game: LocalGameSession, *, restore: bool = True, shooting_type: str = "normal"
) -> LocalGameSession:
    if begin(game).decision_type == "start_mission_action":
        choose(game, begin(game), "continue_to_shooting")
    choose(game, begin(game), SHOOTER)
    choose(game, begin(game), shooting_type)
    declaration = begin(game)
    saved = (
        LocalGameSession.from_persistence_payload(game.to_persistence_payload())
        if restore
        else game
    )
    assert begin(saved) == declaration
    status = submit(saved, [weapon_rows(declaration)[0]], [TARGET], shooting_type)
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
    finish_attacks(saved)
    assert len(events(saved, "attack_sequence_completed")) == 1
    return saved


def _pay_and_move(game: LocalGameSession, *, hit: bool) -> None:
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
    assert trigger["hit_target_unit_instance_ids"] == ([TARGET] if hit else [])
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
    _pay_and_move(game, hit=False)


@pytest.mark.parametrize("case", ["RAVENWING", "FLY", "unfunded", "shocked", "engaged"])
def test_ineligible_target_does_not_redirect_to_eligible_bystander(case: str) -> None:
    game = _shoot(_component(case), restore=False)
    assert begin(game).decision_type == (
        "select_charging_unit" if case == "engaged" else "select_shooting_unit"
    )
    assert not events(game, "command_points_spent")
    assert not events(game, MOVE)


def test_corvex_occupied_frame() -> None:
    import math

    from tests.support.reactive_stock import stock_control
    from warhammer40k_core.geometry.base import CircularBase
    from warhammer40k_core.geometry.model_geometry import ModelGeometry
    from warhammer40k_core.geometry.physical_model import models_overlap_physically, physical_top
    from warhammer40k_core.geometry.volume import Model, ModelVolume

    catalog, records, _ = stock_control()
    (profile,) = catalog.datasheet_by_id("sammael").model_profiles
    (record,) = (r for r in records if r.model_profile_id == profile.model_profile_id)
    geom = ModelGeometry.from_catalog_record(record)
    assert math.isclose(geom.primary_part().radius_x_inches * 25.4, 30)
    assert len(geom.body_parts) == 3
    body = Model(
        "corvex",
        Pose.at(0, 0),
        geom.base_shape(),
        ModelVolume(geom.height_inches),
        geom.body_parts,
        measures_every_part=True,
    )
    assert math.isclose(physical_top(body) * 25.4, 76)

    def marker(x: float, y: float, z: float) -> Model:
        return Model(
            "probe",
            Pose.at(x / 25.4, y / 25.4, z / 25.4),
            CircularBase(0.25 / 25.4),
            ModelVolume(0.25 / 25.4),
        )

    # Forward is local +X. Neither a base-only cylinder nor a bounding box suffices.
    for x, y in ((66, 11), (32, 19), (-42, 32)):
        assert models_overlap_physically(body, marker(x, y, 29))
    for x, y in ((68, 0), (66, 13), (32, 21), (-44, 0), (-42, 33)):
        assert not models_overlap_physically(body, marker(x, y, 29))
    assert not models_overlap_physically(body, marker(60, 0, 27))
    assert body.base_distance_to(marker(60, 0, 29)) > 0
    assert body.range_to(marker(60, 0, 29)) == 0


def test_stock_response() -> None:
    from tests.support.reactive_movement import game_for

    game = game_for(PROFILE.detachment, 6, phase=BattlePhase.SHOOTING)
    _pay_and_move(_shoot(game), hit=True)


@pytest.mark.parametrize("case", ["unfunded", "shocked", "engaged"])
def test_stock_restrictions(case: str) -> None:
    from tests.support.reactive_movement import game_for

    game = game_for(
        PROFILE.detachment,
        2 if case == "engaged" else 6,
        phase=BattlePhase.SHOOTING,
        cp=0 if case == "unfunded" else 1,
        shocked=case == "shocked",
    )
    state = game.lifecycle.state
    assert state is not None
    assert current_rules_unit_is_physically_engaged(state=state, unit_instance_id=TARGET) == (
        case == "engaged"
    )
    game = _shoot(
        game,
        restore=case != "shocked",
        shooting_type="close_quarters" if case == "engaged" else "normal",
    )
    assert all(PROFILE.card.stratagem_id not in o.option_id for o in begin(game).options)
    assert not events(game, "command_points_spent")
    assert not events(game, MOVE)
