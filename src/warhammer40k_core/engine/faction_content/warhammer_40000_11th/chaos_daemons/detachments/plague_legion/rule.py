from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView
    from warhammer40k_core.geometry.volume import Model as GeometryModel

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:rule"


def runtime_contribution() -> RuntimeContentContribution:
    from . import command_miasma

    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        event_subscriptions=command_miasma.SUBSCRIPTIONS,
        event_handler_bindings=command_miasma.event_handlers(),
        battle_shock_hook_bindings=command_miasma.battle_shock_bindings(),
    )


def melancholic_miasma_reaches(
    *, state: GameState, player_id: str, enemy_unit_instance_id: str
) -> bool:
    army = state.army_definition_for_player(player_id)
    if (
        army is None
        or source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids
        or state.battlefield_state is None
    ):
        return False
    enemy = rules_unit_view_by_id(state=state, unit_instance_id=enemy_unit_instance_id)
    if enemy.owner_player_id == player_id:
        return False
    targets = placed_alive_geometry_models_for_rules_unit(
        state=state, unit_instance_id=enemy.unit_instance_id
    )
    if not targets:
        return False
    for unit in placed_alive_rules_unit_views(state=state):
        if not _is_miasma_source(unit, player_id):
            continue
        models = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=unit.unit_instance_id
        )
        if _miasma_is_in_range(models, targets):
            return True
    return False


def historical_melancholic_miasma_reaches(
    *,
    context: HistoricalBattleShockAuthorityContext,
    army: ArmyDefinition,
    enemy: RulesUnitView,
) -> bool:
    if (
        source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids
        or enemy.owner_player_id == army.player_id
    ):
        return False
    targets = context.geometry_models(enemy.unit_instance_id)
    return bool(targets) and any(
        _miasma_is_in_range(context.geometry_models(unit.unit_instance_id), targets)
        for unit in context.all_rules_units()
        if _is_miasma_source(unit, army.player_id)
    )


def _is_miasma_source(unit: RulesUnitView, player_id: str) -> bool:
    return (
        unit.owner_player_id == player_id
        and source.LEGIONES_DAEMONICA in unit.faction_keywords
        and "NURGLE" in unit.keywords
    )


def _miasma_is_in_range(
    models: tuple[GeometryModel, ...], targets: tuple[GeometryModel, ...]
) -> bool:
    return any(
        DistanceMeasurementContext.from_models(model, target).closest_distance_inches() <= 9.0
        for model in models
        for target in targets
    )
