"""Frenzied Host, v1008. Target selection stays in the Stratagem decision."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    EFFECT_SELECTION_KIND_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
    SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    TARGET_BINDING_UNIT_CONTEXT_KEY,
    VISIBLE_ENEMY_RANGE_INCHES_KEY,
    VISIBLE_ENEMY_SOURCE_UNIT_CONTEXT_KEY,
    VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter

from ..december_stratagems import activation

CONTRIBUTION_ID = "40k-app-v1008:emperors-children:frenzied-host:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    overload = activation(
        "absolute-sensory-overload",
        phase=BattlePhase.SHOOTING,
        trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT,
        policy=SELECTED_TO_SHOOT_TARGET_POLICY_ID,
        keyword="BATTLELINE",
        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
        parameters=(RuleParameter("status", "ranged_attacks_keep_hidden"),),
        metadata={"requires_own_turn": True},
    )
    detection = activation(
        "agonised-cacophony",
        phase=BattlePhase.SHOOTING,
        trigger=TimingTriggerKind.START_PHASE,
        policy=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
        keyword="BATTLELINE",
        kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
        parameters=(
            RuleParameter("status", "detection_range_bonus"),
            RuleParameter("bonus_inches", 6),
            RuleParameter("effect_selection_kind", VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND),
            RuleParameter("source_unit_context_key", TARGET_BINDING_UNIT_CONTEXT_KEY),
            RuleParameter("source_rule_kind", "stratagem"),
        ),
        metadata={
            "requires_own_turn": True,
            EFFECT_SELECTION_KIND_KEY: VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND,
            VISIBLE_ENEMY_SOURCE_UNIT_CONTEXT_KEY: TARGET_BINDING_UNIT_CONTEXT_KEY,
            VISIBLE_ENEMY_RANGE_INCHES_KEY: 12,
            "visible_enemy_rules_units": True,
        },
    )
    mania = tuple(
        activation(
            "possessive-mania",
            phase=phase,
            trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            policy=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
            keyword="BATTLELINE",
            kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
            endpoint="attacking_unit_attacks",
            parameters=(
                RuleParameter("attack_role", "target"),
                RuleParameter("characteristic", "armor_penetration"),
                RuleParameter("delta", 1),
            ),
            metadata={
                "requires_opponent_turn": phase is BattlePhase.SHOOTING,
                "target_requires_objective_range": True,
                REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                    "attack_sequence_id",
                    "attacking_unit_instance_id",
                ],
            },
        )
        for phase in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(overload, detection, *mania),
    )
