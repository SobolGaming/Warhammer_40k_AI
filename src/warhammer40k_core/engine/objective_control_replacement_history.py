"""Historical component identities at Objective Control boundaries."""

from __future__ import annotations

from copy import copy
from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_historical_events import reserve_entry_evidence_payload
from warhammer40k_core.engine.replacement_units import replacement_component, replacement_reserve
from warhammer40k_core.engine.unit_state import StartingStrengthRecord

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.objective_control import ObjectiveControlRecord
    from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
        PrimaryMissionBoundaryCheckpoint,
    )
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord
    from warhammer40k_core.engine.unit_factory import UnitInstance


def _replacements(state: GameState) -> tuple[StratagemUseRecord, ...]:
    return tuple(
        use
        for use in state.stratagem_use_records
        if use.effects_resolved
        and isinstance(use.effect_payload, dict)
        and use.effect_payload.get("replacement_in_strategic_reserves") is True
    )


def replacement_orders(
    state: GameState, events: tuple[EventRecord, ...], decisions: tuple[DecisionRecord, ...]
) -> dict[str, int]:
    """Authenticate handler cutoff against destruction, spend and handler receipts."""
    from warhammer40k_core.engine.replacement_integrity import ability_creation_orders

    abilities = ability_creation_orders(state, events, decisions)
    if not _replacements(state):
        return abilities
    from warhammer40k_core.engine.replacement_integrity import (
        validated_primary_reserve_entry_occurrences,
    )

    rows = validated_primary_reserve_entry_occurrences(
        state=state,
        event_records=events,
        decision_records=decisions,
        event_index_by_id={e.event_id: i for i, e in enumerate(events)},
    )
    result = {r.historical_unit_instance_id: r.event_order for r in rows if r.creates_unit}
    if len(result) != len(rows) or result.keys() & abilities.keys():
        raise GameLifecycleError("Repeated objective-control replacement identity.")
    return result | abilities


def _later(state: GameState, record: ObjectiveControlRecord, use: StratagemUseRecord) -> bool:
    phases = tuple(phase.value for phase in state.battle_phase_sequence)
    if (
        use.active_player_id is None
        or use.active_player_id not in state.turn_order
        or record.active_player_id not in state.turn_order
        or record.phase not in phases
        or use.phase.value not in phases
    ):
        raise GameLifecycleError("Objective-control replacement chronology is invalid.")
    at = (
        record.battle_round,
        state.turn_order.index(record.active_player_id),
        phases.index(record.phase),
    )
    paid = (
        use.battle_round,
        state.turn_order.index(use.active_player_id),
        phases.index(use.phase.value),
    )
    return paid > at or (
        paid == at
        and record.timing in {ObjectiveControlTiming.TURN_START, ObjectiveControlTiming.PHASE_START}
    )


def boundary_roster(
    *,
    state: GameState,
    record: ObjectiveControlRecord,
    checkpoint: PrimaryMissionBoundaryCheckpoint | None = None,
    orders: dict[str, int] | None = None,
    boundary_index: int | None = None,
    event_records: tuple[EventRecord, ...] | None = None,
) -> GameState:
    """Validate state-only lineage first, then require the exact lifecycle event cutoff."""
    from warhammer40k_core.engine.replacement_integrity import ability_creation_ids

    uses = _replacements(state)
    abilities = ability_creation_ids(state)
    if (
        not uses
        and not abilities
        and not state.catalog_materialized_model_ids
        and not state.catalog_unit_predecessors
    ):
        return state

    if checkpoint is None:
        matches = [
            item.boundary_checkpoint
            for item in state.objective_control_record_authorities
            if item.objective_control_record_id == record.record_id
        ]
        if len(matches) != 1:
            raise GameLifecycleError("Replacement positions lack an exact objective checkpoint.")
        checkpoint = matches[0]
    paid = (
        _paid_roster(state, record, checkpoint, uses, abilities, orders, boundary_index)
        if uses or abilities
        else state
    )
    if not state.catalog_materialized_model_ids and not state.catalog_unit_predecessors:
        return paid
    return _catalog_roster(paid, checkpoint, event_records, boundary_index)


def _catalog_roster(
    state: GameState,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    event_records: tuple[EventRecord, ...] | None,
    boundary_index: int | None,
) -> GameState:
    from warhammer40k_core.engine.model_ownership_history import catalog_ids_before

    expected = frozenset(row.model_instance_id for row in checkpoint.model_states)
    if event_records is not None:
        if boundary_index is None:
            raise GameLifecycleError("Objective-control catalog history requires a boundary event.")
        current = frozenset(
            mid
            for army in state.army_definitions
            for unit in army.units
            for mid in unit.own_model_ids()
        )
        if catalog_ids_before(current, event_records, boundary_index) != expected:
            raise GameLifecycleError("Objective-control catalog event cutoff drifted.")

    result = copy(state)
    result.army_definitions = list(catalog_armies_for_inventory(state, expected))
    return result


def catalog_armies_for_inventory(
    state: GameState, expected: frozenset[str]
) -> tuple[ArmyDefinition, ...]:
    """Restore physical component profiles for an authenticated historical inventory."""
    prior = {unit.unit_instance_id: unit for unit in state.catalog_unit_predecessors}
    if len(prior) != len(state.catalog_unit_predecessors):
        raise GameLifecycleError("Objective-control catalog predecessors are duplicated.")

    def at_boundary(unit: UnitInstance) -> UnitInstance:
        previous = prior.get(unit.unit_instance_id)
        if previous is not None and expected.intersection(
            set(previous.own_model_ids()) - set(unit.own_model_ids())
        ):
            # Retained physical IDs can change profile as well as their unit's datasheet.
            unit = previous
        models = tuple(
            m
            for m in unit.own_models
            if m.model_instance_id not in state.catalog_materialized_model_ids
            or m.model_instance_id in expected
        )
        if not models:
            raise GameLifecycleError("Objective-control catalog component inventory is empty.")
        return unit if models == unit.own_models else replace(unit, own_models=models)

    armies = tuple(
        replace(army, units=tuple(at_boundary(unit) for unit in army.units))
        for army in state.army_definitions
    )
    if (
        frozenset(mid for army in armies for unit in army.units for mid in unit.own_model_ids())
        != expected
    ):
        raise GameLifecycleError("Objective-control catalog boundary inventory drifted.")
    return armies


def catalog_armies_before_event(
    state: GameState, records: tuple[EventRecord, ...], index: int
) -> tuple[tuple[ArmyDefinition, ...], frozenset[str]]:
    """Recover component membership, profiles and later-pruned IDs at an event boundary."""
    from warhammer40k_core.engine.model_ownership_history import catalog_ids_before

    armies = tuple(state.army_definitions)
    if not state.catalog_materialized_model_ids and not state.catalog_unit_predecessors:
        return armies, frozenset()
    current = frozenset(
        mid for army in armies for unit in army.units for mid in unit.own_model_ids()
    )
    expected = catalog_ids_before(current, records, index)
    return catalog_armies_for_inventory(state, expected), expected - current


def catalog_starting_armies(state: GameState) -> tuple[ArmyDefinition, ...]:
    """Recover original strength inputs without changing the roster used for occupancy."""
    if not state.catalog_materialized_model_ids and not state.catalog_unit_predecessors:
        return tuple(state.army_definitions)
    originals = {unit.unit_instance_id: unit for unit in state.catalog_unit_predecessors}
    if len(originals) != len(state.catalog_unit_predecessors):
        raise GameLifecycleError("Catalog starting roster has duplicate predecessors.")

    def original_unit(unit: UnitInstance) -> UnitInstance:
        source = originals.get(unit.unit_instance_id, unit)
        initial = tuple(
            m
            for m in source.own_models
            if m.model_instance_id not in state.catalog_materialized_model_ids
        )
        if not initial:
            raise GameLifecycleError("Catalog starting roster has no original models.")
        return source if initial == source.own_models else replace(source, own_models=initial)

    return tuple(
        replace(army, units=tuple(original_unit(u) for u in army.units))
        for army in state.army_definitions
    )


def _paid_roster(
    state: GameState,
    record: ObjectiveControlRecord,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    uses: tuple[StratagemUseRecord, ...],
    abilities: frozenset[str],
    orders: dict[str, int] | None,
    boundary_index: int | None,
) -> GameState:
    from warhammer40k_core.engine.primary_mission_boundary_checkpoint import (
        starting_strength_records_from_checkpoint,
    )

    sources = {u.source_id for u in uses}
    created = {
        s.unit_instance_id for s in state.starting_strength_records if s.source_id in sources
    }
    if len(created) != len(uses) or (
        orders is not None and (set(orders) != created | abilities or boundary_index is None)
    ):
        raise GameLifecycleError("Objective-control replacement lacks exact creation history.")
    units = {unit.unit_instance_id: unit for army in state.army_definitions for unit in army.units}
    owners = {
        unit.unit_instance_id: army.player_id
        for army in state.army_definitions
        for unit in army.units
    }
    existing = set(units) - created
    # Reserve states do not retain the active turn player. At state-only
    # load require complete component and strength witnesses. At lifecycle
    # load also require their exact position relative to the paid event.
    present = {row.component_unit_instance_id for row in checkpoint.model_states}
    later: set[str] = set(abilities - present)
    for identifier in abilities:
        if identifier not in units:
            raise GameLifecycleError("Unknown reserve replacement component.")
        if orders is not None and boundary_index is not None:
            order = orders[identifier]
            if order == boundary_index or (identifier in later) != (order > boundary_index):
                raise GameLifecycleError("Objective-control ability replacement cutoff drifted.")
    for use in uses:
        source = use.target_binding.target_unit_instance_id
        if source is None or source not in existing or use.command_point_transaction_id is None:
            raise GameLifecycleError("Objective-control replacement lacks a paid original.")
        expected = replacement_component(units[source], existing, use.stratagem_id)
        uid = expected.unit_instance_id
        reserve = state.reserve_state_for_unit(uid)
        if (
            uid not in created
            or uid not in units
            or owners[source] != use.player_id
            or owners[uid] != use.player_id
            or units[uid].datasheet_id != expected.datasheet_id
            or units[uid].own_model_ids() != expected.own_model_ids()
            or reserve is None
            or reserve_entry_evidence_payload(reserve)
            != reserve_entry_evidence_payload(replacement_reserve(state, use, uid))
            or state.starting_strength_record_for_unit(uid)
            != StartingStrengthRecord.from_unit(
                player_id=use.player_id, unit=expected, source_id=use.source_id
            )
        ):
            raise GameLifecycleError("Objective-control replacement provenance drifted.")
        existing.add(uid)
        after = _later(state, record, use)
        if orders is not None and boundary_index is not None:
            order = orders[uid]
            if order == boundary_index or after != (order > boundary_index):
                raise GameLifecycleError("Objective-control replacement event cutoff drifted.")
        if after:
            later.add(uid)
    strengths = tuple(
        sorted(
            (s for s in state.starting_strength_records if s.unit_instance_id not in later),
            key=lambda strength: strength.unit_instance_id,
        )
    )
    if (
        not checkpoint.has_secondary_scoring_authority_witnesses
        or starting_strength_records_from_checkpoint(checkpoint) != strengths
    ):
        raise GameLifecycleError("Objective-control replacement starting strength drifted.")
    if not later:
        return state
    # The live roster and checkpoint remain immutable. The OC resolver and
    # position checks require both the historical units and their points ledger.
    result = copy(state)
    result.army_definitions = list(
        without_future_replacements(tuple(state.army_definitions), later)
    )
    result.starting_strength_records = list(strengths)
    return result


def without_future_replacements(
    armies: tuple[ArmyDefinition, ...], later: set[str]
) -> tuple[ArmyDefinition, ...]:
    if not later:
        return armies
    return tuple(
        replace(
            army,
            units=tuple(u for u in army.units if u.unit_instance_id not in later),
            unit_points=tuple(
                p for p in army.unit_points if f"{army.army_id}:{p.unit_selection_id}" not in later
            ),
        )
        for army in armies
    )
