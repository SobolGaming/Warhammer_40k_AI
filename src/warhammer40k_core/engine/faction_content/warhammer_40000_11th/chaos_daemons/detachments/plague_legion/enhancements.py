from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.profile_modifiers import profile_with_delta
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_enhancement_auras import friendly_unit_within_enhancement

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:plague_legion:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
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
