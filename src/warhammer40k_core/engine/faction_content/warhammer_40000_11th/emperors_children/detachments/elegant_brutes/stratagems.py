"""Elegant Brutes, v1008. Both players may react in the Fight phase."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    DECLARE_FIGHT_END_STRATAGEM_WINDOW,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    SELECTED_TO_SHOOT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter

from ..december_stratagems import activation

CONTRIBUTION_ID = "40k-app-v1008:emperors-children:elegant-brutes:stratagems"


def runtime_contribution() -> RuntimeContentContribution:
    records = [
        activation(
            "warp-plunge",
            phase=BattlePhase.FIGHT,
            trigger=TimingTriggerKind.END_PHASE,
            policy=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
            keyword="TERMINATOR",
            kind=RuleEffectKind.PLACEMENT_PERMISSION,
            parameters=(
                RuleParameter("placement_kind", "strategic_reserves"),
                RuleParameter("operation", "remove_to_reserves"),
                RuleParameter("reserve_origin", "during_battle_stratagem"),
            ),
            metadata={
                DECLARE_FIGHT_END_STRATAGEM_WINDOW: True,
                "requires_opponent_turn": True,
                "target_forbidden_if_within_engagement_range": True,
            },
        )
    ]
    for phase in (BattlePhase.SHOOTING, BattlePhase.FIGHT):
        shooting = phase is BattlePhase.SHOOTING
        records.append(
            activation(
                "delight-in-agony",
                phase=phase,
                trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                policy=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
                keyword="TERMINATOR",
                kind=RuleEffectKind.MODIFY_DICE_ROLL,
                parameters=(
                    RuleParameter("attack_role", "target"),
                    RuleParameter("roll_type", "wound"),
                    RuleParameter("delta", -1),
                    RuleParameter(
                        "target_constraint", "attack_strength_greater_than_target_toughness"
                    ),
                ),
                metadata={"requires_opponent_turn": shooting},
            )
        )
        records.append(
            activation(
                "psychedelic-soulflame",
                phase=phase,
                trigger=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT
                if shooting
                else TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
                policy=SELECTED_TO_SHOOT_TARGET_POLICY_ID
                if shooting
                else SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                keyword="TERMINATOR",
                kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
                parameters=(
                    RuleParameter("attack_role", "attacker"),
                    RuleParameter("characteristic", "strength"),
                    RuleParameter("delta", 2),
                ),
                metadata={"requires_own_turn": shooting},
            )
        )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=tuple(records),
    )
