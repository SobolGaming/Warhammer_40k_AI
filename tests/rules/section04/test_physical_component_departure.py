import pytest

from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
from tests.phase15c_fight_order_helpers import fight_lifecycle
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("losses", [1, 4, 5])
def test_only_the_last_casualty_empties_the_physical_component(losses: int) -> None:
    life, units = fight_lifecycle(
        alpha_unit_ids=("squad",),
        enemy_unit_ids=("enemy",),
        origins={"squad": Pose.at(10, 10), "enemy": Pose.at(20, 10)},
        game_id="component-departure",
        record_deployment=True,
    )
    assert life.state is not None
    unit = units["squad"]
    destroy_models_with_recorded_mortal_wounds(
        state=life.state,
        decisions=life.decision_controller,
        unit_instance_id=unit.unit_instance_id,
        model_instance_ids=unit.own_model_ids()[:losses],
        application_id="squad-losses",
        destroying_player_id="player-b",
    )
    events = [
        e for e in life.decision_controller.event_log.records if e.event_type == "model_destroyed"
    ]
    departures = life.state.primary_battlefield_departure_states
    assert len(events) == len(departures) == losses
    for index, event in enumerate(events, start=1):
        assert isinstance(event.payload, dict)
        (edge,) = [
            d
            for d in departures
            if d.removed_model_instance_ids == (event.payload["model_instance_id"],)
        ]
        assert edge.departed_component_unit_instance_ids == (
            (unit.unit_instance_id,) if index == 5 else ()
        )
