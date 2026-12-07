from __future__ import annotations

from warhammer40k_core.engine.catalog_return_on_death_sequencing import candidates_for_captures
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.return_on_death import (
    PendingReturnOnDeath,
    ReturnDestroyedTargetScope,
    ReturnRestoreWoundsMode,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding, TurnEndRequestContext
from warhammer40k_core.engine.unit_destroyed_hooks import model_destroyed_events_for_lifecycle_phase

from .stratagems import DETACHMENT_ID

ENHANCEMENT_ID = "000010014002"
SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:"
    f"enhancement:emperors-children:{DETACHMENT_ID}:{ENHANCEMENT_ID}"
)
CLAUSE_ID = f"{SOURCE_ID}:first-destruction"


def phase_end_binding() -> TurnEndHookBinding:
    return TurnEndHookBinding(
        hook_id=f"{SOURCE_ID}:phase-end",
        source_id=SOURCE_ID,
        trigger_kind=TimingTriggerKind.END_PHASE,
        candidate_handler=_candidates,
    )


def _candidates(context: TurnEndRequestContext) -> tuple[TimingRuleCandidate, ...]:
    state = context.state
    bearers = {
        model_id: army.player_id
        for army in state.army_definitions
        if DETACHMENT_ID in army.detachment_selection.detachment_ids
        for model_id in assigned_enhancement_bearer_model_ids(army, enhancement_id=ENHANCEMENT_ID)
    }
    if not bearers:
        return ()
    captures: list[tuple[str, PendingReturnOnDeath]] = []
    consumed = set(state.return_on_death_consumed_keys)
    for _, event_id, payload in model_destroyed_events_for_lifecycle_phase(
        state=state, event_log=context.decisions.event_log, completed_phase=context.completed_phase
    ):
        model_id = payload.get("model_instance_id")
        if type(model_id) is not str or model_id not in bearers:
            continue
        pending = PendingReturnOnDeath(
            pending_id=f"{CLAUSE_ID}:{event_id}",
            source_rule_id=SOURCE_ID,
            source_ability_id=ENHANCEMENT_ID,
            source_clause_id=CLAUSE_ID,
            source_effect_index=0,
            owner_player_id=bearers[model_id],
            target_scope=ReturnDestroyedTargetScope.DESTROYED_MODEL,
            destroyed_unit_instance_id=state.unit_instance_id_for_model(model_id),
            destroyed_model_instance_id=model_id,
            destroyed_position_payload=validate_json_value(
                {
                    "source": "model_destroyed_event",
                    "model_destroyed_event_id": event_id,
                    "model_destroyed_payload": payload,
                }
            ),
            trigger_battle_round=state.battle_round,
            trigger_phase=context.completed_phase.value,
            resolution_timing="phase_end",
            roll_expression="2D6",
            roll_count=1,
            success_threshold=None,
            placement_anchor="destroyed_position",
            placement_preference="as_close_as_possible",
            engagement_range_restriction=True,
            restore_wounds_mode=ReturnRestoreWoundsMode.D6_CAPPED,
            wounds_remaining=None,
            resolved=False,
        )
        key = pending.consumed_key()
        if key not in consumed:
            consumed.add(key)
            captures.append((event_id, pending))
    return candidates_for_captures(context, tuple(captures))
