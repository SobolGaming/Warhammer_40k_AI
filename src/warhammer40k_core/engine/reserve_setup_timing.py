"""Resolve a printed setup clock separately from the actual game clock.

Only the Reinforcements consumer supplies an owner and an active Movement phase.
No submitted placement or persisted grant is used to decide timing.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from importlib import import_module
from typing import TYPE_CHECKING, Protocol, cast

from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.phase import GameLifecycleStage
from warhammer40k_core.engine.unit_factory import UnitInstance

if TYPE_CHECKING:
    from warhammer40k_core.engine.lifecycle import GameLifecycle

from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.reserves import ReserveKind, ReserveState, StrategicReserveRule
from warhammer40k_core.engine.rules_units import RulesUnitView


@dataclass(frozen=True, slots=True)
class SetupTiming:
    source_id: str
    ability_id: str
    component_id: str
    effective_setup_round: int
    exempts_starting_unit_in_own_reinforcements: bool


class _Provider(Protocol):
    def __call__(
        self,
        *,
        reserve: ReserveState,
        unit: RulesUnitView,
        battle_round: int,
        active_player_id: str | None,
        phase: BattlePhase | None,
    ) -> SetupTiming | None: ...


_PROVIDER_MODULE_NAMES = (
    "warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.bestial_raiders",
)


def setup_timing_for(
    *,
    reserve: ReserveState,
    unit: RulesUnitView,
    battle_round: int,
    reinforcing_player: str | None = None,
) -> SetupTiming | None:
    if reserve.reserve_kind is not ReserveKind.STRATEGIC_RESERVES or not reserve.is_unarrived:
        return None
    if (
        reserve.player_id != unit.owner_player_id
        or reserve.unit_instance_id != unit.unit_instance_id
    ):
        raise GameLifecycleError("Mismatched reserve timing owner or unit.")
    grants: list[SetupTiming] = []
    for module in _PROVIDER_MODULE_NAMES:
        handler = cast(_Provider, import_module(module).setup_timing)
        benefit = handler(
            reserve=reserve,
            unit=unit,
            battle_round=battle_round,
            active_player_id=reinforcing_player,
            phase=BattlePhase.MOVEMENT if reinforcing_player is not None else None,
        )
        if benefit is None:
            continue
        if (
            type(benefit) is not SetupTiming
            or type(benefit.effective_setup_round) is not int
            or benefit.effective_setup_round != battle_round + 1
            or benefit.component_id not in unit.component_unit_instance_ids
            or (
                benefit.exempts_starting_unit_in_own_reinforcements
                and reinforcing_player != reserve.player_id
            )
            or not any(
                c.unit.unit_instance_id == benefit.component_id
                and any(
                    a.ability_id == benefit.ability_id and a.source_id == benefit.source_id
                    for a in c.unit.datasheet_abilities
                )
                for c in unit.living_components
            )
        ):
            raise GameLifecycleError("Invalid reserve timing grant.")
        grants.append(benefit)
    if len(grants) > 1:
        raise GameLifecycleError("Competing reserve timing grants.")
    return grants[0] if grants else None


def reinforcement_rule(
    base: StrategicReserveRule | None,
    *,
    decisions: DecisionController,
    phase: BattlePhase | None,
    reserve: ReserveState,
    unit: RulesUnitView,
    battle_round: int,
    active_player_id: str,
) -> StrategicReserveRule | None:
    if phase is not BattlePhase.MOVEMENT or active_player_id != reserve.player_id:
        return base
    timing = setup_timing_for(
        reserve=reserve, unit=unit, battle_round=battle_round, reinforcing_player=active_player_id
    )
    if timing is None or not timing.exempts_starting_unit_in_own_reinforcements:
        return base
    # Eligible only through the original accepted declaration. A later entry or
    # an unlinked four-field structural event cannot establish this exception.
    receipt = next(
        (
            e.payload
            for e in decisions.event_log.records
            if e.event_type == "reserve_unit_declared"
            and isinstance(e.payload, dict)
            and e.payload.get("unit_instance_id") == reserve.unit_instance_id
        ),
        None,
    )
    if not isinstance(receipt, dict) or receipt.get("reserve_state") != reserve.to_payload():
        return base
    if not any(
        row.record_id == receipt.get("source_decision_record_id")
        and row.request.request_id == receipt.get("source_decision_request_id")
        and row.result.result_id == receipt.get("source_decision_result_id")
        and row.result.actor_id == active_player_id
        and row.result.selected_option_id
        == "declare_strategic_reserves:" + reserve.unit_instance_id
        for row in decisions.records
    ):
        return base
    return replace(base or StrategicReserveRule(), ignores_mission_arrival_round_blocks=True)


def setup_round(*, reserve: ReserveState, unit: RulesUnitView, battle_round: int) -> int:
    timing = setup_timing_for(reserve=reserve, unit=unit, battle_round=battle_round)
    return battle_round if timing is None else timing.effective_setup_round


def _is_carrier(unit: UnitInstance) -> bool:
    return any(
        import_module(module).timing_carrier(unit) is True for module in _PROVIDER_MODULE_NAMES
    )


def validate_timed_setup(lifecycle: GameLifecycle) -> None:
    """Recover the accepted setup offer without using the later battlefield or saved flags."""
    from warhammer40k_core.engine.ingress_placement_restrictions import (
        IngressPlacementRestrictions,
        strategic_reserves_exclude_enemy_deployment_zone,
    )
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import LifecycleStatusKind

    state = lifecycle.state
    if state is None:
        return
    from warhammer40k_core.engine.reserve_declarations import (
        SELECT_RESERVE_DECLARATION_DECISION_TYPE,
    )

    pending = (
        lifecycle.pending_decision_request() if state.stage is GameLifecycleStage.SETUP else None
    )
    reserve_prompt = (
        pending is not None and pending.decision_type == SELECT_RESERVE_DECLARATION_DECISION_TYPE
    )
    if not state.reserve_states and not reserve_prompt:
        return
    components = {
        unit.unit_instance_id
        for army in state.army_definitions
        for unit in army.units
        if _is_carrier(unit)
    }
    if not components:
        return
    units = components | {
        record.attached_unit_instance_id
        for record in state.starting_attached_unit_records
        if components.intersection(record.component_unit_instance_ids)
    }
    if not reserve_prompt and not any(s.unit_instance_id in units for s in state.reserve_states):
        return
    records = lifecycle.decision_controller.records
    events = lifecycle.decision_controller.event_log.records
    cuts: dict[str, int] = {}
    for index, event in enumerate(events):
        payload = event.payload
        if not isinstance(payload, dict):
            continue
        unit = payload.get("unit_instance_id")
        if not isinstance(unit, str) or unit not in units:
            continue
        if event.event_type == "reserve_unit_declared":
            record_id = payload.get("source_decision_record_id")
            if isinstance(record_id, str):
                cuts[record_id] = index
        if (
            event.event_type != "reinforcement_unit_arrived"
            or payload.get("placement_kind") != "strategic_reserves"
        ):
            continue
        restrictions = IngressPlacementRestrictions.from_payload(
            payload.get("ingress_placement_restrictions")
        )
        actual = payload.get("battle_round")
        if (
            type(actual) is not int
            or actual < 1
            or restrictions.edge_distance_inches != StrategicReserveRule().edge_distance_inches
            or restrictions.excludes_enemy_deployment_zone
            != strategic_reserves_exclude_enemy_deployment_zone(actual + 1)
        ):
            raise GameLifecycleError("Strategic reserve effective geometry evidence drift.")
    # A declaration can itself open another choice (e.g. a duplicate core ability).
    # Compare that immediate queue too. Never advance through later deployment.
    check_frontier = reserve_prompt or (
        state.stage is GameLifecycleStage.SETUP and bool(records) and records[-1].record_id in cuts
    )
    if not cuts and not check_frontier:
        return
    # Stop at the last relevant receipt or the current owner's uncommitted reserve offer.
    # No restore call, checkpoint injection or cross-request authority cache.
    probe = GameLifecycle(
        parameterized_movement_proposals=lifecycle.parameterized_movement_proposals
    )
    status = probe.start(lifecycle.config)
    for record in records:
        # A successful submission usually returns the next authoritative request.
        # Drive automatic progression only if the dispatcher has not reached it.
        if status.status_kind is LifecycleStatusKind.ADVANCED:
            status = probe.advance_until_decision_or_terminal()
        if (
            status.status_kind is not LifecycleStatusKind.WAITING_FOR_DECISION
            or status.stage is not GameLifecycleStage.SETUP
            or probe.pending_decision_request() != status.decision_request
            or status.decision_request != record.request
        ):
            raise GameLifecycleError("Configured reserve setup offer drift.")
        status = probe.submit_decision(record.result)
        cutoff = cuts.pop(record.record_id, None)
        if cutoff is None:
            continue
        if probe.decision_controller.event_log.records[: cutoff + 1] != events[: cutoff + 1]:
            raise GameLifecycleError("Configured reserve declaration prefix drift.")
        if not cuts and not check_frontier:
            return
    if cuts or not check_frontier:
        raise GameLifecycleError("Missing configured reserve setup record.")
    if status.status_kind is LifecycleStatusKind.ADVANCED:
        status = probe.advance_until_decision_or_terminal()
    if (
        status.status_kind is not LifecycleStatusKind.WAITING_FOR_DECISION
        or status.stage is not GameLifecycleStage.SETUP
        or status.decision_request != pending
        or probe.decision_controller.queue.pending_requests
        != lifecycle.decision_controller.queue.pending_requests
        or probe.decision_controller.records != records
        or probe.decision_controller.event_log.records != events
        or probe.state is None
        or probe.state.current_setup_step is not state.current_setup_step
        or probe.state.setup_step_index != state.setup_step_index
        or probe.state.reserve_states != state.reserve_states
    ):
        raise GameLifecycleError("Configured reserve setup pending offer drift.")
