from __future__ import annotations

import json
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import cast

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.dice import (
    D3RollResult,
    DiceExpression,
    DiceExpressionPayload,
    DiceRollResult,
    DiceRollResultPayload,
    DiceRollSource,
    DiceRollSpec,
    DiceRollSpecError,
    DiceRollSpecPayload,
    DiceRollState,
    RandomCharacteristicRoll,
    RandomCharacteristicTiming,
    RerollDecisionRequest,
    RerollPermission,
    RerollPermissionPayload,
    RerollSelection,
    RollOffPlayerRoll,
    RollOffRequest,
    RollOffResult,
    RollOffRound,
)
from warhammer40k_core.core.rng import RandomSource
from warhammer40k_core.core.visibility_records import LineOfSightWitness, LineOfSightWitnessPayload
from warhammer40k_core.core.visibility_rng_projection import LEGACY_VISIBILITY_ALGORITHM_ID
from warhammer40k_core.engine.decision_record import DecisionRecord, DecisionRecordPayload
from warhammer40k_core.engine.decision_request import (
    DecisionError,
    DecisionOption,
    DecisionRequest,
    DecisionRequestPayload,
    parameterized_decision_option,
)
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import (
    EventLog,
    EventLogError,
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.mortal_wound_application_authority import (
    MORTAL_WOUND_APPLICATION_STARTED_EVENT,
)

__all__ = [
    "DICE_REROLL_COMPONENTS_DECISION_TYPE",
    "DICE_REROLL_DECISION_TYPE",
    "_RNG_HISTORY_NEUTRAL_EVENT_TYPES",
    "DecisionError",
    "DecisionOption",
    "DecisionRequest",
    "DecisionResult",
    "DiceRollManager",
    "_rng_history_event_id",
    "_validated_rng_history_projection",
]


DICE_REROLL_DECISION_TYPE = "select_dice_reroll"
DICE_REROLL_COMPONENTS_DECISION_TYPE = "submit_dice_reroll_components"

_RNG_HISTORY_NEUTRAL_EVENT_TYPES = frozenset(
    {
        "out_of_phase_shooting_started",
        "fight_activation_completed",
        "fight_selection_completed",
        "secondary_missions_revealed",
        "setup_completion_gate_passed",
        "battle_started",
        "timing_window_opened",
        "timing_window_resolved",
        "timing_batch_transition",
        "rule_trigger_observed",
        "attack_sequence_completion_state_recorded",
        "attack_sequence_model_completion_state_recorded",
        "move_rule_candidates_observed",
        "rule_trigger_released",
        "rule_trigger_completed",
        "model_destruction_occurrence_recorded",
        "active_player_scope_started",
        "active_player_scope_completed",
        "attack_sequence_completion_order_requested",
        "command_phase_start_rules_discovered",
        "command_phase_start_rule_completed",
        "command_phase_start_order_requested",
        "mortal_wound_model_destructions_finalized",
        "mortal_wound_model_allocated",
        "mortal_wound_allocation_rule_applied",
        "attack_ability_source_retained",
        "attack_ability_sources_expired",
        "model_logical_death_recorded",
        MORTAL_WOUND_APPLICATION_STARTED_EVENT,
    }
)
_RNG_HISTORY_NEUTRAL_PAYLOAD_KEYS = frozenset(
    (
        "critical_is_threshold",
        "success_requires_exact",
        "destroyed_model_placements",
        "destruction_evidence",
        "logical_death_cause_binding",
        "logical_death_events",
        "model_destruction_cause_id",
        "target_lineage",
        "weapon_instance_id",
    )
)

_EVENT_ID_PREFIX = "event-"


def _new_injected_results() -> deque[DiceRollResult]:
    return deque()


def _new_decision_records() -> list[DecisionRecord]:
    return []


def _new_random_move_characteristic_rolls() -> dict[
    tuple[str, Characteristic],
    RandomCharacteristicRoll,
]:
    return {}


def _rng_history_event_id(event: EventRecord, *, neutral_event_count: int) -> str:
    if neutral_event_count == 0:
        return event.event_id
    history_sequence_number = _event_sequence_number(event.event_id) - neutral_event_count
    if history_sequence_number <= 0:
        raise DecisionError("RNG history-neutral event count exceeds event sequence.")
    return f"{_EVENT_ID_PREFIX}{history_sequence_number:06d}"


def _rng_history_token(event: EventRecord, *, neutral_event_count: int) -> str:
    payload = event.to_payload()
    if neutral_event_count:
        payload["event_id"] = _rng_history_event_id(event, neutral_event_count=neutral_event_count)
    return _rng_payload_history_token(cast(JsonValue, payload))


def _rng_payload_history_token(payload: JsonValue) -> str:
    if (
        isinstance(payload, dict)
        and payload.get("event_type") == "out_of_phase_shooting_declaration_accepted"
    ):
        # This event projects its entire body before dropping attack_sequence_id.
        return _unfused_rng_payload_history_token(payload)
    try:
        normalized = _validated_rng_history_projection(payload)
    except EventLogError:
        # Projection historically finished before JSON validation. Re-run that
        # unchanged path so a later typed LOS failure keeps its original priority.
        return _unfused_rng_payload_history_token(payload)
    return json.dumps(normalized, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def _unfused_rng_payload_history_token(payload: JsonValue) -> str:
    normalized = _without_rng_history_neutral_metadata(payload)
    if (
        isinstance(normalized, dict)
        and normalized.get("event_type") == "out_of_phase_shooting_declaration_accepted"
        and isinstance(body := normalized.get("payload"), dict)
    ):
        normalized["payload"] = {
            key: item for key, item in body.items() if key != "attack_sequence_id"
        }
    return canonical_json(normalized)


def _validated_rng_history_projection(value: JsonValue) -> JsonValue:
    """Project and validate fresh RNG input without retaining payload identity."""
    return _project_rng_value(value, set())


def _project_rng_value(value: JsonValue, validated_keys: set[str]) -> JsonValue:
    if isinstance(value, dict):
        if "rng_compatibility_projection" in value:
            # Keep typed LOS interpretation and its projection on the old path.
            return validate_json_value(_without_rng_history_neutral_metadata(value))
        omit_absent_override = value.get("result_override") is None and (
            "component_values" in value or "components" in value or "component_id" in value
        )
        omit_single_die_index = (
            value.get("component_index") == 0
            and isinstance(previous := value.get("previous_values"), list)
            and len(previous) == 1
        )
        save_option = value.get("save_kind") in ("armour", "invulnerable") and all(
            field in value
            for field in (
                "characteristic_target_number",
                "target_number",
                "armor_penetration",
                "cover_applied",
            )
        )
        redundant_random_raw = (
            value.get("value_kind") == "random"
            and isinstance(evaluation := value.get("evaluation"), dict)
            and value.get("evaluation_raw") == evaluation.get("raw")
        )
        projected: dict[str, JsonValue] = {}
        for key, item in cast(dict[object, JsonValue], value).items():
            if (
                key in _RNG_HISTORY_NEUTRAL_PAYLOAD_KEYS
                or (key == "result_override" and omit_absent_override)
                or (key == "component_index" and omit_single_die_index)
                or (key == "objective_control_modifier_scope_id" and item is None)
                or (key == "modifier_trace" and item is None)
                or (key == "evaluation_raw" and redundant_random_raw)
                or (key == "desperate_escape_roll_modifiers" and item == [])
                or (
                    save_option
                    and (
                        key == "inherent_roll_modifiers"
                        or (
                            key in ("characteristic_trace", "armor_penetration_trace")
                            and item is None
                        )
                        or (key in ("roll_modifiers", "ignored_roll_modifier_ids") and item == [])
                    )
                )
            ):
                continue
            if not isinstance(key, str):
                raise EventLogError("JSON payload dictionary keys must be strings.")
            # Only exact immutable strings share a key check within this token.
            # Subclasses may redefine equality. Always validate every value.
            if type(key) is not str:
                validate_json_value(key)
            elif key not in validated_keys:
                validate_json_value(key)
                validated_keys.add(key)
            projected[key] = _project_rng_value(item, validated_keys)
        return projected
    if isinstance(value, list):
        return [_project_rng_value(item, validated_keys) for item in value]
    # Tuples were not projected by the old normalizer. Keep ordinary JSON
    # validation/conversion for them, including any dictionaries inside them.
    return validate_json_value(value)


def _without_rng_history_neutral_metadata(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        if "rng_compatibility_projection" in value:
            value = _legacy_los_rng_payload(value)
        # Added interpretation evidence must not perturb unchanged physical dice
        # sequences. Assigned values and physical-component selections remain in
        # authoritative history; absent or redundant evidence is omitted from RNG input.
        omit_absent_override = value.get("result_override") is None and any(
            field in value for field in ("component_values", "components", "component_id")
        )
        omit_single_die_index = (
            value.get("component_index") == 0
            and isinstance(previous := value.get("previous_values"), list)
            and len(previous) == 1
        )
        save_option = value.get("save_kind") in ("armour", "invulnerable") and all(
            field in value
            for field in (
                "characteristic_target_number",
                "target_number",
                "armor_penetration",
                "cover_applied",
            )
        )
        redundant_random_raw = (
            value.get("value_kind") == "random"
            and isinstance(evaluation := value.get("evaluation"), dict)
            and value.get("evaluation_raw") == evaluation.get("raw")
        )
        # SaveOption validates inherent AP/cover operations against these existing
        # scalar fields. Their new audit representation carries no additional
        # gameplay input. Actual modifier operations and ignore choices remain bound.
        return {
            key: _without_rng_history_neutral_metadata(item)
            for key, item in value.items()
            if key not in _RNG_HISTORY_NEUTRAL_PAYLOAD_KEYS
            and not (key == "result_override" and omit_absent_override)
            and not (key == "component_index" and omit_single_die_index)
            and not (key == "objective_control_modifier_scope_id" and item is None)
            and not (key == "modifier_trace" and item is None)
            and not (key == "evaluation_raw" and redundant_random_raw)
            and not (key == "desperate_escape_roll_modifiers" and item == [])
            and not (
                save_option
                and (
                    key == "inherent_roll_modifiers"
                    or (key in ("characteristic_trace", "armor_penetration_trace") and item is None)
                    or (key in ("roll_modifiers", "ignored_roll_modifier_ids") and item == [])
                )
            )
        }
    if isinstance(value, list):
        return [_without_rng_history_neutral_metadata(item) for item in value]
    return value


def _legacy_los_rng_payload(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """Normalize a copied typed witness, retaining every gameplay field.

    Fresh context equality authenticates projection eligibility and hashes.
    Both live history and restored history call this same pure normalization.
    """
    witness = LineOfSightWitness.from_payload(cast(LineOfSightWitnessPayload, value))
    projection = witness.rng_compatibility_projection
    if projection is None:
        raise DecisionError("LOS RNG projection field requires a typed projection.")
    result = cast(dict[str, JsonValue], witness.to_payload())
    del result["rng_compatibility_projection"]
    result["context_fingerprint"] = projection.context_fingerprint
    records = cast(list[dict[str, JsonValue]], result["model_records"])
    for record, (_, fingerprint) in zip(records, projection.pairs, strict=True):
        evidence = cast(dict[str, JsonValue], record["evidence"])
        evidence["algorithm_id"] = LEGACY_VISIBILITY_ALGORITHM_ID
        evidence["input_fingerprint"] = fingerprint
    return result


def _event_sequence_number(event_id: str) -> int:
    if not event_id.startswith(_EVENT_ID_PREFIX):
        raise DecisionError("EventRecord event_id must use the event sequence prefix.")
    raw_sequence = event_id.removeprefix(_EVENT_ID_PREFIX)
    if not raw_sequence.isdecimal():
        raise DecisionError("EventRecord event_id sequence must be decimal.")
    return int(raw_sequence)


@dataclass(slots=True)
class DiceRollManager:
    rng: RandomSource
    event_log: EventLog
    _injected_results: deque[DiceRollResult] = field(default_factory=_new_injected_results)
    _decision_records: list[DecisionRecord] = field(default_factory=_new_decision_records)
    _random_move_characteristic_rolls: dict[
        tuple[str, Characteristic],
        RandomCharacteristicRoll,
    ] = field(default_factory=_new_random_move_characteristic_rolls)
    _roll_counter: int = 0
    _decision_request_counter: int = 0
    _rng_history_neutral_event_count: int = 0
    _rng_history_scanned_event_count: int = 0

    def __init__(
        self,
        random_source: RandomSource | int | str,
        *,
        event_log: EventLog | None = None,
        injected_results: Sequence[DiceRollResult | DiceRollResultPayload] = (),
    ) -> None:
        if isinstance(random_source, RandomSource):
            self.rng = random_source
        else:
            self.rng = RandomSource(random_source)
        self.event_log = EventLog() if event_log is None else event_log
        self._injected_results = deque(_coerce_result(result) for result in injected_results)
        self._decision_records = []
        self._random_move_characteristic_rolls = {}
        self._roll_counter = 0
        self._decision_request_counter = 0
        self._rng_history_neutral_event_count = 0
        self._rng_history_scanned_event_count = 0
        if type(self) is DiceRollManager and not isinstance(random_source, RandomSource):
            # Only a fresh, private RNG can defer publishing the tuple. Caller-owned
            # sources and subclasses may observe each append or reject a token.
            tokens: list[str] = []
            try:
                self._seed_history_segment(self.event_log.records, initial_tokens=tokens)
            finally:
                self.rng.history = tuple(tokens)
        else:
            self._seed_existing_event_history()

    @property
    def history_counters(self) -> tuple[int, int, int, int]:
        """Return scanned events, neutral events, requests and rolls without changing RNG."""
        return (
            self._rng_history_scanned_event_count,
            self._rng_history_neutral_event_count,
            self._decision_request_counter,
            self._roll_counter,
        )

    @property
    def decision_records(self) -> tuple[DecisionRecord, ...]:
        return tuple(self._decision_records)

    def roll(self, spec: DiceRollSpec) -> DiceRollState:
        result = self._produce_result(spec)
        self._record_roll(result)
        return DiceRollState.from_result(result)

    def roll_fixed(self, spec: DiceRollSpec, values: Iterable[int]) -> DiceRollState:
        result = DiceRollResult.from_values(
            roll_id=self._next_roll_id(),
            spec=spec,
            values=values,
            source="fixed",
        )
        self._record_roll(result)
        return DiceRollState.from_result(result)

    def roll_d3(self, *, reason: str, roll_type: str, actor_id: str | None = None) -> D3RollResult:
        state = self.roll(
            self.d3_source_spec(reason=reason, roll_type=roll_type, actor_id=actor_id)
        )
        result = D3RollResult.from_source_d6_result(state.original_result)
        self._record_d3_result(result)
        return result

    def roll_d3_fixed(
        self,
        *,
        reason: str,
        roll_type: str,
        source_d6_value: int,
        actor_id: str | None = None,
    ) -> D3RollResult:
        state = self.roll_fixed(
            self.d3_source_spec(reason=reason, roll_type=roll_type, actor_id=actor_id),
            [source_d6_value],
        )
        result = D3RollResult.from_source_d6_result(state.original_result)
        self._record_d3_result(result)
        return result

    @staticmethod
    def d3_source_spec(
        *,
        reason: str,
        roll_type: str,
        actor_id: str | None = None,
    ) -> DiceRollSpec:
        return DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=f"D3 source D6 for {reason}",
            roll_type=f"{roll_type}.d3_source",
            actor_id=actor_id,
        )

    def roll_off(self, request: RollOffRequest) -> RollOffResult:
        if type(request) is not RollOffRequest:
            raise DiceRollSpecError("Roll-off requires a RollOffRequest.")
        rounds: list[RollOffRound] = []
        while True:
            round_number = len(rounds) + 1
            player_rolls: list[RollOffPlayerRoll] = []
            for player_id in request.player_ids:
                state = self.roll(
                    self.roll_off_spec(
                        request,
                        round_number=round_number,
                        player_id=player_id,
                    )
                )
                player_rolls.append(
                    RollOffPlayerRoll(
                        player_id=player_id,
                        roll_result=state.original_result,
                        value=state.current_total,
                    )
                )
            round_result = RollOffRound(
                round_number=round_number,
                player_rolls=tuple(player_rolls),
            )
            rounds.append(round_result)
            if not round_result.is_tie:
                winner = round_result.winner_player_id
                if winner is None:
                    raise DiceRollSpecError("Roll-off winner could not be resolved.")
                result = RollOffResult(
                    request=request,
                    rounds=tuple(rounds),
                    winner_player_id=winner,
                )
                event = self.event_log.append("roll_off_resolved", result.to_payload())
                self._append_event_history(event)
                return result

    @staticmethod
    def roll_off_spec(
        request: RollOffRequest,
        *,
        round_number: int,
        player_id: str,
    ) -> DiceRollSpec:
        if type(request) is not RollOffRequest:
            raise DiceRollSpecError("Roll-off spec requires a RollOffRequest.")
        if player_id not in request.player_ids:
            raise DiceRollSpecError("Roll-off spec player_id must be in the request.")
        if type(round_number) is not int:
            raise DiceRollSpecError("Roll-off round_number must be an integer.")
        if round_number < 1:
            raise DiceRollSpecError("Roll-off round_number must be at least 1.")
        return DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=f"Roll-off {request.purpose} round {round_number} for {player_id}",
            roll_type="roll_off",
            actor_id=player_id,
        )

    def roll_random_characteristic(
        self,
        *,
        characteristic: Characteristic,
        timing: RandomCharacteristicTiming,
        scope_id: str,
        expression: DiceExpression,
        reason: str,
        actor_id: str | None = None,
    ) -> RandomCharacteristicRoll:
        timing = _random_characteristic_timing(timing)
        cached = self._random_move_characteristic_roll(characteristic, timing, scope_id)
        if cached is not None:
            return cached
        state = self.roll(
            _random_characteristic_spec(
                characteristic=characteristic,
                timing=timing,
                scope_id=scope_id,
                expression=expression,
                reason=reason,
                actor_id=actor_id,
            )
        )
        return self._record_random_characteristic_roll(
            characteristic=characteristic,
            timing=timing,
            scope_id=scope_id,
            roll_state=state,
        )

    def roll_random_characteristic_fixed(
        self,
        *,
        characteristic: Characteristic,
        timing: RandomCharacteristicTiming,
        scope_id: str,
        expression: DiceExpression,
        reason: str,
        values: Iterable[int],
        actor_id: str | None = None,
    ) -> RandomCharacteristicRoll:
        timing = _random_characteristic_timing(timing)
        cached = self._random_move_characteristic_roll(characteristic, timing, scope_id)
        if cached is not None:
            return cached
        state = self.roll_fixed(
            _random_characteristic_spec(
                characteristic=characteristic,
                timing=timing,
                scope_id=scope_id,
                expression=expression,
                reason=reason,
                actor_id=actor_id,
            ),
            values,
        )
        return self._record_random_characteristic_roll(
            characteristic=characteristic,
            timing=timing,
            scope_id=scope_id,
            roll_state=state,
        )

    def record_decision(
        self,
        *,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> DecisionRecord:
        record = DecisionRecord(
            record_id=f"decision-record-{len(self._decision_records) + 1:06d}",
            request=request,
            result=result,
        )
        self._decision_records.append(record)
        self.rng.append_history(_rng_payload_history_token(cast(JsonValue, record.to_payload())))
        event = self.event_log.append("decision_recorded", record.to_payload())
        self._append_event_history(event)
        return record

    def request_reroll(
        self,
        state: DiceRollState,
        *,
        allowed_selections: Iterable[Iterable[int]] | None = None,
        permission: RerollPermission | None = None,
    ) -> DecisionRequest:
        request = self.build_reroll_request(
            state,
            request_id=f"decision-request-{self._decision_request_counter + 1:06d}",
            allowed_selections=allowed_selections,
            permission=permission,
        )
        self._decision_request_counter += 1
        event = self.event_log.append("decision_requested", request.to_payload())
        self.rng.append_history(_rng_payload_history_token(cast(JsonValue, request.to_payload())))
        self._append_event_history(event)
        return request

    def build_reroll_request(
        self,
        state: DiceRollState,
        *,
        request_id: str,
        actor_id: str | None = None,
        allowed_selections: Iterable[Iterable[int]] | None = None,
        permission: RerollPermission | None = None,
        extra_payload: dict[str, JsonValue] | None = None,
        ignored_reroll_forbidden_rule_ids: tuple[str, ...] = (),
        max_selected_indices: int | None = None,
    ) -> DecisionRequest:
        _validate_unassigned_reroll_state(state)
        if state.original_result.spec.roll_type == "roll_off":
            raise DecisionError("Roll-off dice cannot be rerolled.")
        ignored_forbidden_ids = _validate_string_tuple(
            "ignored_reroll_forbidden_rule_ids",
            ignored_reroll_forbidden_rule_ids,
        )
        remaining_forbidden_ids = tuple(
            rule_id
            for rule_id in state.original_result.spec.reroll_forbidden_rule_ids
            if rule_id not in ignored_forbidden_ids
        )
        if remaining_forbidden_ids:
            raise DecisionError("Dice roll has source rules that forbid rerolls.")
        if permission is not None:
            if allowed_selections is not None:
                raise DecisionError("Reroll request must use permission or selections, not both.")
            reroll_request = RerollDecisionRequest.from_state(state, permission)
            selections = reroll_request.allowed_selections
            permission_payload: JsonValue = validate_json_value(permission.to_payload())
        else:
            if allowed_selections is None:
                raise DecisionError("Reroll request requires allowed selections or permission.")
            selections = _validate_raw_reroll_selections(allowed_selections, state=state)
            permission_payload = None

        payload: dict[str, JsonValue] = {
            "roll_id": state.original_result.roll_id,
            "roll_type": state.original_result.spec.roll_type,
            "allowed_selections": [list(selection) for selection in selections],
            "current_values": list(state.current_values),
        }
        if max_selected_indices is not None:
            if (
                type(max_selected_indices) is not int
                or not 1 <= max_selected_indices <= len(selections)
                or any(len(selection) != 1 for selection in selections)
                or permission is None
                or permission.mandatory
            ):
                raise DecisionError(
                    "Bounded rerolls require optional, independently eligible dice."
                )
            payload["max_selected_indices"] = max_selected_indices
        if permission_payload is not None:
            payload["permission"] = permission_payload
        if extra_payload is not None:
            extra_json = validate_json_value(extra_payload)
            if not isinstance(extra_json, dict):
                raise DecisionError("Reroll request extra_payload must be an object.")
            payload.update(extra_json)
        if max_selected_indices is not None:
            return DecisionRequest(
                request_id=request_id,
                decision_type=DICE_REROLL_COMPONENTS_DECISION_TYPE,
                actor_id=actor_id,
                payload=payload,
                options=(parameterized_decision_option(),),
            )
        return DecisionRequest(
            request_id=request_id,
            decision_type=DICE_REROLL_DECISION_TYPE,
            actor_id=state.original_result.spec.actor_id if actor_id is None else actor_id,
            payload=payload,
            options=_reroll_options(
                selections, allow_decline=permission is None or not permission.mandatory
            ),
        )

    def resolve_reroll(
        self,
        state: DiceRollState,
        *,
        request: DecisionRequest,
        result: DecisionResult,
        record_decision: bool = True,
    ) -> DiceRollState:
        self.validate_reroll_decision(state, request, result)
        if record_decision:
            self.record_decision(request=request, result=result)
        selected_indices = _extract_index_list(result.payload, key="selected_indices")
        if not selected_indices:
            event = self.event_log.append(
                "dice_reroll_declined",
                {
                    "roll_id": state.original_result.roll_id,
                    "decision_id": result.result_id,
                    "request_id": request.request_id,
                },
            )
            self._append_event_history(event)
            return state

        replacement_spec = DiceRollSpec(
            expression=DiceExpression(
                quantity=len(selected_indices),
                sides=state.original_result.spec.expression.sides,
            ),
            reason=f"Reroll selected dice for {state.original_result.spec.reason}",
            roll_type=f"{state.original_result.spec.roll_type}.reroll",
            actor_id=state.original_result.spec.actor_id,
        )
        replacement_result = self._produce_result(replacement_spec)
        self._record_roll(replacement_result)
        updated_state = state.with_reroll(
            decision_id=result.result_id,
            request_id=request.request_id,
            selected_indices=selected_indices,
            replacement_result=replacement_result,
        )
        event = self.event_log.append("dice_reroll_resolved", updated_state.to_payload())
        self._append_event_history(event)
        return updated_state

    def _produce_result(self, spec: DiceRollSpec) -> DiceRollResult:
        if self._injected_results:
            result = self._injected_results[0]
            if result.spec != spec:
                raise DiceRollSpecError("Injected dice result does not match requested spec.")
            self._injected_results.popleft()
            self._roll_counter += 1
            return result

        roll_id = self._next_roll_id()
        values = [
            self.rng.randint_inclusive(
                1,
                spec.expression.sides,
                stream_label=f"{roll_id}:{spec.roll_type}:{spec.reason}:die-{die_index}",
            )
            for die_index in range(spec.expression.quantity)
        ]
        return DiceRollResult.from_values(
            roll_id=roll_id,
            spec=spec,
            values=values,
            source="rng",
        )

    def _record_roll(self, result: DiceRollResult) -> None:
        event = self.event_log.append("dice_rolled", result.to_payload())
        self._append_event_history(event)

    def _record_d3_result(self, result: D3RollResult) -> None:
        event = self.event_log.append("d3_roll_resolved", result.to_payload())
        self._append_event_history(event)

    def _random_move_characteristic_roll(
        self,
        characteristic: Characteristic,
        timing: RandomCharacteristicTiming,
        scope_id: str,
    ) -> RandomCharacteristicRoll | None:
        if (
            characteristic is not Characteristic.MOVEMENT
            or timing is not RandomCharacteristicTiming.UNIT_WHEN_SELECTED_TO_MOVE
        ):
            return None
        return self._random_move_characteristic_rolls.get((scope_id, characteristic))

    def _record_random_characteristic_roll(
        self,
        *,
        characteristic: Characteristic,
        timing: RandomCharacteristicTiming,
        scope_id: str,
        roll_state: DiceRollState,
    ) -> RandomCharacteristicRoll:
        result = RandomCharacteristicRoll(
            characteristic=characteristic,
            timing=timing,
            scope_id=scope_id,
            roll_state=roll_state,
            value=roll_state.current_total,
        )
        if (
            characteristic is Characteristic.MOVEMENT
            and timing is RandomCharacteristicTiming.UNIT_WHEN_SELECTED_TO_MOVE
        ):
            self._random_move_characteristic_rolls[(scope_id, characteristic)] = result
        event = self.event_log.append("random_characteristic_rolled", result.to_payload())
        self._append_event_history(event)
        return result

    def _next_roll_id(self) -> str:
        self._roll_counter += 1
        return f"roll-{self._roll_counter:06d}"

    def _append_event_history(self, event: EventRecord) -> None:
        suffix = self.event_log.records_since(self._rng_history_scanned_event_count)
        if not suffix or suffix[-1] is not event:
            raise DecisionError("Dice history event must be the current appended event.")
        self._rng_history_neutral_event_count += sum(
            record.event_type in _RNG_HISTORY_NEUTRAL_EVENT_TYPES for record in suffix
        )
        self._rng_history_scanned_event_count += len(suffix)
        if event.event_type in _RNG_HISTORY_NEUTRAL_EVENT_TYPES:
            return
        self.rng.append_history(
            _rng_history_token(
                event,
                neutral_event_count=self._rng_history_neutral_event_count,
            )
        )

    def _seed_existing_event_history(self) -> None:
        self._seed_history_segment(self.event_log.records)

    def _seed_history_segment(
        self, records: tuple[EventRecord, ...], *, initial_tokens: list[str] | None = None
    ) -> None:
        """Project the next contiguous, already recorded segment exactly once."""

        def append_token(token: str) -> None:
            if initial_tokens is None:
                self.rng.append_history(token)
            else:
                initial_tokens.append(token)

        neutral_event_count = self._rng_history_neutral_event_count
        for event in records:
            if event.event_type in _RNG_HISTORY_NEUTRAL_EVENT_TYPES:
                neutral_event_count += 1
                continue

            event_history_token = _rng_history_token(
                event,
                neutral_event_count=neutral_event_count,
            )
            if event.event_type == "decision_requested":
                request = DecisionRequest.from_payload(cast(DecisionRequestPayload, event.payload))
                self._decision_request_counter += 1
                append_token(_rng_payload_history_token(cast(JsonValue, request.to_payload())))
                append_token(event_history_token)
                continue

            if event.event_type == "decision_recorded":
                record = DecisionRecord.from_payload(cast(DecisionRecordPayload, event.payload))
                expected_record_id = f"decision-record-{len(self._decision_records) + 1:06d}"
                if record.record_id != expected_record_id:
                    raise DecisionError("Decision records must be sequential.")
                self._decision_records.append(record)
                append_token(_rng_payload_history_token(cast(JsonValue, record.to_payload())))
                append_token(event_history_token)
                continue

            append_token(event_history_token)
            if event.event_type == "dice_rolled":
                self._roll_counter += 1
                self.rng.draw_count += _restored_rng_draw_count(event.payload)
        self._rng_history_neutral_event_count = neutral_event_count
        self._rng_history_scanned_event_count += len(records)

    def validate_reroll_decision(
        self,
        state: DiceRollState,
        request: DecisionRequest,
        result: DecisionResult,
    ) -> None:
        _validate_unassigned_reroll_state(state)
        bounded = request.decision_type == DICE_REROLL_COMPONENTS_DECISION_TYPE
        if not bounded and request.decision_type != DICE_REROLL_DECISION_TYPE:
            raise DecisionError("Reroll request has the wrong decision_type.")
        result.validate_for_request(request)
        request_roll_id = _extract_string(request.payload, key="roll_id")
        if request_roll_id != state.original_result.roll_id:
            raise DecisionError("Reroll request does not target this dice roll.")
        request_roll_type = _extract_string(request.payload, key="roll_type")
        if request_roll_type != state.original_result.spec.roll_type:
            raise DecisionError("Reroll request roll_type does not match this dice roll.")
        request_current_values = _extract_int_list(request.payload, key="current_values")
        if request_current_values != state.current_values:
            raise DecisionError("Reroll request current_values do not match current dice state.")
        allowed_selections = set(
            _extract_index_selections(request.payload, key="allowed_selections")
        )
        selected_indices = _extract_index_list(result.payload, key="selected_indices")
        if bounded:
            submission = result.payload
            if (
                not isinstance(submission, dict)
                or set(submission) != {"submission_kind", "selected_indices"}
                or submission["submission_kind"] != "dice_reroll_components"
            ):
                raise DecisionError("A bounded reroll requires a dice component submission.")
            cap = (
                request.payload.get("max_selected_indices")
                if isinstance(request.payload, dict)
                else None
            )
            if (
                type(cap) is not int
                or not 1 <= cap <= len(allowed_selections)
                or len(selected_indices) > cap
                or any((index,) not in allowed_selections for index in selected_indices)
            ):
                raise DecisionError("Reroll selection exceeds its eligible dice or count.")
        elif selected_indices and selected_indices not in allowed_selections:
            raise DecisionError("Reroll selected_indices must match an allowed selection.")
        permission_payload = _extract_optional_object(request.payload, key="permission")
        if permission_payload is not None:
            permission = RerollPermission.from_payload(
                _reroll_permission_payload(permission_payload)
            )
            if not selected_indices:
                if permission.mandatory:
                    raise DecisionError("A mandatory reroll cannot be declined.")
                return
            if bounded and permission.mandatory:
                raise DecisionError("Bounded reroll permission must be optional.")
            try:
                if bounded:
                    for index in selected_indices:
                        permission.validate_selection(state, RerollSelection(indices=(index,)))
                else:
                    permission.validate_selection(state, RerollSelection(indices=selected_indices))
            except DiceRollSpecError as exc:
                raise DecisionError("Reroll selected_indices violate permission.") from exc


def _coerce_result(result: DiceRollResult | DiceRollResultPayload) -> DiceRollResult:
    if isinstance(result, DiceRollResult):
        return result
    return DiceRollResult.from_payload(result)


def _random_characteristic_timing(timing: object) -> RandomCharacteristicTiming:
    if type(timing) is RandomCharacteristicTiming:
        return timing
    if type(timing) is not str:
        raise DiceRollSpecError("Random characteristic timing must be a token.")
    try:
        return RandomCharacteristicTiming(timing)
    except ValueError as exc:
        raise DiceRollSpecError(f"Unsupported random characteristic timing: {timing}.") from exc


def _random_characteristic_spec(
    *,
    characteristic: Characteristic,
    timing: RandomCharacteristicTiming,
    scope_id: str,
    expression: DiceExpression,
    reason: str,
    actor_id: str | None,
) -> DiceRollSpec:
    if type(characteristic) is not Characteristic:
        raise DiceRollSpecError("Random characteristic requires a Characteristic.")
    if type(timing) is not RandomCharacteristicTiming:
        raise DiceRollSpecError("Random characteristic requires a RandomCharacteristicTiming.")
    if type(expression) is not DiceExpression:
        raise DiceRollSpecError("Random characteristic requires a DiceExpression.")
    if type(scope_id) is not str or not scope_id.strip():
        raise DiceRollSpecError("Random characteristic scope_id must not be empty.")
    return DiceRollSpec(
        expression=expression,
        reason=reason,
        roll_type=f"random_characteristic.{characteristic.value}.{timing.value}.{scope_id}",
        actor_id=actor_id,
    )


def _reroll_options(
    selections: tuple[tuple[int, ...], ...], *, allow_decline: bool
) -> tuple[DecisionOption, ...]:
    options: list[DecisionOption] = []
    if allow_decline:
        options.append(
            DecisionOption(
                option_id="decline",
                label="Decline reroll",
                payload={"selected_indices": []},
            )
        )
    for selection in selections:
        selected_label = ",".join(str(index) for index in selection)
        options.append(
            DecisionOption(
                option_id=f"reroll:{selected_label}",
                label=f"Reroll dice {selected_label}",
                payload={"selected_indices": list(selection)},
            )
        )
    return tuple(options)


def _extract_string(payload: JsonValue, *, key: str) -> str:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, str):
        raise DecisionError(f"Decision payload key must be a string: {key}.")
    return value


def _extract_index_list(payload: JsonValue, *, key: str) -> tuple[int, ...]:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, list):
        raise DecisionError(f"Decision payload key must be an index list: {key}.")
    return _validate_index_list(tuple(value), field_name=key)


def _extract_index_selections(payload: JsonValue, *, key: str) -> tuple[tuple[int, ...], ...]:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, list):
        raise DecisionError(f"Decision payload key must be an index selection list: {key}.")

    selections: list[tuple[int, ...]] = []
    for selection in value:
        if not isinstance(selection, list):
            raise DecisionError(f"Decision payload key must contain index lists: {key}.")
        selections.append(_validate_index_list(tuple(selection), field_name=key))
    return _validate_unique_index_selections(tuple(selections), field_name=key)


def _reroll_permission_payload(payload: dict[str, JsonValue]) -> RerollPermissionPayload:
    parsed: RerollPermissionPayload = {
        "source_id": _extract_string(payload, key="source_id"),
        "timing_window": _extract_string(payload, key="timing_window"),
        "owning_player_id": _extract_string(payload, key="owning_player_id"),
        "eligible_roll_type": _extract_string(payload, key="eligible_roll_type"),
        "component_selection_policy": _extract_string(payload, key="component_selection_policy"),
        "allowed_component_selections": _optional_index_selection_payload(
            payload,
            key="allowed_component_selections",
        ),
    }
    if "mandatory" in payload:
        mandatory = payload["mandatory"]
        if type(mandatory) is not bool:
            raise DecisionError("Reroll permission mandatory must be a boolean.")
        parsed["mandatory"] = mandatory
    return parsed


def _optional_index_selection_payload(
    payload: JsonValue,
    *,
    key: str,
) -> list[list[int]] | None:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if value is None:
        return None
    if not isinstance(value, list):
        raise DecisionError(f"Decision payload key must be an index selection list: {key}.")
    selections: list[list[int]] = []
    for selection in value:
        if not isinstance(selection, list):
            raise DecisionError(f"Decision payload key must contain index lists: {key}.")
        selections.append(list(_validate_index_list(tuple(selection), field_name=key)))
    return selections


def _extract_object(payload: JsonValue, *, key: str) -> dict[str, JsonValue]:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, dict):
        raise DecisionError(f"Decision payload key must be an object: {key}.")
    return value


def _extract_optional_object(payload: JsonValue, *, key: str) -> dict[str, JsonValue] | None:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        return None
    value = payload[key]
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DecisionError(f"Decision payload key must be an object or null: {key}.")
    return value


def _extract_int(payload: JsonValue, *, key: str) -> int:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if type(value) is not int:
        raise DecisionError(f"Decision payload key must be an integer: {key}.")
    return value


def _extract_int_list(payload: JsonValue, *, key: str) -> tuple[int, ...]:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, list):
        raise DecisionError(f"Decision payload key must be an integer list: {key}.")

    validated: list[int] = []
    for item in value:
        if type(item) is not int:
            raise DecisionError(f"Decision payload key must contain integers: {key}.")
        validated.append(item)
    return tuple(validated)


def _dice_expression_payload(payload: JsonValue) -> DiceExpressionPayload:
    return {
        "quantity": _extract_int(payload, key="quantity"),
        "sides": _extract_int(payload, key="sides"),
        "modifier": _extract_int(payload, key="modifier"),
    }


def _dice_roll_spec_payload(payload: JsonValue) -> DiceRollSpecPayload:
    return {
        "expression": _dice_expression_payload(_extract_object(payload, key="expression")),
        "reason": _extract_string(payload, key="reason"),
        "roll_type": _extract_string(payload, key="roll_type"),
        "actor_id": _extract_optional_string(payload, key="actor_id"),
        "reroll_forbidden_rule_ids": list(
            _extract_string_list(payload, key="reroll_forbidden_rule_ids")
        ),
    }


def _dice_roll_result_from_payload(payload: JsonValue) -> DiceRollResult:
    return DiceRollResult.from_payload(
        {
            "roll_id": _extract_string(payload, key="roll_id"),
            "spec": _dice_roll_spec_payload(_extract_object(payload, key="spec")),
            "values": list(_extract_int_list(payload, key="values")),
            "total": _extract_int(payload, key="total"),
            "source": _dice_roll_source(payload),
        }
    )


def _dice_roll_source(payload: JsonValue) -> DiceRollSource:
    source = _extract_string(payload, key="source")
    if source == "rng":
        return "rng"
    if source == "fixed":
        return "fixed"
    if source == "injected":
        return "injected"
    raise DecisionError("dice_rolled event source must be rng, fixed, or injected.")


def _extract_string_list(payload: JsonValue, *, key: str) -> tuple[str, ...]:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if not isinstance(value, list):
        raise DecisionError(f"Decision payload key must be a string list: {key}.")

    validated: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise DecisionError(f"Decision payload key must contain strings: {key}.")
        validated.append(item)
    return tuple(validated)


def _extract_optional_string(payload: JsonValue, *, key: str) -> str | None:
    if not isinstance(payload, dict):
        raise DecisionError("Decision payload must be an object.")
    if key not in payload:
        raise DecisionError(f"Decision payload missing required key: {key}.")
    value = payload[key]
    if value is None:
        return None
    if not isinstance(value, str):
        raise DecisionError(f"Decision payload key must be a string or null: {key}.")
    return value


def _restored_rng_draw_count(payload: JsonValue) -> int:
    result = _dice_roll_result_from_payload(payload)
    return len(result.values) if result.source == "rng" else 0


def _validate_index_selections(
    selections: Iterable[Iterable[int]],
    *,
    state: DiceRollState,
) -> tuple[tuple[int, ...], ...]:
    selection_values = cast(object, selections)
    if not isinstance(selection_values, Iterable):
        raise DecisionError("Reroll allowed_selections must be iterable.")

    validated: list[tuple[int, ...]] = []
    for selection in cast(Iterable[object], selection_values):
        if not isinstance(selection, Iterable):
            raise DecisionError("Reroll allowed_selections must contain iterable selections.")
        index_selection = _validate_index_list(
            tuple(cast(Iterable[object], selection)),
            field_name="allowed_selections",
        )
        for index in index_selection:
            if index >= len(state.current_values):
                raise DecisionError("Reroll allowed selection index is outside the current dice.")
        validated.append(index_selection)
    return _validate_unique_index_selections(tuple(validated), field_name="allowed_selections")


# TODO(Phase 10J): remove raw allowed_selections after callers provide RerollPermission metadata.
def _validate_raw_reroll_selections(
    selections: Iterable[Iterable[int]],
    *,
    state: DiceRollState,
) -> tuple[tuple[int, ...], ...]:
    validated = _validate_index_selections(selections, state=state)
    already_rerolled = set(state.rerolled_indices())
    for selection in validated:
        if any(index in already_rerolled for index in selection):
            raise DecisionError(
                "Raw reroll allowed_selections cannot include an already-rerolled die."
            )

    full_selection = tuple(range(len(state.current_values)))
    expected = ((0,),) if len(state.current_values) == 1 else (full_selection,)
    if validated != expected:
        raise DecisionError("Raw reroll allowed_selections must offer only the whole roll.")
    return validated


def _validate_string_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise DecisionError(f"{field_name} must be a tuple.")
    validated: list[str] = []
    seen: set[str] = set()
    for raw_value in cast(tuple[object, ...], values):
        if type(raw_value) is not str:
            raise DecisionError(f"{field_name} values must be strings.")
        value = raw_value.strip()
        if not value:
            raise DecisionError(f"{field_name} values must not be empty.")
        if value in seen:
            raise DecisionError(f"{field_name} values must not contain duplicates.")
        seen.add(value)
        validated.append(value)
    return tuple(validated)


def _validate_unique_index_selections(
    selections: tuple[tuple[int, ...], ...],
    *,
    field_name: str,
) -> tuple[tuple[int, ...], ...]:
    if not selections:
        raise DecisionError(f"Decision {field_name} must not be empty.")

    seen: set[tuple[int, ...]] = set()
    for selection in selections:
        if not selection:
            raise DecisionError(f"Decision {field_name} must not contain empty selections.")
        if selection in seen:
            raise DecisionError(f"Decision {field_name} must not contain duplicate selections.")
        seen.add(selection)
    return tuple(sorted(selections))


def _validate_index_list(indices: tuple[object, ...], *, field_name: str) -> tuple[int, ...]:
    validated: list[int] = []
    previous = -1
    for index in indices:
        if type(index) is not int:
            raise DecisionError(f"Decision {field_name} must contain integers.")
        if index < 0:
            raise DecisionError(f"Decision {field_name} must not contain negative indices.")
        if index <= previous:
            raise DecisionError(f"Decision {field_name} must be unique and ascending.")
        previous = index
        validated.append(index)
    return tuple(validated)


def _validate_unassigned_reroll_state(state: DiceRollState) -> None:
    if state.result_override is not None:
        raise DecisionError("Cannot reroll an assigned dice result.")
