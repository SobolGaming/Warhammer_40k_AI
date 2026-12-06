"""Vessels of Wrath Enhancements from World Eaters Faction Pack v1.3, page 4."""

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
from warhammer40k_core.rules.rule_templates import (
    DICE_ROLL_MODIFIER_TEMPLATE_ID,
    GRANT_ABILITY_TEMPLATE_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction_pack,
)

VESSELS_OF_WRATH_ID = faction_pack.VESSELS_OF_WRATH_ID
WORLD_EATERS_FACTION_ID = faction_pack.WORLD_EATERS_FACTION_ID
WORLD_EATERS_FACTION_KEYWORD = faction_pack.WORLD_EATERS_FACTION_KEYWORD

ARCHSLAUGHTERER_ID = "000009847002"
ARCHSLAUGHTERER_SOURCE_ID = f"{faction_pack.SOURCE_PACKAGE_ID}:p4:archslaughterer"
ARCHSLAUGHTERER_BLESSING_GRANT = f"{ARCHSLAUGHTERER_SOURCE_ID}:all-blessings"
GATEWAYS_TO_GLORY_ID = "000009847005"
GATEWAYS_TO_GLORY_SOURCE_ID = f"{faction_pack.SOURCE_PACKAGE_ID}:p4:gateways-to-glory"
DAEMON_PRINCE_KEYWORD = "DAEMON PRINCE"
GATEWAYS_MOVEMENT_KEYWORD = "MOBILE"
GATEWAYS_TO_GLORY_TEXT = (
    f"World Eaters Daemon Prince bearer only. The bearer has {GATEWAYS_MOVEMENT_KEYWORD}. "
    "Add 1 to the bearer's Charge rolls."
)


def vessels_enhancement_definitions() -> tuple[EnhancementDefinition, ...]:
    (mfm,) = (
        row
        for row in mfm_2026_10.faction_record(WORLD_EATERS_FACTION_ID).detachments
        if row.detachment_id == VESSELS_OF_WRATH_ID
    )
    prices = {row.enhancement_id: row for row in mfm.enhancements}
    return tuple(
        EnhancementDefinition(
            enhancement_id=enhancement_id,
            name=prices[slug].name,
            source_id=source_id,
            points=prices[slug].points,
            target_required_keywords=required_keywords,
            target_required_faction_keywords=(WORLD_EATERS_FACTION_KEYWORD,),
        )
        for slug, enhancement_id, source_id, required_keywords in (
            ("archslaughterer", ARCHSLAUGHTERER_ID, ARCHSLAUGHTERER_SOURCE_ID, ()),
            (
                "gateways-to-glory",
                GATEWAYS_TO_GLORY_ID,
                GATEWAYS_TO_GLORY_SOURCE_ID,
                (DAEMON_PRINCE_KEYWORD,),
            ),
        )
    )


def archslaughterer_rule_ir() -> RuleIR:
    text = (
        "World Eaters bearer. Once per battle per army, in your Command phase, "
        "you may activate every Blessing of Khorne for this unit until your next turn starts."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{ARCHSLAUGHTERER_SOURCE_ID}:rule",
        source_id=ARCHSLAUGHTERER_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="all-blessings",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("phase", "command"),
                        RuleParameter("edge", "during"),
                        RuleParameter("owner", "self"),
                        RuleParameter("optional", True),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.FREQUENCY_LIMIT,
                        span,
                        (
                            RuleParameter("activation_kind", "optional_ability_use"),
                            RuleParameter("usage_subject", "army"),
                            RuleParameter("scope", "battle"),
                            RuleParameter("max_uses", 1),
                        ),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", ARCHSLAUGHTERER_BLESSING_GRANT),),
                    ),
                    *(
                        RuleEffectSpec(
                            RuleEffectKind.MODIFY_MOVE_DISTANCE,
                            span,
                            (
                                RuleParameter("move_kind", move_kind),
                                RuleParameter("operation", "set_maximum"),
                                RuleParameter("distance_inches", 6),
                            ),
                        )
                        for move_kind in ("pile_in", "consolidate")
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (
                        RuleParameter("endpoint", "turn"),
                        RuleParameter("boundary", "start"),
                        RuleParameter("relative", "next"),
                        RuleParameter("owner", "self"),
                    ),
                ),
            ),
        ),
    )


def gateways_to_glory_charge_rule_ir() -> RuleIR:
    text = "Add 1 to this World Eaters Daemon Prince bearer's Charge rolls."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{GATEWAYS_TO_GLORY_SOURCE_ID}:charge",
        source_id=GATEWAYS_TO_GLORY_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="charge-roll",
                template_id=DICE_ROLL_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.DICE_ROLL,
                    span,
                    (RuleParameter("roll_type", "charge"),),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_DICE_ROLL,
                        span,
                        (RuleParameter("roll_type", "charge"), RuleParameter("delta", 1)),
                    ),
                ),
            ),
        ),
    )
