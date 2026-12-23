"""Viewer contract from a staged Tactical hand and an issued discard choice."""

from copy import deepcopy

import pytest

from tests.phase17n_secondary_mission_helpers import resolved_secondary_mission_selection_for_card
from tests.shared.category_migration.phase11e_mission_scoring_cleanup_mission_lifecycle import (
    _battle_lifecycle,
)
from warhammer40k_core.adapters.access_control import (
    AuthenticatedPrincipal,
    PrincipalRole,
    ViewerContext,
)
from warhammer40k_core.adapters.contracts import FiniteOptionSubmission
from warhammer40k_core.adapters.redaction import public_event_record_payload
from warhammer40k_core.engine.event_log import EventLog
from warhammer40k_core.engine.game_state import SecondaryMissionMode, TacticalSecondaryDraw
from warhammer40k_core.engine.mission_decisions import request_tactical_secondary_discard
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.scoring import SecondaryMissionCardState


@pytest.mark.parametrize("owner", ["player-a", "player-b"])
@pytest.mark.parametrize("count", [1, 2])
def test_discard_retains_public_cards_and_reward_without_private_unit(
    owner: str, count: int
) -> None:
    game = _battle_lifecycle(
        player_a_secondary=SecondaryMissionMode.TACTICAL,
        player_b_secondary=SecondaryMissionMode.TACTICAL,
    )
    state = game.state
    assert state is not None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.MOVEMENT)
    assert state.active_player_id == "player-a"
    assert state.tactical_secondary_draw_count == 2
    state.record_tactical_secondary_draw(
        TacticalSecondaryDraw(
            player_id=owner,
            battle_round=state.battle_round,
            request_id="initial-draw-request",
            result_id="initial-draw",
            draw_count=2,
        )
    )
    hand = ("beacon", "bring-it-down")
    for name in hand:
        card = SecondaryMissionCardState.active_tactical(
            player_id=owner,
            secondary_mission_id=name,
            battle_round=state.battle_round,
            source_result_id="initial-draw",
        )
        selection = resolved_secondary_mission_selection_for_card(state, card)
        state.record_secondary_mission_card_state(card.with_selection(selection))

    controller = game.decision_controller
    request = request_tactical_secondary_discard(
        state=state, decisions=controller, player_id=owner
    ).decision_request
    assert request is not None
    assert request.actor_id == owner
    ids = hand[:count]
    option_id = "discard:" + "+".join(ids)
    assert option_id in {option.option_id for option in request.options}
    start = len(controller.event_log.records)
    before = state.command_point_total(owner)
    game.submit_decision(
        FiniteOptionSubmission(
            request_id=request.request_id, selected_option_id=option_id, result_id="discard"
        ).to_result(request)
    )
    own_turn = owner == "player-a"
    assert state.command_point_total(owner) == before + int(own_turn)
    restored = EventLog.from_payload(controller.event_log.to_payload())
    assert restored.to_payload() == controller.event_log.to_payload()
    suffix = restored.records[start:]
    (event,) = (e for e in suffix if e.event_type == "tactical_secondary_missions_discarded")
    private = event.payload
    assert isinstance(private, dict)
    assert private["player_id"] == owner
    assert private["secondary_mission_ids"] == list(ids)
    assert private["command_point_reward_eligible"] is own_turn
    assert private["command_point_reward_reason"] == (
        "discarding_players_turn" if own_turn else "not_discarding_players_turn"
    )
    gains = [e for e in suffix if e.event_type == "command_points_gained"]
    assert len(gains) == int(own_turn)
    assert private["command_point_gain"] == (gains[0].payload if own_turn else None)
    public = deepcopy(private)
    rows = public["secondary_mission_card_states"]
    assert isinstance(rows, list)
    assert len(rows) == count
    for expected_id, row in zip(ids, rows, strict=True):
        assert isinstance(row, dict)
        assert row["secondary_mission_id"] == expected_id
        assert row["status"] == "discarded"
        selected = row["selection_payload"]
        assert isinstance(selected, dict)
        if expected_id == "beacon":
            assert isinstance(selected["beacon_unit_instance_id"], str)
        row["selection_payload"] = None
    spectator = AuthenticatedPrincipal("observer", PrincipalRole.DELAYED_SPECTATOR).bind_to_session(
        player_ids=("player-a", "player-b")
    )
    other = "player-b" if own_turn else "player-a"
    for viewer, expected in (
        (ViewerContext.for_player(owner), private),
        (ViewerContext.for_player(other), public),
        (spectator, public),
    ):
        for record in (*gains, event):
            visible = public_event_record_payload(
                event_id=record.event_id,
                event_type=record.event_type,
                payload=record.payload,
                viewer=viewer,
            )
            assert visible is not None
            assert visible["event_type"] == record.event_type
            assert visible["payload"] == (expected if record is event else record.payload)
    assert restored.to_payload() == controller.event_log.to_payload()


def test_new_orders_preserves_payment_discard_and_draw() -> None:
    game = _battle_lifecycle(player_a_secondary=SecondaryMissionMode.TACTICAL)
    state = game.state
    assert state is not None
    draw = game.advance_until_decision_or_terminal().decision_request
    assert draw is not None
    assert draw.decision_type == "draw_tactical_secondary_missions"
    request = game.submit_decision(
        FiniteOptionSubmission(
            request_id=draw.request_id, selected_option_id="draw", result_id="first-draw"
        ).to_result(draw)
    ).decision_request
    assert request is not None
    assert request.decision_type == "use_stratagem"
    assert request.actor_id == "player-a"
    target = next(
        card.secondary_mission_id
        for card in state.secondary_mission_card_states
        if card.player_id == "player-a" and card.status.value == "active"
    )
    (option,) = (o for o in request.options if o.option_id.endswith(f"target:{target}"))
    before = state.command_point_total("player-a")
    log = game.decision_controller.event_log
    start = len(log.records)
    game.submit_decision(
        FiniteOptionSubmission(
            request_id=request.request_id, selected_option_id=option.option_id, result_id="orders"
        ).to_result(request)
    )
    assert state.command_point_total("player-a") == before - 1
    (use,) = state.stratagem_use_records
    assert use.handler_id == "core:new-orders"
    expected = (
        "command_points_spent",
        "stratagem_used",
        "tactical_secondary_mission_discarded",
        "tactical_secondary_missions_drawn",
        "new_orders_resolved",
    )
    restored = EventLog.from_payload(log.to_payload())
    suffix = [e for e in restored.records[start:] if e.event_type in expected]
    assert tuple(e.event_type for e in suffix) == expected
    spend, used, discarded, drawn, resolved = (e.payload for e in suffix)
    assert isinstance(spend, dict)
    transaction = spend["transaction"]
    assert isinstance(transaction, dict)
    assert transaction["amount"] == -1
    assert transaction["transaction_id"] == use.command_point_transaction_id
    assert used == use.to_payload()
    assert isinstance(discarded, dict)
    assert isinstance(drawn, dict)
    assert isinstance(resolved, dict)
    assert resolved["stratagem_use"] == used
    assert resolved["discarded_secondary_mission_id"] == target
    assert discarded["source_stratagem_use_id"] == use.use_id
    assert drawn["source_stratagem_use_id"] == use.use_id
    cards = drawn["secondary_mission_card_states"]
    assert isinstance(cards, list)
    (new_card,) = cards
    assert isinstance(new_card, dict)
    assert new_card["selection_payload"] is None
    assert new_card["secondary_mission_id"] != target
    assert resolved["drawn_secondary_mission_ids"] == [new_card["secondary_mission_id"]]
    public = deepcopy(discarded)
    old = public["secondary_mission_card_state"]
    assert isinstance(old, dict)
    assert old["secondary_mission_id"] == target
    assert old["status"] == "discarded"
    old["selection_payload"] = None
    spectator = AuthenticatedPrincipal("observer", PrincipalRole.DELAYED_SPECTATOR).bind_to_session(
        player_ids=("player-a", "player-b")
    )
    for viewer, expected_discard in (
        (ViewerContext.for_player("player-a"), discarded),
        (ViewerContext.for_player("player-b"), public),
        (spectator, public),
    ):
        for event in suffix:
            visible = public_event_record_payload(
                event_id=event.event_id,
                event_type=event.event_type,
                payload=event.payload,
                viewer=viewer,
            )
            assert visible is not None
            assert visible["event_type"] == event.event_type
            assert visible["payload"] == (
                expected_discard if event.payload is discarded else event.payload
            )
    assert restored.to_payload() == log.to_payload()
