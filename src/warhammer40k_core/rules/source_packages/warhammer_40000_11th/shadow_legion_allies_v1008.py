"""Exact December reference assemblies for the non-Sorcerer CSM Thralls.

The audit authenticates the source paragraphs for the timed stock abilities.
Optional gear includes combi-weapons, paired accursed weapons, fists and Legionary exchanges.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import cache
from hashlib import sha256
from typing import cast

from warhammer40k_core.core.attachment_eligibility import AttachmentEligibility
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
)
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.model_keywords import ModelKeywordAssignment
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.fight_start_battle_shock_parser import (
    FIGHT_START_BATTLE_SHOCK_TARGET,
    FIGHT_START_BATTLE_SHOCK_TEMPLATE,
    FIGHT_START_BATTLE_SHOCK_TRIGGER,
)
from warhammer40k_core.rules.mfm_source import MfmUnitRecord
from warhammer40k_core.rules.objective_retention_source import command_end_objective_retention_ir
from warhammer40k_core.rules.parsed_tokens import TextSpan, parse_normalized_tokens
from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)
from warhammer40k_core.rules.rule_templates import OUT_OF_PHASE_ACTION_TEMPLATE_ID
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_sources_v1008 as sources

AUDIT_ID = "december-v1008-shadow-legion-csm-2026-12-17"
_DIGEST = "262ba59668baf9f47a8e541ea44cf7dfb6d10889a545ac4a0390f73a726261b7"


@dataclass(frozen=True, slots=True)
class Ally:
    sheet: DatasheetDefinition
    cost: MfmUnitRecord
    wargear: tuple[Wargear, ...]
    geometry: tuple[ModelGeometryCatalogRecord, ...]
    assignments: tuple[ModelKeywordAssignment, ...]


@dataclass(frozen=True, slots=True)
class ReferenceAssemblies:
    allies: tuple[Ally, ...]
    sorcerer_targets: tuple[AttachmentEligibility, ...]


def load_assemblies(raw: bytes) -> ReferenceAssemblies:
    if sha256(raw).hexdigest() != _DIGEST:
        raise SourcePackageArtifactError("December Thralls reference assembly digest differs.")
    data = json.loads(raw)
    audit = sources.source_audit(AUDIT_ID)
    current = sources.source_package(AUDIT_ID).source_catalog
    remaining = {o.source_id: o for o in audit.observations}
    allies: list[Ally] = []
    for row in data["components"]:
        page = row["source_id"]
        if page not in remaining:
            raise SourcePackageArtifactError("Foreign or duplicate CSM Thrall.")
        observation = remaining.pop(page)
        slug = page.removeprefix("faction-app:chaos-space-marines:datasheet:")
        source_id = "40k-app:v1008:chaos-space-marines:" + slug
        sheet = DatasheetDefinition.from_payload(row["datasheet"])
        cost = MfmUnitRecord.from_payload(row["cost"])
        gear = tuple(Wargear.from_payload(w) for w in row["wargear"])
        geometry = tuple(ModelGeometryCatalogRecord.from_payload(r) for r in row["geometry"])
        assignments = tuple(ModelKeywordAssignment.from_payload(a) for a in row["model_keywords"])
        if (
            observation.app_version != "1008"
            or observation.capture_sha256 != row["capture_sha256"]
            or current.source_text_by_id(page).raw_text != observation.operative_text
            or sheet.datasheet_id != "csm-v1008:" + slug
            or sheet.source_ids != (source_id,)
            or sheet.keywords.faction_keywords != ("HERETIC ASTARTES",)
            or cost.unit_id != slug
            or cost.source_id != "gw-11e-mfm-2026-12:faction:chaos-space-marines:unit:units-" + slug
            or any(w.source_ids != (source_id,) for w in gear)
            or any(
                p.source_ids != (source_id,) or not p.requires_geometry_record
                for p in sheet.model_profiles
            )
            or sorted(r.model_profile_id for r in geometry)
            != sorted(p.model_profile_id for p in sheet.model_profiles)
        ):
            raise SourcePackageArtifactError("CSM Thrall source, price or model lineage differs.")
        if slug in _TIMED:
            ability_id = sheet.datasheet_id + ":" + _TIMED[slug]
            if sum(a.ability_id == ability_id for a in sheet.abilities) != 1:
                raise SourcePackageArtifactError("Missing or duplicated stock ability.")
            sheet = replace(
                sheet,
                abilities=tuple(
                    _stock_rule(a, slug, observation.operative_text)
                    if a.ability_id == ability_id
                    else a
                    for a in sheet.abilities
                ),
            )
        allies.append(Ally(sheet, cost, gear, geometry, assignments))
    if remaining:
        raise SourcePackageArtifactError("Incomplete December Thrall inventory.")
    return ReferenceAssemblies(
        tuple(allies),
        tuple(AttachmentEligibility.from_payload(t) for t in data["sorcerer_targets"]),
    )


@cache
def assemblies() -> ReferenceAssemblies:
    return load_assemblies(
        package_artifact_bytes(
            __name__.rpartition(".")[0], "december_2026/shadow-legion-allies.json"
        )
    )


_TIMED = {
    "accursed-cultists": "howling-horde",
    "chaos-lord": "chance-for-glory",
    "chaos-lord-with-jump-pack": "cruel-hunter",
    "cultist-mob": "for-the-dark-gods",
    "cultist-firebrand": "cursed-flames",
    "raptors": "terrifying-assault",
    "sorcerer-in-terminator-armour": "warptime",
}


def _stock_rule(
    a: DatasheetAbilityDescriptor, slug: str, operative_text: str
) -> DatasheetAbilityDescriptor:
    """Require the enrolled text before compiling a consumer-specific descriptor."""
    text = a.effect_description
    if (
        a.source_id != "40k-app:v1008:chaos-space-marines:" + slug
        or a.ability_id != "csm-v1008:" + slug + ":" + _TIMED[slug]
        or a.support != CatalogAbilitySupport.DESCRIPTOR_ONLY
        or not text
        or operative_text.splitlines().count(a.name) != 1
        or operative_text.count(f"{a.name}\n\n{text}\n") != 1
    ):
        raise SourcePackageArtifactError("December Thrall ability source differs.")
    source = a.source_id + ":" + _TIMED[slug]
    ir: RuleIR | None
    if slug == "cultist-mob":
        # Canonical parser requires ASCII punctuation. The source paragraph stays exact.
        ir = command_end_objective_retention_ir(
            source_id=source, normalized_text=text.replace("\u2019", "'")
        )
    elif slug == "chaos-lord-with-jump-pack":
        ir = _leading_fight_moves(source, text)
    elif slug == "sorcerer-in-terminator-armour":
        ir = _warptime(source, text)
    elif slug == "cultist-firebrand":
        ir = compile_normalized_rule_text(
            source_id=source,
            normalized_text=text,
            parsed_tokens=parse_normalized_tokens(text),
            source_keyword_sequence_parts=("HERETIC ASTARTES",),
        )
        if len(ir.clauses) != 2:
            raise SourcePackageArtifactError("Cursed Flames must retain both selection and test.")
    else:
        span = TextSpan(text, 0, len(text))
        if slug == "chaos-lord":
            clause = _glory(span, source)
        elif slug == "accursed-cultists":
            clause = _surge(span, source)
        else:
            clause = _assault(span, source)
        ir = RuleIR(
            rule_id=source + ":rule",
            source_id=source,
            parser_version="shadow-legion-stock-v1008-v1",
            normalized_text=text,
            clauses=(clause,),
        )
    if ir is None or not all(c.is_supported for c in ir.clauses):
        raise SourcePackageArtifactError("Incomplete Thrall ability.")
    return replace(
        a,
        source_id=source,
        support=CatalogAbilitySupport.GENERIC_RULE_IR,
        rule_ir_payload=cast(CatalogJsonObject, ir.to_payload()),
    )


def _assault(span: TextSpan, source: str) -> RuleClause:
    if span.text != (
        "At the start of the Fight phase, each enemy unit within Engagement Range "
        "of one or more units with this ability must take a Battle-shock test."
    ):
        raise SourcePackageArtifactError("Terrifying Assault wording drifted.")
    return RuleClause(
        clause_id=source + ":clause:001",
        template_id=FIGHT_START_BATTLE_SHOCK_TEMPLATE,
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            parameters_from_pairs(FIGHT_START_BATTLE_SHOCK_TRIGGER),
        ),
        target=RuleTargetSpec(
            RuleTargetKind.ENEMY_UNIT, span, parameters_from_pairs(FIGHT_START_BATTLE_SHOCK_TARGET)
        ),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.SET_CONTEXTUAL_STATUS,
                span,
                parameters_from_pairs(
                    (
                        ("rules_context", "battle_shock"),
                        ("status", "force_battle_shock_test"),
                        ("below_half_strength_roll_delta", 0),
                    )
                ),
            ),
        ),
    )


def _surge(span: TextSpan, source: str) -> RuleClause:
    if span.text != (
        "In your opponent's Shooting phase, when an enemy unit has shot, if a model "
        "from this unit was destroyed as a result of those attacks, "
        'this unit can make a surge move of up to D6".'
    ):
        raise SourcePackageArtifactError("Howling Horde wording drifted.")
    return RuleClause(
        clause_id=source + ":clause:001",
        template_id=OUT_OF_PHASE_ACTION_TEMPLATE_ID,
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            parameters_from_pairs(
                (
                    ("edge", "after"),
                    ("owner", "opponent"),
                    ("phase", "shooting"),
                    ("timing_window", "enemy_has_shot"),
                )
            ),
        ),
        conditions=(
            RuleCondition(
                RuleConditionKind.TARGET_CONSTRAINT,
                span,
                parameters_from_pairs((("relationship", "this_unit_suffered_attack_casualty"),)),
            ),
        ),
        target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.OUT_OF_PHASE_ACTION,
                span,
                parameters_from_pairs(
                    (
                        ("action", "move"),
                        ("movement_kind", "surge"),
                        ("distance_dice", "D6"),
                        ("distance_bonus_inches", 0),
                        ("optional", True),
                    )
                ),
            ),
        ),
    )


def _glory(span: TextSpan, source: str) -> RuleClause:
    if span.text != (
        "Once per battle, at the start of the Fight phase, this model can use this ability. "
        "If it does, until the end of the phase, improve the Strength, Attacks, Armour "
        "Penetration and Damage characteristics of melee weapons equipped by this model by 1."
    ):
        raise SourcePackageArtifactError("Chance for Glory wording drifted.")
    return RuleClause(
        clause_id=source + ":clause:001",
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            parameters_from_pairs((("edge", "start"), ("phase", "fight"))),
        ),
        target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
        conditions=(
            RuleCondition(
                RuleConditionKind.FREQUENCY_LIMIT,
                span,
                parameters_from_pairs(
                    (
                        ("activation_kind", "optional_ability_use"),
                        ("max_uses", 1),
                        ("scope", "battle"),
                        ("usage_subject", "this_model"),
                    )
                ),
            ),
        ),
        duration=RuleDuration(
            RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            span,
            parameters_from_pairs((("boundary", "end"), ("endpoint", "phase"))),
        ),
        effects=tuple(
            RuleEffectSpec(
                RuleEffectKind.MODIFY_CHARACTERISTIC,
                span,
                parameters_from_pairs(
                    (
                        ("characteristic", characteristic),
                        ("delta", delta),
                        ("weapon_scope", "melee"),
                    )
                ),
            )
            for characteristic, delta in (
                ("strength", 1),
                ("attacks", 1),
                ("armor_penetration", -1),
                ("damage", 1),
            )
        ),
    )


def _warptime(source: str, text: str) -> RuleIR:
    """Retain the parsed leading relationship and issue one whole-roll grant per window."""
    from warhammer40k_core.rules.rule_ir import parameter_payload

    if text != (
        "While this model is leading a unit, you can re-roll "
        "Advance and Charge rolls made for that unit."
    ):
        raise SourcePackageArtifactError("Warptime wording drifted.")
    parsed = compile_normalized_rule_text(
        source_id=source,
        normalized_text=text,
        parsed_tokens=parse_normalized_tokens(text),
        source_keyword_sequence_parts=("HERETIC ASTARTES",),
    )
    (clause,) = parsed.clauses
    if (
        not clause.is_supported
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.SELECTED_UNIT
        or len(clause.conditions) != 1
        or clause.conditions[0].kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(clause.conditions[0].parameters)
        != {"relationship": "this_model_leading_unit"}
        or tuple(parameter_payload(e.parameters) for e in clause.effects)
        != ({"roll_type": "advance"}, {"roll_type": "charge"})
        or any(e.kind is not RuleEffectKind.REROLL_PERMISSION for e in clause.effects)
    ):
        raise SourcePackageArtifactError("Warptime reroll scope differs.")
    clauses: list[RuleClause] = []
    for index, (name, effect) in enumerate(
        zip(("advance_roll", "charge_roll"), clause.effects, strict=True), 1
    ):
        clauses.append(
            replace(
                clause,
                clause_id=f"{source}:clause:{index:03d}",
                trigger=RuleTrigger(
                    RuleTriggerKind.DICE_ROLL,
                    effect.source_span,
                    parameters_from_pairs(
                        (("edge", "after"), ("subject", "selected_unit"), ("roll_type", name))
                    ),
                ),
                effects=(
                    replace(
                        effect,
                        parameters=parameters_from_pairs(
                            (("roll_type", name), ("selection", "whole_roll"))
                        ),
                    ),
                ),
            )
        )
    return replace(parsed, clauses=tuple(clauses))


def _leading_fight_moves(source: str, text: str) -> RuleIR:
    if text != (
        "While this model is leading a unit, each time that unit Piles In or Consolidates, "
        'each model in that unit can move up to 6" instead of up to 3".'
    ):
        raise SourcePackageArtifactError("Cruel Hunter wording drifted.")
    span = TextSpan(text, 0, len(text))
    relationship = parameters_from_pairs((("relationship", "this_model_leading_unit"),))
    return RuleIR(
        rule_id=source + ":rule",
        source_id=source,
        parser_version="shadow-legion-stock-v1008-v1",
        normalized_text=text,
        clauses=tuple(
            RuleClause(
                clause_id=f"{source}:clause:{index:03d}",
                template_id="conditional-leading:fight-move-maximum",
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.SELECTED_UNIT, span, relationship),
                conditions=(
                    RuleCondition(RuleConditionKind.TARGET_CONSTRAINT, span, relationship),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_MOVE_DISTANCE,
                        span,
                        parameters_from_pairs(
                            (
                                ("move_kind", kind),
                                ("operation", "set_maximum"),
                                ("distance_inches", 6),
                                ("replaced_distance_inches", 3),
                                ("requires_leading", True),
                            )
                        ),
                    ),
                ),
                duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, span),
            )
            for index, kind in enumerate(("pile_in", "consolidate"), 1)
        ),
    )
