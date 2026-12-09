"""Finalize an attributed mortal-wound casualty that has no battlefield placement."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_historical_events import (
    record_new_primary_battlefield_departure_events,
    record_new_primary_unit_destruction_events,
)
from warhammer40k_core.engine.primary_unit_destruction_tracking import (
    record_primary_destroyed_model_departures,
    record_primary_unit_destructions_for_destroyed_models,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from warhammer40k_core.engine.damage_allocation import (
        DamageApplication,
        MortalWoundApplicationProgress,
    )
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

UNPLACED_RULE_CASUALTY_EVENT = "unplaced_rule_model_destroyed"


def unplaced_rule_mortal_wound_casualty_payload(
    *,
    progress: MortalWoundApplicationProgress,
    evidence: MortalWoundDestructionEvidence,
    damage: DamageApplication,
) -> dict[str, JsonValue]:
    return {
        "application_id": progress.application_id,
        "source_rule_id": progress.source_rule_id,
        "target_unit_instance_id": progress.target_unit_instance_id,
        "model_instance_id": damage.model_instance_id,
        "phase": evidence.parent_battle_phase.value,
        "damage_application": validate_json_value(damage.to_payload()),
        "attribution": validate_json_value(evidence.destruction_attribution.to_payload()),
    }


def finalize_unplaced_rule_mortal_wound_casualty(
    *,
    state: GameState,
    decisions: DecisionController,
    progress: MortalWoundApplicationProgress,
    evidence: MortalWoundDestructionEvidence,
    damage: DamageApplication,
) -> None:
    lineage = progress.target_lineage
    battlefield = state.battlefield_state
    model_id = damage.model_instance_id
    if (
        lineage is None
        or not lineage.is_unplaced_rule
        or battlefield is None
        or state.active_player_id is None
        or state.current_battle_phase is not evidence.parent_battle_phase
        or damage.target_unit_instance_id != progress.target_unit_instance_id
        or progress.priority_model_ids != (model_id,)
        or not damage.destroyed
        or model_by_id(state=state, model_instance_id=model_id).is_alive
        or battlefield.model_placement_or_none(model_id) is not None
        or model_id not in battlefield.removed_model_ids
    ):
        raise GameLifecycleError("Unplaced rule casualty does not match its resolved damage.")
    lineage.assert_contains_model(state=state, model_instance_id=model_id)
    evidence.validate_for_state(state)
    _complete_unarrived_reserve_casualty(state=state, progress=progress)
    event = decisions.event_log.append(
        UNPLACED_RULE_CASUALTY_EVENT,
        {
            **unplaced_rule_mortal_wound_casualty_payload(
                progress=progress,
                evidence=evidence,
                damage=damage,
            ),
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": state.active_player_id,
        },
    )
    source_id = f"core-rules:primary-unit-destruction-tracking:{event.event_id}"
    departure_ids = tuple(row.departure_id for row in state.primary_battlefield_departure_states)
    destruction_ids = tuple(row.destruction_id for row in state.primary_unit_destruction_states)
    record_primary_destroyed_model_departures(
        state=state,
        destroyed_model_instance_ids=(model_id,),
        source_id=source_id,
        occurrence_id=event.event_id,
        fully_departed_component_unit_instance_ids=(),
    )
    record_primary_unit_destructions_for_destroyed_models(
        state=state,
        destroyed_model_instance_ids=(model_id,),
        destruction_attribution=evidence.destruction_attribution,
        source_model_destroyed_event_id=event.event_id,
        source_rules_unit_objective_proximity_witness=None,
        destroyed_rules_unit_objective_proximity_witness=None,
        unattributed_cause=None,
        source_mutation_id=None,
        left_battlefield=False,
        source_id=source_id,
    )
    record_new_primary_battlefield_departure_events(
        state=state,
        event_log=decisions.event_log,
        departure_ids_before=departure_ids,
    )
    record_new_primary_unit_destruction_events(
        state=state,
        event_log=decisions.event_log,
        destruction_ids_before=destruction_ids,
    )


def _complete_unarrived_reserve_casualty(
    *, state: GameState, progress: MortalWoundApplicationProgress
) -> None:
    # Wound mutation reconciles dead passengers against the carrier and its reserve route.
    reserve = state.reserve_state_for_unit(progress.target_unit_instance_id)
    if reserve is None or not reserve.is_unarrived:
        return
    if rules_unit_view_by_id(state=state, unit_instance_id=reserve.unit_instance_id).alive_models():
        return
    state.replace_reserve_state(reserve.mark_destroyed(battle_round=state.battle_round))
    if state.transport_cargo_state_for_transport(reserve.unit_instance_id) is not None:
        state.remove_transport_cargo_state(reserve.unit_instance_id)
