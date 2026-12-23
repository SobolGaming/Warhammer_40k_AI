"""06.01. Exact side visibility through overlapping terrain in Layout 3."""

from dataclasses import replace
from fractions import Fraction as F

from warhammer40k_core.geometry.continuous_visibility import (
    ContinuousVisibilityEvidence,
    resolve_visibility_pair_uncached,
)
from warhammer40k_core.geometry.visibility_exact import RationalEllipse, VisibilityPrism
from warhammer40k_core.geometry.visibility_formulas import ModelDomain
from warhammer40k_core.geometry.visibility_occlusion import source_group_obscures
from warhammer40k_core.geometry.visibility_witnesses import ellipse_wall_has_hidden_part


def _ranger_at(y: int) -> VisibilityPrism:
    radius = F(28.5 / 50.8)
    x = F(3.75)
    zero = F(0)
    return VisibilityPrism(
        RationalEllipse((x, F(y)), (radius, zero), (zero, radius)),
        zero,
        F(2),
        (x - radius, y - radius, x + radius, y + radius),
    )


def test_circular_observer_below_oval_target_behind_overlapping_walls() -> None:
    # Layout 3, second Ranger after a quarter-inch move and Forgefiend facing 180°.
    observer = _ranger_at(56)
    alternate = _ranger_at(58)
    a, b = F(120 / 50.8), F(92 / 50.8)
    zero = F(0)
    target = VisibilityPrism(
        RationalEllipse((F(41), F(58)), (-a, zero), (zero, -b)),
        zero,
        F(95 / 25.4),
        (41 - a, 58 - b, 41 + a, 58 + b),
    )
    left, right = 17 - F(0.84), 17 + F(0.84)
    front, back = 53 - F(2.99), 53 + F(2.99)
    wall = VisibilityPrism(
        ((left, back), (left, front), (right, front), (right, back)),
        zero,
        F(3.5),
        (left, front, right, back),
    )
    outline = (
        (18, 56),
        (18, 52.55),
        (18.15, 52.35),
        (18.4, 52.15),
        (18.5, 51.7),
        (18.45, 51.45),
        (18.3, 51.25),
        (18, 50.9),
        (18, 50),
        (16, 50),
        (16, 54),
        (15.75, 54.1),
        (15.8, 54.5),
        (15.75, 54.75),
        (15.8, 55.05),
        (16, 55.1),
        (16, 56),
    )
    ruin = VisibilityPrism(
        tuple((F(x), F(y)) for x, y in outline),
        zero,
        target.upper,
        (F(15.75), F(50), F(18.5), F(56)),
    )
    terrain = (wall, ruin)
    origin, destination = map(ModelDomain.from_prism, (observer, target))
    assert ellipse_wall_has_hidden_part(observer, origin, destination, terrain)
    level = replace(observer, upper=target.upper)
    assert ellipse_wall_has_hidden_part(level, ModelDomain.from_prism(level), destination, terrain)
    for other in (replace(observer, lower=F(1)), replace(observer, upper=target.upper + 1)):
        assert not ellipse_wall_has_hidden_part(
            other, ModelDomain.from_prism(other), destination, terrain
        )
    circle = VisibilityPrism(
        RationalEllipse((F(41), F(58)), (F(2), zero), (zero, F(2))),
        zero,
        F(3),
        (F(39), F(56), F(43), F(60)),
    )
    assert not ellipse_wall_has_hidden_part(
        observer, origin, ModelDomain.from_prism(circle), terrain, circular_target=True
    )
    assert not ellipse_wall_has_hidden_part(observer, origin, destination, (ruin,))
    assert not ellipse_wall_has_hidden_part(
        observer, origin, destination, (wall, replace(ruin, upper=wall.upper))
    )
    assert not ellipse_wall_has_hidden_part(
        alternate, ModelDomain.from_prism(alternate), destination, terrain
    )
    partial = resolve_visibility_pair_uncached(observer, target, terrain, terrain)
    assert partial.model_visible
    assert not partial.model_fully_visible
    assert partial.clear_corridor is not None
    assert partial.full_visibility_proof == "real_algebraic_target_parts"
    assert partial.hidden_target_part is None
    assert ContinuousVisibilityEvidence.from_payload(partial.to_payload()) == partial
    assert source_group_obscures(observer, target, terrain, ())
    clear = resolve_visibility_pair_uncached(alternate, target, terrain, terrain)
    assert clear.model_visible
    assert clear.model_fully_visible
    assert not source_group_obscures(alternate, target, terrain, ())
