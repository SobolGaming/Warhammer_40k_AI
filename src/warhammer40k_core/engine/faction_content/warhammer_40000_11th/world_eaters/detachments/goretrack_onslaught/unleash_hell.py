"""Source-bound shooting selection and suppression for Unleash Hell."""

from dataclasses import replace

from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
    AttackSequenceCompletedContext,
    AttackSequenceCompletedHookBinding,
    successful_hit_target_unit_ids_for_sequence,
)
from warhammer40k_core.engine.battlefield_presence import rules_unit_has_present_model
from warhammer40k_core.engine.battlefield_state import geometry_model_for_placement
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    enhancement_bearer_unit,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import rules_unit_persisting_effects
from warhammer40k_core.engine.rules_units import (
    current_rules_unit_views_for_identity,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
)
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.shooting_phase_start_hooks import (
    SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
    ShootingPhaseStartHookBinding,
    ShootingPhaseStartRequestContext,
    ShootingPhaseStartResultContext,
)
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as source,
)

_SOURCE = source.UNLEASH_HELL_SOURCE_ID
_START_HOOK = f"{_SOURCE}:vehicle"
_COMPLETION_HOOK = f"{_SOURCE}:suppression"
_SELECTION_EVENT = "unleash_hell_vehicle_selected"
_SELECTION_EFFECT = "unleash_hell_vehicle"
_SUPPRESSION_EFFECT = "unleash_hell_suppression"
_DECLINE = "decline"


def unleash_hell_start_binding() -> ShootingPhaseStartHookBinding:
    return ShootingPhaseStartHookBinding(
        hook_id=_START_HOOK,
        source_id=_SOURCE,
        request_handler=_start_request,
        candidate_handler=_start_candidates,
        result_handler=_apply_start,
    )


def unleash_hell_completion_binding() -> AttackSequenceCompletedHookBinding:
    return AttackSequenceCompletedHookBinding(
        hook_id=_COMPLETION_HOOK,
        source_id=_SOURCE,
        handler=lambda _context: None,
        candidate_handler=_completion_candidates,
        supports_model_completion=True,
        result_handler=_apply_suppression,
    )


def unleash_hell_hit_modifier() -> HitRollModifierBinding:
    return HitRollModifierBinding(
        modifier_id=f"{_SOURCE}:hit",
        source_id=_SOURCE,
        handler=_hit_modifier,
    )


def _start_candidates(context: ShootingPhaseStartRequestContext) -> tuple[TimingRuleCandidate, ...]:
    template = _start_request(replace(context, authoritative_request_id=f"template:{_START_HOOK}"))
    if template is None:
        return ()
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=f"{_START_HOOK}:{template.actor_id}",
            source_rule_id=_SOURCE,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=context.state.next_decision_request_id,
        ),
    )


def _start_request(context: ShootingPhaseStartRequestContext) -> DecisionRequest | None:
    state = context.state
    player_id = state.active_player_id
    targets = _eligible_models(state)
    if (
        player_id is None
        or not targets
        or any(
            event.event_type == _SELECTION_EVENT
            and isinstance(event.payload, dict)
            and event.payload.get("active_player_id") == player_id
            and event.payload.get("battle_round") == state.battle_round
            for event in context.decisions.event_log.records
        )
    ):
        return None
    payload: dict[str, JsonValue] = {
        "game_id": state.game_id,
        "battle_round": state.battle_round,
        "phase": BattlePhase.SHOOTING.value,
        "active_player_id": player_id,
        "hook_id": _START_HOOK,
        "source_rule_id": _SOURCE,
    }
    return DecisionRequest(
        request_id=context.issue_request_id(),
        decision_type=SELECT_FACTION_RULE_SHOOTING_PHASE_START_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload=payload,
        options=(
            DecisionOption(_DECLINE, "Decline Unleash Hell", payload),
            *(
                DecisionOption(model_id, f"Unleash Hell with {model_id}", payload)
                for model_id in targets
            ),
        ),
    )


def _eligible_models(state: GameState) -> dict[str, str]:
    board = state.battlefield_state
    army = next(
        (army for army in state.army_definitions if army.player_id == state.active_player_id), None
    )
    if board is None or army is None:
        return {}
    assignment = next(
        (
            row
            for row in army.enhancement_assignments
            if row.enhancement_id == source.UNLEASH_HELL_ID
        ),
        None,
    )
    if assignment is None:
        return {}
    bearer = enhancement_bearer_model(army, assignment=assignment)
    if not bearer.is_alive:
        return {}
    bearer_unit = enhancement_bearer_unit(army, assignment=assignment)
    transport_id = next(
        (
            cargo.transport_unit_instance_id
            for cargo in state.transport_cargo_states
            if cargo.player_id == army.player_id
            and cargo.contains_unit(bearer_unit.unit_instance_id)
        ),
        None,
    )
    if transport_id is not None:
        unit = rules_unit_view_by_id(state=state, unit_instance_id=transport_id)
        return {
            model.model_instance_id: unit.unit_instance_id
            for model in unit.alive_models()
            if board.model_placement_or_none(model.model_instance_id) is not None
            and "TRANSPORT" in model.keyword_assignment.keywords
        }
    bearer_placement = board.model_placement_or_none(bearer.model_instance_id)
    if bearer_placement is None:
        return {}
    origin = geometry_model_for_placement(model=bearer, placement=bearer_placement)
    return {
        model.model_instance_id: rules_unit_view_by_id(
            state=state, unit_instance_id=component.unit_instance_id
        ).unit_instance_id
        for component in army.units
        for model in component.alive_own_models()
        if "VEHICLE" in model.keyword_assignment.keywords
        and (placement := board.model_placement_or_none(model.model_instance_id)) is not None
        and DistanceMeasurementContext.from_models(
            origin, geometry_model_for_placement(model=model, placement=placement)
        ).closest_distance_inches()
        <= source.UNLEASH_HELL_VEHICLE_RANGE_INCHES
    }


def _apply_start(context: ShootingPhaseStartResultContext) -> bool:
    request, state = context.request, context.state
    if not isinstance(request.payload, dict) or request.payload.get("hook_id") != _START_HOOK:
        return False
    player_id = context.result.actor_id
    if player_id is None or player_id != state.active_player_id:
        raise GameLifecycleError("Unleash Hell requires its active player.")
    selected = context.result.selected_option_id
    if selected != _DECLINE:
        target = _eligible_models(state).get(selected)
        if target is None:
            raise GameLifecycleError("Unleash Hell vehicle eligibility has drifted.")
        state.record_persisting_effect(
            PersistingEffect(
                effect_id=f"{_SOURCE}:{context.result.result_id}:vehicle",
                owner_player_id=player_id,
                source_rule_id=_SOURCE,
                target_unit_instance_ids=(target,),
                started_battle_round=state.battle_round,
                started_phase=BattlePhase.SHOOTING,
                expiration=EffectExpiration.end_phase(
                    battle_round=state.battle_round, phase=BattlePhase.SHOOTING, player_id=player_id
                ),
                effect_payload={"effect_kind": _SELECTION_EFFECT, "model_instance_id": selected},
            )
        )
    context.decisions.event_log.append(
        _SELECTION_EVENT,
        {
            **request.payload,
            "selected_model_instance_id": None if selected == _DECLINE else selected,
        },
    )
    return True


def _completion_candidates(
    context: AttackSequenceCompletedContext,
) -> tuple[TimingRuleCandidate, ...]:
    state, decisions, sequence = context.state, context.decisions, context.attack_sequence
    player_id = sequence.attacker_player_id
    event_id = context.attack_sequence_completed_event_id
    completed_models = context.completed_model_instance_ids
    # The engine puts the last model's completion in the unit's final timing batch.
    if completed_models is None:
        completed_models = tuple(
            sorted({pool.attacker_model_instance_id for pool in sequence.attack_pools})
        )
    if (
        context.source_phase is not BattlePhase.SHOOTING
        or state.current_battle_phase is not BattlePhase.SHOOTING
        or player_id != state.active_player_id
        or state.out_of_phase_shooting_state is not None
        or any(
            event.event_type == _SUPPRESSION_EFFECT
            and isinstance(event.payload, dict)
            and event.payload.get("attack_sequence_id") == sequence.sequence_id
            for event in decisions.event_log.records
        )
    ):
        return ()
    targets = tuple(
        sorted(
            {
                unit.unit_instance_id
                for effect in state.persisting_effects
                if effect.source_rule_id == _SOURCE
                and effect.owner_player_id == player_id
                and effect.started_battle_round == state.battle_round
                and isinstance(effect.effect_payload, dict)
                and effect.effect_payload.get("effect_kind") == _SELECTION_EFFECT
                and type(model_id := effect.effect_payload.get("model_instance_id")) is str
                and model_id in completed_models
                for hit_id in successful_hit_target_unit_ids_for_sequence(
                    decisions=decisions, sequence=sequence, attacker_model_instance_id=model_id
                )
                for unit in current_rules_unit_views_for_identity(
                    state=state, unit_instance_id=hit_id
                )
                if unit.owner_player_id != player_id
                and rules_unit_has_present_model(state=state, rules_unit=unit)
            }
        )
    )
    if not targets:
        return ()
    template = DecisionRequest(
        request_id=f"template:{_COMPLETION_HOOK}",
        decision_type=SELECT_SHOOTING_COMPLETION_OPTION_DECISION_TYPE,
        actor_id=player_id,
        payload={"hook_id": _COMPLETION_HOOK, "attack_sequence_completed_event_id": event_id},
        options=tuple(DecisionOption(unit_id, f"Suppress {unit_id}") for unit_id in targets),
    )
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=f"{_COMPLETION_HOOK}:{event_id}",
            source_rule_id=_SOURCE,
            requirement=SequencingRequirement.MANDATORY,
            next_request_id=state.next_decision_request_id,
        ),
    )


def _apply_suppression(context: AttackSequenceCompletedContext, result: DecisionResult) -> None:
    state = context.state
    player_id = context.attack_sequence.attacker_player_id
    effect = PersistingEffect(
        effect_id=f"{_SOURCE}:{result.result_id}:suppression",
        owner_player_id=player_id,
        source_rule_id=_SOURCE,
        target_unit_instance_ids=(result.selected_option_id,),
        started_battle_round=state.battle_round,
        started_phase=BattlePhase.SHOOTING,
        expiration=EffectExpiration.start_turn(
            battle_round=state.battle_round + 1, player_id=player_id
        ),
        effect_payload={"effect_kind": _SUPPRESSION_EFFECT},
    )
    state.record_persisting_effect(effect)
    context.decisions.event_log.append(
        _SUPPRESSION_EFFECT,
        {
            "attack_sequence_completed_event_id": context.attack_sequence_completed_event_id,
            "attack_sequence_id": context.attack_sequence.sequence_id,
            "target_unit_instance_id": result.selected_option_id,
            "result_id": result.result_id,
            "effect_id": effect.effect_id,
        },
    )


def _hit_modifier(context: HitRollModifierContext) -> int:
    return -int(
        any(
            effect.source_rule_id == _SOURCE
            and isinstance(effect.effect_payload, dict)
            and effect.effect_payload.get("effect_kind") == _SUPPRESSION_EFFECT
            for _, effect in rules_unit_persisting_effects(
                context.state, context.attacking_unit_instance_id
            )
        )
    )
