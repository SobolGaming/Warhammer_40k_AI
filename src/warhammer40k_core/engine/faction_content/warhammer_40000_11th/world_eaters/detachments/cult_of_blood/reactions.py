"""Issue source-bound destruction choices and apply paid Cult stratagems."""

from __future__ import annotations

from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.melee_distance_effects import PHASE_MELEE_TARGETING_DISTANCE
from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
    mortal_wound_allocation_permission_effect,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.replacement_units import replacement_unit_for_destroyed_unit
from warhammer40k_core.engine.reserves import (
    ReserveDestructionTimingPolicy,
    ReserveKind,
    ReserveOrigin,
    ReserveState,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionContext
from warhammer40k_core.engine.sequencing import SequencingRequirement
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.stratagem_effect_modes import selected_effect_mode
from warhammer40k_core.engine.stratagems import (
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    _stratagem_decision_option,
    _stratagem_unavailable_reason,
    create_stratagem_use_decision_request,
    stratagem_decline_option,
)
from warhammer40k_core.engine.timing_request_candidates import timing_candidate_for_request
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedContext
from warhammer40k_core.engine.unit_destruction_sequencing import unit_destruction_timing_context
from warhammer40k_core.engine.unit_proximity import rules_unit_within_friendly_keyworded_units
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as source,
)


def drawn_candidates(context: UnitDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    return _destruction(context, source.DRAWN)


def vengeance_candidates(context: UnitDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    return _destruction(context, source.VENGEANCE)


def _destruction(context: UnitDestroyedContext, card: Card) -> tuple[TimingRuleCandidate, ...]:
    from .stratagems import record

    state = context.state
    actor = context.destroyed_player_id
    army = state.army_definition_for_player(actor)
    if army is None or source.DETACHMENT not in army.detachment_selection.detachment_ids:
        return ()
    unit_id = context.destroyed_unit_instance_id
    unit = next((u for u in army.units if u.unit_instance_id == unit_id), None)
    if unit is None or unit.alive_own_models():
        return ()
    payload: dict[str, JsonValue] = {
        DESTROYED_TARGET_UNIT_CONTEXT_KEY: [unit_id],
        "destruction_event_id": context.model_destroyed_event_id,
    }
    if card == source.VENGEANCE:
        if context.destroying_player_id == actor:
            return ()
        attribution = ModelDestructionAttribution.from_model_destroyed_payload(
            context.model_destroyed_payload
        )
        killer = attribution.source_rules_unit_instance_id or attribution.attacking_unit_instance_id
        if killer is None:
            return ()
        view = rules_unit_view_by_id(state=state, unit_instance_id=killer)
        if view.owner_player_id != context.destroying_player_id:
            return ()
        payload["killer_unit_instance_id"] = view.unit_instance_id
        payload["killer_components"] = list(view.component_unit_instance_ids)
    row = record(card)
    window = unit_destruction_timing_context(context).timing_window.window_id
    participant = f"stratagem:{window}:{actor}:{row.record_id}"
    if any(
        isinstance(r.request.payload, dict)
        and r.request.payload.get("timing_participant_id") == participant
        for r in context.decisions.records
    ):
        return ()
    trigger = StratagemEligibilityContext(
        game_id=state.game_id,
        battle_round=state.battle_round,
        phase=context.completed_phase,
        active_player_id=state.active_player_id,
        player_id=actor,
        trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED,
        timing_window_id=window,
        trigger_payload=payload,
    )
    binding = StratagemTargetBinding(StratagemTargetKind.FRIENDLY_UNIT, actor, unit_id)
    if (
        _stratagem_unavailable_reason(
            state=state,
            record=row,
            context=trigger,
            target_binding=binding,
            stratagem_cost_modifier_registry=context.stratagem_cost_modifiers,
        )
        is not None
    ):
        return ()
    option = _stratagem_decision_option(record=row, context=trigger, target_binding=binding)
    template = create_stratagem_use_decision_request(
        state=state,
        context=trigger,
        options=(option, stratagem_decline_option()),
        request_id=f"{card.source_id}:template",
        payload_extra={"timing_participant_id": participant},
    )
    return (
        timing_candidate_for_request(
            template=template,
            participant_id=participant,
            source_rule_id=card.source_id,
            requirement=SequencingRequirement.OPTIONAL,
            next_request_id=state.next_decision_request_id,
            label=card.name,
            participant_payload=validate_json_value(
                {"catalog_record_id": row.record_id, "context": trigger.to_payload()}
            ),
        ),
    )


def near_idol(state: GameState, unit_id: str) -> bool:
    """Printed unit distances are independent of the current aura or its bearer."""
    return any(
        rules_unit_within_friendly_keyworded_units(
            state=state,
            source_unit_instance_id=unit_id,
            required_keyword_sequence=("WORLD EATERS", keyword),
            max_range_inches=radius,
        )
        for keyword, radius in (("MONSTER", 6), ("TITANIC", 9))
    )


def apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    state = context.state
    use = context.use_record
    actor = use.player_id
    target = context.target_binding.target_unit_instance_id
    active = state.active_player_id
    if target is None or active is None or state.current_battle_phase is not use.phase:
        raise GameLifecycleError("Cult stratagem phase or target drifted.")
    source_id = use.source_id
    if source_id == source.DRAWN.source_id:
        return _replace(context, target)
    effect_id = f"{use.use_id}:effect"
    if source_id == source.SHADOW.source_id:
        threshold = 5 if near_idol(state, target) else 6
        effect = mortal_wound_allocation_permission_effect(
            state=state,
            effect_id=effect_id,
            source_rule_id=source_id,
            target_unit_instance_id=target,
            occasion_id=use.use_id,
            threshold=threshold,
            attack_threshold=threshold,
        )
    else:
        payload: dict[str, JsonValue] = {"source_id": source_id, "use_id": use.use_id}
        expiration = EffectExpiration.end_phase(
            battle_round=state.battle_round, phase=use.phase, player_id=active
        )
        if source_id == source.BRAZEN.source_id:
            mode = selected_effect_mode(context.definition.effect_payload, use.effect_selection)
            if mode is None:
                raise GameLifecycleError("Missing Brazen Idol selection.")
            payload["idol"] = mode.mode_id
            expiration = EffectExpiration.start_phase(
                battle_round=state.battle_round + 1, phase=BattlePhase.COMMAND, player_id=actor
            )
        elif source_id == source.HORDE.source_id:
            payload.update(effect_kind=PHASE_MELEE_TARGETING_DISTANCE, model_proximity_inches=3)
        elif source_id == source.VENGEANCE.source_id:
            data = payload_object(context.eligibility_context.trigger_payload)
            payload["killer_unit_instance_id"] = payload_string(data, "killer_unit_instance_id")
            payload["killer_components"] = data["killer_components"]
            expiration = EffectExpiration.end_of_battle()
        elif source_id != source.FAIL.source_id:
            raise GameLifecycleError("Unknown Cult effect.")
        effect = PersistingEffect(
            effect_id=effect_id,
            source_rule_id=source_id,
            owner_player_id=actor,
            target_unit_instance_ids=(target,),
            started_battle_round=state.battle_round,
            started_phase=use.phase,
            expiration=expiration,
            effect_payload=payload,
        )
    state.record_persisting_effect(effect)
    return StratagemHandlerExecutionResult.applied(
        handler_id=use.handler_id, replay_payload=validate_json_value(effect.to_payload())
    )


def _replace(context: StratagemHandlerContext, target: str) -> StratagemHandlerExecutionResult:
    state = context.state
    use = context.use_record
    army = state.army_definition_for_player(use.player_id)
    if army is None:
        raise GameLifecycleError("Destroyed unit army is missing.")
    destroyed = next(u for u in army.units if u.unit_instance_id == target)
    keywords = {k for model in destroyed.own_models for k in model.keywords}
    if destroyed.alive_own_models() or "JAKHALS" not in keywords or "CHARACTER" in keywords:
        raise GameLifecycleError("Only a destroyed Jakhal component can be replaced.")
    new = replacement_unit_for_destroyed_unit(
        state, destroyed, identity_tag=source.DRAWN.stratagem_id
    )
    reserve = ReserveState.entered_during_battle(
        player_id=use.player_id,
        unit_instance_id=new.unit_instance_id,
        reserve_kind=ReserveKind.STRATEGIC_RESERVES,
        battle_round=state.battle_round,
        phase=use.phase,
        reserve_origin=ReserveOrigin.DURING_BATTLE_ABILITY,
        destruction_deadline_policy=ReserveDestructionTimingPolicy.from_mission_policy(
            state.runtime_ruleset_descriptor().mission_policy
        ),
        source_rule_ids=(use.source_id,),
    )
    strength = state.add_unit_to_army(
        player_id=use.player_id,
        unit=new,
        source_id=use.source_id,
        replacement_of=destroyed.unit_instance_id,
    )
    state.record_reserve_state(reserve)
    return StratagemHandlerExecutionResult.applied(
        handler_id=use.handler_id,
        replay_payload=validate_json_value(
            {
                "destroyed_unit_instance_id": target,
                "reserve_state": reserve.to_payload(),
                "starting_strength_record": strength.to_payload(),
            }
        ),
    )


def fail_reroll(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    return _reroll(context, source.FAIL)


def vengeance_reroll(
    context: AttackRerollPermissionContext,
) -> SourceBackedRerollPermissionContext | None:
    return _reroll(context, source.VENGEANCE)


def _reroll(
    context: AttackRerollPermissionContext, card: Card
) -> SourceBackedRerollPermissionContext | None:
    if context.roll_type != "attack_sequence.hit" or context.timing_window != context.roll_type:
        return None
    state = context.state
    for effect in state.persisting_effects:
        if effect.source_rule_id != card.source_id or effect.owner_player_id != context.player_id:
            continue
        attacker = rules_unit_view_by_id(
            state=state, unit_instance_id=context.attacking_unit_instance_id
        )
        if attacker.owner_player_id != context.player_id:
            continue
        payload: dict[str, JsonValue] = {"effect_id": effect.effect_id}
        if card == source.VENGEANCE:
            if not set(source.CULTISTS).intersection(attacker.keywords):
                continue
            enemy = rules_unit_view_by_id(
                state=state, unit_instance_id=context.target_unit_instance_id
            )
            data = payload_object(effect.effect_payload)
            killers = data.get("killer_components")
            if enemy.unit_instance_id != data["killer_unit_instance_id"] and not (
                isinstance(killers, list)
                and any(x in killers for x in enemy.component_unit_instance_ids)
            ):
                continue
            payload["killer_unit_instance_id"] = data["killer_unit_instance_id"]
        else:
            if not {attacker.unit_instance_id, *attacker.component_unit_instance_ids}.intersection(
                effect.target_unit_instance_ids
            ):
                continue
            if not near_idol(state, attacker.unit_instance_id):
                payload["conditional_hit_reroll"] = {"reroll_unmodified_values": [1]}
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=card.source_id,
                timing_window=context.timing_window,
                owning_player_id=context.player_id,
                eligible_roll_type=context.roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
            ),
            source_payload=payload,
        )
    return None
