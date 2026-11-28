"""September World Eaters Vessels of Wrath Stratagems."""

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.aspire_to_infamy_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            StratagemCatalogRecord(
                record_id=source.ASPIRE_TO_INFAMY_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.ASPIRE_TO_INFAMY_STRATAGEM_ID,
                    name="Aspire to Infamy",
                    source_id=source.ASPIRE_TO_INFAMY_SOURCE_ID,
                    command_point_cost=source.ASPIRE_TO_INFAMY_CP,
                    category=StratagemCategory.EPIC_DEED,
                    when_descriptor=(
                        "Fight phase, when a friendly non-Epic-Hero World Eaters Character "
                        "unit is selected to fight."
                    ),
                    target_descriptor="That World Eaters Character unit.",
                    effect_descriptor=(
                        "Its Character models' melee attacks gain 1 Attack and 2 Strength."
                    ),
                    restrictions_descriptor="Vessels of Wrath Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
                        phase=BattlePhase.FIGHT,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                        required_keywords=("CHARACTER",),
                        required_faction_keywords=(source.WORLD_EATERS_FACTION_KEYWORD,),
                        excluded_keywords=source.WRATH_OF_KHORNE_EXCLUDED_KEYWORDS,
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value({"rule_ir": rule.to_payload()}),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.VESSELS_OF_WRATH_ID,
            ),
        ),
    )
