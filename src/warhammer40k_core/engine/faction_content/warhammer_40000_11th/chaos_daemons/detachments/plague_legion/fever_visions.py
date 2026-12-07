"""Fever Visions' attack modifier and mandatory test of a unit actually hit."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    AttackSequenceCompletedContext,
    AttackSequenceCompletedHookBinding,
    successful_hit_target_unit_ids_from_events,
)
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
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_identities_share_lineage,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
)
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.stratagem_use_history_authority import validate_stratagem_use_history
from warhammer40k_core.engine.stratagems_model import (
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_state import AttackSequence
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord

_SOURCE_ID = source.FEVER_VISIONS_SOURCE_ID
_HANDLER_ID = f"{_SOURCE_ID}:fever"
_HOOK_ID = f"{_SOURCE_ID}:hit-target-test"


def records() -> tuple[StratagemCatalogRecord, ...]:
    matches = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.PLAGUE_LEGION
        and row.definition.stratagem_id == source.FEVER_VISIONS_STRATAGEM_ID
    )
    if (
        len(matches) != 2
        or {row.definition.timing.phase for row in matches}
        != {BattlePhase.SHOOTING, BattlePhase.FIGHT}
        or any(
            row.definition.name != "FEVER VISIONS" or row.definition.command_point_cost != 1
            for row in matches
        )
    ):
        raise GameLifecycleError("Fever Visions source timing or cost drifted.")
    return tuple(_bind(row) for row in matches)


def _bind(row: StratagemCatalogRecord) -> StratagemCatalogRecord:
    definition = row.definition
    shooting = definition.timing.phase is BattlePhase.SHOOTING
    return replace(
        row,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            handler_id=_HANDLER_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=(
                    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID
                    if shooting
                    else NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID
                ),
                required_keywords=("NURGLE",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload={"requires_own_turn": shooting},
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    (target,) = context.use_record.targeted_unit_instance_ids
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID, replay_payload={"fever_affected_unit_id": target}
    )


def modifier_binding() -> HitRollModifierBinding:
    return HitRollModifierBinding(
        modifier_id=f"{_SOURCE_ID}:hit", source_id=_SOURCE_ID, handler=_hit_modifier
    )


def _use(
    state: GameState, *, player_id: str, unit_id: str, phase: BattlePhase
) -> StratagemUseRecord | None:
    if phase is not state.current_battle_phase:
        return None
    matches = tuple(
        use
        for use in state.stratagem_use_records
        if use.source_id == _SOURCE_ID
        and use.handler_id == _HANDLER_ID
        and use.player_id == player_id
        and use.active_player_id == state.active_player_id
        and use.battle_round == state.battle_round
        and use.phase is phase
        and use.effects_resolved
        and any(
            rules_unit_identities_share_lineage(
                state=state, first_unit_instance_id=target_id, second_unit_instance_id=unit_id
            )
            for target_id in use.affected_unit_instance_ids
        )
    )
    if not matches:
        return None
    (use,) = matches
    return use


def _hit_modifier(context: HitRollModifierContext) -> int:
    unit = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    return int(
        _use(
            context.state,
            player_id=unit.owner_player_id,
            unit_id=unit.unit_instance_id,
            phase=context.source_phase,
        )
        is not None
    )


def attack_binding() -> AttackSequenceCompletedHookBinding:
    return AttackSequenceCompletedHookBinding(
        hook_id=f"{_SOURCE_ID}:attack-completed",
        source_id=_SOURCE_ID,
        handler=_offer,
        candidate_handler=_candidates,
    )


def battle_shock_binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK_ID,
        source_id=_SOURCE_ID,
        rule_choice=BattleShockRuleChoice(_validate_choice, _select),
        batch_source_validator=_validate_batch,
    )


def _occurrence(use_id: str, sequence_id: str) -> str:
    return f"{use_id}:fever-hits:{sequence_id}"


def _completion_index(
    events: tuple[EventRecord, ...], sequence: AttackSequence, event_id: str
) -> int:
    indexes = tuple(
        index
        for index, event in enumerate(events)
        if event.event_id == event_id
        and event.event_type == "attack_sequence_completed"
        and event.payload
        == {
            "sequence_id": sequence.sequence_id,
            "attacker_player_id": sequence.attacker_player_id,
            "attacking_unit_instance_id": sequence.attacking_unit_instance_id,
        }
    )
    if len(indexes) != 1:
        raise GameLifecycleError("Fever Visions lacks its completed attacking unit.")
    return indexes[0]


def _request_for(
    *,
    state: GameState,
    events: tuple[EventRecord, ...],
    sequence: AttackSequence,
    completion_event_id: str,
    request_id: str,
) -> DecisionRequest | None:
    use = _use(
        state,
        player_id=sequence.attacker_player_id,
        unit_id=sequence.attacking_unit_instance_id,
        phase=sequence.source_phase,
    )
    if use is None:
        return None
    completion_index = _completion_index(events, sequence, completion_event_id)
    hits = successful_hit_target_unit_ids_from_events(
        events=events[:completion_index], sequence=sequence
    )
    eligible = tuple(
        unit.unit_instance_id
        for unit in placed_alive_rules_unit_views(state=state)
        if unit.owner_player_id != use.player_id and unit.unit_instance_id in hits
    )
    if not eligible:
        return None
    common: dict[str, JsonValue] = {
        CHOICE_HOOK_ID_FIELD: _HOOK_ID,
        "source_rule_id": _SOURCE_ID,
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": sequence.source_phase.value,
        "active_player_id": use.active_player_id,
        "player_id": use.player_id,
        "actor_may_be_non_active": True,
        "sequence_id": sequence.sequence_id,
        "attack_completed_event_id": completion_event_id,
        "stratagem_use_id": use.use_id,
        "occurrence_id": _occurrence(use.use_id, sequence.sequence_id),
    }
    return DecisionRequest(
        request_id=request_id,
        decision_type=SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
        actor_id=use.player_id,
        payload=common,
        options=tuple(
            DecisionOption(
                option_id=f"{_HOOK_ID}:{target}",
                label=f"Select {target} for Fever Visions",
                payload=validate_json_value({**common, "target_unit_instance_id": target}),
            )
            for target in sorted(eligible)
        ),
    )


def _candidate_request(context: AttackSequenceCompletedContext) -> DecisionRequest | None:
    events = context.decisions.event_log.records
    request = _request_for(
        state=context.state,
        events=events,
        sequence=context.attack_sequence,
        completion_event_id=context.attack_sequence_completed_event_id,
        request_id="fever-visions-template",
    )
    if request is None or any(
        record.request.payload == request.payload for record in context.decisions.records
    ):
        return None
    return request


def _candidates(context: AttackSequenceCompletedContext) -> tuple[TimingRuleCandidate, ...]:
    request = _candidate_request(context)
    if request is None or request.actor_id is None:
        return ()
    return (
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=f"{_HOOK_ID}:{context.attack_sequence_completed_event_id}",
                source_rule_id=_SOURCE_ID,
                player_id=request.actor_id,
                requirement=SequencingRequirement.MANDATORY,
                payload=request.payload,
            ),
            activate=lambda: _queue(context, request),
        ),
    )


def _offer(context: AttackSequenceCompletedContext) -> LifecycleStatus | None:
    request = _candidate_request(context)
    return None if request is None else _queue(context, request)


def _queue(context: AttackSequenceCompletedContext, template: DecisionRequest) -> LifecycleStatus:
    request = replace(template, request_id=context.state.next_decision_request_id())
    context.decisions.request_decision(request)
    return LifecycleStatus.waiting_for_decision(stage=context.state.stage, decision_request=request)


def _ids(payload: JsonValue) -> tuple[str, str, str, str]:
    if (
        not isinstance(payload, dict)
        or not isinstance(sequence_id := payload.get("sequence_id"), str)
        or not isinstance(event_id := payload.get("attack_completed_event_id"), str)
        or not isinstance(use_id := payload.get("stratagem_use_id"), str)
        or not isinstance(occurrence := payload.get("occurrence_id"), str)
        or occurrence != _occurrence(use_id, sequence_id)
    ):
        raise GameLifecycleError("Fever Visions choice lacks its exact attacking unit.")
    return sequence_id, event_id, use_id, occurrence


def _validate_choice(context: BattleShockRuleChoiceContext) -> None:
    sequence_id, event_id, _, _ = _ids(context.request.payload)
    events = context.decisions.event_log.records
    sequence = completed_attack_sequence(event_records=events, sequence_id=sequence_id)
    expected = _request_for(
        state=context.state,
        events=events,
        sequence=sequence,
        completion_event_id=event_id,
        request_id=context.request.request_id,
    )
    if expected != context.request:
        raise GameLifecycleError("Fever Visions target options drifted.")


def _select(
    context: BattleShockRuleChoiceContext, result: DecisionResult
) -> LifecycleStatus | None:
    _, _, _, occurrence = _ids(context.request.payload)
    selected = result.payload
    state = context.state
    if (
        result.actor_id is None
        or state.active_player_id is None
        or state.current_battle_phase is None
        or not isinstance(selected, dict)
        or not isinstance(target := selected.get("target_unit_instance_id"), str)
    ):
        raise GameLifecycleError("Fever Visions selection is invalid.")
    observe_batch(
        context.decisions,
        BattleShockBatch(
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=state.active_player_id,
            player_id=result.actor_id,
            phase=state.current_battle_phase,
            hook_id=_HOOK_ID,
            source_id=_SOURCE_ID,
            occurrence_id=occurrence,
            reason=BattleShockTestReason.FORCED_BY_STRATAGEM,
            target_unit_ids=(target,),
            phase_start_shocked_ids=tuple(sorted(state.battle_shocked_unit_ids)),
        ),
    )
    return None


def _validate_batch(context: BattleShockBatchSourceContext) -> None:
    batch, events, state = context.batch, context.event_records, context.state
    decisions = tuple(
        record
        for record in context.decision_records
        if record.request.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        and isinstance(record.request.payload, dict)
        and record.request.payload.get(CHOICE_HOOK_ID_FIELD) == _HOOK_ID
        and record.request.payload.get("occurrence_id") == batch.occurrence_id
    )
    if len(decisions) != 1:
        raise GameLifecycleError("Fever Visions test lacks its unique hit-target selection.")
    (record,) = decisions
    sequence_id, event_id, use_id, occurrence = _ids(record.request.payload)
    validate_mutation_decision_closure(
        event_records=events,
        decision_records=context.decision_records,
        mutation_index=context.activation_event_index,
        request_id=record.request.request_id,
        result_id=record.result.result_id,
    )
    sequence = completed_attack_sequence(
        event_records=events[: context.activation_event_index], sequence_id=sequence_id
    )
    completion_index = _completion_index(events, sequence, event_id)
    first_hit = next(
        index
        for index, event in enumerate(events[:completion_index])
        if event.event_type == "attack_sequence_step"
        and isinstance(event.payload, dict)
        and event.payload.get("sequence_id") == sequence_id
    )
    (use,) = tuple(row for row in state.stratagem_use_records if row.use_id == use_id)
    history = validate_stratagem_use_history(
        state=state,
        event_records=events,
        decision_records=context.decision_records,
        use_record=use,
        mutation_index=first_hit,
    )
    (target,) = batch.target_unit_ids
    selection = record.result.payload
    known_hits = successful_hit_target_unit_ids_from_events(
        events=events[:completion_index], sequence=sequence
    )
    historical = context.historical
    if (
        history.catalog_record not in records()
        or use.source_id != _SOURCE_ID
        or use.handler_id != _HANDLER_ID
        or not use.effects_resolved
        or batch.occurrence_id != occurrence
        or batch.reason is not BattleShockTestReason.FORCED_BY_STRATAGEM
        or batch.below_half_strength_penalty != 0
        or record.result.actor_id != batch.player_id
        or record.request.actor_id != batch.player_id
        or batch.player_id != sequence.attacker_player_id
        or use.player_id != batch.player_id
        or use.active_player_id != batch.active_player_id
        or use.battle_round != batch.battle_round
        or use.phase is not batch.phase
        or sequence.source_phase is not batch.phase
        or not isinstance(selection, dict)
        or selection.get("target_unit_instance_id") != target
        or record.result.selected_option_id != f"{_HOOK_ID}:{target}"
        or target not in known_hits
        or not any(
            rules_unit_identities_share_lineage(
                state=state,
                first_unit_instance_id=affected,
                second_unit_instance_id=sequence.attacking_unit_instance_id,
            )
            for affected in use.affected_unit_instance_ids
        )
        or (
            historical is not None
            and (
                historical.rules_unit(target).owner_player_id == batch.player_id
                or not historical.geometry_models(target)
                or batch.phase_start_shocked_ids != historical.battle_shocked_unit_ids
            )
        )
    ):
        raise GameLifecycleError("Fever Visions Battle-shock source or hit target drifted.")
