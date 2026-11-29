"""Compile the selected hit-target movement status found on retained datasheets."""

from __future__ import annotations

import re

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleParameterValue,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)

_POST_SHOOT_MOVEMENT_STATUS = re.compile(
    r"In your Shooting phase, after this (?P<subject>model|unit) has shot, "
    r"(?P<target>select one enemy (?:(?P<infantry>INFANTRY) )?unit"
    r"(?P<exclude> \(excluding MONSTERS and VEHICLES\))? hit by one or more of those attacks"
    r"(?P<weapon> made with squig-launchas)?)"
    r"(?:,? and roll one D6[.:] On a (?P<threshold>4)\+,|[.;]) "
    r"(?P<duration>until the end of your opponent's next turn), "
    r"(?P<status>that enemy unit is (?P<label>[a-z]+))\. "
    r"While a unit is (?P=label), "
    r"(?P<move>subtract 2\"? from (?:its|that unit's) Move characteristic),? and "
    r"(?P<rolls>subtract 2 from Advance and Charge rolls made for (?:it|that unit))\.",
    re.IGNORECASE,
)


def compile_post_shoot_movement_status_clauses(
    *,
    source_id: str,
    normalized_text: str,
) -> tuple[RuleClause, ...] | None:
    match = _POST_SHOOT_MOVEMENT_STATUS.fullmatch(normalized_text)
    if match is None:
        return None
    subject = "this_" + match["subject"].lower()
    trigger_parameters: list[tuple[str, RuleParameterValue]] = [
        ("edge", "after"),
        ("owner", "active_player"),
        ("phase", "shooting"),
        ("requires_ordinary_shooting", True),
        ("subject", subject),
        ("target_relationship", "hit_by_those_attacks"),
        ("timing_window", "just_after_friendly_unit_has_shot"),
    ]
    if match["weapon"] is not None:
        if subject != "this_model":
            return None
        trigger_parameters.extend(
            (("attacker_model_reference", subject), ("weapon_names", ("Squig launchas",)))
        )
    if match["threshold"] is not None:
        trigger_parameters.append(("post_selection_d6_threshold", int(match["threshold"])))

    target_parameters: list[tuple[str, RuleParameterValue]] = [
        ("allegiance", "enemy"),
        ("target_relationship", "hit_by_those_attacks"),
    ]
    if match["infantry"] is not None:
        target_parameters.append(("required_keyword", "INFANTRY"))
    if match["exclude"] is not None:
        target_parameters.append(("excluded_keywords", ("MONSTER", "VEHICLE")))

    selection_text = normalized_text[: match.start("status")].rstrip()
    selection_span = TextSpan(text=selection_text, start=0, end=len(selection_text))
    status = _span(match, "status")
    rolls = _span(match, "rolls")
    return (
        RuleClause(
            clause_id=f"{source_id}:clause:001",
            template_id="phase17c:selected-target-constraint",
            source_span=selection_span,
            trigger=RuleTrigger(
                kind=RuleTriggerKind.TIMING_WINDOW,
                source_span=selection_span,
                parameters=parameters_from_pairs(tuple(trigger_parameters)),
            ),
            target=RuleTargetSpec(
                kind=RuleTargetKind.ENEMY_UNIT,
                source_span=_span(match, "target"),
                parameters=parameters_from_pairs(tuple(target_parameters)),
            ),
        ),
        RuleClause(
            clause_id=f"{source_id}:clause:002",
            template_id="phase17c:selected-unit-movement-status",
            source_span=TextSpan(
                text=normalized_text[match.start("status") :],
                start=match.start("status"),
                end=len(normalized_text),
            ),
            target=RuleTargetSpec(kind=RuleTargetKind.SELECTED_UNIT, source_span=status),
            effects=(
                RuleEffectSpec(
                    kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                    source_span=status,
                    parameters=parameters_from_pairs(
                        (
                            ("rules_context", "movement_impairment"),
                            ("status", match["label"].lower()),
                        )
                    ),
                ),
                RuleEffectSpec(
                    kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
                    source_span=_span(match, "move"),
                    parameters=parameters_from_pairs(
                        (("characteristic", Characteristic.MOVEMENT.value), ("delta", -2))
                    ),
                ),
                *(
                    RuleEffectSpec(
                        kind=RuleEffectKind.MODIFY_DICE_ROLL,
                        source_span=rolls,
                        parameters=parameters_from_pairs((("delta", -2), ("roll_type", roll))),
                    )
                    for roll in ("advance", "charge")
                ),
            ),
            duration=RuleDuration(
                kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                source_span=_span(match, "duration"),
                parameters=parameters_from_pairs(
                    (
                        ("boundary", "end"),
                        ("endpoint", "turn"),
                        ("owner", "opponent"),
                        ("relative", "next"),
                    )
                ),
            ),
        ),
    )


def _span(match: re.Match[str], group: str) -> TextSpan:
    return TextSpan(text=match[group], start=match.start(group), end=match.end(group))
