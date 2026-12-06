"""September World Eaters Butchers of Khorne Stratagems."""

from warhammer40k_core.core.detachment import StratagemDefinition as CatalogStratagem
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_brazen_butchers_v995 as source,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as pack,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:butchers_of_khorne:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            _selected_to_fight_record(source.FOCUSED_FEROCITY, source.focused_ferocity_rule_ir()),
            _selected_to_fight_record(
                source.A_TROPHY_FOR_THE_THRONE, source.a_trophy_for_the_throne_rule_ir()
            ),
            _wrath_beyond_reason_record(),
        ),
    )


def _selected_to_fight_record(card: CatalogStratagem, rule: RuleIR) -> StratagemCatalogRecord:
    return StratagemCatalogRecord(
        record_id=card.source_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.BATTLE_TACTIC,
            when_descriptor="Fight phase, when a friendly Terminator Squad is selected to fight.",
            target_descriptor="That Terminator Squad.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Butchers of Khorne Stratagem.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
                phase=BattlePhase.FIGHT,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                required_keywords=(source.TERMINATOR_SQUAD,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value({"rule_ir": rule.to_payload()}),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=pack.BUTCHERS_OF_KHORNE_ID,
    )


def _wrath_beyond_reason_record() -> StratagemCatalogRecord:
    card = source.WRATH_BEYOND_REASON
    rule = source.wrath_beyond_reason_rule_ir()
    return StratagemCatalogRecord(
        record_id=card.source_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.BATTLE_TACTIC,
            when_descriptor=(
                "Your opponent's Shooting phase, when an enemy unit targets "
                "a friendly Terminator Squad."
            ),
            target_descriptor="The targeted Terminator Squad.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Butchers of Khorne Stratagem.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                phase=BattlePhase.SHOOTING,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_keywords=(source.TERMINATOR_SQUAD,),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": rule.to_payload(),
                    "requires_opponent_turn": True,
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                        SELECTED_TARGET_UNIT_CONTEXT_KEY,
                        "attacking_unit_instance_id",
                        "attack_sequence_id",
                    ],
                    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: SELECTED_TARGET_UNIT_CONTEXT_KEY,
                }
            ),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=pack.BUTCHERS_OF_KHORNE_ID,
    )
