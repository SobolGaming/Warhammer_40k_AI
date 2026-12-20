"""Devoted to Destruction for the December World Eaters Helbrute."""

from dataclasses import replace

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.fight_on_death import model_has_fight_action_authority
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_helbrute_v1008 as source,
)

ABILITY_ID = source.UNIT + ":devoted-to-destruction"
_MODIFIER = ModifierTerm(ModifierOperation.ADD, 2).bind(
    modifier_id=ABILITY_ID + ":attacks",
    source_id=ABILITY_ID,
    characteristic=Characteristic.ATTACKS,
)
_REPLACEMENTS = (source.FIST, source.HAMMER, source.SCOURGE)


def _eligible(unit: UnitInstance) -> bool:
    if (
        unit.datasheet_id != source.UNIT
        or source.SHEET not in unit.datasheet_source_ids
        or len(unit.own_models) != 1
        or not any(
            ability.ability_id == ABILITY_ID and ability.source_id == source.SHEET
            for ability in unit.datasheet_abilities
        )
    ):
        return False
    (model,) = unit.own_models
    # Wargear IDs repeat for separate physical copies, including two fists.
    return (
        model.model_profile_id == source.UNIT + ":helbrute"
        and "WORLD EATERS" in model.faction_keywords
        and source.UNIT + ":close-combat-weapon" in model.wargear_ids
        and sum(key in _REPLACEMENTS for key in model.wargear_ids) == 2
    )


def bindings(armies: tuple[ArmyDefinition, ...]) -> tuple[WeaponProfileModifierBinding, ...]:
    if not any(
        army.detachment_selection.faction_id == "world-eaters" and _eligible(unit)
        for army in armies
        for unit in army.units
    ):
        return ()
    return (
        WeaponProfileModifierBinding(
            modifier_id=_MODIFIER.modifier_id,
            source_id=ABILITY_ID,
            handler=_modify,
        ),
    )


def _modify(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if (
        profile.range_profile.kind is not RangeProfileKind.MELEE
        or source.SHEET not in profile.source_ids
        or ABILITY_ID in profile.source_ids
    ):
        return profile
    view = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    army = context.state.army_definition_for_player(view.owner_player_id)
    if army is None or army.detachment_selection.faction_id != "world-eaters":
        return profile
    for component in view.rules_present_components:
        unit = component.unit
        if not _eligible(unit):
            continue
        (model,) = unit.own_models
        if model.model_instance_id != context.attacker_model_instance_id:
            continue
        # Physical retention alone does not permit a destroyed model to Fight.
        if not model.is_alive and (
            context.source_phase is not BattlePhase.FIGHT
            or context.state.current_battle_phase is not BattlePhase.FIGHT
            or not model_has_fight_action_authority(
                state=context.state, model_instance_id=model.model_instance_id
            )
        ):
            continue
        if any(
            key in _REPLACEMENTS and profile.profile_id == key + ":standard"
            for key in model.wargear_ids
        ):
            return replace(
                profile,
                attack_profile=profile.attack_profile.with_modifier(_MODIFIER),
                source_ids=tuple(sorted((*profile.source_ids, ABILITY_ID))),
            )
    return profile
