"""Recognize the exact structured shape owned by the Fight-start test consumer."""

from dataclasses import dataclass

from warhammer40k_core.rules.fight_start_battle_shock_parser import (
    FIGHT_START_BATTLE_SHOCK_TARGET,
    FIGHT_START_BATTLE_SHOCK_TEMPLATE,
    FIGHT_START_BATTLE_SHOCK_TRIGGER,
    FIGHT_START_BEARER_AURA_BATTLE_SHOCK_TEMPLATE,
    FIGHT_START_BEARER_AURA_TARGET,
    FIGHT_START_BEARER_ENGAGEMENT_TARGET,
    FIGHT_START_BEARER_ENGAGEMENT_TEMPLATE,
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


@dataclass(frozen=True, slots=True)
class FightStartBattleShockSpec:
    below_half_strength_delta: int
    bearer_range_inches: int | None = None
    excluded_keywords: tuple[str, ...] = ()
    individual_bearer: bool = False


def fight_start_battle_shock_spec(clause: RuleClause) -> FightStartBattleShockSpec | None:
    trigger, target = clause.trigger, clause.target
    if (
        not clause.is_supported
        or trigger is None
        or trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(trigger.parameters) != dict(FIGHT_START_BATTLE_SHOCK_TRIGGER)
        or target is None
        or target.kind is not RuleTargetKind.ENEMY_UNIT
        or clause.conditions
        or clause.duration is not None
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS
    ):
        return None
    payload = parameter_payload(clause.effects[0].parameters)
    delta = payload.get("below_half_strength_roll_delta")
    if type(delta) is not int or payload != {
        "rules_context": "battle_shock",
        "status": "force_battle_shock_test",
        "below_half_strength_roll_delta": delta,
    }:
        return None
    parameters = parameter_payload(target.parameters)
    if (
        clause.template_id == FIGHT_START_BATTLE_SHOCK_TEMPLATE
        and parameters == dict(FIGHT_START_BATTLE_SHOCK_TARGET)
        and delta in {0, -1}
    ):
        return FightStartBattleShockSpec(below_half_strength_delta=delta)
    if (
        clause.template_id == FIGHT_START_BEARER_ENGAGEMENT_TEMPLATE
        and parameters == dict(FIGHT_START_BEARER_ENGAGEMENT_TARGET)
        and delta == -1
    ):
        return FightStartBattleShockSpec(below_half_strength_delta=delta, individual_bearer=True)
    distance = parameters.get("distance_inches")
    exclusions = parameters.get("excluded_keywords")
    if (
        clause.template_id == FIGHT_START_BEARER_AURA_BATTLE_SHOCK_TEMPLATE
        and delta == 0
        and type(distance) is int
        and distance > 0
        and type(exclusions) is tuple
        and exclusions == tuple(sorted(set(exclusions)))
        and parameters
        == {
            **dict(FIGHT_START_BEARER_AURA_TARGET),
            "distance_inches": distance,
            "excluded_keywords": exclusions,
        }
    ):
        return FightStartBattleShockSpec(
            below_half_strength_delta=delta,
            bearer_range_inches=distance,
            excluded_keywords=exclusions,
        )
    return None


def below_half_strength_delta(clause: RuleClause) -> int | None:
    spec = fight_start_battle_shock_spec(clause)
    return None if spec is None else spec.below_half_strength_delta
