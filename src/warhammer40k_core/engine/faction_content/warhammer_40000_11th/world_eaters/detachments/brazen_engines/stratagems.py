"""September World Eaters Brazen Engines Stratagems."""

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    SELECTED_TO_MOVE_TARGET_POLICY_ID,
    SELECTED_TO_SHOOT_TARGET_POLICY_ID,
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
    world_eaters_brazen_butchers_v995 as pair,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:brazen_engines:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            _trail_of_destruction_record(),
            _apoplectic_clarity_record(
                phase=BattlePhase.SHOOTING,
                trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT,
                target_policy=SELECTED_TO_SHOOT_TARGET_POLICY_ID,
                own_turn_only=True,
            ),
            _apoplectic_clarity_record(
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
                target_policy=SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                own_turn_only=False,
            ),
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


def _trail_of_destruction_record() -> StratagemCatalogRecord:
    card = pair.TRAIL_OF_DESTRUCTION
    rule = pair.trail_of_destruction_rule_ir()
    return StratagemCatalogRecord(
        record_id=card.source_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor="Your Movement phase, when your Daemon Vehicle is selected to move.",
            target_descriptor="That Daemon Vehicle.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Brazen Engines Stratagem.",
            timing=StratagemTimingDescriptor(
                trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_MOVE,
                phase=BattlePhase.MOVEMENT,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=SELECTED_TO_MOVE_TARGET_POLICY_ID,
                required_keywords=(pair.DAEMON, pair.VEHICLE),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {"rule_ir": rule.to_payload(), "requires_own_turn": True}
            ),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.BRAZEN_ENGINES_ID,
    )


def _apoplectic_clarity_record(
    *, phase: BattlePhase, trigger: TimingTriggerKind, target_policy: str, own_turn_only: bool
) -> StratagemCatalogRecord:
    card = pair.APOPLECTIC_CLARITY
    rule = pair.apoplectic_clarity_rule_ir()
    payload: dict[str, JsonValue] = {"rule_ir": validate_json_value(rule.to_payload())}
    if own_turn_only:
        payload["requires_own_turn"] = True
    return StratagemCatalogRecord(
        record_id=f"{card.source_id}:{phase.value}",
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.BATTLE_TACTIC,
            when_descriptor="Your Shooting phase or either Fight phase, when selected to attack.",
            target_descriptor="The selected friendly Daemon Vehicle.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Brazen Engines Stratagem.",
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=target_policy,
                required_keywords=(pair.DAEMON, pair.VEHICLE),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(payload),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.BRAZEN_ENGINES_ID,
    )
