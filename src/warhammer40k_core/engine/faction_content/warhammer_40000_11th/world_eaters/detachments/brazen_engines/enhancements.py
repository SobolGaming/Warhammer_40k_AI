"""Runtime bindings for the Brazen Engines Upgrades."""

from warhammer40k_core.core.weapon_profiles import WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementUnitKeywordGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.fight_on_death import model_has_fight_action_authority
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_ability_granted_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:brazen_engines:enhancements"
MURDER_FORGED_ENTITY_EFFECT_ID = f"{source.MURDER_FORGED_ENTITY_SOURCE_ID}:keyword"
TALONS_OF_BUTCHERY_EFFECT_ID = f"{source.TALONS_OF_BUTCHERY_SOURCE_ID}:weapon-profile"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=MURDER_FORGED_ENTITY_EFFECT_ID,
                source_id=source.MURDER_FORGED_ENTITY_SOURCE_ID,
                enhancement_id=source.MURDER_FORGED_ENTITY_ID,
                handler=_daemon_keyword,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=TALONS_OF_BUTCHERY_EFFECT_ID,
                source_id=source.TALONS_OF_BUTCHERY_SOURCE_ID,
                handler=_talons_of_butchery,
            ),
        ),
    )


def _daemon_keyword(context: EnhancementEffectContext) -> tuple[EnhancementUnitKeywordGrant, ...]:
    return (
        EnhancementUnitKeywordGrant(
            effect_id=MURDER_FORGED_ENTITY_EFFECT_ID,
            source_id=source.MURDER_FORGED_ENTITY_SOURCE_ID,
            enhancement_id=source.MURDER_FORGED_ENTITY_ID,
            target_unit_instance_id=context.target_unit.unit_instance_id,
            keyword=source.DAEMON,
        ),
    )


def _talons_of_butchery(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if profile.profile_id != source.MAULERFIEND_FISTS_PROFILE_ID:
        return profile
    unit = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    army = context.state.army_definition_for_player(unit.owner_player_id)
    if army is None:
        raise GameLifecycleError("Talons of Butchery requires an owning army.")
    model_id = context.attacker_model_instance_id
    if model_id not in assigned_enhancement_bearer_model_ids(
        army, enhancement_id=source.TALONS_OF_BUTCHERY_ID
    ):
        return profile
    bearer = unit.component_unit_for_model(model_id).own_model_by_id(model_id)
    if not bearer.is_alive and (
        context.source_phase is not BattlePhase.FIGHT
        or model_id not in unit.retained_model_ids
        or not model_has_fight_action_authority(state=context.state, model_instance_id=model_id)
    ):
        return profile
    return rule_ir_weapon_ability_granted_profile(
        parameters={
            "weapon_ability": WeaponKeyword.CLEAVE.value,
            "weapon_ability_value": source.TALONS_OF_BUTCHERY_CLEAVE,
        },
        profile=profile,
        source_id=source.TALONS_OF_BUTCHERY_SOURCE_ID,
        source_instance_id=f"{TALONS_OF_BUTCHERY_EFFECT_ID}:{context.attacker_model_instance_id}",
    )
