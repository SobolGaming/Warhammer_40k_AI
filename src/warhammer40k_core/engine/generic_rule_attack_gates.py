"""Context gates for generic RuleIR attack effects."""

from __future__ import annotations

from typing import cast

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.generic_rule_effect_targets import (
    GenericAttackEffect,
    attack_role_parameter,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords
from warhammer40k_core.rules.rule_ir import RuleTargetKind


def generic_effect_fight_activation_applies(*, state: object, effect: GenericAttackEffect) -> bool:
    payload = effect.persisting_effect.effect_payload
    if not isinstance(payload, dict) or "fight_activation" not in payload:
        return True
    from warhammer40k_core.engine.game_state import GameState

    selection = payload["fight_activation"]
    if (
        not isinstance(selection, dict)
        or set(selection) != {"request_id", "result_id"}
        or any(type(value) is not str or not value for value in selection.values())
        or type(state) is not GameState
    ):
        raise GameLifecycleError("Attack effect requires a valid Fight activation identity.")
    fight = state.fight_phase_state
    activation = None if fight is None else fight.active_activation
    return (
        activation is not None
        and activation.request_id == selection["request_id"]
        and activation.result_id == selection["result_id"]
    )


def generic_effect_source_phase_applies(
    *,
    effect: GenericAttackEffect,
    source_phase: object,
) -> bool:
    required_phase = effect.parameters.get("source_phase")
    if required_phase is None:
        return True
    if type(required_phase) is not str:
        raise GameLifecycleError("Generic RuleIR source_phase must be a string.")
    phase_value = _source_phase_value_or_none(source_phase)
    if phase_value is None:
        return False
    return phase_value == required_phase


def generic_effect_selected_target_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    target_unit_instance_id: str | None,
) -> bool:
    selected_target_id = effect.parameters.get("selected_target_unit_instance_id")
    if selected_target_id is None:
        return True
    if type(selected_target_id) is not str:
        raise GameLifecycleError(
            "Generic RuleIR selected_target_unit_instance_id must be a string."
        )
    if (
        effect.target_kind is RuleTargetKind.SELECTED_UNIT
        and attack_role_parameter(effect.parameters) == "attacker"
    ):
        return True
    if target_unit_instance_id is None:
        return False
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR selected-target gate requires GameState.")
    selected_rules_unit_id = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier(
            "selected_target_unit_instance_id",
            selected_target_id,
        ),
    ).unit_instance_id
    current_target_rules_unit_id = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier(
            "target_unit_instance_id",
            target_unit_instance_id,
        ),
    ).unit_instance_id
    return current_target_rules_unit_id == selected_rules_unit_id


def generic_effect_charge_move_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
) -> bool:
    required = effect.parameters.get("requires_charge_move_this_turn")
    if required is None or required is False:
        return True
    if required is not True:
        raise GameLifecycleError("Generic RuleIR requires_charge_move_this_turn must be boolean.")
    from warhammer40k_core.engine.fight_order import CHARGE_FIGHTS_FIRST_EFFECT_KIND
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR charge-move gate requires GameState.")
    for persisting_effect in state.persisting_effects_for_unit(attacking_unit_instance_id):
        payload = persisting_effect.effect_payload
        if not isinstance(payload, dict):
            continue
        if payload.get("effect_kind") == CHARGE_FIGHTS_FIRST_EFFECT_KIND:
            return True
    return False


def generic_effect_target_keyword_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    target_unit_instance_id: str | None,
) -> bool:
    required_keyword = effect.parameters.get("target_required_keyword")
    raw_alternatives = effect.parameters.get("target_keywords_any")
    if required_keyword is None and raw_alternatives is None:
        return True
    alternatives = _keyword_sequence_parameter(raw_alternatives, field="target_keywords_any")
    if required_keyword is not None and type(required_keyword) is not str:
        raise GameLifecycleError("Generic RuleIR target_required_keyword must be a string.")
    if target_unit_instance_id is None:
        return False
    if required_keyword is not None and not _unit_has_keyword(
        state=state, unit_instance_id=target_unit_instance_id, keyword=required_keyword
    ):
        return False
    return not alternatives or any(
        _unit_has_keyword(state=state, unit_instance_id=target_unit_instance_id, keyword=keyword)
        for keyword in alternatives
    )


def generic_effect_required_keyword_sequence_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    target_unit_instance_id: str | None,
) -> bool:
    required_keywords = _keyword_sequence_parameter(
        effect.parameters.get("required_keyword_sequence")
    )
    required_keyword = effect.parameters.get("required_keyword")
    if required_keyword is not None:
        if type(required_keyword) is not str:
            raise GameLifecycleError("Generic RuleIR required_keyword must be a string.")
        required_keywords = (*required_keywords, required_keyword)
    if not required_keywords:
        return True
    if effect.role == "attacker":
        unit_id = attacking_unit_instance_id
    else:
        if target_unit_instance_id is None:
            return False
        unit_id = target_unit_instance_id
    return all(
        _unit_has_keyword(state=state, unit_instance_id=unit_id, keyword=keyword)
        for keyword in required_keywords
    )


def generic_effect_attacker_model_keywords_apply(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str,
) -> bool:
    """A physical model does not inherit the other members' keywords."""
    required = _keyword_sequence_parameter(
        effect.parameters.get("required_attacker_model_keywords"),
        field="required_attacker_model_keywords",
    )
    if not required:
        return True
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR attacker model requires GameState.")
    attacker = rules_unit_view_by_id(
        state=state, unit_instance_id=attacking_unit_instance_id
    ).model_by_id(attacker_model_instance_id)
    return set(required).issubset((*attacker.keywords, *attacker.faction_keywords))


def generic_effect_living_source_model_applies(
    *, state: object, effect: GenericAttackEffect, unit_id: str | None
) -> bool:
    required = effect.parameters.get("requires_living_source_model")
    if required is None:
        return True
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if required is not True or effect.source_model_instance_id is None:
        raise GameLifecycleError("Generic RuleIR living source model identity is required.")
    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR living source model requires GameState.")
    if unit_id is None:
        return False
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    return any(
        model.model_instance_id == effect.source_model_instance_id
        for model in rules_unit.alive_models()
    )


def _source_phase_value_or_none(source_phase: object) -> str | None:
    if source_phase is None:
        return None
    if type(source_phase) is BattlePhase:
        value = source_phase.value
    elif type(source_phase) is str:
        value = source_phase
    else:
        raise GameLifecycleError("Generic RuleIR source phase must be a phase token.")
    return _validate_identifier("source_phase", value)


def _unit_has_keyword(*, state: object, unit_instance_id: str, keyword: str) -> bool:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR keyword gate requires GameState.")
    rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier("unit_instance_id", unit_instance_id),
    )
    return unit_has_required_keywords(
        unit_keywords=rules_unit.keywords,
        name_keywords=rules_unit.datasheet_name_keywords,
        faction_keywords=rules_unit.faction_keywords,
        required_keywords=(_validate_identifier("keyword", keyword),),
    )


def _keyword_sequence_parameter(
    value: object, *, field: str = "required_keyword_sequence"
) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise GameLifecycleError(f"Generic RuleIR {field} must be a list.")
    keywords: list[str] = []
    for item in cast(list[object], value):
        if type(item) is not str:
            raise GameLifecycleError(f"Generic RuleIR {field} must contain strings.")
        keywords.append(_validate_identifier(field, item))
    if not keywords:
        raise GameLifecycleError(f"Generic RuleIR {field} must not be empty.")
    return tuple(keywords)


_validate_identifier = IdentifierValidator(GameLifecycleError)
