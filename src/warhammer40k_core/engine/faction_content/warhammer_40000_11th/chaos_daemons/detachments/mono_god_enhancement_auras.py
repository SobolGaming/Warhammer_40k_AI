"""Geometry shared by the mono-god Enhancements that affect friendly units."""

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
    from warhammer40k_core.engine.game_state import GameState


def friendly_unit_within_enhancement(
    *,
    state: GameState,
    unit_instance_id: str,
    detachment_id: str,
    enhancement_id: str,
    god_keyword: str,
    excludes_monsters: bool = False,
) -> bool:
    if state.battlefield_state is None:
        return False
    target = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    army = state.army_definition_for_player(target.owner_player_id)
    if (
        army is None
        or detachment_id not in army.detachment_selection.detachment_ids
        or source.LEGIONES_DAEMONICA not in target.faction_keywords
        or god_keyword not in target.keywords
        or (excludes_monsters and "MONSTER" in target.keywords)
    ):
        return False
    for assignment in army.enhancement_assignments:
        if assignment.enhancement_id != enhancement_id:
            continue
        model = enhancement_bearer_model(army, assignment=assignment)
        if (
            not model.is_alive
            or god_keyword not in model.keywords
            or source.LEGIONES_DAEMONICA not in model.faction_keywords
        ):
            continue
        unit = enhancement_bearer_unit(army, assignment=assignment)
        bearers = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=unit.unit_instance_id
        )
        targets = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=target.unit_instance_id
        )
        if any(
            shapely_backend.base_footprint_distance(
                bearer.base, bearer.pose, member.base, member.pose
            )
            <= 6.0
            for bearer in bearers
            if bearer.model_id == model.model_instance_id
            for member in targets
        ):
            return True
    return False
