"""Continue an activated rule's ordered Battle-shock tests across native choices."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.engine.battle_shock import (
    BattleShockResult,
    BattleShockTestReason,
    BattleShockTestRequest,
)
from warhammer40k_core.engine.battle_shock_hooks import BattleShockModifierApplication
from warhammer40k_core.engine.battle_shock_model_authority import battle_shock_model_ids
from warhammer40k_core.engine.battle_shock_resolution import BattleShockPassedStatePolicy
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    resolve_battle_shock_test,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
    from warhammer40k_core.engine.game_state import GameState

SOURCE_KIND = "rule_battle_shock_batch"
_STARTED = "battle_shock_batch_started"
_COMPLETED = "battle_shock_batch_completed"
_RESOLVED = "battle_shock_test_resolved"


@dataclass(frozen=True, slots=True)
class BattleShockBatch:
    game_id: str
    battle_round: int
    active_player_id: str
    player_id: str
    phase: BattlePhase
    hook_id: str
    source_id: str
    occurrence_id: str
    reason: BattleShockTestReason
    target_unit_ids: tuple[str, ...]
    phase_start_shocked_ids: tuple[str, ...]
    below_half_strength_penalty: int = 0

    def __post_init__(self) -> None:
        if (
            any(
                type(value) is not str or not value
                for value in (
                    self.game_id,
                    self.active_player_id,
                    self.player_id,
                    self.hook_id,
                    self.source_id,
                    self.occurrence_id,
                    *self.target_unit_ids,
                    *self.phase_start_shocked_ids,
                )
            )
            or self.target_unit_ids != tuple(sorted(set(self.target_unit_ids)))
            or not self.target_unit_ids
            or self.phase_start_shocked_ids != tuple(sorted(set(self.phase_start_shocked_ids)))
            or type(self.battle_round) is not int
            or self.battle_round < 1
            or type(self.phase) is not BattlePhase
            or self.reason
            not in (
                BattleShockTestReason.FORCED_BY_ARMY_RULE,
                BattleShockTestReason.FORCED_BY_STRATAGEM,
            )
            or type(self.below_half_strength_penalty) is not int
            or self.below_half_strength_penalty > 0
        ):
            raise GameLifecycleError("Battle-shock batch source fields are invalid.")

    def to_payload(self) -> JsonValue:
        return validate_json_value(
            {
                "game_id": self.game_id,
                "battle_round": self.battle_round,
                "active_player_id": self.active_player_id,
                "player_id": self.player_id,
                "phase": self.phase.value,
                "hook_id": self.hook_id,
                "source_id": self.source_id,
                "occurrence_id": self.occurrence_id,
                "reason": self.reason.value,
                "target_unit_ids": list(self.target_unit_ids),
                "phase_start_shocked_ids": list(self.phase_start_shocked_ids),
                "below_half_strength_penalty": self.below_half_strength_penalty,
            }
        )

    @classmethod
    def from_event(cls, event: EventRecord) -> BattleShockBatch:
        row = event.payload
        if event.event_type != _STARTED or not isinstance(row, dict):
            raise GameLifecycleError("Battle-shock batch trigger lacks its source context.")
        try:
            batch = cls(
                game_id=cast(str, row["game_id"]),
                battle_round=cast(int, row["battle_round"]),
                active_player_id=cast(str, row["active_player_id"]),
                player_id=cast(str, row["player_id"]),
                phase=BattlePhase(cast(str, row["phase"])),
                hook_id=cast(str, row["hook_id"]),
                source_id=cast(str, row["source_id"]),
                occurrence_id=cast(str, row["occurrence_id"]),
                reason=BattleShockTestReason(cast(str, row["reason"])),
                target_unit_ids=tuple(cast(list[str], row["target_unit_ids"])),
                phase_start_shocked_ids=tuple(cast(list[str], row["phase_start_shocked_ids"])),
                below_half_strength_penalty=cast(int, row["below_half_strength_penalty"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise GameLifecycleError("Battle-shock batch context is invalid.") from error
        if batch.to_payload() != row:
            raise GameLifecycleError("Battle-shock batch context drifted.")
        return batch

    def request_id(self, target_unit_id: str) -> str:
        return f"{self.occurrence_id}:battle-shock:{target_unit_id}"

    def modifier_applications(
        self, request_id: str, strength: BelowHalfStrengthContext | None
    ) -> tuple[BattleShockModifierApplication, ...]:
        if (
            not self.below_half_strength_penalty
            or strength is None
            or not strength.is_below_half_strength
        ):
            return ()
        return (
            BattleShockModifierApplication(
                hook_id=self.hook_id,
                source_id=self.source_id,
                modifiers=(
                    RollModifier(
                        modifier_id=f"{request_id}:{self.hook_id}:below-half-strength",
                        source_id=self.source_id,
                        operand=self.below_half_strength_penalty,
                    ),
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class BattleShockBatchSourceContext:
    batch: BattleShockBatch
    state: GameState
    event_records: tuple[EventRecord, ...]
    decision_records: tuple[DecisionRecord, ...]
    activation_event_index: int
    historical: HistoricalBattleShockAuthorityContext | None


@dataclass(frozen=True, slots=True)
class BattleShockBatchCompletionContext:
    batch: BattleShockBatch
    state: GameState
    decisions: DecisionController
    batch_event_id: str


def observe_batch(decisions: DecisionController, batch: BattleShockBatch) -> None:
    decisions.event_log.append(_STARTED, batch.to_payload())


def _batch_observation(
    *, events: tuple[EventRecord, ...], batch_event_id: str
) -> tuple[int, BattleShockBatch]:
    matches = tuple(
        (index, event)
        for index, event in enumerate(events)
        if event.event_type == _STARTED and event.event_id == batch_event_id
    )
    if len(matches) != 1:
        raise GameLifecycleError("Battle-shock test lacks its exact batch observation.")
    index, event = matches[0]
    return index, BattleShockBatch.from_event(event)


def batch_for_resolved_test(
    events: tuple[EventRecord, ...], result: BattleShockResult
) -> BattleShockBatch | None:
    result_payload = validate_json_value(result.to_payload())
    for index, event in enumerate(events):
        payload = event.payload
        if (
            event.event_type == _RESOLVED
            and isinstance(payload, dict)
            and payload.get("source_kind") == SOURCE_KIND
            and payload.get("battle_shock_result") == result_payload
            and isinstance(batch_event_id := payload.get("batch_event_id"), str)
        ):
            _, batch = _batch_observation(events=events[:index], batch_event_id=batch_event_id)
            if result.request.request_id in tuple(
                batch.request_id(target) for target in batch.target_unit_ids
            ):
                return batch
    return None


def _resolved_test_ids(events: tuple[EventRecord, ...], batch_event_id: str) -> tuple[str, ...]:
    ids: list[str] = []
    for event in events:
        payload = event.payload
        if (
            event.event_type != _RESOLVED
            or not isinstance(payload, dict)
            or payload.get("batch_event_id") != batch_event_id
        ):
            continue
        result = payload.get("battle_shock_result")
        request = result.get("request") if isinstance(result, dict) else None
        if not isinstance(request, dict) or not isinstance(
            unit_id := request.get("unit_instance_id"), str
        ):
            raise GameLifecycleError("Battle-shock batch result lost its target identity.")
        ids.append(unit_id)
    return tuple(ids)


def validate_batch_test_envelope(
    *, events: tuple[EventRecord, ...], base: dict[str, JsonValue], request: BattleShockTestRequest
) -> tuple[int, BattleShockBatch]:
    batch_event_id = base.get("batch_event_id")
    if type(batch_event_id) is not str or set(base) != {
        "source_kind",
        "game_id",
        "battle_round",
        "phase",
        "active_player_id",
        "batch_event_id",
    }:
        raise GameLifecycleError("Battle-shock batch test envelope drifted.")
    index, batch = _batch_observation(events=events, batch_event_id=batch_event_id)
    prior = _resolved_test_ids(events, batch_event_id)
    if (
        base["source_kind"] != SOURCE_KIND
        or base["game_id"] != batch.game_id
        or base["battle_round"] != batch.battle_round
        or base["phase"] != batch.phase.value
        or base["active_player_id"] != batch.active_player_id
        or request.game_id != batch.game_id
        or request.battle_round != batch.battle_round
        or request.reason is not batch.reason
        or request.request_id != batch.request_id(request.unit_instance_id)
        or (*prior, request.unit_instance_id) != batch.target_unit_ids[: len(prior) + 1]
    ):
        raise GameLifecycleError("Battle-shock batch test sequence drifted.")
    return index, batch


def validate_batch_source(
    *,
    context: BattleShockBatchSourceContext,
    bundle: RuntimeContentBundle,
) -> None:
    validators = tuple(
        binding.batch_source_validator
        for binding in bundle.battle_shock_hook_registry.bindings
        if binding.hook_id == context.batch.hook_id
        and binding.source_id == context.batch.source_id
        and binding.batch_source_validator is not None
    )
    if len(validators) != 1:
        raise GameLifecycleError("Battle-shock batch source is not uniquely loaded.")
    validators[0](context)


def active_batch(
    events: tuple[EventRecord, ...],
) -> tuple[int, EventRecord, BattleShockBatch] | None:
    completed: set[str] = set()
    for index in range(len(events) - 1, -1, -1):
        event = events[index]
        if event.event_type == _COMPLETED:
            payload = event.payload
            if not isinstance(payload, dict) or not isinstance(
                batch_id := payload.get("batch_event_id"), str
            ):
                raise GameLifecycleError("Battle-shock batch completion event is invalid.")
            completed.add(batch_id)
        elif event.event_type == _STARTED and event.event_id not in completed:
            return index, event, BattleShockBatch.from_event(event)
    return None


def _assert_current(state: GameState, batch: BattleShockBatch) -> None:
    if (
        batch.game_id != state.game_id
        or batch.battle_round != state.battle_round
        or batch.phase is not state.current_battle_phase
        or batch.active_player_id != state.active_player_id
        or batch.player_id not in state.player_ids
    ):
        raise GameLifecycleError("Battle-shock batch escaped its source occurrence.")


def validate_active_batch(
    *, state: GameState, decisions: DecisionController, bundle: RuntimeContentBundle
) -> None:
    events = decisions.event_log.records
    active: tuple[int, EventRecord, BattleShockBatch] | None = None
    completed_targets: list[str] = []
    occurrences: set[tuple[str, str]] = set()
    for index, event in enumerate(events):
        if event.event_type == _STARTED:
            batch = BattleShockBatch.from_event(event)
            key = (batch.hook_id, batch.occurrence_id)
            if active is not None or key in occurrences:
                raise GameLifecycleError("Battle-shock batch occurrence is duplicated or overlaps.")
            occurrences.add(key)
            active = (index, event, batch)
        elif event.event_type == _COMPLETED:
            if (
                active is None
                or event.payload != {"batch_event_id": active[1].event_id}
                or tuple(completed_targets) != active[2].target_unit_ids
            ):
                raise GameLifecycleError("Battle-shock batch closed before all targets resolved.")
            active = None
            completed_targets.clear()
        elif (
            event.event_type == _RESOLVED
            and isinstance(payload := event.payload, dict)
            and payload.get("source_kind") == SOURCE_KIND
        ):
            if active is None or payload.get("batch_event_id") != active[1].event_id:
                raise GameLifecycleError("Battle-shock batch result has no open source.")
            result = payload.get("battle_shock_result")
            request = result.get("request") if isinstance(result, dict) else None
            if not isinstance(request, dict) or not isinstance(
                unit_id := request.get("unit_instance_id"), str
            ):
                raise GameLifecycleError("Battle-shock batch result lacks a target.")
            completed_targets.append(unit_id)
            if tuple(completed_targets) != active[2].target_unit_ids[: len(completed_targets)]:
                raise GameLifecycleError("Battle-shock batch result target order drifted.")
    if active is None:
        return
    start_index, _, batch = active
    _assert_current(state, batch)
    if completed_targets:
        return  # The loaded result validator authenticates the source and historical scope.
    validate_batch_source(
        context=BattleShockBatchSourceContext(
            batch, state, events, decisions.records, start_index, None
        ),
        bundle=bundle,
    )


def advance_batch(
    *,
    state: GameState,
    decisions: DecisionController,
    bundle: RuntimeContentBundle | None,
) -> LifecycleStatus | None:
    if decisions.queue.pending_requests or bundle is None:
        return None
    if not any(
        binding.batch_source_validator for binding in bundle.battle_shock_hook_registry.bindings
    ):
        return None
    events = decisions.event_log.records
    active = active_batch(events)
    if active is None:
        return None
    start_index, event, batch = active
    _assert_current(state, batch)
    completed = _resolved_test_ids(events, event.event_id)
    if completed != batch.target_unit_ids[: len(completed)]:
        raise GameLifecycleError("Battle-shock batch target progress drifted.")
    if not completed:
        validate_batch_source(
            context=BattleShockBatchSourceContext(
                batch, state, events, decisions.records, start_index, None
            ),
            bundle=bundle,
        )
    if completed == batch.target_unit_ids:
        provider = next(
            binding
            for binding in bundle.battle_shock_hook_registry.bindings
            if binding.hook_id == batch.hook_id and binding.source_id == batch.source_id
        )
        if provider.batch_completion_handler is not None:
            status = provider.batch_completion_handler(
                BattleShockBatchCompletionContext(batch, state, decisions, event.event_id)
            )
            if status is not None:
                return status
        decisions.event_log.append(_COMPLETED, {"batch_event_id": event.event_id})
        return None
    unit_id = batch.target_unit_ids[len(completed)]
    request_id = batch.request_id(unit_id)
    battlefield = state.battlefield_state
    if battlefield is None:
        raise GameLifecycleError("Battle-shock batch requires a battlefield.")
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    strength = BelowHalfStrengthContext.from_rules_unit(
        rules_unit=unit,
        starting_strength=state.starting_strength_record_for_unit(unit_id),
        current_model_ids=battle_shock_model_ids(
            rules_unit=unit, battlefield=battlefield, state=state, allow_off_battlefield=False
        ),
    )
    execution = resolve_battle_shock_test(
        runtime=BattleShockTestRuntime.from_runtime_content_bundle(bundle),
        state=state,
        decisions=decisions,
        request_id=request_id,
        target_unit_instance_id=unit_id,
        reason=batch.reason,
        active_player_id=batch.active_player_id,
        phase=batch.phase,
        phase_start_battle_shocked_unit_ids=batch.phase_start_shocked_ids,
        passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
        source_kind=SOURCE_KIND,
        source_payload={"batch_event_id": event.event_id},
        resolved_event_types=(_RESOLVED,),
        pending_phase_body_status="battle_shock_batch_pending",
        additional_modifier_applications=batch.modifier_applications(request_id, strength),
    )
    return execution.resolution.pending_status or LifecycleStatus.advanced(
        stage=state.stage, payload={"phase_body_status": "battle_shock_batch_advanced"}
    )


def validate_runtime_batch_test(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    request_event_index: int,
    request: BattleShockTestRequest,
    base: dict[str, JsonValue],
    phase_start_ids: tuple[str, ...],
    applications: tuple[BattleShockModifierApplication, ...],
    bundle: RuntimeContentBundle,
    historical_test: HistoricalBattleShockAuthorityContext | None = None,
) -> None:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        historical_battle_shock_authority_context,
    )

    source_index, batch = validate_batch_test_envelope(
        events=event_records[:request_event_index], base=base, request=request
    )
    if phase_start_ids != batch.phase_start_shocked_ids:
        raise GameLifecycleError("Battle-shock batch opening authority drifted.")
    historical_start = historical_battle_shock_authority_context(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        boundary_event_index=source_index,
        request=request,
        active_player_id=batch.active_player_id,
        phase=batch.phase,
        phase_start_battle_shocked_unit_ids=phase_start_ids,
        historical_effect_sources=bundle,
    )
    validate_batch_source(
        context=BattleShockBatchSourceContext(
            batch, state, event_records, decision_records, source_index, historical_start
        ),
        bundle=bundle,
    )
    current = historical_test
    if current is None:
        current = historical_battle_shock_authority_context(
            state=state,
            event_records=event_records,
            decision_records=decision_records,
            boundary_event_index=request_event_index,
            request=request,
            active_player_id=batch.active_player_id,
            phase=batch.phase,
            phase_start_battle_shocked_unit_ids=phase_start_ids,
            historical_effect_sources=bundle,
        )
    if request.player_id != current.rules_unit(request.unit_instance_id).owner_player_id or tuple(
        item for item in applications if item.hook_id == batch.hook_id
    ) != batch.modifier_applications(
        request.request_id, current.below_half_strength_context(request.unit_instance_id)
    ):
        raise GameLifecycleError("Battle-shock batch target or modifier authority drifted.")
