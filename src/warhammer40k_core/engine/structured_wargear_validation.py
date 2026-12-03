from __future__ import annotations

from collections import Counter
from collections.abc import Set

from warhammer40k_core.core.datasheet import (
    DatasheetWargearOptionEffect,
    WargearOptionEffectKind,
)


def validate_replace_wargear_effect_count(
    *,
    selection_wargear_ids: tuple[str, ...],
    effect: DatasheetWargearOptionEffect,
    option_effects: tuple[DatasheetWargearOptionEffect, ...],
    selected_for_profile: Set[str],
    error_type: type[ValueError],
) -> None:
    if (
        effect.kind is WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED
        and effect.wargear_id not in selection_wargear_ids
    ):
        return
    if effect.wargear_id not in selection_wargear_ids and any(
        candidate.kind is WargearOptionEffectKind.REPLACE_WARGEAR
        and candidate.replaced_wargear_id == effect.replaced_wargear_id
        and candidate.wargear_id in selection_wargear_ids
        for candidate in option_effects
    ):
        return
    if effect.replaced_wargear_id is None:
        raise error_type(
            "WargearSelection structured wargear option replacement target is missing."
        )
    if effect.replaced_wargear_id not in selected_for_profile:
        raise error_type(
            "WargearSelection structured wargear option replacement target is not selected."
        )
    selected_wargear_count = sum(
        1 for wargear_id in selection_wargear_ids if wargear_id == effect.wargear_id
    )
    if effect.kind is WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED:
        if selected_wargear_count < 1:
            raise error_type("WargearSelection does not activate a structured wargear removal.")
        return
    # A WargearSelection activates a replacement by selecting its unique wargear ID once.
    # The typed effect's wargear_count is the number of copies UnitFactory materializes.
    if selected_wargear_count != 1:
        raise error_type(
            "WargearSelection does not satisfy a structured wargear option replacement count."
        )


def replacement_targets(
    *,
    effect: DatasheetWargearOptionEffect,
    option_effects: tuple[DatasheetWargearOptionEffect, ...],
) -> Counter[str]:
    """Count all equipment the same bearer must give up for this replacement."""
    target = effect.replaced_wargear_id
    if target is None:
        return Counter()
    removals = tuple(
        candidate.replaced_wargear_id
        for candidate in option_effects
        if candidate.kind is WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED
        and candidate.wargear_id == effect.wargear_id
        and candidate.model_count == effect.model_count
        and candidate.replaced_wargear_id is not None
    )
    if all(replaced == target for replaced in removals):
        return Counter((target,))
    return Counter((target, *removals))


def is_compound_replacement_removal(
    *,
    effect: DatasheetWargearOptionEffect,
    option_effects: tuple[DatasheetWargearOptionEffect, ...],
) -> bool:
    if effect.replaced_wargear_id is None:
        return False
    return any(
        len(replacement_targets(effect=candidate, option_effects=option_effects)) > 1
        for candidate in option_effects
        if candidate.kind is WargearOptionEffectKind.REPLACE_WARGEAR
        and candidate.wargear_id == effect.wargear_id
        and candidate.model_count == effect.model_count
    )
