"""Teeming Masses on phase 9 component models without a stock roster claim."""

import pytest

from tests.support.selected_target_defence import (
    A,
    B,
    Defence,
    assert_defence,
    assert_no_offer,
    assert_source_and_turn,
)
from warhammer40k_core.core.datasheet import DatasheetKeywordSet
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.tyranids import army_rule
from warhammer40k_core.engine.phase import BattlePhase

SPEC = Defence(
    "teeming",
    "tyranids",
    "TYRANIDS",
    army_rule.SOURCE_RULE_ID,
    "unending-swarm",
    "000008409004",
    "ENDLESS MULTITUDE",
    (),
    "f41ac241343d3aee4324afdfadf3c44a2d0e80d01ac834843346c6265c5c104c",
)


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_teeming_excludes_ordinary_infantry_and_idle_swarm(phase: BattlePhase) -> None:
    assert_no_offer(
        SPEC, phase, DatasheetKeywordSet(keywords=("INFANTRY",), faction_keywords=("TYRANIDS",))
    )


@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
def test_teeming_target_defence(phase: BattlePhase, active: str) -> None:
    assert_defence(SPEC, phase, active)


def test_teeming_source_and_turn() -> None:
    assert_source_and_turn(SPEC)
