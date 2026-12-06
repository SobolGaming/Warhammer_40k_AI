"""Native Fight proof for the September Berzerker Warband detachment rule."""

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.unit.relentless_rage_scenarios import (
    exercise_native_relentless_rage_uses_the_selected_detachment_rule,
    exercise_relentless_rage_resolves_native_fight_on_the_opponents_turn,
)

from warhammer40k_core.adapters.local_session import LocalGameSession


def test_relentless_rage_resolves_native_fight_on_the_opponents_turn(
    development_session: LocalGameSession,
) -> None:
    exercise_relentless_rage_resolves_native_fight_on_the_opponents_turn(development_session)


@pytest.mark.parametrize(
    "september_rule",
    [
        pytest.param(False, id="predecessor-with-marker"),
        pytest.param(True, id="september-without-marker"),
    ],
)
def test_native_relentless_rage_uses_the_selected_detachment_rule(
    development_session: LocalGameSession,
    september_rule: bool,
) -> None:
    exercise_native_relentless_rage_uses_the_selected_detachment_rule(
        development_session, september_rule
    )
