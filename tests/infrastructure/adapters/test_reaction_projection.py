"""Only the queue's continuation token is private, regardless of its contents."""

import pytest

from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.redaction import viewer_event_records, viewer_identity_map
from warhammer40k_core.adapters.viewer_identity import ViewerIdentityError
from warhammer40k_core.engine.event_log import EventLog, canonical_json
from warhammer40k_core.engine.phase import GameLifecycleError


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


def test_reaction_history_aliases_are_viewer_local_and_detached() -> None:
    log = EventLog()
    log.append("rule_trigger_observed", {"message": "omitted"})
    log.append(
        "reaction_parent_resumed",
        {
            "secret": True,
            "visibility_source": "core_ability_instance",
            "player_id": "player-a",
            "resume_token": "private",
            "message": "owner only",
        },
    )
    log.append(
        "reaction_parent_resumed",
        {"message": "see event-000004", "sequence_number": 3, "resume_token": "private"},
    )
    log.append("reaction_parent_resumed", {"sequence_number": 4})
    owner = ViewerContext.for_player("player-a")
    opponent = ViewerContext.for_player("player-b")
    for viewer, count in ((opponent, 2), (owner, 3), (opponent, 2)):
        records = viewer_event_records(event_log=log, viewer=viewer)
        assert len(records) == count
        assert ("owner only" in canonical_json(records)) == (viewer == owner)
        assert "private" not in canonical_json(records)
        link, target = records[-2:]
        assert link["payload"] == {
            "message": f"see {target['event_id']}",
            "sequence_number": count - 1,
        }
        assert target["payload"] == {"sequence_number": count}
        assert target["event_id"].startswith("view-event-")
        assert isinstance(link["payload"], dict)
        link["payload"]["message"] = "mutation"
    log.append("reaction_parent_resumed", {"message": "new"})
    assert len(viewer_event_records(event_log=log, viewer=opponent)) == 3
    assert "mutation" not in canonical_json(viewer_event_records(event_log=log, viewer=owner))


def test_reaction_history_rejects_a_sequence_before_it_is_bound() -> None:
    log = EventLog()
    log.append("reaction_parent_resumed", {"sequence_number": 2})
    log.append("reaction_parent_resumed", {"sequence_number": 2})
    viewer = ViewerContext.for_player("player-a")
    with pytest.raises(GameLifecycleError, match="no authoritative history binding"):
        viewer_event_records(event_log=log, viewer=viewer)
    with pytest.raises(GameLifecycleError, match="no authoritative history binding"):
        viewer_identity_map(event_log=log, viewer=viewer)
