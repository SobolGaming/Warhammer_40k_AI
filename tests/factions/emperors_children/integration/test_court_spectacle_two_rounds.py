"""Native two-round progression for the pinned Court and Spectacle Strike Force."""

from tests.factions.emperors_children.court_spectacle_v995 import (
    new_session,
    phase_progression_evidence,
    play_court_spectacle,
)
from warhammer40k_core.engine.phase import GameLifecycleStage


def test_court_spectacle_plays_two_rounds_on_official_layout() -> None:
    session = new_session()
    play_court_spectacle(session, rounds=2, max_seconds=300)
    phase_progression_evidence(session, rounds=2)

    state = session.lifecycle.state
    assert state is not None
    assert state.stage is GameLifecycleStage.BATTLE
    assert state.battle_round == 3
