"""Shared source-backed oversized setup geometry and restriction authority."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING

from warhammer40k_core.core.deployment_zones import (
    DeploymentZone,
    DeploymentZoneCircleCutout,
    DeploymentZonePolygonCutout,
    DeploymentZoneShape,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.geometry import shapely_backend
from warhammer40k_core.geometry.base import (
    BaseShape,
    CircularBase,
    OvalBase,
    RectangularBase,
    TrapezoidalBase,
)
from warhammer40k_core.geometry.pose import Facing
from warhammer40k_core.geometry.setup_fit import (
    Region,
    base_fits_region,
    base_fits_regions,
    footprint_within_region_distance,
    model_fits_regions,
    model_wholly_within_regions,
)
from warhammer40k_core.geometry.visibility_algebra import VisibilityComputationError
from warhammer40k_core.geometry.volume import Model
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    core_large_model_setup_2026_09 as large_model_source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.mission_setup import MissionSetup


def base_fits_zone(base: BaseShape, shape: DeploymentZoneShape) -> bool:
    return base_fits_regions(base, (_zone_region(shape),))


def _zone_region(shape: DeploymentZoneShape) -> Region:
    return (
        tuple(tuple((v.x, v.y) for v in p.vertices) for p in shape.polygons),
        tuple(
            tuple((v.x, v.y) for v in p.vertices)
            for p in shape.cutouts
            if isinstance(p, DeploymentZonePolygonCutout)
        ),
        tuple(
            (p.center_x, p.center_y, p.radius)
            for p in shape.cutouts
            if isinstance(p, DeploymentZoneCircleCutout)
        ),
    )


def base_wholly_within_zone(model: Model, shape: DeploymentZoneShape) -> bool:
    """Check only the support here. Body overhang and size exceptions are separate."""
    try:
        return model_wholly_within_regions(replace(model, body_parts=()), (_zone_region(shape),))
    except VisibilityComputationError as exc:
        raise GameLifecycleError("Deployment zone containment is unresolved.") from exc


def model_within_zone_distance(model: Model, shape: DeploymentZoneShape, inches: float) -> bool:
    """Check a position restriction using the model's rules footprint (17.02)."""
    region = _zone_region(shape)
    try:
        return any(
            footprint_within_region_distance(part.base, part.pose, region, inches)
            for part in model.rules_distance_subjects()
        )
    except VisibilityComputationError as exc:
        raise GameLifecycleError("Deployment zone clearance is unresolved.") from exc


def model_bounds(model: Model) -> tuple[float, float, float, float]:
    base, pose = model.base, model.pose
    c, s = math.cos(math.radians(pose.facing.degrees)), math.sin(math.radians(pose.facing.degrees))
    if isinstance(base, TrapezoidalBase):
        # All four corners are native vertices. Curved supports remain analytic below.
        return shapely_backend.footprint_for_base(base, pose).bounds
    if isinstance(base, CircularBase):
        dx = dy = base.radius
    elif isinstance(base, OvalBase):
        dx = math.hypot(base.length * c, base.width * s) / 2
        dy = math.hypot(base.length * s, base.width * c) / 2
    elif isinstance(base, RectangularBase):
        dx = (base.length * abs(c) + base.width * abs(s)) / 2
        dy = (base.length * abs(s) + base.width * abs(c)) / 2
    else:
        raise GameLifecycleError("Unsupported oversized setup base.")
    return pose.position.x - dx, pose.position.y - dy, pose.position.x + dx, pose.position.y + dy


def oversized_deployment_violation(
    *, model: Model, zones: tuple[DeploymentZone, ...], mission: MissionSetup, player_id: str
) -> str | None:
    if (
        not large_model_source.SETUP_POLICY.deployment_requires_impossible_fit
        or not large_model_source.SETUP_POLICY.deployment_requires_own_edge
    ):
        raise GameLifecycleError("Oversized setup source policy drifted.")
    try:
        fits = base_fits_regions(model.base, tuple(_zone_region(zone.shape) for zone in zones))
    except VisibilityComputationError as exc:
        raise GameLifecycleError("Oversized setup fit computation is unresolved.") from exc
    if fits:
        return "deployment_zone_violation"
    edge = (
        mission.attacker_battlefield_edge
        if player_id == mission.attacker_player_id
        else mission.defender_battlefield_edge
    )
    if edge is None:
        return "large_model_player_edge_unsupported"
    left, bottom, right, top = model_bounds(model)
    contacts = {
        "west": left,
        "east": right - mission.battlefield_width_inches,
        "south": bottom,
        "north": top - mission.battlefield_depth_inches,
    }
    edge_components = {
        "north": ("north",),
        "south": ("south",),
        "east": ("east",),
        "west": ("west",),
        "north_west_corner": ("north", "west"),
        "north_east_corner": ("north", "east"),
        "south_west_corner": ("south", "west"),
        "south_east_corner": ("south", "east"),
    }[edge]
    if not any(math.isclose(contacts[e], 0, rel_tol=0, abs_tol=1e-9) for e in edge_components):
        return "large_model_edge_contact_missing"
    return None


def base_fits_edge_band(
    model: Model,
    *,
    edge: object,
    distance_inches: float,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
) -> bool:
    from warhammer40k_core.engine.reserves import BattlefieldEdge

    if edge in (BattlefieldEdge.NORTH, BattlefieldEdge.SOUTH):
        width, depth = battlefield_width_inches, min(distance_inches, battlefield_depth_inches)
    elif edge in (BattlefieldEdge.WEST, BattlefieldEdge.EAST):
        width, depth = min(distance_inches, battlefield_width_inches), battlefield_depth_inches
    else:
        raise GameLifecycleError("Unsupported oversized setup battlefield edge.")
    return base_fits_region(model.base, (((0.0, 0.0), (width, 0.0), (width, depth), (0.0, depth)),))


def battlefield_region(width: float, depth: float) -> Region:
    return ((((0.0, 0.0), (width, 0.0), (width, depth), (0.0, depth)),), (), ())


def deployment_body_containment(
    *,
    model: Model,
    zones: tuple[DeploymentZone, ...],
    width: float,
    depth: float,
    unrestricted_zone: bool,
) -> tuple[bool, bool]:
    """Body overhang needs a size-based impossibility proof; the base stays governed separately."""
    field = (battlefield_region(width, depth),)
    regions = field if unrestricted_zone else tuple(_zone_region(zone.shape) for zone in zones)
    in_zone = unrestricted_zone or model_wholly_within_regions(model, regions)
    in_field = model_wholly_within_regions(model, field)
    if in_zone and in_field:
        return True, True
    # A single fully contained pose disproves a size exception. Keep the submitted
    # pose for legality and leave every inconclusive case to the exact search.
    if model.pose.facing.degrees != 0:
        aligned = replace(model, pose=replace(model.pose, facing=Facing.from_degrees(0)))
        if model_wholly_within_regions(aligned, regions) and model_wholly_within_regions(
            aligned, field
        ):
            return in_zone, in_field
    try:
        impossible = not model_fits_regions(model, regions) if not in_zone else False
        field_impossible = (
            not model_fits_regions(model, field, base_regions=regions) if not in_field else False
        )
    except VisibilityComputationError as exc:
        raise GameLifecycleError("Whole-model deployment fit computation is unresolved.") from exc
    return in_zone or impossible, in_field or field_impossible
