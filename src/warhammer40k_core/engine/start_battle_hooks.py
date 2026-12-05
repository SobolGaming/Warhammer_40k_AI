from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.lifecycle_hooks import LifecycleHookEvent, validate_hook_bindings
from warhammer40k_core.engine.phase import GameLifecycleError, GameLifecycleStage, LifecycleStatus
from warhammer40k_core.engine.sequencing import SequencingConflictContext
from warhammer40k_core.engine.timing_batch_runtime import timing_batches_for_context
from warhammer40k_core.engine.timing_rule_candidates import (
    TimingRuleCandidate,
    resolve_timing_rule_candidates,
)
from warhammer40k_core.engine.timing_windows import (
    TimingTriggerKind,
    TimingWindow,
    TimingWindowDescriptor,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameConfig, GameState


type StartBattleRequestHandler = Callable[["StartBattleRequestContext"], DecisionRequest | None]
type StartBattleResultHandler = Callable[["StartBattleResultContext"], bool]
type StartBattleCandidateHandler = Callable[
    ["StartBattleRequestContext"], tuple[TimingRuleCandidate, ...]
]


@dataclass(frozen=True, slots=True)
class StartBattleRequestContext:
    state: GameState
    decisions: DecisionController
    config: GameConfig
    authoritative_request_id: str | None = None

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameConfig, GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("StartBattleRequestContext state must be GameState.")
        if type(self.decisions) is not DecisionController:
            raise GameLifecycleError(
                "StartBattleRequestContext decisions must be DecisionController."
            )
        if type(self.config) is not GameConfig:
            raise GameLifecycleError("StartBattleRequestContext config must be GameConfig.")
        if self.authoritative_request_id is not None:
            object.__setattr__(
                self,
                "authoritative_request_id",
                _validate_identifier(
                    "authoritative_request_id",
                    self.authoritative_request_id,
                ),
            )
        _validate_start_battle_boundary(self.state)

    def issue_request_id(self) -> str:
        if self.authoritative_request_id is not None:
            return self.authoritative_request_id
        return self.state.next_decision_request_id()


@dataclass(frozen=True, slots=True)
class StartBattleResultContext:
    state: GameState
    decisions: DecisionController
    config: GameConfig
    request: DecisionRequest
    result: DecisionResult

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameConfig, GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("StartBattleResultContext state must be GameState.")
        if type(self.decisions) is not DecisionController:
            raise GameLifecycleError(
                "StartBattleResultContext decisions must be DecisionController."
            )
        if type(self.config) is not GameConfig:
            raise GameLifecycleError("StartBattleResultContext config must be GameConfig.")
        if type(self.request) is not DecisionRequest:
            raise GameLifecycleError("StartBattleResultContext request must be DecisionRequest.")
        if type(self.result) is not DecisionResult:
            raise GameLifecycleError("StartBattleResultContext result must be DecisionResult.")
        _validate_start_battle_boundary(self.state)


@dataclass(frozen=True, slots=True)
class StartBattleHookBinding:
    hook_id: str
    source_id: str
    request_handler: StartBattleRequestHandler | None = None
    result_handler: StartBattleResultHandler | None = None
    request_priority: int = 0
    candidate_handler: StartBattleCandidateHandler | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "hook_id", _validate_identifier("hook_id", self.hook_id))
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        if (
            self.request_handler is None
            and self.result_handler is None
            and self.candidate_handler is None
        ):
            raise GameLifecycleError("StartBattleHookBinding requires a handler.")
        if self.candidate_handler is not None and (
            not callable(self.candidate_handler)
            or self.request_handler is not None
            or self.request_priority != 0
        ):
            raise GameLifecycleError(
                "Sequenced start-battle hooks require an independent candidate handler."
            )
        if self.request_handler is not None and not callable(self.request_handler):
            raise GameLifecycleError("StartBattleHookBinding request_handler must be callable.")
        if self.result_handler is not None and not callable(self.result_handler):
            raise GameLifecycleError("StartBattleHookBinding result_handler must be callable.")
        if type(self.request_priority) is not int or self.request_priority < 0:
            raise GameLifecycleError(
                "StartBattleHookBinding request_priority must be a non-negative int."
            )


@dataclass(frozen=True, slots=True)
class StartBattleHookRegistry:
    bindings: tuple[StartBattleHookBinding, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "bindings", _validate_hook_bindings(self.bindings))

    @classmethod
    def empty(cls) -> Self:
        return cls(bindings=())

    @classmethod
    def from_bindings(cls, bindings: tuple[StartBattleHookBinding, ...]) -> Self:
        return cls(bindings=bindings)

    def all_bindings(self) -> tuple[StartBattleHookBinding, ...]:
        return self.bindings

    def next_request_for(self, context: StartBattleRequestContext) -> DecisionRequest | None:
        if type(context) is not StartBattleRequestContext:
            raise GameLifecycleError("Start-battle request hooks require a context.")
        template_context = replace(
            context, authoritative_request_id="start-battle-request-template"
        )
        legacy = self._legacy_request_for(template_context)
        if legacy is not None and legacy[0] == 0:
            if self._candidates_for(context):
                raise GameLifecycleError(
                    "Start-battle hooks produced multiple simultaneous requests "
                    "at the same priority."
                )
        else:
            outcome = self._sequenced_request_for(context)
            if outcome is not None:
                return outcome
        if legacy is None:
            return None
        return replace(legacy[1], request_id=context.issue_request_id())

    def _legacy_request_for(
        self, context: StartBattleRequestContext
    ) -> tuple[int, DecisionRequest] | None:
        requests: list[tuple[int, DecisionRequest]] = []
        for binding in self.bindings:
            if binding.request_handler is None:
                continue
            request = binding.request_handler(context)
            if request is None:
                continue
            if type(request) is not DecisionRequest:
                raise GameLifecycleError(
                    "Start-battle request handlers must return DecisionRequest or None."
                )
            requests.append((binding.request_priority, request))
        if not requests:
            return None
        selected_priority = min(priority for priority, _request in requests)
        selected_requests = [entry for entry in requests if entry[0] == selected_priority]
        if len(selected_requests) > 1:
            raise GameLifecycleError(
                "Start-battle hooks produced multiple simultaneous requests at the same priority."
            )
        return selected_requests[0]

    def _candidates_for(
        self, context: StartBattleRequestContext
    ) -> tuple[TimingRuleCandidate, ...]:
        return tuple(
            candidate
            for binding in self.bindings
            if binding.candidate_handler is not None
            for candidate in binding.candidate_handler(context)
        )

    def _sequenced_request_for(self, context: StartBattleRequestContext) -> DecisionRequest | None:
        if not any(binding.candidate_handler is not None for binding in self.bindings):
            return None
        timing_context = _start_battle_timing_context(context.state)
        candidates = self._candidates_for(context)
        batches = timing_batches_for_context(context.decisions, timing_context)
        if len(candidates) == 1 and not batches:
            template = candidates[0].request_template
            if template is None:
                raise GameLifecycleError("Start-battle candidate has no finite request.")
            return replace(template, request_id=context.issue_request_id())
        if batches:
            batch = batches[-1]
            if (
                batch.selected_participant_id is None
                and not batch.completed_participant_ids
                and {row.participant_id: row.to_payload() for row in batch.participants}
                != {
                    row.participant.participant_id: row.participant.to_payload()
                    for row in candidates
                }
            ):
                raise GameLifecycleError("Start-battle timing population drifted.")
        outcome = resolve_timing_rule_candidates(
            decisions=context.decisions,
            context=timing_context,
            discover=lambda: candidates,
            next_request_id=context.issue_request_id,
        )
        if outcome is not None and type(outcome) is not DecisionRequest:
            raise GameLifecycleError("Start-battle sequencing requires a finite request.")
        return outcome

    def validate_pending_request(
        self,
        *,
        context: StartBattleRequestContext,
        request: DecisionRequest,
    ) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(context) is not StartBattleRequestContext or type(request) is not DecisionRequest:
            raise GameLifecycleError(
                "Start-battle pending request validation requires typed inputs."
            )
        authoritative_request = self.next_request_for(
            StartBattleRequestContext(
                state=GameState.from_payload(context.state.to_payload()),
                decisions=DecisionController.from_payload(context.decisions.to_payload()),
                config=context.config,
                authoritative_request_id=request.request_id,
            )
        )
        if authoritative_request is None:
            raise GameLifecycleError("Start-battle pending request has no authoritative source.")
        if request != authoritative_request:
            raise GameLifecycleError("Start-battle pending request drifted.")

    def apply_result(self, context: StartBattleResultContext) -> bool:
        if type(context) is not StartBattleResultContext:
            raise GameLifecycleError("Start-battle result hooks require a context.")
        handled_ids: list[str] = []
        for binding in self.bindings:
            if binding.result_handler is None:
                continue
            handled = binding.result_handler(context)
            if type(handled) is not bool:
                raise GameLifecycleError("Start-battle result handlers must return bool.")
            if handled:
                handled_ids.append(binding.hook_id)
        if len(handled_ids) > 1:
            raise GameLifecycleError("Start-battle result was handled by multiple hooks.")
        return bool(handled_ids)


def invalid_pending_start_battle_request_status(
    *,
    registry: StartBattleHookRegistry,
    context: StartBattleRequestContext,
    request: DecisionRequest,
    invalid_reason: str,
    message: str,
) -> LifecycleStatus | None:
    try:
        registry.validate_pending_request(context=context, request=request)
    except GameLifecycleError as exc:
        return LifecycleStatus.invalid(
            stage=context.state.stage,
            message=message,
            payload={
                "invalid_reason": invalid_reason,
                "field": "authoritative_request",
                "detail": str(exc),
            },
        )
    return None


def _validate_hook_bindings(value: object) -> tuple[StartBattleHookBinding, ...]:
    return validate_hook_bindings(
        value,
        lifecycle_event=LifecycleHookEvent.START_BATTLE,
        binding_type=StartBattleHookBinding,
        registry_name="StartBattleHookRegistry",
        invalid_binding_message=(
            "StartBattleHookRegistry bindings must contain StartBattleHookBinding."
        ),
    )


def _start_battle_timing_context(state: GameState) -> SequencingConflictContext:
    identifier = f"start-battle:{state.game_id}"
    first_player = state.turn_order[0]
    return SequencingConflictContext(
        conflict_id=identifier,
        game_id=state.game_id,
        player_ids=state.player_ids,
        active_player_id=first_player,
        timing_window=TimingWindow(
            window_id=identifier,
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=first_player,
            descriptor=TimingWindowDescriptor(
                descriptor_id=f"{identifier}:descriptor",
                trigger_kind=TimingTriggerKind.BEFORE_BATTLE,
                source_rule_id="core-rules-lifecycle-timing",
                source_step="start_battle",
            ),
        ),
    )


def _validate_start_battle_boundary(state: GameState) -> None:
    if not is_start_battle_boundary(state):
        raise GameLifecycleError("Start-battle hooks require the final setup boundary.")


def is_start_battle_boundary(state: GameState) -> bool:
    return (
        state.stage is GameLifecycleStage.SETUP
        and state.setup_step_index is not None
        and state.setup_step_index + 1 == len(state.setup_sequence)
    )


_validate_identifier = IdentifierValidator(GameLifecycleError)
