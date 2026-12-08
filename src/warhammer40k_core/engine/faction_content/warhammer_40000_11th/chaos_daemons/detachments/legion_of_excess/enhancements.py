from __future__ import annotations

from warhammer40k_core.core.weapon_profiles import RangeProfileKind
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_enhancement_auras import friendly_unit_within_enhancement
from . import avatar_of_perfection
from .soul_glutton import fight_end_binding

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:legion_of_excess:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        event_subscriptions=(avatar_of_perfection.SUBSCRIPTION,),
        event_handler_bindings=(avatar_of_perfection.binding(),),
        fight_phase_end_hook_bindings=(fight_end_binding(),),
        hit_roll_modifier_bindings=(
            HitRollModifierBinding(
                modifier_id=f"{source.DREAMING_CROWN_SOURCE_ID}:hit-roll",
                source_id=source.DREAMING_CROWN_SOURCE_ID,
                handler=_dreaming_crown,
            ),
        ),
        wound_roll_modifier_bindings=(
            WoundRollModifierBinding(
                modifier_id=f"{source.FALSE_MAJESTY_SOURCE_ID}:wound-roll",
                source_id=source.FALSE_MAJESTY_SOURCE_ID,
                handler=_false_majesty,
            ),
        ),
    )


def _dreaming_crown(context: HitRollModifierContext) -> int:
    return _melee_aura_modifier(context, source.DREAMING_CROWN_ENHANCEMENT_ID)


def _false_majesty(context: WoundRollModifierContext) -> int:
    return _melee_aura_modifier(context, source.FALSE_MAJESTY_ENHANCEMENT_ID)


def _melee_aura_modifier(
    context: HitRollModifierContext | WoundRollModifierContext, enhancement_id: str
) -> int:
    return int(
        context.weapon_profile.range_profile.kind is RangeProfileKind.MELEE
        and friendly_unit_within_enhancement(
            state=context.state,
            unit_instance_id=context.attacking_unit_instance_id,
            detachment_id=source.LEGION_OF_EXCESS,
            enhancement_id=enhancement_id,
            god_keyword="SLAANESH",
            excludes_monsters=True,
        )
    )
