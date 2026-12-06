"""Native two-round progression for the pinned Monster Mash and Cavalcade rosters."""

from tests.support.daemons_v995_native_smoke import play_daemons_two_rounds, start_daemons_matchup
from warhammer40k_core.engine.phase import GameLifecycleStage


def test_monster_mash_and_cavalcade_play_two_rounds() -> None:
    session = start_daemons_matchup()
    play_daemons_two_rounds(session)

    state = session.lifecycle.state
    assert state is not None
    assert state.stage is GameLifecycleStage.BATTLE
    assert state.battle_round == 3
