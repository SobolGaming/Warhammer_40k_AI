from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.ruleset import RulesetEdition, RulesetError, ruleset_edition_from_token
from warhammer40k_core.core.ruleset_descriptor import (
    MovementMode,
    RulesetDescriptor,
    RulesetDescriptorError,
    TerrainFeatureKind,
    TerrainMovementPolicy,
    TerrainMovementPolicyPayload,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilityHandlerRegistry,
    movement_capability_flags_from_index,
)
from warhammer40k_core.engine.ability_catalog import eleventh_edition_ability_index
from warhammer40k_core.engine.battlefield_state import (
    ModelDisplacementKind,
    model_displacement_kind_from_token,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    CatalogMovementTransitPermission,
    catalog_movement_transit_permissions_for_model,
)
from warhammer40k_core.engine.effects import PersistingEffect
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.unit_rule_effects import (
    MovementModelTransitPermission,
    movement_model_transit_permissions_from_effects,
    movement_transit_through_terrain_features_allowed,
)
from warhammer40k_core.geometry.pathing import (
    PathValidationContext,
    PathWitness,
    TerrainPathLegalityContext,
)
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition, TerrainVolume
from warhammer40k_core.geometry.volume import Model


class MovementLegalityError(ValueError):
    """Raised when movement legality inputs violate CORE V2 invariants."""


class MovementLegalityStatus(StrEnum):
    LEGAL = "legal"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"


_DESCRIPTOR_ONLY_RUINS_WALL_KEYWORDS = frozenset(("MOBILE",))


class MovementCapabilitySetPayload(TypedDict):
    ruleset_descriptor_hash: str
    keywords: list[str]
    has_fly: bool
    is_titanic: bool
    is_infantry: bool
    is_beast: bool
    is_vehicle: bool
    is_monster: bool
    is_walker: bool
    is_aircraft: bool
    is_hover: bool
    can_traverse_ruins_walls: bool
    can_move_through_models: bool
    can_move_through_friendly_models: bool
    can_move_through_enemy_models: bool
    can_move_through_terrain: bool
    horizontal_terrain_feature_transit: bool
    nonlevel_terrain_feature_transit: NotRequired[bool]
    can_transit_all_terrain: bool
    can_transit_enemy_engagement_range: bool
    ignores_vertical_distance: bool
    blocks_friendly_vehicle_monster_pass_through: bool
    can_move_over_friendly_vehicle_monster_models: bool
    terrain_as_if_absent_height_inches: float | None
    horizontal_terrain_transit_height_inches: float | None
    friendly_model_transit_blocker_keywords: list[str]
    enemy_model_transit_blocker_keywords: list[str]
    desperate_escape_tests_auto_passed: bool


class EngagementMovementPolicyPayload(TypedDict):
    ruleset_descriptor_hash: str
    ruleset_edition: str
    movement_mode: str
    horizontal_inches: float
    vertical_inches: float
    may_transit_enemy_engagement: bool
    may_end_in_enemy_engagement: bool
    requires_charge_target: bool


class MovementLegalityContextPayload(TypedDict):
    ruleset_descriptor_hash: str
    movement_phase_action: str | None
    displacement_kind: str
    movement_mode: str
    capabilities: MovementCapabilitySetPayload
    engagement_policy: EngagementMovementPolicyPayload
    terrain_movement_policy: TerrainMovementPolicyPayload


class MovementLegalityResultPayload(TypedDict):
    status: str
    violation_code: str | None
    message: str | None


_FLY_TRANSIT_MOVEMENT_MODES = frozenset(
    {
        MovementMode.NORMAL,
        MovementMode.ADVANCE,
        MovementMode.FALL_BACK,
        MovementMode.CHARGE,
        MovementMode.FLY_TAKE_TO_SKIES,
    }
)

_VEHICLE_MONSTER_ENEMY_TRANSIT_MOVEMENT_MODES = frozenset(
    {
        MovementMode.NORMAL,
        MovementMode.ADVANCE,
    }
)

_MOVEMENT_TRANSIT_PERMISSION_MODES = frozenset(
    {
        MovementMode.NORMAL,
        MovementMode.ADVANCE,
        MovementMode.FALL_BACK,
        MovementMode.CHARGE,
    }
)


@dataclass(frozen=True, slots=True)
class MovementCapabilitySet:
    ruleset_descriptor_hash: str
    keywords: tuple[str, ...]
    has_fly: bool
    is_titanic: bool
    is_infantry: bool
    is_beast: bool
    is_vehicle: bool
    is_monster: bool
    is_walker: bool
    is_aircraft: bool
    is_hover: bool
    can_traverse_ruins_walls: bool
    can_move_through_models: bool
    can_move_through_friendly_models: bool
    can_move_through_enemy_models: bool
    can_move_through_terrain: bool
    can_transit_all_terrain: bool
    can_transit_enemy_engagement_range: bool
    ignores_vertical_distance: bool
    blocks_friendly_vehicle_monster_pass_through: bool
    can_move_over_friendly_vehicle_monster_models: bool
    terrain_as_if_absent_height_inches: float | None
    horizontal_terrain_transit_height_inches: float | None = None
    friendly_model_transit_blocker_keywords: tuple[str, ...] = ()
    enemy_model_transit_blocker_keywords: tuple[str, ...] = ()
    desperate_escape_tests_auto_passed: bool = False
    horizontal_terrain_feature_transit: bool = False
    nonlevel_terrain_feature_transit: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "ruleset_descriptor_hash",
            _validate_identifier(
                "MovementCapabilitySet ruleset_descriptor_hash",
                self.ruleset_descriptor_hash,
            ),
        )
        object.__setattr__(
            self,
            "keywords",
            _validate_keyword_tuple("MovementCapabilitySet keywords", self.keywords),
        )
        for field_name, value in (
            ("has_fly", self.has_fly),
            ("is_titanic", self.is_titanic),
            ("is_infantry", self.is_infantry),
            ("is_beast", self.is_beast),
            ("is_vehicle", self.is_vehicle),
            ("is_monster", self.is_monster),
            ("is_walker", self.is_walker),
            ("is_aircraft", self.is_aircraft),
            ("is_hover", self.is_hover),
            ("can_traverse_ruins_walls", self.can_traverse_ruins_walls),
            ("can_move_through_models", self.can_move_through_models),
            ("can_move_through_friendly_models", self.can_move_through_friendly_models),
            ("can_move_through_enemy_models", self.can_move_through_enemy_models),
            ("can_move_through_terrain", self.can_move_through_terrain),
            ("horizontal_terrain_feature_transit", self.horizontal_terrain_feature_transit),
            ("nonlevel_terrain_feature_transit", self.nonlevel_terrain_feature_transit),
            ("can_transit_all_terrain", self.can_transit_all_terrain),
            (
                "can_transit_enemy_engagement_range",
                self.can_transit_enemy_engagement_range,
            ),
            ("ignores_vertical_distance", self.ignores_vertical_distance),
            (
                "blocks_friendly_vehicle_monster_pass_through",
                self.blocks_friendly_vehicle_monster_pass_through,
            ),
            (
                "can_move_over_friendly_vehicle_monster_models",
                self.can_move_over_friendly_vehicle_monster_models,
            ),
            ("desperate_escape_tests_auto_passed", self.desperate_escape_tests_auto_passed),
        ):
            _validate_bool(f"MovementCapabilitySet {field_name}", value)
        object.__setattr__(
            self,
            "terrain_as_if_absent_height_inches",
            _validate_optional_non_negative_number(
                "MovementCapabilitySet terrain_as_if_absent_height_inches",
                self.terrain_as_if_absent_height_inches,
            ),
        )
        object.__setattr__(
            self,
            "horizontal_terrain_transit_height_inches",
            _validate_optional_non_negative_number(
                "MovementCapabilitySet horizontal_terrain_transit_height_inches",
                self.horizontal_terrain_transit_height_inches,
            ),
        )
        object.__setattr__(
            self,
            "friendly_model_transit_blocker_keywords",
            _validate_keyword_selector_tuple(
                "MovementCapabilitySet friendly_model_transit_blocker_keywords",
                self.friendly_model_transit_blocker_keywords,
            ),
        )
        object.__setattr__(
            self,
            "enemy_model_transit_blocker_keywords",
            _validate_keyword_selector_tuple(
                "MovementCapabilitySet enemy_model_transit_blocker_keywords",
                self.enemy_model_transit_blocker_keywords,
            ),
        )

    @classmethod
    def from_keywords(
        cls,
        keywords: tuple[str, ...],
        *,
        ruleset_descriptor: object,
        ability_index: AbilityCatalogIndex | None = None,
        ability_registry: AbilityHandlerRegistry | None = None,
        movement_mode: object | None = None,
        displacement_kind: ModelDisplacementKind | None = None,
        unit: UnitInstance | None = None,
        model_instance_id: str | None = None,
        current_model_instance_ids: tuple[str, ...] = (),
        unit_persisting_effects: tuple[PersistingEffect, ...] = (),
        owner_player_id: str | None = None,
        ignores_vertical_distance_override: bool = False,
        take_to_the_skies: bool = False,
    ) -> Self:
        descriptor = _validate_ruleset_descriptor(ruleset_descriptor)
        normalized_keywords = _validate_keyword_tuple(
            "MovementCapabilitySet keywords",
            keywords,
        )
        from warhammer40k_core.engine.move_ability_choices import descriptors_for_move

        if displacement_kind is not None:
            displacement_kind = model_displacement_kind_from_token(displacement_kind)
        # Core 24.32 and 24.35. Scout and Surge reuse Normal path geometry
        # without gaining the abilities of a Normal move.
        move_abilities = (
            ()
            if displacement_kind
            in (ModelDisplacementKind.SCOUT_MOVE, ModelDisplacementKind.SURGE_MOVE)
            else descriptors_for_move(
                normalized_keywords,
                "" if movement_mode is None else movement_mode_from_token(movement_mode).value,
            )
        )
        intrinsic_blockers = tuple(
            sorted(
                {
                    keyword
                    for ability in move_abilities
                    for keyword in ability.model_transit_excluded_keywords
                }
            )
        )
        resolved_ability_index = (
            eleventh_edition_ability_index() if ability_index is None else ability_index
        )
        flags = set(
            movement_capability_flags_from_index(
                index=resolved_ability_index,
                keywords=tuple(value.strip().upper() for value in keywords),
                name_keywords=(
                    ()
                    if unit is None
                    else tuple(
                        name
                        for name in (
                            unit.own_model_by_id(model_instance_id).datasheet_name_keywords
                            if model_instance_id is not None
                            else unit.datasheet_name_keywords
                        )
                        if name in keywords
                    )
                ),
                registry=ability_registry,
            )
        )
        catalog_permissions = _catalog_movement_transit_permissions(
            ability_index=resolved_ability_index,
            unit=unit,
            model_instance_id=model_instance_id,
            current_model_instance_ids=current_model_instance_ids,
            movement_mode=movement_mode,
        )
        terrain_transit_permission = _unit_effect_terrain_transit_permission(
            effects=unit_persisting_effects,
            owner_player_id=owner_player_id,
            movement_mode=movement_mode,
            unit_keywords=normalized_keywords,
        )
        nonlevel_terrain_transit_permission = _unit_effect_terrain_transit_permission(
            effects=unit_persisting_effects,
            owner_player_id=owner_player_id,
            movement_mode=movement_mode,
            unit_keywords=normalized_keywords,
            nonlevel=True,
        )
        friendly_model_effect_permissions = _unit_effect_model_transit_permissions(
            effects=unit_persisting_effects,
            owner_player_id=owner_player_id,
            movement_mode=movement_mode,
            model_allegiance="friendly",
        )
        enemy_model_effect_permissions = _unit_effect_model_transit_permissions(
            effects=unit_persisting_effects,
            owner_player_id=owner_player_id,
            movement_mode=movement_mode,
            model_allegiance="enemy",
        )
        has_fly = (
            "FLY" in unit.own_model_by_id(model_instance_id).keywords
            if unit is not None and model_instance_id is not None
            else "has_fly" in flags
        )
        if type(take_to_the_skies) is not bool:
            raise MovementLegalityError("Take to the Skies selection must be a bool.")
        flight_selected = take_to_the_skies or movement_mode is MovementMode.FLY_TAKE_TO_SKIES
        if flight_selected and (
            not descriptor.fly_policy.take_to_the_skies_supported
            or not _fly_transit_applies_for_mode(movement_mode)
        ):
            raise MovementLegalityError("Take to the Skies is unavailable for this move.")
        flying = has_fly and flight_selected
        is_titanic = "is_titanic" in flags
        is_infantry = "is_infantry" in flags
        is_beast = "is_beast" in flags
        # Core 17.01 grants transit to physical models, not their keyword union.
        model_keywords = (
            unit.own_model_by_id(model_instance_id).keywords
            if unit is not None and model_instance_id is not None
            else normalized_keywords
        )
        is_vehicle = "is_vehicle" in flags and "VEHICLE" in model_keywords
        is_monster = "is_monster" in flags and "MONSTER" in model_keywords
        can_traverse_ruins_walls = (
            "can_traverse_ruins_walls" in flags
            or _keywords_allow_ruins_wall_traversal(
                descriptor=descriptor,
                keywords=normalized_keywords,
            )
        )
        fly_moves_through_models = (
            flying
            and descriptor.fly_policy.may_move_through_models
            and _fly_transit_applies_for_mode(movement_mode)
        )
        catalog_friendly_model_permissions = _catalog_model_transit_permissions(
            catalog_permissions,
            model_allegiance="friendly",
        )
        catalog_enemy_model_permissions = _catalog_model_transit_permissions(
            catalog_permissions,
            model_allegiance="enemy",
        )
        can_move_through_friendly_models = bool(
            fly_moves_through_models
            or catalog_friendly_model_permissions
            or friendly_model_effect_permissions
            or move_abilities
        )
        can_move_through_enemy_models = bool(
            fly_moves_through_models
            or catalog_enemy_model_permissions
            or enemy_model_effect_permissions
            or move_abilities
        )
        can_move_through_models = can_move_through_friendly_models or can_move_through_enemy_models
        can_move_through_terrain = (
            can_traverse_ruins_walls
            or (flying and descriptor.fly_policy.may_move_through_terrain)
            or terrain_transit_permission
            or nonlevel_terrain_transit_permission
            or _catalog_terrain_transit_allowed(catalog_permissions)
        )
        can_transit_enemy_engagement_range = _catalog_transits_enemy_engagement(
            catalog_enemy_model_permissions
        ) or _effect_transits_enemy_engagement(enemy_model_effect_permissions)
        desperate_escape_tests_auto_passed = _catalog_desperate_escape_auto_passed(
            catalog_enemy_model_permissions
        ) or _effect_desperate_escape_auto_passed(enemy_model_effect_permissions)
        if type(ignores_vertical_distance_override) is not bool:
            raise MovementLegalityError(
                "MovementCapabilitySet ignores_vertical_distance_override must be a bool."
            )
        ignores_vertical_distance = bool(
            ignores_vertical_distance_override
            or (flying and descriptor.fly_policy.ignores_vertical_distance)
            or _catalog_ignores_vertical_distance(catalog_permissions)
        )
        return cls(
            ruleset_descriptor_hash=descriptor.descriptor_hash,
            keywords=normalized_keywords,
            has_fly=has_fly,
            is_titanic=is_titanic,
            is_infantry=is_infantry,
            is_beast=is_beast,
            is_vehicle=is_vehicle,
            is_monster=is_monster,
            is_walker="is_walker" in flags,
            is_aircraft="is_aircraft" in flags,
            is_hover="is_hover" in flags,
            can_traverse_ruins_walls=can_traverse_ruins_walls,
            can_move_through_models=can_move_through_models,
            can_move_through_friendly_models=can_move_through_friendly_models,
            can_move_through_enemy_models=can_move_through_enemy_models,
            can_move_through_terrain=can_move_through_terrain,
            horizontal_terrain_feature_transit=(
                terrain_transit_permission or _catalog_terrain_transit_allowed(catalog_permissions)
            ),
            nonlevel_terrain_feature_transit=nonlevel_terrain_transit_permission,
            can_transit_all_terrain=flying and descriptor.fly_policy.may_move_through_terrain,
            can_transit_enemy_engagement_range=can_transit_enemy_engagement_range,
            ignores_vertical_distance=ignores_vertical_distance,
            blocks_friendly_vehicle_monster_pass_through=(
                "blocks_friendly_vehicle_monster_pass_through" in flags
                and (is_vehicle or is_monster)
            ),
            can_move_over_friendly_vehicle_monster_models=(
                # Core 17.01 permits friendly transit for physical MONSTER/VEHICLE models.
                (
                    (is_monster or is_vehicle)
                    and movement_mode in _VEHICLE_MONSTER_ENEMY_TRANSIT_MOVEMENT_MODES
                )
                or bool(move_abilities)
                or _catalog_move_over_friendly_vehicle_monster_allowed(catalog_permissions)
            ),
            terrain_as_if_absent_height_inches=_max_terrain_height(catalog_permissions),
            horizontal_terrain_transit_height_inches=max(
                (ability.horizontal_terrain_transit_height_inches for ability in move_abilities),
                default=None,
            ),
            friendly_model_transit_blocker_keywords=_movement_ability_blocker_keywords(
                existing=_combined_model_transit_blocker_keywords(
                    catalog_friendly_model_permissions,
                    friendly_model_effect_permissions,
                ),
                # Core 24.35 only excludes enemy models with the listed keywords.
                intrinsic=(),
                existing_permission=bool(
                    catalog_friendly_model_permissions or friendly_model_effect_permissions
                ),
                unrestricted_permission=fly_moves_through_models,
                intrinsic_permission=bool(move_abilities),
            ),
            enemy_model_transit_blocker_keywords=_movement_ability_blocker_keywords(
                existing=_combined_model_transit_blocker_keywords(
                    catalog_enemy_model_permissions,
                    enemy_model_effect_permissions,
                ),
                intrinsic=intrinsic_blockers,
                existing_permission=bool(
                    catalog_enemy_model_permissions or enemy_model_effect_permissions
                ),
                unrestricted_permission=fly_moves_through_models,
                intrinsic_permission=bool(move_abilities),
            ),
            desperate_escape_tests_auto_passed=desperate_escape_tests_auto_passed,
        )

    def to_payload(self) -> MovementCapabilitySetPayload:
        payload: MovementCapabilitySetPayload = {
            "ruleset_descriptor_hash": self.ruleset_descriptor_hash,
            "keywords": list(self.keywords),
            "has_fly": self.has_fly,
            "is_titanic": self.is_titanic,
            "is_infantry": self.is_infantry,
            "is_beast": self.is_beast,
            "is_vehicle": self.is_vehicle,
            "is_monster": self.is_monster,
            "is_walker": self.is_walker,
            "is_aircraft": self.is_aircraft,
            "is_hover": self.is_hover,
            "can_traverse_ruins_walls": self.can_traverse_ruins_walls,
            "can_move_through_models": self.can_move_through_models,
            "can_move_through_friendly_models": self.can_move_through_friendly_models,
            "can_move_through_enemy_models": self.can_move_through_enemy_models,
            "can_move_through_terrain": self.can_move_through_terrain,
            "horizontal_terrain_feature_transit": self.horizontal_terrain_feature_transit,
            "can_transit_all_terrain": self.can_transit_all_terrain,
            "can_transit_enemy_engagement_range": self.can_transit_enemy_engagement_range,
            "ignores_vertical_distance": self.ignores_vertical_distance,
            "blocks_friendly_vehicle_monster_pass_through": (
                self.blocks_friendly_vehicle_monster_pass_through
            ),
            "can_move_over_friendly_vehicle_monster_models": (
                self.can_move_over_friendly_vehicle_monster_models
            ),
            "terrain_as_if_absent_height_inches": self.terrain_as_if_absent_height_inches,
            "horizontal_terrain_transit_height_inches": (
                self.horizontal_terrain_transit_height_inches
            ),
            "friendly_model_transit_blocker_keywords": list(
                self.friendly_model_transit_blocker_keywords
            ),
            "enemy_model_transit_blocker_keywords": list(self.enemy_model_transit_blocker_keywords),
            "desperate_escape_tests_auto_passed": self.desperate_escape_tests_auto_passed,
        }
        if self.nonlevel_terrain_feature_transit:
            payload["nonlevel_terrain_feature_transit"] = True
        return payload

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        if not isinstance(payload, dict):
            raise MovementLegalityError("MovementCapabilitySet payload must be a mapping.")
        raw_payload = cast(MovementCapabilitySetPayload, payload)
        return cls(
            ruleset_descriptor_hash=raw_payload["ruleset_descriptor_hash"],
            keywords=tuple(raw_payload["keywords"]),
            has_fly=raw_payload["has_fly"],
            is_titanic=raw_payload["is_titanic"],
            is_infantry=raw_payload["is_infantry"],
            is_beast=raw_payload["is_beast"],
            is_vehicle=raw_payload["is_vehicle"],
            is_monster=raw_payload["is_monster"],
            is_walker=raw_payload["is_walker"],
            is_aircraft=raw_payload["is_aircraft"],
            is_hover=raw_payload["is_hover"],
            can_traverse_ruins_walls=raw_payload["can_traverse_ruins_walls"],
            can_move_through_models=raw_payload["can_move_through_models"],
            can_move_through_friendly_models=raw_payload["can_move_through_friendly_models"],
            can_move_through_enemy_models=raw_payload["can_move_through_enemy_models"],
            can_move_through_terrain=raw_payload["can_move_through_terrain"],
            horizontal_terrain_feature_transit=raw_payload["horizontal_terrain_feature_transit"],
            nonlevel_terrain_feature_transit=raw_payload.get(
                "nonlevel_terrain_feature_transit", False
            ),
            can_transit_all_terrain=raw_payload["can_transit_all_terrain"],
            can_transit_enemy_engagement_range=raw_payload["can_transit_enemy_engagement_range"],
            ignores_vertical_distance=raw_payload["ignores_vertical_distance"],
            blocks_friendly_vehicle_monster_pass_through=raw_payload[
                "blocks_friendly_vehicle_monster_pass_through"
            ],
            can_move_over_friendly_vehicle_monster_models=raw_payload[
                "can_move_over_friendly_vehicle_monster_models"
            ],
            terrain_as_if_absent_height_inches=raw_payload["terrain_as_if_absent_height_inches"],
            horizontal_terrain_transit_height_inches=raw_payload[
                "horizontal_terrain_transit_height_inches"
            ],
            friendly_model_transit_blocker_keywords=tuple(
                raw_payload["friendly_model_transit_blocker_keywords"]
            ),
            enemy_model_transit_blocker_keywords=tuple(
                raw_payload["enemy_model_transit_blocker_keywords"]
            ),
            desperate_escape_tests_auto_passed=raw_payload["desperate_escape_tests_auto_passed"],
        )


@dataclass(frozen=True, slots=True)
class EngagementMovementPolicy:
    ruleset_descriptor_hash: str
    ruleset_edition: RulesetEdition
    movement_mode: MovementMode
    horizontal_inches: float
    vertical_inches: float
    may_transit_enemy_engagement: bool
    may_end_in_enemy_engagement: bool
    requires_charge_target: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "ruleset_descriptor_hash",
            _validate_identifier(
                "EngagementMovementPolicy ruleset_descriptor_hash",
                self.ruleset_descriptor_hash,
            ),
        )
        if type(self.ruleset_edition) is not RulesetEdition:
            raise MovementLegalityError(
                "EngagementMovementPolicy ruleset_edition must be a RulesetEdition."
            )
        object.__setattr__(self, "movement_mode", movement_mode_from_token(self.movement_mode))
        object.__setattr__(
            self,
            "horizontal_inches",
            _validate_non_negative_number(
                "EngagementMovementPolicy horizontal_inches",
                self.horizontal_inches,
            ),
        )
        object.__setattr__(
            self,
            "vertical_inches",
            _validate_non_negative_number(
                "EngagementMovementPolicy vertical_inches",
                self.vertical_inches,
            ),
        )
        _validate_bool(
            "EngagementMovementPolicy may_transit_enemy_engagement",
            self.may_transit_enemy_engagement,
        )
        _validate_bool(
            "EngagementMovementPolicy may_end_in_enemy_engagement",
            self.may_end_in_enemy_engagement,
        )
        _validate_bool(
            "EngagementMovementPolicy requires_charge_target", self.requires_charge_target
        )

    @classmethod
    def from_ruleset_descriptor(
        cls,
        ruleset_descriptor: object,
        *,
        movement_mode: object,
    ) -> Self:
        descriptor = _validate_ruleset_descriptor(ruleset_descriptor)
        mode = movement_mode_from_token(movement_mode)
        try:
            movement_policy = descriptor.movement_policy.policy_for_mode(mode)
        except RulesetDescriptorError as exc:
            raise MovementLegalityError(
                f"RulesetDescriptor does not define movement legality for {mode.value}."
            ) from exc
        return cls(
            ruleset_descriptor_hash=descriptor.descriptor_hash,
            ruleset_edition=descriptor.ruleset_id.edition,
            movement_mode=mode,
            horizontal_inches=descriptor.engagement_policy.horizontal_inches,
            vertical_inches=descriptor.engagement_policy.vertical_inches,
            may_transit_enemy_engagement=movement_policy.may_transit_enemy_engagement,
            may_end_in_enemy_engagement=movement_policy.may_end_in_enemy_engagement,
            requires_charge_target=movement_policy.requires_charge_target,
        )

    def enemy_engagement_at(
        self,
        *,
        horizontal_inches: object,
        vertical_inches: object,
    ) -> bool:
        horizontal = _validate_non_negative_number(
            "EngagementMovementPolicy horizontal distance",
            horizontal_inches,
        )
        vertical = _validate_non_negative_number(
            "EngagementMovementPolicy vertical distance",
            vertical_inches,
        )
        return horizontal <= self.horizontal_inches and vertical <= self.vertical_inches

    def to_payload(self) -> EngagementMovementPolicyPayload:
        return {
            "ruleset_descriptor_hash": self.ruleset_descriptor_hash,
            "ruleset_edition": self.ruleset_edition.value,
            "movement_mode": self.movement_mode.value,
            "horizontal_inches": self.horizontal_inches,
            "vertical_inches": self.vertical_inches,
            "may_transit_enemy_engagement": self.may_transit_enemy_engagement,
            "may_end_in_enemy_engagement": self.may_end_in_enemy_engagement,
            "requires_charge_target": self.requires_charge_target,
        }

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        if not isinstance(payload, dict):
            raise MovementLegalityError("EngagementMovementPolicy payload must be a mapping.")
        raw_payload = cast(EngagementMovementPolicyPayload, payload)
        return cls(
            ruleset_descriptor_hash=raw_payload["ruleset_descriptor_hash"],
            ruleset_edition=ruleset_edition_from_token_for_movement_legality(
                raw_payload["ruleset_edition"]
            ),
            movement_mode=movement_mode_from_token(raw_payload["movement_mode"]),
            horizontal_inches=raw_payload["horizontal_inches"],
            vertical_inches=raw_payload["vertical_inches"],
            may_transit_enemy_engagement=raw_payload["may_transit_enemy_engagement"],
            may_end_in_enemy_engagement=raw_payload["may_end_in_enemy_engagement"],
            requires_charge_target=raw_payload["requires_charge_target"],
        )


@dataclass(frozen=True, slots=True)
class MovementLegalityContext:
    ruleset_descriptor_hash: str
    movement_phase_action: str | None
    displacement_kind: ModelDisplacementKind
    movement_mode: MovementMode
    capabilities: MovementCapabilitySet
    engagement_policy: EngagementMovementPolicy
    terrain_movement_policy: TerrainMovementPolicy

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "ruleset_descriptor_hash",
            _validate_identifier(
                "MovementLegalityContext ruleset_descriptor_hash",
                self.ruleset_descriptor_hash,
            ),
        )
        object.__setattr__(
            self,
            "movement_phase_action",
            _validate_optional_movement_phase_action(self.movement_phase_action),
        )
        object.__setattr__(
            self,
            "displacement_kind",
            model_displacement_kind_from_token(self.displacement_kind),
        )
        object.__setattr__(self, "movement_mode", movement_mode_from_token(self.movement_mode))
        if type(self.capabilities) is not MovementCapabilitySet:
            raise MovementLegalityError(
                "MovementLegalityContext capabilities must be a MovementCapabilitySet."
            )
        if type(self.engagement_policy) is not EngagementMovementPolicy:
            raise MovementLegalityError(
                "MovementLegalityContext engagement_policy must be an EngagementMovementPolicy."
            )
        if type(self.terrain_movement_policy) is not TerrainMovementPolicy:
            raise MovementLegalityError(
                "MovementLegalityContext terrain_movement_policy must be a TerrainMovementPolicy."
            )
        if self.capabilities.ruleset_descriptor_hash != self.ruleset_descriptor_hash:
            raise MovementLegalityError(
                "MovementLegalityContext capabilities must match ruleset_descriptor_hash."
            )
        if self.engagement_policy.ruleset_descriptor_hash != self.ruleset_descriptor_hash:
            raise MovementLegalityError(
                "MovementLegalityContext engagement_policy must match ruleset_descriptor_hash."
            )
        if self.engagement_policy.movement_mode is not self.movement_mode:
            raise MovementLegalityError(
                "MovementLegalityContext engagement_policy must match movement_mode."
            )

    @classmethod
    def from_keywords(
        cls,
        *,
        keywords: tuple[str, ...],
        ruleset_descriptor: object,
        movement_mode: object,
        movement_phase_action: str | None,
        displacement_kind: object,
        ability_index: AbilityCatalogIndex | None = None,
        ability_registry: AbilityHandlerRegistry | None = None,
        unit: UnitInstance | None = None,
        model_instance_id: str | None = None,
        current_model_instance_ids: tuple[str, ...] = (),
        unit_persisting_effects: tuple[PersistingEffect, ...] = (),
        owner_player_id: str | None = None,
        ignores_vertical_distance_override: bool = False,
        take_to_the_skies: bool = False,
    ) -> Self:
        descriptor = _validate_ruleset_descriptor(ruleset_descriptor)
        mode = movement_mode_from_token(movement_mode)
        return cls(
            ruleset_descriptor_hash=descriptor.descriptor_hash,
            movement_phase_action=_validate_optional_movement_phase_action(movement_phase_action),
            displacement_kind=model_displacement_kind_from_token(displacement_kind),
            movement_mode=mode,
            capabilities=MovementCapabilitySet.from_keywords(
                keywords,
                ruleset_descriptor=descriptor,
                ability_index=ability_index,
                ability_registry=ability_registry,
                movement_mode=mode,
                displacement_kind=model_displacement_kind_from_token(displacement_kind),
                unit=unit,
                model_instance_id=model_instance_id,
                current_model_instance_ids=current_model_instance_ids,
                unit_persisting_effects=unit_persisting_effects,
                owner_player_id=owner_player_id,
                ignores_vertical_distance_override=ignores_vertical_distance_override,
                take_to_the_skies=take_to_the_skies,
            ),
            engagement_policy=EngagementMovementPolicy.from_ruleset_descriptor(
                descriptor,
                movement_mode=mode,
            ),
            terrain_movement_policy=descriptor.terrain_movement_policy,
        )

    def validate_end_position_enemy_engagement(
        self,
        *,
        enemy_horizontal_distance_inches: object,
        enemy_vertical_distance_inches: object,
    ) -> MovementLegalityResult:
        if not self.engagement_policy.enemy_engagement_at(
            horizontal_inches=enemy_horizontal_distance_inches,
            vertical_inches=enemy_vertical_distance_inches,
        ):
            return MovementLegalityResult.legal()
        if self.engagement_policy.may_end_in_enemy_engagement:
            return MovementLegalityResult.legal()
        return MovementLegalityResult.invalid(
            violation_code="enemy_engagement_range_end_forbidden",
            message=(
                f"{self.movement_mode.value} cannot end within enemy Engagement Range "
                f"under {self.engagement_policy.ruleset_edition.value} policy."
            ),
        )

    def validate_path_transits_enemy_engagement(
        self,
        *,
        enemy_horizontal_distance_inches: object,
        enemy_vertical_distance_inches: object,
    ) -> MovementLegalityResult:
        if not self.engagement_policy.enemy_engagement_at(
            horizontal_inches=enemy_horizontal_distance_inches,
            vertical_inches=enemy_vertical_distance_inches,
        ):
            return MovementLegalityResult.legal()
        if self.engagement_policy.may_transit_enemy_engagement or self._fly_transit_applies():
            return MovementLegalityResult.legal()
        return MovementLegalityResult.invalid(
            violation_code="enemy_engagement_range_transit_forbidden",
            message=(
                f"{self.movement_mode.value} cannot move through enemy Engagement Range "
                f"under {self.engagement_policy.ruleset_edition.value} policy."
            ),
        )

    def to_path_validation_context(
        self,
        *,
        moving_model: Model,
        witness: PathWitness,
        battlefield_width_inches: float,
        battlefield_depth_inches: float,
        friendly_models: tuple[Model, ...] = (),
        enemy_models: tuple[Model, ...] = (),
        terrain: tuple[TerrainVolume, ...] = (),
        friendly_vehicle_monster_model_ids: tuple[str, ...] = (),
        enemy_vehicle_monster_model_ids: tuple[str, ...] = (),
        friendly_model_transit_blocker_ids: tuple[str, ...] = (),
        enemy_model_transit_blocker_ids: tuple[str, ...] = (),
        aircraft_model_ids: tuple[str, ...] = (),
        sample_interval_inches: float = 0.5,
        movement_distance_budget_inches: float | None = None,
    ) -> PathValidationContext:
        fly_transit_applies = self._fly_transit_applies()
        vehicle_monster_enemy_transit_applies = (
            self.capabilities.is_vehicle or self.capabilities.is_monster
        ) and self.movement_mode in _VEHICLE_MONSTER_ENEMY_TRANSIT_MOVEMENT_MODES
        may_transit_enemy_models = (
            (self.capabilities.can_move_through_enemy_models and fly_transit_applies)
            or self.capabilities.can_move_through_enemy_models
        ) or vehicle_monster_enemy_transit_applies
        may_transit_enemy_engagement = (
            self.engagement_policy.may_transit_enemy_engagement
            or fly_transit_applies
            # A model-limited grant uses the model-scoped transit check in path validation.
            or (
                self.capabilities.can_transit_enemy_engagement_range
                and not enemy_model_transit_blocker_ids
            )
        )
        friendly_vehicle_monster_blockers = friendly_vehicle_monster_model_ids
        if (
            self.capabilities.can_move_through_friendly_models
            or self.capabilities.can_move_over_friendly_vehicle_monster_models
            or not self.capabilities.blocks_friendly_vehicle_monster_pass_through
            # FAQ 9b1c81f5: other move types retain ordinary friendly transit.
            or self.movement_mode not in (MovementMode.NORMAL, MovementMode.ADVANCE)
            or (fly_transit_applies and self.capabilities.can_move_through_friendly_models)
        ):
            friendly_vehicle_monster_blockers = ()
        enemy_vehicle_monster_blockers: tuple[str, ...] = ()
        # An independent grant has its own physical-model exclusions. Applying the
        # default Monster/Vehicle list too would revoke permission under 24.35.
        if (
            vehicle_monster_enemy_transit_applies
            and not self.capabilities.can_move_through_enemy_models
        ):
            enemy_vehicle_monster_blockers = enemy_vehicle_monster_model_ids
        return PathValidationContext(
            moving_model=moving_model,
            witness=witness,
            battlefield_width_inches=battlefield_width_inches,
            battlefield_depth_inches=battlefield_depth_inches,
            friendly_models=friendly_models,
            enemy_models=enemy_models,
            terrain=terrain,
            friendly_vehicle_monster_model_ids=friendly_vehicle_monster_blockers,
            enemy_vehicle_monster_model_ids=enemy_vehicle_monster_blockers,
            friendly_model_transit_blocker_ids=friendly_model_transit_blocker_ids,
            enemy_model_transit_blocker_ids=enemy_model_transit_blocker_ids,
            aircraft_model_ids=aircraft_model_ids,
            may_transit_enemy_models=may_transit_enemy_models,
            may_transit_enemy_engagement=may_transit_enemy_engagement,
            may_end_in_enemy_engagement=self.engagement_policy.may_end_in_enemy_engagement,
            enemy_engagement_horizontal_inches=self.engagement_policy.horizontal_inches,
            enemy_engagement_vertical_inches=self.engagement_policy.vertical_inches,
            sample_interval_inches=sample_interval_inches,
            movement_distance_budget_inches=movement_distance_budget_inches,
            ignores_vertical_distance=self.capabilities.ignores_vertical_distance,
        )

    def to_terrain_path_legality_context(
        self,
        *,
        moving_model: Model,
        witness: PathWitness,
        terrain: tuple[TerrainVolume, ...] = (),
        terrain_features: tuple[TerrainFeatureDefinition, ...] = (),
        contact_footprint_available: bool = True,
        sample_interval_inches: float = 0.5,
    ) -> TerrainPathLegalityContext:
        return TerrainPathLegalityContext(
            moving_model=moving_model,
            witness=witness,
            terrain=terrain,
            terrain_movement_policy=self.terrain_movement_policy,
            terrain_features=terrain_features,
            movement_keywords=self.capabilities.keywords,
            contact_footprint_available=contact_footprint_available,
            can_traverse_ruins_walls=self.capabilities.can_traverse_ruins_walls,
            can_move_through_terrain=self.capabilities.can_move_through_terrain,
            horizontal_terrain_feature_transit=self.capabilities.horizontal_terrain_feature_transit,
            nonlevel_terrain_feature_transit=self.capabilities.nonlevel_terrain_feature_transit,
            can_transit_all_terrain=self.capabilities.can_transit_all_terrain,
            terrain_as_if_absent_height_inches=(
                self.capabilities.terrain_as_if_absent_height_inches
            ),
            horizontal_terrain_transit_height_inches=self.capabilities.horizontal_terrain_transit_height_inches,
            has_fly=self.capabilities.has_fly,
            sample_interval_inches=sample_interval_inches,
        )

    def _fly_transit_applies(self) -> bool:
        return self.capabilities.has_fly and self.movement_mode in _FLY_TRANSIT_MOVEMENT_MODES

    def to_payload(self) -> MovementLegalityContextPayload:
        return {
            "ruleset_descriptor_hash": self.ruleset_descriptor_hash,
            "movement_phase_action": self.movement_phase_action,
            "displacement_kind": self.displacement_kind.value,
            "movement_mode": self.movement_mode.value,
            "capabilities": self.capabilities.to_payload(),
            "engagement_policy": self.engagement_policy.to_payload(),
            "terrain_movement_policy": self.terrain_movement_policy.to_payload(),
        }

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        if not isinstance(payload, dict):
            raise MovementLegalityError("MovementLegalityContext payload must be a mapping.")
        raw_payload = cast(MovementLegalityContextPayload, payload)
        return cls(
            ruleset_descriptor_hash=raw_payload["ruleset_descriptor_hash"],
            movement_phase_action=raw_payload["movement_phase_action"],
            displacement_kind=model_displacement_kind_from_token(raw_payload["displacement_kind"]),
            movement_mode=movement_mode_from_token(raw_payload["movement_mode"]),
            capabilities=MovementCapabilitySet.from_payload(raw_payload["capabilities"]),
            engagement_policy=EngagementMovementPolicy.from_payload(
                raw_payload["engagement_policy"]
            ),
            terrain_movement_policy=TerrainMovementPolicy.from_payload(
                raw_payload["terrain_movement_policy"]
            ),
        )


@dataclass(frozen=True, slots=True)
class MovementLegalityResult:
    status: MovementLegalityStatus
    violation_code: str | None = None
    message: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "status", movement_legality_status_from_token(self.status))
        object.__setattr__(
            self,
            "violation_code",
            _validate_optional_identifier(
                "MovementLegalityResult violation_code",
                self.violation_code,
            ),
        )
        object.__setattr__(
            self,
            "message",
            _validate_optional_identifier("MovementLegalityResult message", self.message),
        )
        if self.status is MovementLegalityStatus.LEGAL and (
            self.violation_code is not None or self.message is not None
        ):
            raise MovementLegalityError("Legal MovementLegalityResult must not include violations.")
        if self.status is not MovementLegalityStatus.LEGAL and self.violation_code is None:
            raise MovementLegalityError("Invalid movement legality results require violation_code.")

    @classmethod
    def legal(cls) -> Self:
        return cls(status=MovementLegalityStatus.LEGAL)

    @classmethod
    def invalid(cls, *, violation_code: str, message: str) -> Self:
        return cls(
            status=MovementLegalityStatus.INVALID,
            violation_code=violation_code,
            message=message,
        )

    @classmethod
    def unsupported(cls, *, violation_code: str, message: str) -> Self:
        return cls(
            status=MovementLegalityStatus.UNSUPPORTED,
            violation_code=violation_code,
            message=message,
        )

    @property
    def is_legal(self) -> bool:
        return self.status is MovementLegalityStatus.LEGAL

    def to_payload(self) -> MovementLegalityResultPayload:
        return {
            "status": self.status.value,
            "violation_code": self.violation_code,
            "message": self.message,
        }

    @classmethod
    def from_payload(cls, payload: object) -> Self:
        if not isinstance(payload, dict):
            raise MovementLegalityError("MovementLegalityResult payload must be a mapping.")
        raw_payload = cast(MovementLegalityResultPayload, payload)
        return cls(
            status=movement_legality_status_from_token(raw_payload["status"]),
            violation_code=raw_payload["violation_code"],
            message=raw_payload["message"],
        )


def movement_mode_from_token(token: object) -> MovementMode:
    if type(token) is MovementMode:
        return token
    if type(token) is not str:
        raise MovementLegalityError("MovementMode token must be a string.")
    try:
        return MovementMode(token)
    except ValueError as exc:
        raise MovementLegalityError(f"Unsupported MovementMode token: {token}.") from exc


def movement_legality_status_from_token(token: object) -> MovementLegalityStatus:
    if type(token) is MovementLegalityStatus:
        return token
    if type(token) is not str:
        raise MovementLegalityError("MovementLegalityStatus token must be a string.")
    try:
        return MovementLegalityStatus(token)
    except ValueError as exc:
        raise MovementLegalityError(f"Unsupported MovementLegalityStatus token: {token}.") from exc


def ruleset_edition_from_token_for_movement_legality(token: object) -> RulesetEdition:
    try:
        return ruleset_edition_from_token(token)
    except RulesetError as exc:
        raise MovementLegalityError("Unsupported ruleset edition token.") from exc


def _validate_ruleset_descriptor(value: object) -> RulesetDescriptor:
    if type(value) is not RulesetDescriptor:
        raise MovementLegalityError("Movement legality requires an explicit RulesetDescriptor.")
    return value


def _keywords_allow_ruins_wall_traversal(
    *,
    descriptor: RulesetDescriptor,
    keywords: tuple[str, ...],
) -> bool:
    if type(descriptor) is not RulesetDescriptor:
        raise MovementLegalityError("Ruins traversal lookup requires a RulesetDescriptor.")
    normalized_keywords = set(_validate_keyword_tuple("ruins traversal keywords", keywords))
    descriptor_only_keywords = normalized_keywords.intersection(
        _DESCRIPTOR_ONLY_RUINS_WALL_KEYWORDS
    )
    if not descriptor_only_keywords:
        return False
    for feature_policy in descriptor.terrain_movement_policy.feature_policies:
        if feature_policy.terrain_feature_kind is not TerrainFeatureKind.RUINS:
            continue
        allowed = set(feature_policy.through_terrain_allowed_keywords)
        return bool(descriptor_only_keywords.intersection(allowed))
    return False


def _catalog_movement_transit_permissions(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance | None,
    model_instance_id: str | None,
    current_model_instance_ids: tuple[str, ...],
    movement_mode: object | None,
) -> tuple[CatalogMovementTransitPermission, ...]:
    if (
        unit is None
        or model_instance_id is None
        or movement_mode is None
        or not current_model_instance_ids
    ):
        return ()
    mode = movement_mode_from_token(movement_mode)
    if mode not in _MOVEMENT_TRANSIT_PERMISSION_MODES:
        return ()
    return catalog_movement_transit_permissions_for_model(
        ability_index=ability_index,
        unit=unit,
        model_instance_id=model_instance_id,
        current_model_instance_ids=current_model_instance_ids,
        movement_mode=mode.value,
    )


def _unit_effect_terrain_transit_permission(
    *,
    effects: tuple[PersistingEffect, ...],
    owner_player_id: str | None,
    movement_mode: object | None,
    unit_keywords: tuple[str, ...],
    nonlevel: bool = False,
) -> bool:
    if not effects:
        return False
    if owner_player_id is None:
        raise MovementLegalityError("Unit effect terrain transit requires owner_player_id.")
    mode = movement_mode_from_token(movement_mode)
    return movement_transit_through_terrain_features_allowed(
        effects,
        owner_player_id=owner_player_id,
        movement_mode=mode.value,
        unit_keywords=unit_keywords,
        nonlevel=nonlevel,
    )


def _unit_effect_model_transit_permissions(
    *,
    effects: tuple[PersistingEffect, ...],
    owner_player_id: str | None,
    movement_mode: object | None,
    model_allegiance: str,
) -> tuple[MovementModelTransitPermission, ...]:
    if not effects:
        return ()
    if owner_player_id is None:
        raise MovementLegalityError("Unit effect model transit requires owner_player_id.")
    mode = movement_mode_from_token(movement_mode)
    return movement_model_transit_permissions_from_effects(
        effects,
        owner_player_id=owner_player_id,
        movement_mode=mode.value,
        model_allegiance=model_allegiance,
    )


def _catalog_model_transit_permissions(
    permissions: tuple[CatalogMovementTransitPermission, ...],
    *,
    model_allegiance: str,
) -> tuple[CatalogMovementTransitPermission, ...]:
    requested_allegiance = _validate_identifier("model_allegiance", model_allegiance)
    if requested_allegiance not in {"enemy", "friendly"}:
        raise MovementLegalityError("Catalog model transit allegiance is unsupported.")
    return tuple(
        permission
        for permission in _validated_catalog_permissions(permissions)
        if permission.permission == "move_through_models"
        and permission.model_allegiance in {"any", requested_allegiance}
    )


def _catalog_move_over_friendly_vehicle_monster_allowed(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> bool:
    return any(
        permission.permission == "move_over_as_if_not_there"
        for permission in _validated_catalog_permissions(permissions)
    )


def _catalog_terrain_transit_allowed(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> bool:
    return any(
        permission.permission == "move_through_terrain_features" and permission.terrain_features
        for permission in _validated_catalog_permissions(permissions)
    )


def _catalog_ignores_vertical_distance(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> bool:
    return any(
        permission.permission == "ignore_vertical_distance"
        for permission in _validated_catalog_permissions(permissions)
    )


def _catalog_transits_enemy_engagement(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> bool:
    return any(
        permission.enemy_engagement_range_transit
        for permission in _validated_catalog_permissions(permissions)
    )


def _effect_transits_enemy_engagement(
    permissions: tuple[MovementModelTransitPermission, ...],
) -> bool:
    return any(permission.enemy_engagement_range_transit for permission in permissions)


def _catalog_desperate_escape_auto_passed(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> bool:
    return any(
        permission.desperate_escape_tests_auto_passed
        for permission in _validated_catalog_permissions(permissions)
    )


def _effect_desperate_escape_auto_passed(
    permissions: tuple[MovementModelTransitPermission, ...],
) -> bool:
    return any(permission.desperate_escape_tests_auto_passed for permission in permissions)


def _combined_model_transit_blocker_keywords(
    catalog_permissions: tuple[CatalogMovementTransitPermission, ...],
    effect_permissions: tuple[MovementModelTransitPermission, ...],
) -> tuple[str, ...]:
    keywords: set[str] = set()
    for permission in _validated_catalog_permissions(catalog_permissions):
        keywords.update(permission.excluded_model_keyword_any)
    for effect_permission in effect_permissions:
        if type(effect_permission) is not MovementModelTransitPermission:
            raise MovementLegalityError(
                "Movement effect transit permissions must contain model permissions."
            )
        keywords.update(effect_permission.excluded_model_keyword_any)
    return tuple(sorted(keywords))


def _max_terrain_height(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> float | None:
    heights: list[float] = []
    for permission in _validated_catalog_permissions(permissions):
        if permission.permission != "move_over_as_if_not_there":
            continue
        if permission.terrain_height_max_inches is None:
            raise MovementLegalityError("Move-over permissions require a terrain height.")
        heights.append(permission.terrain_height_max_inches)
    return None if not heights else max(heights)


def _validated_catalog_permissions(
    permissions: tuple[CatalogMovementTransitPermission, ...],
) -> tuple[CatalogMovementTransitPermission, ...]:
    if type(permissions) is not tuple:
        raise MovementLegalityError("Movement transit permissions must be a tuple.")
    for permission in permissions:
        if type(permission) is not CatalogMovementTransitPermission:
            raise MovementLegalityError(
                "Movement transit permissions must contain catalog permissions."
            )
    return permissions


def _fly_transit_applies_for_mode(movement_mode: object | None) -> bool:
    if movement_mode is None:
        return False
    return movement_mode_from_token(movement_mode) in _FLY_TRANSIT_MOVEMENT_MODES


def _validate_optional_movement_phase_action(value: object | None) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise MovementLegalityError("movement_phase_action must be None or a string token.")
    action = value.strip()
    if action not in {"remain_stationary", "normal_move", "advance", "fall_back"}:
        raise MovementLegalityError(f"Unsupported movement_phase_action token: {value}.")
    return action


def _validate_keyword_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise MovementLegalityError(f"{field_name} must be a tuple.")
    keywords: list[str] = []
    seen: set[str] = set()
    for value in cast(tuple[object, ...], values):
        keyword = _validate_keyword(f"{field_name} keyword", value)
        if keyword in seen:
            raise MovementLegalityError(f"{field_name} must not contain duplicate keywords.")
        seen.add(keyword)
        keywords.append(keyword)
    return tuple(sorted(keywords))


def _validate_keyword(field_name: str, value: object) -> str:
    identifier = _validate_identifier(field_name, value)
    return identifier.upper().replace(" ", "_").replace("-", "_")


_validate_identifier = IdentifierValidator(MovementLegalityError)


def _validate_optional_identifier(field_name: str, value: object | None) -> str | None:
    if value is None:
        return None
    return _validate_identifier(field_name, value)


def _validate_bool(field_name: str, value: object) -> None:
    if type(value) is not bool:
        raise MovementLegalityError(f"{field_name} must be a bool.")


def _validate_optional_non_negative_number(
    field_name: str,
    value: object | None,
) -> float | None:
    if value is None:
        return None
    return _validate_non_negative_number(field_name, value)


def _validate_non_negative_number(field_name: str, value: object) -> float:
    if not isinstance(value, int | float) or type(value) is bool:
        raise MovementLegalityError(f"{field_name} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise MovementLegalityError(f"{field_name} must be finite.")
    if number < 0.0:
        raise MovementLegalityError(f"{field_name} must not be negative.")
    return number


def _movement_ability_blocker_keywords(
    *,
    existing: tuple[str, ...],
    intrinsic: tuple[str, ...],
    existing_permission: bool,
    unrestricted_permission: bool,
    intrinsic_permission: bool,
) -> tuple[str, ...]:
    if not intrinsic_permission:
        return existing
    if unrestricted_permission:
        return ()
    if existing_permission:
        # Independent permissions are alternatives; a narrower grant cannot revoke another.
        return tuple(sorted(set(existing).intersection(intrinsic)))
    return intrinsic


def _validate_keyword_selector_tuple(field_name: str, values: object) -> tuple[str, ...]:
    _validate_keyword_tuple(field_name, values)
    return tuple(
        _validate_identifier(field_name, value).upper()
        for value in cast(tuple[object, ...], values)
    )
