"""Bind the reviewed December Prince of Slaanesh paragraph at the catalog boundary."""

from dataclasses import replace
from typing import cast

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetDefinition,
)
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)
from warhammer40k_core.rules.source_packages.artifact_loader import SourcePackageArtifactError


def bind_prince(sheet: DatasheetDefinition) -> DatasheetDefinition:
    (ability,) = (a for a in sheet.abilities if a.ability_id == "000001649:prince-of-slaanesh")
    source = "40k-app:v1008:chaos-daemons:syllesske:000001649:prince-of-slaanesh"
    text = ability.effect_description
    if (
        ability.source_id != source
        or ability.support is not CatalogAbilitySupport.DESCRIPTOR_ONLY
        or ability.rule_ir_payload is not None
        or text
        != "While this model is leading a unit, each time a model in that unit "
        "makes a melee attack, a successful unmodified Wound roll of 5+ scores a Critical Wound."
    ):
        raise SourcePackageArtifactError("Unexpected December Prince of Slaanesh source.")
    span = TextSpan(text, 0, len(text))
    clause = RuleClause(
        clause_id=f"{source}:clause:001",
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.DICE_ROLL, span, parameters_from_pairs((("roll_type", "wound"),))
        ),
        conditions=(
            RuleCondition(
                RuleConditionKind.TARGET_CONSTRAINT,
                span,
                parameters_from_pairs((("relationship", "this_model_leading_unit"),)),
            ),
        ),
        target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.SET_CONTEXTUAL_STATUS,
                span,
                parameters_from_pairs(
                    (
                        ("status", "successful_critical_wound_threshold"),
                        ("weapon_scope", "melee"),
                        ("attack_role", "attacker"),
                        ("roll_type", "wound"),
                        ("critical_threshold", 5),
                    )
                ),
            ),
        ),
    )
    ir = RuleIR(
        rule_id=f"{source}:rule-ir",
        source_id=source,
        normalized_text=text,
        parser_version="december-leading-critical-wounds-v1",
        clauses=(clause,),
    )
    bound = replace(
        ability,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )
    return replace(sheet, abilities=tuple(bound if a is ability else a for a in sheet.abilities))
