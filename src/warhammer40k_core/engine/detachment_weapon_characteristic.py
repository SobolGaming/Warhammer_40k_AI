"""Permanent weapon modifiers scoped to the attacking unit's selected detachment."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.engine.rule_ir_weapon_modifiers import (
    rule_ir_modified_weapon_profile,
    rule_ir_weapon_selector_applies,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.engine.unit_keyword_queries import (
    unit_has_faction_keyword,
)


def detachment_weapon_characteristic_binding(
    *,
    faction_id: str,
    faction_keyword: str,
    detachment_id: str,
    source_id: str,
    required_datasheet_source_id: str,
    weapon_scope: str,
    characteristic: Characteristic,
    delta: int,
) -> WeaponProfileModifierBinding:
    parameters = {
        "weapon_scope": weapon_scope,
        "characteristic": characteristic.value,
        "delta": delta,
    }
    modifier_id = f"{source_id}:weapon-profile"

    def apply(context: WeaponProfileModifierContext) -> WeaponProfile:
        profile = context.weapon_profile
        if not rule_ir_weapon_selector_applies(parameters=parameters, profile=profile):
            return profile
        unit = rules_unit_view_by_id(
            state=context.state, unit_instance_id=context.attacking_unit_instance_id
        )
        army = context.state.army_definition_for_player(unit.owner_player_id)
        if (
            army is None
            or army.detachment_selection.faction_id != faction_id
            or detachment_id not in army.detachment_selection.detachment_ids
            or not any(
                required_datasheet_source_id in component.unit.datasheet_source_ids
                and unit_has_faction_keyword(component.unit, faction_keyword)
                for component in unit.rules_present_components
            )
        ):
            return profile
        return rule_ir_modified_weapon_profile(
            parameters=parameters,
            profile=profile,
            source_id=source_id,
            modifier_id=modifier_id,
        )

    return WeaponProfileModifierBinding(
        modifier_id=modifier_id,
        source_id=source_id,
        handler=apply,
    )
