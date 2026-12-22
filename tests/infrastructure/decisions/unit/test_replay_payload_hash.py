"""Public replay hashes must preserve canonical bytes and revalidate mutable inputs."""

import hashlib
import json

import pytest

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.setup_smoke import canonical_setup_prebattle_smoke_config
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.event_log import EventLogError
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
