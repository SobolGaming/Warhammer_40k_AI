"""Resolve transient faction Feel No Pain alongside native model inventory."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation_validation import (
    validate_unique_sorted_exact_type_tuple,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import RulesUnitView

type Provider = Callable[["GameState", "RulesUnitView"], "FeelNoPainSource | None"]


@cache
def _providers() -> dict[str, Provider]:
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.scintillating_legion import (  # noqa: E501
        improbable_shield,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        chaos_daemons_mono_god_2026_09 as daemons,
    )

    return {daemons.IMPROBABLE_SHIELD_ENHANCEMENT_ID: improbable_shield.feel_no_pain_source}


type ModelProvider = Callable[["GameState", "RulesUnitView", str], "FeelNoPainSource | None"]


@cache
def _model_providers() -> dict[str, ModelProvider]:
    from .warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import rule, stock_allies
    from .warhammer_40000_11th.world_eaters import collar

    return {
        rule.DETACHMENT_ID: stock_allies.mutated_bodyguard,
        collar.DETACHMENT: collar.damage_source,
    }


def feel_no_pain_sources_for_damage(
    *, state: GameState, model_instance_id: str
) -> tuple[FeelNoPainSource, ...]:
    """Re-evaluate living sources at damage time without materializing temporary grants."""
    native = state.feel_no_pain_sources_for_model(model_instance_id=model_instance_id)
    if state.battlefield_state is None:
        return native
    from .warhammer_40000_11th.chaos_daemons import swallow_energy

    providers = _providers()
    model_providers = _model_providers()
    # Unrelated armies should not need a model or formation lookup.
    if (
        not any(
            tag in model_providers
            for army in state.army_definitions
            for tag in army.detachment_selection.detachment_ids
        )
        and not any(
            assignment.enhancement_id in providers
            for army in state.army_definitions
            for assignment in army.enhancement_assignments
        )
        and not any(
            unit.datasheet_id == swallow_energy.DATASHEET
            and swallow_energy.SHEET_SOURCE in unit.datasheet_source_ids
            for army in state.army_definitions
            for unit in army.units
            if army.attached_units
        )
    ):
        return native
    if model_instance_id not in state.battlefield_state.placed_model_ids():
        return native
    from warhammer40k_core.engine.damage_allocation import FeelNoPainSource
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    unit = rules_unit_view_by_id(
        state=state, unit_instance_id=state.unit_instance_id_for_model(model_instance_id)
    )
    army = state.army_definition_for_player(unit.owner_player_id)
    if army is None:
        return native
    dynamic = tuple(
        result
        for assignment in army.enhancement_assignments
        if (provider := providers.get(assignment.enhancement_id)) is not None
        and (result := provider(state, unit)) is not None
    )
    by_model = tuple(
        grant
        for tag in army.detachment_selection.detachment_ids
        if (lookup := model_providers.get(tag)) is not None
        and (grant := lookup(state, unit, model_instance_id)) is not None
    )
    swallow = swallow_energy.feel_no_pain_source(state, unit)
    additional = () if swallow is None else (swallow,)
    return validate_unique_sorted_exact_type_tuple(
        (*native, *dynamic, *by_model, *additional),
        item_type=FeelNoPainSource,
        collection_label="Feel No Pain damage sources",
        identity=lambda source: source.source_id,
        duplicate_message="Feel No Pain source identity is duplicated.",
    )
