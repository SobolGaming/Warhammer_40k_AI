"""Compare public command replacement records across two viewer identity domains."""

import re
from pathlib import Path
from typing import cast

from tests.shared.category_migration.phase18g_18h_session_security import (
    DEV_PLAYER_A_TOKEN,
    AdapterGameServer,
    JsonValue,
    _events,
    _integer,
    _list,
    _object,
    _string,
)

from warhammer40k_core.adapters.access_control import bearer_authorization
from warhammer40k_core.adapters.server_sync import (
    session_event_delta_payload,
    session_projection_payload,
)
from warhammer40k_core.adapters.session_persistence import SQLiteSessionPersistenceStore
from warhammer40k_core.engine.secondary_mission_selection import SecondaryMissionSelection


def recovered_snapshot(
    server: AdapterGameServer, session_id: str, token: str, cursor: str
) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
    """Read the restored revision with the server's viewer and paging rules.

    Persistent GET requests also commit last activity and the entire journal.
    Use the native projection and delta producers on the isolated recovered copy.
    """
    record = server._protocol_session(session_id)  # pyright: ignore[reportPrivateUsage]
    registry = server.principal_registry
    viewer = registry.authenticate(bearer_authorization(token)).bind_to_session(
        player_ids=record.player_ids, authorization_epoch=registry.authorization_epoch
    )
    assert viewer.policy.may_view_live
    projection = session_projection_payload(
        record=record,
        viewer=viewer,
        cursor_codec=server.cursor_codec,
        retention_limit=server.event_retention_limit,
    )
    delta = session_event_delta_payload(
        record=record,
        viewer=viewer,
        cursor_codec=server.cursor_codec,
        retention_limit=server.event_retention_limit,
        supplied_cursor=cursor,
        page_limit=500,
    )
    return cast(dict[str, JsonValue], projection), cast(dict[str, JsonValue], delta)


def replacement_result(events: list[dict[str, JsonValue]], discarded_id: str) -> str:
    (record,) = (
        payload
        for event in events
        if event["event_type"] == "decision_recorded"
        and _object(payload := _object(event, "payload"), "request")["decision_type"]
        == "replace_tactical_secondary_mission"
    )
    request = _object(record, "request")
    result = _object(record, "result")
    assert _string(request, "request_id") == _string(result, "request_id")
    assert result["decision_type"] == request["decision_type"]
    assert request["actor_id"] == result["actor_id"] == "player-a"
    selected = _string(result, "selected_option_id")
    assert selected == "replace:" + discarded_id
    assert selected in [_string(_object(o), "option_id") for o in _list(request, "options")]
    return _string(result, "result_id")


def assert_public_replacement(
    before: list[dict[str, JsonValue]],
    delayed: list[dict[str, JsonValue]],
    live: list[dict[str, JsonValue]],
    caught_up: list[dict[str, JsonValue]],
    events: list[dict[str, JsonValue]],
    revealed: list[dict[str, JsonValue]],
    payload: dict[str, JsonValue],
) -> None:
    # Only the original draw and the subsequent replacement issue card result IDs.
    assert len(before) == len(delayed) == 2
    assert {_string(card, "secondary_mission_id") for card in before} == {"beacon", "centre-ground"}
    for card in before:
        assert card["player_id"] == "player-a"
        assert card["hidden"] is False
        assert card["status"] == "active"
        assert card["discarded_result_id"] is None
    discarded_id = _string(payload, "discarded_secondary_mission_id")
    original = _string(before[0], "source_result_id")
    spectator = _string(delayed[0], "source_result_id")
    replacement = replacement_result(events, discarded_id)
    published = replacement_result(revealed, discarded_id)
    aliases = {original: spectator, replacement: published}
    ids = {original, spectator, replacement, published}
    assert len(ids) == 4
    assert all(re.fullmatch(r"view-result-[0-9a-f]{64}", value) for value in ids)

    def translate(card: dict[str, JsonValue]) -> dict[str, JsonValue]:
        row = card.copy()
        for field in ("source_result_id", "discarded_result_id"):
            if row[field] is not None:
                row[field] = aliases[_string(row, field)]
        return row

    assert all(card["source_result_id"] == original for card in before)
    assert delayed == [translate(card) for card in before]
    assert caught_up == [translate(card) for card in live]
    expected = payload.copy()
    discard_key = "discarded_secondary_mission_card_state"
    drawn_key = "drawn_secondary_mission_card_states"
    discarded = _object(payload, discard_key)
    (drawn,) = _list(payload, drawn_key)
    assert discarded["source_result_id"] == original
    assert discarded["discarded_result_id"] == replacement
    assert _object(drawn)["source_result_id"] == replacement
    assert len(live) == 3
    (old,) = (row for row in live if row["secondary_mission_id"] == discarded_id)
    drawn_id = _string(_object(drawn), "secondary_mission_id")
    (new,) = (row for row in live if row["secondary_mission_id"] == drawn_id)
    assert old["discarded_result_id"] == new["source_result_id"] == replacement
    assert old["source_result_id"] == original
    assert discarded_id == "beacon"
    assert discarded["selection_payload"] is None
    assert _object(drawn)["selection_payload"] is None
    assert old == {**discarded, "hidden": False}
    assert new == {**_object(drawn), "hidden": False}
    expected[discard_key] = translate(discarded)
    expected[drawn_key] = [translate(_object(drawn))]
    (observed,) = (
        event for event in revealed if event["event_type"] == "tactical_secondary_mission_replaced"
    )
    assert _object(observed, "payload") == expected


def assert_spectator_pages(
    server: AdapterGameServer,
    session_id: str,
    spectator: str,
    delayed: dict[str, JsonValue],
    later: dict[str, JsonValue],
    delta: dict[str, JsonValue],
    revealed: list[dict[str, JsonValue]],
    tmp_path: Path,
) -> None:
    def page(cursor: str, limit: int = 500) -> dict[str, JsonValue]:
        data = _events(server, session_id=session_id, token=spectator, cursor=cursor, limit=limit)
        assert data["resync_required"] is False
        assert data["supplied_cursor"] == cursor
        assert "event_count" not in data
        return data

    # A spectator can resume between the command's public spend and card event.
    # The projection advances only when the complete command boundary is crossed.
    (spend_index,) = (
        i for i, row in enumerate(revealed) if row["event_type"] == "command_points_spent"
    )
    (replace_index,) = (
        i
        for i, row in enumerate(revealed)
        if row["event_type"] == "tactical_secondary_mission_replaced"
    )
    cut = min(spend_index, replace_index) + 1
    assert 0 < cut < len(revealed) <= 500
    start_cursor = _string(delayed, "event_cursor")
    partial = page(start_cursor, cut)
    assert _list(partial, "events") == revealed[:cut]
    assert partial["has_more"] is True
    assert partial["to_revision"] == delayed["session_revision"]
    assert partial["projection_state_hash"] == delayed["projection_state_hash"]
    resume_cursor = _string(partial, "next_cursor")
    assert resume_cursor not in {start_cursor, _string(later, "event_cursor")}
    # Freeze the server after the partial response. Only the client retains the cursor.
    saved = server.persistence_payload()
    path = tmp_path / "partial-command-page.sqlite"
    SQLiteSessionPersistenceStore(path).initialize(saved)
    remainder = page(resume_cursor)
    assert _list(remainder, "events") == revealed[cut:]
    assert remainder["has_more"] is False
    assert remainder["to_revision"] == later["session_revision"]
    assert remainder["projection_state_hash"] == later["projection_state_hash"]
    assert remainder["next_cursor"] == later["event_cursor"] == delta["next_cursor"]
    assert later["projection_state_hash"] != delayed["projection_state_hash"]
    drained = page(_string(remainder, "next_cursor"))
    assert drained["events"] == []
    assert drained["has_more"] is False
    assert drained["projection_state_hash"] == later["projection_state_hash"]
    assert drained["next_cursor"] == later["event_cursor"]

    restored = AdapterGameServer(persistence_store=SQLiteSessionPersistenceStore(path))
    assert restored.persistence_payload() == saved

    # Neither a spectator's partial page nor a live player's cursor transfers
    # across roles on reopen. Resync must point to the recipient's own boundary.
    player, wrong_player = recovered_snapshot(
        restored, session_id, DEV_PLAYER_A_TOKEN, resume_cursor
    )
    live_cursor = _string(player, "event_cursor")
    delayed_view, wrong_spectator = recovered_snapshot(restored, session_id, spectator, live_cursor)
    assert delayed_view == later
    assert player["projection_state_hash"] != later["projection_state_hash"]
    for wrong, recipient, supplied in (
        (wrong_player, player, resume_cursor),
        (wrong_spectator, later, live_cursor),
    ):
        assert wrong["resync_required"] is True
        assert wrong["resync_reason"] == "wrong_viewer"
        assert wrong["supplied_cursor"] == supplied
        assert wrong["visibility_role"] == recipient["visibility_role"]
        assert wrong["events"] == []
        assert wrong["command_id"] is None
        assert wrong["has_more"] is False
        assert "event_count" not in wrong
        assert wrong["from_revision"] == wrong["to_revision"] == recipient["session_revision"]
        assert wrong["projection_state_hash"] == recipient["projection_state_hash"]
        assert wrong["next_cursor"] == recipient["event_cursor"]

    resumed = _events(
        restored, session_id=session_id, token=spectator, cursor=resume_cursor, limit=500
    )
    assert resumed == remainder
    assert _list(partial, "events") + _list(resumed, "events") == revealed
    final, empty = recovered_snapshot(
        restored, session_id, spectator, _string(resumed, "next_cursor")
    )
    assert final == later
    assert empty == drained

    # A delayed viewer counts visible events, not internal command revisions.
    record = restored._protocol_session(session_id)  # pyright: ignore[reportPrivateUsage]
    registry = restored.principal_registry
    viewer = registry.authenticate(bearer_authorization(spectator)).bind_to_session(
        player_ids=record.player_ids, authorization_epoch=registry.authorization_epoch
    )
    snapshot = record.snapshot_for_viewer(viewer)
    assert snapshot.session_revision == record.session_revision - 1
    assert snapshot.visible_event_count(viewer) == _integer(final, "session_revision")
    assert _integer(final, "session_revision") - _integer(delayed, "session_revision") == len(
        revealed
    )
    assert all(
        _object(_object(row, "payload"), "request")["decision_type"] != "select_movement_unit"
        for row in revealed
        if row["event_type"] == "decision_recorded"
    )


def assert_owner_replacement(
    restored: AdapterGameServer,
    session_id: str,
    saved: dict[str, JsonValue],
    beacon_unit: str,
    spend: dict[str, JsonValue],
) -> None:
    """Resume the owner's event range from the same persisted replacement."""
    (session,) = _list(saved, "sessions")
    journal = _list(_object(session), "command_journal")
    command = _object(journal[-1])
    assert command["command_id"] == "public-replace-accept"
    assert _object(command, "authorization_context")["player_id"] == "player-a"
    response = _object(command, "response_payload")
    cursor = _string(_object(response, "event_range"), "from_cursor")
    page, delta = recovered_snapshot(restored, session_id, DEV_PLAYER_A_TOKEN, cursor)
    assert delta["resync_required"] is False
    assert delta["has_more"] is False
    checkpoint = _object(response, "checkpoint")
    assert delta["next_cursor"] == page["event_cursor"] == checkpoint["event_cursor"]
    assert delta["to_revision"] == page["session_revision"] == checkpoint["session_revision"]
    assert delta["projection_state_hash"] == page["projection_state_hash"]
    assert page["projection_state_hash"] == checkpoint["projection_state_hash"]
    view = _object(page, "projection")
    assert view["viewer_player_id"] == "player-a"
    events = [_object(e) for e in _list(delta, "events")]
    (replacement,) = (
        _object(e, "payload")
        for e in events
        if e["event_type"] == "tactical_secondary_mission_replaced"
    )
    (payment,) = (
        _object(e, "payload") for e in events if e["event_type"] == "command_points_spent"
    )
    assert payment == replacement["command_point_spend"] == spend
    old = _object(replacement, "discarded_secondary_mission_card_state")
    assert old["player_id"] == "player-a"
    assert old["secondary_mission_id"] == "beacon"
    assert old["status"] == "discarded"
    assert (
        old["selection_payload"]
        == SecondaryMissionSelection(
            beacon_unit_instance_id=beacon_unit, when_drawn_resolved=True
        ).to_json_value()
    )
    (drawn,) = _list(replacement, "drawn_secondary_mission_card_states")
    assert _object(drawn)["selection_payload"] is None
    assert _string(_object(drawn), "source_result_id") == _string(old, "discarded_result_id")
    (projected,) = (
        card
        for item in _list(view, "public_secondary_mission_card_states")
        if (card := _object(item))["player_id"] == "player-a"
        and card["secondary_mission_id"] == "beacon"
    )
    assert projected == {**old, "hidden": False}
