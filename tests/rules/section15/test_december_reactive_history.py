"""Movement reactions depend on the actual Fall Back mover or phase opening."""

import pytest

from tests.fire_overwatch_helpers import decline_overwatch
from tests.support.faction_batch01 import events
from tests.support.reactive_enemy import move_enemy
from tests.support.reactive_movement import accept_move, game_for
from tests.support.section04_fixtures import choose
from tests.support.section12_fixtures import begin
from tests.support.selected_target_defence import A, B, Defence, defence_session
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.engine.battle_shock_state import apply_direct_battle_shock_state
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.movement_phase_engagement_history import (
    ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY,
    MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY,
    movement_end_engagement_context,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import (
    ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY,
    FALL_BACK_UNIT_CONTEXT_KEY,
)
from warhammer40k_core.engine.stratagems_requests import stratagem_window_context_from_request
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    ReactiveMove,
    profiles,
)

HISTORY = tuple(p for p in profiles() if p.trigger in {"fall_back", "phase_end"})
FALL_BACK = tuple(p for p in HISTORY if p.trigger == "fall_back")
(PHASE_END,) = (p for p in HISTORY if p.trigger == "phase_end")
RETREAT = "fall_back:ordered_retreat"
SECOND = "army-beta:second"
TARGET = "army-alpha:target"


def _component(
    p: ReactiveMove,
    *,
    engaged: bool = True,
    second: str | None = None,
    keyword: str | None = None,
    cp: int = 1,
) -> LocalGameSession:
    # Exercise the real paid window on component geometry, separate from stock admission.
    faction_keyword = {
        "blood-angels": "ADEPTUS ASTARTES",
        "grey-knights": "GREY KNIGHTS",
        "orks": "ORKS",
    }[p.owner]
    # Only Interceptor Squad prints its own selector. The other four come from
    # the catalog's name keyword, just as on the December datasheets.
    target = (p.required or p.any_of)[0] if keyword is None else keyword
    name, keywords = {
        "BOYZ": ("Boyz", ("BATTLELINE", "EXPLOSIVES", "INFANTRY", "MOB")),
        "KOMMANDOS": ("Kommandos", ("EXPLOSIVES", "INFANTRY", "SMOKE")),
        "STORMBOYZ": ("Stormboyz", ("EXPLOSIVES", "FLY", "INFANTRY", "JUMP PACK")),
        "SANGUINARY GUARD": (
            "Sanguinary Guard",
            ("EXPLOSIVES", "FLY", "IMPERIUM", "INFANTRY", "JUMP PACK", "TACTICUS"),
        ),
        "INTERCEPTOR SQUAD": (
            "Interceptor Squad",
            ("FLY", "GRENADES", "IMPERIUM", "INFANTRY", "INTERCEPTOR SQUAD", "PSYKER"),
        ),
        "SCOUT": ("Scout", ("INFANTRY",)),
    }[target]
    spec = Defence(
        p.detachment,
        p.owner,
        faction_keyword,
        p.parent,
        p.detachment,
        p.card.stratagem_id,
        None,
        (),
        p.rule().ir_hash(),
    )
    origins = {
        "target": Pose.at(10, 10),
        "enemy": Pose.at(12 if engaged else 15, 10),
        "idle": Pose.at(19, 21),
    }
    if second is not None:
        origins["second"] = {"target": Pose.at(8, 10), "idle": Pose.at(21, 21)}[second]
    return defence_session(
        spec,
        BattlePhase.MOVEMENT,
        profile=p,
        movement_origins=origins,
        initial_cp=cp,
        second_attacker=second is not None,
        alternate_name=name,
        alternate=DatasheetKeywordSet(keywords=keywords, faction_keywords=(faction_keyword,)),
    )


def _after_overwatch(game: LocalGameSession) -> DecisionRequest:
    request = begin(game)
    if request.decision_type == "submit_stratagem_target_proposal":
        decline_overwatch(game, request)
        request = begin(game)
    return request


def _no_offer(game: LocalGameSession) -> None:
    request = _after_overwatch(game)
    state = game.lifecycle.state
    assert state is not None
    assert (state.active_player_id, state.current_battle_phase) != (B, BattlePhase.MOVEMENT), (
        request.decision_type
    )
    assert not events(game, "command_points_spent")
    assert not events(game, "generic_stratagem_triggered_normal_move_requested")


@pytest.mark.parametrize("p", HISTORY, ids=[p.detachment for p in HISTORY])
@pytest.mark.parametrize("stock", [False, True], ids=["component", "stock"])
def test_engagement_history(p: ReactiveMove, stock: bool) -> None:
    game = game_for(p.detachment, 0.25) if stock else _component(p)
    selection = begin(game)
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    assert begin(game) == selection
    move_enemy(game, 2, action=RETREAT)
    request = _after_overwatch(game)
    assert request.decision_type == "use_stratagem"
    assert request.actor_id == A
    context = stratagem_window_context_from_request(request)
    assert isinstance(context.trigger_payload, dict)
    records = game.lifecycle.decision_controller.event_log.records
    if p.trigger == "phase_end":
        assert context.trigger_kind is TimingTriggerKind.END_PHASE
        assert context.trigger_payload[ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY] == [TARGET]
        opening, ending = (e for e in records if e.event_type == "timing_window_opened")
        assert (
            context.trigger_payload[MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY] == opening.event_id
        )
        assert context.trigger_payload[p.event_key] == ending.event_id
    else:
        assert context.trigger_kind is TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
        assert context.trigger_payload[ENGAGED_ENEMY_UNIT_IDS_CONTEXT_KEY] == [TARGET]
        assert context.trigger_payload[FALL_BACK_UNIT_CONTEXT_KEY] == "army-beta:enemy"
        (completed,) = (e for e in records if e.event_type == "movement_activation_completed")
        assert context.trigger_payload[p.event_key] == completed.event_id
    declined = game.fork()
    choose(declined, request, "decline_stratagem_window")
    _no_offer(declined)
    accept_move(game, p)


@pytest.mark.parametrize("p", HISTORY, ids=[p.detachment for p in HISTORY])
@pytest.mark.parametrize("stock", [False, True], ids=["component", "stock"])
def test_still_engaged_with_second_enemy(p: ReactiveMove, stock: bool) -> None:
    game = (
        game_for(p.detachment, 0.25, second_enemy=True) if stock else _component(p, second="target")
    )
    request = move_enemy(game, 2, action=RETREAT)
    assert request.decision_type == "select_movement_unit"
    choose(game, request, "army-beta:enemy2" if stock else SECOND)
    choose(game, begin(game), "remain_stationary")
    _no_offer(game)


@pytest.mark.parametrize("p", FALL_BACK, ids=[p.detachment for p in FALL_BACK])
@pytest.mark.parametrize("stock", [False, True], ids=["component", "stock"])
def test_different_enemy_retreat_does_not_repeat_declined_offer(
    p: ReactiveMove, stock: bool
) -> None:
    game = (
        game_for(p.detachment, 0.25, second_enemy=True, enemy2_at_warlord=True)
        if stock
        else _component(p, second="idle")
    )
    first = move_enemy(game, 2, action=RETREAT)
    assert first.decision_type == "use_stratagem"
    choose(game, first, "decline_stratagem_window")
    move_enemy(
        game, -2 if stock else 2, action=RETREAT, unit_id="army-beta:enemy2" if stock else SECOND
    )
    _no_offer(game)


@pytest.mark.parametrize("stock", [False, True], ids=["component", "stock"])
def test_no_phase_end_reaction_without_initial_engagement(stock: bool) -> None:
    game = game_for(PHASE_END.detachment, 2) if stock else _component(PHASE_END, engaged=False)
    move_enemy(game, 1)
    _no_offer(game)


def test_earlier_retreat_only_qualifies_at_phase_end() -> None:
    game = _component(PHASE_END, second="idle")
    request = move_enemy(game, 2, action=RETREAT)
    assert request.decision_type == "select_movement_unit"
    state = game.lifecycle.state
    assert state is not None
    with pytest.raises(GameLifecycleError, match="phase-end boundary"):
        movement_end_engagement_context(
            state=state, decisions=game.lifecycle.decision_controller, player_id=A
        )
    choose(game, request, SECOND)
    choose(game, begin(game), "remain_stationary")
    offer = _after_overwatch(game)
    assert [o.option_id for o in offer.options if PHASE_END.card.stratagem_id in o.option_id] == [
        f"use-stratagem:{PHASE_END.card.stratagem_id}:target:{TARGET}"
    ]


@pytest.mark.parametrize("p", HISTORY, ids=[p.detachment for p in HISTORY])
@pytest.mark.parametrize("case", ["wrong-keyword", "unfunded", "shocked"])
def test_history_alone_does_not_authorise_stratagem(p: ReactiveMove, case: str) -> None:
    game = _component(
        p, keyword="SCOUT" if case == "wrong-keyword" else None, cp=0 if case == "unfunded" else 1
    )
    if case == "shocked":
        state = game.lifecycle.state
        assert state is not None
        apply_direct_battle_shock_state(
            state=state,
            player_id=A,
            unit_instance_id=TARGET,
            source_result_id="fixture:prior-shock",
            battle_round=state.battle_round,
        )
    move_enemy(game, 2, action=RETREAT)
    _no_offer(game)


@pytest.mark.parametrize("keyword", ["KOMMANDOS", "STORMBOYZ"])
def test_phase_end_alternative_keywords(keyword: str) -> None:
    game = _component(PHASE_END, keyword=keyword)
    move_enemy(game, 2, action=RETREAT)
    offer = _after_overwatch(game)
    assert [o.option_id for o in offer.options if PHASE_END.card.stratagem_id in o.option_id] == [
        f"use-stratagem:{PHASE_END.card.stratagem_id}:target:{TARGET}"
    ]


def test_phase_opening_evidence_cannot_be_replaced() -> None:
    game = _component(PHASE_END)
    move_enemy(game, 2, action=RETREAT)
    assert _after_overwatch(game).decision_type == "use_stratagem"
    state = game.lifecycle.state
    assert state is not None
    controller = game.lifecycle.decision_controller.to_payload()
    opening = next(
        event for event in controller["event_log"] if event["event_type"] == "timing_window_opened"
    )
    payload = opening["payload"]
    assert isinstance(payload, dict)
    opening["payload"] = {**payload, "resolution_order": ["other"]}
    with pytest.raises(GameLifecycleError, match="phase opening drifted"):
        movement_end_engagement_context(
            state=state, decisions=DecisionController.from_payload(controller), player_id=A
        )
    opening["event_type"] = "other"
    with pytest.raises(GameLifecycleError, match="requires its phase opening"):
        movement_end_engagement_context(
            state=state, decisions=DecisionController.from_payload(controller), player_id=A
        )
