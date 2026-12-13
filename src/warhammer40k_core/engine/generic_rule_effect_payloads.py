from __future__ import annotations

from collections.abc import Mapping

from warhammer40k_core.engine.effects import GENERIC_RULE_EFFECT_KIND
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError


def generic_rule_effect_index_from_payload(effect_payload: Mapping[str, JsonValue]) -> int:
    value = effect_payload.get("effect_index")
    if type(value) is not int or value < 0:
        raise GameLifecycleError("Generic RuleIR effect_index must be a non-negative int.")
    return value


def generic_rule_effect_payload_grants_ability(
    effect_payload: Mapping[str, JsonValue],
    *,
    ability: str,
) -> bool:
    if effect_payload.get("effect_kind") != GENERIC_RULE_EFFECT_KIND:
        return False
    rule_effect = effect_payload.get("effect")
    if not isinstance(rule_effect, dict):
        raise GameLifecycleError("Generic RuleIR effect payload requires effect object.")
    return rule_effect_grants_ability(rule_effect, ability=ability)


def rule_effect_grants_ability(
    rule_effect: Mapping[str, JsonValue],
    *,
    ability: str,
) -> bool:
    return (
        rule_effect.get("kind") == "grant_ability"
        and rule_effect_ability_parameter(rule_effect) == ability
    )


def rule_effect_ability_parameter(rule_effect: Mapping[str, JsonValue]) -> str | None:
    if rule_effect.get("kind") != "grant_ability":
        return None
    raw_parameters = rule_effect.get("parameters")
    if not isinstance(raw_parameters, list):
        raise GameLifecycleError("Generic grant_ability effect parameters must be a list.")
    for parameter in raw_parameters:
        if not isinstance(parameter, dict):
            raise GameLifecycleError("Generic grant_ability effect parameter must be an object.")
        if parameter.get("key") != "ability":
            continue
        value = parameter.get("value")
        if type(value) is not str:
            raise GameLifecycleError("Generic grant_ability ability parameter must be a string.")
        return value
    return None


def single_grant_ability_payload(
    effect_payloads: tuple[dict[str, JsonValue], ...],
    *,
    ability: str,
) -> dict[str, JsonValue]:
    matching = tuple(
        payload
        for payload in effect_payloads
        if generic_rule_effect_payload_grants_ability(payload, ability=ability)
    )
    if len(matching) != 1:
        raise GameLifecycleError("Generic fight activation RuleIR must grant exactly one ability.")
    return matching[0]


def generic_rule_effect_parameters(effect_payload: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    raw_effect = effect_payload.get("effect")
    if not isinstance(raw_effect, dict):
        raise GameLifecycleError("Generic lifecycle effect payload requires effect object.")
    raw_parameters = raw_effect.get("parameters")
    if not isinstance(raw_parameters, list):
        raise GameLifecycleError("Generic lifecycle effect payload requires parameters.")
    parameters: dict[str, JsonValue] = {}
    for raw_parameter in raw_parameters:
        if not isinstance(raw_parameter, dict):
            raise GameLifecycleError("Generic lifecycle effect parameter must be an object.")
        key = raw_parameter.get("key")
        if type(key) is not str:
            raise GameLifecycleError("Generic lifecycle effect parameter requires key.")
        if key in parameters:
            raise GameLifecycleError("Generic lifecycle effect parameters must be unique.")
        parameters[key] = validate_json_value(raw_parameter.get("value"))
    return parameters
