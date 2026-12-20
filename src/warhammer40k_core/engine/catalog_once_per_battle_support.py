from __future__ import annotations

from collections.abc import Callable

from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_frequency import optional_ability_frequency_condition
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectSpec,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)


def clause_has_optional_once_per_battle_activation(clause: RuleClause) -> bool:
    return optional_ability_frequency_condition(clause) is not None


def clause_has_unconsumed_once_per_battle_activation(clause: RuleClause) -> bool:
    return clause_has_optional_once_per_battle_activation(
        clause
    ) and not clause_is_runtime_once_per_battle_activation(clause)


def clause_is_runtime_once_per_battle_activation(clause: RuleClause) -> bool:
    return (
        clause_is_fight_start_once_per_battle_activation(clause)
        or clause_is_any_phase_start_once_per_battle_activation(clause)
        or clause_is_own_command_once_per_battle_activation(clause)
        or clause_is_pre_normal_move_once_per_battle_activation(clause)
    )


def clause_is_runtime_once_per_battle_with_default_execution_consumers(
    clause: RuleClause,
    *,
    consumer_ids_for_effect: Callable[[RuleEffectSpec], tuple[str, ...]],
) -> bool:
    if not clause_is_runtime_once_per_battle_activation(clause):
        return False
    from warhammer40k_core.engine.rule_execution import default_rule_execution_registry

    registry = default_rule_execution_registry()
    return all(
        consumer_ids_for_effect(effect)
        and registry.binding_for_effect(clause=clause, effect=effect) is not None
        for effect in clause.effects
    )


def clause_is_pre_normal_move_once_per_battle_activation(clause: RuleClause) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog once-per-battle classification requires RuleClause.")
    condition = optional_ability_frequency_condition(clause)
    if (
        not clause.is_supported
        or not clause.effects
        or condition is None
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_MODEL
    ):
        return False
    trigger = parameter_payload(clause.trigger.parameters)
    return (
        trigger
        == {
            "action": "normal_move",
            "owner": "active_player",
            "optional": True,
            "phase": "movement",
            "subject": "this_model",
            "timing_window": "before_normal_move",
        }
        and parameter_payload(condition.parameters).get("usage_subject") == "this_model"
    )


def clause_is_any_phase_start_once_per_battle_activation(clause: RuleClause) -> bool:
    return _clause_is_phase_start_once_per_battle_activation(clause, phase="any")


def command_unit_source_profile(clause: RuleClause) -> str | None:
    """Only opt in a unit-scoped Command trigger with a specific bearer profile."""
    condition = optional_ability_frequency_condition(clause)
    if condition is None or clause.trigger is None:
        return None
    if parameter_payload(condition.parameters).get("usage_subject") != "this_unit":
        return None
    profile = parameter_payload(clause.trigger.parameters).get("required_source_profile")
    return profile if isinstance(profile, str) and profile.strip() else None


def clause_is_own_command_once_per_battle_activation(clause: RuleClause) -> bool:
    condition = optional_ability_frequency_condition(clause)
    profile = command_unit_source_profile(clause)
    expected = {"phase": "command", "edge": "during", "owner": "self", "optional": True}
    if profile is not None:
        expected["required_source_profile"] = profile
    return (
        clause.is_supported
        and bool(clause.effects)
        and condition is not None
        and (
            profile is not None
            or parameter_payload(condition.parameters).get("usage_subject") == "army"
        )
        and clause.trigger is not None
        and clause.trigger.kind is RuleTriggerKind.TIMING_WINDOW
        and parameter_payload(clause.trigger.parameters) == expected
        and clause.target is not None
        and clause.target.kind is RuleTargetKind.THIS_UNIT
    )


def clause_is_fight_start_once_per_battle_activation(clause: RuleClause) -> bool:
    return _clause_is_phase_start_once_per_battle_activation(clause, phase=BattlePhase.FIGHT.value)


def _clause_is_phase_start_once_per_battle_activation(clause: RuleClause, *, phase: str) -> bool:
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Catalog once-per-battle classification requires RuleClause.")
    if not clause.is_supported or not clause.effects:
        return False
    condition = optional_ability_frequency_condition(clause)
    if condition is None or clause.trigger is None or clause.target is None:
        return False
    if clause.trigger.kind is not RuleTriggerKind.TIMING_WINDOW:
        return False
    trigger = parameter_payload(clause.trigger.parameters)
    if trigger.get("edge") != "start" or trigger.get("phase") != phase:
        return False
    usage_subject = parameter_payload(condition.parameters).get("usage_subject")
    if usage_subject in {"this_model", "bearer"}:
        return clause.target.kind is RuleTargetKind.THIS_MODEL
    if usage_subject == "this_unit":
        return clause.target.kind is RuleTargetKind.THIS_UNIT
    raise GameLifecycleError("Catalog once-per-battle usage_subject is unsupported.")
