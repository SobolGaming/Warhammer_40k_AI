"""Bind complete unit grants before partial attack predicates can be lost."""

import re
from dataclasses import replace

from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleIR,
    RuleIRError,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
    parameters_from_pairs,
)

_FULL = re.compile(
    r"While this model is leading a unit, each time a model in that unit makes an attack, "
    r"you can re-roll the Hit roll(?P<paired> and you can re-roll the Wound roll)?\.",
    re.IGNORECASE,
)


def bind_leading_attack_rerolls(rule: RuleIR) -> RuleIR:
    match = _FULL.fullmatch(rule.normalized_text)
    if match is None:
        return rule
    rolls = ("hit", "wound") if match["paired"] else ("hit",)
    (clause,) = rule.clauses
    if (
        clause.target is None
        or clause.target.kind != RuleTargetKind.SELECTED_UNIT
        or len(clause.conditions) != 1
        or parameter_payload(clause.conditions[0].parameters)
        != {"relationship": "this_model_leading_unit"}
        or any(e.kind != RuleEffectKind.REROLL_PERMISSION for e in clause.effects)
        or tuple(parameter_payload(e.parameters) for e in clause.effects)
        != tuple({"roll_type": r} for r in rolls)
    ):
        raise RuleIRError("Leading attack reroll source and parsed effects disagree.")
    # A single dice trigger would route both choices through the final roll.
    target = replace(clause.target, kind=RuleTargetKind.THIS_UNIT)
    return replace(
        rule,
        clauses=tuple(
            replace(
                clause,
                clause_id=f"{clause.clause_id}:{roll}",
                trigger=None,
                target=target,
                effects=(
                    replace(
                        effect,
                        parameters=parameters_from_pairs(
                            (("attack_kind", "any"), ("mandatory", False), ("roll_type", roll))
                        ),
                    ),
                ),
            )
            for roll, effect in zip(rolls, clause.effects, strict=True)
        ),
    )


_BEARER = re.compile(
    r"Each time a model in the bearer's unit makes a ranged attack, re-roll a Hit roll of 1\.",
    re.IGNORECASE,
)


def bind_self_hit_rerolls(rule: RuleIR) -> RuleIR:
    axis = "ranged"
    self_only = rule.normalized_text == (
        "Each time this model makes a melee attack, unless this model's unit is "
        "Battle-shocked, you can re-roll the Hit roll."
    )
    spotted = rule.normalized_text == (
        "Each time a model in this unit makes an attack that targets a Spotted unit, "
        "you can re-roll the Hit roll."
    )
    if spotted:
        relation = "attacking_unit_spotted_target"
        axis = "any"
    elif self_only:
        relation = "this_model_unit_not_battle_shocked"
        axis = "melee"
    elif (
        rule.normalized_text
        == "Each time a model in the bearer's unit makes an attack, re-roll a Hit roll of 1."
    ):
        relation = "wargear_bearer_unit"
        axis = "any"
    elif rule.normalized_text == (
        "Each time a model in this unit makes a ranged attack that targets the "
        "closest eligible target, re-roll a Hit roll of 1."
    ):
        relation = "attacking_unit_closest_eligible"
    elif _BEARER.fullmatch(rule.normalized_text):
        relation = "wargear_bearer_unit"
    elif (
        rule.normalized_text
        == "Each time a model in this unit makes a ranged attack, re-roll a Hit roll of 1."
    ):
        relation = "attacking_unit"
    else:
        return rule
    if len(rule.clauses) != 1:
        raise RuleIRError("Unit Hit reroll requires exactly one clause.")
    (clause,) = rule.clauses
    if (
        clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or parameter_payload(clause.target.parameters)
        != ({"scope": "this_models_unit"} if self_only else {})
        or clause.conditions
        or clause.duration is not None
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters) != {"roll_type": "hit"}
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
        or parameter_payload(clause.effects[0].parameters)
        != (
            {"roll_type": "hit"}
            if self_only or spotted
            else {"roll_type": "hit", "reroll_unmodified_value": 1}
        )
    ):
        raise RuleIRError("Unit Hit reroll source and parsed effects disagree.")
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        clause.source_span,
        parameters_from_pairs((("relationship", relation),)),
    )
    effect = replace(
        clause.effects[0],
        parameters=parameters_from_pairs(
            (
                ("attack_kind", axis),
                ("mandatory", not (self_only or spotted)),
                *((p.key, p.value) for p in clause.effects[0].parameters if p.key != "roll_type"),
                ("roll_type", "hit"),
            )
        ),
    )
    return replace(
        rule,
        clauses=(
            replace(
                clause,
                target=replace(
                    clause.target,
                    kind=RuleTargetKind.THIS_MODEL,
                    parameters=(),
                    source_span=clause.source_span,
                )
                if self_only
                else clause.target,
                trigger=None,
                conditions=(gate,),
                effects=(effect,),
            ),
        ),
    )


_RANGED_ONES = (
    "Each time a model in this unit makes a ranged attack that targets a MONSTER "
    "or VEHICLE unit, re-roll a Hit roll of 1 and re-roll a Wound roll of 1."
)
_ALLOCATED_DAMAGE = (
    "Each time a ranged attack made by this model is allocated to a MONSTER "
    "or VEHICLE model, you can re-roll the Damage roll."
)
_FULL_WOUNDS = (
    "Each time a model in this unit makes an attack that targets a MONSTER "
    "or VEHICLE unit, you can re-roll the Wound roll."
)


_MODEL_HITS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Each time this model makes an attack that targets a CHARACTER unit, "
    "you can re-roll the Hit roll": ("any", ("CHARACTER",)),
    "Each time this model makes an attack that targets a unit that can FLY, "
    "you can re-roll the Hit roll.": ("any", ("FLY",)),
    "Each time this model makes a ranged attack that targets a unit that can FLY, "
    "you can re-roll the Hit roll.": ("ranged", ("FLY",)),
    "Each time this model makes a ranged attack that targets a TITANIC or TOWERING unit, "
    "you can re-roll the Hit roll.": ("ranged", ("TITANIC", "TOWERING")),
}


def bind_unit_attack_rerolls(rule: RuleIR) -> RuleIR:
    """Retain the full target alternative and split rolls sharing one printed trigger."""
    rolls: tuple[str, ...]
    keywords: tuple[str, ...]
    model = _MODEL_HITS.get(rule.normalized_text)
    ones = rule.normalized_text == _RANGED_ONES
    allocated = rule.normalized_text == _ALLOCATED_DAMAGE
    if allocated:
        axis, keywords = "ranged", ("MONSTER", "VEHICLE")
        rolls = ("damage",)
        recipient = RuleTargetKind.THIS_MODEL
    elif model is not None:
        axis, keywords = model
        rolls = ("hit",)
        recipient = RuleTargetKind.THIS_MODEL
    elif ones or rule.normalized_text == _FULL_WOUNDS:
        axis = "ranged" if ones else "any"
        keywords = ("MONSTER", "VEHICLE")
        rolls = ("hit", "wound") if ones else ("wound",)
        recipient = RuleTargetKind.THIS_UNIT
    else:
        return bind_self_hit_rerolls(bind_leading_attack_rerolls(rule))
    if len(rule.clauses) != 1:
        raise RuleIRError("Targeted unit reroll requires exactly one source clause.")
    (clause,) = rule.clauses
    trigger = {"roll_type": rolls[-1]}
    if keywords == ("CHARACTER",):
        trigger.update(actor="this_model", timing_window="attack_sequence.hit")
        if (
            len(clause.conditions) != 2
            or clause.conditions[0].kind is not RuleConditionKind.KEYWORD_GATE
            or parameter_payload(clause.conditions[0].parameters)
            != {"gate_subject": "attack_target", "required_keyword_any": keywords}
            or clause.conditions[1].kind is not RuleConditionKind.TARGET_CONSTRAINT
            or parameter_payload(clause.conditions[1].parameters)
            != {"gate_subject": "attack_target", "relationship": "this_model_makes_attack"}
        ):
            raise RuleIRError("Model reroll requires the complete attack target predicate.")
    elif len(clause.conditions) != (0 if keywords == ("FLY",) else 1) or any(
        c.kind is not RuleConditionKind.KEYWORD_GATE
        or parameter_payload(c.parameters) != {"required_keyword": keywords[-1]}
        for c in clause.conditions
    ):
        # The generic parser records only the last keyword before "unit".
        raise RuleIRError("Targeted reroll keyword and parsed gate disagree.")
    if (
        clause.target is None
        or clause.target.kind is not recipient
        or clause.target.parameters
        or clause.duration is not None
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters) != trigger
        or any(e.kind is not RuleEffectKind.REROLL_PERMISSION for e in clause.effects)
        or tuple(parameter_payload(e.parameters) for e in clause.effects)
        != tuple(
            {"roll_type": roll, "reroll_unmodified_value": 1} if ones else {"roll_type": roll}
            for roll in rolls
        )
    ):
        raise RuleIRError("Targeted unit reroll source and parsed effects disagree.")
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        clause.source_span,
        parameters_from_pairs(
            (
                ("gate_subject", "allocated_model" if allocated else "attack_target"),
                ("keyword_match", "any"),
                ("required_keywords", keywords),
            )
        ),
    )
    clauses: list[RuleClause] = []
    for effect, roll in zip(clause.effects, rolls, strict=True):
        scoped = replace(
            effect,
            parameters=parameters_from_pairs(
                (
                    ("attack_kind", axis),
                    ("mandatory", ones),
                    *((p.key, p.value) for p in effect.parameters),
                )
            ),
        )
        clauses.append(
            replace(
                clause,
                clause_id=f"{clause.clause_id}:{roll}",
                conditions=(gate,),
                trigger=None,
                effects=(scoped,),
            )
        )
    return replace(rule, clauses=tuple(clauses))
