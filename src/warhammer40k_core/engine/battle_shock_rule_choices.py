"""Dispatch finite, source-owned choices around native Battle-shock tests."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_dispatch import DecisionDispatchHandler
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus, LifecycleStatusKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookRegistry
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.lifecycle import GameLifecycle


SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE = "select_battle_shock_rule_option"
CHOICE_HOOK_ID_FIELD = "battle_shock_rule_choice_hook_id"


@dataclass(frozen=True, slots=True)
class BattleShockRuleChoiceContext:
    state: GameState
    decisions: DecisionController
    request: DecisionRequest


@dataclass(frozen=True, slots=True)
class BattleShockRuleChoice:
    validate_request: Callable[[BattleShockRuleChoiceContext], None]
    apply_result: Callable[[BattleShockRuleChoiceContext, DecisionResult], LifecycleStatus | None]


def binding_for_choice(
    *, registry: BattleShockHookRegistry, request: DecisionRequest
) -> BattleShockRuleChoice:
    payload = request.payload
    if (
        request.decision_type != SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        or not isinstance(payload, dict)
        or not isinstance(hook_id := payload.get(CHOICE_HOOK_ID_FIELD), str)
        or not isinstance(source_id := payload.get("source_rule_id"), str)
    ):
        raise GameLifecycleError("Battle-shock rule choice lacks source identity.")
    rows = tuple(
        binding.rule_choice
        for binding in registry.bindings
        if binding.rule_choice is not None
        and binding.hook_id == hook_id
        and binding.source_id == source_id
    )
    if len(rows) != 1:
        raise GameLifecycleError("Battle-shock rule choice has no unique loaded provider.")
    return rows[0]


def validate_choice_request(
    *, registry: BattleShockHookRegistry, context: BattleShockRuleChoiceContext
) -> None:
    binding_for_choice(registry=registry, request=context.request).validate_request(context)


def request_phase_rule_choice(
    *,
    state: GameState,
    decisions: DecisionController,
    registry: BattleShockHookRegistry,
) -> LifecycleStatus | None:
    for binding in registry.bindings:
        requester = binding.phase_rule_choice_requester
        if requester is None:
            continue
        template = requester(state, decisions)
        if template is None:
            continue
        request = replace(template, request_id=state.next_decision_request_id())
        decisions.request_decision(request)
        return LifecycleStatus.waiting_for_decision(stage=state.stage, decision_request=request)
    return None


def decision_dispatch_handlers(host: GameLifecycle) -> tuple[DecisionDispatchHandler, ...]:
    return (
        DecisionDispatchHandler(
            decision_type=SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
            pre_validator=partial(_validate, host),
            applier=partial(_apply, host),
        ),
    )


def _validate(host: GameLifecycle, request: DecisionRequest, result: DecisionResult) -> None:
    result.validate_for_request(request)
    bundle = host._require_runtime_content_bundle()
    validate_choice_request(
        registry=bundle.battle_shock_hook_registry,
        context=BattleShockRuleChoiceContext(
            host._require_state(), host.decision_controller, request
        ),
    )


def _apply(host: GameLifecycle, record: DecisionRecord, result: DecisionResult) -> LifecycleStatus:
    bundle = host._require_runtime_content_bundle()
    state, decisions = host._require_state(), host.decision_controller
    from warhammer40k_core.engine.battle_shock_batch import active_batch, advance_batch

    request = record.request
    batch_was_open = active_batch(decisions.event_log.records) is not None
    choice = binding_for_choice(registry=bundle.battle_shock_hook_registry, request=request)
    status = choice.apply_result(BattleShockRuleChoiceContext(state, decisions, request), result)
    if status is not None and status.status_kind is not LifecycleStatusKind.ADVANCED:
        return status
    if not batch_was_open:
        test_status = advance_batch(state=state, decisions=decisions, bundle=bundle)
        if test_status is not None and test_status.status_kind is not LifecycleStatusKind.ADVANCED:
            return test_status
    return host.advance_until_decision_or_terminal()
