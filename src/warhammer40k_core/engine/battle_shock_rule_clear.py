"""Consume the selected friendly unit's active Battle-shock through a rule choice."""

from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    BattleShockRuleChoiceContext,
)
from warhammer40k_core.engine.battle_shock_state import clear_battle_shock_for_rules_unit
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

CLEAR_EVENT = "battle_shock_cleared_by_rule"
CLEAR_ACTION = "clear_friendly_battle_shock"


def _selected(result: DecisionResult) -> str:
    choice = result.payload
    if (
        not isinstance(choice, dict)
        or choice.get("action") != CLEAR_ACTION
        or not isinstance(target := choice.get("selected_unit_instance_id"), str)
    ):
        raise GameLifecycleError("Battle-shock removal requires an eligible target.")
    return target


def _receipt(record: DecisionRecord, target: str) -> dict[str, JsonValue]:
    req = record.request
    if (
        not isinstance(req.payload, dict)
        or not isinstance(req.payload.get(CHOICE_HOOK_ID_FIELD), str)
        or not isinstance(req.payload.get("source_rule_id"), str)
        or req.actor_id is None
    ):
        raise GameLifecycleError("Battle-shock removal requires a source-bound choice.")
    return {
        "request_id": req.request_id,
        "result_id": record.result.result_id,
        "source_rule_id": req.payload["source_rule_id"],
        "player_id": req.actor_id,
        "cleared_unit_instance_id": target,
    }


def apply_friendly_clear(context: BattleShockRuleChoiceContext, result: DecisionResult) -> None:
    record = context.decisions.records[-1]
    if record.request != context.request or record.result != result:
        raise GameLifecycleError("Battle-shock removal requires the accepted decision.")
    target = _selected(result)
    receipt = _receipt(record, target)
    view = rules_unit_view_by_id(state=context.state, unit_instance_id=target)
    if view.owner_player_id != result.actor_id or view.unit_instance_id != target:
        raise GameLifecycleError("Battle-shock removal requires a friendly rules unit.")
    clear_battle_shock_for_rules_unit(state=context.state, unit_instance_id=target)
    context.decisions.event_log.append(CLEAR_EVENT, receipt)


def replayed_clear_target(
    *,
    events: tuple[EventRecord, ...],
    decisions: tuple[DecisionRecord, ...],
    index: int,
    owners: dict[str, str],
) -> str:
    receipt = events[index].payload
    if (
        not isinstance(receipt, dict)
        or not isinstance(request := receipt.get("request_id"), str)
        or not isinstance(result := receipt.get("result_id"), str)
    ):
        raise GameLifecycleError("Battle-shock removal lacks a decision reference.")
    record = validate_mutation_decision_closure(
        event_records=events,
        decision_records=decisions,
        mutation_index=index,
        request_id=request,
        result_id=result,
    )
    target = _selected(record.result)
    if owners.get(target) != record.request.actor_id or receipt != _receipt(record, target):
        raise GameLifecycleError("Battle-shock removal disagrees with its accepted choice.")
    return target
