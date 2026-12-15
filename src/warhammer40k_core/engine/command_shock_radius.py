"""Command tests with a radius and an attributed previous-turn trigger."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.charge_targets import closest_unit_distance_inches
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_identity_maps_from_armies,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.event_log import EventRecord, JsonValue
    from warhammer40k_core.engine.game_state import GameState

RADIUS = "command_shock_radius_inches"
SOURCES = "previous_turn_charge_and_fight_kill"
REPLACES = "replaces_command_shock_tests"
PENALTY = "battle_shock_delta_below_half"


def radius_targets(state: GameState, source_id: str, radius: JsonValue) -> tuple[str, ...]:
    if type(radius) is not int or radius < 1:
        raise GameLifecycleError("Command Battle-shock radius must be a positive integer.")
    units = {u.unit_instance_id: u for u in placed_alive_rules_unit_views(state=state)}
    if source_id not in units:
        raise GameLifecycleError("Command Battle-shock source is not on the battlefield.")
    scenario = battlefield_scenario_for_state(state=state)
    return tuple(
        sorted(
            uid
            for uid, u in units.items()
            if u.owner_player_id != units[source_id].owner_player_id
            and closest_unit_distance_inches(
                scenario=scenario, source_unit_instance_id=source_id, target_unit_instance_id=uid
            )
            <= radius
        )
    )


def previous_turn_sources(
    state: GameState,
    player_id: str,
    events: tuple[EventRecord, ...],
    records: tuple[DecisionRecord, ...],
) -> tuple[str, ...]:
    active = state.active_player_id
    if active is None or active not in state.turn_order:
        return ()
    index = state.turn_order.index(active)
    previous_round = state.battle_round - int(index == 0)
    if previous_round < 1 or state.turn_order[index - 1] != player_id:
        return ()
    destroyers = {
        attribution.source_rules_unit_instance_id
        for row in state.primary_unit_destruction_states
        if row.battle_round == previous_round
        and row.active_player_id == player_id
        and row.phase == BattlePhase.FIGHT.value
        and row.destroying_player_id == player_id
        and row.destroyed_player_id == active
        and (attribution := row.destruction_attribution) is not None
        and attribution.source_rules_unit_instance_id is not None
    }
    if not destroyers:
        return ()
    from warhammer40k_core.engine.mutation_decision_authority import (
        validate_mutation_decision_closure,
    )

    charged: set[str] = set()
    for event_index, event in enumerate(events):
        if not (
            event.event_type == "charge_move_completed"
            and isinstance(payload := event.payload, dict)
            and payload.get("game_id") == state.game_id
            and payload.get("battle_round") == previous_round
            and payload.get("active_player_id") == player_id
            and payload.get("phase") == BattlePhase.CHARGE.value
            and type(uid := payload.get("unit_instance_id")) is str
        ):
            continue
        if (
            type(req := payload.get("request_id")) is not str
            or type(res := payload.get("result_id")) is not str
        ):
            raise GameLifecycleError("Previous Charge lacks a decision identity.")
        decision = validate_mutation_decision_closure(
            event_records=events,
            decision_records=records,
            mutation_index=event_index,
            request_id=req,
            result_id=res,
        )
        if decision.result.actor_id != player_id:
            raise GameLifecycleError("Previous Charge actor drift.")
        charged.add(uid)
    _, components = rules_unit_identity_maps_from_armies(tuple(state.army_definitions))
    eligible = {component for source in charged for component in components.get(source, ())}
    eligible.intersection_update(
        component for source in destroyers for component in components.get(source, ())
    )
    return tuple(
        sorted(
            unit.unit_instance_id
            for unit in placed_alive_rules_unit_views(state=state)
            if unit.owner_player_id == player_id
            and eligible.intersection(unit.component_unit_instance_ids)
        )
    )


def replaced_tests(state: GameState, battle_round: int, player_id: str) -> frozenset[str]:
    """Keep living candidates in the snapshot even when a paid test replaces their step test."""
    return frozenset(
        uid
        for use in state.stratagem_use_records
        if use.battle_round == battle_round
        and use.active_player_id == player_id
        and use.phase is BattlePhase.COMMAND
        and use.effects_resolved
        and isinstance(use.effect_payload, dict)
        and use.effect_payload.get(REPLACES) is True
        for uid in use.affected_unit_instance_ids
        if uid not in use.targeted_unit_instance_ids
    )


def is_radius_window(request: DecisionRequest) -> bool:
    from warhammer40k_core.engine.stratagems_model import STRATAGEM_DECISION_TYPE

    return (
        request.decision_type == STRATAGEM_DECISION_TYPE
        and isinstance(request.payload, dict)
        and isinstance(context := request.payload.get("stratagem_context"), dict)
        and isinstance(payload := context.get("trigger_payload"), dict)
        and (RADIUS in payload or SOURCES in payload)
    )


def validate_radius_window(
    state: GameState,
    request: DecisionRequest,
    events: tuple[EventRecord, ...],
    records: tuple[DecisionRecord, ...],
    radius: int,
) -> None:
    from warhammer40k_core.engine.stratagems_requests import stratagem_window_context_from_request
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    context = stratagem_window_context_from_request(request)
    player_id = context.player_id
    sources = previous_turn_sources(state, player_id, events, records)
    payload = context.trigger_payload
    if (
        state.current_battle_phase is not BattlePhase.COMMAND
        or context.game_id != state.game_id
        or context.phase.value != BattlePhase.COMMAND.value
        or context.timing_window_id
        != (
            f"command:{state.game_id}:{state.battle_round}:{state.active_player_id}:"
            f"{player_id}:engagement-stratagems"
        )
        or context.trigger_kind is not TimingTriggerKind.DURING_PHASE
        or context.active_player_id != state.active_player_id
        or context.battle_round != state.battle_round
        or request.actor_id != player_id
        or not isinstance(payload, dict)
        or payload.get(SOURCES) != list(sources)
        or payload.get(RADIUS) != {uid: list(radius_targets(state, uid, radius)) for uid in sources}
    ):
        raise GameLifecycleError("Command radius trigger snapshot drift.")
