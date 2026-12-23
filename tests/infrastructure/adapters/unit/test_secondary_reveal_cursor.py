"""Each player's private secondary page resumes at the shared public reveal."""

from pathlib import Path

from tests.shared.category_migration.phase18g_18h_session_security import (
    DEV_COACH_A_TOKEN,
    DEV_PLAYER_A_TOKEN,
    DEV_PLAYER_B_TOKEN,
    AdapterGameServer,
    JsonValue,
    _command_response,
    _create_session,
    _events,
    _integer,
    _list,
    _metadata,
    _object,
    _projection,
    _string,
    _submit_lifecycle_command,
)
from warhammer40k_core.adapters.session_persistence import SQLiteSessionPersistenceStore


def test_private_secondary_pages_resume_at_public_reveal(tmp_path: Path) -> None:
    server = AdapterGameServer()
    sid = _create_session(server, game_id="dual-viewer-reveal")
    tokens = {"player-a": DEV_PLAYER_A_TOKEN, "player-b": DEV_PLAYER_B_TOKEN}

    def project(game: AdapterGameServer, token: str) -> dict[str, JsonValue]:
        return _projection(game, session_id=sid, token=token)

    def page(
        game: AdapterGameServer, token: str, cursor: str, limit: int = 500
    ) -> dict[str, JsonValue]:
        response = _events(game, session_id=sid, token=token, cursor=cursor, limit=limit)
        assert "event_count" not in response
        assert response["supplied_cursor"] == cursor
        return response

    _submit_lifecycle_command(
        server,
        session_id=sid,
        command_id="start",
        expected_revision=0,
        submission_kind="start_session",
    )
    readers = {**tokens, "coach-a": DEV_COACH_A_TOKEN}
    start = {k: _string(project(server, t), "event_cursor") for k, t in readers.items()}
    original: tuple[int, str, JsonValue] | None = None
    for actor, token in tokens.items():
        request = _object(_object(project(server, token), "projection"), "pending_decision")
        assert request["actor_id"] == actor
        assert request["decision_type"] == "select_secondary_missions"
        option = "fixed:assassination:bring-it-down" if actor == "player-a" else "tactical"
        offered = [_string(_object(item), "option_id") for item in _list(request, "options")]
        assert option in offered
        if actor == "player-a":
            assert "tactical" in offered
        revision = _integer(_metadata(server, session_id=sid, token=token), "session_revision")
        response = _command_response(
            server,
            session_id=sid,
            token=token,
            command_id="choose-" + actor,
            expected_revision=revision,
            submission_kind="finite_option",
            request_id=_string(request, "request_id"),
            result_id="answer-" + actor,
            option_id=option,
        )
        assert response.status_code == 200
        if actor == "player-a":
            original = revision, _string(request, "request_id"), response.payload

    terminal = {k: project(server, t) for k, t in readers.items()}
    partial: dict[str, dict[str, JsonValue]] = {}
    all_pages: dict[str, dict[str, JsonValue]] = {}
    for reader, token in readers.items():
        actor = "player-a" if reader == "coach-a" else reader
        full = page(server, token, start[reader])
        rows = [_object(item) for item in _list(full, "events")]
        assert full["resync_required"] is False
        assert full["has_more"] is False
        assert full["next_cursor"] == terminal[reader]["event_cursor"]
        sequences = [_integer(r, "sequence_number") for r in rows]
        assert sequences == list(range(sequences[0], sequences[-1] + 1))
        (cut,) = (i for i, r in enumerate(rows) if r["event_type"] == "secondary_missions_revealed")
        assert 0 < cut < len(rows) < 500
        visible: list[str] = []
        for i, r in enumerate(rows):
            if r["event_type"] not in ("decision_requested", "decision_recorded"):
                continue
            payload = _object(r, "payload")
            req = _object(payload, "request") if r["event_type"] == "decision_recorded" else payload
            assert req["decision_type"] != "hidden_decision"
            if req["decision_type"] == "select_secondary_missions":
                assert i < cut
                assert req["actor_id"] == actor
                if r["event_type"] == "decision_recorded":
                    visible.append(_string(_object(payload, "result"), "actor_id"))
        assert visible == [actor]
        choices = [_object(item) for item in _list(_object(rows[cut], "payload"), "choices")]
        assert len(choices) == 2
        assert {_string(v, "player_id"): v["mode"] for v in choices} == {
            "player-a": "fixed",
            "player-b": "tactical",
        }
        result = page(server, token, start[reader], cut)
        assert result["resync_required"] is False
        assert result["events"] == rows[:cut]
        assert result["has_more"] is True
        assert _string(result, "next_cursor") not in {start[reader], _string(full, "next_cursor")}
        partial[reader] = result
        all_pages[reader] = full

    assert partial["player-a"]["next_cursor"] != partial["player-b"]["next_cursor"]
    assert partial["player-a"]["next_cursor"] != partial["coach-a"]["next_cursor"]
    saved = server.persistence_payload()
    db = tmp_path / "reveal.sqlite"
    SQLiteSessionPersistenceStore(db).initialize(saved)
    reopened = AdapterGameServer(persistence_store=SQLiteSessionPersistenceStore(db))
    assert reopened.persistence_payload() == saved

    # A successful pre-reveal response is still private after the reveal.
    assert original is not None
    prior_revision, request_id, receipt = original
    current = _metadata(reopened, session_id=sid, token=DEV_PLAYER_A_TOKEN)
    assert prior_revision < _integer(current, "session_revision")
    checkpoint = reopened.persistence_payload()
    # Reuse A's original command with only its offered option changed. The opponent
    # must learn nothing about the fingerprint match, even after the public reveal.
    opponent_denial: JsonValue = None
    for viewer, status, code in (
        (DEV_PLAYER_B_TOKEN, 403, "access_denied"),
        (DEV_PLAYER_A_TOKEN, 409, "command_id_conflict"),
    ):
        changed = _command_response(
            reopened,
            session_id=sid,
            token=viewer,
            command_id="choose-player-a",
            expected_revision=prior_revision,
            submission_kind="finite_option",
            request_id=request_id,
            result_id="answer-player-a",
            option_id="tactical",
        )
        assert changed.status_code == status
        error = _object(changed.payload)
        assert set(error) == {"schema_version", "error"}
        assert set(_object(error, "error")) == {"code", "message"}
        assert _object(error, "error")["code"] == code
        if viewer == DEV_PLAYER_B_TOKEN:
            opponent_denial = changed.payload
        assert reopened.persistence_payload() == checkpoint
        assert SQLiteSessionPersistenceStore(db).load() == checkpoint

    for viewer in (DEV_COACH_A_TOKEN, DEV_PLAYER_B_TOKEN, DEV_PLAYER_A_TOKEN):
        replay = _command_response(
            reopened,
            session_id=sid,
            token=viewer,
            command_id="choose-player-a",
            expected_revision=prior_revision,
            submission_kind="finite_option",
            request_id=request_id,
            result_id="answer-player-a",
            option_id="fixed:assassination:bring-it-down",
        )
        assert reopened.persistence_payload() == checkpoint
        if viewer == DEV_PLAYER_A_TOKEN:
            assert replay.status_code == 200
            assert replay.payload == receipt
        else:
            assert replay.status_code == 403
            denial = _object(replay.payload)
            assert _object(denial, "error")["code"] == "access_denied"
            assert "projection" not in denial
            assert "accepted" not in denial
            assert denial == opponent_denial

    # A coach shares the player's private choices but has a separate cursor.
    for reader, other in (
        ("player-a", "player-b"),
        ("player-b", "player-a"),
        ("player-a", "coach-a"),
        ("coach-a", "player-a"),
    ):
        wrong = page(reopened, readers[reader], _string(partial[other], "next_cursor"))
        assert wrong["resync_required"] is True
        assert wrong["resync_reason"] == "wrong_viewer"
        assert wrong["events"] == []
        assert wrong["has_more"] is False
        recipient = terminal[reader]
        assert wrong["next_cursor"] == recipient["event_cursor"]
        assert wrong["projection_state_hash"] == recipient["projection_state_hash"]
        assert wrong["command_id"] is None
        assert wrong["visibility_role"] == recipient["visibility_role"]
        assert wrong["from_revision"] == wrong["to_revision"] == recipient["session_revision"]

    for reader, token in readers.items():
        cursor = _string(partial[reader], "next_cursor")
        remainder = page(reopened, token, cursor)
        assert remainder == page(server, token, cursor)
        assert remainder["resync_required"] is False
        assert remainder["has_more"] is False
        suffix = _list(remainder, "events")
        assert _object(suffix[0])["event_type"] == "secondary_missions_revealed"
        assert _list(partial[reader], "events") + suffix == all_pages[reader]["events"]
        assert remainder["next_cursor"] == terminal[reader]["event_cursor"]
        assert project(reopened, token) == terminal[reader]
        drained = page(reopened, token, _string(remainder, "next_cursor"))
        assert drained["resync_required"] is False
        assert drained["events"] == []
        assert drained["next_cursor"] == remainder["next_cursor"]
