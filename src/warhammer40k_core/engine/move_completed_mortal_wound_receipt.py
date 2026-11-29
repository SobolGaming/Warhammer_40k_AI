"""Match a resumed move-completed mortal wound to its issued pending receipt."""

from warhammer40k_core.engine.mortal_wound_destruction_routing import EVIDENCE_KEY
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
)

UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT = "unit_move_completed_mortal_wounds_pending"


def matches_pending_move_mortal_wounds(
    context: MortalWoundApplicationCompletionContext,
) -> bool:
    progress = context.progress
    source = progress.source_context
    if not isinstance(source, dict) or (
        source.get("source_rule_id") != progress.source_rule_id
        or source.get("target_unit_instance_id") != progress.target_unit_instance_id
        or source.get("target_player_id") != progress.defender_player_id
        or source.get("mortal_wounds") != progress.mortal_wounds
    ):
        return False
    expected = {key: value for key, value in source.items() if key != EVIDENCE_KEY}
    pending = [
        {key: value for key, value in payload.items() if key != "request_id"}
        for event in context.decisions.event_log.records
        if (
            event.event_type == UNIT_MOVE_COMPLETED_MORTAL_WOUNDS_PENDING_EVENT
            and isinstance(payload := event.payload, dict)
            and payload.get("effect_key") == source.get("effect_key")
        )
    ]
    return pending == [expected]
