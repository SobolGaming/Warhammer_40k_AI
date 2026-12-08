from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.profile_modifiers import profile_with_delta
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

from .infernal_puppeteer import shooting_hook_binding

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:scintillating_legion:enhancements"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        shooting_unit_selected_hook_bindings=(shooting_hook_binding(),),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=f"{source.NEVERBLADE_SOURCE_ID}:melee-profile",
                source_id=source.NEVERBLADE_SOURCE_ID,
                handler=_neverblade_weapon,
            ),
        ),
        hit_roll_modifier_bindings=(
            HitRollModifierBinding(
                modifier_id=f"{source.NEVERBLADE_SOURCE_ID}:hit-roll",
                source_id=source.NEVERBLADE_SOURCE_ID,
                handler=_neverblade_hit,
            ),
        ),
    )


def _neverblade_applies(
    state: GameState,
    *,
    weapon_profile: WeaponProfile,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str,
) -> bool:
    if weapon_profile.range_profile.kind is not RangeProfileKind.MELEE:
        return False
    unit = rules_unit_view_by_id(state=state, unit_instance_id=attacking_unit_instance_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    if army is None or source.SCINTILLATING_LEGION not in army.detachment_selection.detachment_ids:
        return False
    if attacker_model_instance_id not in assigned_enhancement_bearer_model_ids(
        army, enhancement_id=source.NEVERBLADE_ENHANCEMENT_ID
    ):
        return False
    bearer = unit.model_by_id(attacker_model_instance_id)
    return source.LEGIONES_DAEMONICA in bearer.faction_keywords and {
        "TZEENTCH",
        "MONSTER",
    }.issubset(bearer.keywords)


def _neverblade_weapon(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if source.NEVERBLADE_SOURCE_ID in profile.source_ids or not _neverblade_applies(
        context.state,
        weapon_profile=profile,
        attacking_unit_instance_id=context.attacking_unit_instance_id,
        attacker_model_instance_id=context.attacker_model_instance_id,
    ):
        return profile
    attack_modifier = ModifierTerm(ModifierOperation.ADD, 1).bind(
        modifier_id=f"{source.NEVERBLADE_SOURCE_ID}:attacks",
        source_id=source.NEVERBLADE_SOURCE_ID,
        characteristic=Characteristic.ATTACKS,
    )
    return replace(
        profile,
        attack_profile=profile.attack_profile.with_modifier(attack_modifier),
        strength=profile_with_delta(profile.strength, 2, source_id=source.NEVERBLADE_SOURCE_ID),
        armor_penetration=profile_with_delta(
            profile.armor_penetration, -1, source_id=source.NEVERBLADE_SOURCE_ID
        ),
        source_ids=tuple(sorted((*profile.source_ids, source.NEVERBLADE_SOURCE_ID))),
    )


def _neverblade_hit(context: HitRollModifierContext) -> int:
    return int(
        _neverblade_applies(
            context.state,
            weapon_profile=context.weapon_profile,
            attacking_unit_instance_id=context.attacking_unit_instance_id,
            attacker_model_instance_id=context.attacker_model_instance_id,
        )
    )
