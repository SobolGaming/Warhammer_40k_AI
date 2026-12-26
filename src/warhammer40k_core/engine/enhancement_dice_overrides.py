"""Bearer-scoped replacement of an attack die, with source-specific ownership and frequency."""

from __future__ import annotations

# The saving-throw boundary shares the grouped attack allocation owner's state.
# pyright: reportPrivateUsage=false
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice_roll_history import (
    DICE_RESULT_OVERRIDE_EVENT_TYPE,
    latest_roll_state,
)
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_is_battle_shocked, rules_unit_view_by_id
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState

_ENHANCEMENT_CONTEXT_KEY = "enhancement_override"
_STEP_OWNER_KEY = "enhancement_roll_owner"
_identify = IdentifierValidator(GameLifecycleError)


@dataclass(frozen=True, slots=True)
class EnhancementDiceOverrideBinding:
    enhancement_id: str | None
    source_rule_id: str
    label: str
    roll_types: tuple[str, ...]
    replacement_value: int
    datasheet_id: str | None = None
    ability_id: str | None = None

    def __post_init__(self) -> None:
        if self.enhancement_id is None:
            _identify("datasheet_id", self.datasheet_id)
            _identify("ability_id", self.ability_id)
        else:
            _identify("enhancement_id", self.enhancement_id)
            if self.datasheet_id is not None or self.ability_id is not None:
                raise GameLifecycleError("An attack die replacement must have one source kind.")
        _identify("source_rule_id", self.source_rule_id)
        if (
            type(self.roll_types) is not tuple
            or not self.roll_types
            or len(self.roll_types) != len(set(self.roll_types))
            or any(step not in ("hit", "wound", "save") for step in self.roll_types)
            or type(self.replacement_value) is not int
            or not 1 <= self.replacement_value <= 6
        ):
            raise GameLifecycleError("Invalid enhancement dice replacement binding.")

    def bearers(self, army: ArmyDefinition, rolling_model: JsonValue) -> tuple[str, ...]:
        if self.enhancement_id is not None:
            return assigned_enhancement_bearer_model_ids(army, enhancement_id=self.enhancement_id)
        return tuple(
            model.model_instance_id
            for unit in army.units
            if unit.datasheet_id == self.datasheet_id
            and any(
                a.ability_id == self.ability_id and a.source_id == self.source_rule_id
                for a in unit.datasheet_abilities
            )
            for model in unit.own_models
            if model.model_instance_id == rolling_model
        )

    def owner_fields(self) -> dict[str, JsonValue]:
        if self.enhancement_id is not None:
            return {"enhancement_id": self.enhancement_id}
        return {"datasheet_id": self.datasheet_id, "ability_id": self.ability_id}


_DATASHEET_CONTEXT_KEY = "model_override"


def _source_key(entitlement: dict[str, JsonValue]) -> str:
    return _DATASHEET_CONTEXT_KEY if "datasheet_id" in entitlement else _ENHANCEMENT_CONTEXT_KEY


def _usage_key(entitlement: dict[str, JsonValue]) -> tuple[object, ...]:
    return (
        entitlement["source_rule_id"],
        entitlement["bearer_model_id"],
        entitlement["battle_round"],
        entitlement["turn_player_id"] if "enhancement_id" in entitlement else None,
    )


@dataclass(frozen=True, slots=True)
class EnhancementDiceOverrideOccurrence:
    roll_type: str
    sequence_id: str
    attack_context_id: str
    unit_id: str
    model_id: str
    roll: DiceRollState

    def payload(self) -> dict[str, JsonValue]:
        return {
            "roll_type": self.roll_type,
            "sequence_id": self.sequence_id,
            "attack_context_id": self.attack_context_id,
            "unit_id": self.unit_id,
            "model_id": self.model_id,
            "roll_state": validate_json_value(self.roll.to_payload()),
        }


def is_enhancement_dice_override_request(request: DecisionRequest) -> bool:
    from warhammer40k_core.engine.dice_result_overrides import DICE_RESULT_OVERRIDE_DECISION_TYPE

    return (
        request.decision_type == DICE_RESULT_OVERRIDE_DECISION_TYPE
        and isinstance(request.payload, dict)
        and (
            _ENHANCEMENT_CONTEXT_KEY in request.payload or _DATASHEET_CONTEXT_KEY in request.payload
        )
    )


def enhancement_dice_override_request(
    *,
    state: GameState,
    decisions: DecisionController,
    occurrence: EnhancementDiceOverrideOccurrence,
    request_id: str | None = None,
    exclude_request_id: str | None = None,
) -> DecisionRequest | None:
    from warhammer40k_core.engine.dice_result_overrides import DICE_RESULT_OVERRIDE_DECISION_TYPE

    bindings = decisions.enhancement_dice_override_bindings
    turn_player = state.active_player_id
    if (
        not bindings
        or turn_player is None
        or occurrence.roll.result_override is not None
        or not _physical_roll_matches_step(occurrence.roll, occurrence.roll_type)
    ):
        return None
    view = rules_unit_view_by_id(state=state, unit_instance_id=occurrence.unit_id)
    if occurrence.roll.original_result.spec.actor_id != view.owner_player_id:
        return None
    army = state.army_definition_for_player(view.owner_player_id)
    if army is None:
        return None
    shocked = rules_unit_is_battle_shocked(state=state, unit_instance_id=view.unit_instance_id)
    owner_model_ids = {model.model_instance_id for model in view.alive_models()}
    if occurrence.model_id not in owner_model_ids or state.battlefield_state is None:
        return None
    placed = set(state.battlefield_state.placed_model_ids())
    eligible = tuple(
        (binding, model_id)
        for binding in bindings
        if occurrence.roll_type in binding.roll_types
        and occurrence.roll.current_total != binding.replacement_value
        and (binding.enhancement_id is None or not shocked)
        for model_id in binding.bearers(army, occurrence.model_id)
        if model_id in owner_model_ids and model_id in placed
    )
    if not eligible:
        return None
    if len(eligible) != 1:
        raise GameLifecycleError("Attack dice replacement has more than one enhancement bearer.")
    binding, model_id = eligible[0]
    entitlement: dict[str, JsonValue] = {
        **binding.owner_fields(),
        "source_rule_id": binding.source_rule_id,
        "bearer_model_id": model_id,
        "replacement_value": binding.replacement_value,
        "battle_round": state.battle_round,
        "turn_player_id": turn_player,
    }
    roll_id = occurrence.roll.original_result.roll_id
    if any(
        record.request.request_id != exclude_request_id
        and is_enhancement_dice_override_request(record.request)
        and isinstance(prior := record.request.payload, dict)
        and (
            prior.get("roll_id") == roll_id
            or (
                _usage_key(_request_data(record.request)[1]) == _usage_key(entitlement)
                and record.result.selected_option_id == "use"
            )
        )
        for record in decisions.records
    ):
        return None
    return DecisionRequest(
        request_id=request_id or state.next_decision_request_id(),
        decision_type=DICE_RESULT_OVERRIDE_DECISION_TYPE,
        actor_id=view.owner_player_id,
        payload={
            **occurrence.payload(),
            "roll_id": roll_id,
            _source_key(entitlement): entitlement,
        },
        options=(
            DecisionOption("decline", f"Decline {binding.label}", {"action": "decline"}),
            DecisionOption("use", f"Use {binding.label}", {"action": "use"}),
        ),
    )


def validate_enhancement_dice_override_request(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    just_recorded: bool,
) -> None:
    payload, _ = _request_data(request)
    issued = [
        event
        for event in decisions.event_log.records
        if event.event_type == "decision_requested" and event.payload == request.to_payload()
    ]
    if len(issued) != 1:
        raise GameLifecycleError("Enhancement dice override has no exact issued request.")
    matching = tuple(record for record in decisions.records if record.request == request)
    if just_recorded:
        if len(matching) != 1 or matching[0] != decisions.records[-1]:
            raise GameLifecycleError("Enhancement dice override has no current accepted decision.")
    elif matching:
        raise GameLifecycleError("Enhancement dice override has already been answered.")
    occurrence = _current_occurrence(
        state=state, decisions=decisions, roll_type=payload["roll_type"]
    )
    if (
        enhancement_dice_override_request(
            state=state,
            decisions=decisions,
            occurrence=occurrence,
            request_id=request.request_id,
            exclude_request_id=request.request_id if just_recorded else None,
        )
        != request
    ):
        raise GameLifecycleError("Enhancement dice override escaped its exact roll occurrence.")


def _current_occurrence(
    *, state: GameState, decisions: DecisionController, roll_type: JsonValue
) -> EnhancementDiceOverrideOccurrence:
    from warhammer40k_core.engine.attack_allocation_reaction import current_attack_allocation
    from warhammer40k_core.engine.gathered_dice_occurrence import unresolved_dice_occurrence
    from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state

    host = active_attack_sequence_for_state(state)
    if host is None:
        raise GameLifecycleError("Enhancement dice override has no active attack.")
    if roll_type == "save":
        model_id, die = current_attack_allocation(state, decisions)
        physical = DiceRollState.from_payload(die["roll_state"]).original_result
        attack = die["attack_context"]
        if physical.spec.roll_type not in (
            "attack_sequence.save.armour",
            "attack_sequence.save.invulnerable",
        ):
            raise GameLifecycleError("Enhancement dice override requires a saving throw.")
        occurrence = EnhancementDiceOverrideOccurrence(
            "save",
            host.sequence_id,
            attack["attack_context_id"],
            attack["target_unit_instance_id"],
            model_id,
            latest_roll_state(decisions=decisions, roll_id=physical.roll_id),
        )
    else:
        current = unresolved_dice_occurrence(sequence=host, events=decisions.event_log.records)
        sequence, physical = current.sequence, current.physical
        occurrence = EnhancementDiceOverrideOccurrence(
            current.step,
            sequence.sequence_id,
            sequence.attack_context_id(),
            sequence.attacking_unit_instance_id,
            sequence.current_pool().attacker_model_instance_id,
            latest_roll_state(decisions=decisions, roll_id=physical.roll_id),
        )
    if occurrence.roll.original_result != physical:
        raise GameLifecycleError("Enhancement dice override physical die drifted.")
    return occurrence


def apply_enhancement_dice_override(
    *, decisions: DecisionController, request: DecisionRequest, result: DecisionResult
) -> None:
    kind, payload = _resolution_event(request, result)
    decisions.event_log.append(kind, payload)


def _resolution_event(
    request: DecisionRequest, result: DecisionResult
) -> tuple[str, dict[str, JsonValue]]:
    context, entitlement = _request_data(request)
    common: dict[str, JsonValue] = {
        "request_id": request.request_id,
        "result_id": result.result_id,
        "attack_context_id": context["attack_context_id"],
        "roll_id": context["roll_id"],
        "source_rule_id": entitlement["source_rule_id"],
    }
    if result.selected_option_id == "decline":
        return "dice_result_override_declined", common
    replacement = entitlement["replacement_value"]
    if result.selected_option_id != "use" or type(replacement) is not int:
        raise GameLifecycleError("Enhancement dice override has an invalid disposition.")
    updated = DiceRollState.from_payload(
        cast(DiceRollStatePayload, context["roll_state"])
    ).with_result_override(
        decision_id=result.result_id,
        request_id=request.request_id,
        source_rule_id=_identify("source_rule_id", entitlement["source_rule_id"]),
        replacement_value=replacement,
    )
    return DICE_RESULT_OVERRIDE_EVENT_TYPE, {
        **common,
        _source_key(entitlement): entitlement,
        "roll_type": context["roll_type"],
        "updated_roll_state": validate_json_value(updated.to_payload()),
    }


def enhancement_roll_owner_evidence(
    *,
    decisions: DecisionController,
    roll_state: DiceRollState | None,
    unit_id: str,
    model_id: str,
) -> dict[str, JsonValue]:
    """Bind a completed step to the unit and model supplied by its attack resolver."""
    if roll_state is None or not decisions.enhancement_dice_override_bindings:
        return {}
    roll_id = roll_state.original_result.roll_id
    if not any(
        is_enhancement_dice_override_request(record.request)
        and isinstance(payload := record.request.payload, dict)
        and payload.get("roll_id") == roll_id
        for record in reversed(decisions.records)
    ):
        return {}
    return {_STEP_OWNER_KEY: {"unit_id": unit_id, "model_id": model_id}}


def validate_enhancement_dice_override_history(
    *, state: GameState, decisions: DecisionController
) -> None:
    events = decisions.event_log.records
    used: set[tuple[object, ...]] = set()
    offered: set[str] = set()
    for record in decisions.records:
        request, result = record.request, record.result
        if not is_enhancement_dice_override_request(request):
            continue
        context, entitlement = _request_data(request)
        actor = _identify("actor_id", request.actor_id)
        player = state.army_definition_for_player(actor)
        if player is None or not any(
            binding.source_rule_id == entitlement["source_rule_id"]
            and all(entitlement.get(k) == v for k, v in binding.owner_fields().items())
            and binding.replacement_value == entitlement["replacement_value"]
            and context["roll_type"] in binding.roll_types
            and entitlement["bearer_model_id"] in binding.bearers(player, context["model_id"])
            for binding in decisions.enhancement_dice_override_bindings
        ):
            raise GameLifecycleError("Recorded dice override has no enhancement entitlement.")
        key = (
            _identify("bearer_model_id", entitlement["bearer_model_id"]),
            _identify("source_rule_id", entitlement["source_rule_id"]),
            _identify("turn_player_id", entitlement["turn_player_id"]),
            entitlement["battle_round"],
        )
        if (
            type(key[-1]) is not int
            or key[-1] < 1
            or key[-1] > state.battle_round
            or entitlement["turn_player_id"] not in state.player_ids
        ):
            raise GameLifecycleError("Recorded dice override has an invalid turn.")
        event_type, expected = _resolution_event(request, result)
        issued = [
            i
            for i, event in enumerate(events)
            if event.event_type == "decision_requested" and event.payload == request.to_payload()
        ]
        accepted = [
            i
            for i, event in enumerate(events)
            if event.event_type == "decision_recorded" and event.payload == record.to_payload()
        ]
        effects = [
            i
            for i, event in enumerate(events)
            if event.event_type == event_type and event.payload == expected
        ]
        if any(len(rows) != 1 for rows in (issued, accepted, effects)) or not (
            issued[0] < accepted[0] < effects[0]
        ):
            raise GameLifecycleError("Recorded enhancement dice override event order drifted.")
        prefix_events = events[: issued[0]]
        turn = _historical_turn(state, prefix_events)
        if turn != (key[-1], key[-2]):
            raise GameLifecycleError("Recorded dice override drifted from its active player turn.")
        prefix = DecisionController(
            event_log=EventLog.from_payload([event.to_payload() for event in prefix_events])
        )
        roll_id = _identify("roll_id", context["roll_id"])
        if _usage_key(entitlement) in used or roll_id in offered:
            raise GameLifecycleError("Recorded replacement was already offered or spent.")
        offered.add(roll_id)
        roll = latest_roll_state(decisions=prefix, roll_id=roll_id)
        if (
            validate_json_value(roll.to_payload()) != context["roll_state"]
            or roll.result_override is not None
            or roll.current_total == entitlement["replacement_value"]
            or roll.original_result.spec.actor_id != actor
            or not _physical_roll_matches_step(roll, context["roll_type"])
        ):
            raise GameLifecycleError(
                "Recorded enhancement dice override has no matching physical die."
            )
        matching_steps = tuple(
            (index, event.payload.get("payload"))
            for index, event in enumerate(events)
            if event.event_type == "attack_sequence_step"
            and isinstance(event.payload, dict)
            and event.payload.get("sequence_id") == context["sequence_id"]
            and event.payload.get("attack_context_id") == context["attack_context_id"]
            and event.payload.get("step") == context["roll_type"]
        )
        if matching_steps:
            if len(matching_steps) != 1:
                raise GameLifecycleError("Enhancement override has duplicate owning steps.")
            ((step_index, step),) = matching_steps
            expected_roll = expected.get("updated_roll_state", context["roll_state"])
            if (
                step_index <= effects[0]
                or not isinstance(step, dict)
                or step.get("roll_state") != expected_roll
            ):
                raise GameLifecycleError("Enhancement override owning step drifted.")
            if _historical_turn(state, events[:step_index]) != turn:
                raise GameLifecycleError("Enhancement override crossed a turn boundary.")
            if step.get(_STEP_OWNER_KEY) != {
                "unit_id": context["unit_id"],
                "model_id": context["model_id"],
            }:
                raise GameLifecycleError("Enhancement override changed its owning unit or model.")
            if (
                context["roll_type"] == "save"
                and step.get("allocated_model_id") != context["model_id"]
            ):
                raise GameLifecycleError("Enhancement override changed its saving model.")
        else:
            current = _current_occurrence(
                state=state, decisions=decisions, roll_type=context["roll_type"]
            )
            if (
                current.sequence_id != context["sequence_id"]
                or current.attack_context_id != context["attack_context_id"]
                or current.roll_type != context["roll_type"]
                or current.unit_id != context["unit_id"]
                or current.model_id != context["model_id"]
                or current.roll.original_result != roll.original_result
            ):
                raise GameLifecycleError("Unfinished enhancement override lost its owning attack.")
        if result.selected_option_id == "use":
            used.add(_usage_key(entitlement))


def _historical_turn(state: GameState, events: tuple[EventRecord, ...]) -> tuple[int, str] | None:
    previous: tuple[int, str] | None = None
    turn_index = 0
    for event in events:
        if event.event_type != "timing_window_opened" or not isinstance(event.payload, dict):
            continue
        window = event.payload.get("timing_window")
        if (
            not isinstance(window, dict)
            or not isinstance(descriptor := window.get("descriptor"), dict)
            or descriptor.get("trigger_kind") != TimingTriggerKind.START_TURN.value
            or descriptor.get("source_rule_id") != "core-rules-lifecycle-timing"
        ):
            continue
        round_number, player_index = divmod(turn_index, len(state.turn_order))
        battle_round = round_number + 1
        active = state.turn_order[player_index]
        window_id = f"timing-window:{state.game_id}:round-{battle_round:02d}:turn:{active}:start"
        expected = TimingWindow(
            window_id=window_id,
            game_id=state.game_id,
            battle_round=battle_round,
            active_player_id=active,
            descriptor=TimingWindowDescriptor(
                descriptor_id=f"{window_id}:descriptor",
                trigger_kind=TimingTriggerKind.START_TURN,
                source_rule_id="core-rules-lifecycle-timing",
                source_step="player_turn",
            ),
        )
        if window != expected.to_payload():
            raise GameLifecycleError("Enhancement override turn-start history drifted.")
        previous = battle_round, active
        turn_index += 1
    return previous


def _physical_roll_matches_step(roll: DiceRollState, step: JsonValue) -> bool:
    spec = roll.original_result.spec
    if spec.expression.quantity != 1 or spec.expression.sides != 6:
        return False
    if step == "save":
        return spec.roll_type in (
            "attack_sequence.save.armour",
            "attack_sequence.save.invulnerable",
        )
    return step in ("hit", "wound") and spec.roll_type == f"attack_sequence.{step}"


def _request_data(request: DecisionRequest) -> tuple[dict[str, JsonValue], dict[str, JsonValue]]:
    context = request.payload
    if not isinstance(context, dict):
        raise GameLifecycleError("Attack dice override payload is invalid.")
    keys = set(context) & {_ENHANCEMENT_CONTEXT_KEY, _DATASHEET_CONTEXT_KEY}
    if len(keys) != 1:
        raise GameLifecycleError("Attack dice override must have one source.")
    key = keys.pop()
    entitlement = context[key]
    if not isinstance(entitlement, dict) or key != _source_key(entitlement):
        raise GameLifecycleError("Attack dice override source kind is invalid.")
    ids = {"ability_id", "datasheet_id"} if key == _DATASHEET_CONTEXT_KEY else {"enhancement_id"}
    if (
        set(entitlement)
        != ids
        | {
            "bearer_model_id",
            "source_rule_id",
            "replacement_value",
            "battle_round",
            "turn_player_id",
        }
        or type(entitlement["battle_round"]) is not int
        or type(entitlement["replacement_value"]) is not int
        or set(context)
        != {
            key,
            "roll_type",
            "sequence_id",
            "attack_context_id",
            "unit_id",
            "model_id",
            "roll_state",
            "roll_id",
        }
    ):
        raise GameLifecycleError("Attack die ownership fields drifted.")
    for field in ids | {"source_rule_id", "bearer_model_id", "turn_player_id"}:
        _identify(field, entitlement[field])
    return context, entitlement
