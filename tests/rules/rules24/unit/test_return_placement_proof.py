"""Nearest legal setup after a first destruction, measured from the recorded pose."""

from dataclasses import replace
from math import sqrt

import pytest

from tests.d07_upper_floor_helpers import upper_floor_config
from tests.shared.category_migration.return_on_death import (
    _battle_state_with_scenario,
    _beta_unit,
    _destroyed_position_payload_for_placement,
    _pending_return_on_death,
    _placement_result,
    _set_model_wounds,
)
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battlefield_state import UnitPlacement, geometry_model_for_placement
from warhammer40k_core.engine.return_on_death import (
    RETURN_ON_DEATH_CLOSEST_PLACEMENT_TOLERANCE_INCHES,
    ReturnDestroyedTargetScope,
    build_return_on_death_placement_request,
    invalid_return_on_death_placement_status,
)
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase
from warhammer40k_core.geometry.emergency_setup_proof import SetupTerrain
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.return_placement_proof import ReturnSpace, closer_return_exists
from warhammer40k_core.geometry.volume import Model, ModelVolume


def _round(model_id: str, x: float, y: float, z: float = 0) -> Model:
    return Model(model_id, Pose.at(x, y, z), CircularBase(0.5), ModelVolume(1))


def _space(*enemies: Model) -> ReturnSpace:
    return ReturnSpace(
        anchor=_round("anchor", 10, 10),
        blockers=enemies,
        enemy_ids=frozenset(m.model_id for m in enemies),
        terrain=(),
        width=40,
        depth=40,
        horizontal=2,
        vertical=5,
    )


def _closer(space: ReturnSpace, distance: float) -> bool:
    return closer_return_exists(
        space, distance=distance, tolerance=RETURN_ON_DEATH_CLOSEST_PLACEMENT_TOLERANCE_INCHES
    )


@pytest.mark.parametrize(
    ("space", "bound"),
    [
        (_space(_round("off-axis", 11.2, 11.6)), 1),
        (_space(replace(_round("rectangle", 12, 10), base=RectangularBase(1, 1))), 1),
        (_space(replace(_round("oval", 12, 10), base=OvalBase(1.6, 1))), 1.3),
        (_space(_round("left", 8, 10), _round("right", 12, 10)), sqrt(5)),
        (replace(_space(_round("right", 2.5, 10)), anchor=_round("anchor", 0.5, 10)), sqrt(5)),
        (_space(_round("above", 10, 10, 6)), 3),
        (_space(_round("clear", 10, 10, 6.00001)), 0),
        (_space(replace(_round("large", 10, 10), base=CircularBase(7.5))), 10),
        (replace(_space(_round("friendly", 10, 10)), enemy_ids=frozenset()), 1),
    ],
)
def test_continuous_exclusion_boundary(space: ReturnSpace, bound: float) -> None:
    assert not _closer(space, bound + 0.0000005)
    assert _closer(space, bound + 0.000002)


def test_body_measurement_and_rotation() -> None:
    projection = ModelBodyPart("tip", CircularBase(0.5), 2, 0, 1, 1, "geometry:test")
    enemy = replace(_round("enemy", 6, 10), body_parts=(projection,))
    assert _closer(_space(enemy), 0.1)
    assert not _closer(_space(replace(enemy, measures_every_part=True)), 0.1)
    # At its old heading the returning part overlaps a friendly base. It can
    # rotate in place, and a displaced proposal therefore has a closer rival.
    space = replace(_space(_round("friend", 12, 10)), enemy_ids=frozenset())
    assert _closer(replace(space, anchor=replace(space.anchor, body_parts=(projection,))), 0.1)


def test_support_plane_and_board_edge() -> None:
    setup = upper_floor_config(player="player-a").mission_setup
    assert setup is not None
    feature = setup.terrain_features[0]
    floor = SetupTerrain(feature, True, True, True, False)
    # The floor at 3 is the only nearby support. Returning to the ground is
    # three inches away, even at the same horizontal coordinates.
    space = replace(
        _space(),
        anchor=replace(_round("anchor", 10, 10, 3), base=RectangularBase(2, 1)),
        terrain=(floor,),
    )
    assert _closer(space, 0.1)
    assert not _closer(replace(space, terrain=(replace(floor, elevated_allowed=False),)), 0.1)
    assert not _closer(replace(space, anchor=_round("anchor", 3.1, 10, 3)), 0.1)
    assert not _closer(replace(space, terrain=()), 3)
    assert _closer(replace(space, terrain=()), 3.1)


@pytest.mark.parametrize("occupied", [False, True])
def test_friendly_obstruction_and_exact_original_pose(occupied: bool) -> None:
    state = _battle_state_with_scenario()
    battlefield = state.battlefield_state
    assert battlefield is not None
    beta = _beta_unit(state)
    victim, friend, *_ = beta.own_models
    model_id = victim.model_instance_id
    original = battlefield.model_placement_by_id(model_id)
    friendly = battlefield.model_placement_by_id(friend.model_instance_id)
    anchor = original.with_pose(friendly.pose) if occupied else original
    diameter = 2 * geometry_model_for_placement(model=victim, placement=original).base.max_radius()
    _set_model_wounds(state, model_instance_id=model_id, wounds_remaining=0)
    state.battlefield_state = battlefield.with_removed_models((model_id,))
    pending = replace(
        _pending_return_on_death(
            state=state, target_scope=ReturnDestroyedTargetScope.DESTROYED_MODEL
        ),
        destroyed_position_payload=_destroyed_position_payload_for_placement(anchor),
    )
    state.record_pending_return_on_death(pending)
    request = build_return_on_death_placement_request(state=state, pending=pending)
    pos = anchor.pose.position
    displacements = (
        ((diameter + 0.01, False), (diameter + 0.0000005, True))
        if occupied
        else ((0.0000005, False), (0, True))
    )
    for amount, allowed in displacements:
        attempted = anchor.with_pose(
            Pose.at(pos.x, pos.y + amount, facing_degrees=anchor.pose.facing.degrees)
        )
        placement = UnitPlacement(
            army_id=anchor.army_id,
            player_id=anchor.player_id,
            unit_instance_id=anchor.unit_instance_id,
            model_placements=(attempted,),
        )
        status = invalid_return_on_death_placement_status(
            state=state,
            request=request,
            result=_placement_result(request=request, placement=placement),
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh(),
        )
        assert (status is None) is allowed
        assert state.pending_return_on_death_by_id(pending.pending_id) == pending
        assert model_id in state.battlefield_state.removed_model_ids


def test_solid_wall_blocks_the_radial_exit() -> None:
    from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification

    setup = upper_floor_config(player="player-a").mission_setup
    assert setup is not None
    feature = setup.terrain_features[0]
    # Place the existing support at ground level. Its wall remains Solid.
    feature = replace(
        feature,
        classification=TerrainAreaClassification.DENSE,
        floors=(replace(feature.floors[0], bottom_z_inches=0),),
    )
    space = replace(
        _space(_round("right", 5.62, 10)),
        anchor=_round("anchor", 3.62, 10),
        terrain=(SetupTerrain(feature, True, True, True, False),),
    )
    # Moving left one inch clears the enemy, but a half-inch base cannot
    # clear the 0.12-inch wall on the far side until 1.12 inches.
    assert not _closer(space, 1.05)
    assert _closer(space, 1.13)


@pytest.mark.parametrize("angle", [0, 37])
@pytest.mark.parametrize(("x", "y"), [(1.49, 0), (1.5, 0), (1.35, 1.35), (1.4, 1.4)])
def test_solid_corner_and_side_match_physical_owner(angle: float, x: float, y: float) -> None:
    from warhammer40k_core.geometry.physical_predicates import (
        physical_footprints_overlap,
        separated_from_solid,
    )
    from warhammer40k_core.geometry.placement_predicates import Footprint, PlacementPredicates
    from warhammer40k_core.geometry.visibility_algebra import decide

    wall = RectangularBase(2, 2)
    part = CircularBase(0.5)
    center = Pose.at(0, 0, facing_degrees=angle)
    point = Pose.at(x, y)
    ctx = PlacementPredicates()
    clearance = separated_from_solid(
        ctx, Footprint.fixed(part, point), Footprint.fixed(wall, center)
    )
    assert decide(clearance, tuple(ctx.names)) is not physical_footprints_overlap(
        part, point, wall, center
    )
