"""Validation-local footprint preparation; no legality or prefix results are cached."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.base import BaseShape, RectangularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.path_measurement import interpolate_pose
from warhammer40k_core.geometry.physical_model import physical_prisms
from warhammer40k_core.geometry.physical_predicates import hull_contact_fraction
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainVolume
from warhammer40k_core.geometry.volume import Model, ModelVolume

type Bounds = tuple[float, float, float, float]
type PreparedSample = tuple[Pose, shapely_backend.FootprintGeometry, Bounds]


def hull_contact_samples(
    model: Model,
    sampled: tuple[Pose, ...],
    terrain: tuple[TerrainVolume, ...],
    blockers: tuple[Model, ...] = (),
    *,
    battlefield: tuple[float, float] | None = None,
    engagement_enemies: tuple[Model, ...] = (),
    engagement_range: float = 0,
) -> tuple[Pose, ...]:
    """Insert interior witnesses for horizontal sweeps without changing the authored path."""
    if not model.body_parts and not blockers:
        return sampled
    projections = tuple(p for p in model.body_parts if p.is_hull_projection)
    if not projections:
        # An ordinary mover can sweep across a parked multipart hull too.
        blockers = tuple(b for b in blockers if any(p.is_hull_projection for p in b.body_parts))
        if not blockers:
            return sampled
        terrain = ()
        battlefield = None
    obstacles: tuple[tuple[BaseShape, Pose], ...] = tuple(
        (
            RectangularBase(t.width, t.depth),
            Pose.at(t.bottom_center.x, t.bottom_center.y, facing_degrees=t.rotation_degrees),
        )
        for t in terrain
    ) + tuple(
        (piece.base, piece.pose) for blocker in blockers for piece in physical_prisms(blocker)
    )
    edges: tuple[tuple[BaseShape, Pose], ...] = ()
    if battlefield is not None:
        # A translating footprint stays in the convex board if both endpoints do.
        # During a turn an offset projection can swing out and back. Sweep
        # against the exterior only so touching the board boundary stays legal.
        width, depth = battlefield
        edges = (
            (RectangularBase(width, depth), Pose.at(-width / 2, depth / 2)),
            (RectangularBase(width, depth), Pose.at(width * 1.5, depth / 2)),
            (RectangularBase(width, depth), Pose.at(width / 2, -depth / 2)),
            (RectangularBase(width, depth), Pose.at(width / 2, depth * 1.5)),
        )
    ranges = tuple(
        (piece.base, piece.pose)
        for blocker in blockers
        if engagement_range and blocker in engagement_enemies
        for piece in blocker.rules_distance_subjects()
    )
    result = [sampled[0]]
    for start, end in pairwise(sampled):
        if start.position.z == end.position.z:
            times: set[float] = set()
            candidates = obstacles if start.facing == end.facing else obstacles + edges
            for base, pose, clearance in (
                *((b, p, 0.0) for b, p in candidates),
                *((b, p, engagement_range) for b, p in ranges),
            ):
                for part in (None, *projections):
                    t = hull_contact_fraction(
                        model.base if part is None else part.base,
                        start,
                        end,
                        base,
                        pose,
                        part,
                        clearance=clearance,
                    )
                    if t is not None and 0 < t < 1:
                        times.add(t)
            result.extend(interpolate_pose(start, end, t) for t in sorted(times))
        result.append(end)
    return tuple(result)


def transit_intersects_terrain(model: Model, terrain: TerrainVolume) -> bool:
    if not model.body_parts:
        return terrain.intersects_model(model)
    if terrain.intersects_model(model):
        return True
    return any(
        p.is_hull_projection
        and terrain.intersects_model(
            Model(model.model_id, p.pose_at(model.pose), p.base, ModelVolume(p.height_inches))
        )
        for p in model.body_parts
    )


@dataclass(frozen=True, slots=True)
class TerrainPathFootprints:
    """Own immutable inputs for exactly one complete terrain validation call.

    Lazy preparation preserves the no-terrain and beneath-lintel fast paths.
    Its storage is bounded by the current sampled path and discarded with the
    validation, so new paths, models, terrain and games cannot inherit results.
    """

    base: BaseShape
    sampled_path: tuple[Pose, ...]
    body_parts: tuple[ModelBodyPart, ...] = ()
    _samples: tuple[PreparedSample, ...] | None = field(
        default=None, init=False, repr=False, compare=False
    )

    def touching_poses(self, terrain: TerrainVolume) -> tuple[Pose, ...]:
        samples = self._samples
        if samples is None:
            footprints = tuple(
                (pose, shapely_backend.footprint_for_base(self.base, pose))
                for pose in self.sampled_path
            )
            samples = tuple((pose, footprint, footprint.bounds) for pose, footprint in footprints)
            object.__setattr__(self, "_samples", samples)
        footprint = shapely_backend.footprint_for_terrain(terrain)
        bounds = footprint.bounds
        # Bounds come from the same exact geometries as the narrow phase. Strict
        # separation alone rejects; touching bounds still execute intersects.
        touched = tuple(
            pose
            for pose, sample, sample_bounds in samples
            if not (
                sample_bounds[2] < bounds[0]
                or bounds[2] < sample_bounds[0]
                or sample_bounds[3] < bounds[1]
                or bounds[3] < sample_bounds[1]
            )
            and footprint.intersects(sample)
        )
        if not self.body_parts or not any(p.is_hull_projection for p in self.body_parts):
            return touched
        # Keep the model's own pose and count each touched pose once, even
        # where adjacent hull pieces overlap a single wall.
        hit = set(touched)
        return tuple(
            pose
            for pose in self.sampled_path
            if pose in hit
            or any(
                p.is_hull_projection
                and footprint.intersects(
                    shapely_backend.footprint_for_base(p.base, p.pose_at(pose))
                )
                for p in self.body_parts
            )
        )
