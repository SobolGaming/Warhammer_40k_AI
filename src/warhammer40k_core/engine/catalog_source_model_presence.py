"""Catalog equipment ownership consumes authenticated current ability sources."""

from warhammer40k_core.engine.abilities import AbilityCatalogRecord, AbilitySourceKind
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.unit_factory import UnitInstance


def current_wargear_bearer_model_ids(
    *, unit: UnitInstance, current_model_instance_ids: tuple[str, ...], wargear_id: str
) -> tuple[str, ...]:
    # The shared ability-presence owner supplies living or retained source IDs.
    # Re-testing is_alive here would erase both legitimate retention lifetimes.
    current_ids = frozenset(current_model_instance_ids)
    known_model_ids = {model.model_instance_id for model in unit.own_models}
    if current_ids - known_model_ids:
        raise GameLifecycleError("Catalog rule current model evidence contains unknown models.")
    return tuple(
        sorted(
            model.model_instance_id
            for model in unit.own_models
            if model.model_instance_id in current_ids and wargear_id in model.wargear_ids
        )
    )


def bound_enhancement_bearer_model_ids(
    record: AbilityCatalogRecord, current_model_instance_ids: tuple[str, ...]
) -> tuple[str, ...]:
    if record.source_kind is not AbilitySourceKind.ENHANCEMENT:
        return ()
    payload = record.definition.replay_payload
    if not isinstance(payload, dict) or payload.get("bind_assigned_bearer") is not True:
        return ()
    bearers = payload.get("bound_enhancement_bearers")
    if not isinstance(bearers, list) or any(type(identifier) is not str for identifier in bearers):
        raise GameLifecycleError("Selected enhancement ability lacks authenticated bearer models.")
    return tuple(identifier for identifier in current_model_instance_ids if identifier in bearers)


def record_current_wargear_bearer_model_ids(
    *,
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog rule consumer requires an AbilityCatalogRecord.")
    if record.source_kind is not AbilitySourceKind.WARGEAR:
        return ()
    if record.wargear_id is None:
        raise GameLifecycleError("Catalog wargear Feel No Pain source is missing wargear_id.")
    return current_wargear_bearer_model_ids(
        unit=unit,
        current_model_instance_ids=current_model_instance_ids,
        wargear_id=record.wargear_id,
    )
