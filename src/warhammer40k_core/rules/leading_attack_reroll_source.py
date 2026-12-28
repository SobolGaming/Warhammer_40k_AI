"""Bind complete unit grants before partial attack predicates can be lost."""

import re
from dataclasses import replace

from warhammer40k_core.core.attachment_eligibility import AttachmentEligibility, AttachmentRole
from warhammer40k_core.core.datasheet import ModelProfileDefinition
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.core.weapon_profiles import WeaponProfile
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleIR,
    RuleIRError,
    RuleTargetKind,
    RuleTriggerKind,
    RuleUnsupportedReason,
    parameter_payload,
    parameters_from_pairs,
)

_FULL = re.compile(
    r"While this model is leading a unit, each time a model in that unit makes an attack, "
    r"you can re-roll the Hit roll(?P<paired> and you can re-roll the Wound roll)?\.",
    re.IGNORECASE,
)


def _leading_target_thresholds(rule: RuleIR) -> RuleIR:
    if len(rule.clauses) != 2:
        raise RuleIRError("Expected Hit and Wound permissions for the led unit.")
    first, second = rule.clauses
    if (
        len(first.conditions) != 1
        or first.conditions[0].kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(first.conditions[0].parameters)
        != {"relationship": "this_model_leading_unit"}
        or first.trigger is None
        or first.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(first.trigger.parameters) != {"roll_type": "hit"}
        or second.conditions
        or second.trigger is not None
        or any(
            c.duration is not None
            or c.target is None
            or c.target.kind is not RuleTargetKind.SELECTED_UNIT
            or c.target.parameters
            or len(c.effects) != 1
            or c.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
            or parameter_payload(c.effects[0].parameters) != {"roll_type": roll}
            for c, roll in zip(rule.clauses, ("hit", "wound"), strict=True)
        )
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
    ):
        raise RuleIRError("Leading melee target strength and dice disagree.")
    bound: list[RuleClause] = []
    for clause, roll, strength in zip(
        rule.clauses, ("hit", "wound"), ("below_starting", "below_half"), strict=True
    ):
        if clause.target is None:
            raise RuleIRError("Missing led unit.")
        gate = replace(
            first.conditions[0],
            parameters=parameters_from_pairs(
                (("relationship", "this_model_leading_unit"), ("target_strength", strength))
            ),
        )
        effect = replace(
            clause.effects[0],
            parameters=parameters_from_pairs(
                (("attack_kind", "melee"), ("mandatory", False), ("roll_type", roll))
            ),
        )
        bound.append(
            replace(
                clause,
                conditions=(gate,),
                trigger=None,
                target=replace(clause.target, kind=RuleTargetKind.THIS_UNIT),
                effects=(effect,),
                diagnostics=(),
                unsupported_reason=None,
            )
        )
    return replace(rule, clauses=tuple(bound), diagnostics=())


def bind_catalog_leading_target_rerolls(
    rule: RuleIR, *, eligibility: AttachmentEligibility
) -> RuleIR:
    """Bind the restricted pair only with a catalog Leader declaration."""
    if eligibility.role is AttachmentRole.LEADER and rule.normalized_text == (
        "While this model is leading a unit, each time a model in that unit makes a melee "
        "attack that targets a unit that is below its Starting Strength, you can re-roll "
        "the Hit roll. If that unit is Below Half-strength, you can re-roll the Wound roll "
        "as well."
    ):
        return _leading_target_thresholds(rule)
    raise RuleIRError("Expected a Leader with a complete melee target-strength grant.")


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


_OPTIONAL_UNIT_ONES = {
    "This unit's melee attacks can re-roll hit rolls of 1.": ("melee", False),
    "This unit's ranged attacks can re-roll hit rolls of 1.": ("ranged", False),
    "In your Shooting phase, this unit's ranged attacks can re-roll hit rolls of 1.": (
        "ranged",
        True,
    ),
}


_INGRESS_HITS = (
    "In your Shooting phase, if this unit made an ingress move this turn, "
    "this unit's ranged attacks can re-roll hit rolls."
)


_FULL_UNIT_MELEE = {
    "This unit's melee attacks can re-roll hit rolls.": "hit",
    "While this unit is at or below half-strength, "
    "this unit's melee attacks can re-roll wound rolls.": "wound",
}


_TARGETED_MELEE_WOUNDS = (
    "This unit's melee attacks that target a MONSTER/VEHICLE unit can re-roll wound rolls."
)


def _bind_optional_unit_attack(
    rule: RuleIR, axis: str, own_phase: bool, *, full_roll: str | None = None
) -> RuleIR:
    targeted = rule.normalized_text == _TARGETED_MELEE_WOUNDS
    half = full_roll == "wound" and not targeted
    residual = (
        "at or below half-strength, this unit's melee attacks" if half else f"s {axis} attacks"
    )
    ingress = rule.normalized_text == _INGRESS_HITS
    if ingress:
        residual = "made an ingress move this turn, this unit's ranged attacks"
    roll = full_roll or "hit"
    expected = (
        {"roll_type": roll} if full_roll else {"roll_type": "hit", "reroll_unmodified_value": 1}
    )
    if len(rule.clauses) != 1:
        raise RuleIRError("Expected a single unit attack permission.")
    (clause,) = rule.clauses
    if targeted:
        residual = "s melee attacks that target a MONSTER"
        if (
            len(clause.conditions) != 1
            or clause.conditions[0].kind is not RuleConditionKind.KEYWORD_GATE
            or parameter_payload(clause.conditions[0].parameters) != {"required_keyword": "VEHICLE"}
        ):
            raise RuleIRError("Melee target alternatives and parser output disagree.")
    trigger = clause.trigger
    if (
        (trigger is not None) != own_phase
        or (
            trigger is not None
            and (
                trigger.kind is not RuleTriggerKind.TIMING_WINDOW
                or parameter_payload(trigger.parameters)
                != {"edge": "during", "owner": "active_player", "phase": "shooting"}
            )
        )
        or (not targeted and clause.conditions)
        or clause.duration is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
        or parameter_payload(clause.effects[0].parameters) != expected
        or rule.diagnostics != clause.diagnostics
        or len(rule.diagnostics) != 1
        or clause.unsupported_reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE
        or rule.diagnostics[0].reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE
        or rule.diagnostics[0].source_span.text != residual
    ):
        raise RuleIRError("Unit attack axis and parsed permission disagree.")
    # The exact template consumes the possessive and weapon axis left by the token parser.
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        clause.source_span,
        parameters_from_pairs(
            (
                ("gate_subject", "attack_target"),
                ("keyword_match", "any"),
                ("required_keywords", ("MONSTER", "VEHICLE")),
            )
            if targeted
            else (
                ("relationship", "attacking_unit"),
                ("at_or_below_half", half)
                if full_roll and not ingress
                else ("own_shooting_phase", own_phase),
                *((("requires_ingress_this_turn", True),) if ingress else ()),
            )
        ),
    )
    effect = replace(
        clause.effects[0],
        parameters=parameters_from_pairs(
            (
                ("attack_kind", axis),
                ("mandatory", False),
                *((p.key, p.value) for p in clause.effects[0].parameters),
            )
        ),
    )
    bound = replace(
        clause,
        trigger=None,
        conditions=(gate,),
        effects=(effect,),
        unsupported_reason=None,
        diagnostics=(),
    )
    return replace(rule, clauses=(bound,), diagnostics=())


def bind_self_hit_rerolls(rule: RuleIR) -> RuleIR:
    if rule.normalized_text == _INGRESS_HITS:
        return _bind_optional_unit_attack(rule, "ranged", True, full_roll="hit")
    optional = _OPTIONAL_UNIT_ONES.get(rule.normalized_text)
    if optional is not None:
        return _bind_optional_unit_attack(rule, *optional)
    if rule.normalized_text == _TARGETED_MELEE_WOUNDS:
        return _bind_optional_unit_attack(rule, "melee", False, full_roll="wound")
    full = _FULL_UNIT_MELEE.get(rule.normalized_text)
    if full is not None:
        return _bind_optional_unit_attack(rule, "melee", False, full_roll=full)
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


_TARGET_ONES = re.compile(
    r"This (?P<owner>model|unit)'s attacks that target "
    r"(?P<target>a CHARACTER|an INFANTRY) unit"
    r"(?: can: Re-roll hit rolls of 1\.? Re-roll wound rolls of 1\."
    r"|: Can re-roll hit rolls of 1\. Can re-roll wound rolls of 1\.)"
)


def _bind_target_ones(rule: RuleIR, match: re.Match[str]) -> RuleIR:
    # The first list item may end a parsed clause. Both choices inherit the heading.
    first = rule.clauses[0]
    recipient = RuleTargetKind.THIS_MODEL if match["owner"] == "model" else RuleTargetKind.THIS_UNIT
    keyword = match["target"].split()[-1]
    effects = tuple(e for c in rule.clauses for e in c.effects)
    if (
        first.target is None
        or first.target.kind is not recipient
        or first.target.parameters
        or len(first.conditions) != 1
        or first.conditions[0].kind is not RuleConditionKind.KEYWORD_GATE
        or parameter_payload(first.conditions[0].parameters) != {"required_keyword": keyword}
        or any(c.trigger or c.duration for c in rule.clauses)
        or any(c.conditions or c.target or c.diagnostics for c in rule.clauses[1:])
        or first.diagnostics != rule.diagnostics
        or len(rule.diagnostics) != 1
        or rule.diagnostics[0].source_span.text != "s attacks that target"
        or rule.diagnostics[0].reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE
        or any(e.kind is not RuleEffectKind.REROLL_PERMISSION for e in effects)
        or tuple(parameter_payload(e.parameters) for e in effects)
        != tuple({"roll_type": roll, "reroll_unmodified_value": 1} for roll in ("hit", "wound"))
    ):
        raise RuleIRError("Targeted attack list and parsed effects disagree.")
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        first.conditions[0].source_span,
        parameters_from_pairs((("keyword_match", "any"), ("required_keywords", (keyword,)))),
    )
    clauses: list[RuleClause] = []
    for c in rule.clauses:
        for effect in c.effects:
            roll = parameter_payload(effect.parameters)["roll_type"]
            bound = replace(
                effect,
                parameters=parameters_from_pairs(
                    (
                        ("attack_kind", "any"),
                        ("mandatory", False),
                        *((p.key, p.value) for p in effect.parameters),
                    )
                ),
            )
            clauses.append(
                replace(
                    c,
                    clause_id=f"{c.clause_id}:{roll}",
                    target=first.target,
                    conditions=(gate,),
                    effects=(bound,),
                    unsupported_reason=None,
                    diagnostics=(),
                )
            )
    return replace(rule, clauses=tuple(clauses), diagnostics=())


# A second sentence can narrow the Wound permission without changing the Hit gate.
_STRENGTH_ATTACKS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "Each time this model makes an attack that targets a unit that is below its Starting "
    "Strength, you can re-roll the Hit roll. If that target is Below Half-strength, you can "
    "re-roll the Wound roll as well.": (
        "any",
        ("below_starting", "below_half"),
        "target is Below Half-strength",
    ),
    "Each time this model makes an attack that targets an enemy unit that is Below "
    "Half-strength, you can re-roll the Hit roll and you can re-roll the Wound roll.": (
        "any",
        ("below_half", "below_half"),
        "Below Half-strength",
    ),
    "Each time this model makes an attack that targets an enemy unit that is at its "
    "Starting Strength, you can re-roll the Hit roll.": (
        "any",
        ("starting",),
        "at its Starting Strength",
    ),
    "Each time a model in this unit makes a ranged attack, re-roll a Hit roll of 1. "
    "If that attack targets a unit that is at its Starting Strength, you can re-roll "
    "the Hit roll instead.": (
        "ranged",
        ("starting_or_ones",),
        "attack targets a unit that is at its Starting Strength",
    ),
}


def _bind_strength_attack(rule: RuleIR, axis: str, gates: tuple[str, ...], residual: str) -> RuleIR:
    first = rule.clauses[0]
    replacement = axis == "ranged"
    target = first.target
    expected = RuleTargetKind.THIS_MODEL
    if replacement:
        expected = RuleTargetKind.THIS_UNIT
    effects = [(c, e) for c in rule.clauses for e in c.effects]
    parsed: list[dict[str, str | int]] = [{"roll_type": "hit"}]
    if replacement:
        parsed.insert(0, {"roll_type": "hit", "reroll_unmodified_value": 1})
    elif len(gates) == 2:
        parsed.append({"roll_type": "wound"})
    if (
        target is None
        or target.kind is not expected
        or target.parameters
        or any(c.duration is not None for c in rule.clauses)
        or len(rule.diagnostics) != 1
        or rule.diagnostics[0].source_span.text != residual
        or rule.diagnostics[0].reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE
        or any(e.kind is not RuleEffectKind.REROLL_PERMISSION for _, e in effects)
        or [parameter_payload(e.parameters) for _, e in effects] != parsed
    ):
        raise RuleIRError("Target strength and parsed attack permissions disagree.")
    clauses: list[RuleClause] = []
    for (clause, effect), strength in zip(effects[-len(gates) :], gates, strict=True):
        roll = parameter_payload(effect.parameters)["roll_type"]
        gate = RuleCondition(
            RuleConditionKind.TARGET_CONSTRAINT,
            clause.source_span,
            parameters_from_pairs((("target_strength", strength),)),
        )
        bound = replace(
            effect,
            parameters=parameters_from_pairs(
                (("attack_kind", axis), ("mandatory", False), ("roll_type", roll))
            ),
        )
        clauses.append(
            replace(
                clause,
                clause_id=f"{clause.clause_id}:{roll}",
                trigger=None,
                conditions=(gate,),
                effects=(bound,),
                target=target,
                diagnostics=(),
                unsupported_reason=None,
            )
        )
    return replace(rule, clauses=tuple(clauses), diagnostics=())


_CONDITIONAL_UPGRADES = {
    "Each time a model in this unit makes an attack, re-roll a Wound roll of 1. "
    "If the target of that attack is an enemy unit within range of an objective marker, "
    "you can re-roll the Wound roll.": ("target_in_objective_range", "any", "wound", True),
    "Each time a model in this unit makes an attack, re-roll a Hit roll of 1. "
    'While this unit is within 6" of one or more friendly ADEPTUS MECHANICUS BATTLELINE '
    "units, you can re-roll the Hit roll instead.": ("friendly_keyword_range", "any", "hit", True),
    "Each time a model in this unit makes a ranged attack, re-roll a Wound roll of 1. "
    "If that attack targets a unit within range of an objective marker you do not control, "
    "you can re-roll the Wound roll instead.": (
        "objective_not_controlled",
        "ranged",
        "wound",
        True,
    ),
    "This unit's attacks can: Re-roll hit rolls of 1. Or: If the target of those attacks "
    "does not have IMPERIUM/CHAOS, re-roll hit rolls.": (
        "neither_imperium_nor_chaos",
        "any",
        "hit",
        False,
    ),
    "Each time a model in this unit makes a melee attack, re-roll a Hit roll of 1. "
    "If this unit made a Charge move this turn, you can re-roll the Hit roll instead.": (
        "charged_this_turn",
        "melee",
        "hit",
        True,
    ),
    "Each time a model in this unit makes a ranged attack, re-roll a Hit roll of 1. "
    "If the target of that attack is the closest eligible target, you can re-roll "
    "the Hit roll instead.": ("closest_eligible", "ranged", "hit", True),
    "While this model is leading a unit, each time a model in that unit makes an attack, "
    "re-roll a Wound roll of 1. While that unit is below its Starting Strength, each time "
    "a model in that unit makes an attack, you can re-roll the Wound roll instead.": (
        "led_below_starting",
        "any",
        "wound",
        True,
    ),
}


def bind_catalog_role_rerolls(
    rule: RuleIR, *, profiles: tuple[ModelProfileDefinition, ...]
) -> RuleIR:
    """Resolve the two printed model references within one typed datasheet."""
    match = re.fullmatch(
        r"While this unit contains a (.+?) model, each time a (.+?) model in this unit "
        r"makes a melee attack, you can re-roll the Hit roll and you can re-roll the Wound roll\.",
        rule.normalized_text,
    )
    if match is None or len(rule.clauses) != 1:
        raise RuleIRError("Expected the complete conditional melee pair.")
    (clause,) = rule.clauses
    if (
        clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.conditions
        or clause.duration is not None
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters) != {"roll_type": "wound"}
        or [d.source_span.text for d in clause.diagnostics] != [f"contains a {match[1]}"]
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
        or [(e.kind, parameter_payload(e.parameters)) for e in clause.effects]
        != [(RuleEffectKind.REROLL_PERMISSION, {"roll_type": roll}) for roll in ("hit", "wound")]
    ):
        raise RuleIRError("The printed grant and compiled recipient or rolls disagree.")

    def resolve(name: str) -> str:
        # This card prints the composition plural in the grant and singular in its profile.
        aliases = {"Sisters Repentia": "Sister Repentia"}
        matches = [p for p in profiles if p.name in (name, aliases.get(name))]
        if (
            len(matches) != 1
            or sum(p.model_profile_id == matches[0].model_profile_id for p in profiles) != 1
        ):
            raise RuleIRError("Expected one unambiguous physical model role.")
        return matches[0].model_profile_id

    required, recipient = resolve(match[1]), resolve(match[2])
    if required == recipient:
        raise RuleIRError("Expected distinct granting and receiving model roles.")
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        clause.source_span,
        parameters_from_pairs(
            (("required_model_profile_id", required), ("recipient_model_profile_id", recipient))
        ),
    )
    return replace(
        rule,
        diagnostics=(),
        clauses=tuple(
            replace(
                clause,
                clause_id=f"{clause.clause_id}:{roll}",
                conditions=(gate,),
                trigger=None,
                diagnostics=(),
                unsupported_reason=None,
                effects=(
                    replace(
                        effect,
                        parameters=parameters_from_pairs(
                            (("attack_kind", "melee"), ("mandatory", False), ("roll_type", roll))
                        ),
                    ),
                ),
            )
            for effect, roll in zip(clause.effects, ("hit", "wound"), strict=True)
        ),
    )


def bind_catalog_weapon_rerolls(rule: RuleIR, *, profiles: tuple[WeaponProfile, ...]) -> RuleIR:
    """Resolve the printed reference once against the source sheet's typed profiles."""
    pair = re.fullmatch(
        r"Attacks made with this model's (.+?) weapon can re-roll hit rolls and wound rolls\.",
        rule.normalized_text,
    )
    ranged = re.match(
        r"Each time a model in this unit makes an attack with a (.+?) that targets ",
        rule.normalized_text,
    )
    match = pair or ranged
    if match is None:
        raise RuleIRError("Missing weapon reference.")
    matches = tuple(p for p in profiles if p.name.casefold() == match[1].casefold())
    kind = RangeProfileKind.MELEE if pair else RangeProfileKind.DISTANCE
    if (
        len(matches) != 1
        or matches[0].range_profile.kind is not kind
        or sum(p.profile_id == matches[0].profile_id for p in profiles) != 1
    ):
        raise RuleIRError("Expected exactly one matching weapon profile in the source catalog.")
    weapon_profile_id = matches[0].profile_id
    if pair is None:
        return _bind_objective_weapon_reroll(rule, weapon_profile_id=weapon_profile_id)
    if len(rule.clauses) != 1:
        raise RuleIRError("Expected a single bearer reroll clause.")
    (clause,) = rule.clauses
    if (
        clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
        or clause.target.parameters
        or clause.trigger is not None
        or clause.duration is not None
        or clause.conditions
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
        or parameter_payload(clause.effects[0].parameters) != {"roll_type": "hit"}
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
    ):
        raise RuleIRError("Profile-specific rerolls disagree with physical recipient or dice.")
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        clause.source_span,
        parameters_from_pairs((("weapon_profile_id", weapon_profile_id),)),
    )
    return replace(
        rule,
        diagnostics=(),
        clauses=tuple(
            replace(
                clause,
                clause_id=f"{clause.clause_id}:{roll}",
                conditions=(gate,),
                diagnostics=(),
                unsupported_reason=None,
                effects=(
                    replace(
                        clause.effects[0],
                        parameters=parameters_from_pairs(
                            (("attack_kind", "melee"), ("mandatory", False), ("roll_type", roll))
                        ),
                    ),
                ),
            )
            for roll in ("hit", "wound")
        ),
    )


def _bind_objective_weapon_reroll(rule: RuleIR, *, weapon_profile_id: str) -> RuleIR:
    """Bind only after the catalog producer has resolved the printed weapon to one profile."""
    if (
        not weapon_profile_id.strip()
        or len(rule.clauses) != 2
        or rule.normalized_text
        != (
            "Each time a model in this unit makes an attack with a phosphor torch that targets "
            "an enemy unit within range of an objective marker, re-roll a Wound roll of 1. "
            'If this unit is also within 6" of one or more friendly ADEPTUS MECHANICUS BATTLELINE '
            "units, each time such an attack targets such a unit, "
            "you can re-roll the Wound roll instead."
        )
    ):
        raise RuleIRError("Expected the complete conditional weapon grant and profile.")
    first, second = rule.clauses
    if (
        first.target is None
        or first.target.kind is not RuleTargetKind.ENEMY_UNIT
        or parameter_payload(first.target.parameters) != {"allegiance": "enemy"}
        or second.target is None
        or second.target.kind is not RuleTargetKind.THIS_UNIT
        or second.target.parameters
        or any(
            c.trigger is None
            or c.trigger.kind is not RuleTriggerKind.DICE_ROLL
            or parameter_payload(c.trigger.parameters) != {"roll_type": "wound"}
            for c in rule.clauses
        )
    ):
        raise RuleIRError("Weapon reroll target or dice trigger disagrees with source.")
    # The enemy is the attack target. The attacking unit receives the permission.
    unit_rule = replace(rule, clauses=(replace(first, target=second.target), second))
    return _bind_upgrade(
        unit_rule,
        "friendly_keyword_range_on_objective",
        "ranged",
        "wound",
        True,
        weapon_profile_id=weapon_profile_id,
    )


def _bind_upgrade(
    rule: RuleIR,
    condition: str,
    axis: str,
    roll: str,
    mandatory: bool,
    *,
    weapon_profile_id: str | None = None,
) -> RuleIR:
    # Both branches affect the same die. Never offer a second reroll for the improvement.
    leading = condition == "led_below_starting"
    proximity = condition in ("friendly_keyword_range", "friendly_keyword_range_on_objective")
    first = rule.clauses[0]
    if (
        len(rule.clauses) != 2
        or first.target is None
        or first.target.parameters
        or first.target.kind
        is not (RuleTargetKind.SELECTED_UNIT if leading else RuleTargetKind.THIS_UNIT)
        or [parameter_payload(c.parameters) for c in first.conditions]
        != ([{"relationship": "this_model_leading_unit"}] if leading else [])
        or (bool(rule.clauses[1].conditions) != proximity)
        or any(
            c.duration is not None
            or len(c.effects) != 1
            or c.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
            for c in rule.clauses
        )
        or [parameter_payload(c.effects[0].parameters) for c in rule.clauses]
        != [{"roll_type": roll, "reroll_unmodified_value": 1}, {"roll_type": roll}]
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
    ):
        raise RuleIRError("Conditional reroll and parsed choices disagree.")
    if proximity:
        conditions = rule.clauses[1].conditions
        if (
            len(conditions) != 1
            or conditions[0].kind is not RuleConditionKind.DISTANCE_PREDICATE
            or parameter_payload(conditions[0].parameters)
            != {
                **({"subject": "this_unit"} if weapon_profile_id is None else {}),
                "predicate": "within",
                "object_allegiance": "friendly",
                "object_kind": "unit",
                "object_quantity": "one_or_more",
                "distance_inches": 6.0,
                "range_kind": "numeric_range",
                "negated": False,
                "qualifier": None,
                "required_keyword": "ADEPTUS_MECHANICUS_BATTLELINE",
            }
        ):
            raise RuleIRError("Friendly proximity and parsed range disagree.")
    full = TextSpan(text=rule.normalized_text, start=0, end=len(rule.normalized_text))
    effect = replace(
        first.effects[0],
        source_span=full,
        parameters=parameters_from_pairs(
            (
                ("attack_kind", axis),
                ("mandatory", mandatory),
                ("roll_type", roll),
                ("reroll_unmodified_value", 1),
            )
        ),
    )
    gate = RuleCondition(
        RuleConditionKind.TARGET_CONSTRAINT,
        full,
        parameters_from_pairs(
            (
                ("full_reroll_when", condition),
                ("required_keywords", ("ADEPTUS MECHANICUS", "BATTLELINE")),
                ("distance_inches", 6.0),
                *(
                    (("weapon_profile_id", weapon_profile_id),)
                    if weapon_profile_id is not None
                    else ()
                ),
            )
            if proximity
            else (("full_reroll_when", condition),)
        ),
    )
    clause = replace(
        first,
        source_span=full,
        target=replace(first.target, kind=RuleTargetKind.THIS_UNIT),
        trigger=None,
        conditions=(gate,),
        effects=(effect,),
        unsupported_reason=None,
        diagnostics=(),
    )
    return replace(rule, clauses=(clause,), diagnostics=())


def _bind_objective_pair(rule: RuleIR) -> RuleIR:
    rolls = ("hit", "wound")
    if (
        len(rule.clauses) != 2
        or any(
            c.conditions
            or c.duration is not None
            or len(c.effects) != 1
            or c.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
            for c in rule.clauses
        )
        or [parameter_payload(c.effects[0].parameters) for c in rule.clauses]
        != [{"roll_type": roll, "reroll_unmodified_value": 1} for roll in rolls]
        or any(d.reason is not RuleUnsupportedReason.UNSUPPORTED_LANGUAGE for d in rule.diagnostics)
    ):
        raise RuleIRError("Paired attack rerolls and parsed clauses disagree.")
    target = rule.clauses[0].target
    if target is None or target.parameters or target.kind is not RuleTargetKind.THIS_UNIT:
        raise RuleIRError("Expected a unit recipient for both rerolls.")
    clauses: list[RuleClause] = []
    for clause, roll in zip(rule.clauses, rolls, strict=True):
        span = clause.source_span
        gate = RuleCondition(
            RuleConditionKind.TARGET_CONSTRAINT,
            span,
            parameters_from_pairs((("target_in_objective_range", roll == "wound"),)),
        )
        effect = replace(
            clause.effects[0],
            parameters=parameters_from_pairs(
                (
                    ("attack_kind", "any"),
                    ("mandatory", True),
                    ("roll_type", roll),
                    ("reroll_unmodified_value", 1),
                )
            ),
        )
        clauses.append(
            replace(
                clause,
                target=replace(target, source_span=span),
                trigger=None,
                conditions=(gate,),
                effects=(effect,),
                unsupported_reason=None,
                diagnostics=(),
            )
        )
    return replace(rule, clauses=tuple(clauses), diagnostics=())


def bind_unit_attack_rerolls(rule: RuleIR) -> RuleIR:
    """Retain the full target alternative and split rolls sharing one printed trigger."""
    rolls: tuple[str, ...]
    keywords: tuple[str, ...]
    if rule.normalized_text == (
        "Each time a model in this unit makes an attack, re-roll a Hit roll of 1. "
        "If the target is within range of one or more objective markers, "
        "re-roll a Wound roll of 1 as well."
    ):
        return _bind_objective_pair(rule)
    if upgrade := _CONDITIONAL_UPGRADES.get(rule.normalized_text):
        return _bind_upgrade(rule, *upgrade)
    if strength := _STRENGTH_ATTACKS.get(rule.normalized_text):
        return _bind_strength_attack(rule, *strength)
    if paired := _TARGET_ONES.fullmatch(rule.normalized_text):
        return _bind_target_ones(rule, paired)
    model = _MODEL_HITS.get(rule.normalized_text)
    optional_pair = rule.normalized_text == (
        "Each time a model in this unit makes a ranged attack, that model can re-roll a Hit "
        "roll of 1 and re-roll a Wound roll of 1."
    )
    ones = optional_pair or rule.normalized_text == _RANGED_ONES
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
        keywords = () if optional_pair else ("MONSTER", "VEHICLE")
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
    elif not keywords:
        if clause.conditions or not optional_pair:
            raise RuleIRError("Ranged unit rerolls require an unrestricted attack target.")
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
            (("relationship", "attacking_unit"), ("own_shooting_phase", False))
            if optional_pair
            else (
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
                    ("mandatory", ones and not optional_pair),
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
