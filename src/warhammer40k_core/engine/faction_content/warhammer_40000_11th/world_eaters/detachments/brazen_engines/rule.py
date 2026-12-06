"""Rampaging Terrors grants the source-backed Terror of Khorne ability."""

from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:brazen_engines:rule"


def runtime_contribution() -> RuntimeContentContribution:
    rule = source.rampaging_terrors_rule_ir()
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        ability_records=(
            AbilityCatalogRecord(
                record_id=rule.rule_id,
                definition=AbilityDefinition(
                    ability_id=f"{rule.source_id}:terror-of-khorne",
                    name="Terror of Khorne",
                    source_id=rule.source_id,
                    when_descriptor="Start of either Fight phase.",
                    effect_descriptor=rule.normalized_text,
                    restrictions_descriptor="Brazen Engines Daemon Vehicles.",
                    timing=AbilityTimingDescriptor(
                        trigger_kind=TimingTriggerKind.START_PHASE, phase=BattlePhase.FIGHT
                    ),
                    handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
                    replay_payload=validate_json_value(
                        {
                            "rule_ir": rule.to_payload(),
                            "fight_start_source_required_keywords": [source.DAEMON, source.VEHICLE],
                        }
                    ),
                ),
                source_kind=AbilitySourceKind.DETACHMENT,
                faction_id=pack.WORLD_EATERS_FACTION_ID,
                detachment_id=pack.BRAZEN_ENGINES_ID,
            ),
        ),
    )
