"""Infiltration distances include FRAME parts and ignore non-FRAME overhangs."""

import math
from dataclasses import replace

import pytest

from tests.support.december_projected_hulls import continuous_subject, projected_roster
from tests.support.section02_fixtures import RANGERS, Section02Definitions
from tests.support.section03_fixtures import grid, native_state, placement
from tests.support.section03_setup import deployment_case
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.deployment import (
    DeploymentPlacementProposal,
    DeploymentPlacementResolution,
    DeploymentPlacementViolation,
    resolve_deployment_placement,
)
from warhammer40k_core.engine.deployment_geometry import (
    _append_infiltrator_enemy_zone_violations,  # pyright: ignore[reportPrivateUsage]
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.unit_factory import UnitFactory, UnitInstance
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.setup_fit import model_wholly_within_regions


def _vehicle(faction: str) -> UnitInstance:
    catalog, request, _ = projected_roster(faction)
    _, choice = request.unit_selections
    return UnitFactory(catalog, (continuous_subject(faction),)).instantiate_unit(
        army_id="enemy", selection=choice, datasheet=catalog.datasheet_by_id(choice.datasheet_id)
    )


@pytest.mark.parametrize("gap", [7.99, 8.0, 8.01])
@pytest.mark.parametrize(("faction", "reach_mm"), [("space-marines", 67), ("tyranids", 50)])
def test_infiltrator_distance_to_deployed_hull(
    section03_definitions: Section02Definitions,
    section03_setup_mission: MissionSetup,
    faction: str,
    reach_mm: int,
    gap: float,
) -> None:
    unit = section03_definitions.unit(RANGERS)
    enemy = _vehicle(faction)
    first = geometry_model_at_pose(model=unit.own_models[0], pose=Pose.at(0, 0))
    assert isinstance(first.base, CircularBase)
    x = 42 - gap - first.base.radius
    poses = tuple(
        Pose.at(x - point.position.x, 22 + point.position.y) for point in grid(unit, 0, 0)
    )
    # West-facing tip at the east zone boundary. FRAME uses the nose, Sporocyst its base.
    facing = Pose.at(42 + reach_mm / 25.4, 22, 0, 180)
    state = native_state(section03_definitions, unit, enemy=enemy, enemy_poses=(facing,))
    request, proposal = deployment_case(state, unit, section03_setup_mission, poses)
    assert state.battlefield_state is not None
    state.battlefield_state = state.battlefield_state.with_added_unit_placement(
        placement(enemy, (facing,), enemy=True)
    )
    before = state.to_payload()
    result = resolve_deployment_placement(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        request=request,
        proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
    )
    model = replace(first, pose=poses[0])
    blocker = geometry_model_at_pose(model=enemy.own_models[0], pose=facing)
    assert math.isclose(
        model.rules_horizontal_distance_to(blocker), gap, rel_tol=0.0, abs_tol=1e-12
    )
    assert math.isclose(
        blocker.rules_horizontal_distance_to(model), gap, rel_tol=0.0, abs_tol=1e-12
    )
    codes = {
        v.violation_code.value for v in result.violations if v.model_instance_id == model.model_id
    }
    if faction == "space-marines":
        assert model.base_distance_to(blocker) > 8
    else:
        assert not blocker.measures_every_part
        assert blocker.body_parts
    assert state.to_payload() == before
    assert result.is_valid == (gap > 8)
    assert (result.transition_batch is not None) == result.is_valid
    assert ("infiltrators_enemy_zone_distance" in codes) == (gap <= 8)
    enemy_ids = [
        v.blocker_id
        for v in result.violations
        if v.model_instance_id == model.model_id
        and v.violation_code.value == "infiltrators_enemy_unit_distance"
    ]
    # Query only the geometry predicate in reverse. No ability is assigned to the vehicle.
    reverse = replace(blocker, pose=Pose.at(18 + gap + reach_mm / 25.4, 22, 0, 180))
    violations: list[DeploymentPlacementViolation] = []
    _append_infiltrator_enemy_zone_violations(violations=violations, state=state, models=(reverse,))
    expected: tuple[list[str], list[str]] = ([blocker.model_id], ["west"]) if gap <= 8 else ([], [])
    assert (enemy_ids, [v.blocker_id for v in violations]) == expected
    assert state.to_payload() == before


@pytest.mark.parametrize("gap", [7.99998, 8.00002, 8.75])
@pytest.mark.parametrize(("faction", "reach_mm"), [("space-marines", 67), ("tyranids", 50)])
def test_infiltrator_rotated_enemy_and_zone(
    section03_definitions: Section02Definitions,
    section03_setup_mission: MissionSetup,
    faction: str,
    reach_mm: int,
    gap: float,
) -> None:
    unit = section03_definitions.unit(RANGERS)
    enemy = _vehicle(faction)
    first = geometry_model_at_pose(model=unit.own_models[0], pose=Pose.at(0, 0))
    assert isinstance(first.base, CircularBase)
    # Position on the normal through the centre of the nose or support.
    # Both enemies are inside their zone. A separate zone refusal must not
    # hide a missing model refusal at the 8-inch limit.
    angle = -math.pi / 256
    x = 42 + 0.55 - gap - first.base.radius
    poses = tuple(Pose.at(x - pt.position.x, 22 + pt.position.y) for pt in grid(unit, 0, 0))
    span = first.base.radius + gap + reach_mm / 25.4
    facing = Pose.at(
        x + span * math.cos(angle), 22 + span * math.sin(angle), 0, 180 + math.degrees(angle)
    )
    blocker = geometry_model_at_pose(model=enemy.own_models[0], pose=facing)
    assert model_wholly_within_regions(
        blocker, (((((42, 0), (60, 0), (60, 44), (42, 44)),), (), ()),)
    )
    state = native_state(section03_definitions, unit, enemy=enemy, enemy_poses=(facing,))
    request, proposal = deployment_case(state, unit, section03_setup_mission, poses)
    assert state.battlefield_state is not None
    state.battlefield_state = state.battlefield_state.with_added_unit_placement(
        placement(enemy, (facing,), enemy=True)
    )
    before = state.to_payload()

    def resolve() -> DeploymentPlacementResolution:
        return resolve_deployment_placement(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            request=request,
            proposal=DeploymentPlacementProposal.from_payload(proposal.to_payload()),
        )

    result = resolve()
    assert result.to_payload() == resolve().to_payload()
    assert state.to_payload() == before
    expected = [
        ("infiltrators_enemy_zone_distance", m.model_instance_id, "east")
        for m, pt in zip(unit.own_models, poses, strict=True)
        if pt.position.x == x and gap - 0.55 <= 8
    ]
    if gap <= 8:
        expected.append(("infiltrators_enemy_unit_distance", first.model_id, blocker.model_id))
    assert sorted(
        (v.violation_code.value, v.model_instance_id, v.blocker_id) for v in result.violations
    ) == sorted(expected)
    assert result.is_valid == (not expected)
    assert (result.transition_batch is not None) == result.is_valid
