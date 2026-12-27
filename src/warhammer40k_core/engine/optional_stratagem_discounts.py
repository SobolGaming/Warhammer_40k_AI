"""Accepted optional reductions for one engine-issued Stratagem use."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
    SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
    source_result_payload_for_cost_choice,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
        StratagemCostChoiceHookRegistry,
        StratagemCostChoiceRequestContext,
        StratagemCostChoiceResultContext,
    )
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry

_USE_DISCOUNT = "use_discount"
_DECLINE_DISCOUNT = "decline_discount"


def recorded_stratagem_discount_choice(
    *,
    decisions: DecisionController | None,
    hook_id: str,
    source_request_id: str | None,
    source_result_id: str | None,
) -> bool | None:
    if decisions is None or source_request_id is None or source_result_id is None:
        return None
    for record in reversed(decisions.records):
        if (
            record.request.decision_type != SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE
            or not isinstance(payload := record.request.payload, dict)
            or payload.get("hook_id") != hook_id
            or payload.get("source_decision_request_id") != source_request_id
            or payload.get("source_decision_result_id") != source_result_id
        ):
            continue
        return record.result.selected_option_id == _USE_DISCOUNT
    return None


def optional_stratagem_discount_request(
    *,
    context: StratagemCostChoiceRequestContext,
    hook_id: str,
    source_id: str,
) -> DecisionRequest | None:
    if (
        recorded_stratagem_discount_choice(
            decisions=context.decisions,
            hook_id=hook_id,
            source_request_id=context.source_request.request_id,
            source_result_id=context.source_result.result_id,
        )
        is not None
    ):
        return None
    options = [DecisionOption(_USE_DISCOUNT, "Use Stratagem discount", {"use_ability": True})]
    may_decline = context.discount_decline_is_affordable
    if may_decline is None or may_decline():
        options.append(
            DecisionOption(_DECLINE_DISCOUNT, "Decline Stratagem discount", {"use_ability": False})
        )
    return DecisionRequest(
        request_id=context.state.next_decision_request_id(),
        decision_type=SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
        actor_id=context.eligibility_context.player_id,
        payload={
            "hook_id": hook_id,
            "source_rule_id": source_id,
            "stratagem_id": context.definition.stratagem_id,
            "target_unit_instance_id": context.target_binding.target_unit_instance_id,
            "source_decision_request_id": context.source_request.request_id,
            "source_decision_result_id": context.source_result.result_id,
            "source_decision_result": source_result_payload_for_cost_choice(context.source_result),
        },
        options=tuple(options),
    )


def validate_optional_stratagem_discount_result(
    *,
    context: StratagemCostChoiceResultContext,
    hook_id: str,
    source_id: str,
) -> bool:
    payload = context.request.payload
    if not isinstance(payload, dict) or payload.get("hook_id") != hook_id:
        return False
    if (
        payload.get("source_rule_id") != source_id
        or payload.get("stratagem_id") != context.definition.stratagem_id
        or payload.get("source_decision_request_id") != context.source_request.request_id
        or payload.get("source_decision_result_id") != context.source_result.result_id
        or payload.get("target_unit_instance_id") != context.target_binding.target_unit_instance_id
        or context.result.actor_id != context.eligibility_context.player_id
        or context.result.selected_option_id not in {_USE_DISCOUNT, _DECLINE_DISCOUNT}
    ):
        raise GameLifecycleError("Optional Stratagem discount choice source drift.")
    return True


def _settled_discount_uses(events: tuple[EventRecord, ...], hook_id: str) -> dict[str, str]:
    """A cost chain can pause for more choices before its single committed use.

    Follow the event order independently of editable use request/result keys.
    A new non-cost decision ends any chain which did not spend.
    """
    waiting: str | None = None
    settled: dict[str, str] = {}
    for event in events:
        data = event.payload
        if event.event_type == "decision_recorded" and isinstance(data, dict):
            request = data.get("request")
            if (
                not isinstance(request, dict)
                or request.get("decision_type")
                != SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE
            ):
                waiting = None
            elif (
                isinstance(offer := request.get("payload"), dict)
                and offer.get("hook_id") == hook_id
            ):
                request_id = request.get("request_id")
                if waiting is not None or not isinstance(request_id, str):
                    raise GameLifecycleError("Optional discount chain identity drift.")
                waiting = request_id
        elif waiting is not None and event.event_type == "stratagem_used":
            if (
                not isinstance(data, dict)
                or not isinstance(use_id := data.get("use_id"), str)
                or use_id in settled
            ):
                raise GameLifecycleError("Optional discount settlement identity drift.")
            settled[use_id] = waiting
            waiting = None
    return settled


def validate_discount_history(
    *,
    state: GameState,
    decisions: DecisionController,
    choices: StratagemCostChoiceHookRegistry,
    costs: StratagemCostModifierRegistry,
) -> None:
    """Bind completed optional discounts to the original choice, not current eligibility."""
    from warhammer40k_core.engine.event_log import canonical_json
    from warhammer40k_core.engine.mutation_decision_authority import (
        decision_event_payload_matches,
        validate_mutation_decision_closure,
        validate_record_event_closure,
    )
    from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
        source_selection_for_cost_choice,
    )

    for hook in choices.all_bindings():
        modifier = hook.optional_discount_modifier_id
        if modifier is None:
            continue
        source_modifiers = {
            binding.modifier_id
            for binding in costs.all_bindings()
            if binding.source_id == hook.source_id
        }
        if modifier not in source_modifiers:
            raise GameLifecycleError("Optional discount modifier binding drift.")
        records = decisions.records
        events = decisions.event_log.records
        relevant = tuple(
            row
            for row in records
            if row.request.decision_type == SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE
            and isinstance(offer := row.request.payload, dict)
            and offer.get("hook_id") == hook.hook_id
        )
        settled = _settled_discount_uses(events, hook.hook_id)
        for use in state.stratagem_use_records:
            applied = modifier in use.command_point_modifier_ids
            source_present = hook.source_id in use.command_point_modifier_source_ids
            if source_present != bool(
                source_modifiers.intersection(use.command_point_modifier_ids)
            ):
                raise GameLifecycleError("Optional discount modifier source drift.")
            matches = tuple(
                row
                for row in relevant
                if isinstance(data := row.request.payload, dict)
                and data.get("source_decision_request_id") == use.request_id
                and data.get("source_decision_result_id") == use.result_id
            )
            if not matches and not applied and use.use_id not in settled:
                continue
            if len(matches) != 1 or use.use_id not in settled:
                raise GameLifecycleError("Optional discount choice authority drift.")
            (choice,) = matches
            if choice.request.request_id != settled.pop(use.use_id):
                raise GameLifecycleError("Optional discount settlement request drift.")
            uses = tuple(
                i
                for i, event in enumerate(events)
                if event.event_type == "stratagem_used"
                and event.payload == use.to_payload()
                and canonical_json(event.payload) == canonical_json(use.to_payload())
            )
            if len(uses) != 1:
                raise GameLifecycleError("Optional discount use event drift.")
            (cutoff,) = uses
            validate_record_event_closure(
                event_records=events, mutation_index=cutoff, record=choice
            )
            opened = next(
                i
                for i, event in enumerate(events[:cutoff])
                if event.event_type == "decision_requested"
                and decision_event_payload_matches(event.payload, choice.request.to_payload())
            )
            source = validate_mutation_decision_closure(
                event_records=events,
                decision_records=records,
                mutation_index=opened,
                request_id=use.request_id,
                result_id=use.result_id,
            )
            context, catalog, target, effect = source_selection_for_cost_choice(
                source.request, source.result
            )
            payload = choice.request.payload
            selected = choice.result.selected_option_id
            if (
                not isinstance(payload, dict)
                or payload.get("source_rule_id") != hook.source_id
                or payload.get("stratagem_id") != use.stratagem_id
                or payload.get("target_unit_instance_id") != target.target_unit_instance_id
                or canonical_json(payload.get("source_decision_result"))
                != canonical_json(source.result.to_payload())
                or context.player_id != use.player_id
                or context.battle_round != use.battle_round
                or context.active_player_id != use.active_player_id
                or context.phase is not use.phase
                or catalog.definition.stratagem_id != use.stratagem_id
                or target != use.target_binding
                or effect != use.effect_selection
                or choice.request.actor_id != use.player_id
                or choice.result.actor_id != use.player_id
                or selected not in (_USE_DISCOUNT, _DECLINE_DISCOUNT)
                or (selected == _USE_DISCOUNT) != applied
            ):
                raise GameLifecycleError("Optional discount choice and applied modifier disagree.")
        if settled:
            raise GameLifecycleError("Optional discount settlement lacks its recorded use.")
