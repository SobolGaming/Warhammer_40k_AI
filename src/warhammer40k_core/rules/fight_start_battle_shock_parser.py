"""Compile source wording for mandatory Fight-start Battle-shock tests."""

from __future__ import annotations

import re

from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleEffectSpec,
    RuleParameterValue,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)

FIGHT_START_BATTLE_SHOCK_TEMPLATE = "phase17c:fight-start-engaged-enemy-battle-shock"
FIGHT_START_BEARER_AURA_BATTLE_SHOCK_TEMPLATE = "phase17c:fight-start-bearer-aura-battle-shock"
FIGHT_START_BEARER_ENGAGEMENT_TEMPLATE = "phase17c:fight-start-bearer-engagement-battle-shock"
FIGHT_START_BEARER_ENGAGEMENT_TARGET = (
    ("scope", "each_enemy_unit"),
    ("range", "engagement_range"),
    ("anchor", "bearer_model"),
)
_BEARER_ENGAGEMENT_RULE = (
    "At the start of the Fight phase, each enemy unit within Engagement Range of this model "
    "must take a Battle-shock test, subtracting 1 from that test if that enemy unit is "
    "Below Half-strength."
)
FIGHT_START_BATTLE_SHOCK_TRIGGER = (("edge", "start"), ("phase", "fight"))
FIGHT_START_BATTLE_SHOCK_TARGET = (
    ("scope", "each_enemy_unit"),
    ("range", "engagement_range"),
    ("anchor", "one_or_more_friendly_units_with_ability"),
)
FIGHT_START_BEARER_AURA_TARGET = (
    ("scope", "each_enemy_unit"),
    ("range", "numeric_range"),
    ("anchor", "bearer_model"),
)
_BEARER_AURA_RULE = re.compile(
    r"At the start of the Fight phase, every enemy unit \(excluding MONSTERS and VEHICLES\) "
    r'within (?P<distance>[1-9][0-9]*)" of this model must take a Battle-shock test\.',
    re.IGNORECASE,
)
_ENGAGED_RULE = re.compile(
    r"At the start of the Fight phase, each enemy unit within Engagement Range "
    r"of one or more units from your army with this ability must take a Battle-shock test"
    r"(?P<penalty>, subtracting 1 from the result if that enemy unit is Below Half-strength)?\.",
    re.IGNORECASE,
)


def compile_fight_start_bearer_engagement(
    *, source_id: str, normalized_text: str
) -> tuple[RuleClause, ...] | None:
    if normalized_text != _BEARER_ENGAGEMENT_RULE:
        return None
    return _compile(
        source_id=source_id,
        normalized_text=normalized_text,
        template_id=FIGHT_START_BEARER_ENGAGEMENT_TEMPLATE,
        target_parameters=FIGHT_START_BEARER_ENGAGEMENT_TARGET,
        delta=-1,
    )


def compile_fight_start_engaged_enemy_battle_shock(
    *, source_id: str, normalized_text: str
) -> tuple[RuleClause, ...] | None:
    match = _ENGAGED_RULE.fullmatch(normalized_text)
    if match is None:
        return None
    return _compile(
        source_id=source_id,
        normalized_text=normalized_text,
        template_id=FIGHT_START_BATTLE_SHOCK_TEMPLATE,
        target_parameters=FIGHT_START_BATTLE_SHOCK_TARGET,
        delta=-1 if match["penalty"] else 0,
    )


def compile_fight_start_bearer_aura_battle_shock(
    *, source_id: str, normalized_text: str
) -> tuple[RuleClause, ...] | None:
    match = _BEARER_AURA_RULE.fullmatch(normalized_text)
    if match is None:
        return None
    return _compile(
        source_id=source_id,
        normalized_text=normalized_text,
        template_id=FIGHT_START_BEARER_AURA_BATTLE_SHOCK_TEMPLATE,
        target_parameters=(
            *FIGHT_START_BEARER_AURA_TARGET,
            ("distance_inches", int(match["distance"])),
            ("excluded_keywords", ("MONSTER", "VEHICLE")),
        ),
        delta=0,
    )


def _compile(
    *,
    source_id: str,
    normalized_text: str,
    template_id: str,
    target_parameters: tuple[tuple[str, RuleParameterValue], ...],
    delta: int,
) -> tuple[RuleClause, ...]:
    span = TextSpan(text=normalized_text, start=0, end=len(normalized_text))
    return (
        RuleClause(
            clause_id=f"{source_id}:clause:001",
            template_id=template_id,
            source_span=span,
            trigger=RuleTrigger(
                kind=RuleTriggerKind.TIMING_WINDOW,
                source_span=span,
                parameters=parameters_from_pairs(FIGHT_START_BATTLE_SHOCK_TRIGGER),
            ),
            target=RuleTargetSpec(
                kind=RuleTargetKind.ENEMY_UNIT,
                source_span=span,
                parameters=parameters_from_pairs(target_parameters),
            ),
            effects=(
                RuleEffectSpec(
                    kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                    source_span=span,
                    parameters=parameters_from_pairs(
                        (
                            ("rules_context", "battle_shock"),
                            ("status", "force_battle_shock_test"),
                            ("below_half_strength_roll_delta", delta),
                        )
                    ),
                ),
            ),
        ),
    )
