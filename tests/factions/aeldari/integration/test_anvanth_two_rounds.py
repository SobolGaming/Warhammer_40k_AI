"""Native two-round deployment and phase progression for the pinned Anvanth roster."""

from tests.factions.aeldari.anvanth_v995 import anvanth_mirror_config
from tests.factions.aeldari.anvanth_v995_game import play_anvanth_mirror
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import GameLifecycleStage


def test_anvanth_plays_two_rounds_on_official_reconnaissance_layout() -> None:
    session = LocalGameSession()
    session.start(anvanth_mirror_config())
    play_anvanth_mirror(session, through_round=2, max_seconds=900)

    state = session.lifecycle.state
    assert state is not None
    assert state.stage is GameLifecycleStage.BATTLE
    assert state.battle_round == 3
    assert tuple(len(army.units) for army in state.army_definitions) == (18, 18)
    records = session.lifecycle.decision_controller.records
    assert sum(row.request.decision_type == "submit_deployment_placement" for row in records) == 30
    assert sum(row.request.decision_type == "submit_movement_proposal" for row in records) == 4
    assert sum(row.request.decision_type == "select_shooting_unit" for row in records) == 4
    assert (
        sum(row.request.decision_type == "select_faction_rule_turn_end_option" for row in records)
        == 4
    )
    assert {record.battle_round for record in state.objective_control_records} >= {1, 2}
