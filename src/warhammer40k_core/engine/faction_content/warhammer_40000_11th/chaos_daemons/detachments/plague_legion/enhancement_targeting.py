"""Living Nurgle enhancement bearers and exact model-to-unit range."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition, EnhancementAssignment
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.geometry.volume import Model


@dataclass(frozen=True, slots=True)
class Bearer:
    player_id: str
    unit_id: str
    model_id: str
    model: Model


def _assignments(army: ArmyDefinition, enhancement_id: str) -> tuple[EnhancementAssignment, ...]:
    if source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids:
        return ()
    return tuple(
        row for row in army.enhancement_assignments if row.enhancement_id == enhancement_id
    )


def live_bearers(state: GameState, player_id: str, enhancement_id: str) -> tuple[Bearer, ...]:
    army = state.army_definition_for_player(player_id)
    if army is None:
        return ()
    found: list[Bearer] = []
    for assignment in _assignments(army, enhancement_id):
        model = enhancement_bearer_model(army, assignment=assignment)
        physical_unit = enhancement_bearer_unit(army, assignment=assignment)
        unit = rules_unit_view_by_id(state=state, unit_instance_id=physical_unit.unit_instance_id)
        if "NURGLE" not in model.keywords or source.LEGIONES_DAEMONICA not in unit.faction_keywords:
            continue
        found.extend(
            Bearer(player_id, unit.unit_instance_id, model.model_instance_id, geometry)
            for geometry in placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=unit.unit_instance_id
            )
            if geometry.model_id == model.model_instance_id
        )
    return tuple(found)


def historical_bearers(
    context: HistoricalBattleShockAuthorityContext, player_id: str, enhancement_id: str
) -> tuple[Bearer, ...]:
    army = context.army_for_player(player_id)
    found: list[Bearer] = []
    for assignment in _assignments(army, enhancement_id):
        model = enhancement_bearer_model(army, assignment=assignment)
        physical_unit = enhancement_bearer_unit(army, assignment=assignment)
        unit = context.rules_unit_containing_unit(physical_unit.unit_instance_id)
        if "NURGLE" not in model.keywords or source.LEGIONES_DAEMONICA not in unit.faction_keywords:
            continue
        found.extend(
            Bearer(player_id, unit.unit_instance_id, model.model_instance_id, geometry)
            for geometry in context.geometry_models(unit.unit_instance_id)
            if geometry.model_id == model.model_instance_id
        )
    return tuple(found)


def within_range(bearer: Bearer, targets: tuple[Model, ...], inches: float) -> bool:
    return any(
        shapely_backend.base_footprint_distance(
            bearer.model.base, bearer.model.pose, target.base, target.pose
        )
        <= inches
        for target in targets
    )
