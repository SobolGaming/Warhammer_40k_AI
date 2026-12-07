"""Rapturous Agony applies to attacks in the triggering target selection."""

from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.faction_content.stratagem_handlers import (
    StratagemHandlerBinding,
    StratagemHandlerContext,
    StratagemHandlerExecutionResult,
)
from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.runtime_modifiers import (
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import SELECTED_TARGET_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

SOURCE_ID = source.RAPTUROUS_AGONY_SOURCE_ID
_EFFECT_KIND = "rapturous_agony_wound_modifier"
_HANDLER_ID = f"{SOURCE_ID}:target-selection-defense"


def records() -> tuple[StratagemCatalogRecord, ...]:
    (retained,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.LEGION_OF_EXCESS
        and row.definition.stratagem_id == source.RETIRED_THIEVES_OF_PAIN_ID
    )
    definition = retained.definition
    if (
        definition.name != "THIEVES OF PAIN"
        or definition.command_point_cost != 1
        or definition.timing.phase is not None
    ):
        raise GameLifecycleError("Rapturous Agony replacement source identity drifted.")
    return tuple(
        replace(
            retained,
            record_id=f"{SOURCE_ID}:{phase.value}",
            definition=replace(
                definition,
                name="Rapturous Agony",
                source_id=SOURCE_ID,
                when_descriptor="Opponent's Shooting or Fight, when an enemy unit selects targets.",
                target_descriptor=(
                    "The targeted friendly Slaanesh Daemons unit, excluding Monsters and Vehicles."
                ),
                effect_descriptor=(
                    "Subtract 1 from Wound rolls for attacks whose Strength exceeds the "
                    "target unit's Toughness."
                ),
                timing=replace(
                    definition.timing,
                    phase=phase,
                    trigger_kind=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                ),
                target_spec=replace(
                    definition.target_spec,
                    target_policy_id=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
                    required_keywords=("SLAANESH",),
                    required_faction_keywords=(source.LEGIONES_DAEMONICA,),
                    excluded_keywords=("MONSTER", "VEHICLE"),
                ),
                handler_id=_HANDLER_ID,
                effect_payload={"requires_opponent_turn": phase is BattlePhase.SHOOTING},
            ),
        )
        for phase in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
    )


def handler_binding() -> StratagemHandlerBinding:
    return StratagemHandlerBinding(
        handler_id=_HANDLER_ID,
        handler=_apply,
        validator=_validate,
    )


def wound_modifier_binding() -> WoundRollModifierBinding:
    return WoundRollModifierBinding(
        modifier_id=f"{SOURCE_ID}:wound-roll",
        source_id=SOURCE_ID,
        handler=_wound_modifier,
    )


def _effect(context: StratagemHandlerContext) -> PersistingEffect:
    use = context.use_record
    state = context.state
    sequence = active_attack_sequence_for_state(state)
    if (
        sequence is None
        or sequence.source_phase is not use.phase
        or state.current_battle_phase is not use.phase
        or state.battle_round != use.battle_round
        or use.active_player_id != state.active_player_id
        or use.active_player_id is None
        or use.player_id == sequence.attacker_player_id
        or len(use.targeted_unit_instance_ids) != 1
        or use.targeted_unit_instance_ids[0]
        not in {pool.target_unit_instance_id for pool in sequence.attack_pools}
    ):
        raise GameLifecycleError("Rapturous Agony no longer has its triggering attack sequence.")
    origins = tuple(
        event.payload.get("stratagem_context")
        for event in context.decisions.event_log.records
        if event.event_type == "unit_selected_as_target_stratagem_window_opened"
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == use.request_id
        and event.payload.get("attack_sequence_id") == sequence.sequence_id
    )
    if (
        len(origins) != 1
        or not isinstance(origins[0], dict)
        or origins[0].get("timing_window_id") != use.timing_window_id
    ):
        raise GameLifecycleError("Rapturous Agony's emitted target-selection window drifted.")
    return PersistingEffect(
        effect_id=f"{use.use_id}:attack-sequence",
        source_rule_id=SOURCE_ID,
        owner_player_id=use.player_id,
        target_unit_instance_ids=use.targeted_unit_instance_ids,
        started_battle_round=use.battle_round,
        started_phase=use.phase,
        expiration=EffectExpiration.end_phase(
            battle_round=use.battle_round, phase=use.phase, player_id=use.active_player_id
        ),
        effect_payload=_attack_effect_payload(sequence.sequence_id),
    )


def _validate(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    try:
        _effect(context)
    except GameLifecycleError as exc:
        return StratagemHandlerExecutionResult.invalid(handler_id=_HANDLER_ID, reason=str(exc))
    return StratagemHandlerExecutionResult.applied(handler_id=_HANDLER_ID)


def _apply(context: StratagemHandlerContext) -> StratagemHandlerExecutionResult:
    effect = _effect(context)
    context.state.record_persisting_effect(effect)
    context.decisions.event_log.append(
        "rapturous_agony_attack_scope_recorded", validate_json_value(effect.to_payload())
    )
    return StratagemHandlerExecutionResult.applied(
        handler_id=_HANDLER_ID, replay_payload={"persisting_effect_id": effect.effect_id}
    )


def _wound_modifier(context: WoundRollModifierContext) -> int:
    if context.strength <= context.toughness:
        return 0
    sequence = active_attack_sequence_for_state(context.state)
    if (
        sequence is None
        or sequence.source_phase is not context.source_phase
        or sequence.attacking_unit_instance_id != context.attacking_unit_instance_id
    ):
        return 0
    return -int(
        any(
            effect.source_rule_id == SOURCE_ID
            and effect.effect_payload == _attack_effect_payload(sequence.sequence_id)
            for effect in context.state.persisting_effects_for_unit(context.target_unit_instance_id)
        )
    )


def _attack_effect_payload(sequence_id: str) -> dict[str, JsonValue]:
    return {"effect_kind": _EFFECT_KIND, "attack_sequence_id": sequence_id}
