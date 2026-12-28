"""Pending formation options must still come from the authoritative muster."""

from copy import deepcopy

import pytest
from tests.support.section02_consumers import payload_object

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleError


def assert_reserve_offer_bound(
    session: LocalGameSession, option: str, *, prior: DecisionRequest | None = None
) -> None:
    saved = session.lifecycle.to_payload()
    assert GameLifecycle.from_payload(deepcopy(saved)).to_payload() == saved
    faults = ("source", "privacy", "event", "duplicate") if prior is None else ("price",)
    for drift in faults:
        changed = deepcopy(saved)
        decisions = changed["decisions"]
        (request,) = decisions["queue"]["pending_requests"]
        assert request["decision_type"] == "select_reserve_declaration"
        (event,) = [
            e
            for e in decisions["event_log"]
            if e["event_type"] == "decision_requested" and e["payload"] == request
        ]
        (offered,) = [o for o in request["options"] if o["option_id"] == option]
        body = payload_object(offered["payload"])
        assert body["source_ids"]
        if drift == "duplicate":
            # A correct last event must not hide a conflicting earlier public copy.
            extra = deepcopy(event)
            extra["event_id"] = f"event-{len(decisions['event_log']) + 1:06d}"
            decisions["event_log"].append(extra)
            payload_object(payload_object(event["payload"])["payload"])["secret"] = False
            assert extra["payload"] == request
        elif drift == "event":
            payload_object(event["payload"])["actor_id"] = "unrelated:player"
        else:
            if prior is not None:
                offered["payload"] = deepcopy(prior.option_by_id(option).payload)
            elif drift == "privacy":
                payload_object(request["payload"])["secret"] = False
            else:
                body["source_ids"] = ["unrelated:datasheet"]
            event["payload"] = validate_json_value(request)
            assert event["payload"] == request
        with pytest.raises(GameLifecycleError, match="Pending reserve declaration"):
            GameLifecycle.from_payload(changed)
        assert session.lifecycle.to_payload() == saved
