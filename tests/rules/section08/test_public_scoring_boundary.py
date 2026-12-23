"""Join each public primary score to that viewer's Command-end control record."""

import json

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section08_native_mission import (
    assert_native_command_outcome,
    native_command_scene,
)
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.event_stream import EventStreamCursor
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.replay import ReplayRunner, replay_event_log_hash


def test_restored_primary_score_uses_each_viewers_command_boundary(
    faction_definitions: Section02Definitions,
) -> None:
    session = native_command_scene(faction_definitions, active="owner", reverse=False).session
    session.advance_until_decision_or_terminal()
    offer = session.view(viewer_player_id="owner")["pending_decision"]
    assert offer is not None
    assert offer["actor_id"] == "owner"
    assert offer["decision_type"] == "resolve_sequencing_order"
    assert len(offer["options"]) == 2
    session.submit_viewer_option(
        viewer=ViewerContext.for_player("owner"),
        request_id=offer["request_id"],
        option_id=offer["options"][0]["option_id"],
        result_id="command-boundary-score",
    )
    assert_native_command_outcome(session, active="owner")
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(json.loads(json.dumps(saved)))
    assert restored.to_persistence_payload() == saved
    state = restored.lifecycle.state
    assert state is not None
    (score,) = state.victory_point_ledger_for_player("owner").transactions
    assert isinstance(score.metadata, dict)
    (control,) = (
        record
        for record in state.objective_control_records
        if record.phase == "command" and record.timing == "phase_end"
    )
    assert control.record_id == score.metadata["objective_control_record_id"]
    assert control.battle_round == score.battle_round == 2
    assert control.active_player_id == score.player_id == "owner"
    aliases: set[str] = set()
    for viewer in state.player_ids:
        view = restored.view(viewer_player_id=viewer)
        assert view == session.view(viewer_player_id=viewer)
        delta = restored.events_since(EventStreamCursor(), viewer_player_id=viewer)
        assert delta == session.events_since(EventStreamCursor(), viewer_player_id=viewer)
        (boundary,) = (
            event["payload"]
            for event in delta["events"]
            if event["event_type"] == "end_boundary_objective_control_determined"
        )
        assert isinstance(boundary, dict)
        assert boundary["phase"] == "command"
        assert boundary["battle_round"] == 2
        ids = boundary["record_ids"]
        assert isinstance(ids, list)
        (alias,) = ids
        assert isinstance(alias, str)
        assert alias.startswith("view-record-")
        assert alias != control.record_id
        aliases.add(alias)
        (ledger,) = (
            row
            for row in view["public_victory_point_ledgers"]
            if isinstance(row, dict) and row["player_id"] == "owner"
        )
        assert ledger["victory_points"] == 5
        transactions = ledger["transactions"]
        assert isinstance(transactions, list)
        (public,) = transactions
        assert isinstance(public, dict)
        assert public["hidden"] is False
        assert public["player_id"] == score.player_id
        assert public["amount"] == score.amount == 5
        assert public["source_kind"] == "primary"
        assert public["source_id"] == score.source_id
        assert public["scoring_timing"] == control.timing
        assert public["phase"] == control.phase
        assert public["battle_round"] == control.battle_round
        metadata = public["metadata"]
        assert isinstance(metadata, dict)
        assert metadata["controlled_objective_ids"] == score.metadata["controlled_objective_ids"]
        assert metadata["objective_control_record_id"] == alias
    assert len(aliases) == 2
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="public-score")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == restored.decision_record_count() > 0
    assert replay.final_event_log_hash == replay_event_log_hash(restored.lifecycle)
