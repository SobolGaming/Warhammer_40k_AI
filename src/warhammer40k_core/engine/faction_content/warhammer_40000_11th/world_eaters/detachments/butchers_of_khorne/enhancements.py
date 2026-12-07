"""Runtime bindings for the Butchers of Khorne Upgrades."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.enhancement_bearers import enhancement_bearer_unit
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_modified_weapon_profile
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    ObjectiveControlModifierBinding,
    ObjectiveControlModifierContext,
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:enhancements"
GORE_STAINED_VETERANS_EFFECT_ID = f"{source.GORE_STAINED_VETERANS_SOURCE_ID}:weapon-profile"
SANCTIFIED_IN_SLAUGHTER_EFFECT_ID = f"{source.SANCTIFIED_IN_SLAUGHTER_SOURCE_ID}:objective-control"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        objective_control_modifier_bindings=(
            ObjectiveControlModifierBinding(
                modifier_id=SANCTIFIED_IN_SLAUGHTER_EFFECT_ID,
                source_id=source.SANCTIFIED_IN_SLAUGHTER_SOURCE_ID,
                handler=_sanctified_in_slaughter,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=GORE_STAINED_VETERANS_EFFECT_ID,
                source_id=source.GORE_STAINED_VETERANS_SOURCE_ID,
                handler=_gore_stained_veterans,
            ),
        ),
    )


def _sanctified_in_slaughter(
    context: ObjectiveControlModifierContext,
) -> tuple[ModifierTerm, ...]:
    if not _unit_has_upgrade(
        state=context.state,
        unit_instance_id=context.unit_instance_id,
        upgrade_id=source.SANCTIFIED_IN_SLAUGHTER_ID,
    ):
        return ()
    return (ModifierTerm(ModifierOperation.ADD, source.SANCTIFIED_IN_SLAUGHTER_OC_DELTA),)


def _gore_stained_veterans(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if profile.range_profile.kind is not RangeProfileKind.MELEE or not _unit_has_upgrade(
        state=context.state,
        unit_instance_id=context.attacking_unit_instance_id,
        upgrade_id=source.GORE_STAINED_VETERANS_ID,
    ):
        return profile
    return rule_ir_modified_weapon_profile(
        parameters={
            "characteristic": Characteristic.WEAPON_SKILL.value,
            "delta": source.GORE_STAINED_VETERANS_SKILL_DELTA,
        },
        profile=profile,
        source_id=source.GORE_STAINED_VETERANS_SOURCE_ID,
        modifier_id=GORE_STAINED_VETERANS_EFFECT_ID,
    )


def _unit_has_upgrade(*, state: GameState, unit_instance_id: str, upgrade_id: str) -> bool:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    if army is None:
        raise GameLifecycleError("Squad Upgrade requires an owning army.")
    present_component_ids = {row.unit.unit_instance_id for row in unit.rules_present_components}
    return any(
        assignment.enhancement_id == upgrade_id
        and enhancement_bearer_unit(army, assignment=assignment).unit_instance_id
        in present_component_ids
        for assignment in army.enhancement_assignments
    )
