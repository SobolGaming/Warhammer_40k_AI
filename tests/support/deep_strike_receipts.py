"""Deep Strike provenance must be bound to the original physical components."""

from copy import deepcopy

import pytest
from tests.support.section02_consumers import payload_object, payload_text

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleError


def assert_deep_strike_receipt(session: LocalGameSession, group_id: str) -> None:
    saved = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(deepcopy(saved)).to_payload() == saved
    option = "declare_deep_strike:" + group_id
    for drop in (True, False):
        # Keep the offer, answer and both event mirrors consistent with each other.
        tampered = deepcopy(saved)
        history = tampered["decisions"]
        (row,) = [r for r in history["records"] if r["result"]["selected_option_id"] == option]
        request, result = row["request"], row["result"]
        (offered,) = [o for o in request["options"] if o["option_id"] == option]
        selected = payload_object(result["payload"])
        ids = selected["source_ids"]
        assert isinstance(ids, list)
        assert len(ids) > 1
        sources = [payload_text(source) for source in ids]
        assert sources == sorted(set(sources))
        # Preserve canonical ordering so this probes source authority, not formatting.
        changed = sources[1:] if drop else sorted([*sources, "unrelated:datasheet"])
        for body in (selected, payload_object(offered["payload"])):
            body["source_ids"] = validate_json_value(changed)
        recorded = history["event_log"]
        (issued,) = [
            e
            for e in recorded
            if e["event_type"] == "decision_requested"
            and payload_object(e["payload"])["request_id"] == request["request_id"]
        ]
        (accepted,) = [
            e
            for e in recorded
            if e["event_type"] == "decision_recorded"
            and payload_object(e["payload"])["record_id"] == row["record_id"]
        ]
        issued["payload"] = validate_json_value(request)
        accepted["payload"] = validate_json_value(row)
        assert issued["payload"] == request
        assert accepted["payload"] == row
        with pytest.raises(
            GameLifecycleError, match="Initial reserve declaration evidence drift: Deep Strike"
        ):
            GameLifecycle.from_payload(tampered)
    assert session.lifecycle.to_payload() == saved
