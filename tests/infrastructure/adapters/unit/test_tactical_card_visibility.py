"""Public card events must never expose owner-only secondary selections."""

import pytest

from warhammer40k_core.adapters.access_control import (
    AuthenticatedPrincipal,
    PrincipalRole,
    ViewerContext,
)
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.redaction import public_event_record_payload
from warhammer40k_core.engine.event_log import EventLog, JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.scoring import SecondaryMissionCardState
from warhammer40k_core.engine.secondary_mission_selection import SecondaryMissionSelection

_REPLACE = "tactical_secondary_mission_replaced"
_SINGLE = "tactical_secondary_mission_discarded"
_MULTI = "tactical_secondary_missions_discarded"


def _event(kind: str, *, selected: bool) -> dict[str, JsonValue]:
    beacon = SecondaryMissionCardState.active_tactical(
        player_id="player-a", secondary_mission_id="beacon", battle_round=1, source_result_id="draw"
    )
    other = SecondaryMissionCardState.active_tactical(
        player_id="player-a",
        secondary_mission_id="centre-ground",
        battle_round=1,
        source_result_id="draw",
    )
    if selected:
        beacon = beacon.with_selection(
            SecondaryMissionSelection(
                beacon_unit_instance_id="unit-private", when_drawn_resolved=True
            )
        )
    first = validate_json_value(beacon.discard(result_id="discard").to_payload())
    payload: dict[str, JsonValue] = {
        "game_id": "card-events",
        "player_id": "player-a",
        "battle_round": 1,
    }
    if kind == _REPLACE:
        payload["discarded_secondary_mission_card_state"] = first
        payload["drawn_secondary_mission_card_states"] = [validate_json_value(other.to_payload())]
    elif kind == _MULTI:
        payload["secondary_mission_card_states"] = [
            validate_json_value(other.discard(result_id="discard").to_payload()),
            first,
        ]
    else:
        assert kind == _SINGLE
        payload["secondary_mission_card_state"] = first
    return payload


def _project(kind: str, payload: dict[str, JsonValue], viewer: ViewerContext) -> JsonValue:
    record = EventLog().append(kind, payload)
    public = public_event_record_payload(
        event_id=record.event_id,
        event_type=record.event_type,
        payload=record.payload,
        viewer=viewer,
    )
    assert public is not None
    assert public["event_type"] == kind
    return public["payload"]


@pytest.mark.parametrize("kind", [_REPLACE, _SINGLE, _MULTI])
def test_public_tactical_card_event_retains_cards_without_private_selection(kind: str) -> None:
    private = _event(kind, selected=True)
    public = _event(kind, selected=False)
    assert private != public
    spectator = AuthenticatedPrincipal("observer", PrincipalRole.DELAYED_SPECTATOR).bind_to_session(
        player_ids=("player-a", "player-b")
    )
    admin = AuthenticatedPrincipal("admin", PrincipalRole.ADMINISTRATOR).bind_to_session(
        player_ids=("player-a", "player-b")
    )
    assert _project(kind, private, ViewerContext.for_player("player-b")) == public
    assert _project(kind, private, spectator) == public
    assert _project(kind, private, ViewerContext.for_player("player-a")) == private
    assert _project(kind, private, admin) == private
    for player, expected in (("player-a", private), ("player-b", public)):
        coach = AuthenticatedPrincipal(
            f"coach-{player}", PrincipalRole.COACH, player_id=player
        ).bind_to_session(player_ids=("player-a", "player-b"))
        assert not coach.policy.may_submit_decision
        assert not coach.policy.may_mutate_lifecycle
        assert _project(kind, private, coach) == expected
    assert private == _event(kind, selected=True)


def test_tactical_card_event_rejects_drift_and_malformed_list() -> None:
    wrong = _event(_REPLACE, selected=True)
    wrong["player_id"] = "player-b"
    with pytest.raises(GameLifecycleError, match="card player drifted"):
        _project(_REPLACE, wrong, ViewerContext.for_player("player-b"))
    malformed = _event(_MULTI, selected=True)
    malformed["secondary_mission_card_states"] = None
    with pytest.raises(GameLifecycleError, match="card states"):
        _project(_MULTI, malformed, ViewerContext.for_player("player-b"))
    wrong_draw = _event(_REPLACE, selected=True)
    foreign = SecondaryMissionCardState.active_tactical(
        player_id="player-b",
        secondary_mission_id="centre-ground",
        battle_round=1,
        source_result_id="draw",
    )
    wrong_draw["drawn_secondary_mission_card_states"] = [validate_json_value(foreign.to_payload())]
    with pytest.raises(GameLifecycleError, match="card player drifted"):
        _project(_REPLACE, wrong_draw, ViewerContext.for_player("player-b"))


def test_hidden_card_transition_is_suppressed_before_nested_projection() -> None:
    payload = _event(_REPLACE, selected=True)
    payload["hidden"] = True
    entry = EventLog().append(_REPLACE, payload)
    assert (
        public_event_record_payload(
            event_id=entry.event_id,
            event_type=entry.event_type,
            payload=entry.payload,
            viewer=ViewerContext.for_player("player-b"),
        )
        is None
    )
    assert _project(_REPLACE, payload, ViewerContext.for_player("player-a")) == payload


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (_REPLACE, "discarded_secondary_mission_card_state"),
        (_REPLACE, "drawn_secondary_mission_card_states"),
        (_SINGLE, "secondary_mission_card_state"),
        (_MULTI, "secondary_mission_card_states"),
    ],
)
def test_restored_tactical_event_rejects_card_shape_drift(kind: str, field: str) -> None:
    viewer = ViewerContext.for_player("player-b")
    payload = _event(kind, selected=False)
    nested = payload[field]
    card = nested[-1] if isinstance(nested, list) else nested
    assert isinstance(card, dict)
    del card["selection_payload"]
    assert _project(kind, payload, viewer) == payload

    def persisted_delta() -> None:
        log = EventLog()
        log.append(kind, payload)
        restored = EventLog.from_payload(log.to_payload())
        assert restored.to_payload() == log.to_payload()
        EventStreamCursor().events_since_for_context(restored, viewer=viewer)

    card["unreviewed_selection"] = {"beacon_unit_instance_id": "unit-private"}
    with pytest.raises(GameLifecycleError, match="Tactical card state fields"):
        persisted_delta()
    del card["unreviewed_selection"]
    del card["battle_round"]
    with pytest.raises(GameLifecycleError, match="Tactical card state fields"):
        persisted_delta()
