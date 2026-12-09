from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import cast

from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleClausePayload,
    RuleCondition,
    RuleConditionKind,
    RuleDurationPayload,
    RuleEffectKind,
    RuleEffectSpec,
    RuleEffectSpecPayload,
    RuleIR,
    RuleIRPayload,
    RuleParameter,
    RuleParameterPayload,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTargetSpecPayload,
    RuleTrigger,
    RuleTriggerKind,
    RuleTriggerPayload,
)
from warhammer40k_core.rules.rule_templates import (
    DICE_ROLL_MODIFIER_TEMPLATE_ID,
    REROLL_PERMISSION_TEMPLATE_ID,
)

SOURCE_PACKAGE_ID = "gw-11e-phase17e-faction-coverage-2026-27"

MERCURIAL_HOST_DETACHMENT_RULE_DESCRIPTOR_ID = "phase17e:emperors-children:mercurial-host:rule"
QUICKSILVER_GRACE_SOURCE_ROW_ID = "emperors-children:mercurial-host:rule"
QUICKSILVER_GRACE_SOURCE_RULE_ID = (
    f"{SOURCE_PACKAGE_ID}:phase17e:{QUICKSILVER_GRACE_SOURCE_ROW_ID}:source-text"
)
EMPERORS_CHILDREN_FACTION_KEYWORD = "EMPEROR'S CHILDREN"

STEEPED_IN_SUFFERING_SOURCE_ROW_ID = "enhancement:emperors-children:mercurial-host:000009998002"
INTOXICATING_MUSK_SOURCE_ROW_ID = "enhancement:emperors-children:mercurial-host:000009998003"
TACTICAL_PERFECTION_ID = "000009998004"
TACTICAL_PERFECTION_SOURCE_ROW_ID = (
    f"enhancement:emperors-children:mercurial-host:{TACTICAL_PERFECTION_ID}"
)
LOATHSOME_DEXTERITY_SOURCE_ROW_ID = "enhancement:emperors-children:mercurial-host:000009998005"
DICE_MODIFIER_ENHANCEMENT_SOURCE_ROW_IDS = frozenset(
    (STEEPED_IN_SUFFERING_SOURCE_ROW_ID, INTOXICATING_MUSK_SOURCE_ROW_ID)
)
PASSIVE_ENHANCEMENT_SOURCE_ROW_IDS = DICE_MODIFIER_ENHANCEMENT_SOURCE_ROW_IDS | {
    LOATHSOME_DEXTERITY_SOURCE_ROW_ID
}


def coverage_rule_ir_payload_by_descriptor_id(
    coverage_descriptor_id: str,
) -> RuleIRPayload | None:
    return _COVERAGE_RULE_IR_PAYLOADS_BY_DESCRIPTOR_ID.get(coverage_descriptor_id)


def coverage_rule_ir_hash_by_descriptor_id(coverage_descriptor_id: str) -> str | None:
    payload = coverage_rule_ir_payload_by_descriptor_id(coverage_descriptor_id)
    if payload is None:
        return None
    return payload["ir_hash"]


def supported_coverage_descriptor_ids() -> tuple[str, ...]:
    return tuple(sorted(_COVERAGE_RULE_IR_PAYLOADS_BY_DESCRIPTOR_ID))


def _quicksilver_grace_payload() -> RuleIRPayload:
    normalized_text = (
        "You can re-roll Advance rolls made for Emperor's Children units from your army."
    )
    source_text = "re-roll Advance rolls made for Emperor's Children units from your army"
    clauses = (
        cast(
            RuleClausePayload,
            {
                "clause_id": f"{QUICKSILVER_GRACE_SOURCE_RULE_ID}:effect:001",
                "template_id": REROLL_PERMISSION_TEMPLATE_ID,
                "source_span": _span(normalized_text, source_text),
                "trigger": _dice_roll_trigger(normalized_text),
                "conditions": [],
                "target": _target(normalized_text),
                "effects": [_reroll_effect(normalized_text)],
                "duration": _permanent_duration(normalized_text),
                "unsupported_reason": None,
                "diagnostics": [],
            },
        ),
    )
    return RuleIR(
        rule_id=QUICKSILVER_GRACE_SOURCE_RULE_ID,
        source_id=QUICKSILVER_GRACE_SOURCE_RULE_ID,
        normalized_text=normalized_text,
        parser_version="phase17c-rule-parser-v1",
        schema_version="phase17c-rule-ir-v1",
        clauses=tuple(RuleClause.from_payload(clause) for clause in clauses),
        diagnostics=(),
    ).to_payload()


def _dice_roll_trigger(normalized_text: str) -> RuleTriggerPayload:
    trigger_text = "Advance rolls made for Emperor's Children units from your army"
    return cast(
        RuleTriggerPayload,
        {
            "kind": "dice_roll",
            "source_span": _span(normalized_text, trigger_text),
            "parameters": [_parameter("roll_type", "advance")],
        },
    )


def _target(normalized_text: str) -> RuleTargetSpecPayload:
    target_text = "Emperor's Children units from your army"
    return cast(
        RuleTargetSpecPayload,
        {
            "kind": "this_unit",
            "source_span": _span(normalized_text, target_text),
            "parameters": [],
        },
    )


def _reroll_effect(normalized_text: str) -> RuleEffectSpecPayload:
    effect_text = "re-roll Advance rolls"
    return cast(
        RuleEffectSpecPayload,
        {
            "kind": "reroll_permission",
            "source_span": _span(normalized_text, effect_text),
            "parameters": [
                _parameter("roll_type", "advance_roll"),
                _parameter("timing_window", "after_advance_roll"),
                _parameter("required_faction_keyword", EMPERORS_CHILDREN_FACTION_KEYWORD),
            ],
        },
    )


def _permanent_duration(normalized_text: str) -> RuleDurationPayload:
    return cast(
        RuleDurationPayload,
        {
            "kind": "permanent",
            "source_span": _span(normalized_text, normalized_text),
            "parameters": [],
        },
    )


def _parameter(key: str, value: object) -> RuleParameterPayload:
    return cast(RuleParameterPayload, {"key": key, "value": value})


def _span(normalized_text: str, source_text: str) -> dict[str, str | int]:
    start = normalized_text.index(source_text)
    return {"text": source_text, "start": start, "end": start + len(source_text)}


def _roll_modifier_enhancement(
    source_row_id: str,
    text: str,
    target_text: str,
    effects: tuple[tuple[str, tuple[RuleParameter, ...]], ...],
) -> RuleIRPayload:
    source_id = f"{SOURCE_PACKAGE_ID}:phase17e:{source_row_id}:source-text"
    target_start = text.index(target_text)
    target = RuleTargetSpec(
        kind=RuleTargetKind.THIS_UNIT,
        source_span=TextSpan(target_text, target_start, target_start + len(target_text)),
    )
    return RuleIR(
        rule_id=source_id,
        source_id=source_id,
        normalized_text=text,
        parser_version="phase17c-rule-parser-v1",
        clauses=tuple(
            RuleClause(
                clause_id=f"{source_id}:effect:{index:03}",
                template_id=DICE_ROLL_MODIFIER_TEMPLATE_ID,
                source_span=TextSpan(text, 0, len(text)),
                target=target,
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.MODIFY_DICE_ROLL,
                        source_span=TextSpan(fragment, start, start + len(fragment)),
                        parameters=(
                            *parameters,
                            RuleParameter("requires_living_source_model", True),
                        ),
                    ),
                ),
            )
            for index, (fragment, parameters) in enumerate(effects, start=1)
            for start in (text.index(fragment),)
        ),
    ).to_payload()


def _steeped_in_suffering_payload() -> RuleIRPayload:
    return _roll_modifier_enhancement(
        STEEPED_IN_SUFFERING_SOURCE_ROW_ID,
        "Emperor's Children model only. Each time a model in the bearer's unit makes an attack "
        "that targets an enemy unit below its Starting Strength, add 1 to the Hit roll. If that "
        "target is also Below Half-strength, add 1 to the Wound roll as well.",
        "the bearer's unit",
        (
            (
                "below its Starting Strength, add 1 to the Hit roll",
                (
                    RuleParameter("delta", 1),
                    RuleParameter("roll_type", "hit"),
                    RuleParameter("target_constraint", "target_unit_below_starting_strength"),
                ),
            ),
            (
                "Below Half-strength, add 1 to the Wound roll",
                (
                    RuleParameter("delta", 1),
                    RuleParameter("roll_type", "wound"),
                    RuleParameter("target_constraint", "target_unit_below_half_strength"),
                ),
            ),
        ),
    )


def _intoxicating_musk_payload() -> RuleIRPayload:
    return _roll_modifier_enhancement(
        INTOXICATING_MUSK_SOURCE_ROW_ID,
        "Emperor's Children model only. Each time a melee attack targets the bearer's unit, "
        "if the Strength characteristic of that attack is greater than the Toughness "
        "characteristic of that unit, subtract 1 from the Wound roll.",
        "the bearer's unit",
        (
            (
                "subtract 1 from the Wound roll",
                (
                    RuleParameter("attack_role", "target"),
                    RuleParameter("weapon_scope", "melee"),
                    RuleParameter("delta", -1),
                    RuleParameter("roll_type", "wound"),
                    RuleParameter(
                        "target_constraint", "attack_strength_greater_than_target_toughness"
                    ),
                ),
            ),
        ),
    )


def _loathsome_dexterity_payload() -> RuleIRPayload:
    row = LOATHSOME_DEXTERITY_SOURCE_ROW_ID
    source_id = f"{SOURCE_PACKAGE_ID}:phase17e:{row}:source-text"
    text = (
        "Emperor's Children model only. Each time a model in the bearer's unit makes a Normal, "
        "Advance or Fall Back move, it can move through enemy models. When doing so, it can move "
        "within Engagement Range of such models but cannot end that move within Engagement Range "
        "of them, and any Desperate Escape test is automatically passed."
    )
    span = TextSpan(text, 0, len(text))
    return RuleIR(
        rule_id=source_id,
        source_id=source_id,
        normalized_text=text,
        parser_version="phase17c-rule-parser-v1",
        clauses=(
            RuleClause(
                clause_id=f"{source_id}:effect:001",
                template_id="phase17c:movement-transit-permission",
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
                        source_span=span,
                        parameters=(
                            RuleParameter("permission", "move_through_models"),
                            RuleParameter("movement_modes", ("advance", "fall_back", "normal")),
                            RuleParameter("model_allegiance", "enemy"),
                            RuleParameter("enemy_engagement_range_transit", True),
                            RuleParameter("enemy_engagement_range_end_allowed", False),
                            RuleParameter("desperate_escape_tests_auto_passed", True),
                        ),
                    ),
                ),
            ),
        ),
    ).to_payload()


def tactical_perfection_rule_ir() -> RuleIR:
    source_id = f"{SOURCE_PACKAGE_ID}:phase17e:{TACTICAL_PERFECTION_SOURCE_ROW_ID}:source-text"
    text = (
        "Emperor's Children model only. After both players have deployed their armies, select up "
        "to two EMPEROR'S CHILDREN units from your army and redeploy them. When doing so, you can "
        "set those units up in Strategic Reserves if you wish, regardless of how many units are "
        "already in Strategic Reserves."
    )
    span = TextSpan(text, 0, len(text))
    return RuleIR(
        rule_id=source_id,
        source_id=source_id,
        normalized_text=text,
        parser_version="phase17c-rule-parser-v1",
        clauses=(
            RuleClause(
                clause_id=f"{source_id}:effect:001",
                template_id="phase17c:placement-permission-restriction",
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.SETUP,
                    span,
                    (
                        RuleParameter("edge", "after"),
                        RuleParameter("timing_window", "after_both_armies_deployed"),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        span,
                        (
                            RuleParameter("gate_subject", "source_unit"),
                            RuleParameter(
                                "relationship", "source_unit_or_embarked_transport_on_battlefield"
                            ),
                        ),
                    ),
                    RuleCondition(
                        RuleConditionKind.FREQUENCY_LIMIT,
                        span,
                        (RuleParameter("scope", "battle"), RuleParameter("maximum_uses", 2)),
                    ),
                ),
                target=RuleTargetSpec(
                    RuleTargetKind.FRIENDLY_UNIT,
                    span,
                    (
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("required_keyword", EMPERORS_CHILDREN_FACTION_KEYWORD),
                    ),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.PLACEMENT_PERMISSION,
                        span,
                        (
                            RuleParameter("action", "redeploy"),
                            RuleParameter("allowed", True),
                            RuleParameter("maximum_units", 2),
                        ),
                    ),
                    RuleEffectSpec(
                        RuleEffectKind.PLACEMENT_PERMISSION,
                        span,
                        (
                            RuleParameter("action", "redeploy_to_strategic_reserves"),
                            RuleParameter("allowed", True),
                            RuleParameter("maximum_units", 2),
                            RuleParameter("ignore_strategic_reserves_limit", True),
                            RuleParameter("placement_kind", "strategic_reserves"),
                        ),
                    ),
                ),
            ),
        ),
    )


def _coverage_payloads() -> Mapping[str, RuleIRPayload]:
    return MappingProxyType(
        {
            MERCURIAL_HOST_DETACHMENT_RULE_DESCRIPTOR_ID: _quicksilver_grace_payload(),
            f"phase17e:{STEEPED_IN_SUFFERING_SOURCE_ROW_ID}": _steeped_in_suffering_payload(),
            f"phase17e:{INTOXICATING_MUSK_SOURCE_ROW_ID}": _intoxicating_musk_payload(),
            f"phase17e:{LOATHSOME_DEXTERITY_SOURCE_ROW_ID}": _loathsome_dexterity_payload(),
        }
    )


_COVERAGE_RULE_IR_PAYLOADS_BY_DESCRIPTOR_ID = _coverage_payloads()
