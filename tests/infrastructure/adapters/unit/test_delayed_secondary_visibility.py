from __future__ import annotations

import json

import pytest

from tests.shared.category_migration.phase18g_18h_session_security import (
    DEV_ADMIN_TOKEN,
    DEV_PLAYER_A_TOKEN,
    DEV_PLAYER_B_TOKEN,
    DEV_SPECTATOR_TOKEN,
    HIDDEN_REQUEST_ID,
    SESSION_CREATE_SCHEMA_VERSION,
    AdapterGameServer,
    JsonValue,
    _command_response,
    _events,
    _integer,
    _list,
    _metadata,
    _object,
    _projection,
    _request,
    _string,
    _submit_lifecycle_command,
)
from tests.support.private_randomness import fixture_private_rng_seed
from warhammer40k_core.adapters.external_contract import DECISION_REQUEST_VIEW_SCHEMA_VERSION
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import DetachmentSelection, UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)

PLAYER_A = "player-a"
PLAYER_B = "player-b"
PLAYER_TOKENS = {
    PLAYER_A: DEV_PLAYER_A_TOKEN,
    PLAYER_B: DEV_PLAYER_B_TOKEN,
}
FIXED_CARD_IDS = ("assassination", "bring_it_down")
FIXED_OPTION_ID = "fixed:assassination:bring_it_down"
TACTICAL_OPTION_ID = "tactical"
HIDDEN_PENDING: dict[str, JsonValue] = {
    "schema_version": DECISION_REQUEST_VIEW_SCHEMA_VERSION,
    "request_id": HIDDEN_REQUEST_ID,
    "decision_type": "hidden_decision",
    "actor_id": None,
    "payload": {"secret": True, "hidden": True},
    "options": [],
    "is_parameterized": False,
    "interaction": None,
}
PRIVATE_SECONDARY_TOKENS = (
    "assassination",
    "bring_it_down",
    "bring-it-down",
    "cleanse",
    '"mode": "fixed"',
    '"mode": "tactical"',
    "fixed_mission_ids",
    "secondary_mission_id",
    "tactical_secondary",
)


def _army_muster_request(
    *,
    catalog: ArmyCatalog,
    player_id: str,
    army_id: str,
    unit_selection_ids: tuple[str, ...],
) -> ArmyMusterRequest:
    return ArmyMusterRequest(
        army_id=army_id,
        player_id=player_id,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            faction_id="core-marine-force",
            detachment_ids=("core-combined-arms",),
        ),
        force_disposition_id="purge-the-foe",
        unit_selections=tuple(
            UnitMusterSelection(
                unit_selection_id=unit_selection_id,
                datasheet_id="core-intercessor-like-infantry",
                model_profile_selections=(
                    ModelProfileSelection(
                        model_profile_id="core-intercessor-like",
                        model_count=5,
                    ),
                ),
            )
            for unit_selection_id in unit_selection_ids
        ),
    )


def _secondary_selection_config(*, game_id: str, player_ids: tuple[str, str]) -> GameConfig:
    catalog = ArmyCatalog.phase9a_canonical_content_pack()
    armies = {
        PLAYER_A: ("army-alpha", ("intercessor-unit-1", "intercessor-unit-2")),
        PLAYER_B: ("army-beta", ("intercessor-unit-3",)),
    }
    return GameConfig(
        game_id=game_id,
        private_rng_seed=fixture_private_rng_seed(game_id),
        allow_legacy_non_strict_rosters=True,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="core-v2-issue-870-secondary-visibility"
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            _army_muster_request(
                catalog=catalog,
                player_id=player_id,
                army_id=armies[player_id][0],
                unit_selection_ids=armies[player_id][1],
            )
            for player_id in player_ids
        ),
        player_ids=player_ids,
        turn_order=player_ids,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id="mission-purge-the-foe-vs-purge-the-foe-layout-3",
            terrain_layout_id="purge-the-foe-vs-purge-the-foe-layout-3",
            attacker_player_id=PLAYER_A,
            attacker_force_disposition_id="purge-the-foe",
            defender_player_id=PLAYER_B,
            defender_force_disposition_id="purge-the-foe",
        ),
    )


def _create_session(
    *,
    game_id: str,
    player_ids: tuple[str, str],
) -> tuple[AdapterGameServer, str]:
    server = AdapterGameServer()
    created = _request(
        server,
        method="POST",
        path="/sessions",
        token=DEV_ADMIN_TOKEN,
        body={
            "schema_version": SESSION_CREATE_SCHEMA_VERSION,
            "config": validate_json_value(
                _secondary_selection_config(game_id=game_id, player_ids=player_ids).to_payload()
            ),
        },
    )
    assert created.status_code == 201, created.payload
    return server, _string(_object(created.payload), "session_id")


def _view(server: AdapterGameServer, *, session_id: str, token: str) -> dict[str, JsonValue]:
    return _object(_projection(server, session_id=session_id, token=token), "projection")


def _pending(view: dict[str, JsonValue]) -> dict[str, JsonValue] | None:
    pending = view["pending_decision"]
    if pending is None:
        return None
    return _object(pending)


def _choices(view: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    return [_object(item) for item in _list(view, "public_secondary_mission_choices")]


def _cards(view: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    return [_object(item) for item in _list(view, "public_secondary_mission_card_states")]


def _ledgers(view: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    return [_object(item) for item in _list(view, "public_victory_point_ledgers")]


def _serialized(value: JsonValue) -> str:
    return json.dumps(value, sort_keys=True)


def _assert_no_private_secondary_tokens(payload: JsonValue) -> None:
    blob = _serialized(payload).lower()
    for token in PRIVATE_SECONDARY_TOKENS:
        assert token.lower() not in blob


def _assert_hidden_pending(view: dict[str, JsonValue], metadata: dict[str, JsonValue]) -> None:
    pending = _pending(view)
    assert pending == HIDDEN_PENDING
    lifecycle = _object(metadata, "lifecycle_status")
    assert lifecycle["pending_request_id"] is None
    assert lifecycle["decision_type"] == "hidden_decision"
    assert lifecycle["actor_id"] is None
    assert view["pending_proposal"] is None


def _assert_own_pending(
    view: dict[str, JsonValue],
    metadata: dict[str, JsonValue],
    *,
    actor_id: str,
) -> dict[str, JsonValue]:
    pending = _pending(view)
    assert pending is not None
    assert pending["decision_type"] == "select_secondary_missions"
    assert pending["actor_id"] == actor_id
    assert pending["request_id"] != HIDDEN_REQUEST_ID
    lifecycle = _object(metadata, "lifecycle_status")
    assert lifecycle["pending_request_id"] == pending["request_id"]
    assert lifecycle["decision_type"] == "select_secondary_missions"
    assert lifecycle["actor_id"] == actor_id
    return pending


def _assert_public_ledgers(view: dict[str, JsonValue]) -> None:
    for ledger in _ledgers(view):
        assert type(ledger["victory_points"]) is int
        for transaction in (_object(item) for item in _list(ledger, "transactions")):
            assert transaction.get("metadata") in (None, {})
            blob = _serialized(transaction)
            assert "source_result_id" not in blob
            assert "authority" not in blob.lower()


def _assert_contiguous_events(delta: dict[str, JsonValue]) -> list[dict[str, JsonValue]]:
    events = [_object(item) for item in _list(delta, "events")]
    sequences = [_integer(event, "sequence_number") for event in events]
    if sequences:
        assert sequences == list(range(sequences[0], sequences[-1] + 1))
    assert "event_count" not in delta
    assert delta.get("resync_required") is not True
    return events


def _delta_from_projection_cursor(
    server: AdapterGameServer,
    *,
    session_id: str,
    token: str,
    cursor: str,
) -> dict[str, JsonValue]:
    delta = _events(server, session_id=session_id, token=token, cursor=cursor, limit=500)
    _assert_contiguous_events(delta)
    return delta


def _submit_pending_option(
    server: AdapterGameServer,
    *,
    session_id: str,
    player_id: str,
    option_id: str,
    command_id: str,
) -> None:
    token = PLAYER_TOKENS[player_id]
    metadata = _metadata(server, session_id=session_id, token=token)
    pending = _pending(_view(server, session_id=session_id, token=token))
    assert pending is not None
    response = _command_response(
        server,
        session_id=session_id,
        token=token,
        command_id=command_id,
        expected_revision=_integer(metadata, "session_revision"),
        submission_kind="finite_option",
        request_id=_string(pending, "request_id"),
        result_id=f"{command_id}-result",
        option_id=option_id,
    )
    assert response.status_code == 200, response.payload
    payload = _object(response.payload)
    assert payload["accepted"] is True
    assert payload["committed"] is True


def _choice_for(choices: list[dict[str, JsonValue]], player_id: str) -> dict[str, JsonValue]:
    matches = [choice for choice in choices if choice["player_id"] == player_id]
    assert len(matches) == 1
    return matches[0]


def _assert_hidden_choice(choice: dict[str, JsonValue], player_id: str) -> None:
    assert choice == {"player_id": player_id, "selected": True, "hidden": True}


def _assert_public_fixed_choice(choice: dict[str, JsonValue], player_id: str) -> None:
    assert choice == {
        "player_id": player_id,
        "selected": True,
        "hidden": False,
        "mode": "fixed",
        "fixed_mission_ids": list(FIXED_CARD_IDS),
    }


def _assert_public_tactical_choice(choice: dict[str, JsonValue], player_id: str) -> None:
    assert choice == {
        "player_id": player_id,
        "selected": True,
        "hidden": False,
        "mode": "tactical",
        "fixed_mission_ids": [],
    }


def _assert_own_fixed_cards(cards: list[dict[str, JsonValue]], player_id: str) -> None:
    owned = [card for card in cards if card.get("player_id") == player_id]
    assert {_string(card, "secondary_mission_id") for card in owned} == {
        "assassination",
        "bring-it-down",
    }
    for card in owned:
        assert card["hidden"] is False
        assert card["mode"] == "fixed"
        assert card["status"] == "active"


def _assert_no_owned_or_secret_cards(cards: list[dict[str, JsonValue]], player_id: str) -> None:
    for card in cards:
        if card.get("player_id") == player_id:
            raise AssertionError(f"Unexpected card state for {player_id}: {card}")
        assert card.get("hidden") is True
        assert "secondary_mission_id" not in card
        assert "mode" not in card


def _assert_public_reveal_choices(
    view: dict[str, JsonValue],
    *,
    fixed_player_id: str,
    tactical_player_id: str,
) -> None:
    choices = _choices(view)
    _assert_public_fixed_choice(_choice_for(choices, fixed_player_id), fixed_player_id)
    _assert_public_tactical_choice(_choice_for(choices, tactical_player_id), tactical_player_id)
    cards = _cards(view)
    _assert_own_fixed_cards(cards, fixed_player_id)
    for card in cards:
        assert card.get("hidden") is False
        assert "secondary_mission_id" in card
        assert card.get("selection_payload") is None


def _assert_reveal_event(
    events: list[dict[str, JsonValue]],
    *,
    game_id: str,
    fixed_player_id: str,
    tactical_player_id: str,
) -> None:
    reveal = next(event for event in events if event["event_type"] == "secondary_missions_revealed")
    payload = _object(reveal, "payload")
    assert payload["game_id"] == game_id
    assert payload["setup_step"] == "select_secondary_missions"
    choices = [_object(item) for item in _list(payload, "choices")]
    by_player = {str(choice["player_id"]): choice for choice in choices}
    assert by_player[fixed_player_id] == {
        "player_id": fixed_player_id,
        "mode": "fixed",
        "fixed_mission_ids": list(FIXED_CARD_IDS),
    }
    assert by_player[tactical_player_id] == {
        "player_id": tactical_player_id,
        "mode": "tactical",
        "fixed_mission_ids": [],
    }


def _assert_secret_history_stays_private(
    events: list[dict[str, JsonValue]],
    *,
    viewer_player_id: str | None,
) -> None:
    for event in events:
        if event["event_type"] not in {"decision_requested", "decision_recorded"}:
            continue
        payload = _object(event, "payload")
        request = payload["request"] if event["event_type"] == "decision_recorded" else payload
        request_object = _object(request)
        if request_object.get("decision_type") == "hidden_decision":
            raise AssertionError("Hidden decision placeholder leaked into the public event stream.")
        if request_object.get("decision_type") != "select_secondary_missions":
            continue
        actor_id = request_object.get("actor_id")
        if viewer_player_id is None or actor_id != viewer_player_id:
            raise AssertionError("Secret secondary decision history became visible.")
        if event["event_type"] == "decision_recorded":
            result = _object(payload, "result")
            if result.get("actor_id") != viewer_player_id:
                raise AssertionError("Opponent secondary submission record became visible.")


def _assert_same_revision_surfaces(
    server: AdapterGameServer,
    *,
    session_id: str,
    token: str,
) -> tuple[dict[str, JsonValue], dict[str, JsonValue], dict[str, JsonValue]]:
    projection = _projection(server, session_id=session_id, token=token)
    metadata = _metadata(server, session_id=session_id, token=token)
    resumed = _projection(server, session_id=session_id, token=token)
    assert projection["session_revision"] == metadata["session_revision"]
    assert projection["projection_state_hash"] == metadata["projection_state_hash"]
    assert resumed["projection"] == projection["projection"]
    assert resumed["session_revision"] == projection["session_revision"]
    delta = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=token,
        cursor=_string(projection, "event_cursor"),
    )
    assert _list(delta, "events") == []
    return projection, metadata, delta


@pytest.mark.parametrize(
    ("player_ids", "game_suffix"),
    [
        ((PLAYER_A, PLAYER_B), "a-first"),
        ((PLAYER_B, PLAYER_A), "b-first"),
    ],
)
def test_delayed_spectator_secondary_visibility_follows_public_reveal_boundaries(
    player_ids: tuple[str, str],
    game_suffix: str,
) -> None:
    first_player_id, second_player_id = player_ids
    game_id = f"issue-870-{game_suffix}"
    server, session_id = _create_session(game_id=game_id, player_ids=player_ids)
    tokens = {
        PLAYER_A: DEV_PLAYER_A_TOKEN,
        PLAYER_B: DEV_PLAYER_B_TOKEN,
        "spectator": DEV_SPECTATOR_TOKEN,
    }
    cursors = {
        name: _string(_projection(server, session_id=session_id, token=token), "event_cursor")
        for name, token in tokens.items()
    }
    _submit_lifecycle_command(
        server,
        session_id=session_id,
        command_id=f"{game_id}-start",
        expected_revision=0,
        submission_kind="start_session",
    )

    first_projection, first_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[first_player_id]
    )
    second_projection, second_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[second_player_id]
    )
    spectator_projection, spectator_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=DEV_SPECTATOR_TOKEN
    )
    first_view = _object(first_projection, "projection")
    second_view = _object(second_projection, "projection")
    spectator_view = _object(spectator_projection, "projection")
    _assert_own_pending(first_view, first_metadata, actor_id=first_player_id)
    _assert_hidden_pending(second_view, second_metadata)
    assert _choices(first_view) == []
    assert _choices(second_view) == []
    assert _cards(first_view) == []
    assert _cards(second_view) == []
    _assert_public_ledgers(first_view)
    _assert_public_ledgers(second_view)
    assert spectator_view["viewer_role"] == "delayed_spectator"
    assert spectator_view["pending_decision"] is None
    assert _choices(spectator_view) == []
    assert _cards(spectator_view) == []
    _assert_no_private_secondary_tokens(spectator_projection)
    _assert_no_private_secondary_tokens(spectator_metadata)
    spectator_before = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=DEV_SPECTATOR_TOKEN,
        cursor=cursors["spectator"],
    )
    _assert_no_private_secondary_tokens(spectator_before)
    first_before = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[first_player_id],
        cursor=cursors[first_player_id],
    )
    second_before = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[second_player_id],
        cursor=cursors[second_player_id],
    )
    _assert_no_private_secondary_tokens(
        [
            event
            for event in _assert_contiguous_events(second_before)
            if event["event_type"] != "decision_requested"
        ]
    )
    assert any(
        event["event_type"] == "decision_requested"
        and _object(event, "payload")["decision_type"] == "select_secondary_missions"
        for event in _assert_contiguous_events(first_before)
    )
    cursors = {
        name: _string(_projection(server, session_id=session_id, token=token), "event_cursor")
        for name, token in tokens.items()
    }
    spectator_revision_before_choice = _integer(spectator_projection, "session_revision")
    spectator_hash_before_choice = spectator_projection["projection_state_hash"]

    _submit_pending_option(
        server,
        session_id=session_id,
        player_id=first_player_id,
        option_id=FIXED_OPTION_ID,
        command_id=f"{game_id}-first-secondary",
    )

    first_projection, first_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[first_player_id]
    )
    second_projection, second_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[second_player_id]
    )
    spectator_projection, spectator_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=DEV_SPECTATOR_TOKEN
    )
    first_view = _object(first_projection, "projection")
    second_view = _object(second_projection, "projection")
    spectator_view = _object(spectator_projection, "projection")
    _assert_hidden_pending(first_view, first_metadata)
    _assert_own_pending(second_view, second_metadata, actor_id=second_player_id)
    _assert_public_fixed_choice(_choice_for(_choices(first_view), first_player_id), first_player_id)
    assert all(choice["player_id"] != second_player_id for choice in _choices(first_view))
    _assert_own_fixed_cards(_cards(first_view), first_player_id)
    _assert_hidden_choice(_choice_for(_choices(second_view), first_player_id), first_player_id)
    _assert_no_owned_or_secret_cards(_cards(second_view), first_player_id)
    _assert_public_ledgers(first_view)
    _assert_public_ledgers(second_view)
    first_after = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[first_player_id],
        cursor=cursors[first_player_id],
    )
    second_after = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[second_player_id],
        cursor=cursors[second_player_id],
    )
    first_after_events = _assert_contiguous_events(first_after)
    second_after_events = _assert_contiguous_events(second_after)
    assert any(
        event["event_type"] == "secondary_mission_choice_recorded"
        and _object(event, "payload").get("player_id") == first_player_id
        and _object(event, "payload").get("hidden") is not True
        for event in first_after_events
    )
    _assert_no_private_secondary_tokens(
        [event for event in second_after_events if event["event_type"] != "decision_requested"]
    )
    assert all(event["event_type"] != "secondary_missions_revealed" for event in first_after_events)
    assert all(
        event["event_type"] != "secondary_missions_revealed" for event in second_after_events
    )
    assert _integer(spectator_projection, "session_revision") == spectator_revision_before_choice
    assert spectator_projection["projection_state_hash"] == spectator_hash_before_choice
    assert _choices(spectator_view) == []
    assert _cards(spectator_view) == []
    _assert_no_private_secondary_tokens(spectator_projection)
    _assert_no_private_secondary_tokens(spectator_metadata)
    spectator_after_first = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=DEV_SPECTATOR_TOKEN,
        cursor=cursors["spectator"],
    )
    _assert_no_private_secondary_tokens(spectator_after_first)
    cursors = {
        name: _string(_projection(server, session_id=session_id, token=token), "event_cursor")
        for name, token in tokens.items()
    }
    pre_reveal_spectator_revision = _integer(spectator_projection, "session_revision")

    _submit_pending_option(
        server,
        session_id=session_id,
        player_id=second_player_id,
        option_id=TACTICAL_OPTION_ID,
        command_id=f"{game_id}-second-secondary",
    )

    first_projection, first_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[first_player_id]
    )
    second_projection, second_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=PLAYER_TOKENS[second_player_id]
    )
    spectator_projection, spectator_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=DEV_SPECTATOR_TOKEN
    )
    first_view = _object(first_projection, "projection")
    second_view = _object(second_projection, "projection")
    spectator_view = _object(spectator_projection, "projection")
    _assert_public_reveal_choices(
        first_view, fixed_player_id=first_player_id, tactical_player_id=second_player_id
    )
    _assert_public_reveal_choices(
        second_view, fixed_player_id=first_player_id, tactical_player_id=second_player_id
    )
    _assert_public_ledgers(first_view)
    _assert_public_ledgers(second_view)
    first_reveal_delta = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[first_player_id],
        cursor=cursors[first_player_id],
    )
    second_reveal_delta = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=PLAYER_TOKENS[second_player_id],
        cursor=cursors[second_player_id],
    )
    first_reveal_events = _assert_contiguous_events(first_reveal_delta)
    second_reveal_events = _assert_contiguous_events(second_reveal_delta)
    _assert_reveal_event(
        first_reveal_events,
        game_id=game_id,
        fixed_player_id=first_player_id,
        tactical_player_id=second_player_id,
    )
    _assert_reveal_event(
        second_reveal_events,
        game_id=game_id,
        fixed_player_id=first_player_id,
        tactical_player_id=second_player_id,
    )
    _assert_secret_history_stays_private(first_reveal_events, viewer_player_id=first_player_id)
    _assert_secret_history_stays_private(second_reveal_events, viewer_player_id=second_player_id)
    assert _integer(spectator_projection, "session_revision") != _integer(
        first_projection, "session_revision"
    )
    assert _integer(spectator_projection, "session_revision") >= pre_reveal_spectator_revision
    _assert_hidden_choice(_choice_for(_choices(spectator_view), first_player_id), first_player_id)
    assert all(choice.get("hidden") is True for choice in _choices(spectator_view))
    assert all(choice.get("mode") is None for choice in _choices(spectator_view))
    assert _cards(spectator_view) == []
    _assert_hidden_pending(spectator_view, spectator_metadata)
    _assert_no_private_secondary_tokens(spectator_projection)
    _assert_no_private_secondary_tokens(spectator_metadata)
    spectator_reveal_delta = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=DEV_SPECTATOR_TOKEN,
        cursor=cursors["spectator"],
    )
    spectator_reveal_events = _assert_contiguous_events(spectator_reveal_delta)
    assert all(
        event["event_type"] != "secondary_missions_revealed" for event in spectator_reveal_events
    )
    _assert_no_private_secondary_tokens(spectator_reveal_delta)
    _assert_secret_history_stays_private(spectator_reveal_events, viewer_player_id=None)
    delayed_pre_reveal_hash = spectator_projection["projection_state_hash"]
    cursors = {
        name: _string(_projection(server, session_id=session_id, token=token), "event_cursor")
        for name, token in tokens.items()
    }

    pending_actor = None
    pending_option = None
    for player_id in (PLAYER_A, PLAYER_B):
        pending = _pending(_view(server, session_id=session_id, token=PLAYER_TOKENS[player_id]))
        if pending is not None and pending.get("actor_id") == player_id:
            pending_actor = player_id
            options = [_object(item) for item in _list(pending, "options")]
            pending_option = _string(options[0], "option_id")
            break
    assert pending_actor is not None
    assert pending_option is not None
    _submit_pending_option(
        server,
        session_id=session_id,
        player_id=pending_actor,
        option_id=pending_option,
        command_id=f"{game_id}-legal-advance",
    )

    spectator_projection, spectator_metadata, _ = _assert_same_revision_surfaces(
        server, session_id=session_id, token=DEV_SPECTATOR_TOKEN
    )
    spectator_view = _object(spectator_projection, "projection")
    first_view = _view(server, session_id=session_id, token=PLAYER_TOKENS[first_player_id])
    second_view = _view(server, session_id=session_id, token=PLAYER_TOKENS[second_player_id])
    _assert_public_reveal_choices(
        first_view, fixed_player_id=first_player_id, tactical_player_id=second_player_id
    )
    _assert_public_reveal_choices(
        second_view, fixed_player_id=first_player_id, tactical_player_id=second_player_id
    )
    _assert_public_reveal_choices(
        spectator_view, fixed_player_id=first_player_id, tactical_player_id=second_player_id
    )
    assert spectator_projection["projection_state_hash"] != delayed_pre_reveal_hash
    _assert_public_ledgers(spectator_view)
    spectator_caught_up = _delta_from_projection_cursor(
        server,
        session_id=session_id,
        token=DEV_SPECTATOR_TOKEN,
        cursor=cursors["spectator"],
    )
    caught_up_events = _assert_contiguous_events(spectator_caught_up)
    _assert_reveal_event(
        caught_up_events,
        game_id=game_id,
        fixed_player_id=first_player_id,
        tactical_player_id=second_player_id,
    )
    _assert_secret_history_stays_private(caught_up_events, viewer_player_id=None)
    drawn = [
        event
        for event in caught_up_events
        if event["event_type"] == "tactical_secondary_missions_drawn"
    ]
    for event in drawn:
        payload = _object(event, "payload")
        assert payload.get("hidden") is not True
        assert "secondary_mission_card_states" in payload
    lifecycle = _object(spectator_metadata, "lifecycle_status")
    if lifecycle["decision_type"] == "hidden_decision":
        assert lifecycle["pending_request_id"] is None
        assert lifecycle["actor_id"] is None
    resumed = _projection(server, session_id=session_id, token=DEV_SPECTATOR_TOKEN)
    assert resumed["projection"] == spectator_projection["projection"]
    assert _integer(resumed, "session_revision") == _integer(
        spectator_projection, "session_revision"
    )
