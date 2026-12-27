from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldScenario,
    ModelPlacement,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.endpoint_placement import (
    setup_terrain_for_model,
    terrain_endpoint_placement_violation,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.pathing import model_is_within_battlefield_footprint
from warhammer40k_core.geometry.physical_model import models_overlap_physically
from warhammer40k_core.geometry.return_placement_proof import ReturnSpace
from warhammer40k_core.geometry.volume import Model

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


def return_space(
    *,
    state: GameState,
    anchor: ModelPlacement,
    ruleset_descriptor: RulesetDescriptor,
    owner_player_id: str,
) -> ReturnSpace:
    battlefield = state.battlefield_state
    if battlefield is None:
        raise GameLifecycleError("Return-on-death placement requires battlefield_state.")
    scenario = battlefield_scenario_for_state(state=state)
    model = scenario.model_instance_for_placement(anchor)
    enemies = frozenset(
        item.model_instance_id
        for army in battlefield.placed_armies
        if army.player_id != owner_player_id
        for unit in army.unit_placements
        for item in unit.model_placements
    )
    return ReturnSpace(
        anchor=geometry_model_for_placement(model=model, placement=anchor),
        blockers=scenario.placed_geometry_models(),
        enemy_ids=enemies,
        terrain=tuple(
            setup_terrain_for_model(feature, model, ruleset_descriptor)
            for feature in battlefield.terrain_features
        ),
        width=battlefield.battlefield_width_inches,
        depth=battlefield.battlefield_depth_inches,
        horizontal=ruleset_descriptor.engagement_policy.horizontal_inches,
        vertical=ruleset_descriptor.engagement_policy.vertical_inches,
    )


def validate_returned_model_endpoints(
    *,
    state: GameState,
    ruleset_descriptor: RulesetDescriptor,
    placements: tuple[ModelPlacement, ...],
    placement_label: str,
) -> None:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Returned-model placement validation requires GameState.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Returned-model placement validation requires ruleset.")
    if not placements:
        raise GameLifecycleError("Returned-model placement validation requires placements.")
    if state.battlefield_state is None:
        raise GameLifecycleError("Returned-model placement validation requires battlefield_state.")
    scenario = battlefield_scenario_for_state(state=state)
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        placements=placements,
        placement_label=placement_label,
    )


def validate_model_placement_endpoints(
    *,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    placements: tuple[ModelPlacement, ...],
    placement_label: str,
) -> None:
    if type(scenario) is not BattlefieldScenario:
        raise GameLifecycleError("Model placement validation requires BattlefieldScenario.")
    if type(ruleset_descriptor) is not RulesetDescriptor:
        raise GameLifecycleError("Model placement validation requires ruleset.")
    if not placements:
        raise GameLifecycleError("Model placement validation requires placements.")
    returning_ids = {placement.model_instance_id for placement in placements}
    if len(returning_ids) != len(placements):
        raise GameLifecycleError("Returned-model placements must be unique.")
    returned_models = tuple(
        geometry_model_for_placement(
            model=scenario.model_instance_for_placement(placement),
            placement=placement,
        )
        for placement in placements
    )
    blockers = tuple(
        model for model in scenario.placed_geometry_models() if model.model_id not in returning_ids
    )
    for model in returned_models:
        message = model_endpoint_violation(
            model=model,
            scenario=scenario,
            blockers=blockers,
            ruleset_descriptor=ruleset_descriptor,
            placement_label=placement_label,
        )
        if message is not None:
            raise GameLifecycleError(message)
    for index, first in enumerate(returned_models):
        for second in returned_models[index + 1 :]:
            if _models_overlap(first, second):
                raise GameLifecycleError(f"{placement_label} models overlap each other.")


def model_endpoint_violation(
    *,
    model: Model,
    scenario: BattlefieldScenario,
    blockers: tuple[Model, ...],
    ruleset_descriptor: RulesetDescriptor,
    placement_label: str,
) -> str | None:
    if not model_is_within_battlefield_footprint(
        model,
        battlefield_width_inches=scenario.battlefield_state.battlefield_width_inches,
        battlefield_depth_inches=scenario.battlefield_state.battlefield_depth_inches,
    ):
        return f"{placement_label} crosses the battlefield edge."
    for blocker in blockers:
        if _models_overlap(model, blocker):
            return f"{placement_label} overlaps another model."
    terrain_violation = terrain_endpoint_placement_violation(
        model=model,
        unit=_unit_for_model(scenario=scenario, model_instance_id=model.model_id),
        ruleset_descriptor=ruleset_descriptor,
        terrain_features=scenario.battlefield_state.terrain_features,
        violation_code="return_terrain_endpoint_illegal",
        placement_label=placement_label,
    )
    if terrain_violation is not None:
        return terrain_violation.message
    return None


def _models_overlap(first: Model, second: Model) -> bool:
    return models_overlap_physically(first, second)


def _unit_for_model(*, scenario: BattlefieldScenario, model_instance_id: str) -> UnitInstance:
    for army in scenario.armies:
        for unit in army.units:
            if any(model.model_instance_id == model_instance_id for model in unit.own_models):
                return unit
    raise GameLifecycleError("Returned-model placement references an unknown model.")


__all__ = (
    "model_endpoint_violation",
    "return_space",
    "validate_model_placement_endpoints",
    "validate_returned_model_endpoints",
)
