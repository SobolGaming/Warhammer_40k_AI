"""Trigger advancement must observe new casualties and nested history edits."""

import pytest

from tests.destruction_occurrence_fixture_helpers import destroy_rule_model_for_fixture
from tests.phase15a_charge_declaration_helpers import charge_lifecycle, compact_test_unit_poses
from warhammer40k_core.engine.event_log import EventLog
from warhammer40k_core.engine.model_destruction_triggers import (
    advance_model_destruction_triggers,
    recorded_model_destruction_occurrences,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_trigger_runtime import validate_rule_trigger_history
from warhammer40k_core.engine.rule_trigger_state import rule_trigger_history
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedHookRegistry
from warhammer40k_core.geometry.pose import Pose


def test_trigger_history_refreshes_between_advances_and_after_nested_mutation() -> None:
    life, units = charge_lifecycle(
        game_id="trigger-history-refresh",
        alpha_unit_ids=("source",),
        enemy_model_poses=compact_test_unit_poses(origin=Pose.at(10, 26), model_count=5),
    )
    state = life.state
    assert state is not None
    decisions = life.decision_controller
    registry = UnitDestroyedHookRegistry.empty()
    for model in units["enemy"].own_models[-2:]:
        destroy_rule_model_for_fixture(
            state=state,
            decisions=decisions,
            model_id=model.model_instance_id,
            destroying_player_id="player-a",
            source_unit_id=None,
            source_model_id=None,
        )
    pending = rule_trigger_history(decisions).ready()
    assert len(pending) == 2
    assert (
        advance_model_destruction_triggers(state=state, decisions=decisions, registry=registry)
        is None
    )
    completed = rule_trigger_history(decisions)
    assert not completed.ready()
    assert (
        completed.completed
        == recorded_model_destruction_occurrences(decisions)
        == tuple(trigger.trigger_id for trigger in pending)
    )
    validate_rule_trigger_history(state=state, decisions=decisions)
    original = EventLog.from_payload(decisions.event_log.to_payload())
    assert (
        advance_model_destruction_triggers(state=state, decisions=decisions, registry=registry)
        is None
    )
    assert decisions.event_log.records == original.records
    event = next(e for e in decisions.event_log.records if e.event_type == "rule_trigger_observed")
    assert isinstance(event.payload, dict)
    event.payload["trigger_id"] = "drift"
    with pytest.raises(GameLifecycleError, match="identity drift"):
        validate_rule_trigger_history(state=state, decisions=decisions)
    with pytest.raises(GameLifecycleError, match="identity drift"):
        advance_model_destruction_triggers(state=state, decisions=decisions, registry=registry)
    decisions.event_log.replace_records(original.records)
    assert rule_trigger_history(decisions) == completed
    validate_rule_trigger_history(state=state, decisions=decisions)
