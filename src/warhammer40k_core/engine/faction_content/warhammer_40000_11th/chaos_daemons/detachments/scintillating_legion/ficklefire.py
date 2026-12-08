"""Ficklefire's accepted Shooting use and attack-casualty reflections."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    AttackSequenceCompletedContext,
    AttackSequenceCompletedHookBinding,
)
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    model_owner_player_id,
)
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.fight_historical_eligibility import historical_rules_units_are_engaged
from warhammer40k_core.engine.model_destruction_cause_authority import (
    consumed_model_destruction_cause_authority_for_event,
)
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.mortal_wound_destruction_routing import (
    continue_rule_mortal_wound_application,
    queue_rule_mortal_wound_request,
    resolve_rule_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationContext,
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.physical_engagement import current_rules_unit_is_physically_engaged
from warhammer40k_core.engine.ranged_engagement import (
    DISREGARD_RANGED_ENGAGEMENT_KEY,
    TARGET_REQUIRES_ENGAGEMENT_KEY,
    disregarded_ranged_engagement_unit_ids,
)
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.stratagems_model import StratagemUseRecord

_SOURCE_ID = source.FICKLEFIRE_SOURCE_ID
_SOURCE_KIND = "ficklefire"
_HANDLER_ID = f"{_SOURCE_ID}:ranged-engagement"
_RESOLVED = "ficklefire_reflection_resolved"


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.SCINTILLATING_LEGION
        and row.definition.stratagem_id == source.FICKLEFIRE_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "FICKLEFIRE"
        or definition.command_point_cost != 1
        or definition.timing.phase is not BattlePhase.SHOOTING
        or definition.timing.trigger_kind is not TimingTriggerKind.START_PHASE
    ):
        raise GameLifecycleError("Ficklefire source timing or cost drifted.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            handler_id=_HANDLER_ID,
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=("TZEENTCH",),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload={
                "requires_own_turn": True,
                TARGET_REQUIRES_ENGAGEMENT_KEY: True,
                DISREGARD_RANGED_ENGAGEMENT_KEY: True,
            },
        ),
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(handler_id=_HANDLER_ID, handler=_apply, validator=_apply)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    use = context.use_record
    (unit_id,) = use.targeted_unit_instance_ids
    if (
        use.phase is not BattlePhase.SHOOTING
        or use.active_player_id != use.player_id
        or use.affected_unit_instance_ids != (unit_id,)
        or not current_rules_unit_is_physically_engaged(
            state=context.state, unit_instance_id=unit_id
        )
    ):
        return StratagemHandlerExecutionResult.invalid(
            handler_id=_HANDLER_ID,
            reason="Ficklefire requires an engaged unit in its Shooting phase.",
        )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID, replay_payload={"affected_unit_instance_id": unit_id}
    )


def completion_binding() -> AttackSequenceCompletedHookBinding:
    return AttackSequenceCompletedHookBinding(
        hook_id=f"{_SOURCE_ID}:attack-completion",
        source_id=_SOURCE_ID,
        handler=_complete_attacks,
        candidate_handler=_candidates,
    )


def continuation_binding() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=f"{_SOURCE_ID}:wounds",
        source_id=_SOURCE_ID,
        source_kind=_SOURCE_KIND,
        handler=_resume,
        completion_handler=_complete_wounds,
    )


def _candidate(
    context: AttackSequenceCompletedContext,
) -> tuple[StratagemUseRecord, str, tuple[str, ...]] | None:
    if context.source_phase is not BattlePhase.SHOOTING:
        return None
    state, decisions = context.state, context.decisions
    owner = state.active_player_id
    if owner is None or context.attack_sequence.attacker_player_id != owner:
        return None
    disregarded = disregarded_ranged_engagement_unit_ids(state, owner)
    if not disregarded:
        return None
    uses = tuple(
        use
        for use in state.stratagem_use_records
        if use.source_id == _SOURCE_ID
        and use.handler_id == _HANDLER_ID
        and use.phase is BattlePhase.SHOOTING
        and use.battle_round == state.battle_round
        and use.player_id == use.active_player_id == owner
        and use.effects_resolved
    )
    if not uses:
        return None
    (use,) = uses
    (unit_id,) = use.affected_unit_instance_ids
    if unit_id not in disregarded or not any(
        unit.unit_instance_id == unit_id for unit in placed_alive_rules_unit_views(state=state)
    ):
        return None
    events = decisions.event_log.records
    if any(
        event.event_type == _RESOLVED
        and isinstance(event.payload, dict)
        and event.payload.get("stratagem_use_id") == use.use_id
        and event.payload.get("attack_completed_event_id")
        == context.attack_sequence_completed_event_id
        for event in events
    ):
        return None
    event_indexes = {event.event_id: index for index, event in enumerate(events)}
    use_payload = validate_json_value(use.to_payload())
    used_at = tuple(
        index
        for index, event in enumerate(events)
        if event.event_type == "stratagem_used" and event.payload == use_payload
    )
    if len(used_at) != 1:
        raise GameLifecycleError("Ficklefire lacks its accepted use event.")
    (use_index,) = used_at
    completion_index = event_indexes[context.attack_sequence_completed_event_id]
    eligible: list[str] = []
    for casualty in events[use_index + 1 : completion_index]:
        row = casualty.payload
        if (
            casualty.event_type != "model_destroyed"
            or not isinstance(row, dict)
            or row.get("sequence_id") != context.attack_sequence.sequence_id
            or row.get("phase") != BattlePhase.SHOOTING.value
            or row.get("active_player_id") != owner
            or row.get("battle_round") != state.battle_round
            or not isinstance(enemy_id := row.get("rules_unit_instance_id"), str)
            or not isinstance(model_id := row.get("model_instance_id"), str)
            or model_owner_player_id(state=state, model_instance_id=model_id) == owner
        ):
            continue
        cause = consumed_model_destruction_cause_authority_for_event(state=state, event=casualty)
        damage_event_id = row.get("damage_event_id")
        boundary_id = (
            damage_event_id
            if isinstance(damage_event_id, str)
            else cause.logical_death_event.event_id
        )
        boundary_index = event_indexes[boundary_id]
        if (
            not use_index < boundary_index <= event_indexes[casualty.event_id]
            or cause.rules_unit_instance_id != enemy_id
        ):
            raise GameLifecycleError("Ficklefire casualty occurrence drifted.")
        if historical_rules_units_are_engaged(
            state=state,
            event_records=events,
            decision_records=decisions.records,
            event_index=boundary_index,
            first_unit_instance_id=unit_id,
            second_unit_instance_id=enemy_id,
        ):
            eligible.append(casualty.event_id)
    return (use, unit_id, tuple(eligible)) if eligible else None


def _candidates(context: AttackSequenceCompletedContext) -> tuple[TimingRuleCandidate, ...]:
    observed = _candidate(context)
    if observed is None:
        return ()
    use, _, casualty_ids = observed
    return (
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=f"{use.use_id}:ficklefire:{context.attack_sequence_completed_event_id}",
                player_id=use.player_id,
                source_rule_id=_SOURCE_ID,
                requirement=SequencingRequirement.MANDATORY,
                payload=validate_json_value({"casualty_event_ids": list(casualty_ids)}),
            ),
            activate=partial(_reflect, context, *observed),
        ),
    )


def _complete_attacks(context: AttackSequenceCompletedContext) -> LifecycleStatus | None:
    observed = _candidate(context)
    return None if observed is None else _reflect(context, *observed)


def _reflect(
    context: AttackSequenceCompletedContext,
    use: StratagemUseRecord,
    unit_id: str,
    casualty_ids: tuple[str, ...],
) -> LifecycleStatus | None:
    state, decisions = context.state, context.decisions
    application_id = f"{use.use_id}:{_SOURCE_KIND}:{context.attack_sequence_completed_event_id}"
    rolled = context.dice_manager.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=len(casualty_ids), sides=6),
            reason=f"Ficklefire for {application_id}",
            roll_type="stratagem.ficklefire",
            actor_id=use.player_id,
        )
    )
    wounds = sum(value >= 5 for value in rolled.current_values)
    evidence: dict[str, JsonValue] = {
        "source_kind": _SOURCE_KIND,
        "stratagem_use_id": use.use_id,
        "attack_completed_event_id": context.attack_sequence_completed_event_id,
        "attacking_unit_instance_id": context.attack_sequence.attacking_unit_instance_id,
        "affected_unit_instance_id": unit_id,
        "casualty_event_ids": validate_json_value(list(casualty_ids)),
        "roll": validate_json_value(rolled.to_payload()),
        "mortal_wounds": wounds,
    }
    if wounds == 0:
        decisions.event_log.append(_RESOLVED, {**evidence, "application": None})
        return None
    progress = MortalWoundApplicationProgress.start(
        application_id=application_id,
        source_rule_id=_SOURCE_ID,
        source_context=evidence,
        target_unit_instance_id=unit_id,
        defender_player_id=use.player_id,
        mortal_wounds=wounds,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=use.player_id,
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.SHOOTING,
            source_step=_SOURCE_KIND,
        ),
    )
    routed = continue_rule_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=state.next_decision_request_id(),
        progress=progress,
        dice_manager=context.dice_manager,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Ficklefire has no finalized mortal wound application.")
    return _complete_wounds(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _resume(context: MortalWoundFeelNoPainContinuationContext) -> LifecycleStatus | None:
    state, decisions = context.state, context.decisions
    routed = resolve_rule_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=context.request,
        result=context.result,
        next_request_id=state.next_decision_request_id(),
        dice_manager=context.dice_manager,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Ficklefire mortal wounds did not finish routing.")
    return _complete_wounds(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )


def _complete_wounds(context: MortalWoundApplicationCompletionContext) -> LifecycleStatus | None:
    source_context = context.progress.source_context
    if not isinstance(source_context, dict) or source_context.get("source_kind") != _SOURCE_KIND:
        raise GameLifecycleError("Ficklefire wound application source drifted.")
    context.decisions.event_log.append(
        _RESOLVED,
        {**source_context, "application": validate_json_value(context.application.to_payload())},
    )
    return None
