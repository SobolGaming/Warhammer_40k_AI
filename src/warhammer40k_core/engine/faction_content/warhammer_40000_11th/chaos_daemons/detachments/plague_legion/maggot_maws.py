"""Maggot Maws' Shooting choice, native test and source-bound damage."""

from __future__ import annotations

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.battle_shock import BattleShockTestReason
from warhammer40k_core.engine.battle_shock_batch import (
    BattleShockBatch,
    BattleShockBatchCompletionContext,
    BattleShockBatchSourceContext,
    batch_for_resolved_test,
    observe_batch,
)
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockHookBinding,
    BattleShockOutcomeContext,
)
from warhammer40k_core.engine.battle_shock_rule_choices import (
    CHOICE_HOOK_ID_FIELD,
    SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
    BattleShockRuleChoice,
    BattleShockRuleChoiceContext,
)
from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameState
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
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import placed_alive_rules_unit_views
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from .enhancement_targeting import historical_bearers, live_bearers, within_range

_SOURCE_ID = source.MAGGOT_MAWS_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:selection"
_SOURCE_KIND = "maggot_maws"
_RESOLVED = "maggot_maws_resolved"
_RANGE = 6.0
_DECLINE = f"{_HOOK_ID}:decline"


def battle_shock_binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK_ID,
        source_id=_SOURCE_ID,
        rule_choice=BattleShockRuleChoice(_validate_choice, _select),
        phase_rule_choice_requester=_offer,
        batch_source_validator=_validate_batch,
        batch_completion_handler=_after_test,
    )


def damage_binding() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=f"{_SOURCE_ID}:wounds",
        source_id=_SOURCE_ID,
        source_kind=_SOURCE_KIND,
        handler=_resume,
        completion_handler=_complete_damage,
    )


def suppresses_terror(context: BattleShockOutcomeContext, daemon_player_id: str) -> bool:
    if not context.result.request.request_id.startswith(f"{_SOURCE_KIND}:"):
        return False
    batch = batch_for_resolved_test(context.decisions.event_log.records, context.result)
    return (
        batch is not None and batch.source_id == _SOURCE_ID and batch.player_id == daemon_player_id
    )


def _offer(state: GameState, decisions: DecisionController) -> DecisionRequest | None:
    return _request_for(state, decisions, "maggot-maws-template")


def _request_for(
    state: GameState, decisions: DecisionController, request_id: str
) -> DecisionRequest | None:
    shooting = state.shooting_phase_state
    if state.current_battle_phase is not BattlePhase.SHOOTING or shooting is None:
        return None
    player_id = shooting.active_player_id
    bearers = live_bearers(state, player_id, source.MAGGOT_MAWS_ENHANCEMENT_ID)
    if not bearers:
        return None
    (bearer,) = bearers
    window_id = f"{len(shooting.selected_unit_ids)}:{len(shooting.skipped_unit_ids)}"
    used = any(
        isinstance(row.request.payload, dict)
        and row.request.payload.get(CHOICE_HOOK_ID_FIELD) == _HOOK_ID
        and row.request.payload.get("game_id") == state.game_id
        and row.request.payload.get("battle_round") == state.battle_round
        and row.request.payload.get("active_player_id") == player_id
        and row.request.payload.get("bearer_model_instance_id") == bearer.model_id
        and (
            row.request.payload.get("shooting_opportunity") == window_id
            or row.result.selected_option_id != _DECLINE
        )
        for row in decisions.records
    )
    if used:
        return None
    targets = tuple(
        enemy.unit_instance_id
        for enemy in placed_alive_rules_unit_views(state=state)
        if enemy.owner_player_id != player_id
        and within_range(
            bearer,
            placed_alive_geometry_models_for_rules_unit(
                state=state, unit_instance_id=enemy.unit_instance_id
            ),
            _RANGE,
        )
    )
    if not targets:
        return None
    common: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "active_player_id": player_id,
        "phase": BattlePhase.SHOOTING.value,
        "player_id": player_id,
        CHOICE_HOOK_ID_FIELD: _HOOK_ID,
        "source_rule_id": _SOURCE_ID,
        "shooting_opportunity": window_id,
        "bearer_unit_instance_id": bearer.unit_id,
        "bearer_model_instance_id": bearer.model_id,
    }
    return DecisionRequest(
        request_id=request_id,
        actor_id=player_id,
        decision_type=SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE,
        payload=common,
        options=(
            *(
                DecisionOption(
                    option_id=f"{_HOOK_ID}:{target}",
                    label=f"Select {target} for Maggot Maws",
                    payload=validate_json_value({**common, "target_unit_instance_id": target}),
                )
                for target in sorted(targets)
            ),
            DecisionOption(
                option_id=_DECLINE,
                label="Decline Maggot Maws",
                payload=common,
            ),
        ),
    )


def _validate_choice(context: BattleShockRuleChoiceContext) -> None:
    if (
        _request_for(context.state, context.decisions, context.request.request_id)
        != context.request
    ):
        raise GameLifecycleError("Maggot Maws target options drifted.")


def _select(
    context: BattleShockRuleChoiceContext, result: DecisionResult
) -> LifecycleStatus | None:
    if result.selected_option_id == _DECLINE:
        return None
    state, payload = context.state, result.payload
    if (
        result.actor_id is None
        or result.actor_id != state.active_player_id
        or state.current_battle_phase is not BattlePhase.SHOOTING
        or not isinstance(payload, dict)
        or not isinstance(target := payload.get("target_unit_instance_id"), str)
    ):
        raise GameLifecycleError("Maggot Maws selection is invalid.")
    observe_batch(
        context.decisions,
        BattleShockBatch(
            game_id=state.game_id,
            battle_round=state.battle_round,
            active_player_id=result.actor_id,
            player_id=result.actor_id,
            phase=BattlePhase.SHOOTING,
            hook_id=_HOOK_ID,
            source_id=_SOURCE_ID,
            occurrence_id=f"{_SOURCE_KIND}:{result.result_id}",
            reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
            target_unit_ids=(target,),
            phase_start_shocked_ids=tuple(sorted(state.battle_shocked_unit_ids)),
        ),
    )
    return None


def _validate_batch(context: BattleShockBatchSourceContext) -> None:
    batch, state = context.batch, context.state
    records = tuple(
        row
        for row in context.decision_records
        if f"{_SOURCE_KIND}:{row.result.result_id}" == batch.occurrence_id
        and row.request.decision_type == SELECT_BATTLE_SHOCK_RULE_OPTION_DECISION_TYPE
        and isinstance(row.request.payload, dict)
        and row.request.payload.get(CHOICE_HOOK_ID_FIELD) == _HOOK_ID
    )
    if len(records) != 1:
        raise GameLifecycleError("Maggot Maws test lacks its accepted enhancement choice.")
    (record,) = records
    validate_mutation_decision_closure(
        event_records=context.event_records,
        decision_records=context.decision_records,
        mutation_index=context.activation_event_index,
        request_id=record.request.request_id,
        result_id=record.result.result_id,
    )
    payload = record.result.payload
    (target,) = batch.target_unit_ids
    historical = context.historical
    if (
        record.result.actor_id != batch.player_id
        or batch.active_player_id != batch.player_id
        or batch.phase is not BattlePhase.SHOOTING
        or batch.reason is not BattleShockTestReason.FORCED_BY_ARMY_RULE
        or batch.below_half_strength_penalty != 0
        or not isinstance(payload, dict)
        or payload.get("phase") != batch.phase.value
        or payload.get("battle_round") != batch.battle_round
        or payload.get("target_unit_instance_id") != target
        or record.result.selected_option_id != f"{_HOOK_ID}:{target}"
    ):
        raise GameLifecycleError("Maggot Maws Battle-shock occurrence drifted.")
    if historical is None:
        witnesses = live_bearers(state, batch.player_id, source.MAGGOT_MAWS_ENHANCEMENT_ID)
        enemies = placed_alive_rules_unit_views(state=state)
        target_models = placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=target
        )
        shocked = tuple(sorted(state.battle_shocked_unit_ids))
    else:
        witnesses = historical_bearers(
            historical, batch.player_id, source.MAGGOT_MAWS_ENHANCEMENT_ID
        )
        enemies = historical.all_rules_units()
        target_models = historical.geometry_models(target)
        shocked = historical.battle_shocked_unit_ids
    if (
        not any(
            unit.unit_instance_id == target and unit.owner_player_id != batch.player_id
            for unit in enemies
        )
        or not any(
            bearer.model_id == payload.get("bearer_model_instance_id")
            and bearer.unit_id == payload.get("bearer_unit_instance_id")
            and within_range(bearer, target_models, _RANGE)
            for bearer in witnesses
        )
        or shocked != batch.phase_start_shocked_ids
    ):
        raise GameLifecycleError("Maggot Maws bearer or target range drifted.")


def _after_test(context: BattleShockBatchCompletionContext) -> LifecycleStatus | None:
    state, decisions, batch = context.state, context.decisions, context.batch
    events = decisions.event_log.records
    if any(
        event.event_type == _RESOLVED
        and isinstance(event.payload, dict)
        and event.payload.get("batch_event_id") == context.batch_event_id
        for event in events
    ):
        return None
    (resolution,) = tuple(
        event
        for event in events
        if event.event_type == "battle_shock_test_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("batch_event_id") == context.batch_event_id
    )
    (target,) = batch.target_unit_ids
    dice = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    gate = dice.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            actor_id=batch.player_id,
            reason=f"Maggot Maws for {batch.occurrence_id}",
            roll_type="enhancement.maggot_maws",
        )
    )
    (face,) = gate.current_values
    wounds_roll = (
        dice.roll(
            DiceRollSpec(
                expression=DiceExpression(quantity=1, sides=3),
                actor_id=batch.player_id,
                reason=f"Maggot Maws mortal wounds for {batch.occurrence_id}",
                roll_type="enhancement.maggot_maws_mortal_wounds",
            )
        )
        if face >= 3
        else None
    )
    evidence: dict[str, JsonValue] = {
        "source_kind": _SOURCE_KIND,
        "batch_event_id": context.batch_event_id,
        "test_resolved_event_id": resolution.event_id,
        "target_unit_instance_id": target,
        "roll": validate_json_value(gate.to_payload()),
        "mortal_wounds_roll": None
        if wounds_roll is None
        else validate_json_value(wounds_roll.to_payload()),
    }
    eligible = next(
        (
            row
            for row in placed_alive_rules_unit_views(state=state)
            if row.unit_instance_id == target
        ),
        None,
    )
    if wounds_roll is None or eligible is None:
        decisions.event_log.append(_RESOLVED, {**evidence, "application": None})
        return None
    progress = MortalWoundApplicationProgress.start(
        application_id=f"{batch.occurrence_id}:mortal-wounds",
        source_rule_id=_SOURCE_ID,
        source_context=evidence,
        target_unit_instance_id=target,
        defender_player_id=eligible.owner_player_id,
        mortal_wounds=wounds_roll.current_total,
        spill_over=True,
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id=batch.player_id,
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
        dice_manager=dice,
    )
    if routed.request is not None:
        queue_rule_mortal_wound_request(decisions, routed.request)
        return LifecycleStatus.waiting_for_decision(
            stage=state.stage, decision_request=routed.request
        )
    if routed.application is None:
        raise GameLifecycleError("Maggot Maws did not finalize its mortal wounds.")
    _complete_damage(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )
    return None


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
        raise GameLifecycleError("Maggot Maws did not finalize its mortal wounds.")
    _complete_damage(
        MortalWoundApplicationCompletionContext(
            state, decisions, routed.progress, routed.application
        )
    )
    return None


def _complete_damage(context: MortalWoundApplicationCompletionContext) -> None:
    source_context = context.progress.source_context
    if not isinstance(source_context, dict) or source_context.get("source_kind") != _SOURCE_KIND:
        raise GameLifecycleError("Maggot Maws mortal wound application source drifted.")
    context.decisions.event_log.append(
        _RESOLVED,
        {**source_context, "application": validate_json_value(context.application.to_payload())},
    )
