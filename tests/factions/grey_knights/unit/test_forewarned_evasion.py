"""Forewarned Evasion on component models, without a roster admission claim."""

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
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.grey_knights import (
    army_rule,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.imperial_knights import (
    army_rule as knights,
)
from warhammer40k_core.engine.phase import BattlePhase

SPEC = Defence(
    "evasion",
    "grey-knights",
    "GREY KNIGHTS",
    army_rule.SOURCE_RULE_ID,
    "augurium-task-force",
    "000010365004",
    "WALKER",
    ("GREY KNIGHTS",),
    "00dc01e0029d50e8db9468ec6b1aed63a0ada4ccb04cc01fcef8066380e4bd04",
    other_keywords=("IMPERIUM", "PSYKER", "VEHICLE"),
    army_keywords=("IMPERIUM",),
)


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_evasion_excludes_allied_armiger(phase: BattlePhase) -> None:
    assert_no_offer(
        SPEC,
        phase,
        DatasheetKeywordSet(
            keywords=("ARMIGER", "IMPERIUM", "VEHICLE", "WALKER"),
            faction_keywords=("IMPERIAL KNIGHTS",),
        ),
        allies=(
            FactionDefinition(
                faction_id="imperial-knights",
                name="Imperial Knights",
                faction_keywords=("IMPERIAL KNIGHTS",),
                source_ids=(knights.SOURCE_RULE_ID,),
            ),
        ),
    )


def test_evasion_excludes_non_walker() -> None:
    assert_no_offer(
        SPEC,
        BattlePhase.FIGHT,
        DatasheetKeywordSet(
            keywords=("IMPERIUM", "INFANTRY", "PSYKER"), faction_keywords=("GREY KNIGHTS",)
        ),
    )


@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
def test_evasion_target_defence(phase: BattlePhase, active: str) -> None:
    assert_defence(SPEC, phase, active)


def test_evasion_source_and_turn() -> None:
    assert_source_and_turn(SPEC)
