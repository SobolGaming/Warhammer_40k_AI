"""Independent fixture admission for a divided mandatory stock loadout."""

from collections import Counter
from dataclasses import dataclass

from warhammer40k_core.engine.unit_factory import UnitFactoryError, UnitInstance


@dataclass(frozen=True, slots=True)
class RolePartition:
    datasheet_id: str
    profile_id: str
    # Each block has a physical model count and complete allowed item tuples.
    blocks: tuple[tuple[int, tuple[tuple[str, ...], ...]], ...]
    source: str

    def validate(self, unit: UnitInstance) -> None:
        if unit.datasheet_id != self.datasheet_id or not self.source or not self.blocks:
            raise UnitFactoryError("Unbound stock partition.")
        lookup: dict[tuple[str, ...], int] = {}
        expected: Counter[int] = Counter()
        for i, (n, options) in enumerate(self.blocks):
            if type(n) is not int or n < 1 or not options:
                raise UnitFactoryError("Invalid mandatory stock count.")
            expected[i] = n
            for row in options:
                key = tuple(sorted(row))
                if not key or key in lookup:
                    raise UnitFactoryError("Ambiguous physical stock partition.")
                lookup[key] = i
        result: Counter[int] = Counter()
        for m in unit.own_models:
            if m.model_profile_id != self.profile_id:
                continue
            stock = tuple(sorted(m.wargear_ids))
            if stock not in lookup:
                raise UnitFactoryError("Incomplete physical equipment group.")
            result[lookup[stock]] += 1
        if result != expected:
            raise UnitFactoryError("Mandatory stock does not match the physical partition.")
