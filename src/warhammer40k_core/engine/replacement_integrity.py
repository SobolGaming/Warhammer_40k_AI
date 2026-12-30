"""Authenticate paid, full-strength replacements and their during-battle reserve entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.event_log import EventLog, EventRecord
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_historical_events import reserve_entry_evidence_payload
from warhammer40k_core.engine.primary_reserve_entry_provider import (
    PrimaryReserveEntryLifecycleOccurrence,
)
from warhammer40k_core.engine.replacement_units import (
    ReplacementProjection,
    projected_army_with_unit,
    replacement_component,
    replacement_reserve,
)
from warhammer40k_core.engine.stratagem_use_history_authority import (
    validate_finite_stratagem_use_history,
)
from warhammer40k_core.engine.stratagems_model import DESTROYED_TARGET_UNIT_CONTEXT_KEY
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import (
    model_restoration_events_for_event_log_interval,
    unit_destruction_completion_events_from_starting_presence,
)
from warhammer40k_core.engine.unit_state import StartingStrengthRecord

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.game_state import GameConfig, GameState
    from warhammer40k_core.engine.stratagems_model import StratagemCatalogRecord, StratagemUseRecord


@dataclass(frozen=True, slots=True)
class ReplacementEntry:
    use: StratagemUseRecord
    catalog_record: StratagemCatalogRecord
    original_id: str
    occurrence: PrimaryReserveEntryLifecycleOccurrence


def _entries(
    state: GameState, events: tuple[EventRecord, ...], decisions: tuple[DecisionRecord, ...]
) -> tuple[ReplacementEntry, ...]:
    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.effects_resolved
        and isinstance(use.effect_payload, dict)
        and use.effect_payload.get("replacement_in_strategic_reserves") is True
    )
    if not uses:
        return ()
    completions = unit_destruction_completion_events_from_starting_presence(
        state=state,
        model_destroyed_events=tuple(
            (i, event.event_id, event.payload)
            for i, event in enumerate(events)
            if event.event_type == "model_destroyed" and isinstance(event.payload, dict)
        ),
        model_restoration_events=model_restoration_events_for_event_log_interval(
            state=state,
            event_log=EventLog.from_payload([record.to_payload() for record in events]),
            start_order_exclusive=-1,
            decision_records=decisions,
        ),
    )
    entries: list[ReplacementEntry] = []
    consumed: set[str] = set()
    for use in uses:
        matches = [
            (i, reply)
            for i, ev in enumerate(events)
            if ev.event_type == "stratagem_handler_applied"
            and isinstance(ev.payload, dict)
            and ev.payload.get("handler_id") == use.handler_id
            and ev.payload.get("status") == "applied"
            and isinstance(reply := ev.payload.get("replay_payload"), dict)
            and reply.get("use_id") == use.use_id
        ]
        if len(matches) != 1:
            raise GameLifecycleError("Replacement requires one applied handler event.")
        order, data = matches[0]
        authority = validate_finite_stratagem_use_history(
            state=state,
            event_records=events,
            decision_records=decisions,
            use_record=use,
            mutation_index=order,
        )
        trigger = authority.context.trigger_payload
        original = use.target_binding.target_unit_instance_id
        if (
            not isinstance(trigger, dict)
            or original is None
            or authority.context.trigger_kind is not TimingTriggerKind.AFTER_UNIT_DESTROYED
        ):
            raise GameLifecycleError("Replacement lacks a destruction trigger.")
        logical = trigger.get("destroyed_rules_unit_instance_id")
        event_id = trigger.get("destruction_event_id")
        expected = next(
            (
                r.bodyguard_unit_instance_id
                for r in state.starting_attached_unit_records
                if r.player_id == use.player_id and r.attached_unit_instance_id == logical
            ),
            logical,
        )
        if (
            not isinstance(event_id, str)
            or event_id in consumed
            or expected != original
            or trigger.get(DESTROYED_TARGET_UNIT_CONTEXT_KEY) != [original]
            or data.get("destroyed_unit_instance_id") != original
            or not any(
                i < authority.requested_event_index
                and event_id == eid
                and payload["target_unit_instance_id"] == logical
                for i, eid, payload in completions
            )
        ):
            raise GameLifecycleError("Replacement source does not match the completed formation.")
        consumed.add(event_id)
        raw = data.get("reserve_state")
        if not isinstance(raw, dict) or not isinstance(uid := raw.get("unit_instance_id"), str):
            raise GameLifecycleError("Replacement reserve identity is missing.")
        reserve = replacement_reserve(state, use, uid)
        strength = state.starting_strength_record_for_unit(uid)
        if (
            raw != reserve.to_payload()
            or strength.source_id != use.source_id
            or strength.player_id != use.player_id
            or data.get("starting_strength_record") != strength.to_payload()
        ):
            raise GameLifecycleError("Replacement reserve or starting strength drifted.")
        entries.append(
            ReplacementEntry(
                use,
                authority.catalog_record,
                original,
                PrimaryReserveEntryLifecycleOccurrence(
                    event_order=order,
                    historical_unit_instance_id=uid,
                    reserve_entry_state=reserve_entry_evidence_payload(reserve),
                    creates_unit=True,
                ),
            )
        )
    return tuple(sorted(entries, key=lambda x: x.occurrence.event_order))


def validated_primary_reserve_entry_occurrences(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    event_index_by_id: dict[str, int],
) -> tuple[PrimaryReserveEntryLifecycleOccurrence, ...]:
    return tuple(entry.occurrence for entry in _entries(state, event_records, decision_records))


def ability_creation_ids(state: GameState) -> frozenset[str]:
    from warhammer40k_core.engine.cult_ambush_reserve_entry_integrity import roster_creations

    return roster_creations(state)


def ability_creation_orders(
    state: GameState, events: tuple[EventRecord, ...], decisions: tuple[DecisionRecord, ...]
) -> dict[str, int]:
    from warhammer40k_core.engine.cult_ambush_reserve_entry_integrity import (
        authenticated_projections,
    )

    creations = authenticated_projections(state, events, decisions)
    orders = {item.replacement_id: item.event_order for item in creations}
    if len(orders) != len(creations) or frozenset(orders) != ability_creation_ids(state):
        raise GameLifecycleError("Replacement ability creation history drifted.")
    return orders


def authenticated_replacement_armies(
    *,
    state: GameState,
    config: GameConfig,
    armies: tuple[ArmyDefinition, ...],
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
) -> tuple[ArmyDefinition, ...]:
    entries = _entries(state, event_records, decision_records)
    from warhammer40k_core.engine.cult_ambush_reserve_entry_integrity import (
        authenticated_projections,
    )

    projections = list(authenticated_projections(state, event_records, decision_records))
    if entries:
        from warhammer40k_core.engine.faction_content.runtime import (
            build_runtime_content_bundle_for_armies,
        )

        indexes = build_runtime_content_bundle_for_armies(
            config=config, armies=armies
        ).stratagem_indexes_by_player_id
        for entry in entries:
            use = entry.use
            if (
                use.player_id not in indexes
                or entry.catalog_record not in indexes[use.player_id].all_records()
            ):
                raise GameLifecycleError("Inactive replacement source.")
            projections.append(
                ReplacementProjection(
                    entry.occurrence.event_order,
                    use.player_id,
                    use.source_id,
                    entry.original_id,
                    use.stratagem_id,
                    entry.occurrence.historical_unit_instance_id,
                )
            )
    if not projections:
        return armies
    existing = {u.unit_instance_id for a in armies for u in a.units}
    rebuilt = {a.player_id: a for a in armies}
    for creation in sorted(projections, key=lambda item: item.event_order):
        if creation.player_id not in rebuilt:
            raise GameLifecycleError("Inactive replacement owner.")
        army = rebuilt[creation.player_id]
        source = next((u for u in army.units if u.unit_instance_id == creation.original_id), None)
        if source is None:
            raise GameLifecycleError("Unknown replacement source.")
        unit = replacement_component(source, existing, creation.identity_tag)
        strength = StartingStrengthRecord.from_unit(
            player_id=creation.player_id, unit=unit, source_id=creation.source_id
        )
        if (
            unit.unit_instance_id != creation.replacement_id
            or state.starting_strength_record_for_unit(unit.unit_instance_id) != strength
        ):
            raise GameLifecycleError("Replacement does not match its original profiles.")
        existing.add(unit.unit_instance_id)
        rebuilt[creation.player_id] = projected_army_with_unit(army, unit, creation.original_id)
    return tuple(rebuilt[a.player_id] for a in armies)
