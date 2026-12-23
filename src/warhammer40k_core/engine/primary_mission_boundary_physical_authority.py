from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battlefield_state import (
    BattlefieldRemovalKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementPayload,
    UnitPlacement,
    UnitPlacementPayload,
)
from warhammer40k_core.engine.battlefield_transition_history import (
    authoritative_battlefield_transition_batch_or_none,
    validated_materialization_mirror_index,
)
from warhammer40k_core.engine.damage_allocation import (
    DamageApplication,
    DamageApplicationPayload,
)
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.destroyed_transport_rules_unit_disembark import (
    emergency_disembark_omitted_model_evidence_from_event_payload,
)
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue
from warhammer40k_core.engine.model_ownership_history import (
    catalog_ids_before,
    component_model_history,
    pruned_ids,
)
from warhammer40k_core.engine.mortal_wound_application_authority import (
    validate_direct_mortal_wound_application_event_authority,
)
from warhammer40k_core.engine.mortal_wound_physical_history import (
    apply_logical_death_physical_authority,
    physical_mortal_wound_damage_snapshot_from_event,
)
from warhammer40k_core.engine.movement_decision_authority import (
    EmbarkMovementCompletion,
    movement_event_key,
    validated_embark_movement_completions,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_battlefield_departure import (
    PrimaryBattlefieldDepartureState,
)
from warhammer40k_core.engine.primary_destruction_evidence import (
    PrimaryUnattributedDestructionCause,
)
from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
    PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT,
    PrimaryMissionBoundaryCheckpoint,
    PrimaryMissionBoundaryModelState,
)
from warhammer40k_core.engine.primary_mission_event_decision_authority import (
    validate_physical_transition_decision_authority,
)
from warhammer40k_core.engine.primary_mission_fight_on_death_physical_history import (
    PhysicalAuthorityState as _PhysicalAuthority,
)
from warhammer40k_core.engine.primary_reserve_entry_provider import RESERVE_RESTORATION_EVENT_TYPE
from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
    PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
)
from warhammer40k_core.engine.primary_scoring_physical_anchor import (
    authenticated_scoring_commit_checkpoint,
)
from warhammer40k_core.engine.return_on_death import (
    RETURN_ON_DEATH_SET_BACK_UP_COMPLETED_EVENT_TYPE,
    PendingReturnOnDeath,
    PendingReturnOnDeathPayload,
    ReturnDestroyedTargetScope,
    ReturnRestoreWoundsMode,
)
from warhammer40k_core.engine.scoring import (
    PrimaryUnitDestructionState,
    PrimaryUnitDestructionStatePayload,
)
from warhammer40k_core.engine.unit_destroyed_hooks import (
    model_restoration_events_for_event_log_interval,
)
from warhammer40k_core.geometry.pose import Pose

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

_DESPERATE_ESCAPE_DEPARTURE_SOURCE_PREFIX = "core-rules:desperate-escape:"
_EMERGENCY_DISEMBARK_DEPARTURE_SOURCE_PREFIX = "core-rules:emergency-disembark:"


@dataclass(frozen=True, slots=True)
class PhysicalModelAuthority:
    """Exact authenticated physical state for one model at an event boundary."""

    model_instance_id: str
    presence: str
    pose: Pose | None
    wounds_remaining: int

    def __post_init__(self) -> None:
        if type(self.model_instance_id) is not str or not self.model_instance_id:
            raise GameLifecycleError("Physical model authority identity is invalid.")
        if self.presence not in {
            "battlefield",
            "retained_destroyed",
            "destroyed",
            "embarked",
            "reserves",
            "off_battlefield",
        }:
            raise GameLifecycleError("Physical model authority presence is invalid.")
        if type(self.wounds_remaining) is not int or self.wounds_remaining < 0:
            raise GameLifecycleError("Physical model authority wounds are invalid.")
        if self.presence == "battlefield":
            if type(self.pose) is not Pose or self.wounds_remaining < 1:
                raise GameLifecycleError(
                    "Battlefield physical model authority requires a living pose."
                )
        elif self.presence == "retained_destroyed":
            if type(self.pose) is not Pose or self.wounds_remaining != 0:
                raise GameLifecycleError("Retained destroyed authority requires a zero-wound pose.")
        elif self.pose is not None:
            raise GameLifecycleError(
                "Off-battlefield physical model authority must not retain a pose."
            )


def _reserve_creations(
    state: GameState, events: tuple[EventRecord, ...], decisions: tuple[DecisionRecord, ...]
) -> dict[int, tuple[str, ...]]:
    """Use the paid handler occurrence, never the subsequent placement, as first presence."""
    from warhammer40k_core.engine.objective_control_replacement_history import replacement_orders

    orders = replacement_orders(state, events, decisions)
    if not orders:
        return {}
    created = {
        orders[unit.unit_instance_id]: unit.own_model_ids()
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id in orders
    }
    if len(created) != len(orders):
        raise GameLifecycleError("Physical replacement inventory drifted.")
    return created


def _pending_models(creations: dict[int, tuple[str, ...]], index: int) -> frozenset[str]:
    return frozenset(mid for order, ids in creations.items() if order >= index for mid in ids)


def physical_model_authority_before_event(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    event_index: int,
) -> tuple[PhysicalModelAuthority, ...]:
    """Reconstruct exact physical rows before one event and bind them to final state."""

    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Physical event-bound authority requires GameState.")
    if type(event_records) is not tuple or any(
        type(event) is not EventRecord for event in event_records
    ):
        raise GameLifecycleError("Physical event-bound authority requires events.")
    if type(decision_records) is not tuple or any(
        type(record) is not DecisionRecord for record in decision_records
    ):
        raise GameLifecycleError("Physical event-bound authority requires decisions.")
    if type(event_index) is not int or not 0 <= event_index < len(event_records):
        raise GameLifecycleError("Physical event-bound authority index is invalid.")

    validate_direct_mortal_wound_application_event_authority(
        state=state,
        event_records=event_records,
    )
    _validate_model_restoration_event_decision_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
    )
    validate_physical_transition_decision_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
    )
    if any(event.event_type == "fight_on_death_model_awaiting_attack" for event in event_records):
        from warhammer40k_core.engine.fight_model_authority_history import (
            build_model_authority_timeline,
        )

        build_model_authority_timeline(
            state=state,
            event_records=event_records,
            decision_records=decision_records,
        )

    embark_movement_completions = validated_embark_movement_completions(
        event_records=event_records, decision_records=decision_records
    )
    current = _current_authority_by_model(state=state)
    current_model_ids = frozenset(current)
    initial_model_ids = _initial_model_ids(state=state)
    if not initial_model_ids <= current_model_ids:
        raise GameLifecycleError("Physical event-bound initial model inventory drifted.")
    model_ids_by_rules_unit_id = _model_ids_by_rules_unit_id(state=state)
    starting_wounds_by_model_id = _starting_wounds_by_model_id(state=state)
    destruction_by_id = _primary_unit_destruction_by_id(state=state)
    departure_by_id = _primary_battlefield_departure_by_id(state=state)
    no_trigger_destroyed_departure_ids = _no_trigger_destroyed_departure_ids(state=state)
    creations = _reserve_creations(state, event_records, decision_records)
    before = _physical_authority_before_event(
        creations=creations,
        state=state,
        event_records=event_records,
        event_index=event_index,
        expected_game_id=state.game_id,
        expected_battlefield_id=_current_battlefield_id(state=state),
        allowed_model_ids=current_model_ids,
        initial_model_ids=initial_model_ids,
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )
    pending = _pending_models(creations, event_index)
    available = catalog_ids_before(current_model_ids, event_records, event_index) - pending
    if not frozenset(before) <= available:
        raise GameLifecycleError("Physical event-bound model inventory drifted.")
    replay_start_index = event_index
    forward_anchor = _forward_scoring_commit_anchor_or_none(
        creations=creations,
        state=state,
        event_records=event_records,
        event_index=event_index,
        expected_game_id=state.game_id,
        expected_battlefield_id=_current_battlefield_id(state=state),
        allowed_model_ids=available,
        initial_model_ids=catalog_ids_before(initial_model_ids, event_records, event_index),
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )
    if forward_anchor is not None:
        anchor_index, checkpoint, anchor_authority = forward_anchor
        for row in checkpoint.model_states:
            preceding = before.get(row.model_instance_id)
            if preceding is not None:
                _validate_row_against_authority(
                    row=row,
                    authority=preceding,
                    context="preceding",
                )
        before.update(anchor_authority)
        replay_start_index = anchor_index + 1
    # Inventory individual events without inventing an unanchored state chain:
    # damage alone records wounds, so a later displacement cannot be validated
    # against that partial row. The complete chain is checked below from `before`.
    later_mutated_model_ids = {
        model_id
        for event in event_records[replay_start_index:]
        for model_id in (
            pruned_ids(event)
            or _physical_authority_by_model(
                (event,),
                event_history=event_records,
                model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
                starting_wounds_by_model_id=starting_wounds_by_model_id,
                destruction_by_id=destruction_by_id,
                departure_by_id=departure_by_id,
                no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
                embark_movement_completions=embark_movement_completions,
            )
        )
    }
    for model_instance_id, current_authority in current.items():
        # These models enter during forward replay, never from the terminal roster.
        if model_instance_id not in available:
            continue
        prior = before.get(model_instance_id)
        if (
            prior is not None
            and prior.presence is not None
            and prior.wounds_remaining is not None
            and (prior.presence != "battlefield" or prior.pose is not None)
        ):
            continue
        if model_instance_id in later_mutated_model_ids:
            raise GameLifecycleError(
                "Physical event-bound history lacks an exact pre-mutation anchor."
            )
        before[model_instance_id] = current_authority
    later = _physical_authority_by_model(
        event_records[replay_start_index:],
        creations=creations,
        start_index=replay_start_index,
        event_history=event_records,
        initial=before,
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )
    if frozenset(later) != current_model_ids:
        raise GameLifecycleError("Physical event-bound terminal inventory drifted.")
    for model_instance_id, authority in later.items():
        terminal_authority = current.get(model_instance_id)
        if terminal_authority is None:
            raise GameLifecycleError("Physical event-bound model inventory drifted.")
        _validate_authority_against_current(
            model_instance_id=model_instance_id,
            authority=authority,
            current=terminal_authority,
        )

    rows: list[PhysicalModelAuthority] = []
    for model_instance_id, authority in sorted(before.items()):
        if authority.presence is None or authority.wounds_remaining is None:
            raise GameLifecycleError("Physical event-bound authority is incomplete.")
        if authority.presence == "battlefield" and authority.pose is None:
            raise GameLifecycleError(
                "Physical event-bound battlefield model lacks exact pose authority."
            )
        rows.append(
            PhysicalModelAuthority(
                model_instance_id=model_instance_id,
                presence=(
                    "retained_destroyed"
                    if authority.presence == "battlefield" and authority.wounds_remaining == 0
                    else authority.presence
                ),
                pose=authority.pose,
                wounds_remaining=authority.wounds_remaining,
            )
        )
    return tuple(rows)


def _forward_scoring_commit_anchor_or_none(
    *,
    creations: dict[int, tuple[str, ...]],
    state: GameState,
    event_records: tuple[EventRecord, ...],
    event_index: int,
    expected_game_id: str,
    expected_battlefield_id: str,
    allowed_model_ids: frozenset[str],
    initial_model_ids: frozenset[str],
    model_ids_by_rules_unit_id: dict[str, tuple[str, ...]],
    starting_wounds_by_model_id: dict[str, int],
    destruction_by_id: dict[str, PrimaryUnitDestructionState],
    departure_by_id: dict[str, PrimaryBattlefieldDepartureState],
    no_trigger_destroyed_departure_ids: frozenset[str],
    embark_movement_completions: tuple[EmbarkMovementCompletion, ...],
) -> (
    tuple[
        int,
        PrimaryMissionBoundaryCheckpoint,
        dict[str, _PhysicalAuthority],
    ]
    | None
):
    """Return the first exact scoring checkpoint before any later physical mutation."""

    for anchor_index, event in enumerate(
        event_records[event_index:],
        start=event_index,
    ):
        if (
            pruned_ids(event)
            or anchor_index in creations
            or _physical_authority_by_model(
                (event,),
                event_history=event_records,
                model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
                starting_wounds_by_model_id=starting_wounds_by_model_id,
                destruction_by_id=destruction_by_id,
                departure_by_id=departure_by_id,
                no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
                embark_movement_completions=embark_movement_completions,
            )
        ):
            return None
        if event.event_type != PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT:
            continue
        checkpoint = authenticated_scoring_commit_checkpoint(
            state=state,
            event_records=event_records,
            anchor_index=anchor_index,
        )
        authority = _checkpoint_authority(
            checkpoint=checkpoint,
            expected_game_id=expected_game_id,
            expected_battlefield_id=expected_battlefield_id,
            allowed_model_ids=allowed_model_ids,
            required_model_ids=initial_model_ids,
        )
        if frozenset(authority) != allowed_model_ids:
            raise GameLifecycleError("Primary scoring-commit physical anchor inventory drifted.")
        return anchor_index, checkpoint, authority
    return None


def primary_mission_model_placements_from_checkpoint(
    *,
    state: GameState,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    subsequent_events: tuple[EventRecord, ...] = (),
) -> tuple[ModelPlacement, ...]:
    """Return exact placements frozen by one authenticated boundary checkpoint."""
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Primary mission checkpoint positions require GameState.")
    if type(checkpoint) is not PrimaryMissionBoundaryCheckpoint:
        raise GameLifecycleError("Primary mission checkpoint positions require a typed checkpoint.")
    current_model_ids = frozenset(_current_authority_by_model(state=state))
    initial_model_ids = _initial_model_ids(state=state)
    if not initial_model_ids <= current_model_ids:
        raise GameLifecycleError("Primary mission initial model inventory drifted.")
    authority = _checkpoint_authority(
        checkpoint=checkpoint,
        expected_game_id=state.game_id,
        expected_battlefield_id=_current_battlefield_id(state=state),
        allowed_model_ids=catalog_ids_before(current_model_ids, subsequent_events, 0),
        required_model_ids=catalog_ids_before(initial_model_ids, subsequent_events, 0),
    )
    return _model_placements_from_authority(state=state, authority=authority)


def _model_placements_from_authority(
    *,
    state: GameState,
    authority: dict[str, _PhysicalAuthority],
) -> tuple[ModelPlacement, ...]:
    identity_by_model_id = {
        model.model_instance_id: (
            army.army_id,
            army.player_id,
            unit.unit_instance_id,
            unit.split_origin,
        )
        for army in state.army_definitions
        for unit in army.units
        for model in component_model_history(state, unit)
    }
    placements: list[ModelPlacement] = []
    for model_instance_id, row in sorted(authority.items()):
        identity = identity_by_model_id.get(model_instance_id)
        if identity is None:
            raise GameLifecycleError("Primary scoring position history model inventory drifted.")
        if row.presence != "battlefield":
            continue
        if row.pose is None:
            raise GameLifecycleError(
                "Primary scoring position history battlefield model lacks a pose."
            )
        army_id, player_id, unit_instance_id, split_origin = identity
        placements.append(
            ModelPlacement(
                army_id=army_id,
                player_id=player_id,
                unit_instance_id=unit_instance_id,
                model_instance_id=model_instance_id,
                pose=row.pose,
                split_origin=split_origin,
            )
        )
    return tuple(placements)


def validate_primary_mission_boundary_physical_authority(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    checkpoint_index: int,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> None:
    validate_direct_mortal_wound_application_event_authority(
        state=state,
        event_records=event_records,
    )
    _validate_model_restoration_event_decision_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
    )
    validate_physical_transition_decision_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
    )
    embark_movement_completions = validated_embark_movement_completions(
        event_records=event_records, decision_records=decision_records
    )
    current = _current_authority_by_model(state=state)
    current_model_ids = frozenset(current)
    initial_model_ids = _initial_model_ids(state=state)
    model_ids_by_rules_unit_id = _model_ids_by_rules_unit_id(state=state)
    starting_wounds_by_model_id = _starting_wounds_by_model_id(state=state)
    destruction_by_id = _primary_unit_destruction_by_id(state=state)
    departure_by_id = _primary_battlefield_departure_by_id(state=state)
    no_trigger_destroyed_departure_ids = _no_trigger_destroyed_departure_ids(state=state)
    if not initial_model_ids <= current_model_ids:
        raise GameLifecycleError("Primary mission initial model inventory drifted.")
    creations = _reserve_creations(state, event_records, decision_records)
    before = _physical_authority_before_event(
        creations=creations,
        state=state,
        event_records=event_records,
        event_index=checkpoint_index,
        expected_game_id=checkpoint.game_id,
        expected_battlefield_id=checkpoint.battlefield_id,
        allowed_model_ids=current_model_ids,
        initial_model_ids=initial_model_ids,
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )
    checkpoint_authority = _checkpoint_authority(
        checkpoint=checkpoint,
        expected_game_id=state.game_id,
        expected_battlefield_id=_current_battlefield_id(state=state),
        allowed_model_ids=catalog_ids_before(current_model_ids, event_records, checkpoint_index)
        - _pending_models(creations, checkpoint_index),
        required_model_ids=frozenset(before)
        | catalog_ids_before(initial_model_ids, event_records, checkpoint_index),
    )
    later_records = event_records[checkpoint_index + 1 :]
    later = _physical_authority_by_model(
        later_records,
        creations=creations,
        start_index=checkpoint_index + 1,
        event_history=event_records,
        initial=checkpoint_authority,
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )
    for row in checkpoint.model_states:
        preceding = before.get(row.model_instance_id)
        if preceding is not None:
            _validate_row_against_authority(row=row, authority=preceding, context="preceding")
    for model_instance_id, authority in later.items():
        current_authority = current.get(model_instance_id)
        if current_authority is None:
            raise GameLifecycleError("Primary mission physical history model inventory drifted.")
        _validate_authority_against_current(
            model_instance_id=model_instance_id,
            authority=authority,
            current=current_authority,
        )


def primary_mission_boundary_physical_event_model_ids(
    event: EventRecord, *, event_records: tuple[EventRecord, ...]
) -> tuple[str, ...]:
    """Return model IDs mutated by an authenticated physical event family."""

    if removed := pruned_ids(event):
        return tuple(sorted(removed))
    return tuple(sorted(_physical_authority_by_model((event,), event_history=event_records)))


def _validate_model_restoration_event_decision_authority(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
) -> None:
    if not any(
        event.event_type
        in {
            "healing_step_resolved",
            RETURN_ON_DEATH_SET_BACK_UP_COMPLETED_EVENT_TYPE,
            RESERVE_RESTORATION_EVENT_TYPE,
        }
        for event in event_records
    ):
        return
    event_log = EventLog.from_payload([event.to_payload() for event in event_records])
    model_restoration_events_for_event_log_interval(
        state=state,
        event_log=event_log,
        start_order_exclusive=-1,
        decision_records=decision_records,
    )


def _physical_authority_by_model(
    event_records: tuple[EventRecord, ...],
    *,
    event_history: tuple[EventRecord, ...],
    initial: dict[str, _PhysicalAuthority] | None = None,
    creations: dict[int, tuple[str, ...]] | None = None,
    start_index: int = 0,
    model_ids_by_rules_unit_id: dict[str, tuple[str, ...]] | None = None,
    starting_wounds_by_model_id: dict[str, int] | None = None,
    destruction_by_id: dict[str, PrimaryUnitDestructionState] | None = None,
    departure_by_id: dict[str, PrimaryBattlefieldDepartureState] | None = None,
    no_trigger_destroyed_departure_ids: frozenset[str] = frozenset(),
    embark_movement_completions: tuple[EmbarkMovementCompletion, ...] = (),
) -> dict[str, _PhysicalAuthority]:
    authority = {} if initial is None else dict(initial)
    embark_moves = {row.request_event_id: row for row in embark_movement_completions}
    completed_embark_moves = frozenset(
        row.completion_event_id for row in embark_movement_completions
    )
    applied_fall_back_transitions: dict[tuple[str, str], BattlefieldTransitionBatch] = {}
    applied_direct_mortal_wound_damage: dict[str, set[DamageApplication]] = {}
    # A restored prefix may end between creation and its placement receipt.
    mirror_index: int | None = None
    if (
        initial is not None
        and start_index > 0
        and event_history[start_index - 1].event_type == "catalog_models_materialized"
    ):
        mirror_index = validated_materialization_mirror_index(event_history, start_index - 1)
    for index, event in enumerate(event_records, start_index):
        for mid in pruned_ids(event):
            if authority.pop(mid, None) != _PhysicalAuthority("destroyed", None, 0):
                raise GameLifecycleError("Catalog handoff requires a destroyed historical model.")
        if creations and index in creations:
            for model_id in creations[index]:
                if model_id in authority:
                    raise GameLifecycleError("Physical model predates its replacement receipt.")
                wounds = _starting_wounds_for_initial_placement(
                    model_instance_id=model_id,
                    starting_wounds_by_model_id=starting_wounds_by_model_id,
                )
                authority[model_id] = _PhysicalAuthority("reserves", None, wounds)
        damage_snapshot = physical_mortal_wound_damage_snapshot_from_event(
            event, event_records=event_history
        )
        if damage_snapshot is not None:
            application_id, applications, expected_presence = damage_snapshot
            applied = applied_direct_mortal_wound_damage.setdefault(application_id, set())
            for damage in applications:
                if damage in applied:
                    continue
                _apply_damage_application(
                    authority=authority, damage=damage, expected_presence=expected_presence
                )
                applied.add(damage)
        transition = authoritative_battlefield_transition_batch_or_none(event=event)
        # Single-event queries inventory physical evidence independently. Only
        # collapse a receipt when this traversal applied its source placement.
        if event.event_type == "catalog_models_materialized":
            source_index = event_history.index(event) if len(event_records) == 1 else index
            mirror_index = validated_materialization_mirror_index(event_history, source_index)
        elif index == mirror_index:
            transition = None
        if (embark_move := embark_moves.get(event.event_id)) is not None:
            # Accepted movement is applied before the Embark choice is requested.
            transition = embark_move.transition_at_request
        if event.event_type == "fall_back_move_applied":
            transition = authoritative_battlefield_transition_batch_or_none(
                event=EventRecord(
                    event_id=event.event_id,
                    event_type="movement_activation_completed",
                    payload=event.payload,
                )
            )
            event_key = movement_event_key(event)
            if transition is None or event_key in applied_fall_back_transitions:
                raise GameLifecycleError("Fall Back applied transition authority drifted.")
            applied_fall_back_transitions[event_key] = transition
        elif event.event_type == "movement_activation_completed":
            event_key = movement_event_key(event)
            applied_transition = applied_fall_back_transitions.get(event_key)
            if applied_transition is not None:
                if transition != applied_transition:
                    raise GameLifecycleError("Fall Back terminal transition authority drifted.")
                transition = None
            elif (
                isinstance(event.payload, dict)
                and event.payload.get("fall_back_applied_event_id") is not None
            ):
                transition = None
        if event.event_id in completed_embark_moves:
            transition = None
        if transition is not None:
            _apply_transition(
                authority=authority,
                transition=transition,
                starting_wounds_by_model_id=starting_wounds_by_model_id,
                preserve_destroyed_wounds_for_model_ids=(
                    _desperate_escape_transition_model_ids(
                        event=event,
                        movement_payload=None
                        if embark_move is None
                        else embark_move.movement_payload,
                        departure_by_id=departure_by_id,
                    )
                ),
            )
        if event.event_type == "unit_disembarked":
            _apply_destroyed_transport_disembark_omitted_model_destruction(
                authority=authority,
                event=event,
            )
        if event.event_type == "model_logical_death_recorded":
            apply_logical_death_physical_authority(authority=authority, event=event)
        elif event.event_type == "attack_sequence_step":
            _apply_damage_step(authority=authority, event=event)
        elif event.event_type == "healing_step_resolved":
            _apply_healing_step(
                authority=authority,
                event=event,
                starting_wounds_by_model_id=starting_wounds_by_model_id,
            )
        elif event.event_type == "model_destroyed":
            _apply_model_destroyed(authority=authority, event=event)
        elif event.event_type == "primary_battlefield_departure_recorded":
            _apply_departure(
                authority=authority,
                event=event,
                departure_by_id=departure_by_id,
                no_trigger_destroyed_departure_ids=(no_trigger_destroyed_departure_ids),
            )
        elif event.event_type == "primary_unit_destruction_recorded":
            _apply_primary_unit_destruction(
                authority=authority,
                event=event,
                model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
                destruction_by_id=destruction_by_id,
            )
        elif event.event_type == RESERVE_RESTORATION_EVENT_TYPE:
            _apply_reserve_restoration(authority=authority, event=event)
        elif event.event_type == RETURN_ON_DEATH_SET_BACK_UP_COMPLETED_EVENT_TYPE:
            _apply_return_on_death_restoration(
                authority=authority,
                event=event,
                starting_wounds_by_model_id=starting_wounds_by_model_id,
            )
    return authority


def _apply_destroyed_transport_disembark_omitted_model_destruction(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
) -> None:
    evidence = emergency_disembark_omitted_model_evidence_from_event_payload(event.payload)
    if evidence is None or not evidence.destroyed_model_instance_ids:
        return
    if set(evidence.placed_model_instance_ids).intersection(evidence.destroyed_model_instance_ids):
        raise GameLifecycleError("Destroyed Transport omitted-model authority overlaps placement.")
    for model_id in evidence.destroyed_model_instance_ids:
        prior = authority.get(model_id)
        if prior is not None and prior.presence == "battlefield":
            raise GameLifecycleError("Destroyed Transport omitted-model history is discontinuous.")
        authority[model_id] = _PhysicalAuthority(
            presence="destroyed",
            pose=None,
            wounds_remaining=0,
        )


def _physical_authority_before_event(
    *,
    creations: dict[int, tuple[str, ...]],
    state: GameState,
    event_records: tuple[EventRecord, ...],
    event_index: int,
    expected_game_id: str,
    expected_battlefield_id: str,
    allowed_model_ids: frozenset[str],
    initial_model_ids: frozenset[str],
    model_ids_by_rules_unit_id: dict[str, tuple[str, ...]],
    starting_wounds_by_model_id: dict[str, int],
    destruction_by_id: dict[str, PrimaryUnitDestructionState],
    departure_by_id: dict[str, PrimaryBattlefieldDepartureState],
    no_trigger_destroyed_departure_ids: frozenset[str],
    embark_movement_completions: tuple[EmbarkMovementCompletion, ...],
) -> dict[str, _PhysicalAuthority]:
    from warhammer40k_core.engine.starting_transport_physical_authority import (
        starting_transport_physical_authority,
    )

    authority = starting_transport_physical_authority(
        state=state, event_records=event_records[:event_index]
    )
    segment_start = 0
    for prior_index, event in enumerate(event_records[:event_index]):
        if event.event_type == PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT:
            prior_checkpoint = PrimaryMissionBoundaryCheckpoint.from_payload(event.payload)
        elif event.event_type == PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT:
            prior_checkpoint = authenticated_scoring_commit_checkpoint(
                state=state,
                event_records=event_records,
                anchor_index=prior_index,
            )
        else:
            continue
        authority = _physical_authority_by_model(
            event_records[segment_start:prior_index],
            creations=creations,
            start_index=segment_start,
            event_history=event_records,
            initial=authority,
            model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
            starting_wounds_by_model_id=starting_wounds_by_model_id,
            destruction_by_id=destruction_by_id,
            departure_by_id=departure_by_id,
            no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
            embark_movement_completions=embark_movement_completions,
        )
        seeded = _checkpoint_authority(
            checkpoint=prior_checkpoint,
            expected_game_id=expected_game_id,
            expected_battlefield_id=expected_battlefield_id,
            allowed_model_ids=catalog_ids_before(allowed_model_ids, event_records, prior_index)
            - _pending_models(creations, prior_index),
            required_model_ids=frozenset(authority)
            | catalog_ids_before(initial_model_ids, event_records, prior_index),
        )
        for row in prior_checkpoint.model_states:
            preceding = authority.get(row.model_instance_id)
            if preceding is not None:
                _validate_row_against_authority(
                    row=row,
                    authority=preceding,
                    context="preceding",
                )
        authority.update(seeded)
        segment_start = prior_index + 1
    return _physical_authority_by_model(
        event_records[segment_start:event_index],
        creations=creations,
        start_index=segment_start,
        event_history=event_records,
        initial=authority,
        model_ids_by_rules_unit_id=model_ids_by_rules_unit_id,
        starting_wounds_by_model_id=starting_wounds_by_model_id,
        destruction_by_id=destruction_by_id,
        departure_by_id=departure_by_id,
        no_trigger_destroyed_departure_ids=no_trigger_destroyed_departure_ids,
        embark_movement_completions=embark_movement_completions,
    )


def _checkpoint_authority(
    *,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    expected_game_id: str,
    expected_battlefield_id: str,
    allowed_model_ids: frozenset[str],
    required_model_ids: frozenset[str],
) -> dict[str, _PhysicalAuthority]:
    if (
        checkpoint.game_id != expected_game_id
        or checkpoint.battlefield_id != expected_battlefield_id
    ):
        raise GameLifecycleError("Primary mission checkpoint physical context drifted.")
    authority = {
        row.model_instance_id: _PhysicalAuthority(
            presence=row.presence,
            pose=_checkpoint_pose(row),
            wounds_remaining=row.wounds_remaining,
        )
        for row in checkpoint.model_states
    }
    if len(authority) != len(checkpoint.model_states):
        raise GameLifecycleError("Primary mission checkpoint model authority is duplicated.")
    checkpoint_model_ids = frozenset(authority)
    if not checkpoint_model_ids <= allowed_model_ids:
        raise GameLifecycleError("Primary mission checkpoint model authority inventory drifted.")
    if not required_model_ids <= checkpoint_model_ids:
        raise GameLifecycleError("Primary mission checkpoint model authority inventory regressed.")
    return authority


def _apply_transition(
    *,
    authority: dict[str, _PhysicalAuthority],
    transition: BattlefieldTransitionBatch,
    starting_wounds_by_model_id: dict[str, int] | None = None,
    preserve_destroyed_wounds_for_model_ids: frozenset[str] = frozenset(),
) -> None:
    for placement in transition.placements:
        prior = authority.get(placement.model_instance_id)
        if prior is not None and prior.presence == "battlefield":
            raise GameLifecycleError("Primary mission placement history starts on battlefield.")
        authority[placement.model_instance_id] = _PhysicalAuthority(
            presence="battlefield",
            pose=placement.pose,
            wounds_remaining=(
                _starting_wounds_for_initial_placement(
                    model_instance_id=placement.model_instance_id,
                    starting_wounds_by_model_id=starting_wounds_by_model_id,
                )
                if prior is None
                else prior.wounds_remaining
            ),
        )
    for displacement in transition.displacements:
        prior = authority.get(displacement.model_instance_id)
        if prior is not None and (
            prior.presence != "battlefield" or prior.pose != displacement.start_pose
        ):
            raise GameLifecycleError("Primary mission displacement history is discontinuous.")
        authority[displacement.model_instance_id] = _PhysicalAuthority(
            presence="battlefield",
            pose=displacement.end_pose,
            wounds_remaining=None if prior is None else prior.wounds_remaining,
        )
    for removal in transition.removals:
        prior = authority.get(removal.model_instance_id)
        preserve_destroyed_wounds = (
            removal.removal_kind is BattlefieldRemovalKind.DESTROYED
            and removal.model_instance_id in preserve_destroyed_wounds_for_model_ids
        )
        if (
            prior is not None
            and prior.presence != "battlefield"
            and not (preserve_destroyed_wounds and prior.presence == "off_battlefield")
        ):
            raise GameLifecycleError("Primary mission removal history is discontinuous.")
        if preserve_destroyed_wounds and prior is not None and prior.presence == "off_battlefield":
            continue
        authority[removal.model_instance_id] = _authority_after_removal(
            prior=prior,
            removal_kind=removal.removal_kind,
            preserve_wounds_on_destroyed=preserve_destroyed_wounds,
        )


def _starting_wounds_for_initial_placement(
    *,
    model_instance_id: str,
    starting_wounds_by_model_id: dict[str, int] | None,
) -> int | None:
    if starting_wounds_by_model_id is None:
        return None
    wounds = starting_wounds_by_model_id.get(model_instance_id)
    if wounds is None:
        raise GameLifecycleError("Physical placement model lacks starting-wounds authority.")
    return wounds


def _desperate_escape_transition_model_ids(
    *,
    event: EventRecord,
    departure_by_id: dict[str, PrimaryBattlefieldDepartureState] | None,
    movement_payload: dict[str, JsonValue] | None = None,
) -> frozenset[str]:
    if movement_payload is None and event.event_type not in {
        "fall_back_move_applied",
        "movement_activation_completed",
    }:
        return frozenset()
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission movement event payload is invalid.")
    movement_payload = event.payload if movement_payload is None else movement_payload
    if event.event_type == "fall_back_move_applied":
        raw_movement_payload = event.payload.get("movement_payload")
        if not isinstance(raw_movement_payload, dict):
            raise GameLifecycleError("Primary mission Fall Back applied payload is invalid.")
        movement_payload = raw_movement_payload
    mutation_id = movement_payload.get("desperate_escape_source_mutation_id")
    if mutation_id is None:
        return frozenset()
    if type(mutation_id) is not str or not mutation_id:
        raise GameLifecycleError("Primary mission Desperate Escape mutation identity is invalid.")
    raw_model_ids = movement_payload.get("destroyed_model_ids")
    if not isinstance(raw_model_ids, list) or any(
        type(model_id) is not str or not model_id for model_id in raw_model_ids
    ):
        raise GameLifecycleError("Primary mission Desperate Escape model evidence is invalid.")
    event_model_ids = frozenset(cast(list[str], raw_model_ids))
    if len(event_model_ids) != len(raw_model_ids):
        raise GameLifecycleError("Primary mission Desperate Escape model evidence is duplicated.")
    if departure_by_id is None:
        return event_model_ids
    expected_source_prefix = f"{_DESPERATE_ESCAPE_DEPARTURE_SOURCE_PREFIX}{mutation_id}:"
    departure_model_ids = frozenset(
        model_id
        for departure in departure_by_id.values()
        if departure.source_id.startswith(expected_source_prefix)
        for model_id in departure.removed_model_instance_ids
    )
    if event_model_ids != departure_model_ids:
        raise GameLifecycleError("Primary mission Desperate Escape departure evidence drifted.")
    return event_model_ids


def _apply_damage_step(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
) -> None:
    if not isinstance(event.payload, dict) or event.payload.get("step") != "damage":
        return
    step_payload = event.payload.get("payload")
    if not isinstance(step_payload, dict):
        raise GameLifecycleError("Primary mission damage-step payload is invalid.")
    raw_damage = step_payload.get("damage_application")
    if raw_damage is None:
        return
    if not isinstance(raw_damage, dict):
        raise GameLifecycleError("Primary mission damage authority payload is invalid.")
    damage = DamageApplication.from_payload(cast(DamageApplicationPayload, raw_damage))
    _apply_damage_application(authority=authority, damage=damage)


def _apply_damage_application(
    *,
    authority: dict[str, _PhysicalAuthority],
    damage: DamageApplication,
    expected_presence: str = "battlefield",
) -> None:
    prior = authority.get(damage.model_instance_id)
    expected_presences = {expected_presence}
    if expected_presence == "embarked":
        expected_presences.add("off_battlefield")
    elif expected_presence == "unplaced":
        expected_presences.update(("embarked", "reserves", "off_battlefield"))
    if prior is not None and (
        prior.wounds_remaining == damage.final_wounds_remaining
        and prior.presence
        in (
            {"destroyed", None, *expected_presences}
            if damage.destroyed
            else {None, *expected_presences}
        )
    ):
        return
    if prior is not None and (
        (
            prior.wounds_remaining is not None
            and prior.wounds_remaining != damage.starting_wounds_remaining
        )
        or (prior.presence is not None and prior.presence not in expected_presences)
    ):
        raise GameLifecycleError("Primary mission damage history is discontinuous.")
    authority[damage.model_instance_id] = _PhysicalAuthority(
        presence=None if prior is None else prior.presence,
        pose=None if prior is None else prior.pose,
        wounds_remaining=damage.final_wounds_remaining,
    )


def _apply_healing_step(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
    starting_wounds_by_model_id: dict[str, int] | None,
) -> None:
    from warhammer40k_core.engine.healing import (
        HealingStep,
        HealingStepKind,
        HealingStepPayload,
    )

    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission healing-step payload is invalid.")
    raw_step = event.payload.get("step")
    if not isinstance(raw_step, dict):
        raise GameLifecycleError("Primary mission healing authority payload is invalid.")
    step = HealingStep.from_payload(cast(HealingStepPayload, raw_step))
    prior = None if step.model_instance_id is None else authority.get(step.model_instance_id)
    if (
        prior is not None
        and step.starting_wounds_remaining is not None
        and prior.wounds_remaining is not None
        and prior.wounds_remaining != step.starting_wounds_remaining
    ):
        raise GameLifecycleError("Primary mission healing history is discontinuous.")
    if step.transition_batch is not None:
        _apply_transition(
            authority=authority,
            transition=step.transition_batch,
            starting_wounds_by_model_id=starting_wounds_by_model_id,
        )
    if step.model_instance_id is None or step.final_wounds_remaining is None:
        return
    updated = authority.get(step.model_instance_id)
    presence = None if updated is None else updated.presence
    pose = None if updated is None else updated.pose
    if step.step_kind is HealingStepKind.REVIVE_MODEL_EMBARKED:
        presence, pose = "embarked", None
    elif step.step_kind is HealingStepKind.REVIVE_MODEL_IN_RESERVES:
        presence, pose = "reserves", None
    elif step.step_kind is HealingStepKind.REVIVE_MODEL_DESTROYED_NO_CAPACITY:
        presence, pose = "destroyed", None
    authority[step.model_instance_id] = _PhysicalAuthority(
        presence=presence,
        pose=pose,
        wounds_remaining=step.final_wounds_remaining,
    )


def _apply_model_destroyed(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
) -> None:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission destroyed-model payload is invalid.")
    model_id = event.payload.get("model_instance_id")
    if type(model_id) is not str:
        raise GameLifecycleError("Primary mission destroyed-model identity is invalid.")
    authority[model_id] = _PhysicalAuthority(
        presence="destroyed",
        pose=None,
        wounds_remaining=0,
    )


def _apply_departure(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
    departure_by_id: dict[str, PrimaryBattlefieldDepartureState] | None,
    no_trigger_destroyed_departure_ids: frozenset[str],
) -> None:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission departure payload is invalid.")
    departure = PrimaryBattlefieldDepartureState.from_payload(
        event.payload.get("primary_battlefield_departure_state")
    )
    if departure_by_id is not None and departure_by_id.get(departure.departure_id) != departure:
        raise GameLifecycleError("Primary mission departure event authority drifted.")
    for model_id in departure.removed_model_instance_ids:
        prior = authority.get(model_id)
        authority[model_id] = _authority_after_removal(
            prior=prior,
            removal_kind=departure.removal_kind,
            preserve_wounds_on_destroyed=(
                departure.departure_id in no_trigger_destroyed_departure_ids
            ),
        )


def _apply_primary_unit_destruction(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
    model_ids_by_rules_unit_id: dict[str, tuple[str, ...]] | None,
    destruction_by_id: dict[str, PrimaryUnitDestructionState] | None,
) -> None:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission unit-destruction payload is invalid.")
    raw_destruction = event.payload.get("primary_unit_destruction_state")
    if not isinstance(raw_destruction, dict):
        raise GameLifecycleError("Primary mission unit-destruction authority payload is invalid.")
    destruction = PrimaryUnitDestructionState.from_payload(
        cast(PrimaryUnitDestructionStatePayload, raw_destruction)
    )
    if destruction_by_id is not None and (
        destruction_by_id.get(destruction.destruction_id) != destruction
    ):
        raise GameLifecycleError("Primary mission unit-destruction event authority drifted.")
    if destruction.unattributed_cause is not PrimaryUnattributedDestructionCause.RESERVE_DEADLINE:
        return
    if model_ids_by_rules_unit_id is None:
        return
    model_ids = model_ids_by_rules_unit_id.get(destruction.destroyed_unit_instance_id)
    if model_ids is None:
        raise GameLifecycleError("Primary mission reserve destruction unit inventory drifted.")
    for model_id in model_ids:
        authority[model_id] = _authority_after_removal(
            prior=authority.get(model_id),
            removal_kind=BattlefieldRemovalKind.DESTROYED,
        )


def _apply_reserve_restoration(
    *, authority: dict[str, _PhysicalAuthority], event: EventRecord
) -> None:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Reserve restoration physical authority must be an object.")
    model_id = event.payload.get("model_instance_id")
    wounds = event.payload.get("wounds_remaining")
    if type(model_id) is not str or type(wounds) is not int or wounds < 1:
        raise GameLifecycleError("Reserve restoration model identity or wounds are invalid.")
    prior = authority.get(model_id)
    if prior is not None and (prior.presence != "destroyed" or prior.wounds_remaining != 0):
        raise GameLifecycleError("Reserve restoration requires a destroyed model before entry.")
    authority[model_id] = _PhysicalAuthority(
        presence="reserves",
        pose=None,
        wounds_remaining=wounds,
    )


def _apply_return_on_death_restoration(
    *,
    authority: dict[str, _PhysicalAuthority],
    event: EventRecord,
    starting_wounds_by_model_id: dict[str, int] | None,
) -> None:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError("Primary mission return-on-death payload is invalid.")
    raw_pending = event.payload.get("pending")
    raw_placement = event.payload.get("placement")
    if not isinstance(raw_pending, dict) or not isinstance(raw_placement, dict):
        raise GameLifecycleError("Primary mission return-on-death authority payload is invalid.")
    pending = PendingReturnOnDeath.from_payload(cast(PendingReturnOnDeathPayload, raw_pending))
    placement = UnitPlacement.from_payload(cast(UnitPlacementPayload, raw_placement))
    if not pending.resolved or placement.unit_instance_id != pending.destroyed_unit_instance_id:
        raise GameLifecycleError("Primary mission return-on-death restoration identity drifted.")
    placement_model_ids = {
        model_placement.model_instance_id for model_placement in placement.model_placements
    }
    if pending.target_scope is ReturnDestroyedTargetScope.DESTROYED_MODEL and (
        placement_model_ids != {pending.destroyed_model_instance_id}
    ):
        raise GameLifecycleError("Primary mission return-on-death model inventory drifted.")
    for model_placement in placement.model_placements:
        model_id = model_placement.model_instance_id
        prior = authority.get(model_id)
        if prior is not None and prior.presence == "battlefield":
            raise GameLifecycleError("Primary mission restoration history starts on battlefield.")
        wounds_remaining = _restored_wounds_remaining(
            pending=pending,
            model_instance_id=model_id,
            starting_wounds_by_model_id=starting_wounds_by_model_id,
            prior=prior,
        )
        authority[model_id] = _PhysicalAuthority(
            presence="battlefield",
            pose=model_placement.pose,
            wounds_remaining=wounds_remaining,
        )


def _restored_wounds_remaining(
    *,
    pending: PendingReturnOnDeath,
    model_instance_id: str,
    starting_wounds_by_model_id: dict[str, int] | None,
    prior: _PhysicalAuthority | None,
) -> int | None:
    if pending.restore_wounds_mode is ReturnRestoreWoundsMode.FIXED_REMAINING:
        if pending.wounds_remaining is None:
            raise GameLifecycleError("Primary mission return-on-death wounds authority is missing.")
        return pending.wounds_remaining
    if starting_wounds_by_model_id is None:
        return None if prior is None else prior.wounds_remaining
    starting_wounds = starting_wounds_by_model_id.get(model_instance_id)
    if starting_wounds is None:
        raise GameLifecycleError("Primary mission return-on-death model inventory drifted.")
    return starting_wounds


def _authority_after_removal(
    *,
    prior: _PhysicalAuthority | None,
    removal_kind: BattlefieldRemovalKind,
    preserve_wounds_on_destroyed: bool = False,
) -> _PhysicalAuthority:
    if removal_kind is not BattlefieldRemovalKind.DESTROYED:
        return _PhysicalAuthority(
            presence=_presence_for_removal(removal_kind),
            pose=None,
            wounds_remaining=None if prior is None else prior.wounds_remaining,
        )
    if not preserve_wounds_on_destroyed:
        return _PhysicalAuthority(presence="destroyed", pose=None, wounds_remaining=0)
    if prior is None:
        return _PhysicalAuthority(presence="off_battlefield", pose=None, wounds_remaining=None)
    return _PhysicalAuthority(
        presence="destroyed" if prior.wounds_remaining == 0 else "off_battlefield",
        pose=None,
        wounds_remaining=prior.wounds_remaining,
    )


def _current_authority_by_model(*, state: GameState) -> dict[str, _PhysicalAuthority]:
    battlefield = state.battlefield_state
    if battlefield is None:
        raise GameLifecycleError("Primary mission physical authority requires battlefield state.")
    reserve_ids = set(state.unarrived_reserve_model_ids())
    embarked_ids = set(state.embarked_model_ids())
    current: dict[str, _PhysicalAuthority] = {}
    for army in state.army_definitions:
        for unit in army.units:
            for model in unit.own_models:
                placement = battlefield.model_placement_or_none(model.model_instance_id)
                if placement is not None:
                    presence, pose = "battlefield", placement.pose
                elif model.current_wounds == 0:
                    presence, pose = "destroyed", None
                elif model.model_instance_id in embarked_ids:
                    presence, pose = "embarked", None
                elif model.model_instance_id in reserve_ids:
                    presence, pose = "reserves", None
                else:
                    presence, pose = "off_battlefield", None
                current[model.model_instance_id] = _PhysicalAuthority(
                    presence=presence,
                    pose=pose,
                    wounds_remaining=model.current_wounds,
                )
    return current


def _starting_wounds_by_model_id(*, state: GameState) -> dict[str, int]:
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


def _model_ids_by_rules_unit_id(*, state: GameState) -> dict[str, tuple[str, ...]]:
    model_ids_by_unit_id = {
        unit.unit_instance_id: tuple(model.model_instance_id for model in unit.own_models)
        for army in state.army_definitions
        for unit in army.units
    }
    values = dict(model_ids_by_unit_id)
    for record in state.starting_attached_unit_records:
        if record.attached_unit_instance_id in values:
            raise GameLifecycleError("Primary mission rules-unit model inventory is duplicated.")
        values[record.attached_unit_instance_id] = tuple(
            model_id
            for _component_id, model_ids in record.starting_model_instance_ids_by_component
            for model_id in model_ids
        )
    return values


def _primary_unit_destruction_by_id(
    *,
    state: GameState,
) -> dict[str, PrimaryUnitDestructionState]:
    values = {
        destruction.destruction_id: destruction
        for destruction in state.primary_unit_destruction_states
    }
    if len(values) != len(state.primary_unit_destruction_states):
        raise GameLifecycleError("Primary mission unit-destruction authority is duplicated.")
    return values


def _primary_battlefield_departure_by_id(
    *,
    state: GameState,
) -> dict[str, PrimaryBattlefieldDepartureState]:
    values = {
        departure.departure_id: departure
        for departure in state.primary_battlefield_departure_states
    }
    if len(values) != len(state.primary_battlefield_departure_states):
        raise GameLifecycleError("Primary mission departure authority is duplicated.")
    return values


def _no_trigger_destroyed_departure_ids(*, state: GameState) -> frozenset[str]:
    departure_ids: set[str] = set()
    for departure in state.primary_battlefield_departure_states:
        if departure.removal_kind is not BattlefieldRemovalKind.DESTROYED:
            continue
        if departure.source_id.startswith(
            _DESPERATE_ESCAPE_DEPARTURE_SOURCE_PREFIX
        ) or departure.source_id.startswith(_EMERGENCY_DISEMBARK_DEPARTURE_SOURCE_PREFIX):
            departure_ids.add(departure.departure_id)
            continue
    return frozenset(departure_ids)


def _initial_model_ids(*, state: GameState) -> frozenset[str]:
    attached_component_ids = {
        component_id
        for army in state.army_definitions
        for formation in army.attached_units
        for component_id in formation.component_unit_instance_ids
    }
    starting_strength_by_unit_id = {
        record.unit_instance_id: record for record in state.starting_strength_records
    }
    if len(starting_strength_by_unit_id) != len(state.starting_strength_records):
        raise GameLifecycleError("Primary mission starting-strength inventory is duplicated.")
    initial_ids: set[str] = set()
    for army in state.army_definitions:
        for unit in army.units:
            if unit.split_origin is not None:
                source = army.source_unit_by_id(unit.split_origin.source_unit_instance_id)
                initial_ids.update(set(source.own_model_ids()).intersection(unit.own_model_ids()))
                continue
            if unit.unit_instance_id not in attached_component_ids:
                record = starting_strength_by_unit_id.get(unit.unit_instance_id)
                if record is None:
                    raise GameLifecycleError(
                        "Primary mission model inventory lacks starting-strength authority."
                    )
                if record.source_id != f"army-muster:{unit.unit_instance_id}":
                    continue
            initial_ids.update(model.model_instance_id for model in unit.own_models)
    return frozenset(initial_ids)


def _current_battlefield_id(*, state: GameState) -> str:
    battlefield = state.battlefield_state
    if battlefield is None:
        raise GameLifecycleError("Primary mission physical authority requires battlefield state.")
    return battlefield.battlefield_id


def _validate_row_against_authority(
    *,
    row: PrimaryMissionBoundaryModelState,
    authority: _PhysicalAuthority,
    context: str,
) -> None:
    if authority.presence is not None and row.presence != authority.presence:
        raise GameLifecycleError(
            f"Primary mission boundary contradicts {context} physical history."
        )
    if authority.pose is not None and _checkpoint_pose(row) != authority.pose:
        raise GameLifecycleError(
            f"Primary mission boundary contradicts {context} movement history."
        )
    if authority.wounds_remaining is not None and (
        row.wounds_remaining != authority.wounds_remaining
        or row.alive is not (authority.wounds_remaining > 0)
    ):
        raise GameLifecycleError(f"Primary mission boundary contradicts {context} wound history.")


def _validate_authority_against_current(
    *,
    model_instance_id: str,
    authority: _PhysicalAuthority,
    current: _PhysicalAuthority,
) -> None:
    if (
        (authority.presence is not None and authority.presence != current.presence)
        or (authority.pose is not None and authority.pose != current.pose)
        or (
            authority.wounds_remaining is not None
            and authority.wounds_remaining != current.wounds_remaining
        )
    ):
        raise GameLifecycleError(
            f"Primary mission physical history for {model_instance_id} drifted from restored state."
        )


def _checkpoint_pose(row: PrimaryMissionBoundaryModelState) -> Pose | None:
    if row.model_placement_json is None:
        return None
    decoded: object = json.loads(row.model_placement_json)
    if not isinstance(decoded, dict):
        raise GameLifecycleError("Primary mission boundary placement payload is invalid.")
    return ModelPlacement.from_payload(cast(ModelPlacementPayload, decoded)).pose


def _presence_for_removal(removal_kind: BattlefieldRemovalKind) -> str:
    return {
        BattlefieldRemovalKind.DESTROYED: "destroyed",
        BattlefieldRemovalKind.EMBARK: "embarked",
        BattlefieldRemovalKind.INTO_RESERVES: "reserves",
        BattlefieldRemovalKind.TEMPORARILY_REMOVED: "off_battlefield",
    }[removal_kind]


__all__ = (
    "PhysicalModelAuthority",
    "physical_model_authority_before_event",
    "primary_mission_boundary_physical_event_model_ids",
    "primary_mission_model_placements_from_checkpoint",
    "validate_primary_mission_boundary_physical_authority",
)
