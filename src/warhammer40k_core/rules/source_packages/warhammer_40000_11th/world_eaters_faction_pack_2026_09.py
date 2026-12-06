"""Selected rules from the World Eaters Faction Pack v1.3, 30 September 2026."""

from dataclasses import dataclass
from types import MappingProxyType

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.weapon_profiles import WeaponKeyword
from warhammer40k_core.rules.parsed_tokens import TextSpan, parse_normalized_tokens
from warhammer40k_core.rules.rule_compiler import compile_normalized_rule_text
from warhammer40k_core.rules.rule_ir import (
    APPLY_ON_ATTACK_ALLOCATION_PARAMETER,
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
    CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
    DESPERATE_ESCAPE_TEMPLATE_ID,
    DICE_ROLL_MODIFIER_TEMPLATE_ID,
    GRANT_ABILITY_TEMPLATE_ID,
    OUT_OF_PHASE_ACTION_TEMPLATE_ID,
    REROLL_PERMISSION_TEMPLATE_ID,
    WEAPON_ABILITY_GRANT_TEMPLATE_ID,
)

SOURCE_PACKAGE_ID = "gw-11e-world-eaters-faction-pack-2026-09-v1.3"
OFFICIAL_PDF_SHA256 = "93e29f1b166d2a06fafa37a543890e56ae59c712b73b5a1e26f0a1c1ecf6a8e9"

WORLD_EATERS_FACTION_ID = "world-eaters"
WORLD_EATERS_FACTION_KEYWORD = "WORLD EATERS"

BERZERKER_WARBAND_ID = "berzerker-warband"
# The retained datasheet row agrees with the indexed 40k.app card. September
# adds FRAME to this datasheet without changing the Idol's round-start wording.
KHORNE_LORD_OF_SKULLS_DATASHEET_ID = "000002642"
IDOL_OF_BLESSED_BLOOD_ABILITY_ID = f"{KHORNE_LORD_OF_SKULLS_DATASHEET_ID}:idol-of-blessed-blood"

BLOOD_SURGE_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p8:blood-surge"

# Andrzej identified the supplied 40k.app six-card set as App-data v995
# (Library libfile_ef16d640e74081918d4fe43f08dcd59b). Its card matches the
# separate unversioned screenshot (libfile_97fcaef4d36c8191b15c907d7b80e7b0).
# September p. 7 independently supplies the target and replacement effect.
BERZERKERS_WRATH_STRATAGEM_ID = "berzerkers-wrath"
BERZERKERS_WRATH_SOURCE_ID = (
    f"40k.app:approved-card:world-eaters:berzerker-warband:{BERZERKERS_WRATH_STRATAGEM_ID}"
)
BERZERKERS_WRATH_CP = 1
RELENTLESS_RAGE_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p7:relentless-rage"
RELENTLESS_RAGE_TEXT = "Friendly World Eaters units' melee attacks have +1 Attack."
RELENTLESS_RAGE_WEAPON_SCOPE = "melee"
RELENTLESS_RAGE_CHARACTERISTIC = Characteristic.ATTACKS
RELENTLESS_RAGE_DELTA = 1

MEET_ANY_CHALLENGE_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p7:000002640:meet-any-challenge"
MEET_ANY_CHALLENGE_RANGE_INCHES = 8
MEET_ANY_CHALLENGE_TRIGGER_ACTIONS = frozenset({"set_up", "normal_move", "advance", "fall_back"})


BUTCHERS_OF_KHORNE_ID = "butchers-of-khorne"
ADAMANTINE_AVALANCHE_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p3:adamantine-avalanche"
ADAMANTINE_AVALANCHE_UNIT_KEYWORD = "TERMINATOR SQUAD"


BRAZEN_ENGINES_ID = "brazen-engines"
GOADED_TO_FURY_STRATAGEM_ID = "goaded-to-fury"
GOADED_TO_FURY_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p2:{GOADED_TO_FURY_STRATAGEM_ID}"
GOADED_TO_FURY_CP = 1


VESSELS_OF_WRATH_ID = "vessels-of-wrath"
WRATH_OF_KHORNE_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p4:wrath-of-khorne"
WRATH_OF_KHORNE_RULE_ID = f"{WRATH_OF_KHORNE_SOURCE_ID}:choice"
WRATH_OF_KHORNE_REQUIRED_KEYWORDS = (WORLD_EATERS_FACTION_KEYWORD, "CHARACTER")
WRATH_OF_KHORNE_EXCLUDED_KEYWORDS = ("EPIC HERO",)

# The datasheet supplies the return conditions. The September FAQ confirms the
# interaction with Vessels of Wrath.
REBORN_IN_BLOOD_ABILITY_ID = "000002621:reborn-in-blood"
REBORN_IN_BLOOD_SOURCE_ID = "40k.app:995:world-eaters:angron:reborn-in-blood"
REBORN_IN_BLOOD_FAQ_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p8:reborn-in-blood"
REBORN_IN_BLOOD_DICE = (6, 6, 6)
REBORN_IN_BLOOD_WOUNDS = 8

THE_BETRAYER_ABILITY_ID = "000002622:the-betrayer"
THE_BETRAYER_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p8:{THE_BETRAYER_ABILITY_ID}"
THE_BETRAYER_LEADERSHIP_DICE = 2

RAGE_ETERNAL_ABILITY_ID = "000004103:rage-eternal"
RAGE_ETERNAL_SOURCE_ID = "40k.app:world-eaters:slaughterbound:rage-eternal"


WRATHFUL_PRESENCE_ABILITY_ID = "000002621:wrathful-presence"
WRATHFUL_PRESENCE_SOURCE_ID = "40k.app:995:world-eaters:angron:wrathful-presence"
BLOOD_GODS_FAVOUR_MODE = "the-blood-gods-favour"
DRIVEN_BY_ULTIMATE_RAGE_MODE = "driven-by-ultimate-rage-aura"
OVERWHELMING_WRATH_MODE = "overwhelming-wrath-aura"
BLOOD_GODS_FAVOUR_MAX_REROLL_DICE = 6


@dataclass(frozen=True, slots=True)
class WrathfulPresenceMode:
    source_id: str
    label: str
    semantic: str
    description: str
    aura_range_inches: float | None = None


WRATHFUL_PRESENCE_MODES = MappingProxyType(
    {
        BLOOD_GODS_FAVOUR_MODE: WrathfulPresenceMode(
            f"{WRATHFUL_PRESENCE_SOURCE_ID}:{BLOOD_GODS_FAVOUR_MODE}",
            "The Blood God's Favour",
            "blessings_pool_reroll",
            "While the model is on the battlefield, reroll up to six dice in a Blessings roll.",
        ),
        DRIVEN_BY_ULTIMATE_RAGE_MODE: WrathfulPresenceMode(
            f"{SOURCE_PACKAGE_ID}:p7:000002621:{DRIVEN_BY_ULTIMATE_RAGE_MODE}",
            "Driven by Ultimate Rage",
            "friendly_melee_reroll_ones_aura",
            "Friendly World Eaters units within 6 inches can reroll "
            "melee Hit and Wound rolls of 1.",
            aura_range_inches=6.0,
        ),
        OVERWHELMING_WRATH_MODE: WrathfulPresenceMode(
            f"{WRATHFUL_PRESENCE_SOURCE_ID}:{OVERWHELMING_WRATH_MODE}",
            "Overwhelming Wrath",
            "fall_back_leadership_denial_aura",
            "An enemy within 6 inches selected to Fall Back must test Leadership. "
            "If it fails, it Remains Stationary instead.",
            aura_range_inches=6.0,
        ),
    }
)


def loping_speed_rule_ir() -> RuleIR:
    source_id = f"{SOURCE_PACKAGE_ID}:p8:loping-speed"
    text = (
        "In your opponent's Movement phase, if an enemy unit ends a move "
        'within 8" of this unit, if this unit is not within Engagement Range of one '
        'or more enemy units, this unit can make a Normal move of up to D6".'
    )
    rule_ir = compile_normalized_rule_text(
        source_id=source_id,
        normalized_text=text,
        parsed_tokens=parse_normalized_tokens(text),
        source_keyword_sequence_parts=(WORLD_EATERS_FACTION_KEYWORD,),
    )
    if not rule_ir.is_supported:
        raise ValueError("The September Loping Speed clause requires a supported rule.")
    return rule_ir


def goaded_to_fury_rule_ir() -> RuleIR:
    text = "The targeted friendly Daemon Vehicle unit can make a Surge move of up to D6 inches."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{GOADED_TO_FURY_SOURCE_ID}:rule",
        source_id=GOADED_TO_FURY_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="targeted-vehicle-surge",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "triggered_normal_move"),
                            RuleParameter("movement_kind", "surge"),
                            RuleParameter("roll_sides", 6),
                            RuleParameter("source_step", "just_after_enemy_unit_has_shot"),
                            RuleParameter("one_per_phase", True),
                        ),
                    ),
                ),
            ),
        ),
    )


def berzerkers_wrath_rule_ir() -> RuleIR:
    text = (
        "When the targeted unit makes its Surge move, replace the distance roll "
        "with up to 8 inches."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{BERZERKERS_WRATH_SOURCE_ID}:rule",
        source_id=BERZERKERS_WRATH_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-40k-app-berzerkers-wrath-card",
        clauses=(
            RuleClause(
                clause_id="replace-shooting-surge-distance",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "fixed_shooting_surge_distance"),
                            RuleParameter("distance_inches", 8),
                            RuleParameter("replaced_source_id", BLOOD_SURGE_SOURCE_ID),
                        ),
                    ),
                ),
            ),
        ),
    )


def blood_surge_rule_ir() -> RuleIR:
    source_id = BLOOD_SURGE_SOURCE_ID
    text = (
        "After enemy shooting destroys a model in this unit in the opposing Shooting phase, "
        "this unit can make a Surge move up to D6+2 inches."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="shooting-casualty-surge",
                template_id=OUT_OF_PHASE_ACTION_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("edge", "after"),
                        RuleParameter("owner", "opponent"),
                        RuleParameter("phase", "shooting"),
                        RuleParameter("timing_window", "enemy_has_shot"),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        span,
                        (RuleParameter("relationship", "this_unit_suffered_attack_casualty"),),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.OUT_OF_PHASE_ACTION,
                        span,
                        (
                            RuleParameter("action", "move"),
                            RuleParameter("movement_kind", "surge"),
                            RuleParameter("distance_dice", "D6"),
                            RuleParameter("distance_bonus_inches", 2),
                            RuleParameter("optional", True),
                        ),
                    ),
                ),
            ),
        ),
    )


def rend_and_tear_rule_ir() -> RuleIR:
    source_id = f"{SOURCE_PACKAGE_ID}:p8:rend-and-tear"
    text = "Melee attacks by models in this unit gain +1 Damage against Monster or Vehicle units."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="attack-target-keyword-melee-damage",
                template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("subject", "this_unit"),
                        RuleParameter("timing_window", "attack_sequence"),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.KEYWORD_GATE,
                        span,
                        (
                            RuleParameter("gate_subject", "attack_target"),
                            RuleParameter("required_keyword_any", ("MONSTER", "VEHICLE")),
                        ),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_CHARACTERISTIC,
                        span,
                        (
                            RuleParameter("characteristic", Characteristic.DAMAGE.value),
                            RuleParameter("delta", 1),
                            RuleParameter("weapon_scope", "melee"),
                        ),
                    ),
                ),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("end", "phase_end"),),
                ),
            ),
        ),
    )


def murderous_charge_rule_ir() -> RuleIR:
    source_id = f"{SOURCE_PACKAGE_ID}:p8:murderous-charge"
    text = "After this unit completes a Charge move, its melee attacks have +1 Strength this turn."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="completed-charge-melee-strength",
                template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("edge", "after"),
                        RuleParameter("phase", "charge"),
                        RuleParameter("subject", "this_unit"),
                        RuleParameter("timing_window", "charge_move_end"),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "turn"), RuleParameter("boundary", "end")),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_CHARACTERISTIC,
                        span,
                        (
                            RuleParameter("characteristic", Characteristic.STRENGTH.value),
                            RuleParameter("delta", 1),
                            RuleParameter("weapon_scope", "melee"),
                        ),
                    ),
                ),
            ),
        ),
    )


# Apoplectic Frenzy is from the owner-supplied v995 Warband cards
# (Library libfile_ef16d640e74081918d4fe43f08dcd59b).
APOPLECTIC_FRENZY_STRATAGEM_ID = "000008431006"
APOPLECTIC_FRENZY_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:apoplectic-frenzy"
APOPLECTIC_FRENZY_CP = 1
APOPLECTIC_FRENZY_WHEN = (
    "Your Movement phase, just after a Khorne Berzerkers unit is selected to Advance."
)
APOPLECTIC_FRENZY_TARGET = "That Khorne Berzerkers unit."
APOPLECTIC_FRENZY_EFFECT = (
    "Until the end of the turn, that unit can declare a charge after Advancing."
)


def apoplectic_frenzy_rule_ir() -> RuleIR:
    text = f"{APOPLECTIC_FRENZY_WHEN} {APOPLECTIC_FRENZY_TARGET} {APOPLECTIC_FRENZY_EFFECT}"
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{APOPLECTIC_FRENZY_SOURCE_ID}:rule",
        source_id=APOPLECTIC_FRENZY_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-40k-app-v995",
        clauses=(
            RuleClause(
                clause_id="charge-after-advance",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(RuleTriggerKind.UNIT_SELECTED, span),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "turn"), RuleParameter("boundary", "end")),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", "can_advance_and_charge"),),
                    ),
                ),
            ),
        ),
    )


HACK_AND_SLASH_STRATAGEM_ID = "000008431003"
HACK_AND_SLASH_SOURCE_ID = "40k.app:world-eaters:berzerker-warband:hack-and-slash"
HACK_AND_SLASH_CP = 1


def hack_and_slash_rule_ir() -> RuleIR:
    text = (
        "In the Fight phase, choose a friendly World Eaters unit that completed a Charge move "
        "this turn and has not been selected to fight. Improve its melee AP by 1 for the phase."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{HACK_AND_SLASH_SOURCE_ID}:rule",
        source_id=HACK_AND_SLASH_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-berzerker-warband-v995",
        clauses=(
            RuleClause(
                clause_id="melee-armor-penetration",
                template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(RuleTriggerKind.TIMING_WINDOW, span),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"), RuleParameter("boundary", "end")),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_CHARACTERISTIC,
                        span,
                        (
                            RuleParameter("weapon_scope", "melee"),
                            RuleParameter("characteristic", Characteristic.ARMOR_PENETRATION.value),
                            RuleParameter("delta", -1),
                        ),
                    ),
                ),
            ),
        ),
    )


FRENZIED_RESILIENCE_STRATAGEM_ID = "000008431004"
FRENZIED_RESILIENCE_SOURCE_ID = "40k.app:world-eaters:berzerker-warband:frenzied-resilience"
FRENZIED_RESILIENCE_CP = 2
# Owner-identified 40k.app v995 six-card Berzerker Warband screenshot.
FRENZIED_RESILIENCE_V995_CARD_REFERENCE = "libfile_ef16d640e74081918d4fe43f08dcd59b"


def frenzied_resilience_rule_ir() -> RuleIR:
    text = (
        "In the Fight phase after enemy targets are selected, the chosen defending "
        "World Eaters unit reduces Damage by 1 for attacks allocated to its models "
        "until the end of the phase."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{FRENZIED_RESILIENCE_SOURCE_ID}:rule",
        source_id=FRENZIED_RESILIENCE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-berzerker-warband",
        clauses=(
            RuleClause(
                clause_id="incoming-attack-damage",
                template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(RuleTriggerKind.UNIT_SELECTED, span),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"), RuleParameter("boundary", "end")),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_CHARACTERISTIC,
                        span,
                        (
                            RuleParameter("attack_role", "target"),
                            RuleParameter("characteristic", Characteristic.DAMAGE.value),
                            RuleParameter("delta", -1),
                            RuleParameter(APPLY_ON_ATTACK_ALLOCATION_PARAMETER, True),
                        ),
                    ),
                ),
            ),
        ),
    )


ASPIRE_TO_INFAMY_STRATAGEM_ID = "000009848002"
ASPIRE_TO_INFAMY_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p4:aspire-to-infamy"
ASPIRE_TO_INFAMY_CP = 1


def aspire_to_infamy_rule_ir() -> RuleIR:
    text = (
        "When a friendly World Eaters Character unit without Epic Hero is selected to fight, "
        "its Character models' melee attacks gain 1 Attack and 2 Strength for the phase."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{ASPIRE_TO_INFAMY_SOURCE_ID}:rule",
        source_id=ASPIRE_TO_INFAMY_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="character-melee-characteristics",
                template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(RuleTriggerKind.UNIT_SELECTED, span),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"), RuleParameter("boundary", "end")),
                ),
                effects=tuple(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_CHARACTERISTIC,
                        span,
                        (
                            RuleParameter("weapon_scope", "melee"),
                            RuleParameter("required_model_keyword", "CHARACTER"),
                            RuleParameter("characteristic", characteristic.value),
                            RuleParameter("delta", delta),
                        ),
                    )
                    for characteristic, delta in (
                        (Characteristic.ATTACKS, 1),
                        (Characteristic.STRENGTH, 2),
                    )
                ),
            ),
        ),
    )


SCORN_THE_WITCH_STRATAGEM_ID = "scorn-the-witch"
SCORN_THE_WITCH_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p4:{SCORN_THE_WITCH_STRATAGEM_ID}"
SCORN_THE_WITCH_CP = 1


def scorn_the_witch_rule_ir() -> RuleIR:
    text = (
        "In any phase when a friendly World Eaters Character unit without Epic Hero "
        "suffers a mortal wound, it gains Feel No Pain 4+ against mortal wounds."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{SCORN_THE_WITCH_SOURCE_ID}:rule",
        source_id=SCORN_THE_WITCH_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="mortal-feel-no-pain",
                template_id=GRANT_ABILITY_TEMPLATE_ID,
                source_span=span,
                trigger=RuleTrigger(RuleTriggerKind.TIMING_WINDOW, span),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", "phase"), RuleParameter("boundary", "end")),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (
                            RuleParameter("ability", "mortal_feel_no_pain"),
                            RuleParameter("threshold", 4),
                        ),
                    ),
                ),
            ),
        ),
    )


def wrath_of_khorne_rule_ir() -> RuleIR:
    text = (
        "When a friendly World Eaters Character unit, excluding Epic Hero units, "
        "is selected to fight, its Character models' melee attacks may gain Cleave 1 "
        "or improve AP by 1."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    trigger = RuleTrigger(RuleTriggerKind.UNIT_SELECTED, span)
    target = RuleTargetSpec(RuleTargetKind.THIS_UNIT, span)
    cleave_start = text.index("Cleave 1")
    ap_start = text.index("improve AP by 1")
    cleave_span = TextSpan(text="Cleave 1", start=cleave_start, end=cleave_start + len("Cleave 1"))
    ap_span = TextSpan(
        text="improve AP by 1", start=ap_start, end=ap_start + len("improve AP by 1")
    )
    scope = (
        RuleParameter("weapon_scope", "melee"),
        RuleParameter("required_model_keyword", "CHARACTER"),
    )
    clauses = (
        RuleClause(
            clause_id="cleave",
            template_id=WEAPON_ABILITY_GRANT_TEMPLATE_ID,
            source_span=cleave_span,
            trigger=trigger,
            target=target,
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.GRANT_WEAPON_ABILITY,
                    span,
                    (
                        *scope,
                        RuleParameter("weapon_ability", WeaponKeyword.CLEAVE.value),
                        RuleParameter("weapon_ability_value", 1),
                    ),
                ),
            ),
        ),
        RuleClause(
            clause_id="ap",
            template_id=CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
            source_span=ap_span,
            trigger=trigger,
            target=target,
            effects=(
                RuleEffectSpec(
                    RuleEffectKind.MODIFY_CHARACTERISTIC,
                    span,
                    (
                        *scope,
                        RuleParameter("characteristic", Characteristic.ARMOR_PENETRATION.value),
                        RuleParameter("delta", -1),
                    ),
                ),
            ),
        ),
    )
    return RuleIR(
        rule_id=WRATH_OF_KHORNE_RULE_ID,
        source_id=WRATH_OF_KHORNE_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=clauses,
    )


def legendary_killer_rule_ir() -> RuleIR:
    source_id = "40k.app:995:world-eaters:kharn-the-betrayer:legendary-killer"
    text = "While this model is leading, models in its unit reroll melee Hit and Wound rolls of 1."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-40k-app-v995",
        clauses=tuple(
            RuleClause(
                clause_id=f"leading-melee-{roll_type}-reroll",
                template_id=REROLL_PERMISSION_TEMPLATE_ID,
                source_span=span,
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        span,
                        (RuleParameter("relationship", "this_model_leading_unit"),),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.REROLL_PERMISSION,
                        span,
                        (
                            RuleParameter("attack_kind", "melee"),
                            RuleParameter("roll_type", roll_type),
                            RuleParameter("reroll_unmodified_value", 1),
                            RuleParameter("mandatory", True),
                        ),
                    ),
                ),
            )
            for roll_type in ("hit", "wound")
        ),
    )


def furious_onslaught_rule_ir() -> RuleIR:
    source_id = "40k.app:world-eaters:forgefiend:furious-onslaught"
    text = (
        "This model can reroll ranged Hit rolls against its closest eligible target "
        "within 18 inches."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-world-eaters-forgefiend",
        clauses=(
            RuleClause(
                clause_id="closest-eligible-ranged-hit-reroll",
                template_id=REROLL_PERMISSION_TEMPLATE_ID,
                source_span=span,
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        span,
                        (
                            RuleParameter("gate_subject", "attack_target"),
                            RuleParameter("target_constraint", "closest_eligible"),
                            RuleParameter("maximum_distance_inches", 18),
                        ),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.REROLL_PERMISSION,
                        span,
                        (RuleParameter("attack_kind", "ranged"), RuleParameter("roll_type", "hit")),
                    ),
                ),
            ),
        ),
    )


def beacons_of_rage_rule_ir() -> RuleIR:
    source_id = "40k.app:995:world-eaters:eightbound:beacons-of-rage"
    text = (
        "Friendly World Eaters within 6 inches gain +1 to melee Hit rolls against units "
        "other than Monsters and Vehicles, and +1 to melee Wound rolls if that target "
        "is below Half-strength."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-40k-app-v995",
        clauses=tuple(
            RuleClause(
                clause_id=f"friendly-melee-{roll_type}-aura",
                template_id=DICE_ROLL_MODIFIER_TEMPLATE_ID,
                source_span=span,
                conditions=(
                    RuleCondition(
                        RuleConditionKind.TARGET_CONSTRAINT,
                        span,
                        (
                            RuleParameter("excluded_target_keywords", ("MONSTER", "VEHICLE")),
                            RuleParameter("target_below_half_strength", below_half),
                        ),
                    ),
                ),
                target=RuleTargetSpec(
                    RuleTargetKind.AURA_UNITS,
                    span,
                    (
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("range_inches", 6),
                        RuleParameter("required_faction_keyword", WORLD_EATERS_FACTION_KEYWORD),
                    ),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_DICE_ROLL,
                        span,
                        (
                            RuleParameter("attack_kind", "melee"),
                            RuleParameter("roll_type", roll_type),
                            RuleParameter("delta", 1),
                        ),
                    ),
                ),
            )
            for roll_type, below_half in (("hit", False), ("wound", True))
        ),
    )


def lord_of_the_eightbound_rule_ir() -> RuleIR:
    source_id = "40k.app:world-eaters:slaughterbound:lord-of-the-eightbound"
    text = (
        "This leader gains Deep Strike and Scouts 6 for the battle when attached to a "
        "World Eaters Possessed Bodyguard during Declare Battle Formations."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-world-eaters-slaughterbound",
        clauses=tuple(
            RuleClause(
                clause_id=ability,
                template_id="phase17n:formation-core-ability-grant",
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.SETUP,
                    span,
                    (
                        RuleParameter("timing_window", "declare_battle_formations"),
                        RuleParameter("subject", "attached_leader"),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.KEYWORD_GATE,
                        span,
                        (
                            RuleParameter("gate_subject", "bodyguard_unit"),
                            RuleParameter("required_keyword", "POSSESSED"),
                            RuleParameter("required_faction_keyword", WORLD_EATERS_FACTION_KEYWORD),
                        ),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.GRANT_ABILITY,
                        span,
                        (RuleParameter("ability", ability), *extras),
                    ),
                ),
                duration=RuleDuration(RuleDurationKind.PERMANENT, span),
            )
            for ability, extras in (
                ("deep_strike", ()),
                ("scouts", (RuleParameter("distance_inches", 6),)),
            )
        ),
    )


FIRE_RIDERS_ABILITY_ID = "000002623:fire-riders"


def fire_riders_rule_ir() -> RuleIR:
    source_id = "40k.app:972:world-eaters:lord-invocatus:fire-riders"
    text = (
        "While this model leads a unit, its models have Deep Strike and can move horizontally "
        "through models and terrain during Normal, Advance, Fall Back and Charge moves. "
        "On Normal, Advance and Fall Back moves they can pass through enemy Engagement Range "
        "without ending there and automatically pass Desperate Escape tests."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    ground_moves = ("normal", "advance", "fall_back")
    all_moves = (*ground_moves, "charge")

    def effect(permission: str, modes: tuple[str, ...], **parameters: str | bool) -> RuleEffectSpec:
        return RuleEffectSpec(
            RuleEffectKind.MOVEMENT_TRANSIT_PERMISSION,
            span,
            (
                RuleParameter("permission", permission),
                RuleParameter("movement_modes", modes),
                *(RuleParameter(key, value) for key, value in parameters.items()),
            ),
        )

    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-attached-leader-rule",
        clauses=tuple(
            RuleClause(
                clause_id=clause_id,
                template_id="phase17n:while-leading-unit-effects",
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("timing_window", "passive_query"),
                        RuleParameter("subject", "living_attached_leader"),
                    ),
                ),
                conditions=(),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
                effects=effects,
                duration=RuleDuration(
                    RuleDurationKind.WHILE_CONDITION_TRUE,
                    span,
                    (RuleParameter("condition", "leading_with_a_bodyguard"),),
                ),
            )
            for clause_id, effects in (
                (
                    "deep-strike",
                    (
                        RuleEffectSpec(
                            RuleEffectKind.GRANT_ABILITY,
                            span,
                            (RuleParameter("ability", "deep_strike"),),
                        ),
                    ),
                ),
                (
                    "horizontal-transit",
                    (
                        effect(
                            "move_through_models",
                            ground_moves,
                            model_allegiance="any",
                            enemy_engagement_range_transit=True,
                            desperate_escape_tests_auto_passed=True,
                        ),
                        effect("move_through_models", ("charge",), model_allegiance="any"),
                        effect(
                            "move_horizontally_through_terrain_features",
                            all_moves,
                            terrain_features=True,
                        ),
                    ),
                ),
            )
        ),
    )


BLOODY_STAMPEDE_ABILITY_ID = "000002623:bloody-stampede"


def bloody_stampede_rule_ir() -> RuleIR:
    source_id = "40k.app:world-eaters:lord-invocatus:bloody-stampede"
    text = (
        "After this model's unit completes a Charge move, select one enemy unit in "
        "Engagement Range of this model. Roll one D6. Results 2-3 inflict one mortal "
        "wound, 4-5 inflict D3, and 6 inflicts D3+3."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{source_id}:rule",
        source_id=source_id,
        normalized_text=text,
        parser_version="reviewed-move-completed-source-model",
        clauses=(
            RuleClause(
                clause_id="charge-end-mortal-wounds",
                template_id="phase17c:unit-move-completed-mortal-wounds",
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("phase", "charge"),
                        RuleParameter("edge", "after"),
                        RuleParameter("subject", "this_unit"),
                        RuleParameter("timing_window", "charge_move_end"),
                    ),
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.DISTANCE_PREDICATE,
                        span,
                        (
                            RuleParameter("predicate", "within_engagement_range"),
                            RuleParameter("range_kind", "engagement_range"),
                            RuleParameter("negated", False),
                            RuleParameter("subject", "selected_enemy_unit"),
                            RuleParameter("object_kind", "model"),
                            RuleParameter("object_reference", "this"),
                        ),
                    ),
                ),
                target=RuleTargetSpec(RuleTargetKind.ENEMY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.INFLICT_MORTAL_WOUNDS,
                        span,
                        (
                            RuleParameter("damage_kind", "mortal_wounds"),
                            RuleParameter("roll_count", 1),
                            RuleParameter("roll_count_scope", "source_model"),
                            RuleParameter("usage_limit", "each_charge_move"),
                            RuleParameter("roll_expression", "D6"),
                            RuleParameter("success_threshold", 2),
                            RuleParameter("target_scope", "selected_enemy_unit"),
                            RuleParameter(
                                "mortal_wounds_by_successful_result",
                                ("1", "1", "D3", "D3", "D3+3"),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )


PUNISH_THE_CRAVEN_STRATAGEM_ID = "000009848005"
PUNISH_THE_CRAVEN_SOURCE_ID = f"{SOURCE_PACKAGE_ID}:p4:punish-the-craven"
PUNISH_THE_CRAVEN_CP = 1


def punish_the_craven_rule_ir() -> RuleIR:
    text = (
        "When the enemy selects Fall Back while engaged with your World Eaters Character unit, "
        "it must use Desperate Escape. If it is Battle-shocked, subtract 1 from its hazard rolls."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{PUNISH_THE_CRAVEN_SOURCE_ID}:rule",
        source_id=PUNISH_THE_CRAVEN_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="force-desperate-escape",
                template_id=DESPERATE_ESCAPE_TEMPLATE_ID,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS,
                        span,
                        (
                            RuleParameter("required_fall_back_mode", "desperate_escape"),
                            RuleParameter("target_scope", "falling_back_unit"),
                            RuleParameter("battle_shock_timing", "after_move"),
                            RuleParameter("battle_shocked_hazard_roll_modifier", -1),
                        ),
                    ),
                ),
            ),
        ),
    )


BLOOD_OFFERING_CP = 1
BLOOD_OFFERING_STRATAGEM_ID = "000008431002"
BLOOD_OFFERING_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:blood-offering"


def blood_offering_rule_ir() -> RuleIR:
    text = "Secure one objective you controlled at the preceding phase end."
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{BLOOD_OFFERING_SOURCE_ID}:rule",
        source_id=BLOOD_OFFERING_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-40k-app-v995-blood-offering",
        clauses=(
            RuleClause(
                clause_id=f"{BLOOD_OFFERING_SOURCE_ID}:effect",
                source_span=span,
                target=RuleTargetSpec(kind=RuleTargetKind.THIS_UNIT, source_span=span),
                effects=(
                    RuleEffectSpec(
                        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        source_span=span,
                        parameters=(
                            RuleParameter("status", "sticky_objective_control"),
                            RuleParameter(
                                "objective_selection", "selected_controlled_objective_marker"
                            ),
                            RuleParameter("sticky_effect_kind", "secured"),
                        ),
                    ),
                ),
            ),
        ),
    )


# Owner-supplied v995 card, corroborated by the approved Warband mirror. The
# September publisher update does not amend this card.
SKULLS_FOR_THE_SKULL_THRONE_SOURCE_ID = (
    "40k.app:995:world-eaters:berzerker-warband:skulls-for-the-skull-throne"
)
SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID = "000008431005"
SKULLS_FOR_THE_SKULL_THRONE_CP = 1
