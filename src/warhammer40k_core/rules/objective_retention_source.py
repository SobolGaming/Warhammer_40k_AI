from __future__ import annotations

import re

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

_COMMAND_END_CONTROL = re.compile(
    r"(?P<timing>At the end of your Command phase), "
    r"(?P<condition>if (?P<unit>this unit) is within range of an objective marker you control), "
    r"(?P<effect>that objective marker remains under your control until your opponent's "
    r"Level of Control over that objective marker is greater than yours at the end of a phase)\.",
    re.IGNORECASE,
)


def command_end_objective_retention_ir(*, source_id: str, normalized_text: str) -> RuleIR | None:
    match = _COMMAND_END_CONTROL.fullmatch(normalized_text)
    if match is None:
        return None

    def span(group: str | int) -> TextSpan:
        return TextSpan(text=match.group(group), start=match.start(group), end=match.end(group))

    return RuleIR(
        rule_id=source_id,
        source_id=source_id,
        normalized_text=normalized_text,
        parser_version="command-end-objective-retention-v1",
        clauses=(
            RuleClause(
                clause_id=f"{source_id}:clause:1",
                template_id="phase17n:command-end-sticky-objective-control",
                source_span=span(0),
                trigger=RuleTrigger(
                    kind=RuleTriggerKind.TIMING_WINDOW,
                    source_span=span("timing"),
                    parameters=parameters_from_pairs(
                        (
                            ("edge", "end"),
                            ("owner", "active_player"),
                            ("phase", "command"),
                            ("subject", "this_unit"),
                        )
                    ),
                ),
                conditions=(
                    RuleCondition(
                        kind=RuleConditionKind.TARGET_CONSTRAINT,
                        source_span=span("condition"),
                        parameters=parameters_from_pairs(
                            (
                                ("gate_subject", "source_unit"),
                                ("relationship", "source_unit_within_controlled_objective"),
                            )
                        ),
                    ),
                ),
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span("unit")),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        source_span=span("effect"),
                        parameters=parameters_from_pairs(
                            (
                                (
                                    "objective_scope",
                                    "controlled_objective_within_source_unit_range",
                                ),
                                (
                                    "retention_end_condition",
                                    "opponent_level_of_control_greater_than_source_player",
                                ),
                                ("status", "sticky_objective_control"),
                            )
                        ),
                    ),
                ),
            ),
        ),
    )
