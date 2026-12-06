from __future__ import annotations

from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
    KeywordGate,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_court_of_the_phoenician_ir_support_2026_27 as court_ir,
)

CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:court_of_the_phoenician:enhancements:rule_ir"
)


def runtime_contribution() -> RuntimeContentContribution:
    descriptor = "phase17e:enhancement:emperors-children:court-of-the-phoenician:000010654004"
    rule = court_ir.coverage_rule_ir_payload_by_descriptor_id(descriptor)
    if rule is None:
        raise GameLifecycleError("Court selected-target Enhancement RuleIR is missing.")
    source_id = rule["source_id"]
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        ability_records=(
            AbilityCatalogRecord(
                record_id=f"{source_id}:selected-target",
                definition=AbilityDefinition(
                    ability_id="000010654004",
                    name="Soulstain Made Manifest",
                    source_id=source_id,
                    when_descriptor="fight_phase_start",
                    effect_descriptor="selected_enemy_battle_shock_test",
                    restrictions_descriptor="assigned_bearer",
                    timing=AbilityTimingDescriptor(
                        trigger_kind=TimingTriggerKind.START_PHASE, phase=BattlePhaseKind.FIGHT
                    ),
                    keyword_gate=KeywordGate(),
                    handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
                    replay_payload=validate_json_value(
                        {"rule_ir": rule, "bind_assigned_bearer": True}
                    ),
                ),
                source_kind=AbilitySourceKind.ENHANCEMENT,
                faction_id="emperors-children",
                detachment_id="court-of-the-phoenician",
            ),
        ),
    )
