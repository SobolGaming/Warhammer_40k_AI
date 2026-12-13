"""Wave Serpent v1008 transport clause in an isolated native movement session."""

from dataclasses import replace
from pathlib import Path

import pytest
from tools.generate_ability_support_matrix import (
    _ability_support_catalog_package,  # pyright: ignore[reportPrivateUsage]
)

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_session import movement_session
from tests.support.section09_fixtures import add_unit, choose, events, propose, select, unplace
from tests.support.section17_fixtures import native_mission
from tests.support.section18_fixtures import (
    AVENGERS,
    INFRACTORS,
    LORD,
    WAVE,
    YRIEL,
    transport_scene,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import DedicatedTransportCapacityProfile
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.phases.movement_handler import MovementPhaseHandler
from warhammer40k_core.engine.transport_keyword_eligibility import ModelCapacity
from warhammer40k_core.engine.transport_state_integrity import (
    validate_transport_cargo_state_consistency,
)
from warhammer40k_core.engine.transports import TransportCapacityProfile
from warhammer40k_core.geometry.pose import Pose


def test_wave_serpent_weighted_embark_restore_and_replay(
    selected_army_source_index: Path | None,
) -> None:
    # v1008 TRANSPORT, captured SHA-256
    # 10f3d300f10233e1f7fe2dd11f368bbbd4f91a14f580e5b2b9f5f5385703d39f
    profile = TransportCapacityProfile(
        transport_datasheet_id=WAVE,
        max_model_count=12,
        required_keywords=("AELDARI", "INFANTRY"),
        excluded_keywords=("JUMP PACK",),
        model_capacity=ModelCapacity(
            "WRAITH CONSTRUCT", 2, "YNNARI", ("ASURYANI", "YVRAINE", "THE VISARCH")
        ),
        source_id="faction-app:aeldari:datasheet:wave-serpent",
    )
    muster = DedicatedTransportCapacityProfile.from_payload(profile.to_payload())
    blades = "000000598"
    definitions = Section02Definitions(
        _ability_support_catalog_package(
            datasheet_ids=(WAVE, YRIEL, LORD, INFRACTORS, AVENGERS, blades),
            source_index_dir=selected_army_source_index,
        ),
        0.0,
    )
    scene = transport_scene(definitions, embarked=False, passenger_poses=(Pose.at(23, 20),))
    guards = definitions.unit(blades, identity="wraithblades")
    extra = definitions.unit(AVENGERS, identity="avengers")
    for unit, x in ((guards, 34), (extra, 40)):
        add_unit(scene.state, unit, tuple(Pose.at(x, 14 + 2 * i) for i in range(5)))
    scene.state.replace_battlefield_state(unplace(scene.state, guards))
    scene.state.replace_transport_cargo_state(
        replace(
            scene.cargo,
            capacity_profile=TransportCapacityProfile.from_payload(muster.to_payload()),
            embarked_unit_instance_ids=(guards.unit_instance_id,),
        )
    )
    mission = native_mission()
    scene.state.mission_setup = mission
    assert scene.state.battlefield_state is not None
    scene.state.replace_battlefield_state(
        replace(scene.state.battlefield_state, terrain_features=mission.terrain_features)
    )
    session = movement_session(definitions, scene.state)
    action = choose(session, select(session, scene.passenger), "normal_move")
    request = propose(session, action, scene.passenger, (Pose.at(23.1, 20),)).decision_request
    assert request is not None
    assert request.decision_type == "select_embark_transport"
    # Section 18 constructs units directly. Restore the native state and pending
    # decision log without asserting that this movement fixture is a mustered roster.
    config = session.lifecycle.config
    assert config is not None
    restored = LocalGameSession(
        GameLifecycle(
            state=GameState.from_payload(scene.state.to_payload()),
            _config=config,
            _movement_phase_handler=MovementPhaseHandler(
                ruleset_descriptor=config.ruleset_descriptor, army_catalog=config.army_catalog
            ),
            decision_controller=DecisionController.from_payload(
                session.lifecycle.decision_controller.to_payload()
            ),
        )
    )
    for branch in (session, restored):
        branch.submit_option(
            request_id=request.request_id,
            result_id="embark",
            option_id=scene.transport.unit_instance_id,
        )
    assert (
        restored.lifecycle.decision_controller.to_payload()
        == session.lifecycle.decision_controller.to_payload()
    )
    assert events(restored, "unit_embarked")
    state = restored.lifecycle.state
    assert state is not None
    cargo = state.transport_cargo_state_for_transport(scene.transport.unit_instance_id)
    assert cargo is not None
    assert cargo == scene.cargo
    assert state.battlefield_state == scene.state.battlefield_state
    assert cargo.capacity_profile == profile
    assert set(cargo.embarked_unit_instance_ids) == {
        guards.unit_instance_id,
        scene.passenger.unit_instance_id,
    }
    # Eleven physical models would fit by headcount, but occupy sixteen slots.
    state.replace_battlefield_state(unplace(state, extra))
    state.replace_transport_cargo_state(
        replace(
            cargo,
            embarked_unit_instance_ids=(*cargo.embarked_unit_instance_ids, extra.unit_instance_id),
        )
    )
    with pytest.raises(GameLifecycleError, match="capacity is exceeded"):
        validate_transport_cargo_state_consistency(state=state)
