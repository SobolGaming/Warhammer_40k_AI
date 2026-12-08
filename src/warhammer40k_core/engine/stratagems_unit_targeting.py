"""Source-bound checks for charge completion and canonical friendly targets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import StratagemEligibilityContext


def charge_completed_target_error(
    context: StratagemEligibilityContext | None, target_unit_instance_id: str
) -> str | None:
    if context is None or context.trigger_kind is not TimingTriggerKind.AFTER_UNIT_ENDS_CHARGE_MOVE:
        return "requires_charge_completed_trigger"
    trigger = context.trigger_payload
    if (
        not isinstance(trigger, dict)
        or trigger.get("triggering_unit_instance_id") != target_unit_instance_id
    ):
        return "target_not_charge_source_unit"
    return None


def canonical_friendly_target_error(
    state: GameState, target_unit_instance_id: str, *, require_battlefield: bool
) -> str | None:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=target_unit_instance_id)
    if unit.unit_instance_id != target_unit_instance_id:
        return "target_not_canonical_rules_unit"
    if not unit.alive_models():
        return "target_unit_destroyed"
    if require_battlefield and (
        state.battlefield_state is None
        or not any(
            candidate.unit_instance_id == target_unit_instance_id
            for candidate in placed_alive_rules_unit_views(state=state)
        )
    ):
        return "target_unit_not_on_battlefield"
    return None
