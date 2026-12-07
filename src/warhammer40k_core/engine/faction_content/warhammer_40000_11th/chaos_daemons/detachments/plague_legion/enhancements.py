from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.profile_modifiers import profile_with_delta
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.target_restriction_hooks import (
    ShootingTargetRestrictionContext,
    ShootingTargetRestrictionHookBinding,
    TargetRestriction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_enhancement_auras import friendly_unit_within_enhancement
from . import cankerblight, maggot_maws

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:enhancements"
DRONING_SHROUD_HOOK_ID = f"{source.DRONING_SHROUD_SOURCE_ID}:ranged-targeting"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        battle_shock_hook_bindings=(
            cankerblight.battle_shock_binding(),
            maggot_maws.battle_shock_binding(),
        ),
        mortal_wound_feel_no_pain_hook_bindings=(maggot_maws.damage_binding(),),
        shooting_target_restriction_hook_bindings=(
            ShootingTargetRestrictionHookBinding(
                hook_id=DRONING_SHROUD_HOOK_ID,
                source_id=source.DRONING_SHROUD_SOURCE_ID,
                handler=_droning_shroud,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=f"{source.FONT_OF_SPORES_SOURCE_ID}:armor-penetration",
                source_id=source.FONT_OF_SPORES_SOURCE_ID,
                handler=_font_of_spores,
            ),
        ),
    )


def _font_of_spores(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if (
        source.FONT_OF_SPORES_SOURCE_ID in profile.source_ids
        or not friendly_unit_within_enhancement(
            state=context.state,
            unit_instance_id=context.attacking_unit_instance_id,
            detachment_id=source.PLAGUE_LEGION,
            enhancement_id=source.FONT_OF_SPORES_ENHANCEMENT_ID,
            god_keyword="NURGLE",
        )
    ):
        return profile
    return replace(
        profile,
        armor_penetration=profile_with_delta(
            profile.armor_penetration, -1, source_id=source.FONT_OF_SPORES_SOURCE_ID
        ),
        source_ids=tuple(sorted((*profile.source_ids, source.FONT_OF_SPORES_SOURCE_ID))),
    )


def _droning_shroud(context: ShootingTargetRestrictionContext) -> TargetRestriction | None:
    if not friendly_unit_within_enhancement(
        state=context.state,
        unit_instance_id=context.target_unit_instance_id,
        detachment_id=source.PLAGUE_LEGION,
        enhancement_id=source.DRONING_SHROUD_ENHANCEMENT_ID,
        god_keyword="NURGLE",
    ):
        return None
    maximum = source.DRONING_SHROUD_MAXIMUM_TARGETING_RANGE
    if rules_units_within(
        context.state,
        context.attacking_unit_instance_id,
        context.target_unit_instance_id,
        maximum,
        attacker_model_instance_id=context.attacker_model_instance_id,
    ):
        return None
    return TargetRestriction(
        hook_id=DRONING_SHROUD_HOOK_ID,
        source_id=source.DRONING_SHROUD_SOURCE_ID,
        violation_code="droning_shroud_range",
        message=f'Droning Shroud requires the attacking model to be within {maximum:g}".',
        replay_payload={
            "target_unit_instance_id": context.target_unit_instance_id,
            "attacker_model_instance_id": context.attacker_model_instance_id,
            "maximum_range_inches": maximum,
        },
    )
