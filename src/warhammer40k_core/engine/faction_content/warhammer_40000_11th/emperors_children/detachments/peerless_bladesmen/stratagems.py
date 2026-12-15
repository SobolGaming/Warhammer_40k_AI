"""Peerless Bladesmen uses selected-target and charge-history checks with phase RuleIR."""

from warhammer40k_core.engine import command_shock_radius as shock
from warhammer40k_core.engine import movement_charge_stratagem as charge
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_FORBIDDEN_IF_SELECTED_TO_FIGHT_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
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
    CUT_DOWN_THE_WEAK,
    DEATH_ECSTASY,
    DEFT_PARRY,
    INCESSANT_VIOLENCE,
    PEERLESS_CARDS,
    TERRIFYING_SPECTACLE,
)

from ..december_stratagems import activation

CONTRIBUTION_ID = DEFT_PARRY.source_id


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=(
            activation(
                TERRIFYING_SPECTACLE.key,
                cards=PEERLESS_CARDS,
                phase=BattlePhase.COMMAND,
                trigger=TimingTriggerKind.DURING_PHASE,
                policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                parameters=(
                    RuleParameter("status", "force_battle_shock_test"),
                    RuleParameter(shock.RADIUS, 6),
                    RuleParameter(shock.PENALTY, -1),
                ),
                metadata={
                    "requires_opponent_turn": True,
                    shock.RADIUS: 6,
                    shock.REPLACES: True,
                    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: shock.SOURCES,
                },
                endpoint="instant",
            ),
            activation(
                INCESSANT_VIOLENCE.key,
                cards=PEERLESS_CARDS,
                phase=BattlePhase.FIGHT,
                category=StratagemCategory.BATTLE_TACTIC,
                trigger=TimingTriggerKind.BEFORE_UNIT_STARTS_MOVE,
                policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.MODIFY_MOVE_DISTANCE,
                parameters=(
                    RuleParameter("operation", "set_maximum"),
                    RuleParameter("move_kind", "consolidate"),
                    RuleParameter("distance_inches", 6),
                    RuleParameter("requires_end_engaged", True),
                ),
                metadata={TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: "consolidating_unit_ids"},
            ),
            activation(
                CUT_DOWN_THE_WEAK.key,
                cards=PEERLESS_CARDS,
                phase=BattlePhase.MOVEMENT,
                trigger=TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_FALL_BACK,
                policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.GRANT_ABILITY,
                parameters=(RuleParameter("ability", charge.ABILITY),),
                metadata={
                    "requires_opponent_turn": True,
                    charge.TRIGGER_RANGE: 6,
                    charge.REQUIRE_TRIGGER: True,
                    charge.DENY_BONUS: True,
                    charge.EXCLUDE_NON_WALKERS: True,
                },
                endpoint="instant",
            ),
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
                DEATH_ECSTASY.key,
                cards=PEERLESS_CARDS,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
                policy=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
                keyword=None,
                kind=RuleEffectKind.GRANT_ABILITY,
                parameters=(
                    RuleParameter("ability", "retained_destruction_attack"),
                    RuleParameter("actions", ("fight",)),
                    RuleParameter("optional", True),
                    RuleParameter("requires_not_shot_or_fought_this_phase", True),
                    RuleParameter("shooting_hazardous_tests_automatically_pass", False),
                ),
                metadata={},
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
