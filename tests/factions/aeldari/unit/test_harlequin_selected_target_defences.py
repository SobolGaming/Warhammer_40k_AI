"""Warhost and Realspace Raiders selected-target gates with allied Harlequins."""

import pytest

from tests.support.selected_target_defence import (
    A,
    B,
    Defence,
    assert_defence,
    assert_no_offer,
    assert_source_and_turn,
)
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    DatasheetAbilityDescriptor,
    DatasheetKeywordSet,
)
from warhammer40k_core.core.faction import ArmyRuleDefinition, FactionDefinition
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.aeldari import (
    army_rule,
    mustering,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.drukhari import power_from_pain
from warhammer40k_core.engine.phase import BattlePhase

FOCUS = mustering.BATTLE_FOCUS_CATALOG_ABILITY_ID
PATHS = mustering.DISPARATE_PATHS_CATALOG_ABILITY_ID
WARHOST = Defence(
    "lightning",
    "aeldari",
    "ASURYANI",
    army_rule.SOURCE_RULE_ID,
    "warhost",
    "000009900002",
    None,
    ("ASURYANI",),
    "7ecf338600968277acba288af89cfb486258107cf660ad2a3616e9597c5cdebf",
    army_rules=(ArmyRuleDefinition(rule_id=FOCUS, name="Battle Focus", source_id=FOCUS),),
    exclusions=("WRAITH CONSTRUCT",),
)
RAIDERS = Defence(
    "shadows",
    "drukhari",
    "DRUKHARI",
    power_from_pain.SOURCE_RULE_ID,
    "realspace-raiders",
    "000010575003",
    None,
    ("DRUKHARI",),
    "a627c97c28ff2b5077af653d58918b0610b9b79b564adfa37221e692ea0d525a",
    exclusions=("HAEMONCULUS COVENS",),
)


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
@pytest.mark.parametrize("spec", [WARHOST, RAIDERS], ids=["warhost", "raiders"])
def test_excludes_allied_harlequins(spec: Defence, phase: BattlePhase) -> None:
    access = DatasheetAbilityDescriptor(
        ability_id=PATHS,
        name="Disparate Paths",
        source_id=PATHS,
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        source_kind=CatalogAbilitySourceKind.FACTION,
        effect_description="Harlequins muster permission.",
    )
    assert_no_offer(
        spec,
        phase,
        DatasheetKeywordSet(keywords=("AELDARI", "INFANTRY"), faction_keywords=("HARLEQUINS",)),
        allies=(
            FactionDefinition(
                faction_id="harlequins",
                name="Harlequins",
                faction_keywords=("HARLEQUINS",),
                source_ids=(PATHS,),
            ),
        ),
        ally_abilities=(access,) if spec is WARHOST else (),
    )


@pytest.mark.parametrize("phase", [BattlePhase.FIGHT, BattlePhase.SHOOTING])
@pytest.mark.parametrize("spec", [WARHOST, RAIDERS], ids=["warhost", "raiders"])
def test_excludes_in_faction_exception(spec: Defence, phase: BattlePhase) -> None:
    assert_no_offer(
        spec,
        phase,
        DatasheetKeywordSet(
            keywords=("INFANTRY", *spec.exclusions), faction_keywords=(spec.faction_keyword,)
        ),
    )


@pytest.mark.parametrize(
    ("phase", "active"), [(BattlePhase.FIGHT, A), (BattlePhase.FIGHT, B), (BattlePhase.SHOOTING, B)]
)
@pytest.mark.parametrize("spec", [WARHOST, RAIDERS], ids=["warhost", "raiders"])
def test_selected_target_defence(spec: Defence, phase: BattlePhase, active: str) -> None:
    assert_defence(
        spec,
        phase,
        active,
        expect_reaction=spec is WARHOST and phase is BattlePhase.SHOOTING,
        expected_next_turn=(A, 2)
        if spec is RAIDERS and phase is BattlePhase.FIGHT and active == B
        else None,
    )


@pytest.mark.parametrize("spec", [WARHOST, RAIDERS], ids=["warhost", "raiders"])
def test_source_and_turn(spec: Defence) -> None:
    assert_source_and_turn(spec)
