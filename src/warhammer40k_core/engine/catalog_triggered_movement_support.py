from __future__ import annotations

from warhammer40k_core.engine import catalog_fight_end_triggered_movement_support as _fight
from warhammer40k_core.engine import (
    catalog_movement_end_reactive_normal_move_support as _movement_end,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import OUT_OF_PHASE_ACTION_TEMPLATE_ID

SHOOTING_CASUALTY_SURGE_CONSUMER_ID = "catalog-ir:shooting-casualty-surge"


def shooting_casualty_surge_bonus(clause: RuleClause) -> int | None:
    """Read the D6 bonus for an optional Surge after an opposing attack casualty."""
    if (
        not clause.is_supported
        or clause.template_id != OUT_OF_PHASE_ACTION_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW
        or parameter_payload(clause.trigger.parameters)
        != {
            "edge": "after",
            "owner": "opponent",
            "phase": "shooting",
            "timing_window": "enemy_has_shot",
        }
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is not None
        or len(clause.conditions) != 1
        or len(clause.effects) != 1
    ):
        return None
    (condition,) = clause.conditions
    (effect,) = clause.effects
    if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT or parameter_payload(
        condition.parameters
    ) != {"relationship": "this_unit_suffered_attack_casualty"}:
        return None
    parameters = parameter_payload(effect.parameters)
    bonus = parameters.get("distance_bonus_inches")
    if (
        effect.kind is not RuleEffectKind.OUT_OF_PHASE_ACTION
        or type(bonus) is not int
        or bonus < 0
        or parameters
        != {
            "action": "move",
            "movement_kind": "surge",
            "distance_dice": "D6",
            "distance_bonus_inches": bonus,
            "optional": True,
        }
    ):
        return None
    return bonus


def registered_hook_ids() -> tuple[str, ...]:
    return (
        _fight.CATALOG_IR_FIGHT_END_TRIGGERED_MOVEMENT_CONSUMER_ID,
        _movement_end.CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID,
        SHOOTING_CASUALTY_SURGE_CONSUMER_ID,
    )


def consumer_ids_for_clause(clause: RuleClause) -> tuple[str, ...]:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Triggered movement classification requires RuleClause.")
    consumer_ids: list[str] = []
    if _fight.clause_is_fight_end_triggered_movement(clause):
        consumer_ids.append(_fight.CATALOG_IR_FIGHT_END_TRIGGERED_MOVEMENT_CONSUMER_ID)
    if _movement_end.clause_is_movement_end_reactive_normal_move(clause):
        consumer_ids.append(_movement_end.CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID)
    if shooting_casualty_surge_bonus(clause) is not None:
        consumer_ids.append(SHOOTING_CASUALTY_SURGE_CONSUMER_ID)
    return tuple(consumer_ids)


def consumer_ids_for_effect(effect: RuleEffectSpec) -> tuple[str, ...]:
    if type(effect) is not RuleEffectSpec:
        raise GameLifecycleError("Triggered movement classification requires RuleEffectSpec.")
    if _fight.effect_is_fight_end_triggered_movement(effect):
        return (_fight.CATALOG_IR_FIGHT_END_TRIGGERED_MOVEMENT_CONSUMER_ID,)
    if _movement_end.effect_is_movement_end_reactive_normal_move(effect):
        return (_movement_end.CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID,)
    return ()
