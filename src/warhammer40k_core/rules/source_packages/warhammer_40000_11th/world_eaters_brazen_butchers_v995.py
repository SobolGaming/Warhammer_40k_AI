"""Brazen Engines and Butchers of Khorne from September pp. 2-3 and October MFM."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.construction_constraints import (
    ConstructionConstraint,
    ConstructionConstraintKind,
    DetachmentSelector,
)
from warhammer40k_core.core.detachment import (
    EnhancementDefinition,
    EnhancementSubtype,
    StratagemDefinition,
)
from warhammer40k_core.rules.parsed_tokens import TextSpan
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
    DICE_ROLL_MODIFIER_TEMPLATE_ID,
    GRANT_ABILITY_TEMPLATE_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)

MAULERFIEND = "MAULERFIEND"
TERMINATOR_SQUAD = pack.ADAMANTINE_AVALANCHE_UNIT_KEYWORD
DAEMON = "DAEMON"
VEHICLE = "VEHICLE"
MONSTER = "MONSTER"
MOBILE = "MOBILE"

_BRAZEN_SOURCE = f"{pack.SOURCE_PACKAGE_ID}:p2"
_BUTCHERS_SOURCE = f"{pack.SOURCE_PACKAGE_ID}:p3"

RAMPAGING_TERRORS_SOURCE_ID = f"{_BRAZEN_SOURCE}:rampaging-terrors"
BRAZEN_ONSLAUGHT_CONSTRAINT = ConstructionConstraint(
    constraint_id=f"{RAMPAGING_TERRORS_SOURCE_ID}:unique-onslaught",
    source_id=RAMPAGING_TERRORS_SOURCE_ID,
    kind=ConstructionConstraintKind.PROHIBITED_OTHER_DETACHMENT,
    detachment_selector=DetachmentSelector(("goretrack-onslaught",)),
)
MURDER_FORGED_ENTITY_ID = "murder-forged-entity"
MURDER_FORGED_ENTITY_SOURCE_ID = f"{_BRAZEN_SOURCE}:{MURDER_FORGED_ENTITY_ID}"
TALONS_OF_BUTCHERY_ID = "talons-of-butchery"
TALONS_OF_BUTCHERY_SOURCE_ID = f"{_BRAZEN_SOURCE}:{TALONS_OF_BUTCHERY_ID}"
GORE_STAINED_VETERANS_ID = "gore-stained-veterans"
GORE_STAINED_VETERANS_SOURCE_ID = f"{_BUTCHERS_SOURCE}:{GORE_STAINED_VETERANS_ID}"
SANCTIFIED_IN_SLAUGHTER_ID = "sanctified-in-slaughter"
SANCTIFIED_IN_SLAUGHTER_SOURCE_ID = f"{_BUTCHERS_SOURCE}:{SANCTIFIED_IN_SLAUGHTER_ID}"

# Retained Maulerfiend wargear row, identified by its source profile rather than its display name.
MAULERFIEND_FISTS_PROFILE_ID = "000002639:maulerfiend-fists:standard"
TALONS_OF_BUTCHERY_CLEAVE = 2
GORE_STAINED_VETERANS_SKILL_DELTA = -1
SANCTIFIED_IN_SLAUGHTER_OC_DELTA = 1

APOPLECTIC_CLARITY = StratagemDefinition(
    "apoplectic-clarity",
    "Apoplectic Clarity",
    f"{_BRAZEN_SOURCE}:apoplectic-clarity",
    1,
    timing_tags=("shooting", "fight"),
)
TRAIL_OF_DESTRUCTION = StratagemDefinition(
    "trail-of-destruction",
    "Trail of Destruction",
    f"{_BRAZEN_SOURCE}:trail-of-destruction",
    1,
    timing_tags=("movement",),
)
FOCUSED_FEROCITY = StratagemDefinition(
    "focused-ferocity",
    "Focused Ferocity",
    f"{_BUTCHERS_SOURCE}:focused-ferocity",
    1,
    timing_tags=("fight",),
)
A_TROPHY_FOR_THE_THRONE = StratagemDefinition(
    "a-trophy-for-the-throne",
    "A Trophy for the Throne",
    f"{_BUTCHERS_SOURCE}:a-trophy-for-the-throne",
    1,
    timing_tags=("fight",),
)
WRATH_BEYOND_REASON = StratagemDefinition(
    "wrath-beyond-reason",
    "Wrath Beyond Reason",
    f"{_BUTCHERS_SOURCE}:wrath-beyond-reason",
    2,
    timing_tags=("shooting",),
)

STRATAGEMS_BY_DETACHMENT = {
    pack.BRAZEN_ENGINES_ID: (
        APOPLECTIC_CLARITY,
        TRAIL_OF_DESTRUCTION,
        StratagemDefinition(
            pack.GOADED_TO_FURY_STRATAGEM_ID,
            "Goaded to Fury",
            pack.GOADED_TO_FURY_SOURCE_ID,
            pack.GOADED_TO_FURY_CP,
            timing_tags=("shooting",),
        ),
    ),
    pack.BUTCHERS_OF_KHORNE_ID: (
        FOCUSED_FEROCITY,
        A_TROPHY_FOR_THE_THRONE,
        WRATH_BEYOND_REASON,
    ),
}


def upgrade_definitions(detachment_id: str) -> tuple[EnhancementDefinition, ...]:
    authority = mfm_2026_10.faction_record(pack.WORLD_EATERS_FACTION_ID)
    (detachment,) = (row for row in authority.detachments if row.detachment_id == detachment_id)
    sources = {
        MURDER_FORGED_ENTITY_ID: (MURDER_FORGED_ENTITY_SOURCE_ID, VEHICLE),
        TALONS_OF_BUTCHERY_ID: (TALONS_OF_BUTCHERY_SOURCE_ID, MAULERFIEND),
        GORE_STAINED_VETERANS_ID: (GORE_STAINED_VETERANS_SOURCE_ID, TERMINATOR_SQUAD),
        SANCTIFIED_IN_SLAUGHTER_ID: (SANCTIFIED_IN_SLAUGHTER_SOURCE_ID, TERMINATOR_SQUAD),
    }
    upgrades: list[EnhancementDefinition] = []
    for row in detachment.enhancements:
        source_id, required_keyword = sources[row.enhancement_id]
        if not row.is_upgrade:
            raise ValueError(f"October MFM classifies {row.enhancement_id} differently.")
        upgrades.append(
            EnhancementDefinition(
                enhancement_id=row.enhancement_id,
                name=row.name,
                source_id=source_id,
                subtypes=(EnhancementSubtype.UPGRADE,),
                points=row.points,
                target_required_keywords=(required_keyword,),
                target_required_faction_keywords=(pack.WORLD_EATERS_FACTION_KEYWORD,),
            )
        )
    return tuple(upgrades)


def rampaging_terrors_rule_ir() -> RuleIR:
    text = (
        "At Fight start, a friendly Daemon Vehicle may select one engaged enemy unit "
        "to take a Battle-shock test at minus one. Each enemy can be selected once per phase."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{RAMPAGING_TERRORS_SOURCE_ID}:rule",
        source_id=RAMPAGING_TERRORS_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id="terror-01-target",
                template_id="phase17c:selected-target-constraint",
                source_span=span,
                trigger=RuleTrigger(
                    RuleTriggerKind.TIMING_WINDOW,
                    span,
                    (
                        RuleParameter("edge", "start"),
                        RuleParameter("owner", None),
                        RuleParameter("phase", "fight"),
                        RuleParameter("optional", True),
                    ),
                ),
                target=RuleTargetSpec(
                    RuleTargetKind.ENEMY_UNIT, span, (RuleParameter("allegiance", "enemy"),)
                ),
                conditions=(
                    RuleCondition(
                        RuleConditionKind.DISTANCE_PREDICATE,
                        span,
                        (
                            RuleParameter("distance_inches", None),
                            RuleParameter("negated", False),
                            RuleParameter("object_kind", "unit"),
                            RuleParameter("object_reference", "this"),
                            RuleParameter("predicate", "within_engagement_range"),
                            RuleParameter("qualifier", None),
                            RuleParameter("range_kind", "engagement_range"),
                        ),
                    ),
                    RuleCondition(
                        RuleConditionKind.FREQUENCY_LIMIT,
                        span,
                        (
                            RuleParameter("maximum_uses", 1),
                            RuleParameter("scope", "phase"),
                            RuleParameter("subject", "selected_target_unit"),
                        ),
                    ),
                ),
            ),
            RuleClause(
                clause_id="terror-02-battle-shock",
                template_id="phase17c:contextual-status",
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.SELECTED_TARGET, span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.SET_CONTEXTUAL_STATUS,
                        span,
                        (
                            RuleParameter("reason", "forced_by_ability"),
                            RuleParameter("required", True),
                            RuleParameter("rules_context", "battle_shock"),
                            RuleParameter("status", "force_battle_shock_test"),
                            RuleParameter("target_scope", "selected_unit"),
                            RuleParameter("roll_modifier", -1),
                        ),
                    ),
                ),
            ),
        ),
    )


def trail_of_destruction_rule_ir() -> RuleIR:
    return _targeted_effect(
        TRAIL_OF_DESTRUCTION,
        "The selected Daemon Vehicle has Mobile.",
        GRANT_ABILITY_TEMPLATE_ID,
        RuleEffectKind.GRANT_ABILITY,
        (RuleParameter("ability", MOBILE),),
    )


def focused_ferocity_rule_ir() -> RuleIR:
    return _targeted_effect(
        FOCUSED_FEROCITY,
        "The selected Terminator Squad's melee attacks gain one attack.",
        CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
        RuleEffectKind.MODIFY_CHARACTERISTIC,
        (
            RuleParameter("characteristic", Characteristic.ATTACKS.value),
            RuleParameter("delta", 1),
            RuleParameter("weapon_scope", "melee"),
            RuleParameter("attack_role", "attacker"),
        ),
    )


def apoplectic_clarity_rule_ir() -> RuleIR:
    return _targeted_effect(
        APOPLECTIC_CLARITY,
        "The selected Daemon Vehicle may ignore BS, WS, Hit and Wound modifiers.",
        GRANT_ABILITY_TEMPLATE_ID,
        RuleEffectKind.GRANT_ABILITY,
        (
            RuleParameter("ability", "modifier_ignore_permission"),
            RuleParameter("selection", "any_or_all"),
            RuleParameter(
                "modifier_kinds",
                (
                    "ballistic_skill_characteristic",
                    "weapon_skill_characteristic",
                    "hit_roll",
                    "wound_roll",
                ),
            ),
            RuleParameter("attack_role", "attacker"),
        ),
    )


def a_trophy_for_the_throne_rule_ir() -> RuleIR:
    return _targeted_effect(
        A_TROPHY_FOR_THE_THRONE,
        "The selected Terminator Squad adds one to Wound rolls against Monsters or Vehicles.",
        DICE_ROLL_MODIFIER_TEMPLATE_ID,
        RuleEffectKind.MODIFY_DICE_ROLL,
        (
            RuleParameter("roll_type", "wound"),
            RuleParameter("delta", 1),
            RuleParameter("attack_role", "attacker"),
            RuleParameter("target_keywords_any", (MONSTER, VEHICLE)),
        ),
    )


def wrath_beyond_reason_rule_ir() -> RuleIR:
    return _targeted_effect(
        WRATH_BEYOND_REASON,
        "Ranged attacks by the triggering unit have one less Damage against that Terminator Squad.",
        CHARACTERISTIC_MODIFIER_TEMPLATE_ID,
        RuleEffectKind.MODIFY_CHARACTERISTIC,
        (
            RuleParameter("characteristic", Characteristic.DAMAGE.value),
            RuleParameter("delta", -1),
            RuleParameter("weapon_scope", "ranged"),
            RuleParameter("attack_role", "target"),
            RuleParameter("attacker_scope", "triggering_attacking_unit"),
            RuleParameter(APPLY_ON_ATTACK_ALLOCATION_PARAMETER, True),
        ),
        endpoint="attacking_unit_attacks",
    )


def _targeted_effect(
    stratagem: StratagemDefinition,
    text: str,
    template_id: str,
    kind: RuleEffectKind,
    parameters: tuple[RuleParameter, ...],
    *,
    endpoint: str = "phase",
) -> RuleIR:
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{stratagem.source_id}:rule",
        source_id=stratagem.source_id,
        normalized_text=text,
        parser_version="reviewed-september-2026-world-eaters-v1.3",
        clauses=(
            RuleClause(
                clause_id=stratagem.stratagem_id,
                template_id=template_id,
                source_span=span,
                target=RuleTargetSpec(RuleTargetKind.FRIENDLY_UNIT, span),
                effects=(RuleEffectSpec(kind, span, parameters),),
                duration=RuleDuration(
                    RuleDurationKind.UNTIL_TIMING_ENDPOINT,
                    span,
                    (RuleParameter("endpoint", endpoint),),
                ),
            ),
        ),
    )
