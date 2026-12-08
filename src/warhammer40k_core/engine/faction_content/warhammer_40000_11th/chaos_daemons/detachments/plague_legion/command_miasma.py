"""Resolve the Plague Legion's Command abilities through native Battle-shock choices."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_batch import (
    BattleShockBatch,
    BattleShockBatchSourceContext,
    observe_batch,
)
from warhammer40k_core.engine.battle_shock_hooks import BattleShockHookBinding
from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
    BattleShockRuleChoice,
    BattleShockRuleChoiceContext,
)
from warhammer40k_core.engine.command_abilities import (
    COMMAND_ABILITIES_SOURCE_STEP,
    command_abilities_window,
    is_command_abilities_event,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEventContext,
    RuntimeContentEventHandlerBinding,
    RuntimeContentEventResult,
    RuntimeContentEventSubscription,
)
from warhammer40k_core.engine.mutation_decision_authority import validate_record_event_closure
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.sequencing import SequencingConflictContext, SequencingRequirement
from warhammer40k_core.engine.timing_request_candidates import (
    selected_timing_request_is_current,
    timing_candidate_for_request,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from .plague_of_woes import historical_follow_up, live_follow_up

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState


@dataclass(frozen=True, slots=True)
class _CommandTest:
    hook_id: str
    source_id: str
    name: str
    reason: BattleShockTestReason

    def subscription(self) -> RuntimeContentEventSubscription:
        return RuntimeContentEventSubscription(
            subscription_id=self.hook_id,
            source_rule_id=self.source_id,
            trigger_kind=TimingTriggerKind.DURING_PHASE,
            handler_id=self.hook_id,
            filters={"phase": BattlePhase.COMMAND.value},
        )


_MIASMA = _CommandTest(
    hook_id="chaos_daemons:melancholic_miasma",
    source_id=source.MELANCHOLIC_MIASMA_SOURCE_ID,
    name="Melancholic Miasma",
    reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
)
_WOES = _CommandTest(
    hook_id="chaos_daemons:plague_of_woes",
    source_id=source.PLAGUE_OF_WOES_SOURCE_ID,
    name="Plague of Woes",
    reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
)
_PROGRAMS = (_MIASMA, _WOES)
SUBSCRIPTIONS = tuple(program.subscription() for program in _PROGRAMS)


def event_handlers() -> tuple[RuntimeContentEventHandlerBinding, ...]:
    return tuple(
        RuntimeContentEventHandlerBinding(
            handler_id=program.hook_id,
            handler=partial(_unsupported_direct_dispatch, program),
            candidate_handler=partial(_candidates, program),
        )
        for program in _PROGRAMS
    )


def battle_shock_bindings() -> tuple[BattleShockHookBinding, ...]:
    return tuple(
        BattleShockHookBinding(
            hook_id=program.hook_id,
            source_id=program.source_id,
            rule_choice=BattleShockRuleChoice(
                partial(_validate_choice, program), partial(_select, program)
            ),
            batch_source_validator=partial(_validate_batch, program),
        )
        for program in _PROGRAMS
    )


def _unsupported_direct_dispatch(
    program: _CommandTest, _context: RuntimeContentEventContext
) -> RuntimeContentEventResult:
    return RuntimeContentEventResult.unsupported(
        program.subscription(), reason="command_abilities_require_sequencing"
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
        "faction_id": "chaos-daemons",
        "source_rule_id": program.source_id,
        CHOICE_HOOK_ID_FIELD: program.hook_id,
    }


def _request_for(
    program: _CommandTest,
    *,
    state: GameState,
    events: tuple[EventRecord, ...],
    player_id: str,
    active_player_id: str,
    request_id: str,
    historical: HistoricalBattleShockAuthorityContext | None = None,
) -> DecisionRequest | None:
    from ...army_rule import historical_unit_within_shadow_of_chaos, unit_within_shadow_of_chaos

    army = (
        state.army_definition_for_player(player_id)
        if historical is None
        else historical.army_for_player(player_id)
    )
    if army is None or source.PLAGUE_LEGION not in army.detachment_selection.detachment_ids:
        return None
    common = _common_payload(
        program,
        game_id=state.game_id,
        battle_round=state.battle_round if historical is None else historical.request.battle_round,
        active_player_id=active_player_id,
        player_id=player_id,
    )
    if program is _WOES:
        follow_up = (
            live_follow_up(state=state, events=events, player_id=player_id)
            if historical is None
            else historical_follow_up(context=historical, player_id=player_id)
        )
        if follow_up is None:
            return None
        common.update(follow_up.payload())
        targets = follow_up.targets
    elif historical is None:
        targets = tuple(
            unit.unit_instance_id
            for unit in placed_alive_rules_unit_views(state=state)
            if unit.owner_player_id != player_id
            and unit_within_shadow_of_chaos(
                state=state, player_id=player_id, unit_instance_id=unit.unit_instance_id
            )
        )
    else:
        targets = tuple(
            unit.unit_instance_id
            for unit in historical.all_rules_units()
            if unit.owner_player_id != player_id
            and historical.geometry_models(unit.unit_instance_id)
            and historical_unit_within_shadow_of_chaos(
                context=historical, daemon_army=army, target=unit
            )
            is True
        )
    if not targets:
        return None
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=common,
        options=tuple(
            DecisionOption(
                option_id=f"{program.hook_id}:{target}",
                label=f"Select {target} for {program.name}",
                payload={**common, "selected_unit_instance_id": target},
            )
            for target in sorted(targets)
        ),
    )


def _candidate(
    program: _CommandTest, context: BattleShockRuleChoiceContext, template: DecisionRequest
) -> TimingRuleCandidate:
    return timing_candidate_for_request(
        template=template,
        participant_id=f"{program.hook_id}:{template.actor_id}",
        source_rule_id=program.source_id,
        requirement=SequencingRequirement.MANDATORY,
        next_request_id=context.state.next_decision_request_id,
    )


def _candidates(
    program: _CommandTest, context: RuntimeContentEventContext
) -> tuple[TimingRuleCandidate, ...]:
    event = context.event
    if event.active_player_id is None or not is_command_abilities_event(event, context.state):
        return ()
    request = _request_for(
        program,
        state=context.state,
        events=context.decisions.event_log.records,
        player_id=event.player_id,
        active_player_id=event.active_player_id,
        request_id="timing-request-template",
    )
    if request is None or any(
        record.request.payload == request.payload for record in context.decisions.records
    ):
        return ()
    return (
        _candidate(
            program,
            BattleShockRuleChoiceContext(context.state, context.decisions, request),
            request,
        ),
    )


def _validate_choice(program: _CommandTest, context: BattleShockRuleChoiceContext) -> None:
    state, request = context.state, context.request
    window = command_abilities_window(state)
    active = window.active_player_id
    if active is None:
        raise GameLifecycleError("Command abilities choice lacks an active player.")
    expected = _request_for(
        program,
        state=state,
        events=context.decisions.event_log.records,
        player_id=request.actor_id or "",
        active_player_id=active,
        request_id=request.request_id,
    )
    if expected is None or not selected_timing_request_is_current(
        decisions=context.decisions,
        context=SequencingConflictContext(
            conflict_id=window.window_id,
            game_id=state.game_id,
            player_ids=state.player_ids,
            active_player_id=active,
            timing_window=window,
        ),
        request=request,
        candidates=(_candidate(program, context, expected),),
    ):
        raise GameLifecycleError(f"{program.name} choice lost its Command abilities authority.")


def _select(
    program: _CommandTest, context: BattleShockRuleChoiceContext, result: DecisionResult
) -> None:
    state, payload = context.state, result.payload
    if (
        result.actor_id is None
        or state.active_player_id is None
        or not isinstance(payload, dict)
        or not isinstance(target := payload.get("selected_unit_instance_id"), str)
    ):
        raise GameLifecycleError(f"{program.name} target selection is invalid.")
    observe_batch(
        context.decisions,
        BattleShockBatch(
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=state.active_player_id,
            player_id=result.actor_id,
            phase=BattlePhase.COMMAND,
            hook_id=program.hook_id,
            source_id=program.source_id,
            occurrence_id=context.request.request_id,
            reason=program.reason,
            target_unit_ids=(target,),
            phase_start_shocked_ids=tuple(sorted(state.battle_shocked_unit_ids)),
        ),
    )


def _validate_batch(program: _CommandTest, context: BattleShockBatchSourceContext) -> None:
    batch, state = context.batch, context.state
    records = tuple(
        record
        for record in context.decision_records
        if record.request.request_id == batch.occurrence_id
    )
    if len(records) != 1:
        raise GameLifecycleError(
            f"{program.name} Battle-shock test lacks its unique target choice."
        )
    (record,) = records
    validate_record_event_closure(
        event_records=context.event_records,
        mutation_index=context.activation_event_index,
        record=record,
    )
    history = context.event_records[: context.activation_event_index]
    request_index = next(
        index
        for index, event in enumerate(history)
        if event.event_type == "decision_requested" and event.payload == record.request.to_payload()
    )
    # The shared Command-step restore authority authenticates the underlying CP and tests.
    # Bind the source choice to the opening of their subsequent Command abilities window.
    window_id = (
        f"timing-window:{batch.game_id}:round-{batch.battle_round:02d}:"
        f"turn:{batch.active_player_id}:phase:command:abilities"
    )
    ordinary = False
    abilities = False
    for event in history[:request_index]:
        payload = event.payload
        if not isinstance(payload, dict):
            continue
        if event.event_type == "battle_shock_step_completed" and (
            payload.get("game_id"),
            payload.get("battle_round"),
            payload.get("active_player_id"),
        ) == (batch.game_id, batch.battle_round, batch.active_player_id):
            ordinary = True
        if (
            event.event_type == "timing_window_opened"
            and isinstance(window := payload.get("timing_window"), dict)
            and window.get("window_id") == window_id
            and isinstance(descriptor := window.get("descriptor"), dict)
            and descriptor.get("source_step") == COMMAND_ABILITIES_SOURCE_STEP
        ):
            abilities = ordinary
    historical = context.historical
    expected = _request_for(
        program,
        state=state,
        events=history,
        player_id=batch.player_id,
        active_player_id=batch.active_player_id,
        request_id=record.request.request_id,
        historical=historical,
    )
    shocked = (
        tuple(sorted(state.battle_shocked_unit_ids))
        if historical is None
        else historical.battle_shocked_unit_ids
    )
    (target,) = batch.target_unit_ids
    if (
        not abilities
        or batch.phase is not BattlePhase.COMMAND
        or batch.reason is not program.reason
        or batch.below_half_strength_penalty != 0
        or batch.phase_start_shocked_ids != shocked
        or expected is None
        or expected != record.request
        or record.result.actor_id != batch.player_id
        or record.result.selected_option_id != f"{program.hook_id}:{target}"
    ):
        raise GameLifecycleError(f"{program.name} test drifted from its Command abilities choice.")
