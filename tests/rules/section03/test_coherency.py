"""03.03 and its contiguous-group FAQ, with explicit boundary geometry."""

import pytest

from tests.support.section02_fixtures import CHAOS_SPAWN, Section02Definitions
from tests.support.section03_fixtures import geometry
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.unit_coherency import UnitCoherencyContext
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.movement_envelope import MovementEnvelope
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.volume import Model, ModelVolume


@pytest.mark.parametrize(
    ("gap", "vertical", "valid"),
    [(1.999, 0, True), (2, 0, True), (2.001, 0, False), (2, 5, True), (2, 5.001, False)],
)
def test_each_native_member_needs_neighbor_within_both_limits(
    section03_definitions: Section02Definitions, gap: float, vertical: float, valid: bool
) -> None:
    unit = section03_definitions.unit(CHAOS_SPAWN)
    first, second = geometry(unit, (Pose.at(10, 10), Pose.at(15, 10)))
    # Native source-backed equal circular bases; exact edge gaps from their real dimensions.
    assert isinstance(first.base, CircularBase)
    assert isinstance(second.base, CircularBase)
    from dataclasses import replace

    second = replace(
        second,
        pose=Pose.at(
            10 + first.base.radius + second.base.radius + gap,
            10,
            z=first.volume.height + vertical if vertical else 0,
        ),
    )
    result = UnitCoherencyContext.from_ruleset_descriptor(
        RulesetDescriptor.warhammer_40000_eleventh(), unit_instance_id=unit.unit_instance_id
    ).validate_models((first, second))
    assert result.is_coherent is valid
    if not valid:
        assert set(result.offending_model_instance_ids) == {first.model_id, second.model_id}


@pytest.mark.parametrize(
    ("xs", "valid", "code"),
    [
        ((0, 2, 4, 6, 8, 10), True, None),
        ((0, 2, 4, 6, 8, 10.001), False, "unit_span_exceeded"),
        ((0, 1.5, 6, 7.5), False, "unit_coherency_not_single_group"),
        ((0,), True, None),
    ],
)
def test_constructed_span_and_contiguous_group_contract(
    xs: tuple[float, ...], valid: bool, code: str | None
) -> None:
    models = tuple(
        Model(f"contract-{i}", Pose.at(10 + x, 10), CircularBase(radius=0.5), ModelVolume(1))
        for i, x in enumerate(xs)
    )
    result = UnitCoherencyContext.from_ruleset_descriptor(
        RulesetDescriptor.warhammer_40000_eleventh(), unit_instance_id="constructed-group"
    ).validate_models(models)
    assert result.is_coherent is valid
    if code:
        assert code in {v.violation_code for v in result.violations}


@pytest.mark.parametrize(
    ("frame", "x", "height", "valid"),
    [
        (True, 4.5, 6, True),
        (True, 4.501, 6, False),
        (True, 4.5, 6.001, False),
        (False, 4.5, 6, False),
    ],
)
def test_frame_neighbor_requires_one_part_pair_within_both_limits(
    *, frame: bool, x: float, height: float, valid: bool
) -> None:
    # The support is low enough but too distant. Only the raised part can qualify.
    arm = ModelBodyPart("arm", CircularBase(0.5), 1.5, 0, height, 1, "constructed:arm")
    first = Model(
        "raised",
        Pose.at(0, 0),
        CircularBase(0.5),
        ModelVolume(1),
        (arm,),
        measures_every_part=frame,
    )
    second = Model("ordinary", Pose.at(x, 0), CircularBase(0.5), ModelVolume(1))
    context = UnitCoherencyContext.from_ruleset_descriptor(
        RulesetDescriptor.warhammer_40000_eleventh(), unit_instance_id="constructed-group"
    )
    envelope = MovementEnvelope(6, 2, 5, 2, 5)
    for pair in ((first, second), (second, first)):
        assert context.validate_models(pair).is_coherent is valid
        assert envelope.models_are_coherent(pair) is valid


@pytest.mark.parametrize(("end", "valid"), [(11.5, True), (11.501, False)])
def test_frame_span_uses_closest_part_even_with_connected_neighbors(
    end: float, *, valid: bool
) -> None:
    arm = ModelBodyPart("arm", CircularBase(0.5), 1.5, 0, 1, 1, "constructed:arm")
    first = Model(
        "raised", Pose.at(0, 0), CircularBase(0.5), ModelVolume(1), (arm,), measures_every_part=True
    )
    others = tuple(
        Model(str(i), Pose.at(x, 0), CircularBase(0.5), ModelVolume(1))
        for i, x in enumerate((4, 6.5, 9, end))
    )
    result = UnitCoherencyContext.from_ruleset_descriptor(
        RulesetDescriptor.warhammer_40000_eleventh(), unit_instance_id="constructed-group"
    ).validate_models((first, *others))
    assert result.is_coherent is valid
    if not valid:
        assert {v.violation_code for v in result.violations} == {"unit_span_exceeded"}
        assert set(result.offending_model_instance_ids) == {"raised", "3"}
