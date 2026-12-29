from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine import objective_control_record_authority as _ocra
from warhammer40k_core.engine import primary_mission_action_integrity as _pmai
from warhammer40k_core.engine import primary_mission_boundary_checkpoint as _pmbc
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import canonical_json
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_mission_action_interruptions import (
    validate_mission_action_movement_history,
)
from warhammer40k_core.engine.primary_scoring_boundary_lifecycle import (
    validate_pending_primary_scoring_boundary_restore_authority,
)
from warhammer40k_core.engine.primary_scoring_state_evidence_integrity import (
    validate_primary_scoring_position_event_authority,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.runtime_rule_ir_authority import (
    runtime_rule_ir_authority_index_from_bundle,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
    from warhammer40k_core.engine.game_state import GameState


def _waiting_for_cleanup(state: GameState, decisions: DecisionController) -> bool:
    from warhammer40k_core.engine.coherency_cleanup_decisions import (
        SELECT_COHERENCY_CASUALTY_DECISION_TYPE,
        next_coherency_request,
    )

    pending = decisions.queue.pending_requests
    if len(pending) != 1 or pending[0].decision_type != SELECT_COHERENCY_CASUALTY_DECISION_TYPE:
        return False
    # Turn actions expire before the first casualty and before a completed
    # cleanup record exists. Authenticate the choice against the live board.
    events = decisions.event_log.records
    expected = next_coherency_request(state=state)
    if (
        expected is None
        or expected.history_token() != pending[0].history_token()
        or not events
        or events[-1].event_type != "decision_requested"
        or canonical_json(events[-1].payload) != expected.history_token()
    ):
        raise GameLifecycleError("Pending coherency cleanup issuance drifted.")
    return True


def validate_primary_mission_restore_integrity(
    *,
    state: GameState,
    decisions: DecisionController,
    runtime_modifier_registry: RuntimeModifierRegistry,
    runtime_content_bundle: RuntimeContentBundle | None,
) -> None:
    """Run the source-aware Primary Action, boundary, and scoring restore graph."""
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Primary mission restore integrity requires GameState.")
    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Primary mission restore integrity requires DecisionController.")
    if type(runtime_modifier_registry) is not RuntimeModifierRegistry:
        raise GameLifecycleError(
            "Primary mission restore integrity requires RuntimeModifierRegistry."
        )
    if (
        runtime_content_bundle is not None
        and type(runtime_content_bundle) is not RuntimeContentBundle
    ):
        raise GameLifecycleError("Primary mission restore integrity bundle is invalid.")

    event_records = decisions.event_log.records
    decision_records = decisions.records
    rule_ir_authority_index = (
        None
        if runtime_content_bundle is None
        else runtime_rule_ir_authority_index_from_bundle(runtime_content_bundle)
    )
    faction_rule_execution_registry = (
        None
        if runtime_content_bundle is None
        else runtime_content_bundle.faction_rule_execution_registry
    )
    runtime_content_activation = (
        None if runtime_content_bundle is None else runtime_content_bundle.activation
    )
    # Authenticate the outstanding casualty once, before checking historical
    # action requests and objective snapshots against the same movement cutoff.
    cleanup_pending = _waiting_for_cleanup(state, decisions)
    _pmai.validate_primary_mission_action_integrity(
        cleanup_pending=cleanup_pending,
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        rule_ir_authority_index=rule_ir_authority_index,
        faction_rule_execution_registry=faction_rule_execution_registry,
        runtime_content_activation=runtime_content_activation,
    )
    validate_mission_action_movement_history(state=state, event_records=event_records)
    _pmbc.validate_primary_mission_boundary_checkpoint_source_registry(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        pending_decision_requests=decisions.queue.pending_requests,
        runtime_modifier_registry=runtime_modifier_registry,
        rule_ir_authority_index=rule_ir_authority_index,
        faction_rule_execution_registry=faction_rule_execution_registry,
        runtime_content_activation=runtime_content_activation,
    )
    _ocra.validate_objective_control_record_authority_lifecycle_integrity(
        cleanup_pending=cleanup_pending,
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        runtime_modifier_registry=runtime_modifier_registry,
        phase_end_objective_control_hook_registry=(
            None
            if runtime_content_bundle is None
            else runtime_content_bundle.phase_end_objective_control_hook_registry
        ),
        rule_ir_authority_index=rule_ir_authority_index,
        faction_rule_execution_registry=faction_rule_execution_registry,
        runtime_content_activation=runtime_content_activation,
    )
    validate_pending_primary_scoring_boundary_restore_authority(
        state=state,
        event_records=event_records,
        pending_decision_requests=decisions.queue.pending_requests,
    )
    validate_primary_scoring_position_event_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        runtime_modifier_registry=runtime_modifier_registry,
        rule_ir_authority_index=rule_ir_authority_index,
        faction_rule_execution_registry=faction_rule_execution_registry,
        runtime_content_activation=runtime_content_activation,
    )
    from warhammer40k_core.engine.secondary_rule_ir_scoring_authority import (
        validate_secondary_generic_rule_ir_restore_authority,
    )

    validate_secondary_generic_rule_ir_restore_authority(
        state=state,
        event_records=event_records,
        rule_ir_authority_index=rule_ir_authority_index,
    )


__all__ = ("validate_primary_mission_restore_integrity",)
