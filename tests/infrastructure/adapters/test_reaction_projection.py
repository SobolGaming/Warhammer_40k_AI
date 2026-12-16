"""Only the queue's continuation token is private, regardless of its contents."""

import pytest

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.redaction import viewer_event_records
from warhammer40k_core.adapters.viewer_identity import ViewerIdentityError
from warhammer40k_core.engine.event_log import EventLog, canonical_json


def test_reaction_projection_keeps_other_fields_and_rejects_unknown_authority() -> None:
    log = EventLog()
    log.append(
        "reaction_parent_resumed",
        {
            "resume_token": "plain-continuation",
            "parent_step": "move_units",
            "decision_record": {
                "request": {"payload": {"parent": {"resume_token": "plain-continuation"}}}
            },
        },
    )
    before = canonical_json(log.records[0].payload)
    viewer = ViewerContext.for_player("player-b")
    (visible,) = viewer_event_records(event_log=log, viewer=viewer)
    assert visible["payload"] == {
        "parent_step": "move_units",
        "decision_record": {"request": {"payload": {"parent": {}}}},
    }
    assert canonical_json(log.records[0].payload) == before

    log.append("reaction_parent_resumed", {"other_resume_token": "resume:event-000001"})
    with pytest.raises(ViewerIdentityError, match="undeclared authoritative identity field"):
        viewer_event_records(event_log=log, viewer=viewer)
