"""Core 14.02: unit range and a positive-OC model are separate conditions."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlRecord,
    ObjectiveControlResult,
    ObjectiveControlTiming,
    model_objective_control_characteristic,
)
from warhammer40k_core.engine.objective_geometry import measure_rules_unit_to_objective
from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.profile_snapshot import profile_snapshot_from_json
from warhammer40k_core.engine.rules_units import (
    rules_unit_is_battle_shocked,
    rules_unit_view_by_id,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


@dataclass(frozen=True, slots=True)
class UnitObjectiveControl:
    player_id: str
    component_unit_ids: frozenset[str]
    has_positive_objective_control: bool

    def controls(self, result: ObjectiveControlResult) -> bool:
        return (
            result.controlled_by_player_id == self.player_id
            and self.has_positive_objective_control
            and self.within_range(result)
        )

    def within_range(self, result: ObjectiveControlResult) -> bool:
        return any(
            row.player_id == self.player_id and row.unit_instance_id in self.component_unit_ids
            for row in result.contributors
        )


def latest_completed_objective_control(state: GameState) -> ObjectiveControlRecord | None:
    """Return ownership established at the most recent completed boundary."""
    return next(
        (
            record
            for record in reversed(state.objective_control_records)
            if record.timing in {ObjectiveControlTiming.PHASE_END, ObjectiveControlTiming.TURN_END}
        ),
        None,
    )


def unit_within_controlled_objective_range(
    *, state: GameState, unit_instance_id: str, controlling_player_id: str
) -> bool:
    return any(
        controlled_objective_ids_in_range(
            state=state,
            unit_instance_id=unit_instance_id,
            controlling_player_id=controlling_player_id,
            require_unit_control=False,
        )
    )


def controlled_objective_ids_in_range(
    *,
    state: GameState,
    unit_instance_id: str,
    controlling_player_id: str,
    require_unit_control: bool,
) -> Iterator[str]:
    """Combine recorded ownership with the unit's current per-model geometry."""
    if state.mission_setup is None or state.battlefield_state is None:
        return
    record = latest_completed_objective_control(state)
    if record is None:
        return
    objective_ids = {
        row.objective_id
        for row in record.results
        if row.controlled_by_player_id == controlling_player_id
    }
    if not objective_ids:
        return
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if require_unit_control:
        # The same immutable checkpoint resolved all models, including OC modifiers.
        if unit.owner_player_id != controlling_player_id or rules_unit_is_battle_shocked(
            state=state, unit_instance_id=unit.unit_instance_id
        ):
            return
        control = boundary_unit_objective_control(
            state=state,
            record_id=record.record_id,
            player_id=controlling_player_id,
            unit_identity_ids=unit.component_unit_instance_ids,
            eligible_model_ids=frozenset(
                model.model_instance_id
                for model in unit.own_models
                if (model.is_alive or model.model_instance_id in unit.retained_model_ids)
                and state.battlefield_state.model_placement_or_none(model.model_instance_id)
                is not None
            ),
        )
        if not control.has_positive_objective_control:
            return
    scenario = battlefield_scenario_for_state(state=state)
    for objective in mission_objective_geometries(state):
        if objective.objective_id in objective_ids and any(
            measurement.within_control_range
            for measurement in measure_rules_unit_to_objective(
                scenario=scenario, rules_unit=unit, objective=objective
            )
        ):
            yield objective.objective_id


def current_unit_objective_control(
    *,
    state: GameState,
    unit_instance_id: str,
    runtime_modifier_registry: RuntimeModifierRegistry | None = None,
) -> UnitObjectiveControl:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    battlefield = state.battlefield_state
    if battlefield is None:
        raise GameLifecycleError("Unit objective control requires battlefield state.")
    shocked = rules_unit_is_battle_shocked(state=state, unit_instance_id=unit.unit_instance_id)
    return UnitObjectiveControl(
        player_id=unit.owner_player_id,
        component_unit_ids=frozenset(unit.component_unit_instance_ids),
        has_positive_objective_control=not shocked
        and any(
            model_objective_control_characteristic(
                model,
                battle_shocked=False,
                state=state,
                unit_instance_id=unit.component_unit_id_for_model(model.model_instance_id),
                runtime_modifier_registry=runtime_modifier_registry,
            ).final
            > 0
            for model in unit.own_models
            if (model.is_alive or model.model_instance_id in unit.retained_model_ids)
            and battlefield.model_placement_or_none(model.model_instance_id) is not None
        ),
    )


def boundary_unit_objective_control(
    *,
    state: GameState,
    record_id: str,
    player_id: str,
    unit_identity_ids: tuple[str, ...],
    eligible_model_ids: frozenset[str] | None = None,
) -> UnitObjectiveControl:
    """Read resolved OC from the immutable checkpoint, optionally for a subset of models."""
    authorities = tuple(
        authority
        for authority in state.objective_control_record_authorities
        if authority.objective_control_record_id == record_id
    )
    if len(authorities) != 1:
        raise GameLifecycleError("Unit objective control requires one boundary authority.")
    checkpoint = authorities[0].boundary_checkpoint
    identities = frozenset(unit_identity_ids)
    models = tuple(
        row
        for row in checkpoint.model_states
        if row.owner_player_id == player_id
        and (eligible_model_ids is None or row.model_instance_id in eligible_model_ids)
        and (
            row.rules_unit_instance_id in identities or row.component_unit_instance_id in identities
        )
    )
    shocked_ids = frozenset(checkpoint.battle_shocked_unit_instance_ids)
    return UnitObjectiveControl(
        player_id=player_id,
        component_unit_ids=frozenset(row.component_unit_instance_id for row in models),
        has_positive_objective_control=any(
            profile_snapshot_from_json(row.resolved_objective_control_json).final > 0
            for row in models
            if row.presence == "battlefield"
            and row.rules_unit_instance_id not in shocked_ids
            and row.component_unit_instance_id not in shocked_ids
        ),
    )
