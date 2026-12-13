"""A destroyed physical unit retains its model keywords, independent of surviving leaders."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import (
        StratagemEligibilityContext,
        StratagemTargetSpec,
    )


def destroyed_bodyguard_id(state: GameState, player_id: str, logical_id: str) -> str | None:
    """Core 19.02 resolves the frozen formation only when its final model dies."""
    for record in state.starting_attached_unit_records:
        if record.player_id != player_id:
            continue
        if logical_id in record.component_unit_instance_ids:
            return None
        if logical_id == record.attached_unit_instance_id:
            army = state.army_definition_for_player(player_id)
            if army is None or any(
                army.source_unit_by_id(uid).alive_own_models()
                for uid in record.component_unit_instance_ids
            ):
                return None
            return record.bodyguard_unit_instance_id
    return logical_id


def destroyed_component_error(
    state: GameState,
    unit_id: str,
    spec: StratagemTargetSpec,
    context: StratagemEligibilityContext | None,
) -> str | None:
    from warhammer40k_core.engine.stratagems_model import DESTROYED_TARGET_UNIT_CONTEXT_KEY
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    if (
        context is None
        or context.trigger_kind is not TimingTriggerKind.AFTER_UNIT_DESTROYED
        or not isinstance(context.trigger_payload, dict)
        or context.trigger_payload.get(DESTROYED_TARGET_UNIT_CONTEXT_KEY) != [unit_id]
    ):
        return "target_not_in_destruction_context"
    logical = context.trigger_payload.get("destroyed_rules_unit_instance_id", unit_id)
    if (
        not isinstance(logical, str)
        or destroyed_bodyguard_id(state, context.player_id, logical) != unit_id
    ):
        return "target_not_destroyed_component"
    army = state.army_definition_for_player(context.player_id)
    if army is None:
        return "unknown_target_unit"
    unit = next((u for u in army.units if u.unit_instance_id == unit_id), None)
    if unit is None or unit.alive_own_models():
        return "target_not_destroyed_component"
    keywords = {k for m in unit.own_models for k in m.keywords}
    faction = {k for m in unit.own_models for k in m.faction_keywords}
    if not keywords.issuperset(spec.required_keywords) or (
        spec.required_keywords_any and keywords.isdisjoint(spec.required_keywords_any)
    ):
        return "unit_missing_required_keyword"
    if not faction.issuperset(spec.required_faction_keywords):
        return "unit_missing_required_faction_keyword"
    if not keywords.isdisjoint(spec.excluded_keywords) or not faction.isdisjoint(
        spec.excluded_faction_keywords
    ):
        return "unit_has_excluded_keyword"
    return None
