"""Roster and native attack evidence for the Berzerker Warband Glaive."""

from __future__ import annotations

import pytest
from tests.factions.world_eaters.unit.berzerker_glaive_scenarios import (
    build_opening,
    build_package,
    build_roster,
    exercise_glaive_does_not_modify_the_bearers_plasma_pistol,
    exercise_glaive_fight_modifies_only_the_bearers_eligible_weapons,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
)
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage


@pytest.fixture(scope="module")
def roster() -> PlayerArmyList:
    return build_roster()


@pytest.fixture(scope="module")
def package(roster: PlayerArmyList) -> CanonicalCatalogPackage:
    return build_package(roster)


@pytest.fixture(scope="module")
def opening(package: CanonicalCatalogPackage, roster: PlayerArmyList) -> LocalGameSession:
    return build_opening(package, roster)


def test_glaive_fight_modifies_only_the_bearers_eligible_weapons(
    opening: LocalGameSession,
) -> None:
    exercise_glaive_fight_modifies_only_the_bearers_eligible_weapons(opening)


def test_glaive_does_not_modify_the_bearers_plasma_pistol(opening: LocalGameSession) -> None:
    exercise_glaive_does_not_modify_the_bearers_plasma_pistol(opening)
