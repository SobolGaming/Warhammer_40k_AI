"""Melancholic Miasma's mandatory Command-phase target and Leadership test."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.battle_shock import (
    BattleShockTestReason,
)
from warhammer40k_core.engine.battle_shock_hooks import BattleShockPendingOutcomeAuthorityContext
from warhammer40k_core.engine.battle_shock_modifier_continuation import (
    battle_shock_modifier_execution,
)
from warhammer40k_core.engine.battle_shock_resolution import BattleShockPassedStatePolicy
from warhammer40k_core.engine.battle_shock_resolution_authority import (
    parse_pending_battle_shock_reroll_authority,
)
from warhammer40k_core.engine.battle_shock_test_service import (
    BattleShockTestRuntime,
    resolve_battle_shock_test,
)
from warhammer40k_core.engine.command_phase_start_candidates import command_request_context
from warhammer40k_core.engine.command_phase_start_hooks import (
    COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
    SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
    CommandPhaseStartCompletedBattleShockAuthorityContext,
    CommandPhaseStartEffectContext,
    CommandPhaseStartHookBinding,
    CommandPhaseStartNestedPendingAuthorityContext,
    CommandPhaseStartNestedResultContext,
    CommandPhaseStartRequestContext,
    CommandPhaseStartResultContext,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.dice import DICE_REROLL_DECISION_TYPE
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_rule_states import FactionRuleState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, SetupStep
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock import BattleShockTestRequest

FACTION_ID = "chaos-daemons"
HOOK_ID = "chaos_daemons:melancholic_miasma"
SOURCE_ID = source.MELANCHOLIC_MIASMA_SOURCE_ID
STATE_KIND = "melancholic_miasma_target_selected"


def command_hook_binding() -> CommandPhaseStartHookBinding:
    return CommandPhaseStartHookBinding(
        hook_id=HOOK_ID,
        source_id=SOURCE_ID,
        request_handler=_request,
        candidate_handler=_candidates,
        result_handler=_apply,
        nested_result_handler=_claim_nested,
        nested_pending_authority_validator=_claim_nested,
        completed_battle_shock_authority_validator=_validate_completed_test,
    )


def _common_payload(
    *, game_id: str, battle_round: int, active_player_id: str, player_id: str
) -> dict[str, JsonValue]:
    return {
        "game_id": game_id,
        "battle_round": battle_round,
        "phase": BattlePhase.COMMAND.value,
        "active_player_id": active_player_id,
        "actor_may_be_non_active": True,
        "player_id": player_id,
        "faction_id": FACTION_ID,
        "source_rule_id": SOURCE_ID,
        "hook_id": HOOK_ID,
    }


def _selection_request(
    *, common: dict[str, JsonValue], player_id: str, targets: tuple[str, ...], request_id: str
) -> DecisionRequest:
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=validate_json_value(common),
        options=tuple(
            DecisionOption(
                option_id=f"{HOOK_ID}:{target}",
                label=f"Select {target} for Melancholic Miasma",
                payload=validate_json_value({**common, "selected_unit_instance_id": target}),
            )
            for target in sorted(targets)
        ),
    )


def _templates(context: CommandPhaseStartRequestContext) -> tuple[DecisionRequest, ...]:
    from ...army_rule import unit_within_shadow_of_chaos

    state = context.state
    targets = placed_alive_rules_unit_views(state=state)
    requests: list[DecisionRequest] = []
    for army in state.army_definitions:
        player_id = army.player_id
        if source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids:
            continue
        common = _common_payload(
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=context.active_player_id,
            player_id=player_id,
        )
        if any(entry.state_id == _state_id(common) for entry in state.faction_rule_states):
            continue
        eligible = tuple(
            unit.unit_instance_id
            for unit in targets
            if unit.owner_player_id != player_id
            and unit_within_shadow_of_chaos(
                state=state, player_id=player_id, unit_instance_id=unit.unit_instance_id
            )
        )
        if eligible:
            requests.append(
                _selection_request(
                    common=common,
                    player_id=player_id,
                    targets=eligible,
                    request_id="timing-request-template",
                )
            )
    return tuple(requests)


def _state_id(payload: dict[str, JsonValue]) -> str:
    return (
        f"{HOOK_ID}:{payload['player_id']}:round-{payload['battle_round']}:"
        f"active-{payload['active_player_id']}"
    )


def _request(context: CommandPhaseStartRequestContext) -> DecisionRequest | None:
    requests = _templates(context)
    if not requests:
        return None
    return replace(requests[0], request_id=context.issue_request_id())


def _candidates(context: CommandPhaseStartEffectContext) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        timing_candidate_for_request(
            template=request,
            participant_id=f"{HOOK_ID}:{request.actor_id}",
            source_rule_id=SOURCE_ID,
            requirement=SequencingRequirement.MANDATORY,
            next_request_id=context.state.next_decision_request_id,
        )
        for request in _templates(command_request_context(context))
    )


def _state_record(
    *,
    selected_payload: dict[str, JsonValue],
    player_id: str,
    request_id: str,
    result_id: str,
    shocked: tuple[str, ...],
) -> FactionRuleState:
    return FactionRuleState(
        state_id=_state_id(selected_payload),
        player_id=player_id,
        faction_id=FACTION_ID,
        source_rule_id=SOURCE_ID,
        state_kind=STATE_KIND,
        setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
        request_id=request_id,
        result_id=result_id,
        payload=validate_json_value(
            {**selected_payload, "phase_start_battle_shocked_unit_ids": list(shocked)}
        ),
    )


def _test_id(decision_request_id: str) -> str:
    return f"{decision_request_id}:melancholic-miasma"


def _apply(context: CommandPhaseStartResultContext) -> bool:
    request = context.request
    if (
        request.decision_type != SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE
        or not isinstance(request.payload, dict)
        or request.payload.get("hook_id") != HOOK_ID
    ):
        return False
    templates = _templates(
        CommandPhaseStartRequestContext(
            state=context.state,
            decisions=context.decisions,
            active_player_id=context.active_player_id,
        )
    )
    if not any(
        replace(template, request_id=request.request_id) == request for template in templates
    ):
        raise GameLifecycleError("Melancholic Miasma Command target authority drifted.")
    result = context.result
    option = request.option_by_id(result.selected_option_id)
    selected = option.payload
    if (
        result.actor_id is None
        or result.actor_id != request.actor_id
        or result.payload != selected
        or not isinstance(selected, dict)
        or not isinstance(unit_id := selected.get("selected_unit_instance_id"), str)
    ):
        raise GameLifecycleError("Melancholic Miasma selection authority drifted.")
    shocked = tuple(sorted(context.state.battle_shocked_unit_ids))
    state_record = _state_record(
        selected_payload=selected,
        player_id=result.actor_id,
        request_id=request.request_id,
        result_id=result.result_id,
        shocked=shocked,
    )
    context.state.record_faction_rule_state(state_record)
    resolve_battle_shock_test(
        runtime=BattleShockTestRuntime(
            ability_indexes_by_player_id=context.ability_indexes_by_player_id,
            runtime_modifier_registry=context.runtime_modifier_registry,
            battle_shock_hook_registry=context.battle_shock_hooks,
        ),
        state=context.state,
        decisions=context.decisions,
        request_id=_test_id(request.request_id),
        target_unit_instance_id=unit_id,
        reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
        active_player_id=context.active_player_id,
        phase=BattlePhase.COMMAND,
        phase_start_battle_shocked_unit_ids=shocked,
        passed_state_policy=BattleShockPassedStatePolicy.PRESERVE,
        source_kind=COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND,
        source_payload={
            "source_faction_rule_state": validate_json_value(state_record.to_payload())
        },
        resolved_event_types=("battle_shock_test_resolved",),
        pending_phase_body_status="command_phase_start_battle_shock_reroll_pending",
    )
    return True


def _claim_nested(
    context: CommandPhaseStartNestedPendingAuthorityContext | CommandPhaseStartNestedResultContext,
) -> bool:
    request = context.request
    execution = battle_shock_modifier_execution(request)
    if execution is not None:
        base = execution["base_payload"]
        test = execution["request"]
        if not isinstance(base, dict) or not isinstance(test, dict):
            raise GameLifecycleError("Command-phase Battle-shock modifier authority drifted.")
    elif request.decision_type == DICE_REROLL_DECISION_TYPE:
        authority = parse_pending_battle_shock_reroll_authority(request)
        base = authority.base_payload
        test = authority.test_request.to_payload()
    else:
        outcome = context.battle_shock_hooks.pending_outcome_authority_for(
            BattleShockPendingOutcomeAuthorityContext(
                state=context.state,
                decisions=context.decisions,
                request=request,
                historical_effect_sources=context.battle_shock_hooks.historical_effect_sources,
            )
        )
        if outcome is None:
            return False
        base = context.decisions.event_log.records[outcome.resolved_event_index].payload
        test = outcome.result.request.to_payload()
    if (
        not isinstance(base, dict)
        or base.get("source_kind") != COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND
    ):
        return False
    source_state = base.get("source_faction_rule_state")
    if not isinstance(source_state, dict) or source_state.get("source_rule_id") != SOURCE_ID:
        return False
    state = next(
        (
            entry
            for entry in context.state.faction_rule_states
            if entry.to_payload() == source_state
        ),
        None,
    )
    selected = state.payload if state is not None else None
    if (
        not isinstance(selected, dict)
        or not isinstance(unit_id := selected.get("selected_unit_instance_id"), str)
        or selected.get("active_player_id") != context.active_player_id
        or selected.get("battle_round") != context.state.battle_round
        or selected.get("hook_id") != HOOK_ID
        or not isinstance(source_request_id := source_state.get("request_id"), str)
        or test.get("request_id") != _test_id(source_request_id)
        or test.get("unit_instance_id") != unit_id
        or rules_unit_view_by_id(state=context.state, unit_instance_id=unit_id).owner_player_id
        != test.get("player_id")
    ):
        raise GameLifecycleError("Melancholic Miasma nested Battle-shock authority drifted.")
    return True


def _validate_completed_test(
    context: CommandPhaseStartCompletedBattleShockAuthorityContext,
) -> None:
    from ...army_rule import historical_unit_within_shadow_of_chaos

    historical = context.historical
    test: BattleShockTestRequest = context.request
    state = context.source_state
    record = context.source_decision_record
    army = historical.army_for_player(state.player_id)
    common = _common_payload(
        game_id=historical.game_id,
        battle_round=test.battle_round,
        active_player_id=historical.active_player_id,
        player_id=state.player_id,
    )
    targets = tuple(
        unit.unit_instance_id
        for unit in historical.all_rules_units()
        if unit.owner_player_id != state.player_id
        and historical.geometry_models(unit.unit_instance_id)
        and historical_unit_within_shadow_of_chaos(
            context=historical, daemon_army=army, target=unit
        )
        is True
    )
    if (
        source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids
        or test.unit_instance_id not in targets
        or test.player_id != historical.rules_unit(test.unit_instance_id).owner_player_id
        or test.reason is not BattleShockTestReason.FORCED_BY_ARMY_RULE
        or test.request_id != _test_id(record.request.request_id)
    ):
        raise GameLifecycleError(
            "Completed Melancholic Miasma test drifted from its eligible target."
        )
    expected = _selection_request(
        common=common,
        player_id=state.player_id,
        targets=targets,
        request_id=record.request.request_id,
    )
    selected = {**common, "selected_unit_instance_id": test.unit_instance_id}
    if (
        record.request != expected
        or record.result.selected_option_id != f"{HOOK_ID}:{test.unit_instance_id}"
        or record.result.payload != selected
        or state
        != _state_record(
            selected_payload=selected,
            player_id=state.player_id,
            request_id=record.request.request_id,
            result_id=record.result.result_id,
            shocked=historical.phase_start_battle_shocked_unit_ids,
        )
    ):
        raise GameLifecycleError("Completed Melancholic Miasma selection authority drifted.")
