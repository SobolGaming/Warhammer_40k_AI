"""Keep pending cargo live and retire only a terminal, physically absent carrier."""

from dataclasses import replace

import pytest

from tests.support.section02_fixtures import Section02Definitions
from tests.support.section09_fixtures import add_unit
from tests.support.section18_fixtures import WAVE, transport_scene
from warhammer40k_core.engine.damage_allocation import destroy_model_by_rule
from warhammer40k_core.engine.destruction_removal import remove_destroyed_model_from_battlefield
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.transport_state_integrity import (
    validate_transport_cargo_state_consistency,
)
from warhammer40k_core.geometry.pose import Pose


def test_only_empty_terminal_carrier_loses_live_cargo_record(
    section18_definitions: Section02Definitions,
) -> None:
    scene = transport_scene(section18_definitions, embarked=False)
    state = scene.state
    carrier = scene.transport.unit_instance_id
    model = scene.transport.own_models[0].model_instance_id
    original = scene.cargo
    spare = section18_definitions.unit(WAVE, identity="other-carrier")
    add_unit(state, spare, (Pose.at(40, 10),))
    other = replace(original, transport_unit_instance_id=spare.unit_instance_id)
    state.record_transport_cargo_state(other)
    validate_transport_cargo_state_consistency(state=state)

    destroy_model_by_rule(state=state, model_instance_id=model, remove_from_battlefield=False)
    assert scene.cargo == original
    assert state.battlefield_state is not None
    assert state.battlefield_state.is_unit_placed(carrier)
    remove_destroyed_model_from_battlefield(state=state, model_instance_id=model)
    assert not state.battlefield_state.is_unit_placed(carrier)
    assert state.transport_cargo_state_for_transport(carrier) is None
    assert state.transport_cargo_state_for_transport(spare.unit_instance_id) == other
    validate_transport_cargo_state_consistency(state=state)

    state.record_transport_cargo_state(original)
    with pytest.raises(GameLifecycleError, match="transport unit must be placed"):
        validate_transport_cargo_state_consistency(state=state)


def test_pending_occupied_carrier_keeps_passengers(
    section18_definitions: Section02Definitions,
) -> None:
    scene = transport_scene(section18_definitions)
    original = scene.cargo
    model = scene.transport.own_models[0].model_instance_id
    destroy_model_by_rule(state=scene.state, model_instance_id=model, remove_from_battlefield=False)

    assert scene.cargo == original
    assert scene.cargo.embarked_unit_instance_ids == (scene.passenger.unit_instance_id,)
    assert scene.state.battlefield_state is not None
    assert scene.state.battlefield_state.is_unit_placed(scene.transport.unit_instance_id)
    validate_transport_cargo_state_consistency(state=scene.state)
