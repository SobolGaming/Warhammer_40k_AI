"""Keep current cargo and an unarrived carrier's route membership consistent."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldRemovalKind,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.phase_start_sequencing import phase_start_window
from warhammer40k_core.engine.reserves import ReserveState
from warhammer40k_core.engine.transports import TransportCargoState

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView


def reserve_state_with_updated_cargo(
    *, state: GameState, before: TransportCargoState, after: TransportCargoState
) -> ReserveState | None:
    """Validate the old route before preparing its replacement, without mutation."""
    if before.transport_unit_instance_id != after.transport_unit_instance_id:
        raise GameLifecycleError("Cargo membership update changed carrier identity.")
    reserve = state.reserve_state_for_unit(before.transport_unit_instance_id)
    if reserve is None or not reserve.is_unarrived:
        return None
    if reserve.embarked_unit_instance_ids != before.embarked_unit_instance_ids:
        raise GameLifecycleError("Cargo membership update found reserve cargo drift.")
    return replace(reserve, embarked_unit_instance_ids=after.embarked_unit_instance_ids)


def rules_unit_retains_phase_start_cargo(
    *, cargo: TransportCargoState, rules_unit: RulesUnitView
) -> bool:
    """A returned component inherits its receiving unit's embarked phase history."""
    components = rules_unit.component_unit_instance_ids
    return any(cargo.unit_started_phase_embarked(i) for i in components) and not any(
        cargo.unit_disembarked_this_phase(i) for i in components
    )


def transport_cargo_for_phase(
    *,
    state: GameState,
    cargo: TransportCargoState,
    phase: BattlePhase,
    active_player_id: str | None,
    battle_round: int,
) -> TransportCargoState:
    """Use the native phase-start occurrence for the carrier's passenger history."""
    if active_player_id is None:
        raise GameLifecycleError("Phase-start cargo requires an active turn.")
    window_id = phase_start_window(
        game_id=state.game_id,
        battle_round=battle_round,
        active_player_id=active_player_id,
        phase=phase,
    ).window_id
    if cargo.phase_battle_round == battle_round and cargo.phase_start_window_id == window_id:
        return cargo

    # A phase can have started before a legacy checkpoint recorded its cargo key.
    # Authenticate any intervening Embark and Disembark from that same occurrence.
    entered_model_ids = {
        model_id
        for departure in state.primary_battlefield_departure_states
        if departure.owner_player_id == cargo.player_id
        and departure.removal_kind is BattlefieldRemovalKind.EMBARK
        and departure.battle_round == battle_round
        and departure.active_player_id == active_player_id
        and departure.phase == phase.value
        for model_id in departure.removed_model_instance_ids
    }
    exited_rules_unit_ids = {
        row.unit_instance_id
        for row in state.disembarked_unit_states
        if row.transport_unit_instance_id == cargo.transport_unit_instance_id
        and row.battle_round == battle_round
        and row.turn_player_id == active_player_id
    }
    exited_model_ids = {
        model_id
        for record in state.phase_movement_history
        if record.battle_round == battle_round
        and record.turn_player_id == active_player_id
        and record.phase is phase
        and record.setup_kind is BattlefieldPlacementKind.DISEMBARK
        and record.unit_instance_id in exited_rules_unit_ids
        for model_id in record.model_instance_ids
    }
    army = state.army_definition_for_player(cargo.player_id)
    if army is None:
        raise GameLifecycleError("Phase-start cargo requires its Transport owner's army.")
    return replace(
        cargo,
        phase_battle_round=battle_round,
        phase_start_window_id=window_id,
        started_phase_embarked_unit_instance_ids=tuple(
            unit_id
            for unit_id in cargo.embarked_unit_instance_ids
            if entered_model_ids.isdisjoint(army.unit_by_id(unit_id).own_model_ids())
        ),
        disembarked_this_phase_unit_instance_ids=tuple(
            sorted(
                unit.unit_instance_id
                for unit in army.units
                if not exited_model_ids.isdisjoint(unit.own_model_ids())
            )
        ),
    )


def snapshot_movement_phase_cargo(state: GameState) -> None:
    if state.current_battle_phase is not BattlePhase.MOVEMENT:
        raise GameLifecycleError("Movement-phase cargo snapshot requires the Movement phase.")
    for cargo in tuple(state.transport_cargo_states):
        snapshot = transport_cargo_for_phase(
            state=state,
            cargo=cargo,
            phase=BattlePhase.MOVEMENT,
            active_player_id=state.active_player_id,
            battle_round=state.battle_round,
        )
        if snapshot is not cargo:
            state.replace_transport_cargo_state(snapshot)
