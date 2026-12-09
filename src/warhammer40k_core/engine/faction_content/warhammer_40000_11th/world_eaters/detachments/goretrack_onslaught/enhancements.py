"""Goretrack Onslaught Enhancement bindings."""

from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_model
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementPersistingEffectGrant,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.fire_overwatch import FIRE_OVERWATCH_FORBIDDEN_AFTER_DISEMBARK
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.scout_abilities import STARTING_TRANSPORT_SCOUTS_EFFECT_KIND
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as source,
)

from .infernal_infusion import infernal_infusion_binding
from .unleash_hell import (
    unleash_hell_completion_binding,
    unleash_hell_hit_modifier,
    unleash_hell_start_binding,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        fight_phase_start_hook_bindings=(infernal_infusion_binding(),),
        shooting_phase_start_hook_bindings=(unleash_hell_start_binding(),),
        attack_sequence_completed_hook_bindings=(unleash_hell_completion_binding(),),
        hit_roll_modifier_bindings=(unleash_hell_hit_modifier(),),
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=source.MURDEROUS_ONSLAUGHT_SOURCE_ID,
                source_id=source.MURDEROUS_ONSLAUGHT_SOURCE_ID,
                enhancement_id=source.MURDEROUS_ONSLAUGHT_ID,
                handler=_bearer_effect,
            ),
            EnhancementEffectBinding(
                effect_id=source.AGGRESSIVE_DEPLOYMENT_SOURCE_ID,
                source_id=source.AGGRESSIVE_DEPLOYMENT_SOURCE_ID,
                enhancement_id=source.AGGRESSIVE_DEPLOYMENT_ID,
                handler=_bearer_effect,
            ),
        ),
    )


def _bearer_effect(
    context: EnhancementEffectContext,
) -> tuple[EnhancementPersistingEffectGrant, ...]:
    bearer = enhancement_bearer_model(context.army, assignment=context.assignment)
    unit_id = context.target_unit.unit_instance_id
    enhancement_id = context.assignment.enhancement_id
    payload: dict[str, JsonValue] = {"source_model_instance_id": bearer.model_instance_id}
    match enhancement_id:
        case source.MURDEROUS_ONSLAUGHT_ID:
            source_id = source.MURDEROUS_ONSLAUGHT_SOURCE_ID
            payload["effect_kind"] = FIRE_OVERWATCH_FORBIDDEN_AFTER_DISEMBARK
        case source.AGGRESSIVE_DEPLOYMENT_ID:
            source_id = source.AGGRESSIVE_DEPLOYMENT_SOURCE_ID
            payload["effect_kind"] = STARTING_TRANSPORT_SCOUTS_EFFECT_KIND
            payload["inches"] = source.AGGRESSIVE_DEPLOYMENT_SCOUT_INCHES
        case _:
            raise GameLifecycleError("Unsupported Goretrack Onslaught Enhancement.")
    return (
        EnhancementPersistingEffectGrant(
            effect_id=source_id,
            source_id=source_id,
            enhancement_id=enhancement_id,
            target_unit_instance_id=unit_id,
            persisting_effect=PersistingEffect(
                effect_id=f"{source_id}:{bearer.model_instance_id}",
                source_rule_id=source_id,
                owner_player_id=context.army.player_id,
                target_unit_instance_ids=(unit_id,),
                started_battle_round=context.persisting_effect_started_battle_round,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=payload,
            ),
        ),
    )
