"""Catalogue auras that modify attack rolls for friendly units in range."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.battlefield_presence import rules_unit_has_placed_alive_model
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
    CatalogDatasheetClauseSource,
    rules_units_within,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.unit_state import BelowHalfStrengthContext
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleTargetKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import DICE_ROLL_MODIFIER_TEMPLATE_ID


@dataclass(frozen=True, slots=True)
class AttackRollAura:
    distance_inches: float
    faction_keyword: str
    excluded_target_keywords: tuple[str, ...]
    roll_type: str
    delta: int
    target_below_half_strength: bool


def attack_roll_aura(clause: RuleClause) -> AttackRollAura | None:
    if (
        not clause.is_supported
        or clause.template_id != DICE_ROLL_MODIFIER_TEMPLATE_ID
        or clause.trigger is not None
        or clause.duration is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.AURA_UNITS
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return None
    target = parameter_payload(clause.target.parameters)
    if set(target) != {"allegiance", "range_inches", "required_faction_keyword"}:
        return None
    distance = target["range_inches"]
    faction = target["required_faction_keyword"]
    if (
        target["allegiance"] != "friendly"
        or type(distance) not in {int, float}
        or not isinstance(distance, int | float)
        or distance <= 0
        or type(faction) is not str
        or not faction
    ):
        return None
    condition = clause.conditions[0]
    gate = parameter_payload(condition.parameters)
    excluded = gate.get("excluded_target_keywords")
    below_half = gate.get("target_below_half_strength")
    if (
        condition.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or set(gate) != {"excluded_target_keywords", "target_below_half_strength"}
        or not isinstance(excluded, tuple)
        or not all(type(k) is str and k for k in excluded)
        or type(below_half) is not bool
    ):
        return None
    effect = clause.effects[0]
    params = parameter_payload(effect.parameters)
    delta = params.get("delta")
    roll = params.get("roll_type")
    if (
        effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL
        or set(params) != {"attack_kind", "delta", "roll_type"}
        or params.get("attack_kind") != "melee"
        or type(roll) is not str
        or roll not in {"hit", "wound"}
        or type(delta) is not int
        or delta == 0
    ):
        return None
    return AttackRollAura(float(distance), faction, excluded, roll, delta, below_half)


def grouped_attack_roll_auras(
    sources: tuple[tuple[CatalogDatasheetClauseSource, AttackRollAura], ...],
) -> tuple[tuple[str, tuple[CatalogDatasheetClauseSource, ...], AttackRollAura], ...]:
    # A recipient can benefit from one instance of a given aura even in overlapping radii.
    grouped: dict[tuple[str, AttackRollAura], list[CatalogDatasheetClauseSource]] = {}
    for source, descriptor in sources:
        key = f"{source.rule_ir.source_id}:{source.player_id}:{source.clause.clause_id}"
        grouped.setdefault((key, descriptor), []).append(source)
    return tuple((key, tuple(copies), descriptor) for (key, descriptor), copies in grouped.items())


def attack_roll_aura_handler(
    sources: tuple[CatalogDatasheetClauseSource, ...],
    descriptor: AttackRollAura,
) -> Callable[[HitRollModifierContext | WoundRollModifierContext | WoundGatheringContext], int]:
    def handler(
        context: HitRollModifierContext | WoundRollModifierContext | WoundGatheringContext,
    ) -> int:
        if context.weapon_profile.range_profile.kind is not RangeProfileKind.MELEE:
            return 0
        state = context.state
        attacker = rules_unit_view_by_id(
            state=state, unit_instance_id=context.attacking_unit_instance_id
        )
        if (
            attacker.owner_player_id != sources[0].player_id
            or descriptor.faction_keyword not in attacker.faction_keywords
        ):
            return 0
        target = rules_unit_view_by_id(
            state=state, unit_instance_id=context.target_unit_instance_id
        )
        if set(descriptor.excluded_target_keywords).intersection(target.keywords):
            return 0
        if descriptor.target_below_half_strength:
            strength = BelowHalfStrengthContext.from_rules_unit(
                rules_unit=target,
                starting_strength=state.starting_strength_record_for_unit(target.unit_instance_id),
                current_model_ids=tuple(model.model_instance_id for model in target.alive_models()),
            )
            if not strength.is_below_half_strength:
                return 0
        for source in sources:
            emitter = rules_unit_view_by_id(
                state=state, unit_instance_id=source.unit.unit_instance_id
            )
            if rules_unit_has_placed_alive_model(
                state=state, rules_unit=emitter
            ) and rules_units_within(
                state,
                emitter.unit_instance_id,
                attacker.unit_instance_id,
                descriptor.distance_inches,
            ):
                return descriptor.delta
        return 0

    return handler


def hit_roll_aura_bindings(
    sources: tuple[tuple[CatalogDatasheetClauseSource, AttackRollAura], ...],
) -> tuple[HitRollModifierBinding, ...]:
    return tuple(
        HitRollModifierBinding(
            modifier_id=key,
            source_id=group[0].rule_ir.source_id,
            handler=attack_roll_aura_handler(group, descriptor),
        )
        for key, group, descriptor in grouped_attack_roll_auras(sources)
        if descriptor.roll_type == "hit"
    )


def wound_roll_aura_bindings(
    sources: tuple[tuple[CatalogDatasheetClauseSource, AttackRollAura], ...],
) -> tuple[WoundRollModifierBinding, ...]:
    bindings: list[WoundRollModifierBinding] = []
    for key, group, descriptor in grouped_attack_roll_auras(sources):
        if descriptor.roll_type != "wound":
            continue
        handler = attack_roll_aura_handler(group, descriptor)
        bindings.append(
            WoundRollModifierBinding(
                modifier_id=key,
                source_id=group[0].rule_ir.source_id,
                handler=handler,
                gathering_handler=handler,
            )
        )
    return tuple(bindings)
