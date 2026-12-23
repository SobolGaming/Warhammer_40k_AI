"""Annihilation Legion alternatives on analytical Necron component models."""

from dataclasses import replace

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

DESTROYER = Defence(
    "masks",
    "necrons",
    "NECRONS",
    army_rule.SOURCE_RULE_ID,
    "annihilation-legion",
    "000008405002",
    None,
    (),
    "d310f87470c319f825796df74fa87d9293b596d8d0724a7812c19576151de666",
    alternatives=("DESTROYER CULT", "FLAYED ONES"),
    other_keywords=("DESTROYER CULT", "FLY", "MOUNTED"),
)
# Use the name keyword alone for Flayed Ones, without DESTROYER CULT.
FLAYED = replace(DESTROYER, eligible_name="Flayed Ones", other_keywords=("INFANTRY",))


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
def test_masks_excludes_selected_unit_without_either_keyword(phase: BattlePhase) -> None:
    assert_no_offer(
        DESTROYER,
        phase,
        DatasheetKeywordSet(keywords=("BATTLELINE", "INFANTRY"), faction_keywords=("NECRONS",)),
    )


@pytest.mark.parametrize("spec", [DESTROYER, FLAYED], ids=["destroyer", "flayed"])
@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
def test_masks_each_alternative(spec: Defence, phase: BattlePhase, active: str) -> None:
    assert_defence(
        spec,
        phase,
        active,
        expected_next_turn=(B, 1)
        if spec is DESTROYER and phase is BattlePhase.FIGHT and active == A
        else None,
    )


def test_masks_source_and_turn() -> None:
    assert_source_and_turn(DESTROYER)
