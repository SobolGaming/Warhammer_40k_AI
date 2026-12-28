"""Shared body-aware physical queries.

Ordinary rules distances use the support base. A model marked to measure every
part, used for based FRAME models, contributes its body prisms as well.
"""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from warhammer40k_core.geometry.terrain import TerrainVolume

from warhammer40k_core.geometry.base import BaseShape, CircularBase, RectangularBase
from warhammer40k_core.geometry.physical_predicates import (
    hull_contact_fraction,
    moving_footprint_crosses,
    physical_footprints_overlap,
    physical_footprints_within,
)
from warhammer40k_core.geometry.pose import GeometryError, Pose
from warhammer40k_core.geometry.section_contact import section_contact
from warhammer40k_core.geometry.volume import Model, ModelVolume


def collision_geometry_is_rotation_invariant(model: Model) -> bool:
    """Only concentric circular prisms can safely omit candidate rotations.

    This is a sufficient condition: overlapping asymmetric parts may happen to
    form a symmetric union, but retaining rotations for them is harmless.
    """
    return isinstance(model.base, CircularBase) and all(
        isinstance(part.base, CircularBase)
        and part.offset_x_inches == 0.0
        and part.offset_y_inches == 0.0
        for part in model.body_parts
    )


def physical_prisms(model: Model) -> tuple[Model, ...]:
    if not model.body_parts:
        return (model,)
    return (
        replace(model, body_parts=()),
        *(
            Model(
                model_id=model.model_id,
                pose=part.pose_at(model.pose),
                base=part.base,
                volume=ModelVolume(part.height_inches, part.section),
            )
            for part in model.body_parts
        ),
    )


def physical_radius(model: Model) -> float:
    return (
        max(
            model.base.max_radius(),
            *(
                math.hypot(p.offset_x_inches, p.offset_y_inches) + p.base.max_radius()
                for p in model.body_parts
            ),
        )
        if model.body_parts
        else model.base.max_radius()
    )


def physical_top(model: Model) -> float:
    return (
        model.pose.position.z
        + max(
            model.volume.height,
            *(part.bottom_inches + part.height_inches for part in model.body_parts),
        )
        if model.body_parts
        else model.pose.position.z + model.volume.height
    )


def models_overlap_physically(first: Model, second: Model) -> bool:
    if first.pose.distance_2d_to(second.pose) >= physical_radius(first) + physical_radius(second):
        return False
    if (
        not first.body_parts
        and not second.body_parts
        and first.volume.section is None
        and second.volume.section is None
    ):
        return first.volume.vertical_gap_to(
            first.pose, second.volume, second.pose
        ) == 0.0 and first.base_overlaps(second)
    return any(
        a.volume.vertical_gap_to(a.pose, b.volume, b.pose) == 0.0
        and (
            section_contact(a, b)
            if a.volume.section is not None or b.volume.section is not None
            else physical_footprints_overlap(a.base, a.pose, b.base, b.pose)
        )
        for a in physical_prisms(first)
        for b in physical_prisms(second)
    )


def model_parts_distance(first: Model, second: Model) -> float:
    return min(a.range_to(b) for a in physical_prisms(first) for b in physical_prisms(second))


def transit_model(model: Model) -> Model:
    """Remove based overhangs while retaining separate hull projections."""
    if not model.body_parts or all(p.is_hull_projection for p in model.body_parts):
        return model
    return replace(model, body_parts=tuple(p for p in model.body_parts if p.is_hull_projection))


def base_crosses_physical_model(moving: Model, blocker: Model) -> bool:
    """Core movement uses the moving base in transit, and full models at the end."""
    return models_overlap_physically(transit_model(moving), blocker)


def body_intersects_terrain_endpoint(
    model: Model, terrain: tuple[TerrainVolume, ...]
) -> str | None:
    """A support-base exception cannot permit a body part through a wall/ceiling."""
    for part in physical_prisms(model)[1:] if model.body_parts else ():
        bottom, top = part.volume.vertical_interval(part.pose)
        for volume in terrain:
            if bottom >= volume.top_z_inches() or top <= volume.bottom_center.z:
                continue
            if body_hits_wall(part, volume):
                return volume.terrain_id
    return None


def model_parts_within(first: Model, second: Model, distance_inches: float) -> bool:
    for a in physical_prisms(first):
        for b in physical_prisms(second):
            vertical = a.volume.vertical_gap_to(a.pose, b.volume, b.pose)
            if vertical > distance_inches:
                continue
            if a.volume.section is not None or b.volume.section is not None:
                if section_contact(a, b, distance=distance_inches):
                    return True
                continue
            horizontal = math.sqrt(max(0.0, distance_inches**2 - vertical**2))
            if physical_footprints_within(a.base, a.pose, b.base, b.pose, horizontal):
                return True
    return False


def projected_footprint(
    prism: Model, *, vertical_interval: tuple[float, float] | None = None
) -> tuple[BaseShape, Pose]:
    """Return the exact plan shape for a stationary prism in projected sweeps.

    LinearSection validates nesting. The widest rib has a fixed heel and
    flat face whose corners reach the stated radial limit. Its full bounding
    rectangle extends into empty space, so shift the shortened plan back
    along the part's composed local axis. A horizontal contact sweep uses
    the widest section inside the shared height interval. Fall Back inventory
    keeps the complete plan independent of height.
    """
    section = prism.volume.section
    base, pose = prism.base, prism.pose
    if section is None:
        return base, pose
    sx = sy = Fraction(1)
    if vertical_interval is not None:
        bottom, top = vertical_interval
        # The caller has excluded disjoint intervals. Clamp the shared
        # boundary to the original prism's exact [0, 1] parameter.
        limit = top if section.expands else bottom
        t = (Fraction(limit) - Fraction(pose.position.z)) / Fraction(prism.volume.height)
        sx, sy = section.ratios(max(Fraction(0), min(t, Fraction(1))))
    if isinstance(base, CircularBase):
        return CircularBase(float(Fraction(base.radius) * sx)), pose
    if not isinstance(base, RectangularBase):
        raise GeometryError("A rib projection requires rectangular limits.")
    length = Fraction(base.length) * sx
    width = Fraction(base.width) * sy
    reach = (
        math.sqrt(length**2 - (width / 2) ** 2)
        if section.radial_half_width is not None
        else float(length)
    )
    shift = (reach - base.length) / 2
    theta = math.radians(pose.facing.degrees)
    center = Pose.at(
        pose.position.x + shift * math.cos(theta),
        pose.position.y + shift * math.sin(theta),
        pose.position.z,
        pose.facing.degrees,
    )
    return RectangularBase(reach, float(width)), center


def base_crosses_physical_model_footprint(moving: Model, blocker: Model) -> bool:
    """Fall Back crossing inventory retains its projection onto the battlefield."""
    return any(
        physical_footprints_overlap(mover.base, mover.pose, *projected_footprint(part))
        for mover in physical_prisms(transit_model(moving))
        for part in physical_prisms(blocker)
    )


def transit_footprint_crosses(moving: Model, start: Pose, end: Pose, blocker: Model) -> bool:
    """Cross one stationary prism along the signed shortest turn of a move."""
    obstacle, pose = projected_footprint(blocker)
    if moving_footprint_crosses(moving.base, start, end, obstacle, pose):
        return True
    if start.position == end.position and start.facing == end.facing:
        return False
    return any(
        part.is_hull_projection
        and hull_contact_fraction(part.base, start, end, obstacle, pose, part, shortest_turn=True)
        is not None
        for part in moving.body_parts
    )


def body_hits_wall(part: Model, wall: TerrainVolume, *, top: float | None = None) -> bool:
    """Narrow phase after checking that the wall and part overlap in Z."""
    pose = Pose.at(
        wall.bottom_center.x, wall.bottom_center.y, wall.bottom_center.z, wall.rotation_degrees
    )
    base = RectangularBase(wall.width, wall.depth)
    if part.volume.section is None:
        return physical_footprints_overlap(part.base, part.pose, base, pose)
    height = wall.height if top is None else top - wall.bottom_center.z
    return section_contact(part, Model(wall.terrain_id, pose, base, ModelVolume(height)))
