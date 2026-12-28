"""Validation-local footprint preparation; no legality or prefix results are cached."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.base import BaseShape, RectangularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.path_measurement import interpolate_pose
from warhammer40k_core.geometry.physical_model import physical_prisms, projected_footprint
from warhammer40k_core.geometry.physical_predicates import hull_contact_fraction
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainVolume
from warhammer40k_core.geometry.volume import Model, ModelVolume

type Bounds = tuple[float, float, float, float]
type PreparedSample = tuple[Pose, shapely_backend.FootprintGeometry, Bounds]


def _part_contact(
    model: Model, part: ModelBodyPart | None, start: Pose, end: Pose, piece: Model
) -> float | None:
    """Sweep the moving base or hull projection only while heights overlap."""
    base = model.base if part is None else part.base
    offset = 0.0 if part is None else part.bottom_inches
    bottom = start.position.z + offset
    height = model.volume.height if part is None else part.height_inches
    low, high = piece.volume.vertical_interval(piece.pose)
    dz = end.position.z - start.position.z
    if dz == 0:
        if bottom > high or bottom + height < low:
            return None
        plan, pose = projected_footprint(piece, vertical_interval=(bottom, bottom + height))
        return hull_contact_fraction(base, start, end, plan, pose, part)

    # Clip before taking a planar witness. The path can enter a blocker's
    # XY plan before it climbs into the solid, or clear it before descending.
    def side(t: float) -> int:
        z = start.position.z + dz * t + offset
        return -1 if z + height < low else 1 if z > high else 0

    def clip(edge: float, other: float, outside: int) -> float:
        # Use the same order of floating-point operations as interpolate_pose,
        # pose_at and vertical_interval. The side is monotone, so bisection to
        # adjacent representable parameters retains even an isolated contact.
        if outside == 0:
            return edge
        while True:
            mid = (edge + other) / 2
            if mid in (edge, other):
                return other
            if side(mid) == outside:
                edge = mid
            else:
                other = mid

    first, last = side(0), side(1)
    if first == last != 0:
        return None
    enter, leave = clip(0, 1, first), clip(1, 0, last)
    if enter > leave:
        return None

    def parameter(t: float) -> float:
        return leave if t == 1 else enter + t * (leave - enter)

    def section_at(t: float) -> tuple[BaseShape, Pose]:
        z = start.position.z + dz * parameter(t) + offset
        return projected_footprint(piece, vertical_interval=(z, z + height))

    hit = hull_contact_fraction(
        base,
        interpolate_pose(start, end, enter),
        interpolate_pose(start, end, leave),
        piece.base,
        piece.pose,
        part,
        section_at=section_at if piece.volume.section is not None else None,
    )
    return None if hit is None else parameter(hit)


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
    """Insert interior witnesses for physical sweeps without changing the authored path."""
    if not model.body_parts and not blockers:
        return sampled
    projections = tuple(p for p in model.body_parts if p.is_hull_projection)
    if not projections:
        # Moving based overhangs are omitted, but all stationary parts
        # can obstruct the moving base, including raised parts on a base.
        blockers = tuple(b for b in blockers if b.body_parts)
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
    )
    pieces = tuple(piece for blocker in blockers for piece in physical_prisms(blocker))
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
        times: set[float] = set()
        for part in (None, *projections):
            for piece in pieces:
                contact = _part_contact(model, part, start, end, piece)
                if contact is not None and 0 < contact < 1:
                    times.add(contact)
        if start.position.z == end.position.z:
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

    def transit_poses(
        self, terrain: TerrainVolume, model: Model, path: tuple[Pose, ...]
    ) -> tuple[Pose, ...]:
        """A high lintel may intersect only one raised projection, or pass above a low one."""
        low, high = terrain.vertical_interval()
        if any(
            p.is_hull_projection and (p.bottom_inches or p.height_inches != model.volume.height)
            for p in self.body_parts
        ):
            wall = shapely_backend.footprint_for_terrain(terrain)

            def intersects(base: BaseShape, pose: Pose, height: float) -> bool:
                return (
                    pose.position.z + height > low
                    and pose.position.z < high
                    and wall.intersects(shapely_backend.footprint_for_base(base, pose))
                )

            return tuple(
                pose
                for pose in self.sampled_path
                if intersects(model.base, pose, model.volume.height)
                or any(
                    p.is_hull_projection and intersects(p.base, p.pose_at(pose), p.height_inches)
                    for p in self.body_parts
                )
            )
        if all(pose.position.z + model.volume.height <= low for pose in path):
            return ()
        return self.touching_poses(terrain)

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
