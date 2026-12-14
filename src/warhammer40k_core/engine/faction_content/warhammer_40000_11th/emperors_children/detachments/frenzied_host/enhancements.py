"""Euphoric Crown is bearer only. Howling Plate follows the living bearer's unit."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.enhancement_bearers import living_rules_unit_enhancement_ids
from warhammer40k_core.engine.enhancement_weapon_characteristic import (
    enhancement_weapon_characteristic_binding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_modified_weapon_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)

PREFIX = "40k-app-v1008:emperors-children:frenzied-host"
PLATE = f"{PREFIX}:howling-plate"
CROWN = f"{PREFIX}:euphoric-crown"

CONTRIBUTION_ID = f"{PREFIX}:enhancements"


def howling_plate(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if profile.range_profile.kind is not RangeProfileKind.DISTANCE:
        return profile
    unit = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    if "howling-plate" not in living_rules_unit_enhancement_ids(state=context.state, unit=unit):
        return profile
    return rule_ir_modified_weapon_profile(
        parameters={"characteristic": Characteristic.ARMOR_PENETRATION.value, "delta": -1},
        profile=profile,
        source_id=PLATE,
        modifier_id=PLATE,
    )


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        weapon_profile_modifier_bindings=(
            enhancement_weapon_characteristic_binding(
                enhancement_id="euphoric-crown",
                source_id=CROWN,
                range_kind=RangeProfileKind.MELEE,
                characteristic_deltas=((Characteristic.STRENGTH, 1),),
            ),
            WeaponProfileModifierBinding(modifier_id=PLATE, source_id=PLATE, handler=howling_plate),
        ),
    )
