"""December EC observations. Carnival retains its Legions of Excess source identity."""

import hashlib
from dataclasses import replace
from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    StratagemDefinition,
)
from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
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
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as december
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_detachments_v1008 import (
    FACTION,
    PREFIX,
    Card,
)

_AUDIT_SHA256 = "24866731bb9754c2d35325a18a240a8deb8071b51e2f77414e3ffc281cba6348"
_PACKAGE_NAME = "reviewed-december-v1008-ec-additional-detachments"


def _validated_capture(raw: bytes) -> FactionSourceAudit:
    if hashlib.sha256(raw).hexdigest() != _AUDIT_SHA256:
        raise FactionSourceError("December EC detachment observation bytes drifted.")
    return validate_faction_source_audit_bytes(raw)


@cache
def source_audit() -> FactionSourceAudit:
    return _validated_capture(
        package_artifact_bytes(
            __name__.rpartition(".")[0], "december_2026/ec-additional-detachments.json"
        )
    )


@cache
def faction_package() -> RuleSourcePackage:
    return faction_source_package_from_audit(source_audit(), package_name=_PACKAGE_NAME)


PEERLESS = "peerless-bladesmen"
RAPID = "rapid-evisceration"
DEFT_PARRY = Card(
    PEERLESS,
    "DEFT PARRY",
    "One EMPEROR\u2019S CHILDREN unit from your army that was selected as "
    "the target of one or more of the attacking unit\u2019s attacks.",
    "Fight phase just after an enemy unit has selected its targets.",
    "Until the end of the phase, each time an attack targets your unit, "
    "subtract 1 from the Hit roll.",
)
CRUEL_BLADESMAN = Card(
    PEERLESS,
    "CRUEL BLADESMAN",
    "One EMPEROR\u2019S CHILDREN unit from your army that made a Charge move this turn "
    "and has not been selected to fight this phase.",
    "Fight phase.",
    "Until the end of the phase, improve the Armour Penetration characteristic of melee "
    "weapons equipped by models in your unit by 1.",
)
DEATH_ECSTASY = Card(
    PEERLESS,
    "DEATH ECSTASY",
    DEFT_PARRY.target,
    "Fight phase, just after an enemy unit has selected its targets.",
    "Until the end of the phase, each time a model in your unit is destroyed, if that model "
    "has not fought this phase, do not remove it from play. The destroyed model can fight "
    "after the attacking unit has finished making its attacks, and is then removed from play.",
    command_point_cost=2,
)
CUT_DOWN_THE_WEAK = Card(
    PEERLESS,
    "CUT DOWN THE WEAK",
    "One EMPEROR\u2019S CHILDREN unit from your army (you can only select a VEHICLE if it is "
    'a WALKER) that is within 6" of that enemy unit and would be eligible to declare a charge '
    "against that enemy unit if it were your Charge phase.",
    "Your opponent\u2019s Movement phase, just after an enemy unit Falls Back.",
    "Your unit can declare a charge. When doing so, you must select that enemy unit as a "
    "target of that charge, and your unit does not receive a Charge bonus this turn.",
    command_point_cost=2,
)
INCESSANT_VIOLENCE = Card(
    PEERLESS,
    "INCESSANT VIOLENCE",
    "That EMPEROR\u2019S CHILDREN unit.",
    "Fight phase, just before an EMPEROR\u2019S CHILDREN unit from your army Consolidates.",
    "Until the end of the phase, each time a model in your unit makes a Consolidation move, "
    'it can move up to 6" instead of up to 3", provided your unit ends that Consolidation '
    "move within Engagement Range of one or more enemy units.",
)
TERRIFYING_SPECTACLE = Card(
    PEERLESS,
    "TERRIFYING SPECTACLE",
    "One EMPEROR\u2019S CHILDREN unit from your army that made a Charge move in the "
    "previous turn and destroyed one or more enemy units in the previous Fight phase.",
    "Your opponent\u2019s Command phase.",
    'Each enemy unit within 6" of your unit must take a Battle-shock test, subtracting 1 '
    "from that test if they are Below Half-strength. Enemy units affected by this "
    "Stratagem do not need to take any other Battle-shock tests in the same phase.",
)
CEASELESS_ONSLAUGHT = Card(
    RAPID,
    "CEASELESS ONSLAUGHT",
    "One EMPEROR\u2019S CHILDREN unit from your army that disembarked from a TRANSPORT "
    "that made a Normal move this turn.",
    "Your Charge phase.",
    "Until the end of the phase, your EMPEROR\u2019S CHILDREN unit is eligible "
    "to declare a charge.",
)
RAPID_CARDS = (CEASELESS_ONSLAUGHT,)
PEERLESS_CARDS = (
    CRUEL_BLADESMAN,
    CUT_DOWN_THE_WEAK,
    DEATH_ECSTASY,
    DEFT_PARRY,
    INCESSANT_VIOLENCE,
    TERRIFYING_SPECTACLE,
)
RULES = {PEERLESS: "exquisite-swordsmanship", RAPID: "mechanised-murder"}


FAULTLESS_OPPORTUNIST_SOURCE_ID = f"{PREFIX}:{PEERLESS}:faultless-opportunist"
BLINDING_SPEED_SOURCE_ID = f"{PREFIX}:{PEERLESS}:blinding-speed"
RISE = "rise-to-the-challenge"
RISE_SOURCE_ID = f"{PREFIX}:{PEERLESS}:{RISE}"
PEERLESS_ENHANCEMENTS = ("blinding-speed", "distortion", "faultless-opportunist", RISE)


def blinding_speed_rule_ir() -> RuleIR:
    text = (
        "EMPEROR\u2019S CHILDREN model only. Once per battle, at the start of the Fight phase, "
        "the bearer can use this Enhancement. If it does, until the end of the phase, "
        "models in the bearer\u2019s unit have the Fights First ability."
    )
    span = TextSpan(text=text, start=0, end=len(text))
    return RuleIR(
        rule_id=f"{BLINDING_SPEED_SOURCE_ID}:rule",
        source_id=BLINDING_SPEED_SOURCE_ID,
        normalized_text=text,
        parser_version="v1008-reviewed",
        clauses=(
            RuleClause(
                clause_id="blinding-speed-fight-start",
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


def detachment_catalog(base: ArmyCatalog) -> ArmyCatalog:
    """Opt in only to implemented rules and options. Preserve the original roster catalog."""
    faction_package()
    faction = december.source_package().faction_by_id(FACTION)
    rows = tuple(row for row in faction.detachments if row.detachment_id in RULES)
    options = tuple(
        option
        for row in rows
        if row.detachment_id == PEERLESS
        for option in row.enhancements
        if option.enhancement_id in PEERLESS_ENHANCEMENTS
    )
    return replace(
        base,
        catalog_id="december-ec-v1008-peerless-rapid",
        detachments=(
            *base.detachments,
            *(
                DetachmentDefinition(
                    detachment_id=row.detachment_id,
                    canonical_detachment_id=row.detachment_id,
                    faction_id=FACTION,
                    name=row.name,
                    source_ids=(
                        row.source_id,
                        f"faction-app:{FACTION}:detachment:{row.detachment_id}",
                    ),
                    rule_source_ids=(f"{PREFIX}:{row.detachment_id}:{RULES[row.detachment_id]}",),
                    stratagem_ids=tuple(card.key for card in PEERLESS_CARDS)
                    if row.detachment_id == PEERLESS
                    else tuple(card.key for card in RAPID_CARDS),
                    detachment_point_cost=row.detachment_point_cost,
                    force_disposition_ids=row.allowed_force_disposition_ids,
                    enhancement_ids=PEERLESS_ENHANCEMENTS if row.detachment_id == PEERLESS else (),
                )
                for row in rows
            ),
        ),
        stratagems=(
            *base.stratagems,
            *(
                StratagemDefinition(
                    stratagem_id=card.key,
                    name=card.name,
                    source_id=card.source_id,
                    command_point_cost=card.command_point_cost,
                )
                for card in (*PEERLESS_CARDS, *RAPID_CARDS)
            ),
        ),
        enhancements=(
            *base.enhancements,
            *(
                EnhancementDefinition(
                    enhancement_id=option.enhancement_id,
                    name=option.name,
                    points=option.points,
                    source_id=option.source_id,
                    target_required_keywords=("INFANTRY",) if option.enhancement_id == RISE else (),
                    target_required_faction_keywords=("EMPEROR'S CHILDREN",),
                )
                for option in options
            ),
        ),
    )
