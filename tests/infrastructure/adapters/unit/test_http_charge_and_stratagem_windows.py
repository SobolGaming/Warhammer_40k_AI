from __future__ import annotations

from itertools import count
from typing import cast

import pytest

from tests.native_window_http_helpers import (
    CHARGE_MOVE_WINDOW,
    COUNTEROFFENSIVE_WINDOW,
    FIRE_OVERWATCH_WINDOW,
    NativeWindowSession,
    ranged_native_combat_config,
)
from tests.order135_counteroffensive_helpers import native_combat_config, native_movement_payload
from tests.shared.category_migration.phase18f_session_commands import (
    PLAYER_A,
    PLAYER_B,
    AdapterGameServer,
    JsonValue,
    ReplayArtifactPayload,
    ReplayRunner,
    ReplayRunStatus,
    ServerResponse,
    _authoritative_snapshot,
    _command_envelope,
    _error_code,
    _field_list,
    _field_object,
    _field_string,
    _json_object,
    _participant_for_player,
    _pending_decision,
    _request,
    _request_raw,
    _session_create_body_from_config,
    _session_revision,
    _start_command,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.stratagems import (
    StratagemTargetBinding,
    StratagemTargetKind,
    StratagemTargetProposal,
    StratagemTargetProposalPayload,
    stratagem_decline_payload,
)

_CHARGE_FIELDS = (
    "proposal_request_id",
    "proposal_kind",
    "unit_instance_id",
    "movement_phase_action",
    "movement_mode",
)
_CHARGE_FIGHTS_FIRST = "charge_grants_fights_first"
_REJECTED_COMMANDS = count(1)


def _window_server(window: str, actor: str, config: GameConfig) -> tuple[AdapterGameServer, str]:
    server = AdapterGameServer(
        session_factory=lambda: NativeWindowSession(window=window, actor_id=actor)
    )
    created = _request(
        server,
        "POST",
        "/sessions",
        body=_session_create_body_from_config(config),
        expected_status=201,
    )
    session_id = _field_string(created, "session_id")
    _start_command(server, session_id, f"http-window-{window}-start")
    return server, session_id


def _live(server: AdapterGameServer, session_id: str) -> LocalGameSession:
    record = server._sessions[session_id]  # pyright: ignore[reportPrivateUsage]
    session = record.adapter_session
    assert isinstance(session, LocalGameSession)
    return session


def _live_state(server: AdapterGameServer, session_id: str) -> GameState:
    state = _live(server, session_id).lifecycle.state
    assert state is not None
    return state


def _event_count(server: AdapterGameServer, session_id: str) -> int:
    return len(_live(server, session_id).lifecycle.decision_controller.event_log.records)


def _submit(
    server: AdapterGameServer,
    session_id: str,
    *,
    actor: str,
    request_id: str,
    payload: JsonValue,
    command_id: str,
) -> ServerResponse:
    return _request_raw(
        server,
        session_id=session_id,
        participant_id=_participant_for_player(actor),
        envelope=_command_envelope(
            session_id=session_id,
            command_id=command_id,
            expected_revision=_session_revision(server, session_id=session_id, player_id=actor),
            submission_kind="parameterized_payload",
            request_id=request_id,
            result_id=f"{command_id}-result",
            payload=payload,
        ),
    )


def _select(
    server: AdapterGameServer, session_id: str, *, pending: dict[str, JsonValue], option_id: str
) -> None:
    actor = _field_string(pending, "actor_id")
    response = _request_raw(
        server,
        session_id=session_id,
        participant_id=_participant_for_player(actor),
        envelope=_command_envelope(
            session_id=session_id,
            command_id=f"http-window-select-{_field_string(pending, 'request_id')[-12:]}",
            expected_revision=_session_revision(server, session_id=session_id, player_id=actor),
            submission_kind="finite_option",
            request_id=_field_string(pending, "request_id"),
            result_id=f"http-window-select-{_field_string(pending, 'request_id')[-12:]}-result",
            option_id=option_id,
        ),
    )
    assert response.status_code == 200, response.payload


def _views(server: AdapterGameServer, session_id: str) -> tuple[JsonValue, ...]:
    return tuple(
        _request(
            server, "GET", f"/sessions/{session_id}/projection", query={"viewer_player_id": player}
        )
        for player in (PLAYER_A, PLAYER_B)
    )


def _assert_rejected(
    server: AdapterGameServer,
    session_id: str,
    *,
    actor: str,
    request_id: str,
    payload: JsonValue,
    status_code: int,
    code: str,
) -> None:
    before = (
        _authoritative_snapshot(server, session_id=session_id),
        _views(server, session_id),
        _live(server, session_id).lifecycle.to_payload(),
    )
    response = _submit(
        server,
        session_id,
        actor=actor,
        request_id=request_id,
        payload=payload,
        command_id=f"http-window-rejected-{next(_REJECTED_COMMANDS)}",
    )
    assert (response.status_code, _error_code(response)) == (status_code, code), response.payload
    assert (
        _authoritative_snapshot(server, session_id=session_id),
        _views(server, session_id),
        _live(server, session_id).lifecycle.to_payload(),
    ) == before


def _accepted(response: ServerResponse) -> None:
    assert response.status_code == 200, response.payload
    outcome = _json_object(response.payload)
    assert outcome["committed"] is True
    assert outcome["accepted"] is True


def _event_types_since(server: AdapterGameServer, session_id: str, start: int) -> list[str]:
    event_log = _live(server, session_id).lifecycle.decision_controller.event_log
    return [event.event_type for event in event_log.records_since(start)]


def _assert_replay_and_restore(server: AdapterGameServer, session_id: str) -> None:
    replay = _request(server, "GET", f"/sessions/{session_id}/replay")
    run = ReplayRunner.from_payload(cast(ReplayArtifactPayload, replay)).run()
    assert run.status is ReplayRunStatus.REPRODUCED
    live = _live(server, session_id)
    restored = LocalGameSession.from_persistence_payload(live.to_persistence_payload())
    assert restored.lifecycle.to_payload() == live.lifecycle.to_payload()
    for player in (PLAYER_A, PLAYER_B):
        assert restored.view(viewer_player_id=player) == live.view(viewer_player_id=player)


def _charge_fights_first(server: AdapterGameServer, session_id: str, unit_instance_id: str) -> bool:
    return any(
        isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == _CHARGE_FIGHTS_FIRST
        for effect in _live_state(server, session_id).persisting_effects_for_unit(unit_instance_id)
    )


def _battlefield(server: AdapterGameServer, session_id: str) -> JsonValue:
    battlefield = _live_state(server, session_id).battlefield_state
    assert battlefield is not None
    return validate_json_value(battlefield.to_payload())


def _charge_payloads(
    server: AdapterGameServer, session_id: str
) -> tuple[str, dict[str, JsonValue], dict[str, JsonValue]]:
    session = _live(server, session_id)
    pending = _pending_decision(server, session_id=session_id, player_id=PLAYER_B)
    assert pending["decision_type"] == "submit_movement_proposal"
    issued = MovementProposalRequest.from_decision_request_payload(pending["payload"])
    assert issued.proposal_kind is ProposalKind.CHARGE_MOVE
    authoritative = session.lifecycle.pending_decision_request()
    assert authoritative is not None
    move = MovementProposalRequest.from_decision_request_payload(authoritative.payload)
    assert move.context is not None
    assert not move.context.get("charge_move_required_target_unit_instance_ids")
    witnessed = native_movement_payload(session, move, first_player=PLAYER_A)
    witnessed["proposal_request_id"] = issued.request_id
    assert witnessed["charge_target_unit_instance_ids"]
    declined: dict[str, JsonValue] = {key: witnessed[key] for key in _CHARGE_FIELDS}
    declined["charge_target_unit_instance_ids"] = []
    return _field_string(pending, "request_id"), declined, witnessed


def _advance_to_next_charge_move(
    server: AdapterGameServer, session_id: str
) -> dict[str, JsonValue]:
    for _ in range(10):
        pending = _pending_decision(server, session_id=session_id, player_id=PLAYER_B)
        kind = pending["decision_type"]
        if kind == "submit_movement_proposal":
            return pending
        options = [_json_object(option) for option in _field_list(pending, "options")]
        if kind == "select_charging_unit":
            option = next(
                o for o in options if _field_string(o, "option_id").startswith("army-beta:")
            )
        elif kind == "use_stratagem":
            option = next(
                o for o in options if _field_string(o, "option_id") == "decline_stratagem_window"
            )
        else:
            assert kind == "select_charge_targets", pending
            option = next(
                o
                for o in options
                if _field_object(o, "payload")["target_ids"] == ["army-alpha:two"]
            )
        _select(server, session_id, pending=pending, option_id=_field_string(option, "option_id"))
    raise AssertionError("The second native Charge Move was not issued.")


def test_http_optional_charge_decline_and_witnessed_move_stay_distinct() -> None:
    server, session_id = _window_server(
        CHARGE_MOVE_WINDOW, PLAYER_B, native_combat_config(first_player=PLAYER_A)
    )
    request_id, declined, witnessed = _charge_payloads(server, session_id)
    unit_id = _field_string(witnessed, "unit_instance_id")
    rejected: tuple[tuple[JsonValue, int, str], ...] = (
        ({**declined, "witness": witnessed["witness"]}, 422, "proposal_invalid"),
        ({k: v for k, v in witnessed.items() if k != "witness"}, 422, "proposal_invalid"),
        ({**declined, "witness": None}, 400, "canonical_schema_invalid"),
        ({**declined, "charge_target_unit_instance_ids": None}, 400, "canonical_schema_invalid"),
        (stratagem_decline_payload(), 422, "proposal_invalid"),
    )
    for payload, status_code, code in rejected:
        _assert_rejected(
            server,
            session_id,
            actor=PLAYER_B,
            request_id=request_id,
            payload=validate_json_value(payload),
            status_code=status_code,
            code=code,
        )

    battlefield = _battlefield(server, session_id)
    events = _event_count(server, session_id)
    _accepted(
        _submit(
            server,
            session_id,
            actor=PLAYER_B,
            request_id=request_id,
            payload=validate_json_value(declined),
            command_id="http-charge-decline",
        )
    )
    declined_events = _event_types_since(server, session_id, events)
    assert declined_events.count("charge_move_declined") == 1
    assert "charge_move_completed" not in declined_events
    assert _battlefield(server, session_id) == battlefield
    assert not _charge_fights_first(server, session_id, unit_id)
    following = _pending_decision(server, session_id=session_id, player_id=PLAYER_B)
    assert following["decision_type"] == "select_charging_unit"
    assert unit_id not in {
        _field_string(_json_object(option), "option_id")
        for option in _field_list(following, "options")
    }

    pending = _advance_to_next_charge_move(server, session_id)
    request_id, _, witnessed = _charge_payloads(server, session_id)
    assert request_id == _field_string(pending, "request_id")
    control_unit = _field_string(witnessed, "unit_instance_id")
    assert control_unit != unit_id
    events = _event_count(server, session_id)
    _accepted(
        _submit(
            server,
            session_id,
            actor=PLAYER_B,
            request_id=request_id,
            payload=validate_json_value(witnessed),
            command_id="http-charge-witnessed-move",
        )
    )
    moved_events = _event_types_since(server, session_id, events)
    assert moved_events.count("charge_move_completed") == 1
    assert "charge_move_declined" not in moved_events
    assert _charge_fights_first(server, session_id, control_unit)
    _assert_replay_and_restore(server, session_id)


def _stratagem_request(
    server: AdapterGameServer, session_id: str, *, actor: str, stratagem_id: str
) -> tuple[str, StratagemTargetProposal]:
    pending = _pending_decision(server, session_id=session_id, player_id=actor)
    assert pending["decision_type"] == "submit_stratagem_target_proposal"
    payload = _field_object(pending, "payload")
    assert payload["declinable"] is True
    proposal = StratagemTargetProposal.from_payload(
        cast(StratagemTargetProposalPayload, payload["proposal_request"])
    )
    assert proposal.stratagem_id == stratagem_id
    return _field_string(pending, "request_id"), proposal


def _nested(proposal: StratagemTargetProposal, unit_id: str, player: str) -> JsonValue:
    bound = proposal.with_binding(
        StratagemTargetBinding(
            target_kind=StratagemTargetKind.FRIENDLY_UNIT,
            target_player_id=player,
            target_unit_instance_id=unit_id,
        )
    )
    return validate_json_value({"proposal": bound.to_payload()})


@pytest.mark.parametrize(
    ("window", "ranged", "reactor", "target", "cost", "accepted_next", "declined_next"),
    [
        (
            FIRE_OVERWATCH_WINDOW,
            True,
            PLAYER_A,
            "army-alpha:one",
            1,
            ("submit_shooting_declaration", PLAYER_A),
            ("select_shooting_unit", PLAYER_B),
        ),
        (
            COUNTEROFFENSIVE_WINDOW,
            False,
            PLAYER_A,
            "army-alpha:one",
            2,
            ("submit_stratagem_target_proposal", PLAYER_A),
            ("select_fight_activation", PLAYER_B),
        ),
    ],
)
@pytest.mark.parametrize("accept", [False, True])
def test_http_parameterized_stratagem_window_decline_and_nested_target(
    window: str,
    ranged: bool,
    reactor: str,
    target: str,
    cost: int,
    accepted_next: tuple[str, str],
    declined_next: tuple[str, str],
    accept: bool,
) -> None:
    config = (
        ranged_native_combat_config(first_player=PLAYER_A)
        if ranged
        else native_combat_config(first_player=PLAYER_A)
    )
    server, session_id = _window_server(window, reactor, config)
    request_id, proposal = _stratagem_request(
        server, session_id, actor=reactor, stratagem_id=window
    )
    other = PLAYER_A if reactor == PLAYER_B else PLAYER_B
    nested = _nested(proposal, target, reactor)
    nested_payload = _field_object(_json_object(nested), "proposal")
    flat = {
        **nested_payload,
        "request_id": request_id,
        "decision_type": "submit_stratagem_target_proposal",
        "actor_id": reactor,
    }
    wrong_target = "army-alpha:one" if reactor == PLAYER_B else "army-beta:one"
    rejected: tuple[tuple[str, JsonValue, int, str], ...] = (
        (other, stratagem_decline_payload(), 403, "access_denied"),
        (
            reactor,
            {**_json_object(stratagem_decline_payload()), **_json_object(nested)},
            400,
            "canonical_schema_invalid",
        ),
        (
            reactor,
            {"proposal": {**nested_payload, "request_id": request_id}},
            400,
            "canonical_schema_invalid",
        ),
        (
            reactor,
            {"proposal": {**nested_payload, "target_binding": None}},
            400,
            "canonical_schema_invalid",
        ),
        (
            reactor,
            {"submission_kind": "decline_stratagem_window", "extra": True},
            400,
            "canonical_schema_invalid",
        ),
        (reactor, flat, 422, "proposal_invalid"),
        (reactor, _nested(proposal, wrong_target, reactor), 422, "proposal_invalid"),
    )
    for actor, payload, status_code, code in rejected:
        _assert_rejected(
            server,
            session_id,
            actor=actor,
            request_id=request_id,
            payload=validate_json_value(payload),
            status_code=status_code,
            code=code,
        )

    state = _live_state(server, session_id)
    reactor_cp = state.command_point_total(reactor)
    other_cp = state.command_point_total(other)
    uses = len(state.stratagem_use_records)
    events = _event_count(server, session_id)
    records = len(_live(server, session_id).lifecycle.decision_controller.records)
    _accepted(
        _submit(
            server,
            session_id,
            actor=reactor,
            request_id=request_id,
            payload=nested if accept else stratagem_decline_payload(),
            command_id=f"http-{window}-{'accept' if accept else 'decline'}",
        )
    )
    new_events = _event_types_since(server, session_id, events)
    state = _live_state(server, session_id)
    assert state.command_point_total(other) == other_cp
    assert len(_live(server, session_id).lifecycle.decision_controller.records) > records
    if accept:
        assert state.command_point_total(reactor) == reactor_cp - cost
        assert len(state.stratagem_use_records) == uses + 1
        use = state.stratagem_use_records[-1]
        assert (use.stratagem_id, use.command_point_cost) == (window, cost)
        assert use.targeted_unit_instance_ids == (target,)
        assert new_events.count("stratagem_used") == 1
        assert "stratagem_window_declined" not in new_events
        expected_kind, expected_actor = accepted_next
    else:
        assert state.command_point_total(reactor) == reactor_cp
        assert len(state.stratagem_use_records) == uses
        assert new_events.count("stratagem_window_declined") == 1
        assert "stratagem_used" not in new_events
        expected_kind, expected_actor = declined_next
    following = _pending_decision(server, session_id=session_id, player_id=expected_actor)
    assert (following["decision_type"], following["actor_id"]) == (expected_kind, expected_actor)
    if accept and window == FIRE_OVERWATCH_WINDOW:
        _assert_rejected(
            server,
            session_id,
            actor=reactor,
            request_id=_field_string(following, "request_id"),
            payload=stratagem_decline_payload(),
            status_code=422,
            code="proposal_invalid",
        )
    _assert_replay_and_restore(server, session_id)
