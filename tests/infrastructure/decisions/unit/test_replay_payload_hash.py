"""Public replay hashes must preserve canonical bytes and revalidate mutable inputs."""

import hashlib
import json

import pytest

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.setup_smoke import canonical_setup_prebattle_smoke_config
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.event_log import EventLog, EventLogError, EventRecord
from warhammer40k_core.engine.replay import (
    ReplayDiagnosticCode,
    ReplayRunner,
    decision_request_payload_hash,
    replay_event_log_hash,
)


def _digest(value: object) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def test_request_hash_revalidates_nested_input() -> None:
    request = DecisionRequest(
        request_id="request-1",
        decision_type="select",
        actor_id="player-a",
        payload={"z": [None, True, -0.0], "a": "é"},
        options=(DecisionOption(option_id="first", label="First"),),
    )
    initial = decision_request_payload_hash(request)
    assert initial == _digest(request.payload)
    assert isinstance(request.payload, dict)
    values = request.payload["z"]
    assert isinstance(values, list)
    values.append(1)
    assert initial != decision_request_payload_hash(request) == _digest(request.payload)
    values.append(float("nan"))
    with pytest.raises(EventLogError, match="finite"):
        decision_request_payload_hash(request)
    values[-1] = "<object object at 0x12345678>"
    with pytest.raises(EventLogError, match="object reprs"):
        decision_request_payload_hash(request)


def test_replay_event_hashes_identify_both_sides_of_drift() -> None:
    session = LocalGameSession()
    session.start(canonical_setup_prebattle_smoke_config(game_id="hash-control"))
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    session.submit_option(
        request_id=request.request_id, option_id=request.options[0].option_id, result_id="first"
    )
    runner = ReplayRunner.from_payload(session.replay_artifact(artifact_id="hash-control"))
    result = runner.run()
    assert result.reproduced_exactly
    assert result.reproduced_decision_count == 1
    assert result.final_event_log_hash == replay_event_log_hash(session.lifecycle)
    assert result.final_event_log_hash == _digest(
        session.lifecycle.decision_controller.event_log.to_payload()
    )
    records = runner.artifact.event_records
    original = _digest([record.to_payload() for record in records])
    tail = records[-1].payload
    assert isinstance(tail, dict)
    tail["drift"] = True
    altered = _digest([record.to_payload() for record in records])
    assert altered != original
    drift = runner.run()
    assert not drift.reproduced_exactly
    (diagnostic,) = drift.diagnostics
    assert diagnostic.diagnostic_code is ReplayDiagnosticCode.EVENT_STREAM_DRIFT
    assert diagnostic.expected == {"event_stream_hash": altered}
    assert diagnostic.actual == {"event_stream_hash": original}


def test_append_isolates_payload_and_preserves_history_on_restore() -> None:
    log = EventLog()
    nested = [1, 2]
    event = log.append("example", {"items": (nested, "<legal>", "é")})
    nested.append(3)
    expected = EventRecord("event-000001", "example", {"items": [[1, 2], "<legal>", "é"]})
    assert event == expected
    restored = EventLog.from_payload(log.to_payload())
    assert restored.records == (expected,)
    assert restored.records[0].history_token() == expected.history_token()
    assert isinstance(event.payload, dict)
    event.payload.clear()
    assert restored.records == (expected,)


def test_append_rejects_bad_payload_before_bad_type_without_consuming_id() -> None:
    log = EventLog()
    for kind in ("example", " "):
        with pytest.raises(EventLogError, match="must be finite"):
            log.append(kind, {"items": ([float("nan")],)})
        with pytest.raises(EventLogError, match="object reprs"):
            log.append(kind, {"items": ["prefix <Thing object at 0xAbC>"]})
        with pytest.raises(EventLogError, match="keys must not contain"):
            log.append(kind, {"<Thing object at 0xAbC>": 1})
    with pytest.raises(EventLogError, match="event_type must not be empty"):
        log.append(" ", {})
    assert log.records == ()
    assert log.append("example", {}).event_id == "event-000001"
