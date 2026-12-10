"""Structured Possessed Slaughterband sources and September v1.3 errata."""

from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)
from warhammer40k_core.rules.rule_templates import (
    CONTEXTUAL_STATUS_TEMPLATE_ID,
    DICE_ROLL_MODIFIER_TEMPLATE_ID,
    GRANT_ABILITY_TEMPLATE_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09,
)

DETACHMENT_ID = "possessed-slaughterband"
APP_SOURCE_PREFIX = f"40k.app:world-eaters:{DETACHMENT_ID}"
APP_OBSERVATION_SHA256 = "d1222f4b3f71504e2b31f54cc2887df57cfc1b28a9ffe85122c36a8f658a732d"
ERRATA_SOURCE_PREFIX = f"{world_eaters_faction_pack_2026_09.SOURCE_PACKAGE_ID}:p7"
BRAZEN_FURY_SOURCE_ID = f"{ERRATA_SOURCE_PREFIX}:brazen-fury"
DAEMONIC_RESISTANCE_ID = "000010083002"
DAEMONIC_RESISTANCE_SOURCE_ID = f"{APP_SOURCE_PREFIX}:daemonic-resistance"


def daemonic_resistance_rule_ir() -> RuleIR:
    text = "Attacks against the targeted unit suffer a penalty of 1 to wound this phase."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{DAEMONIC_RESISTANCE_SOURCE_ID}:rule",
        source_id=DAEMONIC_RESISTANCE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="incoming-wound-penalty",
                template_id=DICE_ROLL_MODIFIER_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_DICE_ROLL,
                        span,
                        (RuleParameter("roll_type", "wound"), RuleParameter("delta", -1)),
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


WARP_STALKERS_ID = "000010083006"
WARP_STALKERS_SOURCE_ID = f"{ERRATA_SOURCE_PREFIX}:warp-stalkers"


def warp_stalkers_rule_ir() -> RuleIR:
    text = (
        "This phase, models may cross enemy models other than Monsters and Vehicles, "
        "and cross their Engagement Range. Only a Charge may end there. "
        "The unit automatically passes Desperate Escape tests."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{WARP_STALKERS_SOURCE_ID}:rule",
        source_id=WARP_STALKERS_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="enemy-model-transit",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=tuple(
                    RuleEffectSpec(
                        RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
                        span,
                        (
                            RuleParameter("permission", "move_through_models"),
                            RuleParameter("movement_modes", modes),
                            RuleParameter("model_allegiance", "enemy"),
                            RuleParameter("excluded_model_keyword_any", ("MONSTER", "VEHICLE")),
                            RuleParameter("enemy_engagement_range_transit", True),
                            RuleParameter("enemy_engagement_range_end_allowed", can_end_engaged),
                            RuleParameter("desperate_escape_tests_auto_passed", True),
                        ),
                    )
                    for modes, can_end_engaged in (
                        (("normal", "advance", "fall_back"), False),
                        (("charge",), True),
                    )
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"),),
                ),
            ),
        ),
    )


RAPID_MANIFESTATION_ID = "000010083005"
RAPID_MANIFESTATION_SOURCE_ID = f"{ERRATA_SOURCE_PREFIX}:rapid-manifestation"
RAPID_MANIFESTATION_DISTANCE = 6.0
RAPID_MANIFESTATION_ARRIVAL_ABILITY = "reserve_arrival_distance"
RAPID_MANIFESTATION_RESTRICTION = "rapid_manifestation_charge_restriction"


def rapid_manifestation_rule_ir() -> RuleIR:
    text = (
        "Set up the arriving Exalted Eightbound more than six inches horizontally from all "
        "enemy units. The unit cannot charge this turn."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{RAPID_MANIFESTATION_SOURCE_ID}:rule",
        source_id=RAPID_MANIFESTATION_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="01-deep-strike-distance",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", RAPID_MANIFESTATION_ARRIVAL_ABILITY),),
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"),),
                ),
            ),
            RuleClause(
                clause_id="02-cannot-declare-charge",
                template_id=CONTEXTUAL_STATUS_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        span,
                        (
                            RuleParameter("status", "unit_action_restriction"),
                            RuleParameter("effect_kind", RAPID_MANIFESTATION_RESTRICTION),
                            RuleParameter("charge_forbidden", True),
                            RuleParameter("embark_transport_forbidden", False),
                        ),
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "turn"),),
                ),
            ),
        ),
    )


KILLING_CLARITY_ID = "killing-clarity"
KILLING_CLARITY_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{KILLING_CLARITY_ID}"
KILLING_CLARITY_ROLL_THRESHOLD = 4


def killing_clarity_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=KILLING_CLARITY_ID,
        name="Killing Clarity",
        source_id=KILLING_CLARITY_SOURCE_ID,
        points=15,
        target_required_keywords=("DAEMON",),
        target_required_faction_keywords=(
            world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD,
        ),
    )


FRENZIED_FOCUS_ID = "frenzied-focus"
FRENZIED_FOCUS_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{FRENZIED_FOCUS_ID}"


def frenzied_focus_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=FRENZIED_FOCUS_ID,
        name="Frenzied Focus",
        source_id=FRENZIED_FOCUS_SOURCE_ID,
        points=20,
        target_required_keywords=("DAEMON",),
        target_required_faction_keywords=(
            world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD,
        ),
    )


def frenzied_focus_rule_ir() -> RuleIR:
    text = "Models in the bearer's unit score Critical Hits on unmodified hit rolls of 5 or 6."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{FRENZIED_FOCUS_SOURCE_ID}:rule",
        source_id=FRENZIED_FOCUS_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="critical-hit-with-living-bearer",
                template_id=CONTEXTUAL_STATUS_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        span,
                        (
                            RuleParameter("status", "critical_hit_threshold"),
                            RuleParameter("roll_type", "hit"),
                            RuleParameter("attack_role", "attacker"),
                            RuleParameter("critical_threshold", 5),
                            RuleParameter("requires_living_source_model", True),
                        ),
                    ),
                ),
            ),
        ),
    )


MALICIOUS_VIGOUR_ID = "malicious-vigour"
MALICIOUS_VIGOUR_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{MALICIOUS_VIGOUR_ID}"
MALICIOUS_VIGOUR_SURGE_DISTANCE = 6


def malicious_vigour_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=MALICIOUS_VIGOUR_ID,
        name="Malicious Vigour",
        source_id=MALICIOUS_VIGOUR_SOURCE_ID,
        points=30,
        target_required_keywords=("SLAUGHTERBOUND",),
    )


VIOLENT_DEMISE_ID = "violent-demise"
VIOLENT_DEMISE_SOURCE_ID = f"{APP_SOURCE_PREFIX}:{VIOLENT_DEMISE_ID}"


def violent_demise_definition() -> EnhancementDefinition:
    return EnhancementDefinition(
        enhancement_id=VIOLENT_DEMISE_ID,
        name="Violent Demise",
        source_id=VIOLENT_DEMISE_SOURCE_ID,
        points=10,
        target_required_keywords=("DAEMON",),
        target_required_faction_keywords=(
            world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD,
        ),
    )


def violent_demise_rule_ir() -> RuleIR:
    text = "The bearer uses Deadly Demise D3+1 and triggers it on 2+."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{VIOLENT_DEMISE_SOURCE_ID}:rule",
        source_id=VIOLENT_DEMISE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="violent-demise-replacement",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "deadly_demise_modifier"),
                            RuleParameter("trigger_roll_threshold", 2),
                            RuleParameter("conditional_mortal_wounds_kind", "d3"),
                            RuleParameter("conditional_mortal_wounds_modifier", 1),
                            RuleParameter("condition", "always"),
                            RuleParameter("replaces_existing_deadly_demise", True),
                        ),
                    ),
                ),
            ),
        ),
    )


IMMORTAL_FURY_ID = "000010083004"
IMMORTAL_FURY_SOURCE_ID = f"{APP_SOURCE_PREFIX}:immortal-fury"


def immortal_fury_rule_ir() -> RuleIR:
    text = "This phase, a destroyed model that has not fought may fight after the attacking unit."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{IMMORTAL_FURY_SOURCE_ID}:rule",
        source_id=IMMORTAL_FURY_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="retain-unfought-destroyed-models",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "retained_destruction_attack"),
                            RuleParameter("actions", ("fight",)),
                            RuleParameter("optional", True),
                            RuleParameter("requires_not_shot_or_fought_this_phase", True),
                            RuleParameter("shooting_hazardous_tests_automatically_pass", False),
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


DAEMONIC_STRENGTH_ID = "000010083003"
DAEMONIC_STRENGTH_SOURCE_ID = f"{APP_SOURCE_PREFIX}:daemonic-strength"
DAEMONIC_STRENGTH_ABILITY = "daemonic_strength_allocated_damage"


def daemonic_strength_rule_ir() -> RuleIR:
    text = (
        "This Fight phase, Eightbound gain 1 Damage against allocated non-Monster and "
        "non-Vehicle models. Exalted Eightbound gain 1 Damage against Monster or Vehicle models."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{DAEMONIC_STRENGTH_SOURCE_ID}:rule",
        source_id=DAEMONIC_STRENGTH_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="allocated-model-damage",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", DAEMONIC_STRENGTH_ABILITY),),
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


HORRIFYING_VIOLENCE_ID = "000010083007"
HORRIFYING_VIOLENCE_SOURCE_ID = f"{APP_SOURCE_PREFIX}:horrifying-violence"


def horrifying_violence_rule_ir() -> RuleIR:
    text = "Each enemy unit engaged with the chosen Possessed unit takes a Battle-shock test at -1."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{HORRIFYING_VIOLENCE_SOURCE_ID}:rule",
        source_id=HORRIFYING_VIOLENCE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterband-v995",
        clauses=(
            RuleClause(
                clause_id="engaged-enemy-battle-shock",
                template_id=CONTEXTUAL_STATUS_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        span,
                        (
                            RuleParameter("status", "force_battle_shock_test"),
                            RuleParameter("forces_engaged_enemy_battle_shock", True),
                            RuleParameter("battle_shock_delta", -1),
                        ),
                    ),
                ),
            ),
        ),
    )


def enhancement_definitions() -> tuple[EnhancementDefinition, ...]:
    return (
        malicious_vigour_definition(),
        killing_clarity_definition(),
        frenzied_focus_definition(),
        violent_demise_definition(),
    )
