from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.game_state_payloads import GameStatePayload
    from warhammer40k_core.engine.unit_factory import ModelInstance, UnitInstance


def historical_physical_unit_id(*, state: GameState, model_instance_id: str) -> str:
    """Resolve immutable model ownership, including models pruned by replacement."""
    owners = {
        unit.unit_instance_id
        for army in state.army_definitions
        for unit in army.units
        if model_instance_id in unit.own_model_ids()
    }
    owners.update(
        consumed_model_destruction_cause_authority_for_event(
            state=state, event=authority.model_destroyed_event
        ).physical_unit_instance_id
        for authority in state.model_destruction_cause_authorities
        if authority.model_instance_id == model_instance_id
        and authority.model_destroyed_event is not None
    )
    if len(owners) != 1:
        raise GameLifecycleError("Historical model ownership requires one authoritative unit.")
    return next(iter(owners))


def historical_model_ids_by_physical_unit(state: GameState) -> dict[str, tuple[str, ...]]:
    models_by_unit = {
        unit.unit_instance_id: set(unit.own_model_ids())
        for army in state.army_definitions
        for unit in army.units
    }
    for authority in state.model_destruction_cause_authorities:
        if authority.model_destroyed_event is None:
            continue
        physical_id = historical_physical_unit_id(
            state=state, model_instance_id=authority.model_instance_id
        )
        if physical_id not in models_by_unit:
            raise GameLifecycleError("Historical model ownership references a missing unit.")
        models_by_unit[physical_id].add(authority.model_instance_id)
    return {unit_id: tuple(sorted(models)) for unit_id, models in models_by_unit.items()}


def _model_ids(event: EventRecord, key: str) -> tuple[str, ...]:
    raw = event.payload[key] if isinstance(event.payload, dict) and key in event.payload else None
    if not isinstance(raw, list) or not all(isinstance(v, str) and v for v in raw):
        raise GameLifecycleError("Historical catalog inventory malformed.")
    return tuple(v for v in raw if isinstance(v, str))


def pruned_ids(event: EventRecord) -> tuple[str, ...]:
    if event.event_type != "catalog_unit_datasheet_replaced":
        return ()
    return _model_ids(event, "pruned_model_instance_ids")


def catalog_ids_before(
    current: frozenset[str], events: tuple[EventRecord, ...], cutoff: int
) -> frozenset[str]:
    """Reverse only the changes that occurred at or after this boundary."""
    ids = set(current)
    for event in reversed(events[cutoff:]):
        if event.event_type == "catalog_models_materialized":
            ids.difference_update(_model_ids(event, "model_instance_ids"))
        elif event.event_type == "catalog_unit_datasheet_replaced":
            ids.update(pruned_ids(event))
    return frozenset(ids)


def component_model_history(state: GameState, unit: UnitInstance) -> tuple[ModelInstance, ...]:
    """Use the authenticated placement set to select the boundary roster."""
    if not state.catalog_predecessors:
        return unit.own_models
    return unit.own_models + tuple(
        model for uid, model in state.catalog_predecessors if uid == unit.unit_instance_id
    )


def historical_starting_wounds_by_model_id(*, state: GameState) -> dict[str, int]:
    """Include pruned identities exactly once without restoring them to the live roster."""
    values = {
        model.model_instance_id: model.initial_wounds
        for army in state.army_definitions
        for unit in army.units
        for model in unit.own_models
    }
    if len(values) != sum(
        len(unit.own_models) for army in state.army_definitions for unit in army.units
    ):
        raise GameLifecycleError("Primary mission physical model inventory is duplicated.")
    for _, model in state.catalog_predecessors:
        mid, wounds = model.model_instance_id, model.initial_wounds
        if mid in values:
            raise GameLifecycleError("Pruned physical identity still present.")
        values[mid] = wounds
    return values


def validated_birth_ids(payload: GameStatePayload) -> frozenset[str]:
    ids = payload.get("catalog_materialized_model_ids", [])
    if (
        type(ids) is not list
        or ("catalog_materialized_model_ids" in payload and not ids)
        or any(type(mid) is not str or not mid for mid in ids)
        or ids != sorted(set(ids))
    ):
        raise GameLifecycleError("Malformed catalog materialized model identities.")
    return frozenset(ids)


def validated_predecessors(payload: GameStatePayload) -> tuple[UnitInstance, ...]:
    from warhammer40k_core.engine.unit_factory import UnitInstance

    if "catalog_unit_predecessors" not in payload:
        return ()
    rows = payload["catalog_unit_predecessors"]
    if type(rows) is not list or not rows:
        raise GameLifecycleError("Malformed catalog predecessor templates.")
    try:
        units = tuple(UnitInstance.from_payload(row) for row in rows)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise GameLifecycleError("Invalid catalog predecessor template.") from exc
    if len({u.unit_instance_id for u in units}) != len(units) or any(
        unit.to_payload() != row or any(m.is_alive for m in unit.own_models)
        for unit, row in zip(units, rows, strict=True)
    ):
        raise GameLifecycleError("Noncanonical catalog predecessor templates.")
    return units


def predecessor_template(unit: UnitInstance) -> UnitInstance:
    """Freeze identity and initial characteristics. Boundary wounds come from the checkpoint."""
    from dataclasses import replace

    return replace(unit, own_models=tuple(replace(m, wounds_remaining=0) for m in unit.own_models))
