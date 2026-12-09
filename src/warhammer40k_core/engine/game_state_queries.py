from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlTiming,
)
from warhammer40k_core.engine.objective_control_boundary_proposal import (
    commit_canonical_objective_control_proposal,
    objective_control_context_for_boundary,
    propose_canonical_objective_control_boundary,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.random_objective_control import (
    objective_control_boundary_scope,
    prepare_objective_control,
)
from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry
from warhammer40k_core.engine.transports import TransportCargoState

if TYPE_CHECKING:
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.engine.game_state import GameState

_validate_identifier = IdentifierValidator(GameLifecycleError)


def effective_opposing_player_ids(state: GameState) -> tuple[str, ...]:
    effective_active_player_id = state.effective_active_player_id()
    if effective_active_player_id is None:
        return ()
    return tuple(
        player_id for player_id in state.player_ids if player_id != effective_active_player_id
    )


def feel_no_pain_sources_for_model(
    *, state: GameState, model_instance_id: str
) -> tuple[FeelNoPainSource, ...]:
    from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
        stratagem_attack_feel_no_pain_sources,
    )

    model_id = _validate_identifier("model_instance_id", model_instance_id)
    innate = state.feel_no_pain_sources_by_model_id.get(model_id, ())
    grants = stratagem_attack_feel_no_pain_sources(state=state, model_instance_id=model_id)
    if not grants:
        return innate
    return tuple(sorted((*innate, *grants), key=lambda source: source.source_id))


def transport_cargo_state_for_embarked_unit(
    *,
    state: GameState,
    embarked_unit_instance_id: str,
) -> TransportCargoState | None:
    requested_unit_id = _validate_identifier(
        "embarked_unit_instance_id",
        embarked_unit_instance_id,
    )
    matches = tuple(
        cargo_state
        for cargo_state in state.transport_cargo_states
        if requested_unit_id in cargo_state.embarked_unit_instance_ids
    )
    if len(matches) > 1:
        raise GameLifecycleError(
            "Embarked unit cannot be present in multiple TransportCargoState records."
        )
    return None if not matches else matches[0]


def determine_current_phase_end_objective_control(
    *,
    state: GameState,
    decisions: DecisionController | None = None,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> ObjectiveControlRecord:
    if state.stage is not GameLifecycleStage.BATTLE:
        raise GameLifecycleError("End-boundary objective control requires battle stage.")
    if state.battle_phase_index is None:
        raise GameLifecycleError("End-boundary objective control requires a battle phase.")
    completed_phase = state.battle_phase_sequence[state.battle_phase_index]
    return state.record_objective_control_boundary(
        decisions=decisions,
        completed_phase=completed_phase,
        timing=ObjectiveControlTiming.PHASE_END,
        runtime_modifier_registry=runtime_modifier_registry,
    )


def record_objective_control_boundary(
    *,
    state: GameState,
    decisions: DecisionController | None = None,
    completed_phase: BattlePhase,
    timing: ObjectiveControlTiming,
    runtime_modifier_registry: RuntimeModifierRegistry | None,
) -> ObjectiveControlRecord:
    context = objective_control_context_for_boundary(
        state=state,
        completed_phase=completed_phase,
        timing=timing,
        runtime_modifier_registry=runtime_modifier_registry,
    )
    scope_id = objective_control_boundary_scope(context)
    if not any(record.record_id == scope_id for record in state.objective_control_records):
        prepare_objective_control(context, decisions=decisions, scope_id=scope_id)
    proposal = propose_canonical_objective_control_boundary(
        state=state,
        completed_phase=completed_phase,
        timing=timing,
        runtime_modifier_registry=runtime_modifier_registry,
    )
    return commit_canonical_objective_control_proposal(
        state=state,
        proposal=proposal,
        runtime_modifier_registry=runtime_modifier_registry,
    )
