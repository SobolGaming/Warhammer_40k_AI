from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING

from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    DatasheetAbilityDescriptor,
)
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.enhancement_dice_overrides import EnhancementDiceOverrideBinding
    from warhammer40k_core.engine.faction_content.feel_no_pain_sources import Provider
    from warhammer40k_core.engine.fight_unit_selected_hooks import FightUnitSelectedGrantBinding
    from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
        MortalWoundFeelNoPainContinuationHookBinding,
    )
    from warhammer40k_core.engine.runtime_modifiers import (
        HitRollModifierBinding,
        UnitCharacteristicModifierBinding,
        WeaponProfileModifierBinding,
        WoundRollModifierBinding,
    )
    from warhammer40k_core.engine.shooting_phase_start_hooks import ShootingPhaseStartHookBinding
    from warhammer40k_core.engine.turn_end_hooks import TurnEndHookBinding


@dataclass(frozen=True, slots=True)
class DescriptorPin:
    datasheet_id: str
    descriptor_sha256: str
    source_id: str

    def matches(self, descriptor: DatasheetAbilityDescriptor) -> bool:
        encoded = json.dumps(
            descriptor.to_payload(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return (
            descriptor.source_id == self.source_id
            and sha256(encoded).hexdigest() == self.descriptor_sha256
        )


@dataclass(frozen=True, slots=True)
class ReviewedHookBinding(DescriptorPin):
    binding: Callable[
        [], FightUnitSelectedGrantBinding | ShootingPhaseStartHookBinding | TurnEndHookBinding
    ]
    continuation: Callable[[], MortalWoundFeelNoPainContinuationHookBinding] | None
    hit_modifier: Callable[[], HitRollModifierBinding] | None


@dataclass(frozen=True, slots=True)
class ReviewedWeaponBinding(DescriptorPin):
    binding: WeaponProfileModifierBinding


@dataclass(frozen=True, slots=True)
class ReviewedDamageBinding(DescriptorPin):
    source_package_id: str
    provider: Provider


@dataclass(frozen=True, slots=True)
class ReviewedDescriptorBinding(DescriptorPin):
    binding: Callable[
        [],
        TurnEndHookBinding
        | EnhancementDiceOverrideBinding
        | UnitCharacteristicModifierBinding
        | WoundRollModifierBinding,
    ]


@dataclass(frozen=True, slots=True)
class CatalogDescriptorConsumptionRecord:
    ability_id: str
    source_kind: CatalogAbilitySourceKind
    semantic_categories: tuple[str, ...]
    runtime_consumer_ids: tuple[str, ...]
    reviewed: DescriptorPin | None = None

    def __post_init__(self) -> None:
        if type(self.ability_id) is not str or not self.ability_id.strip():
            raise GameLifecycleError("Descriptor consumption ability_id must be a string.")
        if type(self.source_kind) is not CatalogAbilitySourceKind:
            raise GameLifecycleError("Descriptor consumption source_kind must be catalog data.")
        object.__setattr__(
            self,
            "semantic_categories",
            _validated_text_tuple("semantic_categories", self.semantic_categories),
        )
        object.__setattr__(
            self,
            "runtime_consumer_ids",
            _validated_text_tuple("runtime_consumer_ids", self.runtime_consumer_ids),
        )

    @property
    def identity(self) -> tuple[CatalogAbilitySourceKind, str]:
        return self.source_kind, self.ability_id


def catalog_descriptor_consumption_for(
    descriptor: DatasheetAbilityDescriptor,
) -> CatalogDescriptorConsumptionRecord | None:
    if type(descriptor) is not DatasheetAbilityDescriptor:
        raise GameLifecycleError("Descriptor consumption lookup requires catalog data.")
    records = _default_records()
    matches = tuple(
        record
        for record in records
        if record.identity == (descriptor.source_kind, descriptor.ability_id)
    )
    if len(matches) > 1:
        raise GameLifecycleError("Descriptor consumption registry contains duplicate identities.")
    if not matches:
        return None
    (record,) = matches
    if record.reviewed is not None and not record.reviewed.matches(descriptor):
        return None
    return record


def reviewed_descriptor_consumers() -> tuple[CatalogDescriptorConsumptionRecord, ...]:
    return tuple(
        record
        for record in _default_records()
        if isinstance(
            record.reviewed,
            (
                ReviewedDescriptorBinding,
                ReviewedDamageBinding,
                ReviewedHookBinding,
                ReviewedWeaponBinding,
            ),
        )
    )


def catalog_descriptor_registered_runtime_consumer_ids() -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                consumer_id
                for record in _default_records()
                for consumer_id in record.runtime_consumer_ids
            }
        )
    )


def _default_records() -> tuple[CatalogDescriptorConsumptionRecord, ...]:
    from warhammer40k_core.engine.core_descriptor_consumption import (
        core_descriptor_consumption_records,
    )
    from warhammer40k_core.engine.faction_content.descriptor_consumption import (
        faction_descriptor_consumption_records,
    )

    records = (*core_descriptor_consumption_records(), *faction_descriptor_consumption_records())
    identities = tuple(record.identity for record in records)
    if len(identities) != len(set(identities)):
        raise GameLifecycleError("Descriptor consumption registry identities must be unique.")
    return tuple(sorted(records, key=lambda record: (record.source_kind.value, record.ability_id)))


def _validated_text_tuple(field_name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    if type(values) is not tuple or not values:
        raise GameLifecycleError(f"Descriptor consumption {field_name} must be a tuple.")
    validated: list[str] = []
    seen: set[str] = set()
    for value in values:
        if type(value) is not str or not value.strip():
            raise GameLifecycleError(f"Descriptor consumption {field_name} values must be strings.")
        if value in seen:
            raise GameLifecycleError(
                f"Descriptor consumption {field_name} must not contain duplicates."
            )
        seen.add(value)
        validated.append(value)
    return tuple(validated)
