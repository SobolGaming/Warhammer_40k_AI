"""Deft Parry uses the existing selected-target and phase-duration RuleIR paths."""

from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_model import (
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
    StratagemCategory,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_additional_v1008 import (
    DEFT_PARRY,
)

from ..december_stratagems import activation

CONTRIBUTION_ID = DEFT_PARRY.source_id


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            activation(
                DEFT_PARRY.key,
                cards=(DEFT_PARRY,),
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
