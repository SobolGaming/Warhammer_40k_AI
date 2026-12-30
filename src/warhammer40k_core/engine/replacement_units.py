"""Clone a destroyed physical component without carrying over its attached companions."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.reserves import ReserveState
    from warhammer40k_core.engine.roster_points import RosterUnitPointValue
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord


@dataclass(frozen=True, slots=True)
class ReplacementProjection:
    event_order: int
    player_id: str
    source_id: str
    original_id: str
    identity_tag: str
    replacement_id: str


def replacement_unit_for_destroyed_unit(
    state: GameState,
    destroyed_unit: UnitInstance,
    *,
    identity_tag: str,
) -> UnitInstance:
    existing_ids = {unit.unit_instance_id for army in state.army_definitions for unit in army.units}
    return replacement_component(destroyed_unit, existing_ids, identity_tag)


def replacement_component(
    destroyed_unit: UnitInstance, existing_ids: set[str], identity_tag: str
) -> UnitInstance:
    new_unit_id = _next_replacement_unit_id(
        existing_ids, destroyed_unit.unit_instance_id, identity_tag
    )
    new_models: list[ModelInstance] = []
    for index, model in enumerate(destroyed_unit.own_models, start=1):
        role = "runtime-attached-unit:bodyguard"
        if role in model.source_ids:
            assignment = model.keyword_assignment
            model = replace(
                model,
                source_ids=tuple(x for x in model.source_ids if x != role),
                keyword_assignment=replace(
                    assignment,
                    keywords=tuple(k for k in assignment.keywords if k != "ATTACHED_UNIT"),
                    source_ids=tuple(x for x in assignment.source_ids if x != role),
                ),
            )
        new_models.append(
            replace(
                model,
                model_instance_id=f"{new_unit_id}:model-{index:03d}",
                wounds_remaining=model.initial_wounds,
            )
        )
    return replace(destroyed_unit, unit_instance_id=new_unit_id, own_models=tuple(new_models))


def _next_replacement_unit_id(
    existing_ids: set[str], destroyed_unit_id: str, identity_tag: str
) -> str:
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
    if replacement_of is not None and army.source_unit_by_id(replacement_of).alive_own_models():
        from warhammer40k_core.engine.phase import GameLifecycleError

        raise GameLifecycleError("A live unit cannot be replaced.")
    return projected_army_with_unit(army, unit, replacement_of)


def projected_army_with_unit(
    army: ArmyDefinition, unit: UnitInstance, replacement_of: str | None
) -> ArmyDefinition:
    """Build the same inventory from runtime or authenticated muster profiles."""
    points = army.unit_points
    if replacement_of is not None and army.points_source_package_id is not None:
        points = (*points, replacement_unit_points(army, replacement_of, unit))
    return replace(
        army,
        unit_points=points,
        units=tuple(sorted((*army.units, unit), key=lambda stored: stored.unit_instance_id)),
    )


def replacement_reserve(state: GameState, use: StratagemUseRecord, unit_id: str) -> ReserveState:
    from warhammer40k_core.engine.reserves import (
        ReserveDestructionTimingPolicy,
        ReserveKind,
        ReserveOrigin,
        ReserveState,
    )

    return ReserveState.entered_during_battle(
        player_id=use.player_id,
        unit_instance_id=unit_id,
        reserve_kind=ReserveKind.STRATEGIC_RESERVES,
        battle_round=use.battle_round,
        phase=use.phase,
        reserve_origin=ReserveOrigin.DURING_BATTLE_STRATAGEM,
        destruction_deadline_policy=ReserveDestructionTimingPolicy.from_mission_policy(
            state.runtime_ruleset_descriptor().mission_policy
        ),
        source_rule_ids=(use.source_id,),
    )
