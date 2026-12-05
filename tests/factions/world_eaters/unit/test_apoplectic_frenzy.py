"""Native Movement and Charge evidence for the v995 Apoplectic Frenzy card."""

import pytest
from tests.factions.world_eaters.unit.apoplectic_frenzy_scenarios import (
    build_v995,
    exercise_frenzy_grants_attached_unit_a_legal_charge_until_turn_end,
    exercise_frenzy_offers_before_roll_and_decline_preserves_cp,
    exercise_frenzy_requires_cp_and_own_movement,
)
from tests.support.section02_fixtures import Section02Definitions

from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband.stratagems import (  # noqa: E501
    runtime_contribution,
)
from warhammer40k_core.engine.player_army_list import PlayerArmyList
from warhammer40k_core.engine.stratagems import (
    StratagemTargetKind,
    StratagemTargetSpec,
)
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)


def test_frenzy_source_target_is_the_friendly_khorne_berzerkers_unit() -> None:
    (record,) = tuple(
        record
        for record in runtime_contribution().stratagem_records
        if record.definition.stratagem_id == source.APOPLECTIC_FRENZY_STRATAGEM_ID
    )
    assert record.definition.target_spec == StratagemTargetSpec(
        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
        required_keywords=("KHORNE BERZERKERS",),
        required_faction_keywords=(),
    )


@pytest.fixture(scope="module")
def v995() -> tuple[PlayerArmyList, Section02Definitions]:
    return build_v995()


@pytest.mark.integration
def test_frenzy_offers_before_roll_and_decline_preserves_cp(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    exercise_frenzy_offers_before_roll_and_decline_preserves_cp(v995)


@pytest.mark.integration
def test_frenzy_grants_attached_unit_a_legal_charge_until_turn_end(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    exercise_frenzy_grants_attached_unit_a_legal_charge_until_turn_end(v995)


@pytest.mark.integration
def test_frenzy_requires_cp_and_own_movement(
    v995: tuple[PlayerArmyList, Section02Definitions],
) -> None:
    exercise_frenzy_requires_cp_and_own_movement(v995)
