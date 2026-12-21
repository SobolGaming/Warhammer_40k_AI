from __future__ import annotations

from collections.abc import Callable

from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
    CatalogDatasheetClauseSource,
    current_source_model_ids,
)
from warhammer40k_core.engine.catalog_datasheet_rule_descriptors import (
    CatalogChargedMeleeWeaponCharacteristicAuraDescriptor,
)
from warhammer40k_core.engine.fights_first import (
    CHARGE_FIGHTS_FIRST_EFFECT_KIND,
    FightsFirstRegistry,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_aura_resolution import aura_affected_unit_ids
from warhammer40k_core.engine.rule_ir_weapon_modifiers import (
    rule_ir_modified_weapon_profile,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.rule_ir import (
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleTargetKind,
    parameter_payload,
)


def charged_melee_weapon_characteristic_aura_binding(
    source: CatalogDatasheetClauseSource,
    descriptor: CatalogChargedMeleeWeaponCharacteristicAuraDescriptor,
) -> WeaponProfileModifierBinding:
    return WeaponProfileModifierBinding(
        modifier_id=f"{source.binding_id}:charged-melee-weapon-characteristic-aura",
        source_id=source.rule_ir.source_id,
        handler=_charged_melee_weapon_characteristic_aura_handler(source, descriptor),
    )


def _charged_melee_weapon_characteristic_aura_handler(
    source: CatalogDatasheetClauseSource,
    descriptor: CatalogChargedMeleeWeaponCharacteristicAuraDescriptor,
) -> Callable[[WeaponProfileModifierContext], WeaponProfile]:
    def handler(context: WeaponProfileModifierContext) -> WeaponProfile:
        if type(context.state) is not GameState:
            raise GameLifecycleError("Catalog weapon aura requires GameState.")
        aura_rule_source_id = source.rule_ir.source_id
        if aura_rule_source_id in context.weapon_profile.source_ids:
            return context.weapon_profile
        source_model_ids = current_source_model_ids(state=context.state, source=source)
        if not source_model_ids:
            return context.weapon_profile
        if len(source_model_ids) != 1:
            raise GameLifecycleError(
                "Catalog this-model weapon aura requires exactly one current source model."
            )
        attacking_rules_unit = rules_unit_view_by_id(
            state=context.state,
            unit_instance_id=context.attacking_unit_instance_id,
        )
        if attacking_rules_unit.unit_instance_id not in aura_affected_unit_ids(
            clause=source.clause,
            state=context.state,
            source_unit_instance_id=source.unit.unit_instance_id,
            source_model_instance_id=source_model_ids[0],
        ):
            return context.weapon_profile
        if not _rules_unit_charged_this_turn(
            state=context.state,
            unit_instance_id=attacking_rules_unit.unit_instance_id,
        ):
            return context.weapon_profile
        effect_parameters = parameter_payload(source.clause.effects[0].parameters)
        if (
            effect_parameters.get("characteristic") != descriptor.characteristic.value
            or effect_parameters.get("delta") != descriptor.delta
        ):
            raise GameLifecycleError("Catalog weapon aura descriptor drifted.")
        return rule_ir_modified_weapon_profile(
            parameters=effect_parameters,
            profile=context.weapon_profile,
            source_id=aura_rule_source_id,
            modifier_id=f"{source.binding_id}:skill",
        )

    return handler


def _rules_unit_charged_this_turn(*, state: GameState, unit_instance_id: str) -> bool:
    return FightsFirstRegistry.from_state(state).has_unit_lineage(
        state=state,
        unit_instance_id=unit_instance_id,
        effect_kind=CHARGE_FIGHTS_FIRST_EFFECT_KIND,
    )


def rage_embodied_aura_binding(
    source: CatalogDatasheetClauseSource,
) -> WeaponProfileModifierBinding | None:
    clause = source.clause
    if clause.template_id != "phase17p:unconditional-blood-legions-melee-attacks-aura":
        return None
    target = clause.target
    if (
        source.record.datasheet_id != "000004104"
        or source.record.definition.ability_id != "000004104:rage-embodied"
        or source.rule_ir.source_id != "faction-app:blood-legions:datasheet:skarbrand"
        or clause.trigger is not None
        or target is None
        or target.kind is not RuleTargetKind.AURA_UNITS
        or parameter_payload(target.parameters)
        != {"allegiance": "friendly", "include_source_unit": True}
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or clause.duration.parameters
        or tuple(condition.kind for condition in clause.conditions)
        != (
            RuleConditionKind.AURA,
            RuleConditionKind.DISTANCE_PREDICATE,
            RuleConditionKind.KEYWORD_GATE,
        )
        or len(clause.effects) != 1
    ):
        raise GameLifecycleError("Invalid December Blood Legions Rage Embodied Aura.")
    aura, distance, keyword = clause.conditions
    effect = clause.effects[0]
    parameters = parameter_payload(effect.parameters)
    if (
        aura.parameters
        or parameter_payload(distance.parameters)
        != {
            "distance_inches": 6,
            "object_kind": "unit",
            "object_reference": "this_model",
            "predicate": "within",
        }
        or parameter_payload(keyword.parameters) != {"required_keyword": "BLOOD_LEGIONS"}
        or effect.kind is not RuleEffectKind.MODIFY_CHARACTERISTIC
        or parameters != {"characteristic": "attacks", "delta": 1, "weapon_scope": "melee"}
    ):
        raise GameLifecycleError("December Blood Legions Rage Embodied Aura semantics drifted.")

    # The damaged +2 uses the same card source, but is an independent modifier.
    modifier_id = "000004104:rage-embodied:aura"

    def handler(context: WeaponProfileModifierContext) -> WeaponProfile:
        profile = context.weapon_profile
        if profile.range_profile.kind is not RangeProfileKind.MELEE or any(
            modifier.modifier_id == modifier_id for modifier in profile.attack_profile.modifiers
        ):
            return profile
        model_ids = current_source_model_ids(state=context.state, source=source)
        if not model_ids:
            return profile
        (model_id,) = model_ids
        attacking_rules_unit = rules_unit_view_by_id(
            state=context.state, unit_instance_id=context.attacking_unit_instance_id
        )
        if attacking_rules_unit.unit_instance_id not in aura_affected_unit_ids(
            clause=clause,
            state=context.state,
            source_unit_instance_id=source.unit.unit_instance_id,
            source_model_instance_id=model_id,
            target_unit_instance_id=attacking_rules_unit.unit_instance_id,
        ):
            return profile
        return rule_ir_modified_weapon_profile(
            parameters=parameters,
            profile=profile,
            source_id=source.rule_ir.source_id,
            modifier_id=modifier_id,
        )

    return WeaponProfileModifierBinding(
        modifier_id=f"{source.binding_id}:rage-embodied-aura",
        source_id=source.rule_ir.source_id,
        handler=handler,
    )
