from __future__ import annotations

from warhammer40k_core.core.datasheet import DatasheetWargearOption
from warhammer40k_core.engine.list_validation_errors import ListValidationError
from warhammer40k_core.engine.structured_wargear_validation import (
    mandatory_output_bundle,
    paired_replacement,
)
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearSelection,
)


def option_selection_count(
    selection: WargearSelection,
    option: DatasheetWargearOption,
    error_type: type[ValueError] = ListValidationError,
) -> int:
    count = selection.resolved_selection_count
    if selection.wargear_ids and mandatory_output_bundle(option):
        kind = "replacement" if paired_replacement(option) else "addition"
        if set(selection.wargear_ids) != {effect.wargear_id for effect in option.effects}:
            raise error_type(f"A compound {kind} requires every output.")
        if selection.bearer_assignments:
            shared = selection.shared_bearer_count()
            if shared is None:
                raise error_type(f"Compound {kind} outputs require the same bearer.")
            count = shared
    if selection.selection_count is not None and count != selection.selection_count:
        raise error_type("WargearSelection bearer assignment count must match selection_count.")
    return count


def validate_profile_exchange(
    selection: WargearSelection,
    option: DatasheetWargearOption,
    model_count: int,
    error_type: type[ValueError] = ListValidationError,
) -> int:
    """Count paired exchanges against purchased members of the selected profile only."""
    count = option_selection_count(selection, option, error_type)
    limit = option.selection_limit
    if selection.wargear_ids and limit is not None and limit.require_all_profile_models:
        if not paired_replacement(option) or selection.model_profile_id != option.model_profile_id:
            raise error_type("Collective equipment requires a matching paired replacement.")
        if count != model_count or any(
            mark.selection_count != 1 or mark.model_ordinal > model_count
            for mark in selection.bearer_assignments
        ):
            raise error_type("A collective exchange must equip every model of the profile once.")
    return count


def validate_wargear_bearer_assignments(
    *,
    selections: tuple[WargearSelection, ...],
    options_by_id: dict[str, DatasheetWargearOption],
    model_profile_selections: tuple[ModelProfileSelection, ...] | None,
    requested_option_ids: frozenset[str],
) -> None:
    if model_profile_selections is None:
        if any(selection.bearer_assignments for selection in selections):
            raise ListValidationError(
                "WargearSelection bearer assignment validation requires model profile selections."
            )
        return
    model_counts = {
        selection.model_profile_id: selection.model_count for selection in model_profile_selections
    }
    option_counts_by_bearer: dict[tuple[str, str, int], int] = {}
    group_counts_by_bearer: dict[tuple[str, str, int], int] = {}
    for selection in selections:
        if not selection.wargear_ids:
            continue
        option = options_by_id[selection.option_id]
        paired = mandatory_output_bundle(option)
        model_count = model_counts.get(selection.model_profile_id)
        if model_count is None:
            if selection.option_id in requested_option_ids or selection.bearer_assignments:
                raise ListValidationError(
                    "WargearSelection bearer assignment model profile is not selected."
                )
            continue
        count = validate_profile_exchange(selection, option, model_count)
        limit = option.selection_limit
        per_model_limit = limit if limit is not None and limit.models_per_increment == 1 else None
        assignment_is_required = (
            bool(option.effects)
            and per_model_limit is not None
            and per_model_limit.max_option_selections_per_increment > 1
            and (model_count > 1 or count > 1 or (not paired and len(selection.wargear_ids) > 1))
        )
        if assignment_is_required and not selection.bearer_assignments:
            raise ListValidationError(
                "Ambiguous structured WargearSelection requires bearer assignments."
            )
        for assignment in selection.bearer_assignments:
            if assignment.model_ordinal > model_count:
                raise ListValidationError(
                    "WargearSelection bearer assignment references a missing model ordinal."
                )
            if paired and assignment.wargear_id != option.effects[0].wargear_id:
                continue
            option_key = (
                selection.model_profile_id,
                selection.option_id,
                assignment.model_ordinal,
            )
            option_count = option_counts_by_bearer.get(option_key, 0) + assignment.selection_count
            max_option_count = (
                1
                if per_model_limit is None
                else per_model_limit.max_option_selections_per_increment
            )
            if option_count > max_option_count:
                raise ListValidationError(
                    "WargearSelection bearer assignment exceeds the per-model option limit."
                )
            option_counts_by_bearer[option_key] = option_count
            if per_model_limit is None:
                continue
            group_key = (
                selection.model_profile_id,
                per_model_limit.selection_group_id,
                assignment.model_ordinal,
            )
            group_count = group_counts_by_bearer.get(group_key, 0) + assignment.selection_count
            if group_count > per_model_limit.max_group_selections_per_increment:
                raise ListValidationError(
                    "WargearSelection bearer assignments exceed the per-model group limit."
                )
            group_counts_by_bearer[group_key] = group_count
