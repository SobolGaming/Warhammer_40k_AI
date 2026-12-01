"""September World Eaters Brazen Engines Stratagems."""

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    TARGETED_UNIT_CONTEXT_KEY,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:brazen_engines:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            StratagemCatalogRecord(
                record_id=source.GOADED_TO_FURY_SOURCE_ID,
                definition=StratagemDefinition(
                    stratagem_id=source.GOADED_TO_FURY_STRATAGEM_ID,
                    name="Goaded to Fury",
                    source_id=source.GOADED_TO_FURY_SOURCE_ID,
                    command_point_cost=source.GOADED_TO_FURY_CP,
                    category=StratagemCategory.STRATEGIC_PLOY,
                    when_descriptor=(
                        "Opponent's Shooting phase, after an enemy unit that targeted "
                        "a friendly unengaged non-Titanic Daemon Vehicle has shot."
                    ),
                    target_descriptor="That Daemon Vehicle unit.",
                    effect_descriptor="Your unit can make a Surge move of up to D6 inches.",
                    restrictions_descriptor="Brazen Engines Stratagem.",
                    timing=StratagemTimingDescriptor(
                        trigger_kind=TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT,
                        phase=BattlePhase.SHOOTING,
                    ),
                    target_spec=StratagemTargetSpec(
                        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                        required_keywords=("DAEMON", "VEHICLE"),
                        excluded_keywords=("TITANIC",),
                    ),
                    handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
                    effect_payload=validate_json_value(
                        {
                            "rule_ir": source.goaded_to_fury_rule_ir().to_payload(),
                            "requires_opponent_turn": True,
                            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: TARGETED_UNIT_CONTEXT_KEY,
                            TARGET_REQUIRES_SURGE_ELIGIBILITY_KEY: True,
                        }
                    ),
                ),
                availability_kind=StratagemAvailabilityKind.DETACHMENT,
                detachment_id=source.BRAZEN_ENGINES_ID,
            ),
        ),
    )
