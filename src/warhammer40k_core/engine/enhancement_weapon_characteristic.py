"""Permanent weapon characteristic modifiers for an assigned Enhancement bearer."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_modified_weapon_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)


def enhancement_weapon_characteristic_binding(
    *,
    enhancement_id: str,
    source_id: str,
    range_kind: RangeProfileKind,
    characteristic_deltas: tuple[tuple[Characteristic, int], ...],
    excluded_keyword: WeaponKeyword | None = None,
) -> WeaponProfileModifierBinding:
    modifier_id = f"{source_id}:weapon-profile"

    def apply(context: WeaponProfileModifierContext) -> WeaponProfile:
        profile = context.weapon_profile
        if profile.range_profile.kind is not range_kind or (
            excluded_keyword is not None and excluded_keyword in profile.keywords
        ):
            return profile
        state = context.state
        if not any(
            assignment.enhancement_id == enhancement_id
            for army in state.army_definitions
            for assignment in army.enhancement_assignments
        ):
            return profile
        view = rules_unit_view_by_id(
            state=state, unit_instance_id=context.attacking_unit_instance_id
        )
        army = state.army_definition_for_player(view.owner_player_id)
        if army is None:
            raise GameLifecycleError("Enhancement weapon modifier requires a source army.")
        if context.attacker_model_instance_id not in assigned_enhancement_bearer_model_ids(
            army, enhancement_id=enhancement_id
        ):
            return profile

        for characteristic, delta in characteristic_deltas:
            profile = rule_ir_modified_weapon_profile(
                parameters={"characteristic": characteristic.value, "delta": delta},
                profile=profile,
                source_id=source_id,
                modifier_id=f"{modifier_id}:{characteristic.value}",
            )
        return profile

    return WeaponProfileModifierBinding(modifier_id=modifier_id, source_id=source_id, handler=apply)
