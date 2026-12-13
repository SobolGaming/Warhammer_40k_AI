"""Descriptor-driven completion rolls for an optional single-move keyword grant."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import DiceExpression
from warhammer40k_core.engine import unit_move_completed_hooks as hooks
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.move_ability_choices import (
    CHOICE_KEY,
    choice_descriptor,
    choice_fields,
    descriptors_for_move,
    movement_ability_keywords,
)
from warhammer40k_core.engine.move_completed_mortal_wound_receipt import (
    UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT,
    move_mortal_damage_spec,
    move_mortal_trigger_spec,
)
from warhammer40k_core.engine.move_completion_candidates import resolve_mortal_wound_effects
from warhammer40k_core.engine.move_completion_rule_hooks import MoveCompletionRuleBinding
from warhammer40k_core.engine.movement_proposals import (
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_december_errata_2026 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.core_december_errata_2026 import (
    MovementAbilityDescriptor,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState

MOVE_KEYWORD_ROLL_EVENT = hooks.UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_ROLLED_EVENT


def move_keyword_completion_bindings(
    armies: tuple[ArmyDefinition, ...],
) -> tuple[MoveCompletionRuleBinding, ...]:
    return tuple(
        MoveCompletionRuleBinding(
            hook_id=f"{descriptor.descriptor_id}:completion",
            source_rule_id=descriptor.source_rule_id,
            participants_at_trigger=partial(_participants, descriptor),
            candidates=partial(_candidates, descriptor),
            resume=partial(_resume, descriptor),
        )
        for descriptor in source.movement_abilities()
        if any(
            any(descriptor.activation_keyword in model.keywords for model in unit.own_models)
            or any(
                ability.ability_id in descriptor.ability_ids for ability in unit.datasheet_abilities
            )
            for army in armies
            for unit in army.units
        )
    )


def completion_choice(
    *,
    state: GameState,
    event: EventRecord,
    decision_records: tuple[DecisionRecord, ...],
) -> dict[str, JsonValue] | None:
    if event.event_type not in {"movement_activation_completed", "triggered_movement_resolved"}:
        return None
    payload = event.payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Movement keyword completion requires an object event.")
    if event.event_type == "movement_activation_completed" and payload.get(
        "movement_phase_action"
    ) not in {"normal_move", "advance", "fall_back"}:
        return None
    unit_id = payload.get("unit_instance_id")
    if not isinstance(unit_id, str):
        raise GameLifecycleError("Movement completion requires its moving rules unit.")
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if not movement_ability_keywords(view, include_destroyed=True):
        if CHOICE_KEY in payload:
            raise GameLifecycleError("Movement completion has no source for its keyword grant.")
        return None
    records = tuple(
        record
        for record in decision_records
        if record.request.request_id == payload.get("request_id")
        and record.result.result_id == payload.get("result_id")
    )
    if len(records) != 1:
        raise GameLifecycleError("Movement keyword completion lost its original decision.")
    record = records[0]
    if record.request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE:
        proposal = MovementProposalRequest.from_decision_request_payload(record.request.payload)
        context = proposal.context
        if not isinstance(context, dict):
            raise GameLifecycleError("Movement keyword completion lost its proposal context.")
        request_id = context.get("selection_request_id", proposal.source_decision_request_id)
        result_id = context.get("selection_result_id", proposal.source_decision_result_id)
        selections = tuple(
            row
            for row in decision_records
            if row.request.request_id == request_id and row.result.result_id == result_id
        )
        if len(selections) != 1:
            raise GameLifecycleError("Movement completion lost its finite selection.")
        record = selections[0]
        if choice_fields(context) != choice_fields(record.result.payload):
            raise GameLifecycleError("Movement keyword completion differs from its finite choice.")
    selection = record.result.payload
    if not isinstance(selection, dict):
        raise GameLifecycleError("Movement completion requires a finite object selection.")
    mode = selection.get("movement_mode")
    is_surge = False
    if isinstance(selection.get("descriptor"), dict):
        movement = cast(dict[str, JsonValue], selection["descriptor"])
        mode = movement.get("movement_mode")
        is_surge = movement.get("movement_kind") == "surge"
    available = descriptors_for_move(
        movement_ability_keywords(view, include_destroyed=True), str(mode), is_surge=is_surge
    )
    fields = choice_fields(selection)
    if bool(fields) != bool(available):
        raise GameLifecycleError("Movement completion optional keyword source or choice drift.")
    if not fields:
        if CHOICE_KEY in payload:
            raise GameLifecycleError("Movement completion invented a keyword choice.")
        return None
    choice = cast(dict[str, JsonValue], fields[CHOICE_KEY])
    if (
        choice_descriptor(choice) not in available
        or choice["unit_instance_id"] != payload.get("unit_instance_id")
        or record.result.actor_id != view.owner_player_id
    ):
        raise GameLifecycleError("Movement keyword completion moving unit drift.")
    record.result.validate_for_request(record.request)
    return choice


def _participants(
    descriptor: MovementAbilityDescriptor, context: UnitMoveCompletedContext
) -> tuple[SequencingParticipant, ...]:
    decisions = context.decisions
    if decisions is None:
        raise GameLifecycleError("Movement completion keyword grant requires decisions.")
    sources = tuple(
        event for event in decisions.event_log.records if event.event_id == context.trigger_event_id
    )
    if len(sources) != 1:
        raise GameLifecycleError("Movement completion keyword grant requires its source event.")
    choice = completion_choice(
        state=context.state, event=sources[0], decision_records=decisions.records
    )
    if (
        choice is None
        or not choice["selected"]
        or choice["descriptor_id"] != descriptor.descriptor_id
    ):
        return ()
    return (
        SequencingParticipant(
            participant_id=f"{descriptor.descriptor_id}:{context.trigger_event_id}:completion",
            player_id=context.triggering_player_id,
            source_rule_id=descriptor.source_rule_id,
            requirement=SequencingRequirement.MANDATORY,
            payload={"trigger_event_id": context.trigger_event_id, CHOICE_KEY: choice},
        ),
    )


def _candidates(
    descriptor: MovementAbilityDescriptor, context: UnitMoveCompletedContext
) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        candidate
        for participant in _participants(descriptor, context)
        if (candidate := _resume(descriptor, context, participant)) is not None
    )


def _resume(
    descriptor: MovementAbilityDescriptor,
    context: UnitMoveCompletedContext,
    participant: SequencingParticipant,
) -> TimingRuleCandidate | None:
    decisions = context.decisions
    if decisions is None or participant not in _participants(descriptor, context):
        raise GameLifecycleError("Movement keyword completion participant drift.")
    effect = _completion_effect(
        descriptor,
        context.trigger_event_id,
        context.triggering_player_id,
        context.triggering_unit_instance_id,
        participant.payload,
    )
    if any(
        event.event_type == MOVE_KEYWORD_ROLL_EVENT
        and isinstance(event.payload, dict)
        and event.payload.get("trigger_event_id") == context.trigger_event_id
        and event.payload.get("hook_id") == effect.hook_id
        for event in decisions.event_log.records
    ):
        return None
    return TimingRuleCandidate(
        participant=participant, activate=partial(resolve_mortal_wound_effects, context, (effect,))
    )


def _completion_effect(
    descriptor: MovementAbilityDescriptor,
    trigger_id: str,
    owner: str,
    unit_id: str,
    participant_payload: JsonValue,
) -> hooks.UnitMoveCompletedMortalWoundEffect:
    return hooks.UnitMoveCompletedMortalWoundEffect(
        hook_id=f"{descriptor.descriptor_id}:completion",
        source_id=descriptor.descriptor_id,
        source_rule_id=descriptor.source_rule_id,
        target_unit_instance_id=unit_id,
        target_player_id=owner,
        rolling_player_id=owner,
        trigger_event_id=trigger_id,
        source_rules_unit_instance_id=unit_id,
        roll_threshold=descriptor.mortal_wound_trigger,
        exact_trigger=True,
        mortal_wounds_expression=DiceExpression(
            quantity=1, sides=descriptor.mortal_wound_die_sides
        ),
        replay_payload={"trigger_comparison": "exact", "selection": participant_payload},
    )


def _validate_completion(
    state: GameState,
    records: tuple[EventRecord, ...],
    index: int,
    effect: hooks.UnitMoveCompletedMortalWoundEffect,
    source_context: dict[str, JsonValue],
) -> None:
    row = records[index]
    payload = row.payload
    if index == 0 or not isinstance(payload, dict):
        raise GameLifecycleError("Movement grant lost its dice evidence.")
    prefix = EventLog.from_payload([r.to_payload() for r in records[: index - 1]])
    manager = DiceRollManager(state.private_rng_seed, event_log=prefix)
    roll = manager.roll(move_mortal_trigger_spec(effect))
    if prefix.records[-1] != records[index - 1]:
        raise GameLifecycleError("Movement grant D6 differs from deterministic history.")
    expected: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": source_context["battle_round"],
        "phase": source_context["phase"],
        "active_player_id": source_context["turn_player_id"],
        "trigger_event_id": effect.trigger_event_id,
        "movement_action": source_context["movement_action"],
        "hook_id": effect.hook_id,
        "effect_key": hooks._effect_key(effect),  # pyright: ignore[reportPrivateUsage]
        "source_rule_id": effect.source_rule_id,
        "target_unit_instance_id": effect.target_unit_instance_id,
        "target_player_id": effect.target_player_id,
        "rolling_player_id": effect.rolling_player_id,
        "roll_threshold": effect.roll_threshold,
        "maximum_total_mortal_wounds": None,
        "mortal_wound_cap_group_id": None,
        "trigger_roll": validate_json_value(roll.to_payload()),
        "replay_payload": effect.replay_payload,
    }
    if payload != expected:
        raise GameLifecycleError("Movement keyword completion source or dice drift.")
    outcomes = [
        item
        for item in records[index + 1 :]
        if item.event_type
        in {
            UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT,
            hooks.UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT,
            hooks.UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT,
        }
        and isinstance(item.payload, dict)
        and item.payload.get("effect_key") == expected["effect_key"]
    ]
    if roll.current_total != effect.roll_threshold:
        if (
            len(outcomes) != 1
            or records[index + 1] != outcomes[0]
            or outcomes[0].event_type != hooks.UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_IGNORED_EVENT
            or outcomes[0].payload != {**expected, "ignored_reason": "trigger_roll_failed"}
        ):
            raise GameLifecycleError("Movement grant failed trigger disposition drift.")
        return
    damage_die = effect.mortal_wounds_expression
    if not isinstance(damage_die, DiceExpression):
        raise GameLifecycleError("Movement grant requires damage dice.")
    prefix.append(row.event_type, payload)
    damage = manager.roll(move_mortal_damage_spec(effect, damage_die))
    pending = UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT
    applied = hooks.UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_RESOLVED_EVENT
    if (
        index + 1 >= len(records)
        or prefix.records[-1] != records[index + 1]
        or tuple(item.event_type for item in outcomes)
        not in ((pending,), (applied,), (pending, applied))
    ):
        raise GameLifecycleError("Movement grant damage occurrence drift.")
    expected["damage_roll"] = validate_json_value(damage.to_payload())
    expected["mortal_wounds"] = damage.current_total
    for outcome in outcomes:
        detail = outcome.payload
        if not isinstance(detail, dict) or any(detail.get(k) != v for k, v in expected.items()):
            raise GameLifecycleError("Movement grant mortal wounds drift.")


def validate_move_keyword_history(*, state: GameState, decisions: object) -> None:
    from warhammer40k_core.engine.decision_controller import DecisionController

    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Movement keyword history requires DecisionController.")
    from warhammer40k_core.engine.timing_batch_runtime import (
        TIMING_BATCH_EVENT_TYPE,
        timing_batch_from_event,
    )

    records = decisions.event_log.records
    _validate_recorded_membership(state=state, decisions=decisions)
    required: dict[str, str] = {}
    completed: set[str] = set()
    resolved: set[str] = set()
    for index, event in enumerate(records):
        if event.event_type in {"movement_activation_completed", "triggered_movement_resolved"}:
            choice = completion_choice(state=state, event=event, decision_records=decisions.records)
            if choice is not None and choice["selected"]:
                identifier = f"{choice['descriptor_id']}:{event.event_id}:completion"
                required[identifier] = event.event_id
        elif event.event_type == TIMING_BATCH_EVENT_TYPE:
            batch = timing_batch_from_event(event)
            completed.update(batch.completed_participant_ids)
        if event.event_type == "move_keyword_roll_resolved":
            raise GameLifecycleError("Unsupported superseded movement keyword effect.")
        if event.event_type != MOVE_KEYWORD_ROLL_EVENT or not isinstance(event.payload, dict):
            continue
        if not any(
            event.payload.get("hook_id") == f"{d.descriptor_id}:completion"
            or event.payload.get("source_rule_id") == d.source_rule_id
            for d in source.movement_abilities()
        ):
            continue
        from warhammer40k_core.engine.move_completion_triggers import move_trigger_source_context

        occurrence = tuple(
            r for r in records[:index] if r.event_id == event.payload.get("trigger_event_id")
        )
        if len(occurrence) != 1:
            raise GameLifecycleError("Movement keyword trigger missing.")
        trigger = occurrence[0]
        context = move_trigger_source_context(state=state, decisions=decisions, event=trigger)
        choice = completion_choice(state=state, event=trigger, decision_records=decisions.records)
        if choice is None or not choice["selected"]:
            raise GameLifecycleError("Movement keyword completion lacks a selected grant.")
        descriptor = choice_descriptor(choice)
        identifier = f"{descriptor.descriptor_id}:{trigger.event_id}:completion"
        if identifier not in required or identifier in resolved:
            raise GameLifecycleError("Movement keyword completion duplicated or unexpected.")
        effect = _completion_effect(
            descriptor,
            trigger.event_id,
            cast(str, context["triggering_player_id"]),
            cast(str, context["triggering_unit_instance_id"]),
            {"trigger_event_id": trigger.event_id, CHOICE_KEY: choice},
        )
        _validate_completion(state, records, index, effect, context)
        resolved.add(identifier)
    if any(identifier in completed and identifier not in resolved for identifier in required):
        raise GameLifecycleError("Completed movement keyword participant lost its required roll.")


def _validate_recorded_membership(*, state: GameState, decisions: object) -> None:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )

    if type(decisions) is not DecisionController:
        raise GameLifecycleError("Movement keyword history requires DecisionController.")
    for record in decisions.records:
        fields = choice_fields(record.result.payload)
        if not fields:
            continue
        choice = cast(dict[str, JsonValue], fields[CHOICE_KEY])
        indices = tuple(
            index
            for index, event in enumerate(decisions.event_log.records)
            if event.event_type == "decision_recorded" and event.payload == record.to_payload()
        )
        if len(indices) != 1:
            raise GameLifecycleError("Movement keyword choice lost its exact recorded occurrence.")
        view = rules_unit_view_by_id(
            state=state, unit_instance_id=cast(str, choice["unit_instance_id"])
        )
        model_ids = {model.model_instance_id for model in view.own_models}
        alive_ids = sorted(
            row.model_instance_id
            for row in physical_model_authority_before_event(
                state=state,
                event_records=decisions.event_log.records,
                decision_records=decisions.records,
                event_index=indices[0],
            )
            if row.wounds_remaining > 0 and row.model_instance_id in model_ids
        )
        if choice["model_instance_ids"] != alive_ids:
            raise GameLifecycleError("Movement keyword historical all-model membership drift.")
