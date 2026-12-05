"""Passive ability sources on the current components of an Attached unit."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.core_ability_state import CURRENT_RULES_UNIT_DEEP_STRIKE_SLOT
from warhammer40k_core.engine.effects import (
    GENERIC_RULE_EFFECT_KIND,
    EffectExpiration,
    PersistingEffect,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.rules_units import RulesUnitView
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRPayload,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)


def while_leading_effect_kind(clause: RuleClause) -> RuleEffectKind | None:
    if (
        not clause.is_supported
        or clause.template_id != "phase17n:while-leading-unit-effects"
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {"timing_window": "passive_query", "subject": "living_attached_leader"}
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.WHILE_CONDITION_TRUE
        or parameter_payload(clause.duration.parameters)
        != {"condition": "leading_with_a_bodyguard"}
        or not clause.effects
    ):
        return None
    kind = clause.effects[0].kind
    if (
        kind is RuleEffectKind.GRANT_ABILITY
        and len(clause.effects) == 1
        and (parameter_payload(clause.effects[0].parameters) == {"ability": "deep_strike"})
    ):
        return kind
    if kind is RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION and all(
        effect.kind is kind
        and parameter_payload(effect.parameters).get("permission")
        in {"move_through_models", "move_horizontally_through_terrain_features"}
        for effect in clause.effects
    ):
        return kind
    return None


def _leader_effects(
    unit: UnitInstance, kind: RuleEffectKind
) -> Iterator[tuple[str, str, RuleEffectSpec]]:
    for descriptor in unit.datasheet_abilities:
        if descriptor.support is not CatalogAbilitySupport.GENERIC_RULE_IR:
            continue
        if descriptor.rule_ir_payload is None:
            continue
        rule = RuleIR.from_payload(cast(RuleIRPayload, descriptor.rule_ir_payload))
        for clause in rule.clauses:
            if while_leading_effect_kind(clause) is kind:
                for index, effect in enumerate(clause.effects):
                    yield rule.source_id, f"{clause.clause_id}:{index}", effect


def components_have_deep_strike(
    *,
    units: tuple[UnitInstance, ...],
    leader_ids: tuple[str, ...],
    has_bodyguard: bool,
) -> bool:
    if any(
        source.slot_id == CURRENT_RULES_UNIT_DEEP_STRIKE_SLOT
        for unit in units
        for source in unit.core_keyword_sources
    ):
        return True
    return all(unit_has_deep_strike(unit) for unit in units) or (
        has_bodyguard
        and any(
            any(_leader_effects(unit, RuleEffectKind.GRANT_ABILITY))
            for unit in units
            if unit.unit_instance_id in leader_ids
        )
    )


def rules_unit_has_deep_strike(view: RulesUnitView) -> bool:
    return components_have_deep_strike(
        units=tuple(component.unit for component in view.living_components),
        leader_ids=tuple(
            component.unit.unit_instance_id
            for component in view.living_components
            if component.role == "leader"
        ),
        has_bodyguard=any(component.role == "bodyguard" for component in view.living_components),
    )


def leading_movement_permissions(
    view: RulesUnitView, *, phase: BattlePhaseKind
) -> tuple[PersistingEffect, ...]:
    if not view.is_attached_rules_unit or not any(
        component.role == "bodyguard" for component in view.living_components
    ):
        return ()
    # These values feed the existing movement effect consumers for a single
    # calculation. The attachment and its live components own their duration.
    return tuple(
        PersistingEffect(
            effect_id=f"attached-leader:{component.unit.unit_instance_id}:{source_id}:{clause_id}",
            source_rule_id=source_id,
            owner_player_id=view.owner_player_id,
            target_unit_instance_ids=(view.unit_instance_id,),
            started_phase=phase,
            started_battle_round=1,
            expiration=EffectExpiration.end_of_battle(),
            effect_payload=validate_json_value(
                {"effect_kind": GENERIC_RULE_EFFECT_KIND, "effect": effect.to_payload()}
            ),
        )
        for component in view.living_components
        if component.role == "leader"
        for source_id, clause_id, effect in _leader_effects(
            component.unit, RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION
        )
    )
