"""Bind both printed Archagonists target configurations to the wound modifier."""

from dataclasses import replace

from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMPANION_CANONICAL_RULES_UNIT_KEY,
    COMPANION_IS_STRATAGEM_TARGET_KEY,
    COMPANION_OPTIONAL_KEY,
    COMPANION_PAIR_EXCLUDED_KEYWORDS_KEY,
    COMPANION_REQUIRED_CONTEXTUAL_STATUS_KEY,
    COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY,
    CONTEXTUAL_STATUS_NOT_SELECTED_TO_FIGHT,
    EFFECT_SELECTION_KIND_KEY,
    SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_stratagems import bind_record


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.LEGION_OF_EXCESS
        and row.definition.stratagem_id == source.ARCHAGONISTS_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "ARCHAGONISTS"
        or definition.command_point_cost != 2
        or definition.timing.phase is not BattlePhase.FIGHT
    ):
        raise GameLifecycleError("Archagonists source record drifted.")
    rule = source.TimedStratagemRule(
        source.LEGION_OF_EXCESS,
        source.ARCHAGONISTS_STRATAGEM_ID,
        "ARCHAGONISTS",
        130,
        "SLAANESH",
        "Add 1 to the Wound roll each time a model in a targeted unit makes an attack.",
        RuleEffectKind.MODIFY_DICE_ROLL,
        (("delta", 1), ("roll_type", "wound")),
    )
    return bind_record(
        replace(
            record,
            definition=replace(
                definition,
                target_spec=replace(definition.target_spec, excluded_keywords=()),
            ),
        ),
        rule,
        trigger=TimingTriggerKind.DURING_PHASE,
        target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        metadata={
            TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY: True,
            EFFECT_SELECTION_KIND_KEY: SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
            COMPANION_OPTIONAL_KEY: True,
            COMPANION_CANONICAL_RULES_UNIT_KEY: True,
            COMPANION_IS_STRATAGEM_TARGET_KEY: True,
            COMPANION_PAIR_EXCLUDED_KEYWORDS_KEY: ["MONSTER"],
            COMPANION_REQUIRED_CONTEXTUAL_STATUS_KEY: CONTEXTUAL_STATUS_NOT_SELECTED_TO_FIGHT,
            COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY: {"SLAANESH": ["SLAANESH"]},
        },
    )
