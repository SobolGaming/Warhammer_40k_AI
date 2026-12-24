"""Contorted Epitome's December Swallow Energy damage-time source."""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.damage_allocation import FeelNoPainAttackCondition, FeelNoPainSource
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_admission_v1008,
)

if TYPE_CHECKING:
    from warhammer40k_core.core.datasheet import DatasheetAbilityDescriptor
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView

DATASHEET = "000001647"
MODEL_PROFILE = "000001647:contorted-epitome"
SHEET_SOURCE = "40k-app:v1008:chaos-daemons:contorted-epitome"
ABILITY = f"{DATASHEET}:swallow-energy"
SOURCE = f"{SHEET_SOURCE}:{ABILITY}"


@cache
def _descriptor() -> DatasheetAbilityDescriptor:
    catalog, _ = chaos_daemons_admission_v1008.expanded_catalog()
    (ability,) = (
        ability
        for ability in catalog.datasheet_by_id(DATASHEET).abilities
        if ability.ability_id == ABILITY and ability.source_id == SOURCE
    )
    return ability


def feel_no_pain_source(state: GameState, view: RulesUnitView) -> FeelNoPainSource | None:
    if not view.is_attached_rules_unit:
        return None
    # An ordinary attack-killed model is no longer physically present. The
    # 19.04 ability presence query, not rules_present_components alone,
    # authenticates its source through the destroying attack sequence.
    for component in view.components:
        unit = component.unit
        if (
            component.role != "leader"
            or unit.datasheet_id != DATASHEET
            or SHEET_SOURCE not in unit.datasheet_source_ids
        ):
            continue
        if tuple(
            ability for ability in unit.datasheet_abilities if ability.ability_id == ABILITY
        ) != (_descriptor(),):
            raise GameLifecycleError("December Swallow Energy ability descriptor drift.")
        present = active_ability_model_ids_for_unit(state=state, unit=unit)
        if not any(
            model.model_profile_id == MODEL_PROFILE and model.model_instance_id in present
            for model in unit.own_models
        ):
            continue
        if conditional_leading_source_unit_applies(
            state=state,
            rules_unit_instance_id=view.unit_instance_id,
            source_unit_instance_id=unit.unit_instance_id,
        ):
            return FeelNoPainSource(
                source_id=SOURCE,
                threshold=4,
                attack_condition=FeelNoPainAttackCondition.PSYCHIC_ATTACK,
                mortal_wounds=True,
            )
    return None
