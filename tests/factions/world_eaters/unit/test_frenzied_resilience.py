"""Native split-target Fight regression for stock v995 Frenzied Resilience."""

from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.factions.world_eaters.unit.frenzied_resilience_scenarios import (
    exercise_stock_frenzied_resilience_protects_both_fight_activations,
)

from warhammer40k_core.adapters.local_session import LocalGameSession


def test_stock_frenzied_resilience_protects_both_fight_activations(
    development_session: LocalGameSession,
) -> None:
    exercise_stock_frenzied_resilience_protects_both_fight_activations(development_session)
