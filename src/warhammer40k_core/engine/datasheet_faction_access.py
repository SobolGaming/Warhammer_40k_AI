from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Protocol, Self

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.detachment import DetachmentDefinition, EnhancementDefinition
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.list_validation_errors import ListValidationError

if TYPE_CHECKING:
    from warhammer40k_core.core.army_catalog import ArmyCatalog
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.army_points import MfmEnhancementPointLine, MfmUnitPointLine
    from warhammer40k_core.engine.unit_factory import UnitInstance


class DatasheetFactionAccessPredicate(Protocol):
    def __call__(
        self,
        *,
        datasheet: DatasheetDefinition,
        faction: FactionDefinition,
    ) -> bool: ...


_validate_identifier = IdentifierValidator(
    error_factory=ListValidationError,
    message_prefix="Datasheet faction access",
)


@dataclass(frozen=True, slots=True)
class DatasheetFactionAccessBinding:
    binding_id: str
    source_ability_id: str
    runtime_consumer_id: str
    predicate: DatasheetFactionAccessPredicate

    def __post_init__(self) -> None:
        for field_name in ("binding_id", "source_ability_id", "runtime_consumer_id"):
            object.__setattr__(
                self,
                field_name,
                _validate_identifier(field_name, getattr(self, field_name)),
            )
        if not callable(self.predicate):
            raise ListValidationError("Datasheet faction access predicate must be callable.")


class ConversionCapDisposition(Enum):
    """Only a trusted detachment binding may resolve a native conversion."""

    UNRESOLVED = "unresolved"
    EXCLUDE_NATIVE_BEARER_AND_ENHANCEMENT = "exclude_native_bearer_and_enhancement"


@dataclass(frozen=True, slots=True)
class DetachmentAllyAccess:
    """Trusted catalog records. A matching name or effective keyword never grants access."""

    source_id: str
    detachment: DetachmentDefinition
    ally_keyword: str
    members: tuple[DatasheetDefinition, ...]
    points_package_id: str
    limits: tuple[tuple[str, int], ...]
    conversion: tuple[EnhancementDefinition, DatasheetDefinition] | None = None
    conversion_cap: (
        Callable[
            [DetachmentAllyAccess, MfmUnitPointLine, MfmEnhancementPointLine],
            ConversionCapDisposition,
        ]
        | None
    ) = None

    def __post_init__(self) -> None:
        ids = {s.datasheet_id for s in self.members}
        if (
            not ids
            or len(ids) != len(self.members)
            or not ids.issubset(self.detachment.unit_datasheet_ids)
            or self.source_id not in self.detachment.rule_source_ids
            or any(
                not s.source_ids or self.ally_keyword not in s.keywords.faction_keywords
                for s in self.members
            )
            or len(dict(self.limits)) != len(self.limits)
            or any(type(limit) is not int or limit < 0 for _, limit in self.limits)
        ):
            raise ListValidationError("Invalid allied detachment binding.")
        if self.conversion_cap is not None and (
            self.conversion is None or not callable(self.conversion_cap)
        ):
            raise ListValidationError("Invalid conversion cap binding.")
        if self.conversion:
            enhancement, native = self.conversion
            if (
                enhancement.enhancement_id not in self.detachment.enhancement_ids
                or native.datasheet_id in ids
                or not native.source_ids
            ):
                raise ListValidationError("Invalid faction keyword replacement binding.")

    def claims(self, sheet: DatasheetDefinition) -> bool:
        return self.ally_keyword in sheet.keywords.faction_keywords or any(
            sheet.datasheet_id == candidate.datasheet_id for candidate in self.members
        )

    def admission_failures(
        self,
        catalog: ArmyCatalog,
        request: ArmyMusterRequest,
        sheets: dict[str, DatasheetDefinition],
    ) -> Iterator[tuple[str, str]]:
        from warhammer40k_core.engine.army_points import ArmyPointsError, calculate_mfm_army_points

        limit = dict(self.limits).get(request.battle_size.value)
        if limit is None or request.points_source_package_id != self.points_package_id:
            yield ("ally_source_invalid", "No allied limit or matching points authority.")
            return
        try:
            pricing = calculate_mfm_army_points(catalog=catalog, request=request)
        except ArmyPointsError:
            yield ("ally_source_invalid", "Unable to authenticate roster points.")
            return
        if set(pricing.roster_unit_point_values()) != set(request.unit_points) or set(
            pricing.roster_enhancement_point_values()
        ) != set(request.enhancement_point_values):
            yield ("ally_source_invalid", "Points ledger differs from the selected faction.")
            return
        allies = {key for key, sheet in sheets.items() if sheet in self.members}
        converted: set[str] = set()
        if self.conversion is not None:
            enhancement, native = self.conversion
            for a in request.enhancement_assignments:
                if a.enhancement_id != enhancement.enhancement_id:
                    continue
                if (
                    a.source_id != enhancement.source_id
                    or enhancement not in catalog.enhancements
                    or sheets.get(a.target_unit_selection_id) != native
                    or a.enhancement_id not in request.detachment_selection.enhancement_ids
                ):
                    yield (
                        "ally_bearer_invalid",
                        "Replacement requires its exact native bearer and paid enhancement.",
                    )
                    return
                converted.add(a.target_unit_selection_id)
        if (
            request.warlord_selection
            and request.warlord_selection.unit_selection_id in allies | converted
        ):
            yield ("ally_warlord_forbidden", "The selected bearer cannot be Warlord.")
        subtotal = sum(
            row.total_points for row in pricing.unit_lines if row.unit_selection_id in allies
        )
        # Do not infer native unit pricing from a replacement faction keyword.
        unresolved_ids = converted.copy()
        if self.conversion_cap is not None and len(converted) == 1:
            (bearer,) = converted
            units = [row for row in pricing.unit_lines if row.unit_selection_id == bearer]
            payments = [
                row for row in pricing.enhancement_lines if row.target_unit_selection_id == bearer
            ]
            if (
                bearer not in allies
                and len(units) == len(payments) == 1
                and self.conversion_cap(self, units[0], payments[0])
                is ConversionCapDisposition.EXCLUDE_NATIVE_BEARER_AND_ENHANCEMENT
            ):
                unresolved_ids.remove(bearer)
        unresolved = sum(
            row.total_points
            for row in pricing.unit_lines
            if row.unit_selection_id in unresolved_ids
        )
        unresolved += sum(
            row.points
            for row in pricing.enhancement_lines
            if row.target_unit_selection_id in unresolved_ids
        )
        if subtotal > limit:
            yield (
                "ally_points_exceeded",
                "Combined allied unit cost exceeds the battle-size limit.",
            )
        elif subtotal + unresolved > limit:
            yield (
                "ally_points_unresolved",
                "Converted bearer would change the cap decision. Source clarification required.",
            )

    def apply_validated_conversion(
        self, request: ArmyMusterRequest, resolved_units: tuple[UnitInstance, ...]
    ) -> tuple[UnitInstance, ...]:
        from warhammer40k_core.engine.model_keyword_grants import replace_unit_faction_keywords

        if self.conversion is None:
            return resolved_units
        enhancement, _ = self.conversion
        for assignment in request.enhancement_assignments:
            if assignment.enhancement_id == enhancement.enhancement_id:
                bearer = f"{request.army_id}:{assignment.target_unit_selection_id}"
                resolved_units = tuple(
                    replace_unit_faction_keywords(
                        unit, keywords=(self.ally_keyword,), source_id=enhancement.source_id
                    )
                    if unit.unit_instance_id == bearer
                    else unit
                    for unit in resolved_units
                )
        return resolved_units


@dataclass(frozen=True, slots=True)
class DetachmentAllyProvider:
    """Cold identity only. Selection must still match the complete trusted policy."""

    faction_id: str
    detachment_id: str
    source_id: str
    ally_keyword: str
    member_ids: tuple[str, ...]
    load: Callable[[], DetachmentAllyAccess]

    def __post_init__(self) -> None:
        if type(self.member_ids) is not tuple or not self.member_ids or not callable(self.load):
            raise ListValidationError("Invalid allied provider.")
        for key in ("faction_id", "detachment_id", "source_id", "ally_keyword"):
            if _validate_identifier(key, getattr(self, key)) != getattr(self, key):
                raise ListValidationError("Invalid allied provider identity.")
        for uid in self.member_ids:
            if _validate_identifier("datasheet_id", uid) != uid:
                raise ListValidationError("Invalid allied provider member.")
        if len(set(self.member_ids)) != len(self.member_ids):
            raise ListValidationError("Duplicate allied provider member.")

    def resolve(
        self, faction: FactionDefinition, detachment: DetachmentDefinition
    ) -> DetachmentAllyAccess:
        if (
            faction.faction_id != self.faction_id
            or detachment.faction_id != self.faction_id
            or detachment.detachment_id != self.detachment_id
            or detachment.canonical_detachment_id != self.detachment_id
            or self.source_id not in detachment.rule_source_ids
            or not set(self.member_ids).issubset(detachment.unit_datasheet_ids)
        ):
            raise ListValidationError("Allied detachment differs from its source binding.")
        try:
            policy = self.load()
        except (ImportError, OSError, ValueError, KeyError) as exc:
            raise ListValidationError("Selected allied authority unavailable.") from exc
        if (
            type(policy) is not DetachmentAllyAccess
            or policy.detachment != detachment
            or policy.source_id != self.source_id
            or policy.ally_keyword != self.ally_keyword
            or tuple(s.datasheet_id for s in policy.members) != self.member_ids
        ):
            raise ListValidationError("Allied detachment differs from its source binding.")
        return policy


@dataclass(frozen=True, slots=True)
class DatasheetFactionAccessRegistry:
    bindings: tuple[DatasheetFactionAccessBinding, ...]
    detachment_bindings: tuple[DetachmentAllyAccess | DetachmentAllyProvider, ...] = ()

    def __post_init__(self) -> None:
        if (
            type(self.detachment_bindings) is not tuple
            or any(
                type(row) not in (DetachmentAllyAccess, DetachmentAllyProvider)
                for row in self.detachment_bindings
            )
            or len(
                {
                    row.detachment_id
                    if isinstance(row, DetachmentAllyProvider)
                    else row.detachment.detachment_id
                    for row in self.detachment_bindings
                }
            )
            != len(self.detachment_bindings)
        ):
            raise ListValidationError("Invalid detachment access registry.")
        if type(self.bindings) is not tuple or any(
            type(binding) is not DatasheetFactionAccessBinding for binding in self.bindings
        ):
            raise ListValidationError("Datasheet faction access registry requires typed bindings.")
        expected_order = tuple(sorted(self.bindings, key=lambda binding: binding.binding_id))
        if self.bindings != expected_order:
            raise ListValidationError("Datasheet faction access registry bindings must be sorted.")
        for field_name in ("binding_id", "source_ability_id", "runtime_consumer_id"):
            values = tuple(getattr(binding, field_name) for binding in self.bindings)
            if len(values) != len(set(values)):
                raise ListValidationError(
                    f"Datasheet faction access registry contains duplicate {field_name} values."
                )

    @classmethod
    def from_bindings(cls, bindings: tuple[DatasheetFactionAccessBinding, ...]) -> Self:
        if type(bindings) is not tuple or any(
            type(binding) is not DatasheetFactionAccessBinding for binding in bindings
        ):
            raise ListValidationError("Datasheet faction access registry requires typed bindings.")
        return cls(bindings=tuple(sorted(bindings, key=lambda binding: binding.binding_id)))

    @property
    def runtime_consumer_ids(self) -> tuple[str, ...]:
        return tuple(binding.runtime_consumer_id for binding in self.bindings)

    def selected_ally_access(
        self, faction: FactionDefinition, detachments: tuple[DetachmentDefinition, ...]
    ) -> tuple[DetachmentAllyAccess, ...]:
        selected: list[DetachmentAllyAccess] = []
        for row in self.detachment_bindings:
            for detachment in detachments:
                if isinstance(row, DetachmentAllyProvider):
                    if row.detachment_id == detachment.detachment_id:
                        selected.append(row.resolve(faction, detachment))
                    continue
                if row.detachment.detachment_id != detachment.detachment_id:
                    continue
                if row.detachment != detachment or row.detachment.faction_id != faction.faction_id:
                    raise ListValidationError("Allied detachment differs from its source binding.")
                selected.append(row)
        return tuple(selected)

    def claims_ally(self, faction: FactionDefinition, sheet: DatasheetDefinition) -> bool:
        return any(
            (
                row.faction_id == faction.faction_id
                and (
                    sheet.datasheet_id in row.member_ids
                    or row.ally_keyword in sheet.keywords.faction_keywords
                )
            )
            if isinstance(row, DetachmentAllyProvider)
            else row.detachment.faction_id == faction.faction_id and row.claims(sheet)
            for row in self.detachment_bindings
        )

    def allows(
        self,
        *,
        datasheet: DatasheetDefinition,
        faction: FactionDefinition,
    ) -> bool:
        if type(datasheet) is not DatasheetDefinition:
            raise ListValidationError(
                "Datasheet faction access lookup requires a DatasheetDefinition."
            )
        if type(faction) is not FactionDefinition:
            raise ListValidationError(
                "Datasheet faction access lookup requires a FactionDefinition."
            )
        for binding in self.bindings:
            allowed = binding.predicate(datasheet=datasheet, faction=faction)
            if type(allowed) is not bool:
                raise ListValidationError("Datasheet faction access predicate must return a bool.")
            if allowed:
                return True
        return False


__all__ = (
    "ConversionCapDisposition",
    "DatasheetFactionAccessBinding",
    "DatasheetFactionAccessPredicate",
    "DatasheetFactionAccessRegistry",
    "DetachmentAllyAccess",
    "DetachmentAllyProvider",
)
