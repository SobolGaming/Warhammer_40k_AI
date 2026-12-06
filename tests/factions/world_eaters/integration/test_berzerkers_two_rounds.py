"""Native two-round progression for the pinned Berzerkers mirror."""

from tests.factions.world_eaters.berzerkers_battle_smoke import play_berzerkers_battle


def test_berzerkers_plays_two_rounds_on_official_meatgrinder_layout() -> None:
    play_berzerkers_battle(output=None, rounds=2)
