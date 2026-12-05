from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems_model import JUST_SHOT_UNIT_CONTEXT_KEY
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems_model import (
        StratagemEligibilityContext,
        StratagemTargetBinding,
    )

_validate_identifier = IdentifierValidator(GameLifecycleError)


def just_shot_target_context_error(
    *,
    state: GameState,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
) -> str | None:
    if context.trigger_kind is not TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT:
        return "just_shot_requires_unit_has_shot_trigger"
    if context.phase is not BattlePhase.SHOOTING:
        return "just_shot_requires_shooting_phase"
    if context.player_id != context.active_player_id:
        return "just_shot_requires_own_turn"
    out_of_phase = state.out_of_phase_shooting_state
    if (
        out_of_phase is not None
        and (sequence := out_of_phase.pending_completed_attack_sequence) is not None
        and isinstance(context.trigger_payload, dict)
        and context.trigger_payload.get("attack_sequence_id") == sequence.sequence_id
    ):
        return "just_shot_requires_in_phase_shooting"
    shot_unit_id = just_shot_unit_id_or_none(context)
    if shot_unit_id is None:
        return "missing_just_shot_unit_context"
    if target_binding is None:
        return None
    if target_binding.target_unit_instance_id is None:
        raise GameLifecycleError("Stratagem target binding requires a unit id.")
    if target_binding.target_unit_instance_id != shot_unit_id:
        return "unit_not_just_shot"
    return None


def just_shot_unit_id_or_none(context: StratagemEligibilityContext) -> str | None:
    trigger_payload = context.trigger_payload
    if not isinstance(trigger_payload, dict):
        return None
    raw_unit_id = trigger_payload.get(JUST_SHOT_UNIT_CONTEXT_KEY)
    if type(raw_unit_id) is not str:
        return None
    return _validate_identifier("Just-shot unit id", raw_unit_id)
