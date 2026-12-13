"""Cult of Blood. December MFM owns price, composition and leader permissions.

The v1008 card was reviewed at https://www.40k.app/1008/factions/world-eaters/detachments/cult-of-blood
during Queue 7 intake. It is outside the 56-page closed December observation package.
The December World Eaters Faction Pack v1.4 p7 corroborates Butcher Lord.
"""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    StratagemDefinition,
)
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

FACTION = "world-eaters"
DETACHMENT = "cult-of-blood"
SOURCE = "40k.app:1008:world-eaters:cult-of-blood"
FORM = "brazen-form"
CHOSEN = "chosen-of-the-blood-god"
SLAUGHTER = "strategic-slaughter"
FORM_SOURCE = f"{SOURCE}:{FORM}"
CHOSEN_SOURCE = f"{SOURCE}:{CHOSEN}"
SLAUGHTER_SOURCE = f"{SOURCE}:{SLAUGHTER}"
BUTCHER = "butcher-lord"
BUTCHER_SOURCE = f"{SOURCE}:{BUTCHER}"
KEYWORDS = f"{SOURCE}:keywords"
IDOLS = f"{SOURCE}:idols-of-khorne"
CULTISTS = ("JAKHALS", "GOREMONGERS")
RAGE = "idol-of-infinite-rage"
WRATH = "idol-of-burning-wrath"
BLOOD = "idol-of-blessed-blood"
OPTIONS = (
    (RAGE, "Idol of Infinite Rage"),
    (WRATH, "Idol of Burning Wrath"),
    (BLOOD, "Idol of Blessed Blood"),
)


def _card(name: str, cost: int) -> StratagemDefinition:
    key = name.lower().replace(" ", "-")
    return StratagemDefinition(key, name, f"{SOURCE}:{key}", cost)


VENGEANCE = _card("Bloody Vengeance", 1)
DRAWN = _card("Drawn to the Slaughter", 2)
SHADOW = _card("In the Shadow of Brass Idols", 1)
HORDE = _card("Bloodthirsty Horde", 1)
FAIL = _card("Fail Not the Blood God", 1)
BRAZEN = _card("Brazen Idol", 2)
CARDS = (VENGEANCE, DRAWN, SHADOW, HORDE, FAIL, BRAZEN)


def with_cult_of_blood(catalog: ArmyCatalog) -> ArmyCatalog:
    """Register this detachment without granting its keywords to the entire catalog."""
    (row,) = (
        detachment
        for faction in mfm_2026_12.source_package().factions
        if faction.faction_id == FACTION
        for detachment in faction.detachments
        if detachment.detachment_id == DETACHMENT
    )
    sheets = tuple(
        s.datasheet_id for s in catalog.datasheets if "WORLD EATERS" in s.keywords.faction_keywords
    )
    if not sheets:
        raise ValueError("Cult of Blood requires a World Eaters catalog.")
    if (
        row.force_disposition_ids is None
        or row.force_disposition_ids != ("priority-assets",)
        or row.detachment_point_cost != 2
    ):
        raise ValueError("Cult of Blood cost or force disposition drifted.")
    (butcher,) = (e for e in row.enhancements if e.enhancement_id == BUTCHER)
    if butcher.leader_allowance is None or set(
        butcher.leader_allowance.allowed_bodyguard_names
    ) != set(CULTISTS):
        raise ValueError("Butcher Lord bodyguard evidence drifted.")
    required = {FORM: ("MONSTER",), CHOSEN: ("MONSTER",), SLAUGHTER: (), BUTCHER: ("INFANTRY",)}
    if {item.enhancement_id: item.points for item in row.enhancements} != {
        FORM: 25,
        CHOSEN: 15,
        SLAUGHTER: 20,
        BUTCHER: 10,
    }:
        raise ValueError("Cult of Blood enhancement evidence drifted.")
    grants = tuple(
        EnhancementDefinition(
            enhancement_id=item.enhancement_id,
            name=item.name,
            source_id=f"{SOURCE}:{item.enhancement_id}",
            points=item.points,
            target_required_faction_keywords=("WORLD EATERS",),
            target_required_keywords=required[item.enhancement_id],
        )
        for item in row.enhancements
    )
    detachment = DetachmentDefinition(
        detachment_id=row.detachment_id,
        name=row.name,
        faction_id=FACTION,
        canonical_detachment_id=row.detachment_id,
        detachment_point_cost=row.detachment_point_cost,
        force_disposition_ids=row.force_disposition_ids,
        unit_datasheet_ids=sheets,
        rule_source_ids=(KEYWORDS, IDOLS),
        enhancement_ids=tuple(g.enhancement_id for g in grants),
        stratagem_ids=tuple(card.stratagem_id for card in CARDS),
        source_ids=(row.source_id, SOURCE),
    )
    return replace(
        catalog,
        detachments=(*catalog.detachments, detachment),
        enhancements=(*catalog.enhancements, *grants),
        stratagems=(*catalog.stratagems, *CARDS),
    )


def strategic_slaughter_rule_ir() -> RuleIR:
    """The two selectors deliberately share a source and one use count per army."""
    text = (
        "Once both armies deploy, redeploy up to three Jakhals or Goremongers units. "
        "They can enter Strategic Reserves regardless of the number already there."
    )
    span = TextSpan(text, 0, len(text))
    limit = 3
    return RuleIR(
        rule_id=SLAUGHTER_SOURCE,
        source_id=SLAUGHTER_SOURCE,
        normalized_text=text,
        parser_version="phase17c-rule-parser-v1",
        clauses=tuple(
            RuleClause(
                clause_id=f"{SLAUGHTER_SOURCE}:redeploy:{keyword}",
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
                        (RuleParameter("scope", "battle"), RuleParameter("maximum_uses", limit)),
                    ),
                ),
                target=RuleTargetSpec(
                    RuleTargetKind.FRIENDLY_UNIT,
                    span,
                    (
                        RuleParameter("allegiance", "friendly"),
                        RuleParameter("required_keyword", keyword),
                    ),
                ),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.PLACEMENT_PERMISSION,
                        span,
                        (
                            RuleParameter("action", "redeploy"),
                            RuleParameter("allowed", True),
                            RuleParameter("maximum_units", limit),
                        ),
                    ),
                    RuleEffectSpec(
                        RuleEffectKind.PLACEMENT_PERMISSION,
                        span,
                        (
                            RuleParameter("action", "redeploy_to_strategic_reserves"),
                            RuleParameter("allowed", True),
                            RuleParameter("maximum_units", limit),
                            RuleParameter("ignore_strategic_reserves_limit", True),
                            RuleParameter("placement_kind", "strategic_reserves"),
                        ),
                    ),
                ),
            )
            for keyword in sorted(CULTISTS)
        ),
    )
