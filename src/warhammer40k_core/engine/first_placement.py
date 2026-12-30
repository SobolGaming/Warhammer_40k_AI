"""Construct an immutable first-placement replacement after ordinary setup checks."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.deployment import (
        DeploymentPlacementProposal,
        DeploymentPlacementRequest,
    )
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameConfig, GameState
    from warhammer40k_core.engine.mission_setup import MissionSetup
    from warhammer40k_core.engine.phase import SetupStep
    from warhammer40k_core.engine.rules_units import RulesUnitView
    from warhammer40k_core.engine.unit_factory import UnitInstance
    from warhammer40k_core.geometry.volume import Model
from dataclasses import replace
from pathlib import Path

import msgspec

from warhammer40k_core.engine.battlefield_state import (
    BattlefieldScenario,
    UnitPlacement,
    geometry_model_at_pose,
)
from warhammer40k_core.engine.fitted_geometry import digest
from warhammer40k_core.engine.large_model_setup import battlefield_region
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.unit_split_records import UnitSplitRecord
from warhammer40k_core.engine.unit_splitting import partition
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.physical_model import models_overlap_physically
from warhammer40k_core.geometry.setup_fit import model_wholly_within_regions


class Permission(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    mission: tuple[str, str, str]
    sheet: str
    source: str
    distance: int
    forms: tuple[str, ...]


raw = Path(__file__).with_name("placement.json").read_bytes()
if (
    hashlib.sha256(raw).hexdigest()
    != "4411f9bb3daaa380de6f6d360bf40c2a6248e8ed7c59eb7fb787034ea2c33830"
):
    raise GameLifecycleError("First placement evidence drift.")
rule = msgspec.json.decode(raw, type=Permission)


def transition(
    state: BattlefieldScenario, place: UnitPlacement, request_id: str
) -> BattlefieldScenario:
    field = state.battlefield_state
    owners = [
        a for a in state.armies if a.army_id == place.army_id and a.player_id == place.player_id
    ]
    if len(owners) != 1:
        raise GameLifecycleError("Deployment owner drift.")
    army = owners[0]
    units = [
        u
        for u in army.units
        if u.unit_instance_id == place.unit_instance_id and u.split_origin is None
    ]
    if len(units) != 1 or any(
        place.unit_instance_id in a.component_unit_instance_ids for a in army.attached_units
    ):
        raise GameLifecycleError("First placement requires an independent unsplit unit.")
    unit = units[0]
    if not permits(unit):
        raise GameLifecycleError("No bound first placement rule.")
    ids = tuple(sorted(unit.own_model_ids()))
    placements = {p.model_instance_id: p for p in place.model_placements}
    if (
        len(placements) != len(place.model_placements)
        or set(ids) != set(placements)
        or any(p.split_origin is not None for p in place.model_placements)
        or set(ids).intersection((*field.placed_model_ids(), *field.removed_model_ids))
    ):
        raise GameLifecycleError("Incomplete or repeated first placement.")
    models = tuple(
        geometry_model_at_pose(model=m, pose=placements[m.model_instance_id].pose)
        for m in unit.own_models
    )
    region = battlefield_region(field.battlefield_width_inches, field.battlefield_depth_inches)
    existing = state.placed_geometry_models()
    for i, m in enumerate(models):
        if not model_wholly_within_regions(m, (region,)) or any(
            models_overlap_physically(m, p) for p in (*existing, *models[:i])
        ):
            raise GameLifecycleError("Illegal first placement footprint.")
    if missing_neighbors(models):
        raise GameLifecycleError("First placement requires a distinct neighbor.")
    record = UnitSplitRecord(
        request_id, rule.source, unit.unit_instance_id, (unit,), None, (ids[0],), None, len(ids)
    )
    updated = partition(army, record)
    for i, key in enumerate(ids):
        (origin,) = record.component_origins(i)
        p = replace(placements[key], unit_instance_id=origin.unit_instance_id, split_origin=origin)
        field = field.with_added_unit_placement(
            UnitPlacement(p.army_id, p.player_id, p.unit_instance_id, (p,))
        )
    return replace(
        state,
        armies=tuple(updated if a is army else a for a in state.armies),
        battlefield_state=field,
    )


def permits(unit: UnitInstance) -> bool:
    if unit.datasheet_id != rule.sheet or unit.split_origin is not None:
        return False
    raw_unit: dict[str, object] = dict(unit.to_payload())
    del raw_unit["unit_instance_id"]
    raw_unit["own_models"] = [
        {k: v for k, v in m.items() if k != "model_instance_id"}
        for m in unit.to_payload()["own_models"]
    ]
    return digest(raw_unit) in rule.forms


def applicable(view: RulesUnitView, mission: MissionSetup | None, step: SetupStep | None) -> bool:
    from warhammer40k_core.engine.phase import SetupStep

    return (
        mission is not None
        and step is SetupStep.DEPLOY_ARMIES
        and (mission.mission_pack_id, mission.source_version, mission.source_id) == rule.mission
        and len(view.components) == 1
        and view.attached_unit is None
        and permits(view.components[0].unit)
    )


def missing_neighbors(models: tuple[Model, ...]) -> tuple[str, ...]:
    return tuple(
        m.model_id
        for m in models
        if not any(
            DistanceMeasurementContext.from_models(other, m).target_wholly_within_distance(
                rule.distance
            )
            for other in models
            if other.model_id != m.model_id
        )
    )


def commit(
    state: GameState, proposal: DeploymentPlacementProposal, request: DeploymentPlacementRequest
) -> None:
    from warhammer40k_core.engine.unit_strength_inventory import starting_strength_records_for_army

    if state.battlefield_state is None:
        raise GameLifecycleError("Missing deployment battlefield.")
    before = BattlefieldScenario(tuple(state.army_definitions), state.battlefield_state)
    (placement,) = proposal.grouped_unit_placements()
    after = transition(before, placement, request.request_id)
    candidate = replace(
        state,
        army_definitions=list(after.armies),
        battlefield_state=after.battlefield_state,
        starting_strength_records=[
            r for army in after.armies for r in starting_strength_records_for_army(army)
        ],
    )
    probe = replace(candidate, battlefield_state=state.battlefield_state)
    probe.replace_battlefield_state(after.battlefield_state)
    state.army_definitions, state.starting_strength_records, state.battlefield_state = (
        candidate.army_definitions,
        candidate.starting_strength_records,
        candidate.battlefield_state,
    )


def replay_placements(
    state: GameState,
    config: GameConfig,
    armies: tuple[ArmyDefinition, ...],
    records: tuple[DecisionRecord, ...],
    events: tuple[EventRecord, ...],
) -> tuple[ArmyDefinition, ...]:
    """Rebuild only through the last recorded independent placement."""
    from warhammer40k_core.engine.deployment import (
        DeploymentPlacementRequest,
        is_deployment_placement_request,
    )
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import LifecycleStatusKind, SetupStep

    targets = {u.unit_instance_id for a in armies for u in a.units if permits(u)}
    if not targets:
        return armies
    relevant = {
        i: source
        for i, r in enumerate(records)
        if is_deployment_placement_request(r.request)
        and (
            source := DeploymentPlacementRequest.from_decision_request_payload(
                r.request.payload
            ).unit_instance_id
        )
        in targets
    }
    if state.battlefield_state is not None:
        accounted = set(state.battlefield_state.placed_model_ids())
        accounted.update(state.battlefield_state.removed_model_ids)
        for a in armies:
            for u in a.units:
                if (
                    u.unit_instance_id in targets
                    and u.unit_instance_id not in relevant.values()
                    and accounted.intersection(u.own_model_ids())
                ):
                    raise GameLifecycleError("Independent placement lacks a deployment record.")
    if not relevant:
        return armies
    end = max(i for i, r in enumerate(records) if is_deployment_placement_request(r.request))
    lifecycle = GameLifecycle()
    lifecycle.start(config)
    for i, r in enumerate(records[: end + 1]):
        req = lifecycle.advance_until_decision_or_terminal().decision_request
        if req is None or req.history_token() != r.request.history_token():
            raise GameLifecycleError("First placement issued request drift.")
        if lifecycle.state is None:
            raise GameLifecycleError("Independent placement lost its active state.")
        if i in relevant and lifecycle.state.current_setup_step is not SetupStep.DEPLOY_ARMIES:
            raise GameLifecycleError("Independent deployment outside its original window.")
        status = lifecycle.submit_decision(r.result)
        if status.status_kind is LifecycleStatusKind.INVALID:
            raise GameLifecycleError("Illegal first placement prefix.")
    controller = lifecycle.decision_controller
    replayed = controller.event_log.records
    if controller.records != records[: end + 1] or tuple(
        e.history_token() for e in replayed
    ) != tuple(e.history_token() for e in events[: len(replayed)]):
        raise GameLifecycleError("First placement history differs from the legal setup prefix.")
    # Keep membership fixed at its original setup boundary.
    initial = lifecycle.state
    if initial is None:
        raise GameLifecycleError("Missing independent deployment state.")
    owned = tuple(
        mid
        for army in initial.army_definitions
        for split in army.unit_splits
        if split.independent_count is not None
        for unit in split.source_units
        for mid in unit.own_model_ids()
    )
    if state.battlefield_state is None or initial.battlefield_state is None:
        raise GameLifecycleError("Independent deployment lacks battlefield.")
    initial_armies = tuple(initial.army_definitions)

    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )

    if not replayed or len(replayed) > len(events):
        raise GameLifecycleError("Missing first placement history.")
    # Query the snapshot at the end of the issued placement prefix. The shared
    # authority validates subsequent physical changes against the current state.
    if len(replayed) < len(events):
        rows = physical_model_authority_before_event(
            state=state, event_records=events, decision_records=records, event_index=len(replayed)
        )
        positions = {r.model_instance_id: r.pose for r in rows if r.presence == "battlefield"}
    else:
        positions = {mid: state.battlefield_state.model_placement_by_id(mid).pose for mid in owned}
    for mid in owned:
        if (
            mid not in positions
            or positions[mid] != initial.battlefield_state.model_placement_by_id(mid).pose
        ):
            raise GameLifecycleError("Independent unit placement differs from replay.")
    # Use initial split membership only. No later damage or movement is replaced.
    updated = armies
    for army in initial_armies:
        for split in army.unit_splits:
            if split.independent_count is None:
                continue
            updated = tuple(
                partition(a, split) if a.army_id == army.army_id else a for a in updated
            )
    return updated
