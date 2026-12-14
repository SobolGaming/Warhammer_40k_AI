"""Peerless Bladesmen uses selected-target and charge-history checks with phase RuleIR."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
    StratagemCategory,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_additional_v1008 import (
    CRUEL_BLADESMAN,
    DEFT_PARRY,
    PEERLESS_CARDS,
)

from ..december_stratagems import activation

CONTRIBUTION_ID = DEFT_PARRY.source_id


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            activation(
                CRUEL_BLADESMAN.key,
                cards=PEERLESS_CARDS,
                category=StratagemCategory.BATTLE_TACTIC,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.DURING_PHASE,
                policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
                parameters=(
                    RuleParameter("weapon_scope", "melee"),
                    RuleParameter("characteristic", "armor_penetration"),
                    RuleParameter("delta", -1),
                ),
                metadata={
                    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY: True,
                    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY: True,
                },
            ),
            activation(
                DEFT_PARRY.key,
                cards=PEERLESS_CARDS,
                category=StratagemCategory.BATTLE_TACTIC,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                policy=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.MODIFY_DICE_ROLL,
                parameters=(
                    RuleParameter("attack_role", "target"),
                    RuleParameter("roll_type", "hit"),
                    RuleParameter("delta", -1),
                ),
                metadata={},
            ),
        ),
    )
