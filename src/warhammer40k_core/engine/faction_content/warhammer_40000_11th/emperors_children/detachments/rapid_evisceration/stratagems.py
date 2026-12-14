"""Grant a phase-limited charge permission to qualifying disembarked passengers."""

from warhammer40k_core.engine.charge_effects import (
    CHARGE_AFTER_DISEMBARK,
    REQUIRES_NORMAL_TRANSPORT,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_model import NOT_SELECTED_TO_CHARGE_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_additional_v1008 import (
    CEASELESS_ONSLAUGHT,
    RAPID_CARDS,
)

from ..december_stratagems import activation

CONTRIBUTION_ID = CEASELESS_ONSLAUGHT.source_id


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            activation(
                CEASELESS_ONSLAUGHT.key,
                cards=RAPID_CARDS,
                phase=BattlePhase.CHARGE,
                trigger=TimingTriggerKind.DURING_PHASE,
                policy=NOT_SELECTED_TO_CHARGE_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.GRANT_ABILITY,
                parameters=(RuleParameter("ability", CHARGE_AFTER_DISEMBARK),),
                metadata={REQUIRES_NORMAL_TRANSPORT: True},
            ),
        ),
    )
