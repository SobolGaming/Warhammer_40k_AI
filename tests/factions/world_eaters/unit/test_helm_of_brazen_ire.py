"""Native allocation regressions for the stock Berzerker Warband Helm."""

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.unit.helm_of_brazen_ire_scenarios import (
    exercise_native_allocated_damage_and_replay,
    exercise_stock_helm_cost_and_eligibility,
)

from warhammer40k_core.adapters.local_session import LocalGameSession


def test_stock_helm_cost_and_eligibility(development_session: LocalGameSession) -> None:
    exercise_stock_helm_cost_and_eligibility(development_session)


@pytest.mark.parametrize(
    ("equipped", "attached", "expected_damage"),
    [(True, False, 1), (True, True, 2), (False, False, 2)],
    ids=("helm-bearer", "helm-bodyguard", "no-helm"),
)
def test_native_allocated_damage_and_replay(
    development_session: LocalGameSession, equipped: bool, attached: bool, expected_damage: int
) -> None:
    exercise_native_allocated_damage_and_replay(
        development_session, equipped, attached, expected_damage
    )
