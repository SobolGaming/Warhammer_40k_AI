"""Monstrous Visages on component models, without a roster admission claim."""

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
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
    army_rule as daemons,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule,
)
from warhammer40k_core.engine.phase import BattlePhase

SPEC = Defence(
    "visages",
    "chaos-space-marines",
    "HERETIC ASTARTES",
    army_rule.SOURCE_RULE_ID,
    "creations-of-bile",
    "000009774002",
    "INFANTRY",
    ("HERETIC ASTARTES",),
    "9282392a3239e391ad1b8376a232aee3393a788d0634b5631b914dd1cef5417c",
)


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_visages_excludes_allied_infantry(phase: BattlePhase) -> None:
    assert_no_offer(
        SPEC,
        phase,
        DatasheetKeywordSet(
            keywords=("BATTLELINE", "INFANTRY", "KHORNE"), faction_keywords=("LEGIONES DAEMONICA",)
        ),
        allies=(
            FactionDefinition(
                faction_id="chaos-daemons",
                name="Daemons",
                faction_keywords=("LEGIONES DAEMONICA",),
                source_ids=(daemons.SOURCE_RULE_ID,),
            ),
        ),
    )


def test_visages_excludes_non_infantry() -> None:
    assert_no_offer(
        SPEC,
        BattlePhase.FIGHT,
        DatasheetKeywordSet(keywords=("MOUNTED",), faction_keywords=("HERETIC ASTARTES",)),
    )


@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
def test_visages_target_defence(phase: BattlePhase, active: str) -> None:
    assert_defence(SPEC, phase, active)


def test_visages_source_and_turn() -> None:
    assert_source_and_turn(SPEC)
