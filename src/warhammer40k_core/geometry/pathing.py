from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import NotRequired, Self, TypedDict, cast

from warhammer40k_core.core.ruleset_descriptor import (
    TerrainEndpointSupportPolicy,
    TerrainFeatureMovementPolicy,
    TerrainMovementPolicy,
    TerrainMovementPolicyPayload,
    TerrainTraversalMode,
    terrain_traversal_mode_from_token,
)
from warhammer40k_core.core.unit_group import UnitGroup, UnitGroupPayload
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.collision import CollisionSet, CollisionSetPayload
from warhammer40k_core.geometry.endpoint_support import model_has_endpoint_support
from warhammer40k_core.geometry.movement_envelope import (
    MovementDistanceWitness,
    MovementEnvelope,
    MovementEnvelopePayload,
)
from warhammer40k_core.geometry.path_initial_constraints import initial_path_constraint_result
from warhammer40k_core.geometry.path_measurement import (
    horizontal_section_transit_permitted,
    path_is_horizontal,
)
from warhammer40k_core.geometry.path_measurement import (
    interpolate_pose as _interpolate_pose,
)
from warhammer40k_core.geometry.path_measurement import (
    path_3d_distance as _path_3d_distance,
)
from warhammer40k_core.geometry.path_measurement import (
    path_horizontal_distance as _path_horizontal_distance,
)
from warhammer40k_core.geometry.path_measurement import (
    path_vertical_distance as _path_vertical_distance,
)
from warhammer40k_core.geometry.path_measurement import (
    path_without_vertical_distance as _path_without_vertical_distance,
)
from warhammer40k_core.geometry.path_validation_result import (
    PathConstraintViolation as PathConstraintViolation,
)
from warhammer40k_core.geometry.path_validation_result import (
    PathConstraintViolationPayload as PathConstraintViolationPayload,
)
from warhammer40k_core.geometry.path_validation_result import (
    PathValidationResult as PathValidationResult,
)
from warhammer40k_core.geometry.path_validation_result import (
    PathValidationResultPayload as PathValidationResultPayload,
)
from warhammer40k_core.geometry.pathing_model_references import (
    validate_disjoint_path_validation_model_ids,
    validate_model_tuple_for_path_validation,
    validate_path_validation_model_reference_ids,
)
from warhammer40k_core.geometry.physical_model import (
    base_crosses_physical_model,
    body_intersects_terrain_endpoint,
    physical_prisms,
    transit_model,
)
from warhammer40k_core.geometry.physical_model import (
    models_overlap_physically as _models_overlap_with_volume,
)
from warhammer40k_core.geometry.pose import (
    GeometryError,
    Pose,
    PosePayload,
    validate_pose,
)
from warhammer40k_core.geometry.spatial_index import SpatialIndex, SpatialIndexPayload
from warhammer40k_core.geometry.terrain import (
    ObstacleVolume,
    TerrainFeatureDefinition,
    TerrainFeatureDefinitionPayload,
    TerrainSupportSurface,
    TerrainVolume,
    TerrainVolumePayload,
    classified_feature_transit_permission,
    terrain_volume_from_payload,
)
from warhammer40k_core.geometry.terrain_path_preparation import (
    TerrainPathFootprints,
    hull_contact_samples,
    transit_intersects_terrain,
)
from warhammer40k_core.geometry.terrain_solid import solid_endpoint_intersection
from warhammer40k_core.geometry.terrain_transit import (
    forbidden_dense_floor_crossing,
    path_retains_climbing_contact,
)
from warhammer40k_core.geometry.volume import Model, ModelPayload

type ModelPath = tuple[str, tuple[Pose, ...]]
type ModelPathEndpoint = tuple[str, Pose, Pose]


class PathFailureReason(StrEnum):
    GROUP_MISMATCH = "group_mismatch"
    MISSING_MODEL = "missing_model"
    STARTING_POSE_MISMATCH = "starting_pose_mismatch"
    ENDPOINT_ONLY_PATH = "endpoint_only_path"
    MOVEMENT_DISTANCE_EXCEEDED = "movement_distance_exceeded"
    MODEL_COLLISION = "model_collision"
    SELF_COLLISION = "self_collision"
    TERRAIN_COLLISION = "terrain_collision"
    ENGAGEMENT_RANGE = "engagement_range"
    COHERENCY = "coherency"


class TerrainEndpointViolationCode(StrEnum):
    END_ON_FORBIDDEN_TERRAIN = "end_on_forbidden_terrain"
    UPPER_FLOOR_KEYWORD_FORBIDDEN = "upper_floor_keyword_forbidden"
    BASE_OVERHANGS_SUPPORT_SURFACE = "base_overhangs_support_surface"
    MODEL_CANNOT_BE_PLACED_AT_ENDPOINT = "model_cannot_be_placed_at_endpoint"
    ENDS_MID_CLIMB = "ends_mid_climb"
    MANUAL_GEOMETRY_REQUIRED = "manual_geometry_required"


class ModelPathPayload(TypedDict):
    model_id: str
    poses: list[PosePayload]


class PathWitnessPayload(TypedDict):
    model_paths: list[ModelPathPayload]


class PathFailurePayload(TypedDict):
    reason: str
    message: str
    model_id: str | None
    blocker_id: str | None


class PathResultPayload(TypedDict):
    is_valid: bool
    witness: PathWitnessPayload | None
    failure: PathFailurePayload | None
    metrics: PathMetricsPayload


class PathMetricsPayload(TypedDict):
    sampled_pose_count: int
    model_collision_broadphase_check_count: int
    model_collision_check_count: int
    terrain_collision_broadphase_check_count: int
    terrain_collision_check_count: int
    engagement_broadphase_check_count: int
    engagement_check_count: int


class PathQueryPayload(TypedDict):
    unit_group: UnitGroupPayload
    spatial_index: SpatialIndexPayload
    witness: PathWitnessPayload
    movement_envelope: MovementEnvelopePayload
    collision_set: CollisionSetPayload


class PathValidationContextPayload(TypedDict):
    moving_model: ModelPayload
    witness: PathWitnessPayload
    battlefield_width_inches: float
    battlefield_depth_inches: float
    friendly_models: list[ModelPayload]
    enemy_models: list[ModelPayload]
    terrain: list[TerrainVolumePayload]
    friendly_vehicle_monster_model_ids: list[str]
    enemy_vehicle_monster_model_ids: list[str]
    friendly_model_transit_blocker_ids: list[str]
    enemy_model_transit_blocker_ids: list[str]
    aircraft_model_ids: list[str]
    may_transit_enemy_models: bool
    may_transit_enemy_engagement: bool
    may_end_in_enemy_engagement: bool
    enemy_engagement_horizontal_inches: float
    enemy_engagement_vertical_inches: float
    sample_interval_inches: float
    movement_distance_budget_inches: float | None
    ignores_vertical_distance: bool
    pose_is_fixed: bool


class TerrainPathSegmentPayload(TypedDict):
    terrain_id: str
    traversal_mode: str
    start_pose: PosePayload
    end_pose: PosePayload
    horizontal_distance_inches: float
    vertical_distance_inches: float
    counted_distance_inches: float
    air_path_measurement_pending: bool


class TerrainTraversalViolationPayload(TypedDict):
    violation_code: str
    message: str
    terrain_id: str | None
    surface_id: str | None


class TerrainPathLegalityResultPayload(TypedDict):
    is_valid: bool
    violations: list[TerrainTraversalViolationPayload]
    segments: list[TerrainPathSegmentPayload]
    sampled_pose_count: int


class TerrainPathLegalityContextPayload(TypedDict):
    moving_model: ModelPayload
    witness: PathWitnessPayload
    terrain: list[TerrainVolumePayload]
    terrain_features: list[TerrainFeatureDefinitionPayload]
    terrain_movement_policy: TerrainMovementPolicyPayload
    movement_keywords: list[str]
    contact_footprint_available: bool
    can_traverse_ruins_walls: bool
    can_move_through_terrain: bool
    horizontal_terrain_feature_transit: bool
    nonlevel_terrain_feature_transit: NotRequired[bool]
    can_transit_all_terrain: bool
    terrain_as_if_absent_height_inches: float | None
    horizontal_terrain_transit_height_inches: float | None
    has_fly: bool
    sample_interval_inches: float


@dataclass(frozen=True, slots=True)
class PathValidationContext:
    moving_model: Model
    witness: PathWitness
    battlefield_width_inches: float
    battlefield_depth_inches: float
    enemy_engagement_horizontal_inches: float
    enemy_engagement_vertical_inches: float
    friendly_models: tuple[Model, ...] = ()
    enemy_models: tuple[Model, ...] = ()
    terrain: tuple[TerrainVolume, ...] = ()
    friendly_vehicle_monster_model_ids: tuple[str, ...] = ()
    enemy_vehicle_monster_model_ids: tuple[str, ...] = ()
    friendly_model_transit_blocker_ids: tuple[str, ...] = ()
    enemy_model_transit_blocker_ids: tuple[str, ...] = ()
    aircraft_model_ids: tuple[str, ...] = ()
    may_transit_enemy_models: bool = False
    may_transit_enemy_engagement: bool = False
    may_end_in_enemy_engagement: bool = False
    sample_interval_inches: float = 0.5
    movement_distance_budget_inches: float | None = None
    ignores_vertical_distance: bool = False
    pose_is_fixed: bool = False

    def __post_init__(self) -> None:
        if type(self.moving_model) is not Model:
            raise GeometryError("PathValidationContext moving_model must be a Model.")
        if type(self.witness) is not PathWitness:
            raise GeometryError("PathValidationContext witness must be a PathWitness.")
        if self.witness.model_ids() != (self.moving_model.model_id,):
            raise GeometryError("PathValidationContext witness must contain only the moving model.")
        object.__setattr__(
            self,
            "battlefield_width_inches",
            _validate_positive_number(
                "PathValidationContext battlefield_width_inches",
                self.battlefield_width_inches,
            ),
        )
        object.__setattr__(
            self,
            "battlefield_depth_inches",
            _validate_positive_number(
                "PathValidationContext battlefield_depth_inches",
                self.battlefield_depth_inches,
            ),
        )
        friendly_models = validate_model_tuple_for_path_validation(
            "PathValidationContext friendly_models",
            self.friendly_models,
        )
        enemy_models = validate_model_tuple_for_path_validation(
            "PathValidationContext enemy_models",
            self.enemy_models,
        )
        validate_disjoint_path_validation_model_ids(
            moving_model=self.moving_model,
            friendly_models=friendly_models,
            enemy_models=enemy_models,
        )
        object.__setattr__(self, "friendly_models", friendly_models)
        object.__setattr__(self, "enemy_models", enemy_models)
        object.__setattr__(
            self,
            "terrain",
            _validate_terrain_tuple("PathValidationContext terrain", self.terrain),
        )
        model_reference_ids = validate_path_validation_model_reference_ids(
            friendly_models=friendly_models,
            enemy_models=enemy_models,
            friendly_vehicle_monster_model_ids=self.friendly_vehicle_monster_model_ids,
            enemy_vehicle_monster_model_ids=self.enemy_vehicle_monster_model_ids,
            friendly_model_transit_blocker_ids=self.friendly_model_transit_blocker_ids,
            enemy_model_transit_blocker_ids=self.enemy_model_transit_blocker_ids,
            aircraft_model_ids=self.aircraft_model_ids,
            validate_identifier=_validate_identifier,
        )
        for field_name in (
            "friendly_vehicle_monster_model_ids",
            "enemy_vehicle_monster_model_ids",
            "friendly_model_transit_blocker_ids",
            "enemy_model_transit_blocker_ids",
            "aircraft_model_ids",
        ):
            object.__setattr__(self, field_name, getattr(model_reference_ids, field_name))
        _validate_bool(
            "PathValidationContext may_transit_enemy_models",
            self.may_transit_enemy_models,
        )
        _validate_bool(
            "PathValidationContext may_transit_enemy_engagement",
            self.may_transit_enemy_engagement,
        )
        _validate_bool(
            "PathValidationContext may_end_in_enemy_engagement",
            self.may_end_in_enemy_engagement,
        )
        object.__setattr__(
            self,
            "enemy_engagement_horizontal_inches",
            _validate_non_negative_number(
                "PathValidationContext enemy_engagement_horizontal_inches",
                self.enemy_engagement_horizontal_inches,
            ),
        )
        object.__setattr__(
            self,
            "enemy_engagement_vertical_inches",
            _validate_non_negative_number(
                "PathValidationContext enemy_engagement_vertical_inches",
                self.enemy_engagement_vertical_inches,
            ),
        )
        object.__setattr__(
            self,
            "sample_interval_inches",
            _validate_positive_number(
                "PathValidationContext sample_interval_inches",
                self.sample_interval_inches,
            ),
        )
        object.__setattr__(
            self,
            "movement_distance_budget_inches",
            _validate_optional_non_negative_number(
                "PathValidationContext movement_distance_budget_inches",
                self.movement_distance_budget_inches,
            ),
        )
        _validate_bool(
            "PathValidationContext ignores_vertical_distance",
            self.ignores_vertical_distance,
        )

        _validate_bool("PathValidationContext pose_is_fixed", self.pose_is_fixed)

    def validate(self) -> PathValidationResult:
        path = self.witness.poses_for_model(self.moving_model.model_id)
        measurement_path = (
            _path_without_vertical_distance(path) if self.ignores_vertical_distance else path
        )
        movement_distance_witness = MovementDistanceWitness.for_model_path(
            model=self.moving_model,
            poses=measurement_path,
            max_distance_inches=self.movement_distance_budget_inches,
        )
        initial_result = initial_path_constraint_result(
            model=self.moving_model,
            path=path,
            distance=movement_distance_witness,
            pose_is_fixed=self.pose_is_fixed,
        )
        if initial_result is not None:
            return initial_result
        metrics = _PathValidationMetricCounts()
        sampled_path = _sampled_pose_path(path, sample_interval_inches=self.sample_interval_inches)
        if (
            self.moving_model.body_parts
            or any(m.body_parts for m in self.friendly_models)
            or any(m.body_parts for m in self.enemy_models)
        ):
            sampled_path = hull_contact_samples(
                self.moving_model,
                sampled_path,
                self.terrain,
                self.friendly_models + self.enemy_models,
                battlefield=(self.battlefield_width_inches, self.battlefield_depth_inches),
                engagement_enemies=self.enemy_models,
                engagement_range=0
                if self.may_transit_enemy_engagement
                else self.enemy_engagement_horizontal_inches,
            )
        metrics.sampled_pose_count = len(sampled_path)
        transit_poses = sampled_path[1:-1]

        for pose in sampled_path:
            sampled_model = _model_at_pose(self.moving_model, pose)
            if not _model_is_within_battlefield(
                sampled_model,
                battlefield_width_inches=self.battlefield_width_inches,
                battlefield_depth_inches=self.battlefield_depth_inches,
            ):
                return _invalid_path_validation(
                    "battlefield_edge_crossed",
                    "Path witness crosses the battlefield edge.",
                    model_id=self.moving_model.model_id,
                    metrics=metrics,
                    movement_distance_witness=movement_distance_witness,
                )

        for pose in transit_poses:
            sampled_model = _model_at_pose(self.moving_model, pose)
            for enemy_model in self.enemy_models:
                metrics.model_collision_check_count += 1
                if enemy_model.model_id in self.aircraft_model_ids:
                    continue
                if base_crosses_physical_model(sampled_model, enemy_model):
                    enemy_transit_blocker_ids = {
                        *self.enemy_vehicle_monster_model_ids,
                        *self.enemy_model_transit_blocker_ids,
                    }
                    if (
                        self.may_transit_enemy_models
                        and enemy_model.model_id not in enemy_transit_blocker_ids
                    ):
                        continue
                    if (
                        self.may_transit_enemy_models
                        and enemy_model.model_id in self.enemy_vehicle_monster_model_ids
                    ):
                        return _invalid_path_validation(
                            "enemy_vehicle_monster_transit_forbidden",
                            "Path witness crosses an enemy VEHICLE/MONSTER blocker.",
                            model_id=self.moving_model.model_id,
                            blocker_id=enemy_model.model_id,
                            metrics=metrics,
                            movement_distance_witness=movement_distance_witness,
                        )
                    if (
                        self.may_transit_enemy_models
                        and enemy_model.model_id in self.enemy_model_transit_blocker_ids
                    ):
                        return _invalid_path_validation(
                            "enemy_model_transit_forbidden",
                            "Path witness crosses an excluded enemy model blocker.",
                            model_id=self.moving_model.model_id,
                            blocker_id=enemy_model.model_id,
                            metrics=metrics,
                            movement_distance_witness=movement_distance_witness,
                        )
                    return _invalid_path_validation(
                        "enemy_model_base_crossed",
                        "Path witness crosses an enemy model base.",
                        model_id=self.moving_model.model_id,
                        blocker_id=enemy_model.model_id,
                        metrics=metrics,
                        movement_distance_witness=movement_distance_witness,
                    )
            for friendly_model in self.friendly_models:
                metrics.model_collision_check_count += 1
                if friendly_model.model_id in self.aircraft_model_ids:
                    continue
                if (
                    friendly_model.model_id not in self.friendly_vehicle_monster_model_ids
                    and friendly_model.model_id not in self.friendly_model_transit_blocker_ids
                ):
                    continue
                if base_crosses_physical_model(sampled_model, friendly_model):
                    if friendly_model.model_id in self.friendly_model_transit_blocker_ids:
                        return _invalid_path_validation(
                            "friendly_model_transit_forbidden",
                            "Path witness crosses an excluded friendly model blocker.",
                            model_id=self.moving_model.model_id,
                            blocker_id=friendly_model.model_id,
                            metrics=metrics,
                            movement_distance_witness=movement_distance_witness,
                        )
                    return _invalid_path_validation(
                        "friendly_vehicle_monster_transit_forbidden",
                        "Path witness crosses a friendly VEHICLE/MONSTER blocker.",
                        model_id=self.moving_model.model_id,
                        blocker_id=friendly_model.model_id,
                        metrics=metrics,
                        movement_distance_witness=movement_distance_witness,
                    )

        for pose in sampled_path:
            sampled_model = _model_at_pose(self.moving_model, pose)
            for terrain in self.terrain:
                metrics.terrain_collision_check_count += 1
                if transit_intersects_terrain(sampled_model, terrain):
                    return _invalid_path_validation(
                        "terrain_collision",
                        "Path witness intersects terrain.",
                        model_id=self.moving_model.model_id,
                        blocker_id=terrain.terrain_id,
                        metrics=metrics,
                        movement_distance_witness=movement_distance_witness,
                    )

        for pose in transit_poses:
            sampled_model = _model_at_pose(self.moving_model, pose)
            for enemy_model in self.enemy_models:
                metrics.engagement_check_count += 1
                if enemy_model.model_id in self.aircraft_model_ids:
                    continue
                if not _models_are_in_enemy_engagement_range(
                    sampled_model,
                    enemy_model,
                    horizontal_inches=self.enemy_engagement_horizontal_inches,
                    vertical_inches=self.enemy_engagement_vertical_inches,
                ):
                    continue
                if self.may_transit_enemy_models and enemy_model.model_id not in {
                    *self.enemy_vehicle_monster_model_ids,
                    *self.enemy_model_transit_blocker_ids,
                }:
                    continue
                if self.may_transit_enemy_engagement:
                    continue
                return _invalid_path_validation(
                    "enemy_engagement_range_transit_forbidden",
                    "Path witness enters enemy Engagement Range during transit.",
                    model_id=self.moving_model.model_id,
                    blocker_id=enemy_model.model_id,
                    metrics=metrics,
                    movement_distance_witness=movement_distance_witness,
                )

        final_model = _model_at_pose(self.moving_model, path[-1])
        for blocker in (*self.friendly_models, *self.enemy_models):
            metrics.model_collision_check_count += 1
            if _models_overlap_with_volume(final_model, blocker):
                return _invalid_path_validation(
                    "end_on_model_overlap",
                    "Path witness final pose overlaps another model.",
                    model_id=self.moving_model.model_id,
                    blocker_id=blocker.model_id,
                    metrics=metrics,
                    movement_distance_witness=movement_distance_witness,
                )

        for enemy_model in self.enemy_models:
            metrics.engagement_check_count += 1
            if not _models_are_in_enemy_engagement_range(
                final_model,
                enemy_model,
                horizontal_inches=self.enemy_engagement_horizontal_inches,
                vertical_inches=self.enemy_engagement_vertical_inches,
            ):
                continue
            if self.may_end_in_enemy_engagement:
                continue
            return _invalid_path_validation(
                "enemy_engagement_range_end_forbidden",
                "Path witness final pose is within enemy Engagement Range.",
                model_id=self.moving_model.model_id,
                blocker_id=enemy_model.model_id,
                metrics=metrics,
                movement_distance_witness=movement_distance_witness,
            )

        return PathValidationResult.valid(
            sampled_pose_count=metrics.sampled_pose_count,
            model_collision_check_count=metrics.model_collision_check_count,
            terrain_collision_check_count=metrics.terrain_collision_check_count,
            engagement_check_count=metrics.engagement_check_count,
            movement_distance_witness=movement_distance_witness,
        )

    def to_payload(self) -> PathValidationContextPayload:
        return {
            "moving_model": self.moving_model.to_payload(),
            "witness": self.witness.to_payload(),
            "battlefield_width_inches": self.battlefield_width_inches,
            "battlefield_depth_inches": self.battlefield_depth_inches,
            "friendly_models": [model.to_payload() for model in self.friendly_models],
            "enemy_models": [model.to_payload() for model in self.enemy_models],
            "terrain": [terrain.to_payload() for terrain in self.terrain],
            "friendly_vehicle_monster_model_ids": list(self.friendly_vehicle_monster_model_ids),
            "enemy_vehicle_monster_model_ids": list(self.enemy_vehicle_monster_model_ids),
            "friendly_model_transit_blocker_ids": list(self.friendly_model_transit_blocker_ids),
            "enemy_model_transit_blocker_ids": list(self.enemy_model_transit_blocker_ids),
            "aircraft_model_ids": list(self.aircraft_model_ids),
            "may_transit_enemy_models": self.may_transit_enemy_models,
            "may_transit_enemy_engagement": self.may_transit_enemy_engagement,
            "may_end_in_enemy_engagement": self.may_end_in_enemy_engagement,
            "enemy_engagement_horizontal_inches": self.enemy_engagement_horizontal_inches,
            "enemy_engagement_vertical_inches": self.enemy_engagement_vertical_inches,
            "sample_interval_inches": self.sample_interval_inches,
            "movement_distance_budget_inches": self.movement_distance_budget_inches,
            "ignores_vertical_distance": self.ignores_vertical_distance,
            "pose_is_fixed": self.pose_is_fixed,
        }

    @classmethod
    def from_payload(cls, payload: PathValidationContextPayload) -> Self:
        return cls(
            moving_model=Model.from_payload(payload["moving_model"]),
            witness=PathWitness.from_payload(payload["witness"]),
            battlefield_width_inches=payload["battlefield_width_inches"],
            battlefield_depth_inches=payload["battlefield_depth_inches"],
            friendly_models=tuple(
                Model.from_payload(model) for model in payload["friendly_models"]
            ),
            enemy_models=tuple(Model.from_payload(model) for model in payload["enemy_models"]),
            terrain=tuple(terrain_volume_from_payload(terrain) for terrain in payload["terrain"]),
            friendly_vehicle_monster_model_ids=tuple(payload["friendly_vehicle_monster_model_ids"]),
            enemy_vehicle_monster_model_ids=tuple(payload["enemy_vehicle_monster_model_ids"]),
            friendly_model_transit_blocker_ids=tuple(payload["friendly_model_transit_blocker_ids"]),
            enemy_model_transit_blocker_ids=tuple(payload["enemy_model_transit_blocker_ids"]),
            aircraft_model_ids=tuple(payload["aircraft_model_ids"]),
            may_transit_enemy_models=payload["may_transit_enemy_models"],
            may_transit_enemy_engagement=payload["may_transit_enemy_engagement"],
            may_end_in_enemy_engagement=payload["may_end_in_enemy_engagement"],
            enemy_engagement_horizontal_inches=payload["enemy_engagement_horizontal_inches"],
            enemy_engagement_vertical_inches=payload["enemy_engagement_vertical_inches"],
            sample_interval_inches=payload["sample_interval_inches"],
            movement_distance_budget_inches=payload["movement_distance_budget_inches"],
            ignores_vertical_distance=payload["ignores_vertical_distance"],
            pose_is_fixed=payload["pose_is_fixed"],
        )


@dataclass(frozen=True, slots=True)
class PathWitness:
    model_paths: tuple[ModelPath, ...]

    def __post_init__(self) -> None:
        if type(self.model_paths) is not tuple:
            raise GeometryError("PathWitness model_paths must be a tuple.")
        if not self.model_paths:
            raise GeometryError("PathWitness model_paths must not be empty.")
        model_paths = tuple(_validate_model_path(path) for path in self.model_paths)
        _validate_unique_model_path_ids(model_paths)
        object.__setattr__(
            self,
            "model_paths",
            model_paths,
        )

    @classmethod
    def for_paths(cls, model_paths: tuple[ModelPath, ...]) -> Self:
        return cls(model_paths=model_paths)

    @classmethod
    def for_straight_line_endpoints(cls, endpoints: tuple[ModelPathEndpoint, ...]) -> Self:
        if type(endpoints) is not tuple:
            raise GeometryError("PathWitness straight-line endpoints must be a tuple.")
        if not endpoints:
            raise GeometryError("PathWitness straight-line endpoints must not be empty.")
        return cls(
            model_paths=tuple(
                (
                    _validate_identifier("PathWitness endpoint model_id", model_id),
                    _straight_line_pose_path(start_pose=start_pose, end_pose=end_pose),
                )
                for model_id, start_pose, end_pose in endpoints
            )
        )

    def model_ids(self) -> tuple[str, ...]:
        """Return the canonical inventory; model_paths retains physical move order."""
        return tuple(sorted(model_id for model_id, _poses in self.model_paths))

    def poses_for_model(self, model_id: str) -> tuple[Pose, ...]:
        requested_model_id = _validate_identifier("model_id", model_id)
        for path_model_id, poses in self.model_paths:
            if path_model_id == requested_model_id:
                return poses
        raise GeometryError("PathWitness does not contain the requested model_id.")

    def final_pose_for_model(self, model_id: str) -> Pose:
        return self.poses_for_model(model_id)[-1]

    def to_payload(self) -> PathWitnessPayload:
        return {
            "model_paths": [
                {
                    "model_id": model_id,
                    "poses": [pose.to_payload() for pose in poses],
                }
                for model_id, poses in self.model_paths
            ]
        }

    @classmethod
    def from_payload(cls, payload: PathWitnessPayload) -> Self:
        if type(cast(object, payload)) is not dict or set(payload) != {"model_paths"}:
            raise GeometryError("PathWitness requires the legacy path payload.")
        if any(
            type(cast(object, path)) is not dict or set(path) != {"model_id", "poses"}
            for path in payload["model_paths"]
        ):
            raise GeometryError("PathWitness model path has incompatible fields.")
        return cls(
            model_paths=tuple(
                (
                    path["model_id"],
                    tuple(Pose.from_payload(pose) for pose in path["poses"]),
                )
                for path in payload["model_paths"]
            )
        )


@dataclass(frozen=True, slots=True)
class TerrainPathSegment:
    terrain_id: str
    traversal_mode: TerrainTraversalMode
    start_pose: Pose
    end_pose: Pose
    horizontal_distance_inches: float
    vertical_distance_inches: float
    counted_distance_inches: float
    air_path_measurement_pending: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "terrain_id",
            _validate_identifier("TerrainPathSegment terrain_id", self.terrain_id),
        )
        object.__setattr__(
            self,
            "traversal_mode",
            terrain_traversal_mode_from_token(self.traversal_mode),
        )
        validate_pose("TerrainPathSegment start_pose", self.start_pose)
        validate_pose("TerrainPathSegment end_pose", self.end_pose)
        object.__setattr__(
            self,
            "horizontal_distance_inches",
            _validate_non_negative_number(
                "TerrainPathSegment horizontal_distance_inches",
                self.horizontal_distance_inches,
            ),
        )
        object.__setattr__(
            self,
            "vertical_distance_inches",
            _validate_non_negative_number(
                "TerrainPathSegment vertical_distance_inches",
                self.vertical_distance_inches,
            ),
        )
        object.__setattr__(
            self,
            "counted_distance_inches",
            _validate_non_negative_number(
                "TerrainPathSegment counted_distance_inches",
                self.counted_distance_inches,
            ),
        )
        _validate_bool(
            "TerrainPathSegment air_path_measurement_pending",
            self.air_path_measurement_pending,
        )
        if (
            self.air_path_measurement_pending
            and self.traversal_mode is not TerrainTraversalMode.AIR_PATH
        ):
            raise GeometryError("TerrainPathSegment air-path hook requires AIR_PATH mode.")

    def to_payload(self) -> TerrainPathSegmentPayload:
        return {
            "terrain_id": self.terrain_id,
            "traversal_mode": self.traversal_mode.value,
            "start_pose": self.start_pose.to_payload(),
            "end_pose": self.end_pose.to_payload(),
            "horizontal_distance_inches": self.horizontal_distance_inches,
            "vertical_distance_inches": self.vertical_distance_inches,
            "counted_distance_inches": self.counted_distance_inches,
            "air_path_measurement_pending": self.air_path_measurement_pending,
        }

    @classmethod
    def from_payload(cls, payload: TerrainPathSegmentPayload) -> Self:
        return cls(
            terrain_id=payload["terrain_id"],
            traversal_mode=terrain_traversal_mode_from_token(payload["traversal_mode"]),
            start_pose=Pose.from_payload(payload["start_pose"]),
            end_pose=Pose.from_payload(payload["end_pose"]),
            horizontal_distance_inches=payload["horizontal_distance_inches"],
            vertical_distance_inches=payload["vertical_distance_inches"],
            counted_distance_inches=payload["counted_distance_inches"],
            air_path_measurement_pending=payload["air_path_measurement_pending"],
        )


@dataclass(frozen=True, slots=True)
class TerrainTraversalViolation:
    violation_code: str
    message: str
    terrain_id: str | None = None
    surface_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "violation_code",
            _validate_identifier("TerrainTraversalViolation violation_code", self.violation_code),
        )
        object.__setattr__(
            self,
            "message",
            _validate_identifier("TerrainTraversalViolation message", self.message),
        )
        object.__setattr__(
            self,
            "terrain_id",
            _validate_optional_identifier("TerrainTraversalViolation terrain_id", self.terrain_id),
        )
        object.__setattr__(
            self,
            "surface_id",
            _validate_optional_identifier("TerrainTraversalViolation surface_id", self.surface_id),
        )

    def to_payload(self) -> TerrainTraversalViolationPayload:
        return {
            "violation_code": self.violation_code,
            "message": self.message,
            "terrain_id": self.terrain_id,
            "surface_id": self.surface_id,
        }

    @classmethod
    def from_payload(cls, payload: TerrainTraversalViolationPayload) -> Self:
        return cls(
            violation_code=payload["violation_code"],
            message=payload["message"],
            terrain_id=payload["terrain_id"],
            surface_id=payload["surface_id"],
        )


@dataclass(frozen=True, slots=True)
class TerrainPathLegalityResult:
    violations: tuple[TerrainTraversalViolation, ...] = ()
    segments: tuple[TerrainPathSegment, ...] = ()
    sampled_pose_count: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "violations",
            _validate_terrain_traversal_violation_tuple(self.violations),
        )
        object.__setattr__(
            self,
            "segments",
            _validate_terrain_path_segment_tuple(self.segments),
        )
        object.__setattr__(
            self,
            "sampled_pose_count",
            _validate_non_negative_int(
                "TerrainPathLegalityResult sampled_pose_count",
                self.sampled_pose_count,
            ),
        )

    @classmethod
    def valid(
        cls,
        *,
        segments: tuple[TerrainPathSegment, ...],
        sampled_pose_count: int,
    ) -> Self:
        return cls(segments=segments, sampled_pose_count=sampled_pose_count)

    @classmethod
    def invalid(
        cls,
        violation: TerrainTraversalViolation,
        *,
        segments: tuple[TerrainPathSegment, ...],
        sampled_pose_count: int,
    ) -> Self:
        return cls(
            violations=(violation,),
            segments=segments,
            sampled_pose_count=sampled_pose_count,
        )

    @property
    def is_valid(self) -> bool:
        return not self.violations

    def to_payload(self) -> TerrainPathLegalityResultPayload:
        return {
            "is_valid": self.is_valid,
            "violations": [violation.to_payload() for violation in self.violations],
            "segments": [segment.to_payload() for segment in self.segments],
            "sampled_pose_count": self.sampled_pose_count,
        }

    @classmethod
    def from_payload(cls, payload: TerrainPathLegalityResultPayload) -> Self:
        result = cls(
            violations=tuple(
                TerrainTraversalViolation.from_payload(violation)
                for violation in payload["violations"]
            ),
            segments=tuple(
                TerrainPathSegment.from_payload(segment) for segment in payload["segments"]
            ),
            sampled_pose_count=payload["sampled_pose_count"],
        )
        if result.is_valid != payload["is_valid"]:
            raise GeometryError(
                "TerrainPathLegalityResult payload validity does not match violations."
            )
        return result


@dataclass(frozen=True, slots=True)
class TerrainPathLegalityContext:
    moving_model: Model
    witness: PathWitness
    terrain: tuple[TerrainVolume, ...]
    terrain_movement_policy: TerrainMovementPolicy
    terrain_features: tuple[TerrainFeatureDefinition, ...] = ()
    movement_keywords: tuple[str, ...] = ()
    contact_footprint_available: bool = True
    can_traverse_ruins_walls: bool = False
    can_move_through_terrain: bool = False
    horizontal_terrain_feature_transit: bool = False
    nonlevel_terrain_feature_transit: bool = False
    can_transit_all_terrain: bool = False
    terrain_as_if_absent_height_inches: float | None = None
    horizontal_terrain_transit_height_inches: float | None = None
    has_fly: bool = False
    sample_interval_inches: float = 0.5

    def __post_init__(self) -> None:
        if type(self.moving_model) is not Model:
            raise GeometryError("TerrainPathLegalityContext moving_model must be a Model.")
        if type(self.witness) is not PathWitness:
            raise GeometryError("TerrainPathLegalityContext witness must be a PathWitness.")
        if self.witness.model_ids() != (self.moving_model.model_id,):
            raise GeometryError(
                "TerrainPathLegalityContext witness must contain only the moving model."
            )
        object.__setattr__(
            self,
            "terrain",
            _validate_terrain_tuple("TerrainPathLegalityContext terrain", self.terrain),
        )
        if type(self.terrain_movement_policy) is not TerrainMovementPolicy:
            raise GeometryError(
                "TerrainPathLegalityContext terrain_movement_policy must be "
                "a TerrainMovementPolicy."
            )
        object.__setattr__(
            self,
            "terrain_features",
            _validate_terrain_feature_tuple(
                "TerrainPathLegalityContext terrain_features",
                self.terrain_features,
            ),
        )
        object.__setattr__(
            self,
            "movement_keywords",
            _validate_keyword_tuple(
                "TerrainPathLegalityContext movement_keywords",
                self.movement_keywords,
            ),
        )
        _validate_bool(
            "TerrainPathLegalityContext contact_footprint_available",
            self.contact_footprint_available,
        )
        _validate_bool(
            "TerrainPathLegalityContext can_traverse_ruins_walls",
            self.can_traverse_ruins_walls,
        )
        _validate_bool(
            "TerrainPathLegalityContext can_move_through_terrain",
            self.can_move_through_terrain,
        )
        _validate_bool(
            "TerrainPathLegalityContext horizontal_terrain_feature_transit",
            self.horizontal_terrain_feature_transit,
        )
        _validate_bool(
            "TerrainPathLegalityContext can_transit_all_terrain", self.can_transit_all_terrain
        )
        _validate_bool(
            "TerrainPathLegalityContext nonlevel_terrain_feature_transit",
            self.nonlevel_terrain_feature_transit,
        )
        object.__setattr__(
            self,
            "terrain_as_if_absent_height_inches",
            _validate_optional_non_negative_number(
                "TerrainPathLegalityContext terrain_as_if_absent_height_inches",
                self.terrain_as_if_absent_height_inches,
            ),
        )
        object.__setattr__(
            self,
            "horizontal_terrain_transit_height_inches",
            _validate_optional_non_negative_number(
                "TerrainPathLegalityContext horizontal_terrain_transit_height_inches",
                self.horizontal_terrain_transit_height_inches,
            ),
        )
        _validate_bool("TerrainPathLegalityContext has_fly", self.has_fly)
        object.__setattr__(
            self,
            "sample_interval_inches",
            _validate_positive_number(
                "TerrainPathLegalityContext sample_interval_inches",
                self.sample_interval_inches,
            ),
        )

    def validate(self) -> TerrainPathLegalityResult:
        path = self.witness.poses_for_model(self.moving_model.model_id)
        sampled_path = _sampled_pose_path(path, sample_interval_inches=self.sample_interval_inches)
        if path[0] != self.moving_model.pose:
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code="starting_pose_mismatch",
                    message="Terrain path witness must start at the moving model pose.",
                ),
                segments=(),
                sampled_pose_count=len(sampled_path),
            )
        if is_degenerate_endpoint_only_real_movement_path(path):
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code="endpoint_only_path",
                    message="Terrain path witness must not repeat only endpoint poses.",
                ),
                segments=(),
                sampled_pose_count=len(sampled_path),
            )

        floor_crossing = (
            None
            if self.can_transit_all_terrain or self.nonlevel_terrain_feature_transit
            else forbidden_dense_floor_crossing(
                self.moving_model, path, self.terrain_features, self.movement_keywords
            )
        )
        if floor_crossing is not None:
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code="dense_floor_transit_forbidden",
                    message="Model cannot pass vertically through a Dense floor or ceiling.",
                    terrain_id=floor_crossing,
                ),
                segments=(),
                sampled_pose_count=len(sampled_path),
            )
        feature_volumes = tuple(feature.terrain_volumes() for feature in self.terrain_features)
        all_terrain = (
            *self.terrain,
            *(volume for volumes in feature_volumes for volume in volumes),
        )
        body_collision = body_intersects_terrain_endpoint(
            _model_at_pose(self.moving_model, path[-1]), all_terrain
        )
        if body_collision is not None:
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code=TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value,
                    message="Model body cannot end within terrain.",
                    terrain_id=body_collision,
                ),
                segments=(),
                sampled_pose_count=len(sampled_path),
            )
        segments: list[TerrainPathSegment] = []
        sampled_path = hull_contact_samples(self.moving_model, sampled_path, all_terrain)
        footprints = TerrainPathFootprints(
            self.moving_model.base, sampled_path, self.moving_model.body_parts
        )
        for terrain in self.terrain:
            violation = self._append_terrain_volume_segment(
                terrain=terrain,
                feature=None,
                feature_policy=None,
                path=path,
                footprints=footprints,
                segments=segments,
            )
            if violation is not None:
                return TerrainPathLegalityResult.invalid(
                    violation,
                    segments=tuple(segments),
                    sampled_pose_count=len(sampled_path),
                )

        for feature, volumes in zip(self.terrain_features, feature_volumes, strict=True):
            feature_policy = self.terrain_movement_policy.policy_for_feature_kind(
                feature.feature_kind
            )
            for terrain in volumes:
                violation = self._append_terrain_volume_segment(
                    terrain=terrain,
                    feature=feature,
                    feature_policy=feature_policy,
                    path=path,
                    footprints=footprints,
                    segments=segments,
                )
                if violation is not None:
                    return TerrainPathLegalityResult.invalid(
                        violation,
                        segments=tuple(segments),
                        sampled_pose_count=len(sampled_path),
                    )
            endpoint_violation = self._endpoint_violation_for_feature(
                feature=feature,
                feature_policy=feature_policy,
                end_pose=path[-1],
            )
            if endpoint_violation is not None:
                return TerrainPathLegalityResult.invalid(
                    endpoint_violation,
                    segments=tuple(segments),
                    sampled_pose_count=len(sampled_path),
                )

        if not model_has_endpoint_support(
            _model_at_pose(self.moving_model, path[-1]),
            terrain=self.terrain,
            features=self.terrain_features,
        ):
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code=TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value,
                    message="Model endpoint has no physical support surface.",
                ),
                segments=tuple(segments),
                sampled_pose_count=len(sampled_path),
            )
        if not self.has_fly and not path_retains_climbing_contact(
            self.moving_model,
            path,
            all_terrain,
        ):
            return TerrainPathLegalityResult.invalid(
                TerrainTraversalViolation(
                    violation_code="climbing_contact_required",
                    message="Climbing models must remain within half an inch of terrain.",
                ),
                segments=tuple(segments),
                sampled_pose_count=len(sampled_path),
            )
        return TerrainPathLegalityResult.valid(
            segments=tuple(segments),
            sampled_pose_count=len(sampled_path),
        )

    def _append_terrain_volume_segment(
        self,
        *,
        terrain: TerrainVolume,
        feature: TerrainFeatureDefinition | None,
        feature_policy: TerrainFeatureMovementPolicy | None,
        path: tuple[Pose, ...],
        footprints: TerrainPathFootprints,
        segments: list[TerrainPathSegment],
    ) -> TerrainTraversalViolation | None:
        if all(
            pose.position.z + self.moving_model.volume.height <= terrain.bottom_center.z
            for pose in path
        ):
            # A physically empty doorway beneath a lintel is not transit
            # through the lintel, even when Solid closes it for sight/endpoints.
            return None
        touching_poses = footprints.touching_poses(terrain)
        if not touching_poses:
            return None
        traversal_mode = self._traversal_mode_for_terrain(
            terrain,
            touching_poses,
            feature=feature,
            feature_policy=feature_policy,
        )
        if traversal_mode is not TerrainTraversalMode.BLOCKED:
            endpoint_intersection_violation = self._endpoint_intersection_violation_for_terrain(
                terrain=terrain,
                feature=feature,
                end_pose=path[-1],
            )
            if endpoint_intersection_violation is not None:
                return endpoint_intersection_violation
        if not self.terrain_movement_policy.may_end_mid_climb and _pose_is_mid_climb(
            path[-1], terrain, self.moving_model
        ):
            return TerrainTraversalViolation(
                violation_code=TerrainEndpointViolationCode.ENDS_MID_CLIMB.value,
                message="Terrain path cannot end mid-climb.",
                terrain_id=terrain.terrain_id,
            )
        if traversal_mode is TerrainTraversalMode.BLOCKED:
            return TerrainTraversalViolation(
                violation_code="terrain_feature_transit_forbidden",
                message="Terrain path crosses terrain without traversal permission.",
                terrain_id=terrain.terrain_id,
            )

        segments.append(
            _terrain_path_segment(
                terrain_id=terrain.terrain_id,
                traversal_mode=traversal_mode,
                path=path,
                touching_poses=touching_poses,
                policy=self.terrain_movement_policy,
            )
        )
        return None

    def _endpoint_intersection_violation_for_terrain(
        self,
        *,
        terrain: TerrainVolume,
        feature: TerrainFeatureDefinition | None,
        end_pose: Pose,
    ) -> TerrainTraversalViolation | None:
        if feature is None:
            if not self.can_transit_all_terrain or end_pose.position.z >= terrain.top_z_inches():
                return None
            if not terrain.intersects_model(_model_at_pose(self.moving_model, end_pose)):
                return None
            return TerrainTraversalViolation(
                violation_code=TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value,
                message="Model cannot end within a terrain volume.",
                terrain_id=terrain.terrain_id,
            )
        end_model = _model_at_pose(self.moving_model, end_pose)
        if not terrain.intersects_model(end_model):
            return None
        if _endpoint_is_supported_by_feature_surface(
            feature=feature,
            terrain=terrain,
            end_model=end_model,
        ):
            return None
        return TerrainTraversalViolation(
            violation_code=TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value,
            message="Model cannot end within a terrain wall, floor, or other terrain volume.",
            terrain_id=terrain.terrain_id,
        )

    def _traversal_mode_for_terrain(
        self,
        terrain: TerrainVolume,
        touching_poses: tuple[Pose, ...],
        *,
        feature: TerrainFeatureDefinition | None,
        feature_policy: TerrainFeatureMovementPolicy | None,
    ) -> TerrainTraversalMode:
        if (
            self.has_fly
            and self.terrain_movement_policy.fly_uses_air_path_measurement
            and _path_reaches_or_clears_terrain_top(touching_poses, terrain)
        ):
            return self.terrain_movement_policy.fly_traversal_mode
        # A selected physical flight grant supersedes terrain categories. Endpoint
        # intersection, support and placement validation still run afterward.
        if self.can_transit_all_terrain:
            return TerrainTraversalMode.FREELY_TRAVERSABLE
        if self.nonlevel_terrain_feature_transit and feature is not None:
            return TerrainTraversalMode.FREELY_TRAVERSABLE
        # Source-backed horizontal permission supersedes feature categories;
        # endpoint collision/support and vertical floor checks remain authoritative.
        if (
            self.horizontal_terrain_feature_transit
            and feature is not None
            and path_is_horizontal(touching_poses)
        ):
            return TerrainTraversalMode.FREELY_TRAVERSABLE
        if horizontal_section_transit_permitted(
            top_inches=terrain.top_z_inches(),
            maximum_height_inches=self.horizontal_terrain_transit_height_inches,
            poses=touching_poses,
        ):
            return TerrainTraversalMode.FREELY_TRAVERSABLE
        free_height = self.terrain_movement_policy.freely_traversable_height_threshold_inches
        if (
            feature_policy is not None
            and feature_policy.freely_moved_over_height_inches is not None
        ):
            free_height = feature_policy.freely_moved_over_height_inches
        if self.terrain_as_if_absent_height_inches is not None:
            free_height = max(free_height, self.terrain_as_if_absent_height_inches)
        if terrain.height <= free_height:
            return TerrainTraversalMode.FREELY_TRAVERSABLE
        if (feature_policy is None or feature_policy.can_move_over) and all(
            pose.position.z >= terrain.top_z_inches() for pose in touching_poses
        ):
            return TerrainTraversalMode.CLIMB
        if feature is not None and self._can_move_through_feature(
            feature=feature, feature_policy=feature_policy, touching_poses=touching_poses
        ):
            return self.terrain_movement_policy.infantry_beast_ruins_wall_traversal_mode
        can_move_over = feature_policy is None or feature_policy.can_move_over
        if type(terrain) is ObstacleVolume:
            if self._can_move_through_feature(
                feature=feature,
                feature_policy=feature_policy,
                touching_poses=touching_poses,
            ):
                return self.terrain_movement_policy.infantry_beast_ruins_wall_traversal_mode
            if can_move_over and _path_reaches_or_clears_terrain_top(touching_poses, terrain):
                return TerrainTraversalMode.CLIMB
            return TerrainTraversalMode.BLOCKED
        if can_move_over and _path_reaches_or_clears_terrain_top(touching_poses, terrain):
            return TerrainTraversalMode.CLIMB
        return TerrainTraversalMode.BLOCKED

    def _can_move_through_feature(
        self,
        *,
        feature: TerrainFeatureDefinition | None,
        feature_policy: TerrainFeatureMovementPolicy | None,
        touching_poses: tuple[Pose, ...],
    ) -> bool:
        if feature_policy is None:
            return self.can_move_through_terrain or self.can_traverse_ruins_walls
        if feature is None:
            raise GeometryError("Terrain feature movement policy requires its typed feature.")
        classified_permission = classified_feature_transit_permission(
            feature, self.movement_keywords, touching_poses
        )
        if classified_permission is not None:
            return classified_permission
        if feature_policy.can_move_through:
            return True
        if not self.terrain_movement_policy.requires_permission_to_move_through_features:
            return True
        return bool(
            set(self.movement_keywords) & set(feature_policy.through_terrain_allowed_keywords)
        )

    def _endpoint_violation_for_feature(
        self,
        *,
        feature: TerrainFeatureDefinition,
        feature_policy: TerrainFeatureMovementPolicy,
        end_pose: Pose,
    ) -> TerrainTraversalViolation | None:
        if feature.floors:
            feature_policy = self.terrain_movement_policy.policy_for_feature_kind(
                feature.feature_kind, endpoint_classification=feature.classification
            )
        end_model = _model_at_pose(self.moving_model, end_pose)
        solid_blocker = solid_endpoint_intersection(end_model, feature)
        if solid_blocker is not None:
            return TerrainTraversalViolation(
                violation_code=TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value,
                message="Model cannot end through an enclosed Solid surface.",
                terrain_id=solid_blocker,
            )
        surfaces = feature.support_surfaces(
            no_overhang_required=feature_policy.no_overhang_required
        )
        touched_surfaces = tuple(
            surface
            for surface in surfaces
            if _model_endpoint_is_on_support_surface(end_model, surface)
        )
        if not touched_surfaces:
            if (
                end_pose.position.z > 0.0
                and feature_policy.no_overhang_required
                and _model_endpoint_intersects_feature_footprint(end_model, feature)
            ):
                return TerrainTraversalViolation(
                    violation_code=(
                        TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value
                    ),
                    message="Model endpoint has no valid support surface.",
                    terrain_id=feature.feature_id,
                )
            return None

        for surface in touched_surfaces:
            is_elevated_surface = surface.z_inches > 0.0
            if (
                feature_policy.endpoint_support_policy
                is TerrainEndpointSupportPolicy.NOT_ALLOWED_ON_TOP
            ):
                return TerrainTraversalViolation(
                    violation_code=TerrainEndpointViolationCode.END_ON_FORBIDDEN_TERRAIN.value,
                    message="Model cannot end on top of this terrain feature.",
                    terrain_id=feature.feature_id,
                    surface_id=surface.surface_id,
                )
            if (
                feature_policy.endpoint_support_policy
                is TerrainEndpointSupportPolicy.ALLOWED_ON_GROUND_FLOOR_ONLY
                and is_elevated_surface
            ):
                return TerrainTraversalViolation(
                    violation_code=(
                        TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT.value
                    ),
                    message="Model cannot end on an elevated surface for this terrain feature.",
                    terrain_id=feature.feature_id,
                    surface_id=surface.surface_id,
                )
            if (
                is_elevated_surface
                and feature_policy.ground_floor_only_unless_keyword
                and not (
                    set(self.movement_keywords) & set(feature_policy.upper_floor_allowed_keywords)
                )
            ):
                return TerrainTraversalViolation(
                    violation_code=TerrainEndpointViolationCode.UPPER_FLOOR_KEYWORD_FORBIDDEN.value,
                    message="Model lacks a keyword required to end on this upper floor.",
                    terrain_id=feature.feature_id,
                    surface_id=surface.surface_id,
                )
            support_containment_required = surface.no_overhang_required and (
                is_elevated_surface
                or feature_policy.endpoint_support_policy
                is TerrainEndpointSupportPolicy.ALLOWED_ON_TOP_WITH_NO_OVERHANG
            )
            if support_containment_required and not self.contact_footprint_available:
                return TerrainTraversalViolation(
                    violation_code=TerrainEndpointViolationCode.MANUAL_GEOMETRY_REQUIRED.value,
                    message=(
                        "No-overhang endpoint validation requires explicit contact-footprint "
                        "geometry."
                    ),
                    terrain_id=feature.feature_id,
                    surface_id=surface.surface_id,
                )
            if support_containment_required and not _model_base_is_fully_supported(
                end_model,
                surface,
            ):
                return TerrainTraversalViolation(
                    violation_code=(
                        TerrainEndpointViolationCode.BASE_OVERHANGS_SUPPORT_SURFACE.value
                    ),
                    message="Model base must not overhang the support surface.",
                    terrain_id=feature.feature_id,
                    surface_id=surface.surface_id,
                )
        return None

    def to_payload(self) -> TerrainPathLegalityContextPayload:
        payload: TerrainPathLegalityContextPayload = {
            "moving_model": self.moving_model.to_payload(),
            "witness": self.witness.to_payload(),
            "terrain": [terrain.to_payload() for terrain in self.terrain],
            "terrain_features": [feature.to_payload() for feature in self.terrain_features],
            "terrain_movement_policy": self.terrain_movement_policy.to_payload(),
            "movement_keywords": list(self.movement_keywords),
            "contact_footprint_available": self.contact_footprint_available,
            "can_traverse_ruins_walls": self.can_traverse_ruins_walls,
            "can_move_through_terrain": self.can_move_through_terrain,
            "horizontal_terrain_feature_transit": self.horizontal_terrain_feature_transit,
            "can_transit_all_terrain": self.can_transit_all_terrain,
            "terrain_as_if_absent_height_inches": self.terrain_as_if_absent_height_inches,
            "horizontal_terrain_transit_height_inches": (
                self.horizontal_terrain_transit_height_inches
            ),
            "has_fly": self.has_fly,
            "sample_interval_inches": self.sample_interval_inches,
        }
        if self.nonlevel_terrain_feature_transit:
            payload["nonlevel_terrain_feature_transit"] = True
        return payload

    @classmethod
    def from_payload(cls, payload: TerrainPathLegalityContextPayload) -> Self:
        return cls(
            moving_model=Model.from_payload(payload["moving_model"]),
            witness=PathWitness.from_payload(payload["witness"]),
            terrain=tuple(terrain_volume_from_payload(terrain) for terrain in payload["terrain"]),
            terrain_movement_policy=TerrainMovementPolicy.from_payload(
                payload["terrain_movement_policy"]
            ),
            terrain_features=tuple(
                TerrainFeatureDefinition.from_payload(feature)
                for feature in payload["terrain_features"]
            ),
            movement_keywords=tuple(payload["movement_keywords"]),
            contact_footprint_available=payload["contact_footprint_available"],
            can_traverse_ruins_walls=payload["can_traverse_ruins_walls"],
            can_move_through_terrain=payload["can_move_through_terrain"],
            horizontal_terrain_feature_transit=payload["horizontal_terrain_feature_transit"],
            nonlevel_terrain_feature_transit=payload.get("nonlevel_terrain_feature_transit", False),
            can_transit_all_terrain=payload["can_transit_all_terrain"],
            terrain_as_if_absent_height_inches=payload["terrain_as_if_absent_height_inches"],
            horizontal_terrain_transit_height_inches=payload[
                "horizontal_terrain_transit_height_inches"
            ],
            has_fly=payload["has_fly"],
            sample_interval_inches=payload["sample_interval_inches"],
        )


@dataclass(frozen=True, slots=True)
class PathFailure:
    reason: PathFailureReason
    message: str
    model_id: str | None = None
    blocker_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "reason", path_failure_reason_from_token(self.reason))
        object.__setattr__(
            self, "message", _validate_identifier("PathFailure message", self.message)
        )
        object.__setattr__(
            self,
            "model_id",
            _validate_optional_identifier("PathFailure model_id", self.model_id),
        )
        object.__setattr__(
            self,
            "blocker_id",
            _validate_optional_identifier("PathFailure blocker_id", self.blocker_id),
        )

    def to_payload(self) -> PathFailurePayload:
        return {
            "reason": self.reason.value,
            "message": self.message,
            "model_id": self.model_id,
            "blocker_id": self.blocker_id,
        }

    @classmethod
    def from_payload(cls, payload: PathFailurePayload) -> Self:
        return cls(
            reason=path_failure_reason_from_token(payload["reason"]),
            message=payload["message"],
            model_id=payload["model_id"],
            blocker_id=payload["blocker_id"],
        )


@dataclass(frozen=True, slots=True)
class PathMetrics:
    sampled_pose_count: int = 0
    model_collision_broadphase_check_count: int = 0
    model_collision_check_count: int = 0
    terrain_collision_broadphase_check_count: int = 0
    terrain_collision_check_count: int = 0
    engagement_broadphase_check_count: int = 0
    engagement_check_count: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "sampled_pose_count",
            _validate_non_negative_int("PathMetrics sampled_pose_count", self.sampled_pose_count),
        )
        object.__setattr__(
            self,
            "model_collision_broadphase_check_count",
            _validate_non_negative_int(
                "PathMetrics model_collision_broadphase_check_count",
                self.model_collision_broadphase_check_count,
            ),
        )
        object.__setattr__(
            self,
            "model_collision_check_count",
            _validate_non_negative_int(
                "PathMetrics model_collision_check_count",
                self.model_collision_check_count,
            ),
        )
        object.__setattr__(
            self,
            "terrain_collision_broadphase_check_count",
            _validate_non_negative_int(
                "PathMetrics terrain_collision_broadphase_check_count",
                self.terrain_collision_broadphase_check_count,
            ),
        )
        object.__setattr__(
            self,
            "terrain_collision_check_count",
            _validate_non_negative_int(
                "PathMetrics terrain_collision_check_count",
                self.terrain_collision_check_count,
            ),
        )
        object.__setattr__(
            self,
            "engagement_broadphase_check_count",
            _validate_non_negative_int(
                "PathMetrics engagement_broadphase_check_count",
                self.engagement_broadphase_check_count,
            ),
        )
        object.__setattr__(
            self,
            "engagement_check_count",
            _validate_non_negative_int(
                "PathMetrics engagement_check_count",
                self.engagement_check_count,
            ),
        )
        if self.model_collision_check_count > self.model_collision_broadphase_check_count:
            raise GeometryError("PathMetrics model exact checks cannot exceed broadphase checks.")
        if self.terrain_collision_check_count > self.terrain_collision_broadphase_check_count:
            raise GeometryError("PathMetrics terrain exact checks cannot exceed broadphase checks.")
        if self.engagement_check_count > self.engagement_broadphase_check_count:
            raise GeometryError(
                "PathMetrics engagement exact checks cannot exceed broadphase checks."
            )

    @property
    def model_collision_broadphase_rejection_count(self) -> int:
        return self.model_collision_broadphase_check_count - self.model_collision_check_count

    @property
    def terrain_collision_broadphase_rejection_count(self) -> int:
        return self.terrain_collision_broadphase_check_count - self.terrain_collision_check_count

    @property
    def engagement_broadphase_rejection_count(self) -> int:
        return self.engagement_broadphase_check_count - self.engagement_check_count

    def to_payload(self) -> PathMetricsPayload:
        return {
            "sampled_pose_count": self.sampled_pose_count,
            "model_collision_broadphase_check_count": (self.model_collision_broadphase_check_count),
            "model_collision_check_count": self.model_collision_check_count,
            "terrain_collision_broadphase_check_count": (
                self.terrain_collision_broadphase_check_count
            ),
            "terrain_collision_check_count": self.terrain_collision_check_count,
            "engagement_broadphase_check_count": self.engagement_broadphase_check_count,
            "engagement_check_count": self.engagement_check_count,
        }

    @classmethod
    def from_payload(cls, payload: PathMetricsPayload) -> Self:
        return cls(
            sampled_pose_count=payload["sampled_pose_count"],
            model_collision_broadphase_check_count=payload[
                "model_collision_broadphase_check_count"
            ],
            model_collision_check_count=payload["model_collision_check_count"],
            terrain_collision_broadphase_check_count=payload[
                "terrain_collision_broadphase_check_count"
            ],
            terrain_collision_check_count=payload["terrain_collision_check_count"],
            engagement_broadphase_check_count=payload["engagement_broadphase_check_count"],
            engagement_check_count=payload["engagement_check_count"],
        )


@dataclass(frozen=True, slots=True)
class PathResult:
    witness: PathWitness | None = None
    failure: PathFailure | None = None
    metrics: PathMetrics = field(default_factory=PathMetrics)

    def __post_init__(self) -> None:
        if (self.witness is None) == (self.failure is None):
            raise GeometryError("PathResult must contain exactly one witness or failure.")
        if self.witness is not None and type(self.witness) is not PathWitness:
            raise GeometryError("PathResult witness must be a PathWitness.")
        if self.failure is not None and type(self.failure) is not PathFailure:
            raise GeometryError("PathResult failure must be a PathFailure.")
        if type(self.metrics) is not PathMetrics:
            raise GeometryError("PathResult metrics must be PathMetrics.")

    @classmethod
    def valid(cls, witness: PathWitness, metrics: PathMetrics | None = None) -> Self:
        return cls(witness=witness, metrics=PathMetrics() if metrics is None else metrics)

    @classmethod
    def invalid(cls, failure: PathFailure, metrics: PathMetrics | None = None) -> Self:
        return cls(failure=failure, metrics=PathMetrics() if metrics is None else metrics)

    @property
    def is_valid(self) -> bool:
        return self.witness is not None

    def to_payload(self) -> PathResultPayload:
        return {
            "is_valid": self.is_valid,
            "witness": None if self.witness is None else self.witness.to_payload(),
            "failure": None if self.failure is None else self.failure.to_payload(),
            "metrics": self.metrics.to_payload(),
        }

    @classmethod
    def from_payload(cls, payload: PathResultPayload) -> Self:
        witness_payload = payload["witness"]
        failure_payload = payload["failure"]
        if payload["is_valid"]:
            if witness_payload is None or failure_payload is not None:
                raise GeometryError("Valid PathResult payload must include only witness.")
            return cls.valid(
                PathWitness.from_payload(witness_payload),
                metrics=PathMetrics.from_payload(payload["metrics"]),
            )
        if failure_payload is None or witness_payload is not None:
            raise GeometryError("Invalid PathResult payload must include only failure.")
        return cls.invalid(
            PathFailure.from_payload(failure_payload),
            metrics=PathMetrics.from_payload(payload["metrics"]),
        )


@dataclass(frozen=True, slots=True)
class PathQuery:
    unit_group: UnitGroup
    spatial_index: SpatialIndex
    witness: PathWitness
    movement_envelope: MovementEnvelope
    collision_set: CollisionSet

    def __post_init__(self) -> None:
        if type(self.unit_group) is not UnitGroup:
            raise GeometryError("PathQuery unit_group must be a UnitGroup.")
        if type(self.spatial_index) is not SpatialIndex:
            raise GeometryError("PathQuery spatial_index must be a SpatialIndex.")
        if type(self.witness) is not PathWitness:
            raise GeometryError("PathQuery witness must be a PathWitness.")
        if type(self.movement_envelope) is not MovementEnvelope:
            raise GeometryError("PathQuery movement_envelope must be a MovementEnvelope.")
        if type(self.collision_set) is not CollisionSet:
            raise GeometryError("PathQuery collision_set must be a CollisionSet.")

    def evaluate(self) -> PathResult:
        expected_model_ids = self.unit_group.model_ids_for_movement()
        if tuple(sorted(self.witness.model_ids())) != tuple(sorted(expected_model_ids)):
            return _invalid(
                PathFailureReason.GROUP_MISMATCH,
                "PathWitness model IDs must match the moving UnitGroup alive model IDs.",
            )

        indexed_models = {model.model_id: model for model in self.spatial_index.models}
        final_models: list[Model] = []
        metrics = _PathMetricCounts()

        for model_id in expected_model_ids:
            current_model = indexed_models.get(model_id)
            if current_model is None:
                return _invalid(
                    PathFailureReason.MISSING_MODEL,
                    "PathWitness references a model missing from the spatial index.",
                    model_id=model_id,
                    metrics=metrics.to_metrics(),
                )

            path = self.witness.poses_for_model(model_id)
            if path[0] != current_model.pose:
                return _invalid(
                    PathFailureReason.STARTING_POSE_MISMATCH,
                    "PathWitness must start at the current model pose.",
                    model_id=model_id,
                    metrics=metrics.to_metrics(),
                )
            if is_degenerate_endpoint_only_real_movement_path(path):
                return _invalid(
                    PathFailureReason.ENDPOINT_ONLY_PATH,
                    "PathWitness must not repeat only endpoint poses.",
                    model_id=model_id,
                    metrics=metrics.to_metrics(),
                )
            movement_distance_witness = self.movement_envelope.movement_distance_witness(
                model=current_model,
                poses=path,
            )
            if not movement_distance_witness.is_within_budget:
                return _invalid(
                    PathFailureReason.MOVEMENT_DISTANCE_EXCEEDED,
                    "PathWitness exceeds the movement envelope distance.",
                    model_id=model_id,
                    metrics=metrics.to_metrics(),
                )

            sampled_path = self.movement_envelope.sampled_path(path)
            sampled_path = hull_contact_samples(
                current_model,
                sampled_path,
                self.collision_set.terrain_blockers,
                self.collision_set.model_blockers,
            )
            metrics.sampled_pose_count += len(sampled_path)
            for sampled_index, sampled_pose in enumerate(sampled_path):
                sampled_model = _model_at_pose(current_model, sampled_pose)
                collision_model = sampled_model
                if sampled_index != len(sampled_path) - 1:
                    collision_model = transit_model(sampled_model)
                model_collision = self.collision_set.model_collision_query(collision_model)
                metrics.model_collision_broadphase_check_count += (
                    model_collision.broadphase_check_count
                )
                metrics.model_collision_check_count += model_collision.exact_check_count
                if model_collision.blocker_ids:
                    return _invalid(
                        PathFailureReason.MODEL_COLLISION,
                        "PathWitness collides with a model blocker.",
                        model_id=model_id,
                        blocker_id=model_collision.blocker_ids[0],
                        metrics=metrics.to_metrics(),
                    )
                terrain_collision = self.collision_set.terrain_collision_query(collision_model)
                metrics.terrain_collision_broadphase_check_count += (
                    terrain_collision.broadphase_check_count
                )
                metrics.terrain_collision_check_count += terrain_collision.exact_check_count
                if terrain_collision.blocker_ids:
                    return _invalid(
                        PathFailureReason.TERRAIN_COLLISION,
                        "PathWitness collides with terrain.",
                        model_id=model_id,
                        blocker_id=terrain_collision.blocker_ids[0],
                        metrics=metrics.to_metrics(),
                    )
                engagement = self.collision_set.engagement_query(
                    sampled_model,
                    horizontal_inches=self.movement_envelope.engagement_horizontal_inches,
                    vertical_inches=self.movement_envelope.engagement_vertical_inches,
                )
                metrics.engagement_broadphase_check_count += engagement.broadphase_check_count
                metrics.engagement_check_count += engagement.exact_check_count
                if engagement.blocker_ids:
                    return _invalid(
                        PathFailureReason.ENGAGEMENT_RANGE,
                        "PathWitness enters engagement range.",
                        model_id=model_id,
                        blocker_id=engagement.blocker_ids[0],
                        metrics=metrics.to_metrics(),
                    )

            final_models.append(_model_at_pose(current_model, path[-1]))

        moving_overlap = _moving_models_overlap(tuple(final_models))
        if moving_overlap is not None:
            first_model_id, second_model_id = moving_overlap
            return _invalid(
                PathFailureReason.SELF_COLLISION,
                "PathWitness final poses overlap moving models.",
                model_id=first_model_id,
                blocker_id=second_model_id,
                metrics=metrics.to_metrics(),
            )

        if not self.movement_envelope.models_are_coherent(tuple(final_models)):
            return _invalid(
                PathFailureReason.COHERENCY,
                "PathWitness final poses fail model coherency.",
                metrics=metrics.to_metrics(),
            )

        return PathResult.valid(self.witness, metrics=metrics.to_metrics())

    def to_payload(self) -> PathQueryPayload:
        return {
            "unit_group": self.unit_group.to_payload(),
            "spatial_index": self.spatial_index.to_payload(),
            "witness": self.witness.to_payload(),
            "movement_envelope": self.movement_envelope.to_payload(),
            "collision_set": self.collision_set.to_payload(),
        }

    @classmethod
    def from_payload(cls, payload: PathQueryPayload) -> Self:
        return cls(
            unit_group=UnitGroup.from_payload(payload["unit_group"]),
            spatial_index=SpatialIndex.from_payload(payload["spatial_index"]),
            witness=PathWitness.from_payload(payload["witness"]),
            movement_envelope=MovementEnvelope.from_payload(payload["movement_envelope"]),
            collision_set=CollisionSet.from_payload(payload["collision_set"]),
        )


def path_failure_reason_from_token(token: object) -> PathFailureReason:
    if type(token) is PathFailureReason:
        return token
    if type(token) is not str:
        raise GeometryError("PathFailure reason token must be a string.")
    try:
        return PathFailureReason(token)
    except ValueError as exc:
        raise GeometryError(f"Unsupported PathFailure reason token: {token}.") from exc


def _validate_model_path(value: object) -> ModelPath:
    if type(value) is not tuple:
        raise GeometryError("PathWitness model_paths must contain model_id/path pairs.")
    path = cast(tuple[object, object], value)
    if len(path) != 2:
        raise GeometryError("PathWitness model_paths must contain model_id/path pairs.")
    model_id, poses = path
    return (_validate_identifier("PathWitness model_id", model_id), _validate_pose_tuple(poses))


def _validate_pose_tuple(value: object) -> tuple[Pose, ...]:
    if type(value) is not tuple:
        raise GeometryError("PathWitness poses must be a tuple.")
    pose_values = cast(tuple[object, ...], value)
    poses = tuple(validate_pose("PathWitness pose", pose) for pose in pose_values)
    if len(poses) < 2:
        raise GeometryError("PathWitness poses must contain at least two poses.")
    return poses


def _validate_unique_model_path_ids(paths: tuple[ModelPath, ...]) -> None:
    seen: set[str] = set()
    for model_id, _poses in paths:
        if model_id in seen:
            raise GeometryError("PathWitness model_paths must not contain duplicate model IDs.")
        seen.add(model_id)


def _straight_line_pose_path(*, start_pose: Pose, end_pose: Pose) -> tuple[Pose, Pose]:
    start = validate_pose("PathWitness start_pose", start_pose)
    end = validate_pose("PathWitness end_pose", end_pose)
    if start == end:
        raise GeometryError("PathWitness straight-line endpoints must not match.")
    return (start, end)


_validate_identifier = IdentifierValidator(GeometryError)


def _validate_optional_identifier(field_name: str, value: object | None) -> str | None:
    if value is None:
        return None
    return _validate_identifier(field_name, value)


def _validate_non_negative_int(field_name: str, value: object) -> int:
    if type(value) is not int:
        raise GeometryError(f"{field_name} must be an integer.")
    if value < 0:
        raise GeometryError(f"{field_name} must not be negative.")
    return value


def _validate_positive_number(field_name: str, value: object) -> float:
    number = _validate_finite_number(field_name, value)
    if number <= 0.0:
        raise GeometryError(f"{field_name} must be greater than 0.")
    return number


def _validate_non_negative_number(field_name: str, value: object) -> float:
    number = _validate_finite_number(field_name, value)
    if number < 0.0:
        raise GeometryError(f"{field_name} must not be negative.")
    return number


def _validate_optional_non_negative_number(
    field_name: str,
    value: object | None,
) -> float | None:
    if value is None:
        return None
    return _validate_non_negative_number(field_name, value)


def _validate_finite_number(field_name: str, value: object) -> float:
    if not isinstance(value, int | float) or type(value) is bool:
        raise GeometryError(f"{field_name} must be a number.")
    number = float(value)
    if not math.isfinite(number):
        raise GeometryError(f"{field_name} must be finite.")
    return number


def _validate_bool(field_name: str, value: object) -> None:
    if type(value) is not bool:
        raise GeometryError(f"{field_name} must be a bool.")


def _validate_terrain_tuple(field_name: str, values: object) -> tuple[TerrainVolume, ...]:
    if type(values) is not tuple:
        raise GeometryError(f"{field_name} must be a tuple.")
    terrain_values = tuple(
        _validate_terrain(f"{field_name} terrain", value)
        for value in cast(tuple[object, ...], values)
    )
    seen: set[str] = set()
    for terrain in terrain_values:
        if terrain.terrain_id in seen:
            raise GeometryError(f"{field_name} must not contain duplicate terrain IDs.")
        seen.add(terrain.terrain_id)
    return tuple(sorted(terrain_values, key=lambda terrain: terrain.terrain_id))


def _validate_terrain_feature_tuple(
    field_name: str,
    values: object,
) -> tuple[TerrainFeatureDefinition, ...]:
    if type(values) is not tuple:
        raise GeometryError(f"{field_name} must be a tuple.")
    features = tuple(
        _validate_terrain_feature(f"{field_name} feature", value)
        for value in cast(tuple[object, ...], values)
    )
    seen: set[str] = set()
    for feature in features:
        if feature.feature_id in seen:
            raise GeometryError(f"{field_name} must not contain duplicate feature IDs.")
        seen.add(feature.feature_id)
    return tuple(sorted(features, key=lambda feature: feature.feature_id))


def _validate_terrain_feature(field_name: str, value: object) -> TerrainFeatureDefinition:
    if type(value) is not TerrainFeatureDefinition:
        raise GeometryError(f"{field_name} must be a TerrainFeatureDefinition.")
    return value


def _validate_keyword_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GeometryError(f"{field_name} must be a tuple.")
    keywords: list[str] = []
    seen: set[str] = set()
    for value in cast(tuple[object, ...], values):
        keyword = _validate_identifier(f"{field_name} keyword", value)
        keyword = keyword.upper().replace(" ", "_").replace("-", "_")
        if keyword in seen:
            raise GeometryError(f"{field_name} must not contain duplicate keywords.")
        seen.add(keyword)
        keywords.append(keyword)
    return tuple(sorted(keywords))


def _validate_terrain_traversal_violation_tuple(
    values: object,
) -> tuple[TerrainTraversalViolation, ...]:
    if type(values) is not tuple:
        raise GeometryError("TerrainPathLegalityResult violations must be a tuple.")
    return tuple(
        _validate_terrain_traversal_violation("TerrainPathLegalityResult violation", value)
        for value in cast(tuple[object, ...], values)
    )


def _validate_terrain_traversal_violation(
    field_name: str,
    value: object,
) -> TerrainTraversalViolation:
    if type(value) is not TerrainTraversalViolation:
        raise GeometryError(f"{field_name} must be a TerrainTraversalViolation.")
    return value


def _validate_terrain_path_segment_tuple(
    values: object,
) -> tuple[TerrainPathSegment, ...]:
    if type(values) is not tuple:
        raise GeometryError("TerrainPathLegalityResult segments must be a tuple.")
    segments = tuple(
        _validate_terrain_path_segment("TerrainPathLegalityResult segment", value)
        for value in cast(tuple[object, ...], values)
    )
    return tuple(sorted(segments, key=lambda segment: segment.terrain_id))


def _validate_terrain_path_segment(
    field_name: str,
    value: object,
) -> TerrainPathSegment:
    if type(value) is not TerrainPathSegment:
        raise GeometryError(f"{field_name} must be a TerrainPathSegment.")
    return value


def _validate_terrain(field_name: str, value: object) -> TerrainVolume:
    if not isinstance(value, TerrainVolume):
        raise GeometryError(f"{field_name} must be a TerrainVolume.")
    return value


@dataclass(slots=True)
class _PathMetricCounts:
    sampled_pose_count: int = 0
    model_collision_broadphase_check_count: int = 0
    model_collision_check_count: int = 0
    terrain_collision_broadphase_check_count: int = 0
    terrain_collision_check_count: int = 0
    engagement_broadphase_check_count: int = 0
    engagement_check_count: int = 0

    def to_metrics(self) -> PathMetrics:
        return PathMetrics(
            sampled_pose_count=self.sampled_pose_count,
            model_collision_broadphase_check_count=self.model_collision_broadphase_check_count,
            model_collision_check_count=self.model_collision_check_count,
            terrain_collision_broadphase_check_count=self.terrain_collision_broadphase_check_count,
            terrain_collision_check_count=self.terrain_collision_check_count,
            engagement_broadphase_check_count=self.engagement_broadphase_check_count,
            engagement_check_count=self.engagement_check_count,
        )


@dataclass(slots=True)
class _PathValidationMetricCounts:
    sampled_pose_count: int = 0
    model_collision_check_count: int = 0
    terrain_collision_check_count: int = 0
    engagement_check_count: int = 0


def _model_at_pose(model: Model, pose: Pose) -> Model:
    return replace(model, pose=pose)


def _terrain_path_segment(
    *,
    terrain_id: str,
    traversal_mode: TerrainTraversalMode,
    path: tuple[Pose, ...],
    touching_poses: tuple[Pose, ...],
    policy: TerrainMovementPolicy,
) -> TerrainPathSegment:
    horizontal_distance = _path_horizontal_distance(path)
    vertical_distance = _path_vertical_distance(path)
    if traversal_mode is TerrainTraversalMode.AIR_PATH:
        counted_distance = _path_3d_distance(path)
        air_path_measurement_pending = policy.fly_uses_air_path_measurement
    elif traversal_mode is TerrainTraversalMode.CLIMB and policy.climb_vertical_distance_counts:
        counted_distance = horizontal_distance + vertical_distance
        air_path_measurement_pending = False
    else:
        counted_distance = horizontal_distance
        air_path_measurement_pending = False
    return TerrainPathSegment(
        terrain_id=terrain_id,
        traversal_mode=traversal_mode,
        start_pose=touching_poses[0],
        end_pose=touching_poses[-1],
        horizontal_distance_inches=horizontal_distance,
        vertical_distance_inches=vertical_distance,
        counted_distance_inches=counted_distance,
        air_path_measurement_pending=air_path_measurement_pending,
    )


def _model_horizontally_intersects_terrain(model: Model, terrain: TerrainVolume) -> bool:
    return shapely_backend.footprint_for_terrain(terrain).intersects(
        shapely_backend.footprint_for_base(model.base, model.pose)
    )


def _model_endpoint_is_on_support_surface(
    model: Model,
    surface: TerrainSupportSurface,
) -> bool:
    if not math.isclose(model.pose.position.z, surface.z_inches):
        return False
    return shapely_backend.base_footprint_intersects_polygon(
        model.base,
        model.pose,
        surface.footprint_polygon(),
    )


def _endpoint_is_supported_by_feature_surface(
    *,
    feature: TerrainFeatureDefinition,
    terrain: TerrainVolume,
    end_model: Model,
) -> bool:
    for surface in feature.support_surfaces(no_overhang_required=False):
        if terrain.terrain_id != f"{feature.feature_id}:{surface.surface_id}":
            continue
        if _model_endpoint_is_on_support_surface(end_model, surface):
            return True
    return False


def _model_endpoint_intersects_feature_footprint(
    model: Model,
    feature: TerrainFeatureDefinition,
) -> bool:
    return shapely_backend.base_footprint_intersects_polygon(
        model.base,
        model.pose,
        feature.rules_footprint_points(),
    )


def _model_base_is_fully_supported(
    model: Model,
    surface: TerrainSupportSurface,
) -> bool:
    return shapely_backend.base_footprint_within_polygon(
        model.base,
        model.pose,
        surface.footprint_polygon(),
    )


def _pose_is_mid_climb(pose: Pose, terrain: TerrainVolume, model: Model) -> bool:
    model_at_end = _model_at_pose(model, pose)
    if not _model_horizontally_intersects_terrain(model_at_end, terrain):
        return False
    bottom_z = pose.position.z
    terrain_bottom, terrain_top = terrain.vertical_interval()
    return terrain_bottom < bottom_z < terrain_top and not math.isclose(bottom_z, terrain_top)


def _path_reaches_or_clears_terrain_top(
    touching_poses: tuple[Pose, ...],
    terrain: TerrainVolume,
) -> bool:
    terrain_top = terrain.top_z_inches()
    return any(
        pose.position.z > terrain_top or math.isclose(pose.position.z, terrain_top)
        for pose in touching_poses
    )


def _sampled_pose_path(
    poses: tuple[Pose, ...],
    *,
    sample_interval_inches: float,
) -> tuple[Pose, ...]:
    path = _validate_pose_tuple(poses)
    interval = _validate_positive_number("sample_interval_inches", sample_interval_inches)
    sampled: list[Pose] = [path[0]]
    previous = path[0]
    for pose in path[1:]:
        distance = previous.distance_3d_to(pose)
        steps = max(1, math.ceil(distance / interval))
        for step in range(1, steps + 1):
            sampled.append(_interpolate_pose(previous, pose, step / steps))
        previous = pose
    return tuple(sampled)


def _model_is_within_battlefield(
    model: Model,
    *,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
) -> bool:
    return model_is_within_battlefield_footprint(
        model,
        battlefield_width_inches=battlefield_width_inches,
        battlefield_depth_inches=battlefield_depth_inches,
    )


def model_is_within_battlefield_footprint(
    model: Model,
    *,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
) -> bool:
    if type(model) is not Model:
        raise GeometryError("Battlefield containment requires a geometry Model.")
    width = _validate_positive_number("battlefield_width_inches", battlefield_width_inches)
    depth = _validate_positive_number("battlefield_depth_inches", battlefield_depth_inches)
    for piece in physical_prisms(transit_model(model)):
        min_x, min_y, max_x, max_y = shapely_backend.footprint_for_base(
            piece.base, piece.pose
        ).bounds
        if min_x < 0.0 or min_y < 0.0 or max_x > width or max_y > depth:
            return False
    return True


def _models_are_in_enemy_engagement_range(
    first: Model,
    second: Model,
    *,
    horizontal_inches: float,
    vertical_inches: float,
) -> bool:
    return first.is_within_engagement_range(
        second,
        horizontal_inches=horizontal_inches,
        vertical_inches=vertical_inches,
    )


def _invalid_path_validation(
    violation_code: str,
    message: str,
    *,
    model_id: str | None,
    blocker_id: str | None = None,
    metrics: _PathValidationMetricCounts,
    movement_distance_witness: MovementDistanceWitness,
) -> PathValidationResult:
    return PathValidationResult.invalid(
        PathConstraintViolation(
            violation_code=violation_code,
            message=message,
            model_id=model_id,
            blocker_id=blocker_id,
        ),
        sampled_pose_count=metrics.sampled_pose_count,
        model_collision_check_count=metrics.model_collision_check_count,
        terrain_collision_check_count=metrics.terrain_collision_check_count,
        engagement_check_count=metrics.engagement_check_count,
        movement_distance_witness=movement_distance_witness,
    )


def _has_non_endpoint_interior_pose(path: tuple[Pose, ...]) -> bool:
    start = path[0]
    end = path[-1]
    return any(pose != start and pose != end for pose in path[1:-1])


def is_degenerate_endpoint_only_real_movement_path(path: tuple[Pose, ...]) -> bool:
    poses = _validate_pose_tuple(path)
    if _is_zero_displacement_path(poses):
        return False
    if len(poses) == 2:
        return False
    return not _has_non_endpoint_interior_pose(poses)


def _is_zero_displacement_path(path: tuple[Pose, ...]) -> bool:
    start = path[0]
    return all(pose == start for pose in path[1:])


def _moving_models_overlap(models: tuple[Model, ...]) -> tuple[str, str] | None:
    for index, first in enumerate(models):
        for second in models[index + 1 :]:
            if _models_overlap_with_volume(first, second):
                return (first.model_id, second.model_id)
    return None


def _invalid(
    reason: PathFailureReason,
    message: str,
    model_id: str | None = None,
    blocker_id: str | None = None,
    metrics: PathMetrics | None = None,
) -> PathResult:
    return PathResult.invalid(
        PathFailure(
            reason=reason,
            message=message,
            model_id=model_id,
            blocker_id=blocker_id,
        ),
        metrics=metrics,
    )
