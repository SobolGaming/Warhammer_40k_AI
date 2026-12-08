"""Dynamic Feel No Pain authority from the living bearer and current geometry."""

from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation import FeelNoPainAttackCondition, FeelNoPainSource
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

from ..mono_god_enhancement_auras import friendly_unit_within_enhancement

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView


def feel_no_pain_source(state: GameState, unit: RulesUnitView) -> FeelNoPainSource | None:
    if not friendly_unit_within_enhancement(
        state=state,
        unit_instance_id=unit.unit_instance_id,
        detachment_id=source.SCINTILLATING_LEGION,
        enhancement_id=source.IMPROBABLE_SHIELD_ENHANCEMENT_ID,
        god_keyword="TZEENTCH",
    ):
        return None
    return FeelNoPainSource(
        source_id=source.IMPROBABLE_SHIELD_SOURCE_ID,
        threshold=4,
        attack_condition=FeelNoPainAttackCondition.PSYCHIC_ATTACK,
        mortal_wounds=True,
    )
