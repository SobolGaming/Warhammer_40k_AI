from __future__ import annotations

from collections import Counter
from collections.abc import Set

from warhammer40k_core.core.datasheet import (
    DatasheetWargearOption,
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
    # Each linked removal consumes another physical copy, even for the same ID.
    return Counter((target, *removals))


def is_compound_replacement_removal(
    *,
    effect: DatasheetWargearOptionEffect,
    option_effects: tuple[DatasheetWargearOptionEffect, ...],
) -> bool:
    if effect.kind is not WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED:
        return False
    if effect.replaced_wargear_id is None:
        return False
    return any(
        replacement_targets(effect=candidate, option_effects=option_effects).total() > 1
        for candidate in option_effects
        if candidate.kind is WargearOptionEffectKind.REPLACE_WARGEAR
        and candidate.wargear_id == effect.wargear_id
        and candidate.model_count == effect.model_count
    )


def paired_replacement(option: DatasheetWargearOption) -> bool:
    """Only mandatory, distinct outputs of a single-model swap form one choice."""
    effects = tuple(
        e
        for e in option.effects
        if not is_compound_replacement_removal(effect=e, option_effects=option.effects)
    )
    replacements = [
        e.replaced_wargear_id for e in effects if e.kind is WargearOptionEffectKind.REPLACE_WARGEAR
    ]
    return (
        len(effects) > 1
        and bool(replacements)
        and len(set(replacements)) == len(replacements)
        and len({e.wargear_id for e in effects}) == len(effects)
        and all(
            e.model_count == 1
            and e.kind
            in (WargearOptionEffectKind.REPLACE_WARGEAR, WargearOptionEffectKind.ADD_WARGEAR)
            for e in effects
        )
    )


def mandatory_output_bundle(option: DatasheetWargearOption) -> bool:
    """Required additions share one bearer and slot, unlike independently selectable grants."""
    effects = option.effects
    return paired_replacement(option) or (
        len(effects) > 1
        and all(
            e.kind is WargearOptionEffectKind.ADD_WARGEAR and e.model_count == 1 for e in effects
        )
        and len({e.wargear_id for e in effects}) == len(effects)
    )
