from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.destruction_provenance import ModelDestructionAttribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagem_timing_candidates import stratagem_timing_candidates
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    DESTROYED_ENEMY_UNIT_CONTEXT_KEY,
    StratagemCatalogIndex,
    StratagemCatalogRecord,
    StratagemEligibilityContext,
)
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import (
    UnitDestroyedContext,
    UnitDestroyedHookBinding,
)
from warhammer40k_core.engine.unit_destruction_sequencing import unit_destruction_timing_context

from ..activation import stratagem_record

STRATAGEM_ID = "000010015006"
DETACHMENT_ID = "coterie-of-the-conceited"
SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:emperors-children:"
    f"{DETACHMENT_ID}:{STRATAGEM_ID}"
)
_SOURCE_UNITS_KEY = "destroying_friendly_unit_ids"
_TRIGGER = TimingTriggerKind.AFTER_UNIT_DESTROYED


def records() -> tuple[StratagemCatalogRecord, ...]:
    return tuple(_record(phase) for phase in (BattlePhase.SHOOTING, BattlePhase.FIGHT))


def binding() -> UnitDestroyedHookBinding:
    return UnitDestroyedHookBinding(
        hook_id=f"{SOURCE_ID}:destroyed-enemy",
        source_id=SOURCE_ID,
        candidate_handler=_candidates,
    )


def _record(phase: BattlePhase) -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=STRATAGEM_ID,
        phase=phase,
        trigger=_TRIGGER,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        own_turn=phase is BattlePhase.SHOOTING,
    )
    payload = record.definition.effect_payload
    if not isinstance(payload, dict) or record.definition.source_id != SOURCE_ID:
        raise GameLifecycleError("Unbound Arrogance source identity drift.")
    return replace(
        record,
        definition=replace(
            record.definition,
            effect_payload={
                **payload,
                "once_per_battle_round": True,
                "required_non_empty_trigger_context_keys": [DESTROYED_ENEMY_UNIT_CONTEXT_KEY],
                TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: _SOURCE_UNITS_KEY,
            },
        ),
    )


def _candidates(context: UnitDestroyedContext) -> tuple[TimingRuleCandidate, ...]:
    state, player_id = context.state, context.destroying_player_id
    army = state.army_definition_for_player(player_id)
    if (
        army is None
        or DETACHMENT_ID not in army.detachment_selection.detachment_ids
        or context.completed_phase not in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
        or (context.completed_phase is BattlePhase.SHOOTING and state.active_player_id != player_id)
        or player_id == context.destroyed_player_id
    ):
        return ()
    attribution = ModelDestructionAttribution.from_model_destroyed_payload(
        context.model_destroyed_payload
    )
    source_id = attribution.source_rules_unit_instance_id
    if source_id is None or attribution.destroying_player_id != player_id:
        return ()
    view = rules_unit_view_by_id(state=state, unit_instance_id=source_id)
    if view.owner_player_id != player_id or not view.alive_models():
        return ()
    timing = unit_destruction_timing_context(context)
    return stratagem_timing_candidates(
        state=state,
        decisions=context.decisions,
        index=StratagemCatalogIndex.from_records((_record(context.completed_phase),)),
        context=StratagemEligibilityContext.from_state(
            state=state,
            player_id=player_id,
            trigger_kind=_TRIGGER,
            timing_window_id=timing.timing_window.window_id,
            trigger_payload={
                _SOURCE_UNITS_KEY: [view.unit_instance_id],
                DESTROYED_ENEMY_UNIT_CONTEXT_KEY: [context.destroyed_unit_instance_id],
                "model_destroyed_event_id": context.model_destroyed_event_id,
            },
        ),
        cost_modifiers=context.stratagem_cost_modifiers,
        requested_event_type="unit_destroyed_stratagem_window_opened",
    )
