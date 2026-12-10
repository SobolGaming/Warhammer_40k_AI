"""Structured Goretrack Onslaught sources and September v1.3 errata."""

from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
)
from warhammer40k_core.rules.rule_templates import GRANT_ABILITY_TEMPLATE_ID
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09,
)

DETACHMENT_ID = "goretrack-onslaught"
APP_SOURCE_PREFIX = f"40k.app:world-eaters:{DETACHMENT_ID}"
APP_OBSERVATION_SHA256 = "de9381b40cd106dd1186ff0e591da573fee8f5886c546eb795f7d9c8b7271b6f"
RUSH_TO_THE_FRAY_SOURCE_ID = f"{APP_SOURCE_PREFIX}:rush-to-the-fray"
RUSH_TO_THE_FRAY_CHARGE_BONUS = 1

SMASH_THROUGH_ID = "000010087003"
SMASH_THROUGH_SOURCE_ID = f"{APP_SOURCE_PREFIX}:smash-through"


def smash_through_rule_ir() -> RuleIR:
    text = "The vehicle may move through terrain horizontally on Normal and Advance moves."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{SMASH_THROUGH_SOURCE_ID}:rule",
        source_id=SMASH_THROUGH_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-goretrack-v995",
        clauses=(
            RuleClause(
                clause_id="normal-and-advance-terrain-transit",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
                        span,
                        (
                            RuleParameter(
                                "permission", "move_horizontally_through_terrain_features"
                            ),
                            RuleParameter("movement_modes", ("normal", "advance")),
                            RuleParameter("terrain_features", True),
                        ),
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"),),
                ),
            ),
        ),
    )


MURDEROUS_ONSLAUGHT_ID = "murderous-onslaught"
MURDEROUS_ONSLAUGHT_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{MURDEROUS_ONSLAUGHT_ID}"


def murderous_onslaught_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=MURDEROUS_ONSLAUGHT_ID,
        name="Murderous Onslaught",
        source_id=MURDEROUS_ONSLAUGHT_SOURCE_ID,
        points=5,
        target_required_faction_keywords=("WORLD EATERS",),
    )


INFERNAL_INFUSION_ID = "infernal-infusion"
INFERNAL_INFUSION_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{INFERNAL_INFUSION_ID}"


def infernal_infusion_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=INFERNAL_INFUSION_ID,
        name="Infernal Infusion",
        source_id=INFERNAL_INFUSION_SOURCE_ID,
        points=25,
        target_required_faction_keywords=("WORLD EATERS",),
    )


def infernal_infusion_rule_ir() -> RuleIR:
    text = (
        "At Fight start, the bearer may grant their unit Fights First for the phase "
        "once per battle."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{INFERNAL_INFUSION_SOURCE_ID}:rule",
        source_id=INFERNAL_INFUSION_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-goretrack-v995",
        clauses=(
            RuleClause(
                clause_id="infernal-infusion-fight-start",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("edge", "start"),
                        RuleParameter("phase", "fight"),
                        RuleParameter("optional", True),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.FREQUENCY_LIMIT,
                        span,
                        (
                            RuleParameter("activation_kind", "optional_ability_use"),
                            RuleParameter("scope", "battle"),
                            RuleParameter("max_uses", 1),
                            RuleParameter("usage_subject", "bearer"),
                        ),
                    ),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", "fights_first"),),
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"),),
                ),
            ),
        ),
    )


FULL_THROTTLE_ASSAULT_ID = "000010087005"
FULL_THROTTLE_ASSAULT_SOURCE_ID = f"{APP_SOURCE_PREFIX}:full-throttle-assault"


AGGRESSIVE_DEPLOYMENT_ID = "aggressive-deployment"
AGGRESSIVE_DEPLOYMENT_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{AGGRESSIVE_DEPLOYMENT_ID}"
AGGRESSIVE_DEPLOYMENT_SCOUT_INCHES = 9


def aggressive_deployment_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=AGGRESSIVE_DEPLOYMENT_ID,
        name="Aggressive Deployment",
        source_id=AGGRESSIVE_DEPLOYMENT_SOURCE_ID,
        points=20,
        target_required_faction_keywords=("WORLD EATERS",),
    )


UNRELENTING_ADVANCE_ID = "000010087006"
UNRELENTING_ADVANCE_SOURCE_ID = f"{APP_SOURCE_PREFIX}:unrelenting-advance"
FURY_UNLEASHED_ID = "000010087007"
FURY_UNLEASHED_SOURCE_ID = (
    f"{world_eaters_faction_pack_2026_09.SOURCE_PACKAGE_ID}:p7:fury-unleashed"
)
FURY_UNLEASHED_SURGE_BONUS_INCHES = 2
AGGRESSIVE_DISEMBARKATION_ID = "000010087004"
AGGRESSIVE_DISEMBARKATION_SOURCE_ID = f"{APP_SOURCE_PREFIX}:aggressive-disembarkation"
AGGRESSIVE_DISEMBARKATION_INCHES = 6


def unrelenting_advance_rule_ir() -> RuleIR:
    text = "A friendly Vehicle hit by that enemy unit can make a Normal move up to 6 inches."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{UNRELENTING_ADVANCE_SOURCE_ID}:rule",
        source_id=UNRELENTING_ADVANCE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-goretrack-v995",
        clauses=(
            RuleClause(
                clause_id="fixed-vehicle-reaction-move",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "triggered_normal_move"),
                            RuleParameter("fixed_distance_inches", 6),
                            RuleParameter(
                                "source_event_id_context_key",
                                "attack_sequence_completed_event_id",
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )


ENDLESS_PURSUIT_ID = "000010087002"
ENDLESS_PURSUIT_SOURCE_ID = f"{APP_SOURCE_PREFIX}:endless-pursuit-of-violence"
ENDLESS_PURSUIT_EMBARK_INCHES = 6


UNLEASH_HELL_ID = "unleash-hell"
UNLEASH_HELL_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{UNLEASH_HELL_ID}"
UNLEASH_HELL_VEHICLE_RANGE_INCHES = 6


def unleash_hell_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=UNLEASH_HELL_ID,
        name="Unleash Hell",
        source_id=UNLEASH_HELL_SOURCE_ID,
        points=10,
        target_required_faction_keywords=("WORLD EATERS",),
    )


def aggressive_disembarkation_rule_ir() -> RuleIR:
    return _paid_transport_disembark_rule_ir(
        AGGRESSIVE_DISEMBARKATION_SOURCE_ID,
        "One embarked World Eaters unit can disembark wholly within 6 inches of the Rhino "
        "and may set up within Engagement Range.",
    )


def fury_unleashed_rule_ir() -> RuleIR:
    return _paid_transport_disembark_rule_ir(
        FURY_UNLEASHED_SOURCE_ID,
        "One embarked Khorne Berzerkers unit can disembark and then Surge up to D6+2 inches.",
    )


def _paid_transport_disembark_rule_ir(source_id: str, text: str) -> RuleIR:
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-world-eaters-goretrack-v995",
        clauses=(
            RuleClause(
                clause_id="transport-cargo-disembark",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", "paid_transport_disembark"),),
                    ),
                ),
            ),
        ),
    )


def enhancement_definitions() -> tuple[EnhancementDefinition, ...]:
    return (
        murderous_onslaught_definition(),
        aggressive_deployment_definition(),
        unleash_hell_definition(),
        infernal_infusion_definition(),
    )
