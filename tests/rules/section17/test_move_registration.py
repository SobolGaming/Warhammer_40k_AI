"""Move-completion registrations are roster-scoped, including on restore."""

import pytest

from tests.action_battle_shock_helpers import walker_movement_session
from tests.action_movement_interruption_helpers import action_opportunity_session
from warhammer40k_core.engine.faction_content.unit_move_completed import (
    move_completion_rule_registry,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_trigger_runtime import validate_rule_trigger_history


@pytest.mark.parametrize("walker", [False, True])
def test_only_materialized_rules_register(walker: bool) -> None:
    session, _ = (
        walker_movement_session(selected=False, game_id="order110-walker-0")
        if walker
        else action_opportunity_session()
    )
    state = session.lifecycle.state
    assert state is not None
    registry = move_completion_rule_registry(tuple(state.army_definitions))
    assert len(registry.bindings) == int(walker)
    if walker:
        persisted = session.to_persistence_payload()
        replayed = type(session).from_persistence_payload(persisted)
        assert replayed.to_persistence_payload() == persisted
        for viewer in state.player_ids:
            assert replayed.view(viewer_player_id=viewer) == session.view(viewer_player_id=viewer)
        snapshot = session.lifecycle.to_payload()
        restored = GameLifecycle.from_payload(snapshot)
        assert restored.to_payload() == snapshot
        decisions = restored.decision_controller
        row = next(
            event
            for event in decisions.event_log.records
            if event.event_type == "move_rule_candidates_observed"
        )
        assert isinstance(row.payload, dict)
        assert row.payload["participants"] == []
        assert row.payload["hook_ids"] == []
        row.payload["hook_ids"] = [registry.bindings[0].hook_id]
        assert restored.state is not None
        with pytest.raises(GameLifecycleError, match="provider identity drift"):
            validate_rule_trigger_history(state=restored.state, decisions=decisions)


def test_global_surveil_owner_dispatches_even_with_an_empty_capture() -> None:
    from dataclasses import replace

    from warhammer40k_core.engine.mission_action_policies import primary_mission_state_rule_for_id
    from warhammer40k_core.engine.move_completion_triggers import move_context_for_trigger
    from warhammer40k_core.engine.rule_trigger_state import RuleTriggerKind, rule_trigger_history
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry

    session, _ = walker_movement_session(selected=False, game_id="order110-walker-0")
    state = session.lifecycle.state
    assert state is not None
    decisions = session.lifecycle.decision_controller
    trigger = next(
        row
        for row in rule_trigger_history(decisions).observed
        if row.kind is RuleTriggerKind.MOVE_COMPLETION
    )
    context = move_context_for_trigger(
        state=state,
        decisions=decisions,
        trigger=trigger,
        runtime_modifiers=RuntimeModifierRegistry.empty(),
        ability_indexes={},
    )
    setup = state.mission_setup
    assert setup is not None
    rule = primary_mission_state_rule_for_id("surveil-remove-operation-markers-after-move")
    state.mission_setup = replace(
        setup,
        primary_mission_assignments=tuple(
            replace(assignment, primary_mission_id=rule.primary_mission_id)
            for assignment in setup.primary_mission_assignments
        ),
    )
    registry = move_completion_rule_registry(())
    assert registry.contextual is not None
    assert [binding.source_rule_id for binding in registry.contextual(context)] == [rule.source_id]
    assert registry.candidates_for(context) == ()
    # Invalid deferred marker evidence must reach its source validator even when
    # the observed participant list and the roster registry were both empty.
    decisions.event_log.append("genestealer_cults_cult_ambush_marker_placed", {})
    with pytest.raises(GameLifecycleError, match="marker placement event payload shape"):
        registry.candidates_for(context)
