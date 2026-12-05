"""Native Blood Offering decisions from deterministic, source-backed battle checkpoints."""

import pytest
from tests.factions.world_eaters.unit.blood_offering_scenarios import (
    _advance_to_death,
    _answer_unrelated_choice,
    _checkpoint,
    build_native_package,
    exercise_blood_offering_does_not_offer_without_both_authorities_and_cp,
    exercise_blood_offering_native_death_accept_decline_restore_and_replay,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner, ReplayRunStatus
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)


@pytest.fixture(scope="module")
def native_package() -> CanonicalCatalogPackage:
    return build_native_package()


@pytest.mark.parametrize("hazard", [False, True])
def test_blood_offering_native_death_accept_decline_restore_and_replay(
    native_package: CanonicalCatalogPackage, hazard: bool
) -> None:
    exercise_blood_offering_native_death_accept_decline_restore_and_replay(native_package, hazard)


@pytest.mark.parametrize(
    ("cp", "in_range", "enabled"), [(0, True, True), (1, False, True), (1, True, False)]
)
def test_blood_offering_does_not_offer_without_both_authorities_and_cp(
    native_package: CanonicalCatalogPackage, cp: int, in_range: bool, enabled: bool
) -> None:
    exercise_blood_offering_does_not_offer_without_both_authorities_and_cp(
        native_package, cp, in_range, enabled
    )


def _submit_lethal_escape(session: LocalGameSession) -> GameState:
    from tests.support.section09_fixtures import propose

    for _ in range(8):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        if request.decision_type == "select_movement_action":
            break
        _answer_unrelated_choice(session, request)
    else:
        raise AssertionError("Voluntary Desperate Escape was not offered.")
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:fallback",
        option_id="fall_back:desperate_escape",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    movement = status.decision_request
    assert movement is not None
    state = session.lifecycle.state
    assert state is not None
    assert state.mission_setup is not None
    marker = state.mission_setup.objective_markers[0]
    unit = next(
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == "own:victim"
    )
    result = propose(session, movement, unit, (Pose.at(marker.x_inches - 6, marker.y_inches),))
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    return state


def test_blood_offering_native_desperate_escape_uses_pre_removal_range(
    native_package: CanonicalCatalogPackage,
) -> None:
    session, marker_id = _checkpoint(
        native_package,
        hazard=False,
        escape=True,
        available_cp=1,
        in_range=True,
        enabled=True,
    )
    state = _submit_lethal_escape(session)
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    assert request.decision_type == "use_stratagem"
    (option,) = [row for row in request.options if row.label.startswith("Blood Offering")]
    (death,) = state.primary_unit_destruction_states
    assert death.destroying_player_id == death.destroyed_player_id == "owner"
    assert death.phase == "movement"
    assert state.objective_control_records[-1].phase == "command"
    result = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:accept",
        option_id=option.option_id,
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    (use,) = [
        row
        for row in state.stratagem_use_records
        if row.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
    ]
    assert use.command_point_cost == 1
    (spend,) = [
        entry
        for entry in state.command_point_ledger_for_player("owner").transactions
        if entry.transaction_id == use.command_point_transaction_id
    ]
    assert spend.amount == -1
    (registration,) = [
        event
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "generic_stratagem_sticky_objective_control_registered"
    ]
    assert isinstance(registration.payload, dict)
    sticky = registration.payload["sticky_objective_control_state"]
    assert isinstance(sticky, dict)
    assert sticky["objective_id"] == marker_id
    # The enemy's higher OC takes it at Movement phase end after the legal use.
    assert not state.sticky_objective_control_states
    movement_end = next(
        row
        for row in state.objective_control_records
        if row.timing is ObjectiveControlTiming.PHASE_END and row.phase == "movement"
    )
    assert movement_end.result_by_objective_id(marker_id).controlled_by_player_id == "opponent"
    checkpoint = session.to_persistence_payload()
    assert (
        LocalGameSession.from_persistence_payload(checkpoint).to_persistence_payload() == checkpoint
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="blood-offering-escape")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def test_fully_destroyed_fall_back_completes_without_persisting_movement_state(
    native_package: CanonicalCatalogPackage,
) -> None:
    session, _ = _checkpoint(
        native_package,
        hazard=False,
        escape=True,
        available_cp=1,
        in_range=True,
        enabled=False,
    )
    state = _submit_lethal_escape(session)
    (death,) = state.primary_unit_destruction_states
    assert death.destroyed_unit_instance_id == "own:victim"
    assert death.phase == "movement"
    (activation,) = (
        event.payload
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "movement_activation_completed"
        and isinstance(event.payload, dict)
        and event.payload.get("unit_instance_id") == death.destroyed_unit_instance_id
    )
    assert isinstance(activation, dict)
    assert activation["movement_phase_action"] == "fall_back"
    assert activation["witness"] is None
    assert activation["destroyed_model_ids"]

    (boundary,) = (
        row
        for row in state.objective_control_records
        if row.timing is ObjectiveControlTiming.PHASE_END
        and row.phase == "movement"
        and row.active_player_id == "owner"
    )
    (authority,) = (
        row
        for row in state.objective_control_record_authorities
        if row.objective_control_record_id == boundary.record_id
    )
    assert authority.boundary_checkpoint.fell_back_unit_state_jsons == ()
    assert not state.stratagem_use_records
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="fully-destroyed-fall-back")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def test_blood_offering_terrain_and_duplicate(native_package: CanonicalCatalogPackage) -> None:
    session, marker_id = _checkpoint(
        native_package,
        hazard=False,
        available_cp=2,
        in_range=True,
        enabled=True,
        terrain=True,
        duplicate=True,
    )
    request = _advance_to_death(session, hazard=False, duplicate=True)
    assert request is not None
    (option,) = [row for row in request.options if row.label.startswith("Blood Offering")]
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == 2
    status = session.submit_option(
        request_id=request.request_id,
        result_id=f"{request.request_id}:secure-terrain",
        option_id=option.option_id,
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert state.sticky_objective_control_states[0].objective_id == marker_id
    assert _advance_to_death(session, hazard=False, fired=True) is None
    assert {
        record.destroyed_unit_instance_id for record in state.primary_unit_destruction_states
    } == {"own:victim", "own:second-victim"}
    (use,) = [
        row
        for row in state.stratagem_use_records
        if row.stratagem_id == source.BLOOD_OFFERING_STRATAGEM_ID
    ]
    assert use.command_point_cost == 1
