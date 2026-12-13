"""Reviewed 9 December Core errata. Prior transcriptions remain historical evidence."""

from __future__ import annotations

import hashlib
import math
from typing import Final

import msgspec

from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)


class MovementAbilityDescriptor(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    descriptor_id: str
    source_rule_id: str
    ability_ids: tuple[str, ...]
    activation_keyword: str
    movement_modes: tuple[str, ...]
    model_transit_excluded_keywords: tuple[str, ...]
    horizontal_terrain_transit_height_inches: float
    optional_move_keywords: tuple[str, ...]
    completion_roll_expression: str
    mortal_wound_trigger: int
    mortal_wound_die_sides: int
    runtime_consumer_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.descriptor_id or not self.source_rule_id or not self.activation_keyword:
            raise ValueError("Movement ability requires source, descriptor and keyword identity.")
        for values in (
            self.ability_ids,
            self.movement_modes,
            self.model_transit_excluded_keywords,
            self.optional_move_keywords,
        ):
            if not values or len(set(values)) != len(values) or any(not value for value in values):
                raise ValueError("Movement ability inventories must be nonempty and unique.")
        if (
            not math.isfinite(self.horizontal_terrain_transit_height_inches)
            or self.horizontal_terrain_transit_height_inches < 0
        ):
            raise ValueError("Movement ability terrain height must be finite and nonnegative.")
        if (
            self.completion_roll_expression != "D6"
            or self.mortal_wound_trigger != 1
            or self.mortal_wound_die_sides != 3
            or not self.runtime_consumer_ids
        ):
            raise ValueError("Movement ability requires supported completion dice semantics.")


class PlacementPolicy(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    source_rule_id: str
    setup_distance_inches: int
    preferred_distance_inches: int
    prefers_unengaged: bool
    allows_engaged_when_unengaged_impossible: bool
    destroys_only_unplaceable_models: bool


class Errata(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    version: str
    published: str
    source_url: str
    observed_utc: str
    source_sha256: str
    core_rules_sha256: str
    section_anchors: dict[str, str]
    placement: PlacementPolicy
    movement: MovementAbilityDescriptor


def validate_errata(raw: bytes) -> Errata:
    if hashlib.sha256(raw).hexdigest() != EXPECTED_SHA256:
        raise SourcePackageArtifactError("December Core errata differ from the reviewed pin.")
    return msgspec.json.decode(raw, type=Errata)


EXPECTED_SHA256: Final = "dc750550178f7b40a1796bb6f227f7bb6dbfd97155fbd209eebddc9905063b18"
if __package__ is None:
    raise SourcePackageArtifactError("December Core errata require their source package.")
ERRATA: Final = validate_errata(
    package_artifact_bytes(__package__, "core_december_errata_2026.json")
)
PLACEMENT_POLICY: Final = ERRATA.placement


def movement_abilities() -> tuple[MovementAbilityDescriptor, ...]:
    return (ERRATA.movement,)
