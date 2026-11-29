"""Opt-in checks of the synthetic Stage 4 confirmatory calibration."""

from __future__ import annotations

from math import isclose, sqrt

import pytest

from scripts import stage4_confirmatory_calibration as calibration


@pytest.mark.parametrize(
    ("hold", "expected_t", "joint"),
    [
        ((4, 4, 4, 4), sqrt(7), True),
        ((8, 1, 1, 1), 1.4286230627501737, False),
        ((0, 0, 0, 0), None, False),
    ],
)
def test_roadmap_examples(hold: tuple[int, ...], expected_t: float | None, joint: bool) -> None:
    cohort = tuple((value, 0) for value in hold) + ((0, 4),) * 4
    results = calibration.paired_contrasts(cohort, 8)
    assert results is not None
    against_hold, against_screen = results
    assert against_hold.mean_vp == sum(hold) / 8
    assert against_screen.mean_vp == 2
    assert against_screen.t is not None
    assert isclose(against_screen.t, sqrt(7))
    assert against_screen.lower_95_vp is not None
    assert isclose(against_screen.lower_95_vp, 0.5678331919268942)
    if expected_t is None:
        assert against_hold.t is None
        assert against_hold.lower_95_vp is None
    else:
        assert against_hold.t is not None
        assert isclose(against_hold.t, expected_t)
    assert all(result.rejects for result in results) is joint


def test_incomplete_and_positive_constant_contrasts_cannot_pass() -> None:
    assert calibration.paired_contrasts(((2, 4),) * 7, 8) is None
    cohort = ((2, 4),) * 4 + ((2, 0),) * 4
    results = calibration.paired_contrasts(cohort, 8)
    assert results is not None
    assert results[0] == calibration.Contrast(2.0, None, None, False)
    assert results[1].rejects


def test_exact_critical_t_does_not_reject(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(calibration.CRITICAL_T, 8, sqrt(7))
    results = calibration.paired_contrasts(((4, 0),) * 4 + ((0, 4),) * 4, 8)
    assert results is not None
    assert results[0].t == sqrt(7)
    assert results[1].t == sqrt(7)
    assert not any(result.rejects for result in results)


def test_frozen_scenario_means_and_structural_zeros() -> None:
    expected = [
        (0, 0),
        (0, 0.9375),
        (0.9375, 0),
        (-0.125, 0.9375),
        (0, 0.75),
        (0.5, 0.5),
        (0.5, 0.5),
        (0.25, 1.75),
        (1.125, 1.125),
    ]
    for scenario, means in zip(calibration.SCENARIOS.values(), expected, strict=True):
        outcomes = scenario.slots()
        assert outcomes.count((0, 0)) == 4
        assert tuple(sum(values) / 16 for values in zip(*outcomes, strict=True)) == means
    assert tuple(calibration.CRITICAL_T) == (8, 12, 16, 24, 32, 48)
    assert calibration.REPLICATES == 20_000


def test_exact_ties_are_reported_and_seed_is_reproducible() -> None:
    cell = calibration.calibrate_cell(5, 8)
    assert cell == calibration.calibrate_cell(5, 8)
    assert cell["seed"] == 410508
    assert cell["estimate"] == "joint_false_positive"
    assert cell["joint_rejections"] == 0
    assert cell["undefined_contrasts"] == {"always_hold": 20_000, "always_screen": 79}


@pytest.mark.parametrize(
    ("successes", "bounds"),
    [(0, (0.0, 0.0369935)), (50, (0.4038315, 0.5961685)), (100, (0.9630065, 1.0))],
)
def test_wilson_interval(successes: int, bounds: tuple[float, float]) -> None:
    interval = calibration.wilson_interval(successes, 100)
    for actual, expected in zip(interval, bounds, strict=True):
        assert isclose(actual, expected, abs_tol=1e-7)
