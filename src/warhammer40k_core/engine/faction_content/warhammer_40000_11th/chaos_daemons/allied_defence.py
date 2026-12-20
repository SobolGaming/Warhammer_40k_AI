"""Source-owned armour benefit for the December Guardsmen reference squad."""

from functools import cache

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.objective_geometry import measure_rules_unit_to_objective
from warhammer40k_core.engine.objective_geometry_sources import mission_objective_geometries
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    SaveOptionModifierBinding,
    SaveOptionModifierContext,
)
from warhammer40k_core.engine.save_modifier_operations import save_option_with_characteristic_terms
from warhammer40k_core.engine.saves import SaveKind, SaveOption
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import shadow_legion_allies_v1008

_SHEET = "csm-v1008:traitor-guardsmen-squad"
_SOURCE = "40k-app:v1008:chaos-space-marines:traitor-guardsmen-squad"
_DEFENCE = _SHEET + ":twisted-defence-force"


@cache
def _authority() -> DatasheetAbilityDescriptor:
    (row,) = tuple(
        a
        for component in shadow_legion_allies_v1008.assemblies().allies
        if component.sheet.datasheet_id == _SHEET
        for a in component.sheet.abilities
        if a.ability_id == _DEFENCE and a.source_id == _SOURCE
    )
    return row


def _defend(context: SaveOptionModifierContext) -> tuple[SaveOption, ...]:
    profile = context.weapon_profile
    state = context.state
    options = context.save_options
    if (
        not options
        or profile is None
        or profile.range_profile.kind is not RangeProfileKind.DISTANCE
        or state.battlefield_state is None
        or state.mission_setup is None
    ):
        return options
    view = rules_unit_view_by_id(state=state, unit_instance_id=context.target_unit_instance_id)
    for component in view.rules_present_components:
        owner = component.unit
        if owner.datasheet_id != _SHEET:
            continue
        if tuple(a for a in owner.datasheet_abilities if a.ability_id == _DEFENCE) != (
            _authority(),
        ):
            raise GameLifecycleError("Twisted Defence Force descriptor drift.")
        if active_ability_model_ids_for_unit(state=state, unit=owner):
            break
    else:
        return options
    if context.allocated_model_instance_id not in {
        m.model_instance_id for m in view.alive_models()
    }:
        return options
    scenario = battlefield_scenario_for_state(state=state)
    if not any(
        m.within_control_range
        for objective in mission_objective_geometries(state)
        for m in measure_rules_unit_to_objective(
            scenario=scenario, rules_unit=view, objective=objective
        )
    ):
        return options
    return tuple(
        save_option_with_characteristic_terms(
            option,
            characteristic=Characteristic.SAVE,
            terms=(ModifierTerm(ModifierOperation.ADD, -1),),
            source_id=_SOURCE,
            modifier_id=_DEFENCE,
        )
        if option.save_kind is SaveKind.ARMOUR
        else option
        for option in options
    )


def defence_binding() -> SaveOptionModifierBinding:
    return SaveOptionModifierBinding(
        modifier_id=_DEFENCE,
        source_id=_SOURCE,
        handler=_defend,
        gathering_dependency=AttackGatheringDependency.ATTACK_KIND_AND_TARGET,
        gathering_modified_characteristics=(Characteristic.SAVE,),
    )
