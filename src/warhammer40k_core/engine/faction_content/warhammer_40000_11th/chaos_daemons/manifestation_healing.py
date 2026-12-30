"""Shared casualty eligibility and one-model healing for Daemonic Manifestation."""

from __future__ import annotations

from warhammer40k_core.core.dice import D3RollResult
from warhammer40k_core.engine.battle_shock_hooks import BattleShockOutcomeContext
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.healing import (
    HealingEffect,
    resolve_healing_until_blocked,
    wounded_healing_model_ids,
)
from warhammer40k_core.engine.healing_geometry import healing_opposing_player_id
from warhammer40k_core.engine.phase import LifecycleStatus
from warhammer40k_core.engine.rules_units import RulesUnitView


def resolve_manifestation_healing(
    *,
    context: BattleShockOutcomeContext,
    daemon_player_id: str,
    target: RulesUnitView,
    hook_id: str,
    source_rule_id: str,
    d3_result: D3RollResult,
) -> LifecycleStatus | None:
    effect = model_effect(
        state=context.state,
        result_id=context.result.result_id,
        daemon_player_id=daemon_player_id,
        target_id=target.unit_instance_id,
        hook_id=hook_id,
        source_rule_id=source_rule_id,
        d3_result=d3_result,
    )
    resolved, pending = resolve_healing_until_blocked(
        state=context.state,
        decisions=context.decisions,
        ruleset_descriptor=context.state.runtime_ruleset_descriptor(),
        effect=effect,
    )
    context.decisions.event_log.append(
        "chaos_daemons_daemonic_manifestation_healing_resolved",
        healing_report(
            game_id=context.state.game_id,
            battle_round=context.state.battle_round,
            phase=context.phase.value,
            result_id=context.result.result_id,
            d3_result=d3_result,
            effect=resolved,
        ),
    )
    if pending is None:
        return None
    return LifecycleStatus.waiting_for_decision(
        stage=context.state.stage,
        decision_request=pending,
        payload={"phase_body_status": "battle_shock_outcome_pending"},
    )


def eligible_destroyed_non_character_model_ids(
    *,
    removed_ids: set[str],
    rules_unit: RulesUnitView,
) -> tuple[str, ...]:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        army_rule,
    )

    character_model_ids = set(rules_unit.character_model_ids(rules_unit.own_models))
    for component in rules_unit.components:
        if army_rule.unit_has_keyword(component.unit, "CHARACTER"):
            character_model_ids.update(
                model.model_instance_id for model in component.unit.own_models
            )
    return tuple(
        sorted(
            model.model_instance_id
            for model in rules_unit.own_models
            if not model.is_alive
            and model.model_instance_id in removed_ids
            and model.model_instance_id not in character_model_ids
        )
    )


def alternative_healing_context(target: RulesUnitView) -> dict[str, list[str]]:
    wounded = wounded_healing_model_ids(target)
    return {"alternative_heal_model_ids": list(wounded)} if wounded else {}


def model_effect(
    *,
    state: GameState,
    result_id: str,
    daemon_player_id: str,
    target_id: str,
    hook_id: str,
    source_rule_id: str,
    d3_result: D3RollResult,
) -> HealingEffect:
    return HealingEffect(
        effect_id=f"{hook_id}:daemonic-manifestation:{result_id}",
        target_unit_instance_id=target_id,
        amount=d3_result.value,
        opposing_player_id=healing_opposing_player_id(state=state, player_id=daemon_player_id),
        selection_actor_player_id=daemon_player_id,
        source_rule_id=source_rule_id,
        source_context={
            "hook_id": hook_id,
            "effect_kind": "daemonic_manifestation",
            "battle_shock_result_id": result_id,
            "player_id": daemon_player_id,
            "unit_instance_id": target_id,
            "single_model_heal": True,
            "d3_result": validate_json_value(d3_result.to_payload()),
        },
    )


def healing_report(
    *,
    game_id: str,
    battle_round: int,
    phase: str,
    result_id: str,
    d3_result: D3RollResult,
    effect: HealingEffect,
) -> dict[str, JsonValue]:
    return {
        "game_id": game_id,
        "battle_round": battle_round,
        "phase": phase,
        "source_rule_id": effect.source_rule_id,
        "battle_shock_result_id": result_id,
        "player_id": effect.selection_actor_player_id,
        "unit_instance_id": effect.target_unit_instance_id,
        "d3_result": validate_json_value(d3_result.to_payload()),
        "healing_effect": validate_json_value(effect.to_payload()),
    }


def revival_report(
    *,
    game_id: str,
    battle_round: int,
    phase: str,
    result_id: str,
    d3_result: D3RollResult,
    effect: HealingEffect,
    destroyed_ids: tuple[str, ...],
    request_id: str,
) -> dict[str, JsonValue]:
    return {
        **healing_report(
            game_id=game_id,
            battle_round=battle_round,
            phase=phase,
            result_id=result_id,
            d3_result=d3_result,
            effect=effect,
        ),
        "rules_unit_instance_id": effect.target_unit_instance_id,
        "eligible_destroyed_model_ids": list(destroyed_ids),
        "decision_request_id": request_id,
    }
