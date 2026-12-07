"""Source-bound Command opening Leadership tests for the Plague Legion."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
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

from .plague_of_woes import historical_follow_up, live_follow_up

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock import BattleShockTestRequest

FACTION_ID = "chaos-daemons"


@dataclass(frozen=True, slots=True)
class _CommandTest:
    hook_id: str
    source_id: str
    state_kind: str
    suffix: str
    name: str
    reason: BattleShockTestReason


_MIASMA = _CommandTest(
    hook_id="chaos_daemons:melancholic_miasma",
    source_id=source.MELANCHOLIC_MIASMA_SOURCE_ID,
    state_kind="melancholic_miasma_target_selected",
    suffix="melancholic-miasma",
    name="Melancholic Miasma",
    reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
)
_WOES = _CommandTest(
    hook_id="chaos_daemons:plague_of_woes",
    source_id=source.PLAGUE_OF_WOES_SOURCE_ID,
    state_kind="plague_of_woes_target_selected",
    suffix="plague-of-woes",
    name="Plague of Woes",
    reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
)


def command_hook_bindings() -> tuple[CommandPhaseStartHookBinding, ...]:
    return tuple(
        CommandPhaseStartHookBinding(
            hook_id=program.hook_id,
            source_id=program.source_id,
            request_handler=partial(_request, program),
            candidate_handler=partial(_candidates, program),
            result_handler=partial(_apply, program),
            nested_result_handler=partial(_claim_nested, program),
            nested_pending_authority_validator=partial(_claim_nested, program),
            completed_battle_shock_authority_validator=partial(_validate_completed_test, program),
        )
        for program in (_MIASMA, _WOES)
    )


def _common_payload(
    program: _CommandTest, *, game_id: str, battle_round: int, active_player_id: str, player_id: str
) -> dict[str, JsonValue]:
    return {
        "game_id": game_id,
        "battle_round": battle_round,
        "phase": BattlePhase.COMMAND.value,
        "active_player_id": active_player_id,
        "actor_may_be_non_active": True,
        "player_id": player_id,
        "faction_id": FACTION_ID,
        "source_rule_id": program.source_id,
        "hook_id": program.hook_id,
    }


def _selection_request(
    program: _CommandTest,
    *,
    common: dict[str, JsonValue],
    player_id: str,
    targets: tuple[str, ...],
    request_id: str,
) -> DecisionRequest:
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=validate_json_value(common),
        options=tuple(
            DecisionOption(
                option_id=f"{program.hook_id}:{target}",
                label=f"Select {target} for {program.name}",
                payload=validate_json_value({**common, "selected_unit_instance_id": target}),
            )
            for target in sorted(targets)
        ),
    )


def _templates(
    program: _CommandTest, context: CommandPhaseStartRequestContext
) -> tuple[DecisionRequest, ...]:
    from ...army_rule import unit_within_shadow_of_chaos

    state = context.state
    targets = placed_alive_rules_unit_views(state=state)
    requests: list[DecisionRequest] = []
    for army in state.army_definitions:
        player_id = army.player_id
        if source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids:
            continue
        common = _common_payload(
            program,
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=context.active_player_id,
            player_id=player_id,
        )
        if any(entry.state_id == _state_id(program, common) for entry in state.faction_rule_states):
            continue
        if program is _WOES:
            follow_up = live_follow_up(
                state=state, events=context.decisions.event_log.records, player_id=player_id
            )
            if follow_up is None:
                continue
            common.update(follow_up.payload())
            eligible = follow_up.targets
        else:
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
                    program,
                    common=common,
                    player_id=player_id,
                    targets=eligible,
                    request_id="timing-request-template",
                )
            )
    return tuple(requests)


def _state_id(program: _CommandTest, payload: dict[str, JsonValue]) -> str:
    return (
        f"{program.hook_id}:{payload['player_id']}:round-{payload['battle_round']}:"
        f"active-{payload['active_player_id']}"
    )


def _request(
    program: _CommandTest, context: CommandPhaseStartRequestContext
) -> DecisionRequest | None:
    requests = _templates(program, context)
    if not requests:
        return None
    return replace(requests[0], request_id=context.issue_request_id())


def _candidates(
    program: _CommandTest, context: CommandPhaseStartEffectContext
) -> tuple[TimingRuleCandidate, ...]:
    return tuple(
        timing_candidate_for_request(
            template=request,
            participant_id=f"{program.hook_id}:{request.actor_id}",
            source_rule_id=program.source_id,
            requirement=SequencingRequirement.MANDATORY,
            next_request_id=context.state.next_decision_request_id,
        )
        for request in _templates(program, command_request_context(context))
    )


def _state_record(
    program: _CommandTest,
    *,
    selected_payload: dict[str, JsonValue],
    player_id: str,
    request_id: str,
    result_id: str,
    shocked: tuple[str, ...],
) -> FactionRuleState:
    return FactionRuleState(
        state_id=_state_id(program, selected_payload),
        player_id=player_id,
        faction_id=FACTION_ID,
        source_rule_id=program.source_id,
        state_kind=program.state_kind,
        setup_step=SetupStep.DECLARE_BATTLE_FORMATIONS,
        request_id=request_id,
        result_id=result_id,
        payload=validate_json_value(
            {**selected_payload, "phase_start_battle_shocked_unit_ids": list(shocked)}
        ),
    )


def _test_id(program: _CommandTest, decision_request_id: str) -> str:
    return f"{decision_request_id}:{program.suffix}"


def _apply(program: _CommandTest, context: CommandPhaseStartResultContext) -> bool:
    request = context.request
    if (
        request.decision_type != SELECT_FACTION_RULE_COMMAND_PHASE_START_OPTION_DECISION_TYPE
        or not isinstance(request.payload, dict)
        or request.payload.get("hook_id") != program.hook_id
    ):
        return False
    templates = _templates(
        program,
        CommandPhaseStartRequestContext(
            state=context.state,
            decisions=context.decisions,
            active_player_id=context.active_player_id,
        ),
    )
    if not any(
        replace(template, request_id=request.request_id) == request for template in templates
    ):
        raise GameLifecycleError(f"{program.name} Command target authority drifted.")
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
        raise GameLifecycleError(f"{program.name} selection authority drifted.")
    shocked = tuple(sorted(context.state.battle_shocked_unit_ids))
    state_record = _state_record(
        program,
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
        request_id=_test_id(program, request.request_id),
        target_unit_instance_id=unit_id,
        reason=program.reason,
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
    program: _CommandTest,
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
        test = validate_json_value(authority.test_request.to_payload())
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
        test = validate_json_value(outcome.result.request.to_payload())
    if (
        not isinstance(base, dict)
        or base.get("source_kind") != COMMAND_PHASE_START_BATTLE_SHOCK_SOURCE_KIND
    ):
        return False
    if not isinstance(test, dict):
        raise GameLifecycleError("Command-phase Battle-shock test authority drifted.")
    source_state = base.get("source_faction_rule_state")
    if (
        not isinstance(source_state, dict)
        or source_state.get("source_rule_id") != program.source_id
    ):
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
        or selected.get("hook_id") != program.hook_id
        or not isinstance(source_request_id := source_state.get("request_id"), str)
        or test.get("request_id") != _test_id(program, source_request_id)
        or test.get("reason") != program.reason.value
        or test.get("unit_instance_id") != unit_id
        or rules_unit_view_by_id(state=context.state, unit_instance_id=unit_id).owner_player_id
        != test.get("player_id")
    ):
        raise GameLifecycleError(f"{program.name} nested Battle-shock authority drifted.")
    return True


def _validate_completed_test(
    program: _CommandTest,
    context: CommandPhaseStartCompletedBattleShockAuthorityContext,
) -> None:
    from ...army_rule import historical_unit_within_shadow_of_chaos

    historical = context.historical
    test: BattleShockTestRequest = context.request
    state = context.source_state
    record = context.source_decision_record
    army = historical.army_for_player(state.player_id)
    common = _common_payload(
        program,
        game_id=historical.game_id,
        battle_round=test.battle_round,
        active_player_id=historical.active_player_id,
        player_id=state.player_id,
    )
    if program is _WOES:
        follow_up = historical_follow_up(context=historical, player_id=state.player_id)
        if follow_up is None:
            raise GameLifecycleError("Plague of Woes lacks its prior Miasma outcome.")
        common.update(follow_up.payload())
        targets = follow_up.targets
    else:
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
        or test.reason is not program.reason
        or test.request_id != _test_id(program, record.request.request_id)
    ):
        raise GameLifecycleError(f"Completed {program.name} test drifted from its eligible target.")
    expected = _selection_request(
        program,
        common=common,
        player_id=state.player_id,
        targets=targets,
        request_id=record.request.request_id,
    )
    selected = {**common, "selected_unit_instance_id": test.unit_instance_id}
    if (
        record.request != expected
        or record.result.selected_option_id != f"{program.hook_id}:{test.unit_instance_id}"
        or record.result.payload != selected
        or state
        != _state_record(
            program,
            selected_payload=selected,
            player_id=state.player_id,
            request_id=record.request.request_id,
            result_id=record.result.result_id,
            shocked=historical.phase_start_battle_shocked_unit_ids,
        )
    ):
        raise GameLifecycleError(f"Completed {program.name} selection authority drifted.")
