"""Clone a destroyed physical component without carrying over its attached companions."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.roster_points import RosterUnitPointValue


def replacement_unit_for_destroyed_unit(
    state: GameState,
    destroyed_unit: UnitInstance,
    *,
    identity_tag: str,
) -> UnitInstance:
    new_unit_id = _next_replacement_unit_id(state, destroyed_unit.unit_instance_id, identity_tag)
    new_models: list[ModelInstance] = []
    for index, model in enumerate(destroyed_unit.own_models, start=1):
        new_models.append(
            replace(
                model,
                model_instance_id=f"{new_unit_id}:model-{index:03d}",
                wounds_remaining=model.initial_wounds,
            )
        )
    return replace(destroyed_unit, unit_instance_id=new_unit_id, own_models=tuple(new_models))


def _next_replacement_unit_id(state: GameState, destroyed_unit_id: str, identity_tag: str) -> str:
    existing_ids = {unit.unit_instance_id for army in state.army_definitions for unit in army.units}
    index = 1
    while True:
        candidate = f"{destroyed_unit_id}:{identity_tag}-{index:03d}"
        if candidate not in existing_ids:
            return candidate
        index += 1


def replacement_unit_points(
    army: ArmyDefinition, original_id: str, replacement: UnitInstance
) -> RosterUnitPointValue:
    """An identical replacement retains its original MFM valuation and evidence."""
    from warhammer40k_core.engine.phase import GameLifecycleError

    original = next((u for u in army.units if u.unit_instance_id == original_id), None)
    prefix = f"{army.army_id}:"
    if (
        original is None
        or original.alive_own_models()
        or original.datasheet_id != replacement.datasheet_id
        or not replacement.unit_instance_id.startswith(prefix)
        or tuple((m.model_profile_id, m.wargear_ids) for m in original.own_models)
        != tuple((m.model_profile_id, m.wargear_ids) for m in replacement.own_models)
    ):
        raise GameLifecycleError("Replacement and original unit profiles differ.")
    prior = next(
        (p for p in army.unit_points if p.unit_selection_id == original_id.removeprefix(prefix)),
        None,
    )
    if prior is None:
        raise GameLifecycleError(
            "A source-backed replacement requires the original unit valuation."
        )
    return replace(prior, unit_selection_id=replacement.unit_instance_id.removeprefix(prefix))


def army_with_added_unit(
    army: ArmyDefinition, unit: UnitInstance, replacement_of: str | None
) -> ArmyDefinition:
    points = army.unit_points
    if replacement_of is not None and army.points_source_package_id is not None:
        points = (*points, replacement_unit_points(army, replacement_of, unit))
    return replace(
        army,
        unit_points=points,
        units=tuple(sorted((*army.units, unit), key=lambda stored: stored.unit_instance_id)),
    )
