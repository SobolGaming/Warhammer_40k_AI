"""Berzerker Warband Enhancement evidence from the supplied 40k.app v995 cards."""

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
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
    REROLL_PERMISSION_TEMPLATE_ID,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
    world_eaters_faction_pack_2026_09,
)

# https://www.40k.app/factions/world-eaters/detachments/berzerker-warband
BATTLE_LUST_ID = "000008432005"
BATTLE_LUST_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:battle-lust"
BATTLE_LUST_REROLL_CLAUSE_ID = "charge-reroll"

# The v995 enhancement card (Library libfile_02302abfd6048191b16d486f69a08a9c)
# and the approved 40k.app mirror agree. The October MFM supplies the price.
BERZERKER_GLAIVE_ID = "000008432002"
BERZERKER_GLAIVE_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:berzerker-glaive"
BERZERKER_GLAIVE_RANGE_KIND = RangeProfileKind.MELEE
BERZERKER_GLAIVE_EXCLUDED_KEYWORD = WeaponKeyword.EXTRA_ATTACKS
BERZERKER_GLAIVE_DELTAS = ((Characteristic.ATTACKS, 1), (Characteristic.DAMAGE, 1))

HELM_OF_BRAZEN_IRE_ID = "000008432003"
HELM_OF_BRAZEN_IRE_SOURCE_ID = "40k.app:995:world-eaters:berzerker-warband:helm-of-brazen-ire"
HELM_OF_BRAZEN_IRE_DAMAGE_DELTA = -1

BERZERKER_WARBAND_ID = world_eaters_faction_pack_2026_09.BERZERKER_WARBAND_ID
WORLD_EATERS_FACTION_ID = world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_ID
WORLD_EATERS_FACTION_KEYWORD = world_eaters_faction_pack_2026_09.WORLD_EATERS_FACTION_KEYWORD


def battle_lust_definition() -> EnhancementDefinition:
    return _enhancement_definition(
        mfm_id="battle-lust",
        enhancement_id=BATTLE_LUST_ID,
        source_id=BATTLE_LUST_SOURCE_ID,
    )


def battle_lust_rule_ir() -> RuleIR:
    reroll_text = "The bearer's unit may re-roll Charge rolls."
    modifier_text = "Add 1 to its Charge rolls while Unbridled Bloodlust is active for your army."
    text = f"{reroll_text} {modifier_text}"
    reroll_span = TextSpan(text=reroll_text, start=0, end=len(reroll_text))
    modifier_span = TextSpan(text=modifier_text, start=len(reroll_text) + 1, end=len(text))
    roll_type = RuleParameter("roll_type", "charge_roll")
    return RuleIR(
        rule_id=f"{BATTLE_LUST_SOURCE_ID}:charge",
        source_id=BATTLE_LUST_SOURCE_ID,
        normalized_text=text,
        parser_version="reviewed-40k-app-v995",
        clauses=(
            RuleClause(
                clause_id=BATTLE_LUST_REROLL_CLAUSE_ID,
                template_id=REROLL_PERMISSION_TEMPLATE_ID,
                source_span=reroll_span,
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, reroll_span),
                effects=(
                    RuleEffectSpec(RuleEffectKind.REROLL_PERMISSION, reroll_span, (roll_type,)),
                ),
            ),
            RuleClause(
                clause_id="charge-modifier",
                template_id=DICE_ROLL_MODIFIER_TEMPLATE_ID,
                source_span=modifier_span,
                trigger=RuleTrigger(RuleTriggerKind.DICE_ROLL, modifier_span, (roll_type,)),
                target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, modifier_span),
                effects=(
                    RuleEffectSpec(
                        RuleEffectKind.MODIFY_DICE_ROLL,
                        modifier_span,
                        (roll_type, RuleParameter("delta", 1)),
                    ),
                ),
            ),
        ),
    )


def berzerker_glaive_definition() -> EnhancementDefinition:
    return _enhancement_definition(
        mfm_id="berzerker-glaive",
        enhancement_id=BERZERKER_GLAIVE_ID,
        source_id=BERZERKER_GLAIVE_SOURCE_ID,
    )


def helm_of_brazen_ire_definition() -> EnhancementDefinition:
    return _enhancement_definition(
        mfm_id="helm-of-brazen-ire",
        enhancement_id=HELM_OF_BRAZEN_IRE_ID,
        source_id=HELM_OF_BRAZEN_IRE_SOURCE_ID,
    )


def _enhancement_definition(
    *, mfm_id: str, enhancement_id: str, source_id: str
) -> EnhancementDefinition:
    (record,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(WORLD_EATERS_FACTION_ID).detachments
        if detachment.detachment_id == BERZERKER_WARBAND_ID
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == mfm_id
    )
    return EnhancementDefinition(
        enhancement_id=enhancement_id,
        name=record.name,
        source_id=source_id,
        points=record.points,
        target_required_faction_keywords=(WORLD_EATERS_FACTION_KEYWORD,),
    )
