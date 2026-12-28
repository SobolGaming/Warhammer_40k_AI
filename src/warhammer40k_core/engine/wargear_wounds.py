"""Initialize Wounds from unconditional physical equipment at construction only."""

from dataclasses import replace
from typing import cast

from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.core.modifiers import (
    Modifier,
    ModifierOperation,
    ModifierScope,
    ModifierTiming,
)
from warhammer40k_core.core.profile_modifier_trace import CharacteristicModifierTrace
from warhammer40k_core.engine.unit_factory import ModelInstance, UnitFactoryError
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleIR,
    RuleIRPayload,
    RuleTargetKind,
    parameter_payload,
)


def _wounds_modifier(ability: DatasheetAbilityDescriptor) -> Modifier | None:
    if ability.rule_ir_payload is None:
        raise UnitFactoryError("Generic wargear ability lacks RuleIR.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, ability.rule_ir_payload))
    for clause in rule.clauses:
        for effect in clause.effects:
            if effect.kind not in (
                RuleEffectKind.SET_CHARACTERISTIC,
                RuleEffectKind.MODIFY_CHARACTERISTIC,
            ):
                continue
            params = parameter_payload(effect.parameters)
            if params.get("characteristic") != Characteristic.WOUNDS.value:
                continue
            if (
                not rule.is_supported
                or rule.source_id != ability.source_id
                or len(rule.clauses) != 1
                or len(clause.effects) != 1
                or clause.trigger is not None
                or clause.conditions
                or clause.duration is not None
                or clause.target is None
                or clause.target.kind is not RuleTargetKind.THIS_MODEL
                or clause.target.parameters
            ):
                raise UnitFactoryError("Unsupported wargear Wounds replacement.")
            if effect.kind is RuleEffectKind.SET_CHARACTERISTIC:
                value = params.get("value")
                if (
                    set(params) != {"characteristic", "value"}
                    or not isinstance(value, str)
                    or not value.isascii()
                    or not value.isdecimal()
                    or int(value) <= 0
                ):
                    raise UnitFactoryError("Unsupported wargear Wounds replacement.")
                operand = int(value)
                timing, operation = ModifierTiming.BASE, ModifierOperation.SET
            else:
                delta = params.get("delta")
                if (
                    set(params) != {"characteristic", "delta"}
                    or type(delta) is not int
                    or delta <= 0
                ):
                    raise UnitFactoryError("Unsupported wargear Wounds addition.")
                operand = delta
                timing, operation = ModifierTiming.ADDITIVE, ModifierOperation.ADD
            return Modifier(
                modifier_id=clause.clause_id,
                source_id=ability.source_id,
                scope=ModifierScope.for_characteristics((Characteristic.WOUNDS,)),
                timing=timing,
                operation=operation,
                operand=operand,
            )
    return None


def initialize_wargear_wounds(
    models: tuple[ModelInstance, ...], abilities: tuple[DatasheetAbilityDescriptor, ...]
) -> tuple[ModelInstance, ...]:
    changes: dict[str, list[Modifier]] = {}
    seen: set[str] = set()
    for ability in abilities:
        gear = ability.source_wargear_id
        if (
            ability.source_kind is not CatalogAbilitySourceKind.WARGEAR
            or ability.support is not CatalogAbilitySupport.GENERIC_RULE_IR
            or gear is None
            or not any(gear in m.wargear_ids for m in models)
        ):
            continue
        modifier = _wounds_modifier(ability)
        if modifier is None:
            continue
        if gear in seen:
            raise UnitFactoryError("Overlapping physical Wounds declarations.")
        seen.add(gear)
        for model in models:
            count = model.wargear_ids.count(gear)
            if count == 0:
                continue
            slots = changes.setdefault(model.model_instance_id, [])
            if modifier.operation is ModifierOperation.SET:
                if count != 1 or any(m.operation is ModifierOperation.SET for m in slots):
                    raise UnitFactoryError("Overlapping physical Wounds replacements.")
                slots.append(modifier)
            else:
                slots.extend(
                    replace(modifier, modifier_id=f"{modifier.modifier_id}:copy:{i}")
                    for i in range(1, count + 1)
                )
    if not changes:
        return models
    return tuple(
        _initialize(m, tuple(changes[m.model_instance_id])) if m.model_instance_id in changes else m
        for m in models
    )


def _initialize(model: ModelInstance, modifiers: tuple[Modifier, ...]) -> ModelInstance:
    original = model.characteristic(Characteristic.WOUNDS)
    if (
        not isinstance(original, CharacteristicValue)
        or original != CharacteristicValue.from_raw(Characteristic.WOUNDS, original.raw)
        or model.starting_wounds != original.raw
        or model.wounds_remaining != original.raw
    ):
        raise UnitFactoryError("Wargear Wounds requires pristine fixed health.")
    value = CharacteristicModifierTrace(Characteristic.WOUNDS, original.raw, modifiers).value()
    return replace(
        model,
        characteristics=tuple(
            value if x.characteristic is Characteristic.WOUNDS else x for x in model.characteristics
        ),
        starting_wounds=value.final,
        wounds_remaining=value.final,
    )
