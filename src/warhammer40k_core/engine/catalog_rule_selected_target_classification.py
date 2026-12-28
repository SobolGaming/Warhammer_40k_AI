from __future__ import annotations

from typing import cast

from warhammer40k_core.engine.catalog_post_shoot_selected_target_support import (
    post_fight_selected_target_effect_clauses_after,
    post_shoot_selected_target_effect_clauses_after,
)
from warhammer40k_core.engine.catalog_selected_target_pair_support import (
    clause_is_fight_start_selected_target_selection,
    clause_is_movement_end_selected_target_selection,
    clause_is_shooting_start_selected_target_selection,
    fight_start_selected_target_effect_clauses_after,
    movement_end_selected_target_effect_clauses_after,
    selected_target_selection_condition_is_supported,
    shooting_start_selected_target_effect_clauses_after,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleIR,
    RuleParameterValue,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

CATALOG_IR_SELECTED_TARGET_EFFECT_CONSUMER_ID = "catalog-ir:selected-target-effect"
CATALOG_IR_POST_SHOOT_HIT_TARGET_EFFECT_CONSUMER_ID = "catalog-ir:post-shoot-hit-target-effect"
CATALOG_IR_POST_FIGHT_HIT_TARGET_EFFECT_CONSUMER_ID = "catalog-ir:post-fight-hit-target-effect"
CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID = (
    "catalog-ir:shooting-start-selected-target-effect"
)
CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID = (
    "catalog-ir:movement-end-selected-target-effect"
)

_POST_SHOOT_TRIGGER_KEYS = frozenset(
    {
        "edge",
        "owner",
        "phase",
        "subject",
        "target_relationship",
        "timing_window",
    }
)
_POST_SHOOT_FILTERED_TRIGGER_KEYS = _POST_SHOOT_TRIGGER_KEYS | {
    "attacker_model_reference",
    "weapon_names",
}
_POST_SHOOT_OPTIONAL_TRIGGER_KEYS = _POST_SHOOT_TRIGGER_KEYS | {"optional"}
_POST_SHOOT_SELECTION_D6_THRESHOLD = "post_selection_d6_threshold"
_POST_SHOOT_REQUIRES_ORDINARY_SHOOTING = "requires_ordinary_shooting"
_POST_FIGHT_FILTERED_TRIGGER_KEYS = frozenset(
    {
        "attacker_model_reference",
        "edge",
        "owner",
        "phase",
        "subject",
        "target_relationship",
        "timing_window",
    }
)


def rule_has_fight_start_selected_target_effect(rule_ir: RuleIR) -> bool:
    return bool(fight_start_selected_target_effect_clause_ids(rule_ir))


def fight_start_selected_target_effect_clause_ids(rule_ir: RuleIR) -> tuple[str, ...]:
    clause_ids: set[str] = set()
    for index, clause in enumerate(rule_ir.clauses):
        if not clause_is_fight_start_selected_target_selection(clause):
            continue
        clause_ids.update(
            effect_clause.clause_id
            for effect_clause in fight_start_selected_target_effect_clauses_after(
                rule_ir.clauses,
                index,
            )
        )
    return tuple(sorted(clause_ids))


def rule_has_post_shoot_hit_target_effect(rule_ir: RuleIR) -> bool:
    return bool(post_shoot_hit_target_effect_clause_ids(rule_ir))


def post_shoot_hit_target_effect_clause_ids(rule_ir: RuleIR) -> tuple[str, ...]:
    clause_ids: set[str] = set()
    for index, clause in enumerate(rule_ir.clauses):
        if not clause_is_post_shoot_hit_target_selection(clause):
            continue
        clause_ids.update(
            effect_clause.clause_id
            for effect_clause in post_shoot_selected_target_effect_clauses_after(
                rule_ir.clauses,
                index,
            )
        )
    return tuple(sorted(clause_ids))


def rule_has_post_fight_hit_target_effect(rule_ir: RuleIR) -> bool:
    return bool(post_fight_hit_target_effect_clause_ids(rule_ir))


def post_fight_hit_target_effect_clause_ids(rule_ir: RuleIR) -> tuple[str, ...]:
    clause_ids: set[str] = set()
    for index, clause in enumerate(rule_ir.clauses):
        if not clause_is_post_fight_hit_target_selection(clause):
            continue
        clause_ids.update(
            effect_clause.clause_id
            for effect_clause in post_fight_selected_target_effect_clauses_after(
                rule_ir.clauses,
                index,
            )
        )
    return tuple(sorted(clause_ids))


def rule_has_shooting_start_selected_target_effect(rule_ir: RuleIR) -> bool:
    return bool(shooting_start_selected_target_effect_clause_ids(rule_ir))


def shooting_start_selected_target_effect_clause_ids(rule_ir: RuleIR) -> tuple[str, ...]:
    clause_ids: set[str] = set()
    for index, clause in enumerate(rule_ir.clauses):
        if not clause_is_shooting_start_selected_target_selection(clause):
            continue
        clause_ids.update(
            effect_clause.clause_id
            for effect_clause in shooting_start_selected_target_effect_clauses_after(
                rule_ir.clauses,
                index,
            )
        )
    return tuple(sorted(clause_ids))


def rule_has_movement_end_selected_target_effect(rule_ir: RuleIR) -> bool:
    return bool(movement_end_selected_target_effect_clause_ids(rule_ir))


def selected_target_effect_consumer_ids_for_rule(rule_ir: RuleIR) -> tuple[str, ...]:
    consumer_ids: set[str] = set()
    predicates_and_ids = (
        (
            rule_has_fight_start_selected_target_effect,
            CATALOG_IR_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        ),
        (
            rule_has_post_shoot_hit_target_effect,
            CATALOG_IR_POST_SHOOT_HIT_TARGET_EFFECT_CONSUMER_ID,
        ),
        (
            rule_has_post_fight_hit_target_effect,
            CATALOG_IR_POST_FIGHT_HIT_TARGET_EFFECT_CONSUMER_ID,
        ),
        (
            rule_has_shooting_start_selected_target_effect,
            CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        ),
        (
            rule_has_movement_end_selected_target_effect,
            CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID,
        ),
    )
    for predicate, consumer_id in predicates_and_ids:
        if predicate(rule_ir):
            consumer_ids.add(consumer_id)
    return tuple(sorted(consumer_ids))


def movement_end_selected_target_effect_clause_ids(rule_ir: RuleIR) -> tuple[str, ...]:
    clause_ids: set[str] = set()
    for index, clause in enumerate(rule_ir.clauses):
        if not clause_is_movement_end_selected_target_selection(clause):
            continue
        clause_ids.update(
            effect_clause.clause_id
            for effect_clause in movement_end_selected_target_effect_clauses_after(
                rule_ir.clauses,
                index,
            )
        )
    return tuple(sorted(clause_ids))


def contextual_consumers_for_clause(
    *,
    rule_ir: RuleIR,
    clause: RuleClause,
) -> tuple[str, ...]:
    if type(rule_ir) is not RuleIR or type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog contextual consumer classification requires RuleIR.")
    if clause not in rule_ir.clauses:
        raise GameLifecycleError("Catalog contextual consumer clause is not in RuleIR.")
    consumer_ids: set[str] = set()
    if clause.clause_id in fight_start_selected_target_effect_clause_ids(rule_ir):
        consumer_ids.add(CATALOG_IR_SELECTED_TARGET_EFFECT_CONSUMER_ID)
    if clause.clause_id in post_shoot_hit_target_effect_clause_ids(rule_ir):
        consumer_ids.add(CATALOG_IR_POST_SHOOT_HIT_TARGET_EFFECT_CONSUMER_ID)
    if clause.clause_id in post_fight_hit_target_effect_clause_ids(rule_ir):
        consumer_ids.add(CATALOG_IR_POST_FIGHT_HIT_TARGET_EFFECT_CONSUMER_ID)
    if clause.clause_id in shooting_start_selected_target_effect_clause_ids(rule_ir):
        consumer_ids.add(CATALOG_IR_SHOOTING_START_SELECTED_TARGET_EFFECT_CONSUMER_ID)
    if clause.clause_id in movement_end_selected_target_effect_clause_ids(rule_ir):
        consumer_ids.add(CATALOG_IR_MOVEMENT_END_SELECTED_TARGET_EFFECT_CONSUMER_ID)
    return tuple(sorted(consumer_ids))


def clause_is_post_shoot_hit_target_selection(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-shoot matcher requires RuleClause.")
    if clause.trigger is None or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    if clause.target is None or clause.target.kind is not RuleTargetKind.ENEMY_UNIT:
        return False
    parameters = parameter_payload(clause.trigger.parameters)
    target_parameters = parameter_payload(clause.target.parameters)
    return (
        clause.is_supported
        and clause.template_id == "phase17c:selected-target-constraint"
        and all(
            selected_target_selection_condition_is_supported(condition)
            for condition in clause.conditions
        )
        and not clause.effects
        and clause.duration is None
        and _post_shoot_trigger_parameters_are_supported(parameters)
        and parameters.get("timing_window") == "just_after_friendly_unit_has_shot"
        and parameters.get("target_relationship") == "hit_by_those_attacks"
        and parameters.get("owner") == "active_player"
        and parameters.get("phase") == BattlePhase.SHOOTING.value
        and parameters.get("edge") == "after"
        and not set(target_parameters)
        - {
            "allegiance",
            "excluded_keywords",
            "required_keyword",
            "required_keyword_sequence",
            "target_relationship",
        }
        and (
            "excluded_keywords" not in target_parameters
            or _valid_keyword_exclusion(target_parameters["excluded_keywords"])
        )
        and {"allegiance", "target_relationship"}.issubset(target_parameters)
        and target_parameters.get("allegiance") == "enemy"
        and target_parameters.get("target_relationship") == "hit_by_those_attacks"
    )


def clause_is_post_fight_hit_target_selection(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-fight matcher requires RuleClause.")
    if clause.trigger is None or clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    if clause.target is None or clause.target.kind is not RuleTargetKind.ENEMY_UNIT:
        return False
    parameters = parameter_payload(clause.trigger.parameters)
    target_parameters = parameter_payload(clause.target.parameters)
    return (
        clause.is_supported
        and clause.template_id == "phase17c:selected-target-constraint"
        and all(
            selected_target_selection_condition_is_supported(condition)
            for condition in clause.conditions
        )
        and not clause.effects
        and clause.duration is None
        and frozenset(parameters) == _POST_FIGHT_FILTERED_TRIGGER_KEYS
        and parameters.get("timing_window") == "just_after_friendly_model_finished_attacks"
        and parameters.get("target_relationship") == "hit_by_those_attacks"
        and parameters.get("owner") == "attacking_model_controller"
        and parameters.get("phase") == BattlePhase.FIGHT.value
        and parameters.get("edge") == "after"
        and parameters.get("subject") == "this_model"
        and parameters.get("attacker_model_reference") == "this_model"
        and set(target_parameters) == {"allegiance", "target_relationship"}
        and target_parameters.get("allegiance") == "enemy"
        and target_parameters.get("target_relationship") == "hit_by_those_attacks"
    )


def post_shoot_target_once_per_turn(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-shoot frequency query requires RuleClause.")
    return any(
        condition.kind is RuleConditionKind.FREQUENCY_LIMIT
        and parameter_payload(condition.parameters)
        == {
            "maximum_uses": 1,
            "scope": "turn",
            "subject": "selected_target_unit",
        }
        for condition in clause.conditions
    )


def post_shoot_target_selection_is_optional(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog post-shoot optional query requires RuleClause.")
    if not clause_is_post_shoot_hit_target_selection(clause):
        raise GameLifecycleError("Catalog post-shoot optional query requires a selection clause.")
    if clause.trigger is None:
        raise GameLifecycleError("Catalog post-shoot selection clause requires a trigger.")
    return parameter_payload(clause.trigger.parameters).get("optional") is True


def post_shoot_selection_d6_threshold(clause: RuleClause) -> int | None:
    if not clause_is_post_shoot_hit_target_selection(clause) or clause.trigger is None:
        raise GameLifecycleError("Post-shoot dice gate requires a supported selection clause.")
    value = parameter_payload(clause.trigger.parameters).get(_POST_SHOOT_SELECTION_D6_THRESHOLD)
    return value if type(value) is int else None


def _valid_keyword_exclusion(value: object) -> bool:
    if type(value) is not tuple or not value:
        return False
    return all(
        type(token) is str and bool(token) and token == token.upper()
        for token in cast(tuple[object, ...], value)
    )


def _post_shoot_trigger_parameters_are_supported(
    parameters: dict[str, RuleParameterValue],
) -> bool:
    parameter_keys = frozenset(parameters)
    if _POST_SHOOT_REQUIRES_ORDINARY_SHOOTING in parameters:
        if parameters[_POST_SHOOT_REQUIRES_ORDINARY_SHOOTING] is not True:
            return False
        parameter_keys -= {_POST_SHOOT_REQUIRES_ORDINARY_SHOOTING}
    if _POST_SHOOT_SELECTION_D6_THRESHOLD in parameters:
        threshold = parameters[_POST_SHOOT_SELECTION_D6_THRESHOLD]
        if type(threshold) is not int or not 2 <= threshold <= 6 or "optional" in parameters:
            return False
        parameter_keys -= {_POST_SHOOT_SELECTION_D6_THRESHOLD}
    if parameter_keys in {_POST_SHOOT_TRIGGER_KEYS, _POST_SHOOT_OPTIONAL_TRIGGER_KEYS}:
        if "optional" in parameters and parameters.get("optional") is not True:
            return False
        return parameters.get("subject") in {
            "this_model",
            "this_models_unit",
            "this_unit",
        }
    return (
        parameter_keys == _POST_SHOOT_FILTERED_TRIGGER_KEYS
        and parameters.get("subject") == "this_model"
        and parameters.get("attacker_model_reference") == "this_model"
        and _valid_weapon_names(parameters.get("weapon_names"))
    )


def _valid_weapon_names(value: object) -> bool:
    if type(value) is not tuple or not value:
        return False
    return all(type(name) is str and bool(name.strip()) for name in cast(tuple[object, ...], value))


def requires_allocated_model_for_reroll(clause: RuleClause) -> bool:
    """Unit lookup and generic roll hooks lack physical allocation authority."""
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("gate_subject") == "allocated_model"
        for condition in clause.conditions
    ) and any(effect.kind is RuleEffectKind.REROLL_PERMISSION for effect in clause.effects)


def clause_targets_roll_reroll_unit(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    if requires_allocated_model_for_reroll(clause):
        return False
    if clause.target is None:
        return False
    if clause.target.kind in (RuleTargetKind.THIS_UNIT, RuleTargetKind.THIS_MODEL):
        return True
    return (
        clause.target.kind is RuleTargetKind.SELECTED_UNIT
        and clause_has_leading_unit_relationship(clause)
    )


def clause_has_leading_unit_relationship(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog rule consumer requires RuleClause values.")
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship") == "this_model_leading_unit"
        for condition in clause.conditions
    )
