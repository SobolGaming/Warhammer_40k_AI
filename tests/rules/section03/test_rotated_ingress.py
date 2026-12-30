"""Enemy separation for normal reserves and inherited ingress limits."""

import math
from dataclasses import replace

import pytest

from tests.support.december_projected_hulls import continuous_subject, projected_roster
from tests.support.section01_fixtures import reserve_unit
from tests.support.section02_fixtures import CHAOS_SPAWN, MAULERFIEND, Section02Definitions
from tests.support.section03_fixtures import geometry, native_state, placement, scenario
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldScenario,
    UnitPlacement,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.ingress_placement_restrictions import (
    restrictions_for_arrival,
    validate_inherited_placement,
)
from warhammer40k_core.engine.reserves import (
    ReinforcementPlacement,
    ReserveState,
    resolve_reserve_arrival,
)
from warhammer40k_core.engine.unit_factory import UnitFactory
from warhammer40k_core.geometry.base import CircularBase, OvalBase, RectangularBase, TrapezoidalBase
from warhammer40k_core.geometry.physical_predicates import binary_curved_within
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize(("faction", "reach_mm"), [("space-marines", 67), ("tyranids", 50)])
@pytest.mark.parametrize("role", [CHAOS_SPAWN, MAULERFIEND])
@pytest.mark.parametrize("gap", [7.99998, 8.00002])
def test_reserve_projection_at_rotated_face(
    section03_definitions: Section02Definitions, faction: str, reach_mm: int, gap: float, role: str
) -> None:
    catalog, request, _ = projected_roster(faction)
    _, choice = request.unit_selections
    enemy = UnitFactory(catalog, (continuous_subject(faction),)).instantiate_unit(
        army_id="enemy", selection=choice, datasheet=catalog.datasheet_by_id(choice.datasheet_id)
    )
    unit = section03_definitions.unit(role)
    poses = (Pose.at(3, 20), Pose.at(3, 22.5)) if role == CHAOS_SPAWN else (Pose.at(3, 20),)
    first, *remaining = geometry(unit, poses)
    # Select the normal midway between adjacent parametric samples of the rim.
    # The exact support point is (a² cos(theta), b² sin(theta)) / h(theta).
    if isinstance(first.base, CircularBase):
        a = b = first.base.radius
    else:
        assert isinstance(first.base, OvalBase)
        a, b = first.base.length / 2, first.base.width / 2
    angle = math.atan(a / b * math.tan(-math.pi / 256))
    c, d = math.cos(angle), math.sin(angle)
    support = math.hypot(a * c, b * d)
    facing = Pose.at(
        3 + (a * a / support + gap + reach_mm / 25.4) * c,
        20 + (b * b / support + gap + reach_mm / 25.4) * d,
        0,
        180 + math.degrees(angle),
    )
    (blocker,) = geometry(enemy, (facing,), enemy=True)
    assert blocker.measures_every_part is (faction == "space-marines")
    if blocker.measures_every_part:
        assert first.base_distance_to(blocker) > 8
    assert all(m.rules_horizontal_distance_to(blocker) > 8 for m in remaining)
    state = native_state(section03_definitions, unit, enemy=enemy, enemy_poses=(facing,))
    assert state.battlefield_state is not None
    state.battlefield_state = replace(
        state.battlefield_state,
        placed_armies=tuple(
            a for a in state.battlefield_state.placed_armies if a.player_id == "opponent"
        ),
    )
    state.battle_round = 2
    reserve_unit(state, unit)
    board = scenario(state)
    reserve = state.reserve_states[0]
    attempt = placement(unit, poses)
    kind = BattlefieldPlacementKind.STRATEGIC_RESERVES
    policy = restrictions_for_arrival(
        placement_kind=kind,
        battle_round=2,
        strategic_rule=None,
        deep_strike_enemy_distance=None,
        source_restrictions=(),
        distance_grants=(),
    )

    def check(
        world: BattlefieldScenario, source: ReserveState, proposal: UnitPlacement
    ) -> tuple[ReinforcementPlacement, tuple[str, ...]]:
        result = resolve_reserve_arrival(
            scenario=world,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            reserve_state=source,
            attempted_placement=proposal,
            battle_round=2,
            placement_kind=kind,
        )
        inherited = validate_inherited_placement(
            restrictions=policy,
            scenario=world,
            models=tuple(
                geometry_model_for_placement(
                    model=world.model_instance_for_placement(row), placement=row
                )
                for row in proposal.model_placements
            ),
            player_id="owner",
            enemy_deployment_zones=(),
            deployment_zones=(),
        )
        return result, inherited

    before = board.to_payload()
    result, denied = check(board, reserve, attempt)
    repeated, restored_denied = check(
        BattlefieldScenario.from_payload(before),
        ReserveState.from_payload(reserve.to_payload()),
        UnitPlacement.from_payload(attempt.to_payload()),
    )
    assert before == board.to_payload()
    assert result.to_payload() == repeated.to_payload()
    assert denied == restored_denied
    assert (result.is_valid, denied) == ((True, ()) if gap > 8 else (False, (first.model_id,)))
    assert (result.transition_batch is not None) is result.is_valid
    assert [(v.violation_code.value, v.model_instance_id) for v in result.violations] == (
        [] if gap > 8 else [("reserve_enemy_distance", first.model_id)]
    )


@pytest.mark.parametrize(
    "base", [OvalBase(6, 2), RectangularBase(6, 2), TrapezoidalBase(6, 3, 1), CircularBase(3)]
)
def test_binary_oval_contact(
    base: OvalBase | RectangularBase | TrapezoidalBase | CircularBase,
) -> None:
    oval = OvalBase(4, 2)
    # The negative horizontal direction is the missing point of the normal chart.
    for sign in (1, -1):
        for gap in (0.0, 8.0):
            center = gap + 5
            for x, expected in (
                (math.nextafter(center, 0), True),
                (center, True),
                (math.nextafter(center, math.inf), False),
            ):
                here, there = Pose.at(0, 0), Pose.at(sign * x, 0)
                assert binary_curved_within(oval, here, base, there, gap) is expected
                assert binary_curved_within(base, there, oval, here, gap) is expected
    # Binary 13.3 minus binary 0.3 is strictly greater than 13.
    assert not binary_curved_within(oval, Pose.at(0.3, 0), base, Pose.at(13.3, 0), 8)
