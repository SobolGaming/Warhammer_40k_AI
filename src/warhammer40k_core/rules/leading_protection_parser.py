"""Bind a led unit's passive protection and its conditional replacement together."""

import re

from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleTargetKind,
    RuleTargetSpec,
    parameters_from_pairs,
)

_LED_PROTECTION = re.compile(
    r"(?P<condition>While this model is leading a unit), models in (?P<target>that unit) "
    r"have the Feel No Pain (?P<base>[2-6])\+ ability\. If that unit destroys one or more "
    r"enemy units in the Fight phase, until the end of the battle, models in that unit "
    r"have the Feel No Pain (?P<replacement>[2-6])\+ ability instead\.",
    re.IGNORECASE,
)


def compile_leading_protection(
    *, source_id: str, normalized_text: str
) -> tuple[RuleClause, ...] | None:
    match = _LED_PROTECTION.fullmatch(normalized_text)
    if match is None:
        return None
    whole = TextSpan(text=normalized_text, start=0, end=len(normalized_text))
    return (
        RuleClause(
            clause_id=f"{source_id}:clause:001",
            source_span=whole,
            template_id="phase17c:grant-ability",
            conditions=(
                RuleCondition(
                    kind=RuleConditionKind.TARGET_CONSTRAINT,
                    source_span=TextSpan(
                        text=match["condition"], start=0, end=match.end("condition")
                    ),
                    parameters=parameters_from_pairs(
                        (("relationship", "this_model_leading_unit"),)
                    ),
                ),
            ),
            target=RuleTargetSpec(
                kind=RuleTargetKind.SELECTED_UNIT,
                source_span=TextSpan(
                    text=match["target"], start=match.start("target"), end=match.end("target")
                ),
            ),
            effects=(
                RuleEffectSpec(
                    kind=RuleEffectKind.GRANT_ABILITY,
                    source_span=whole,
                    parameters=parameters_from_pairs(
                        (
                            ("ability", "Feel No Pain"),
                            ("threshold", int(match["base"])),
                            (
                                "after_enemy_unit_destroyed_in_fight_until_battle_end",
                                int(match["replacement"]),
                            ),
                        )
                    ),
                ),
            ),
        ),
    )
