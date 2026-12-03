"""Resolve the Butchers of Khorne's Fight-start Blessings roll."""

from __future__ import annotations

from dataclasses import replace
from functools import partial

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec, DiceRollState
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.common import (
    payload_object,
    payload_string,
    payload_string_tuple,
)
from warhammer40k_core.engine.fight_phase_start_hooks import (
    SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE,
    FightPhaseStartHookBinding,
    FightPhaseStartRequestContext,
    FightPhaseStartResultContext,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_context
from warhammer40k_core.engine.physical_engagement import current_rules_unit_is_physically_engaged
from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

from ... import army_rule, blessings_reroll

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:rule"
SOURCE_ID = source.ADAMANTINE_AVALANCHE_SOURCE_ID
_SELECTION = "select_adamantine_avalanche_blessing"
_TEMPLATE = "adamantine-avalanche:template"
_DECISION_TYPE = SELECT_FACTION_RULE_FIGHT_PHASE_START_OPTION_DECISION_TYPE


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        fight_phase_start_hook_bindings=(
            FightPhaseStartHookBinding(
                hook_id=SOURCE_ID,
                source_id=SOURCE_ID,
                candidate_handler=candidates,
                result_handler=apply_result,
            ),
        ),
    )


def candidates(context: FightPhaseStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    decisions = context.decisions
    window_id = phase_start_context(state).timing_window.window_id
    result: list[TimingRuleCandidate] = []
    for army in army_rule.world_eaters_armies(state):
        if source.BUTCHERS_OF_KHORNE_ID not in army.detachment_selection.detachment_ids:
            continue
        player_id = army.player_id
        participant_id = f"{SOURCE_ID}:{window_id}:{player_id}"
        if any(
            event.event_type == army_rule.PHASE_BLESSING_SELECTED_EVENT
            and payload_object(event.payload).get("timing_participant_id") == participant_id
            for event in decisions.event_log.records
        ):
            continue
        targets = tuple(
            unit.unit_instance_id
            for unit in rules_unit_views_from_armies(armies=(army,))
            if source.ADAMANTINE_AVALANCHE_UNIT_KEYWORD in unit.keywords and unit.alive_models()
        )
        if not any(
            current_rules_unit_is_physically_engaged(state=state, unit_instance_id=unit_id)
            for unit_id in targets
        ):
            continue
        binding: dict[str, JsonValue] = {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "phase": BattlePhase.FIGHT.value,
            "active_player_id": state.active_player_id,
            "player_id": player_id,
            "hook_id": SOURCE_ID,
            "timing_window_id": window_id,
            "timing_participant_id": participant_id,
            "target_unit_instance_ids": list(targets),
        }
        rolls = tuple(
            payload_object(event.payload)
            for event in decisions.event_log.records
            if event.event_type == army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT
            and payload_object(event.payload).get("timing_participant_id") == participant_id
        )
        if len(rolls) > 1:
            raise GameLifecycleError("Adamantine Avalanche requires one roll per Fight window.")
        template = _request(context, binding=binding, data=rolls[0]) if rolls else None
        result.append(
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=participant_id,
                    player_id=player_id,
                    source_rule_id=SOURCE_ID,
                    requirement=SequencingRequirement.MANDATORY,
                    label="Adamantine Avalanche",
                ),
                activate=partial(_activate, context, binding=binding, template=template),
                request_template=template,
            )
        )
    return tuple(result)


def _roll_spec(*, binding: dict[str, JsonValue], bloodshed: int) -> DiceRollSpec:
    return DiceRollSpec(
        expression=DiceExpression(quantity=army_rule.BLESSINGS_DICE_COUNT + bloodshed, sides=6),
        reason=f"Adamantine Avalanche ({payload_string(binding, 'timing_window_id')})",
        roll_type=blessings_reroll.BLESSINGS_ROLL_TYPE,
        actor_id=payload_string(binding, "player_id"),
    )


def _activate(
    context: FightPhaseStartRequestContext,
    *,
    binding: dict[str, JsonValue],
    template: DecisionRequest | None,
) -> DecisionRequest:
    if template is None:
        state = context.state
        decisions = context.decisions
        bloodshed = army_rule.bloodshed_points_available(
            state, event_log=decisions.event_log, player_id=payload_string(binding, "player_id")
        )
        roll = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log).roll(
            _roll_spec(binding=binding, bloodshed=bloodshed)
        )
        data: dict[str, JsonValue] = {
            **binding,
            "source_rule_id": SOURCE_ID,
            "roll_id": roll.original_result.roll_id,
            "bloodshed_points_spent": bloodshed,
        }
        decisions.event_log.append(army_rule.ADDITIONAL_BLESSINGS_ROLLED_EVENT, data)
        template = _request(context, binding=binding, data=data)
    return replace(template, request_id=context.issue_request_id())


def _request(
    context: FightPhaseStartRequestContext,
    *,
    binding: dict[str, JsonValue],
    data: dict[str, JsonValue],
) -> DecisionRequest:
    decisions = context.decisions
    roll = latest_roll_state(decisions=decisions, roll_id=payload_string(data, "roll_id"))
    bloodshed = data.get("bloodshed_points_spent")
    if (
        any(data.get(key) != value for key, value in binding.items())
        or data.get("source_rule_id") != SOURCE_ID
        or type(bloodshed) is not int
        or bloodshed < 0
        or roll.original_result.spec != _roll_spec(binding=binding, bloodshed=bloodshed)
    ):
        raise GameLifecycleError("Adamantine Avalanche roll lost its Fight-start source.")
    return _roll_request(context, binding=binding, data=data, roll=roll, bloodshed=bloodshed)


def _roll_request(
    context: FightPhaseStartRequestContext,
    *,
    binding: dict[str, JsonValue],
    data: dict[str, JsonValue],
    roll: DiceRollState,
    bloodshed: int,
) -> DecisionRequest:
    state = context.state
    decisions = context.decisions
    player_id = payload_string(binding, "player_id")
    reroll = blessings_reroll.additional_roll_request(
        state=state,
        decisions=decisions,
        roll_state=roll,
        hook_id=SOURCE_ID,
        decision_type=_DECISION_TYPE,
        request_id=_TEMPLATE,
        binding=binding,
        order_binding=data,
    )
    if reroll is not None:
        return reroll
    options = army_rule.blessings_selection_options(
        player_id=player_id,
        battle_round=state.battle_round,
        dice_values=roll.current_values,
        bloodshed_points=bloodshed,
        excluded=army_rule.activated_blessings_this_round(
            state, event_log=decisions.event_log, player_id=player_id
        ),
        maximum_blessings=1,
    )
    request_data: dict[str, JsonValue] = {
        **data,
        "submission_kind": _SELECTION,
        "roll_state": validate_json_value(roll.to_payload()),
    }
    return DecisionRequest(
        request_id=_TEMPLATE,
        decision_type=_DECISION_TYPE,
        actor_id=player_id,
        payload=request_data,
        options=tuple(
            replace(option, payload={**payload_object(option.payload), **request_data})
            for option in options
        ),
    )


def apply_result(context: FightPhaseStartResultContext) -> bool:
    request = payload_object(context.request.payload)
    if request.get("hook_id") != SOURCE_ID:
        return False
    payload = payload_object(context.result.payload)
    kind = payload["submission_kind"]
    if kind == blessings_reroll.SUBMISSION_KIND:
        blessings_reroll.apply_component_result(
            state=context.state,
            decisions=context.decisions,
            request=context.request,
            result=context.result,
            timing_window=payload_string(request, "timing_window_id"),
        )
        return True
    if kind == blessings_reroll.ORDER_SUBMISSION_KIND:
        return True
    if kind != _SELECTION:
        raise GameLifecycleError("Adamantine Avalanche choice has an unknown kind.")
    _record_selection(context, payload=payload)
    return True


def _record_selection(
    context: FightPhaseStartResultContext, *, payload: dict[str, JsonValue]
) -> None:
    result = context.result
    selected = payload_string_tuple(payload, key="selected_blessing_ids")
    participant_id = payload_string(payload, "timing_participant_id")
    effect = (
        army_rule.record_additional_blessing(
            context.state,
            player_id=payload_string(payload, "player_id"),
            source_id=SOURCE_ID,
            effect_id=f"{participant_id}:blessing",
            roll_id=payload_string(payload, "roll_id"),
            result_id=result.result_id,
            selection=payload,
            phase_target_unit_ids=payload_string_tuple(payload, key="target_unit_instance_ids"),
        )
        if selected
        else None
    )
    context.decisions.event_log.append(
        army_rule.PHASE_BLESSING_SELECTED_EVENT,
        {
            "source_rule_id": SOURCE_ID,
            "player_id": result.actor_id,
            "battle_round": context.state.battle_round,
            "timing_participant_id": participant_id,
            "roll_id": payload["roll_id"],
            "selected_blessing_ids": list(selected),
            "result_id": result.result_id,
            "persisting_effect": None
            if effect is None
            else validate_json_value(effect.to_payload()),
        },
    )
