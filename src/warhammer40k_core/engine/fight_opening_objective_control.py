"""Canonical objective control for rules that hold their Fight-opening territory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battle_shock import BattleShockResult
from warhammer40k_core.engine.event_log import EventRecord, validate_json_value
from warhammer40k_core.engine.objective_control import (
    ObjectiveControlContext,
    ObjectiveControlRecord,
    ObjectiveControlTiming,
    objective_control_record_id,
    resolve_objective_control,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_window
from warhammer40k_core.engine.sticky_objective_control import apply_sticky_objective_control

if TYPE_CHECKING:
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        HistoricalBattleShockAuthorityContext,
    )
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.generic_effect_history import HistoricalEffectSources
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


def fight_opening_control(
    records: tuple[ObjectiveControlRecord, ...], *, battle_round: int, active_player_id: str
) -> ObjectiveControlRecord | None:
    matches = tuple(
        record
        for record in records
        if record.timing is ObjectiveControlTiming.PHASE_START
        and record.phase == BattlePhase.FIGHT.value
        and record.battle_round == battle_round
        and record.active_player_id == active_player_id
    )
    if len(matches) > 1:
        raise GameLifecycleError("Fight-opening Objective Control is duplicated.")
    return matches[0] if matches else None


def record_fight_opening_control(
    *,
    state: GameState,
    decisions: DecisionController,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> None:
    record = apply_sticky_objective_control(
        record=resolve_objective_control(
            ObjectiveControlContext.from_game_state(
                state,
                timing=ObjectiveControlTiming.PHASE_START,
                phase=BattlePhase.FIGHT,
                ruleset_descriptor=state.runtime_ruleset_descriptor(),
                runtime_modifier_registry=runtime_modifier_registry,
            )
        ),
        states=tuple(state.sticky_objective_control_states),
    )
    events = decisions.event_log.records
    if fight_opening_control_event_index(record, events) != len(events) - 1:
        raise GameLifecycleError("Objective Control was captured after the Fight opening.")
    state.record_objective_control_record(
        record, runtime_modifier_registry=runtime_modifier_registry
    )


def fight_opening_control_event_index(
    record: ObjectiveControlRecord, events: tuple[EventRecord, ...]
) -> int:
    window = phase_start_window(
        game_id=record.game_id,
        battle_round=record.battle_round,
        active_player_id=record.active_player_id,
        phase=BattlePhase.FIGHT,
    )
    openings = tuple(
        (index, event)
        for index, event in enumerate(events)
        if event.event_type == "timing_window_opened"
        and isinstance(event.payload, dict)
        and isinstance(value := event.payload.get("timing_window"), dict)
        and value.get("window_id") == window.window_id
    )
    expected_id = objective_control_record_id(
        battle_round=record.battle_round,
        active_player_id=record.active_player_id,
        phase=BattlePhase.FIGHT.value,
        timing=ObjectiveControlTiming.PHASE_START,
    )
    if (
        record.phase != BattlePhase.FIGHT.value
        or record.record_id != expected_id
        or len(openings) != 1
        or openings[0][1].payload != {"timing_window": window.to_payload(), "resolution_order": []}
    ):
        raise GameLifecycleError("Objective Control lacks its unique Fight opening.")
    return openings[0][0]


def opening_control_for_test(
    records: tuple[ObjectiveControlRecord, ...],
    *,
    phase: BattlePhase,
    battle_round: int,
    active_player_id: str,
    request_id: str,
) -> ObjectiveControlRecord | None:
    if phase is not BattlePhase.FIGHT:
        return None
    record = fight_opening_control(
        records, battle_round=battle_round, active_player_id=active_player_id
    )
    if record is None:
        from warhammer40k_core.engine.catalog_fight_start_battle_shock_support import CONSUMER_ID

        if f":phase:fight:start:{CONSUMER_ID}:" in request_id:
            raise GameLifecycleError("Fight-start Battle-shock lacks opening Objective Control.")
    return record


def fight_battle_shock_test_history(
    *,
    state: GameState,
    decisions: DecisionController,
    result: BattleShockResult,
    phase: BattlePhase,
    active_player_id: str,
    phase_start_battle_shocked_unit_ids: tuple[str, ...],
    historical_effect_sources: HistoricalEffectSources | None = None,
) -> HistoricalBattleShockAuthorityContext | None:
    if (
        opening_control_for_test(
            tuple(state.objective_control_records),
            phase=phase,
            battle_round=result.request.battle_round,
            active_player_id=active_player_id,
            request_id=result.request.request_id,
        )
        is None
    ):
        return None

    from warhammer40k_core.engine.battle_shock_historical_authority import (
        historical_battle_shock_authority_context,
    )

    events = decisions.event_log.records
    encoded = validate_json_value(result.to_payload())
    indexes = tuple(
        index
        for index, event in enumerate(events)
        if event.event_type == "battle_shock_test_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("battle_shock_result") == encoded
    )
    if len(indexes) != 1:
        raise GameLifecycleError("Fight Battle-shock outcome lacks its unique test result.")
    return historical_battle_shock_authority_context(
        state=state,
        event_records=events,
        decision_records=decisions.records,
        boundary_event_index=indexes[0],
        request=result.request,
        active_player_id=active_player_id,
        phase=phase,
        phase_start_battle_shocked_unit_ids=phase_start_battle_shocked_unit_ids,
        historical_effect_sources=historical_effect_sources,
    )
