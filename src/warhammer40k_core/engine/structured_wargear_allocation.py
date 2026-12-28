"""Assign structured wargear effects to physical models during mustering."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from warhammer40k_core.core.datasheet import (
    DatasheetWargearOption,
    DatasheetWargearOptionEffect,
    WargearOptionConditionKind,
    WargearOptionEffectKind,
)
from warhammer40k_core.engine.structured_wargear_validation import (
    is_compound_replacement_removal,
    mandatory_output_bundle,
    replacement_targets,
)
from warhammer40k_core.engine.wargear_bearer_assignment_validation import validate_profile_exchange
from warhammer40k_core.engine.wargear_selections import WargearSelection

_Usage = Counter[tuple[str, str, str]]


class _AllocationConflict(ValueError):
    """The current loadouts leave no eligible allocation for this effect."""


@dataclass(frozen=True, slots=True)
class _Operation:
    option: DatasheetWargearOption
    selection: WargearSelection
    effect: DatasheetWargearOptionEffect
    model_ids: tuple[str, ...]
    targets: Counter[str]
    additions: tuple[str, ...]
    additive_capacity: int | None

    @property
    def count(self) -> int:
        return self.effect.model_count * self.selection.selection_count_for_wargear(
            self.effect.wargear_id
        )

    def limits(self, model_id: str) -> Iterator[tuple[tuple[str, str, str], int]]:
        limit = self.option.selection_limit
        if limit is not None and limit.models_per_increment == 1:
            yield (
                ("group", limit.selection_group_id, model_id),
                limit.max_group_selections_per_increment,
            )
            yield (
                ("option", self.option.option_id, model_id),
                limit.max_option_selections_per_increment,
            )

    def slots(
        self, stocks: dict[str, list[str]], usage: _Usage, error_type: type[ValueError]
    ) -> tuple[str, ...]:
        capacities = {model_id: self._capacity(stocks[model_id]) for model_id in self.model_ids}
        constrained = False
        for model_id, room in capacities.items():
            if room is None:
                continue
            for key, bound in self.limits(model_id):
                available = bound - usage[key]
                if available < room:
                    constrained = True
                    room = available
            capacities[model_id] = room
        slots: list[str] = []
        if self.selection.bearer_assignments:
            for assignment in self.selection.bearer_assignments:
                if assignment.wargear_id != self.effect.wargear_id:
                    continue
                if assignment.model_ordinal > len(self.model_ids):
                    raise error_type(
                        "WargearSelection bearer assignment references a missing model ordinal."
                    )
                model_id = self.model_ids[assignment.model_ordinal - 1]
                capacity = capacities[model_id]
                if capacity is None:
                    raise _AllocationConflict(
                        "WargearSelection bearer assignment references an ineligible model."
                    )
                if assignment.selection_count > capacity:
                    raise _AllocationConflict(
                        "WargearSelection bearer assignment exceeds the model's effect capacity."
                    )
                slots.extend((model_id,) * assignment.selection_count)
        else:
            for model_id, capacity in capacities.items():
                slots.extend((model_id,) * (capacity or 0))
        if len(slots) < self.count:
            if constrained:
                raise _AllocationConflict(
                    "Structured wargear exceeds per-model option or group limit."
                )
            action = {
                WargearOptionEffectKind.REPLACE_WARGEAR: "replacement",
                WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED: "removal",
            }.get(self.effect.kind, "option")
            raise _AllocationConflict(
                f"Structured wargear {action} has fewer eligible model bearers than required."
            )
        return tuple(slots)

    def apply(self, stocks: dict[str, list[str]], bearers: tuple[str, ...], usage: _Usage) -> None:
        for model_id in bearers:
            stock = stocks[model_id]
            for target, count in self.targets.items():
                for _ in range(count):
                    stock.remove(target)
            stock.extend(self.additions)
            for key, _ in self.limits(model_id):
                usage[key] += 1

    def _capacity(self, stock: list[str]) -> int | None:
        equipped = set(stock)
        for condition in self.option.conditions:
            if condition.kind is WargearOptionConditionKind.MODEL_NOT_EQUIPPED_WITH and (
                equipped.intersection(condition.wargear_ids)
            ):
                return None
            if condition.kind is WargearOptionConditionKind.MODEL_EQUIPPED_WITH and not (
                equipped.issuperset(condition.wargear_ids)
            ):
                return None
        if self.additive_capacity is not None:
            return self.additive_capacity
        return min(stock.count(target) // count for target, count in self.targets.items())


def allocate_structured_wargear(
    *,
    selections: tuple[tuple[DatasheetWargearOption, WargearSelection], ...],
    model_ids_by_profile: dict[str, tuple[str, ...]],
    stocks: dict[str, list[str]],
    error_type: type[ValueError],
) -> None:
    planned: list[_Operation] = []
    for option, selection in selections:
        ids = model_ids_by_profile.get(option.model_profile_id, ())
        validate_profile_exchange(selection, option, len(ids), error_type)
        if not selection.wargear_ids:
            continue
        if mandatory_output_bundle(option):
            targets = Counter(
                e.replaced_wargear_id for e in option.effects if e.replaced_wargear_id is not None
            )
            additions = tuple(e.wargear_id for e in option.effects for _ in range(e.wargear_count))
            capacity = None if targets else _additive_capacity(option)
            planned.append(
                _Operation(option, selection, option.effects[0], ids, targets, additions, capacity)
            )
            continue
        for effect in option.effects:
            if effect.wargear_id in selection.wargear_ids and not is_compound_replacement_removal(
                effect=effect, option_effects=option.effects
            ):
                planned.append(_operation(option, selection, effect, ids, error_type))
    operations = tuple(planned)
    if not operations:
        return

    # Keep the original canonical assignment whenever it satisfies every effect.
    trial = {model_id: stock.copy() for model_id, stock in stocks.items()}
    usage: _Usage = Counter()
    try:
        for operation in operations:
            bearers = operation.slots(trial, usage, error_type)[: operation.count]
            operation.apply(trial, bearers, usage)
    except _AllocationConflict as conflict:
        solved = _search(operations, stocks, error_type)
        if solved is None:
            raise error_type(str(conflict)) from None
        trial = solved
    stocks.update(trial)


def _additive_capacity(option: DatasheetWargearOption) -> int:
    limit = option.selection_limit
    if limit is None or limit.models_per_increment != 1:
        return 1
    return limit.max_option_selections_per_increment


def _operation(
    option: DatasheetWargearOption,
    selection: WargearSelection,
    effect: DatasheetWargearOptionEffect,
    model_ids: tuple[str, ...],
    error_type: type[ValueError],
) -> _Operation:
    targets: Counter[str] = Counter()
    additions = effect.wargear_count
    capacity = None
    if effect.kind in (
        WargearOptionEffectKind.ADD_WARGEAR,
        WargearOptionEffectKind.ADD_WARGEAR_IF_SELECTED,
    ):
        capacity = _additive_capacity(option)
        if capacity > 1 and effect.model_count != 1:
            raise error_type(
                "Structured multi-copy wargear option requires one model per selection."
            )
    elif effect.kind is WargearOptionEffectKind.REPLACE_WARGEAR:
        targets = replacement_targets(effect=effect, option_effects=option.effects)
        if not targets:
            raise error_type("Structured wargear replacement target is missing.")
    elif effect.kind is WargearOptionEffectKind.REMOVE_WARGEAR_IF_SELECTED:
        if effect.replaced_wargear_id is None:
            raise error_type("Structured wargear removal target is missing.")
        targets[effect.replaced_wargear_id] = 1
        additions = 0
    else:
        raise error_type("Unsupported structured wargear option effect.")
    return _Operation(
        option, selection, effect, model_ids, targets, (effect.wargear_id,) * additions, capacity
    )


def _search(
    operations: tuple[_Operation, ...],
    initial: dict[str, list[str]],
    error_type: type[ValueError],
) -> dict[str, list[str]] | None:
    # An explicit bearer is never interchangeable with another model. For an
    # implicit effect, otherwise identical single slots need only one ordering.
    reserved = {
        operation.model_ids[assignment.model_ordinal - 1]
        for operation in operations
        for assignment in operation.selection.bearer_assignments
        if assignment.model_ordinal <= len(operation.model_ids)
    }
    exhausted: set[
        tuple[int, tuple[tuple[str, ...], ...], frozenset[tuple[tuple[str, str, str], int]]]
    ] = set()

    def visit(
        index: int, stocks: dict[str, list[str]], usage: _Usage
    ) -> dict[str, list[str]] | None:
        if index == len(operations):
            return stocks
        key = index, tuple(tuple(stock) for stock in stocks.values()), frozenset(usage.items())
        if key in exhausted:
            return None
        operation = operations[index]
        try:
            slots = operation.slots(stocks, usage, error_type)
        except _AllocationConflict:
            exhausted.add(key)
            return None
        choices = (
            (slots[: operation.count],)
            if operation.selection.bearer_assignments
            else _implicit_choices(
                slots, stocks, reserved | {model for _, _, model in usage}, operation.count
            )
        )
        for bearers in choices:
            next_stocks = stocks.copy()
            for model_id in set(bearers):
                next_stocks[model_id] = stocks[model_id].copy()
            next_usage = usage.copy()
            operation.apply(next_stocks, bearers, next_usage)
            solved = visit(index + 1, next_stocks, next_usage)
            if solved is not None:
                return solved
        exhausted.add(key)
        return None

    return visit(0, initial, Counter())


def _implicit_choices(
    slots: tuple[str, ...],
    stocks: dict[str, list[str]],
    reserved: set[str],
    count: int,
) -> Iterator[tuple[str, ...]]:
    first = slots[:count]
    yield first
    capacity = Counter(slots)
    grouped: dict[tuple[str | None, tuple[str, ...]], list[str]] = {}
    for model_id in slots:
        distinguished = model_id if model_id in reserved or capacity[model_id] > 1 else None
        grouped.setdefault((distinguished, tuple(stocks[model_id])), []).append(model_id)
    groups = tuple(grouped.values())
    suffix_capacity = [0] * (len(groups) + 1)
    for index in reversed(range(len(groups))):
        suffix_capacity[index] = len(groups[index]) + suffix_capacity[index + 1]

    def choose(index: int, required: int) -> Iterator[tuple[str, ...]]:
        if not required:
            yield ()
            return
        group = groups[index]
        low = max(0, required - suffix_capacity[index + 1])
        for take in range(min(required, len(group)), low - 1, -1):
            for rest in choose(index + 1, required - take):
                yield (*group[:take], *rest)

    for candidate in choose(0, count):
        if candidate != first:
            yield candidate
