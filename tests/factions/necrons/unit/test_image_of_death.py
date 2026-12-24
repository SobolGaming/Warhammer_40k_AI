"""Image of Death on phase 9 component models without a stock roster claim."""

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
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.necrons import army_rule
from warhammer40k_core.engine.phase import BattlePhase

SPEC = Defence(
    "image_of_death",
    "necrons",
    "NECRONS",
    army_rule.SOURCE_RULE_ID,
    "cursed-legion",
    "000010669003",
    "DESTROYER CULT",
    (),
    "083885ad611d8875986783ac66fa43bd7623a9fcb724c774e7e8421e547f600c",
    max_prior_windows=3,
)


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_image_of_death_excludes_ordinary_infantry_and_idle_destroyer(phase: BattlePhase) -> None:
    assert_no_offer(
        SPEC, phase, DatasheetKeywordSet(keywords=("INFANTRY",), faction_keywords=("NECRONS",))
    )


@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
def test_image_of_death_target_defence(phase: BattlePhase, active: str) -> None:
    assert_defence(SPEC, phase, active)


def test_image_of_death_source_and_turn() -> None:
    assert_source_and_turn(SPEC)
