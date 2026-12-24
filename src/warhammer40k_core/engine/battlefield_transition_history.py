from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battlefield_state import (
    BattlefieldTransitionBatch,
    BattlefieldTransitionBatchPayload,
    PlacementError,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.geometry.pose import GeometryError

if TYPE_CHECKING:
    from warhammer40k_core.engine.event_log import EventRecord


AUTHORITATIVE_BATTLEFIELD_TRANSITION_EVENT_TYPES = frozenset(
    {
        "battlefield_models_placed",
        "catalog_models_materialized",
        "catalog_setup_reactive_charge_move_completed",
        "charge_move_completed",
        "fight_movement_completed",
        "movement_activation_completed",
        "prebattle_scout_move_completed",
        "reinforcement_unit_arrived",
        "triggered_movement_resolved",
        "unit_disembarked",
    }
)


def authoritative_battlefield_transition_batch_or_none(
    *,
    event: EventRecord,
) -> BattlefieldTransitionBatch | None:
    """Parse only event families that authoritatively mutate battlefield placement."""

    if event.event_type not in AUTHORITATIVE_BATTLEFIELD_TRANSITION_EVENT_TYPES:
        return None
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Battlefield transition event payload is invalid.")
    if event.event_type == "prebattle_scout_move_completed":
        resolution = event.payload.get("resolution")
        if not isinstance(resolution, dict):
            raise GameLifecycleError("Battlefield transition resolution is invalid.")
        raw_transition = resolution.get("transition_batch")
    else:
        raw_transition = event.payload.get("transition_batch")
        if raw_transition is None:
            return None
    if not isinstance(raw_transition, dict):
        raise GameLifecycleError("Battlefield transition batch is invalid.")
    try:
        return BattlefieldTransitionBatch.from_payload(
            cast(BattlefieldTransitionBatchPayload, raw_transition)
        )
    except (GeometryError, KeyError, PlacementError, TypeError) as exc:
        raise GameLifecycleError("Battlefield transition batch is invalid.") from exc


def validated_materialization_mirror_index(history: tuple[EventRecord, ...], index: int) -> int:
    """Authenticate the adjacent placement receipt for one physical creation."""
    if type(index) is not int or not 0 <= index < len(history):
        raise GameLifecycleError("Catalog materialization source index is invalid.")
    source = history[index]
    mirror_index = index + 1
    if mirror_index >= len(history):
        raise GameLifecycleError("Catalog materialization placement mirror is missing.")
    mirror = history[mirror_index]
    payload, receipt = source.payload, mirror.payload
    transition = authoritative_battlefield_transition_batch_or_none(event=source)
    if (
        source.event_type != "catalog_models_materialized"
        or mirror.event_type != "battlefield_models_placed"
        or not isinstance(payload, dict)
        or not isinstance(receipt, dict)
        or type(payload.get("battle_round")) is not int
        or type(receipt.get("battle_round")) is not int
        or receipt.get("source_event_id") != source.event_id
        or receipt.get("placement_kind") != "split_unit"
        or receipt.get("placement_trigger_kind") != "model_placed_on_battlefield"
        or any(
            key not in payload or key not in receipt or receipt[key] != payload[key]
            for key in (
                "game_id",
                "battle_round",
                "source_phase",
                "action_phase",
                "parent_battle_phase",
                "source_rule_id",
                "source_unit_instance_id",
                "model_instance_ids",
                "transition_batch",
            )
        )
        or transition is None
        or transition.removals
        or transition.displacements
        or not transition.placements
        or [row.model_instance_id for row in transition.placements] != payload["model_instance_ids"]
        or authoritative_battlefield_transition_batch_or_none(event=mirror) != transition
    ):
        raise GameLifecycleError("Catalog materialization placement mirror drift.")
    return mirror_index


def prior_fall_back_applied_transition_or_none(
    *,
    event_records: tuple[EventRecord, ...],
    event_index: int,
    event: EventRecord,
) -> BattlefieldTransitionBatch | None:
    """Authenticate a delayed Fall Back terminal event against its applied move."""

    if event.event_type != "movement_activation_completed":
        return None
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Fall Back terminal event payload is invalid.")
    applied_event_id = event.payload.get("fall_back_applied_event_id")
    if applied_event_id is None:
        return None
    if type(applied_event_id) is not str or not applied_event_id:
        raise GameLifecycleError("Fall Back applied event identity is invalid.")
    if event_index < 0 or event_index >= len(event_records) or event_records[event_index] != event:
        raise GameLifecycleError("Fall Back terminal event index is invalid.")
    return prior_fall_back_applied_transition_for_payload_or_none(
        event_records=event_records,
        event_index=event_index,
        payload=event.payload,
        transition=authoritative_battlefield_transition_batch_or_none(event=event),
    )


def prior_fall_back_applied_transition_for_payload_or_none(
    *,
    event_records: tuple[EventRecord, ...],
    event_index: int,
    payload: dict[str, JsonValue],
    transition: BattlefieldTransitionBatch | None,
) -> BattlefieldTransitionBatch | None:
    """Bind a movement context or terminal report to its actual earlier Fall Back."""
    applied_event_id = payload.get("fall_back_applied_event_id")
    if applied_event_id is None:
        return None
    if type(applied_event_id) is not str or not applied_event_id:
        raise GameLifecycleError("Fall Back applied event identity is invalid.")
    matches = tuple(
        candidate
        for candidate in event_records[:event_index]
        if candidate.event_id == applied_event_id
    )
    if len(matches) != 1 or matches[0].event_type != "fall_back_move_applied":
        raise GameLifecycleError("Fall Back applied event authority is missing.")
    applied_payload = matches[0].payload
    if not isinstance(applied_payload, dict):
        raise GameLifecycleError("Fall Back applied event payload is invalid.")
    raw_applied_transition = applied_payload.get("transition_batch")
    if transition is None or not isinstance(raw_applied_transition, dict):
        raise GameLifecycleError("Fall Back applied transition authority is missing.")
    try:
        applied_transition = BattlefieldTransitionBatch.from_payload(
            cast(BattlefieldTransitionBatchPayload, raw_applied_transition)
        )
    except (GeometryError, KeyError, PlacementError, TypeError) as exc:
        raise GameLifecycleError("Fall Back applied transition authority is invalid.") from exc
    if (
        payload.get("movement_phase_action") != "fall_back"
        or applied_payload.get("movement_phase_action") != "fall_back"
        or applied_payload.get("request_id") != payload.get("request_id")
        or applied_payload.get("result_id") != payload.get("result_id")
        or applied_payload.get("unit_instance_id") != payload.get("unit_instance_id")
        or applied_transition != transition
    ):
        raise GameLifecycleError("Fall Back applied event authority drifted.")
    return applied_transition


__all__ = (
    "AUTHORITATIVE_BATTLEFIELD_TRANSITION_EVENT_TYPES",
    "authoritative_battlefield_transition_batch_or_none",
    "prior_fall_back_applied_transition_for_payload_or_none",
    "prior_fall_back_applied_transition_or_none",
    "validated_materialization_mirror_index",
)
