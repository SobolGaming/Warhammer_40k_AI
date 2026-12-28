"""03.02.02 overhang exceptions require whole-model impossibility proofs."""

import pytest

from warhammer40k_core.core.deployment_zones import (
    DeploymentZone,
    DeploymentZonePoint,
    DeploymentZonePolygon,
    DeploymentZoneShape,
)
from warhammer40k_core.engine.large_model_setup import deployment_body_containment
from warhammer40k_core.engine.reserve_setup_geometry import (
    append_reserve_body_violations,
    append_strategic_reserves_edge_violations,
)
from warhammer40k_core.engine.reserves import (
    BattlefieldEdge,
    LargeModelReservePlacementException,
    ReservePlacementViolation,
    StrategicReserveRule,
)
from warhammer40k_core.geometry.base import CircularBase, RectangularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume


@pytest.mark.parametrize(("body_radius", "expected"), [(2, False), (4, True)])
def test_deployment_overhang_requires_impossible_whole_body_fit(
    body_radius: float, expected: bool
) -> None:
    # Explicit geometry contract: a support base plus a measured-style body part.
    model = Model(
        "constructed-body",
        Pose.at(1, 10),
        CircularBase(1),
        ModelVolume(1),
        (ModelBodyPart("body", CircularBase(body_radius), 0, 0, 0, 1, "constructed:body"),),
    )
    zone = DeploymentZone.rectangle("narrow", "owner", min_x=0, min_y=0, max_x=6, max_y=44)
    in_zone, in_field = deployment_body_containment(
        model=model, zones=(zone,), width=60, depth=44, unrestricted_zone=False
    )
    assert in_zone is expected
    # Battlefield overhang is still avoidable even if deployment-zone fit is impossible.
    assert not in_field


@pytest.mark.parametrize(("radius", "x", "valid"), [(4, 4, True), (4, 4.01, False), (2, 2, False)])
def test_reserve_oversize_exception_proves_size_and_edge_contact(
    radius: float, x: float, valid: bool
) -> None:
    model = Model("constructed-reserve", Pose.at(x, 15), CircularBase(radius), ModelVolume(3))
    violations: list[ReservePlacementViolation] = []
    append_strategic_reserves_edge_violations(
        violations=violations,
        models=(model,),
        battle_round=2,
        battlefield_width_inches=60,
        battlefield_depth_inches=44,
        strategic_reserve_rule=StrategicReserveRule(),
        qualifying_edges=(BattlefieldEdge.WEST,),
        large_model_exceptions=(
            LargeModelReservePlacementException(model.model_id, BattlefieldEdge.WEST),
        ),
    )
    assert (not violations) is valid
    if radius == 4 and not valid:
        assert any(
            v.violation_code.value == "large_model_exception_edge_contact_missing"
            for v in violations
        )


@pytest.mark.parametrize(("body_radius", "valid"), [(4, False), (31, True)])
def test_reserve_body_overhang_allowed_only_when_no_whole_model_fit(
    body_radius: float, valid: bool
) -> None:
    model = Model(
        "constructed-overhang",
        Pose.at(1, 20),
        CircularBase(1),
        ModelVolume(1),
        (ModelBodyPart("body", CircularBase(body_radius), 0, 0, 0, 1, "constructed:body"),),
    )
    violations: list[ReservePlacementViolation] = []
    append_reserve_body_violations(
        violations=violations,
        models=(model,),
        width=60,
        depth=44,
        qualifying_edges=(BattlefieldEdge.WEST,),
        strategic_rule=StrategicReserveRule(),
        exceptions=(),
    )
    assert (not violations) is valid


@pytest.mark.parametrize(
    ("x", "y", "angle", "expected"),
    [(3.8, 53, 0, (True, True)), (3.8, 53, 45, (False, False)), (10, 43.8, 45, (False, True))],
)
def test_rotated_overhang_with_a_whole_fit_at_the_same_center(
    x: float, y: float, angle: int, expected: tuple[bool, bool]
) -> None:
    # A 160 mm support and provisional 150 mm square above it, at a concave zone edge.
    polygon = DeploymentZonePolygon(
        tuple(
            DeploymentZonePoint(x, y)
            for x, y in [(0, 60), (44, 60), (44, 48), (22, 48), (22, 40), (0, 40)]
        )
    )
    zone = DeploymentZone("stepped", "owner", DeploymentZoneShape((polygon,)))
    square = RectangularBase(150 / 25.4, 150 / 25.4)
    pose = Pose.at(x, y, facing_degrees=angle)
    model = Model(
        "raised",
        pose,
        CircularBase(80 / 25.4),
        ModelVolume(225 / 25.4),
        (ModelBodyPart("body", square, 0, 0, 25 / 25.4, 200 / 25.4, "constructed:body"),),
        measures_every_part=True,
    )
    assert (
        deployment_body_containment(
            model=model, zones=(zone,), width=44, depth=60, unrestricted_zone=False
        )
        == expected
    )
    assert model.pose == pose


@pytest.mark.parametrize(("body_width", "allowed"), [(3, False), (9, True)])
def test_failed_aligned_fit_still_requires_whole_model_search(
    body_width: int, allowed: bool
) -> None:
    # Both the proposed 45-degree pose and the aligned pose overhang. At 90 degrees
    # only the narrow body fits, so only the wider one qualifies for the exception.
    zone = DeploymentZone.rectangle("strip", "owner", min_x=6, min_y=0, max_x=14, max_y=20)
    body = ModelBodyPart("body", RectangularBase(10, body_width), 0, 0, 0, 1, "constructed:body")
    model = Model(
        "offset", Pose.at(10, 10, facing_degrees=45), CircularBase(1), ModelVolume(1), (body,)
    )
    assert deployment_body_containment(
        model=model, zones=(zone,), width=20, depth=20, unrestricted_zone=False
    ) == (allowed, True)


@pytest.mark.parametrize(("half_width", "field_exception"), [(1, True), (2, False)])
def test_field_overhang_search_keeps_support_inside_deployment_zone(
    half_width: int, field_exception: bool
) -> None:
    # The two unit-radius disks are six inches apart. Neither zone can contain both.
    # The smaller zone pins the support to (5, 5), where the farthest legal body
    # center on the board is only sqrt(32) away. The larger permits (4, 4) and
    # a 45-degree facing. A fit elsewhere on the field alone proves nothing.
    zone = DeploymentZone.rectangle(
        "center",
        "owner",
        min_x=5 - half_width,
        min_y=5 - half_width,
        max_x=5 + half_width,
        max_y=5 + half_width,
    )
    pose = Pose.at(5, 5, facing_degrees=45)
    body = ModelBodyPart("arm", CircularBase(1), 6, 0, 1, 1, "constructed:arm")
    model = Model("offset-arm", pose, CircularBase(1), ModelVolume(2), (body,))
    assert deployment_body_containment(
        model=model, zones=(zone,), width=10, depth=10, unrestricted_zone=False
    ) == (True, field_exception)
    assert model.pose == pose
