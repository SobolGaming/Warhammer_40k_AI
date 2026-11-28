"""Materialize permanent, source-bound Core grants for declared leaders."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import cast

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.attached_unit_formation import AttachedUnitFormation
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleIR,
    RuleIRPayload,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)


@dataclass(frozen=True, slots=True)
class FormationCoreAbilityGrant:
    required_keyword: str
    required_faction_keyword: str
    ability_name: str
    parameter_tokens: tuple[str, ...]


def formation_core_ability_grant(clause: RuleClause) -> FormationCoreAbilityGrant | None:
    if (
        not clause.is_supported
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.SETUP
        or parameter_payload(clause.trigger.parameters)
        != {"timing_window": "declare_battle_formations", "subject": "attached_leader"}
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.PERMANENT
        or clause.duration.parameters
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return None
    condition = clause.conditions[0]
    gate = parameter_payload(condition.parameters)
    keyword = gate.get("required_keyword")
    faction = gate.get("required_faction_keyword")
    if (
        condition.kind is not RuleConditionKind.KEYWORD_GATE
        or type(keyword) is not str
        or not keyword
        or type(faction) is not str
        or not faction
        or gate
        != {
            "gate_subject": "bodyguard_unit",
            "required_keyword": keyword,
            "required_faction_keyword": faction,
        }
    ):
        return None
    effect = clause.effects[0]
    if effect.kind is not RuleEffectKind.GRANT_ABILITY:
        return None
    payload = parameter_payload(effect.parameters)
    if payload == {"ability": "deep_strike"}:
        return FormationCoreAbilityGrant(keyword, faction, "Deep Strike", ())
    distance = payload.get("distance_inches")
    if (
        type(distance) is int
        and distance > 0
        and payload
        == {
            "ability": "scouts",
            "distance_inches": distance,
        }
    ):
        return FormationCoreAbilityGrant(keyword, faction, "Scouts", (str(distance),))
    return None


def apply_formation_core_ability_grants(
    *, units: tuple[UnitInstance, ...], formations: tuple[AttachedUnitFormation, ...]
) -> tuple[UnitInstance, ...]:
    by_id = {unit.unit_instance_id: unit for unit in units}
    for formation in formations:
        bodyguard = by_id[formation.bodyguard_unit_instance_id]
        for leader_id in formation.leader_unit_instance_ids:
            leader = by_id[leader_id]
            if len(leader.own_models) != 1:
                continue
            abilities = [
                grant
                for descriptor in leader.datasheet_abilities
                if descriptor.support is CatalogAbilitySupport.GENERIC_RULE_IR
                for grant in _grants_for_bodyguard(descriptor, bodyguard)
            ]
            if abilities:
                by_id[leader_id] = replace(
                    leader, datasheet_abilities=(*leader.datasheet_abilities, *abilities)
                )
    return tuple(by_id[unit.unit_instance_id] for unit in units)


def _grants_for_bodyguard(
    descriptor: DatasheetAbilityDescriptor,
    bodyguard: UnitInstance,
) -> tuple[DatasheetAbilityDescriptor, ...]:
    if descriptor.rule_ir_payload is None:
        return ()
    rule = RuleIR.from_payload(cast(RuleIRPayload, descriptor.rule_ir_payload))
    grants: list[DatasheetAbilityDescriptor] = []
    for clause in rule.clauses:
        grant = formation_core_ability_grant(clause)
        if (
            grant is None
            or grant.required_keyword not in bodyguard.keywords
            or grant.required_faction_keyword not in bodyguard.faction_keywords
        ):
            continue
        grants.append(
            DatasheetAbilityDescriptor(
                ability_id=f"{descriptor.ability_id}:{clause.clause_id}",
                name=grant.ability_name,
                source_id=descriptor.source_id,
                support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                source_kind=CatalogAbilitySourceKind.CORE,
                effect_description=descriptor.effect_description,
                parameter_tokens=grant.parameter_tokens,
            )
        )
    return tuple(grants)
