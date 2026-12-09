"""Possessed Slaughterband Enhancement bindings."""

from functools import partial

from warhammer40k_core.core.dice import DiceExpression, DiceRollSpec
from warhammer40k_core.engine.command_points import CommandPointGainStatus, CommandPointSourceKind
from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    generic_rule_persisting_effect,
)
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_model,
    living_rules_unit_enhancement_ids,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementPersistingEffectGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    RuleExecutionStatus,
    execute_rule_ir,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.shooting_surge_passive_distance import (
    PASSIVE_SHOOTING_SURGE_DISTANCE_EFFECT_KIND,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.unit_destroyed_hooks import (
    UnitDestroyedContext,
    UnitDestroyedHookBinding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as source,
)

CONTRIBUTION_ID = (
    "warhammer_40000_11th:world_eaters:detachment:possessed_slaughterband:enhancements"
)
KILLING_CLARITY_RESOLVED = "killing_clarity_resolved"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=source.MALICIOUS_VIGOUR_SOURCE_ID,
                source_id=source.MALICIOUS_VIGOUR_SOURCE_ID,
                enhancement_id=source.MALICIOUS_VIGOUR_ID,
                handler=_malicious_vigour_effect,
            ),
            EnhancementEffectBinding(
                effect_id=source.FRENZIED_FOCUS_SOURCE_ID,
                source_id=source.FRENZIED_FOCUS_SOURCE_ID,
                enhancement_id=source.FRENZIED_FOCUS_ID,
                handler=_rule_ir_enhancement_effect,
            ),
            EnhancementEffectBinding(
                effect_id=source.VIOLENT_DEMISE_SOURCE_ID,
                source_id=source.VIOLENT_DEMISE_SOURCE_ID,
                enhancement_id=source.VIOLENT_DEMISE_ID,
                handler=_rule_ir_enhancement_effect,
            ),
        ),
        unit_destroyed_hook_bindings=(
            UnitDestroyedHookBinding(
                hook_id=source.KILLING_CLARITY_SOURCE_ID,
                source_id=source.KILLING_CLARITY_SOURCE_ID,
                candidate_handler=_killing_clarity_candidates,
            ),
        ),
    )


def _killing_clarity_candidates(context: UnitDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    attribution = ModelDestructionAttribution.from_model_destroyed_payload(
        context.model_destroyed_payload
    )
    attacker_id = attribution.source_rules_unit_instance_id
    if attacker_id is None:
        return ()
    state = context.state
    attacker = rules_unit_view_by_id(state=state, unit_instance_id=attacker_id)
    if (
        attacker.owner_player_id != context.destroying_player_id
        or source.KILLING_CLARITY_ID
        not in living_rules_unit_enhancement_ids(state=state, unit=attacker)
    ):
        return ()
    resolved = any(
        event.event_type == KILLING_CLARITY_RESOLVED
        and isinstance(event.payload, dict)
        and event.payload.get("model_destroyed_event_id") == context.model_destroyed_event_id
        and event.payload.get("destroyed_unit_instance_id") == context.destroyed_unit_instance_id
        for event in context.decisions.event_log.records
    )
    if resolved:
        return ()
    return (
        TimingRuleCandidate(
            participant=SequencingParticipant(
                participant_id=(
                    f"{source.KILLING_CLARITY_SOURCE_ID}:{context.model_destroyed_event_id}:"
                    f"{context.destroyed_unit_instance_id}"
                ),
                source_rule_id=source.KILLING_CLARITY_SOURCE_ID,
                player_id=context.destroying_player_id,
                requirement=SequencingRequirement.MANDATORY,
                label="Killing Clarity",
            ),
            activate=partial(_resolve_killing_clarity, context=context, attacker_id=attacker_id),
        ),
    )


def _resolve_killing_clarity(*, context: UnitDestroyedContext, attacker_id: str) -> None:
    events = context.decisions.event_log
    roll = DiceRollManager(context.state.private_rng_seed, event_log=events).roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=f"Killing Clarity ({context.model_destroyed_event_id})",
            roll_type="killing_clarity",
            actor_id=context.destroying_player_id,
        )
    )
    gain = None
    if roll.current_total >= source.KILLING_CLARITY_ROLL_THRESHOLD:
        gain = context.state.gain_command_points(
            player_id=context.destroying_player_id,
            amount=1,
            source_id=source.KILLING_CLARITY_SOURCE_ID,
            source_kind=CommandPointSourceKind.OTHER,
        )
        events.append(
            "command_points_gained"
            if gain.status is CommandPointGainStatus.APPLIED
            else "command_points_gain_capped",
            gain.to_payload(),
        )
    events.append(
        KILLING_CLARITY_RESOLVED,
        {
            "source_rule_id": source.KILLING_CLARITY_SOURCE_ID,
            "player_id": context.destroying_player_id,
            "destroyed_unit_instance_id": context.destroyed_unit_instance_id,
            "model_destroyed_event_id": context.model_destroyed_event_id,
            "destroying_unit_instance_id": attacker_id,
            "roll_id": roll.original_result.roll_id,
            "command_point_result": None if gain is None else gain.to_payload(),
        },
    )


def _rule_ir_enhancement_effect(
    context: EnhancementEffectContext,
) -> tuple[EnhancementPersistingEffectGrant, ...]:
    bearer = enhancement_bearer_model(context.army, assignment=context.assignment)
    match context.assignment.enhancement_id:
        case source.FRENZIED_FOCUS_ID:
            rule = source.frenzied_focus_rule_ir()
        case source.VIOLENT_DEMISE_ID:
            rule = source.violent_demise_rule_ir()
        case _:
            raise GameLifecycleError("Unsupported Possessed Slaughterband Enhancement.")
    unit_id = context.target_unit.unit_instance_id
    battle_round = context.persisting_effect_started_battle_round
    result = execute_rule_ir(
        rule_ir=rule,
        context=RuleExecutionContext(
            game_id=context.state.game_id,
            player_id=context.army.player_id,
            battle_round=battle_round,
            phase=context.state.current_battle_phase,
            active_player_id=context.state.active_player_id,
            source_unit_instance_id=unit_id,
            source_model_instance_id=bearer.model_instance_id,
            target_unit_instance_ids=(unit_id,),
            record_persisting_effects=False,
        ),
    )
    if result.status is not RuleExecutionStatus.APPLIED or len(result.effect_payloads) != 1:
        raise GameLifecycleError("Possessed Slaughterband requires one Enhancement RuleIR grant.")
    return (
        EnhancementPersistingEffectGrant(
            effect_id=rule.source_id,
            source_id=rule.source_id,
            enhancement_id=context.assignment.enhancement_id,
            target_unit_instance_id=unit_id,
            persisting_effect=generic_rule_persisting_effect(
                effect_id=f"{rule.source_id}:{bearer.model_instance_id}",
                source_rule_id=rule.source_id,
                owner_player_id=context.army.player_id,
                target_unit_instance_ids=(unit_id,),
                started_battle_round=battle_round,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=result.effect_payloads[0],
            ),
        ),
    )


def _malicious_vigour_effect(
    context: EnhancementEffectContext,
) -> tuple[EnhancementPersistingEffectGrant, ...]:
    bearer = enhancement_bearer_model(context.army, assignment=context.assignment)
    unit_id = context.target_unit.unit_instance_id
    source_id = source.MALICIOUS_VIGOUR_SOURCE_ID
    return (
        EnhancementPersistingEffectGrant(
            effect_id=source_id,
            source_id=source_id,
            enhancement_id=source.MALICIOUS_VIGOUR_ID,
            target_unit_instance_id=unit_id,
            persisting_effect=PersistingEffect(
                effect_id=f"{source_id}:{bearer.model_instance_id}",
                source_rule_id=source_id,
                owner_player_id=context.army.player_id,
                target_unit_instance_ids=(unit_id,),
                started_battle_round=context.persisting_effect_started_battle_round,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload={
                    "effect_kind": PASSIVE_SHOOTING_SURGE_DISTANCE_EFFECT_KIND,
                    "surge_source_rule_id": source.BRAZEN_FURY_SOURCE_ID,
                    "source_model_instance_id": bearer.model_instance_id,
                    "distance_inches": source.MALICIOUS_VIGOUR_SURGE_DISTANCE,
                },
            ),
        ),
    )
