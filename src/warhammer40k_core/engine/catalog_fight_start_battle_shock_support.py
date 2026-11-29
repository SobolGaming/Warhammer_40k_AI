"""Recognize the exact structured shape owned by the Fight-start test consumer."""

from warhammer40k_core.rules.fight_start_battle_shock_parser import (
    FIGHT_START_BATTLE_SHOCK_TARGET,
    FIGHT_START_BATTLE_SHOCK_TEMPLATE,
    FIGHT_START_BATTLE_SHOCK_TRIGGER,
)
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

CONSUMER_ID = "catalog-ir:fight-start-engaged-enemy-battle-shock"
SOURCE_KIND = "catalog_fight_start_engaged_enemy_battle_shock"


def below_half_strength_delta(clause: RuleClause) -> int | None:
    trigger, target = clause.trigger, clause.target
    if (
        not clause.is_supported
        or clause.template_id != FIGHT_START_BATTLE_SHOCK_TEMPLATE
        or trigger is None
        or trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(trigger.parameters) != dict(FIGHT_START_BATTLE_SHOCK_TRIGGER)
        or target is None
        or target.kind is not RuleTargetKind.ENEMY_UNIT
        or parameter_payload(target.parameters) != dict(FIGHT_START_BATTLE_SHOCK_TARGET)
        or clause.conditions
        or clause.duration is not None
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS
    ):
        return None
    payload = parameter_payload(clause.effects[0].parameters)
    delta = payload.get("below_half_strength_roll_delta")
    if (
        type(delta) is int
        and delta in {0, -1}
        and payload
        == {
            "rules_context": "battle_shock",
            "status": "force_battle_shock_test",
            "below_half_strength_roll_delta": delta,
        }
    ):
        return delta
    return None
