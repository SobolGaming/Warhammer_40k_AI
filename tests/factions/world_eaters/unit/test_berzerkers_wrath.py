"""Native Berzerker's Wrath decisions on the submitted World Eaters roster."""

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.unit.berzerkers_wrath_scenarios import (
    build_shooting_session,
    exercise_berzerkers_wrath_pays_once_replaces_the_roll_and_replays,
    exercise_berzerkers_wrath_requires_cp_and_a_native_surge_grant,
)

from warhammer40k_core.adapters.local_session import LocalGameSession


@pytest.fixture(scope="module")
def shooting_session(development_session: LocalGameSession) -> LocalGameSession:
    # Keep the actual catalog, both detachments, and the original transport cargo.
    # Reduce unrelated unit activations on the staged Shooting battlefield.
    return build_shooting_session(development_session)


def test_berzerkers_wrath_pays_once_replaces_the_roll_and_replays(
    shooting_session: LocalGameSession,
) -> None:
    exercise_berzerkers_wrath_pays_once_replaces_the_roll_and_replays(shooting_session)


@pytest.mark.parametrize("command_points", [0, 1], ids=["no-cp", "no-surge-target"])
def test_berzerkers_wrath_requires_cp_and_a_native_surge_grant(
    shooting_session: LocalGameSession, command_points: int
) -> None:
    exercise_berzerkers_wrath_requires_cp_and_a_native_surge_grant(shooting_session, command_points)
