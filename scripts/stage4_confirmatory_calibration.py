"""Calibrate the Stage 4 joint paired-family criterion using synthetic VP only."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from math import sqrt
from random import Random

type FamilyPair = tuple[int, int]
type WeightedPair = tuple[FamilyPair, int]

REPLICATES = 20_000
SEED_BASE = 410_000
SLOTS = 16
# 0.95 Student t quantiles for n - 1 degrees of freedom.
CRITICAL_T = {
    8: 1.894578605061305,
    12: 1.7958848187036691,
    16: 1.7530503556925547,
    24: 1.7138715277470473,
    32: 1.695518782545865,
    48: 1.6779267216418605,
}
BASELINES = ("always_hold", "always_screen")
SKEWED_HOLD = (((0, 0), 4), ((1, 0), 6), ((-6, 0), 1), ((0, 4), 4), ((0, -1), 1))


@dataclass(frozen=True)
class Scenario:
    name: str
    weights: tuple[WeightedPair, ...]

    def slots(self) -> tuple[FamilyPair, ...]:
        slots = tuple(pair for pair, multiplicity in self.weights for _ in range(multiplicity))
        if len(slots) != SLOTS:
            raise ValueError(f"{self.name}: expected {SLOTS} equiprobable slots")
        return slots


SCENARIOS = {
    1: Scenario(
        "both_boundaries_symmetric",
        (((0, 0), 4), ((2, 0), 3), ((-2, 0), 3), ((0, 2), 3), ((0, -2), 3)),
    ),
    2: Scenario("hold_boundary_skewed", SKEWED_HOLD),
    3: Scenario(
        "screen_boundary_skewed",
        tuple(((screen, hold), weight) for (hold, screen), weight in SKEWED_HOLD),
    ),
    4: Scenario(
        "adverse_hold_mean",
        (((0, 0), 4), ((1, 0), 6), ((-8, 0), 1), ((0, 4), 4), ((0, -1), 1)),
    ),
    5: Scenario("exact_hold_ties", (((0, 0), 4), ((0, 2), 8), ((0, -1), 4))),
    6: Scenario(
        "small_gains_balanced",
        (((0, 0), 4), ((2, 0), 5), ((-2, 0), 1), ((0, 2), 5), ((0, -2), 1)),
    ),
    7: Scenario(
        "small_gains_heterogeneous",
        (
            ((0, 0), 4),
            ((1, 0), 4),
            ((8, 0), 1),
            ((-4, 0), 1),
            ((0, 1), 4),
            ((0, 8), 1),
            ((0, -4), 1),
        ),
    ),
    8: Scenario(
        "unequal_gains",
        (((0, 0), 4), ((4, 0), 2), ((-4, 0), 1), ((0, 4), 8), ((0, -4), 1)),
    ),
    9: Scenario(
        "larger_gains_mixed_actions",
        (((0, 0), 4), ((4, 0), 3), ((0, 4), 3), ((2, 2), 4), ((-2, 0), 1), ((0, -2), 1)),
    ),
}


@dataclass(frozen=True)
class Contrast:
    mean_vp: float
    t: float | None
    lower_95_vp: float | None
    rejects: bool


def _contrast(values: tuple[int, ...], critical_t: float) -> Contrast:
    n = len(values)
    total = sum(values)
    mean = total / n
    # For integer VP the numerator is exact, including when variance is zero.
    variance_numerator = n * sum(value * value for value in values) - total * total
    if variance_numerator == 0:
        return Contrast(mean, None, None, False)
    standard_error = sqrt(variance_numerator / (n - 1)) / n
    statistic = mean / standard_error
    return Contrast(mean, statistic, mean - critical_t * standard_error, statistic > critical_t)


def paired_contrasts(
    cohort: tuple[FamilyPair, ...], family_count: int
) -> tuple[Contrast, Contrast] | None:
    """Return both component tests for a complete cohort in the frozen grid."""
    critical_t = CRITICAL_T[family_count]
    if len(cohort) != family_count:
        return None
    hold, screen = zip(*cohort, strict=True)
    return _contrast(hold, critical_t), _contrast(screen, critical_t)


def wilson_interval(successes: int, trials: int) -> tuple[float, float]:
    """Pointwise two-sided 95% Monte Carlo interval for a joint probability."""
    z = 1.959963984540054
    rate = successes / trials
    correction = z * z / trials
    center = (rate + correction / 2) / (1 + correction)
    half_width = z * sqrt((rate * (1 - rate) + correction / 4) / trials) / (1 + correction)
    lower = 0.0 if successes == 0 else center - half_width
    upper = 1.0 if successes == trials else center + half_width
    return lower, upper


def calibrate_cell(scenario_id: int, family_count: int) -> dict[str, object]:
    scenario = SCENARIOS[scenario_id]
    outcomes = scenario.slots()
    seed = SEED_BASE + 100 * scenario_id + family_count
    rng = Random(seed)
    marginal = dict.fromkeys(BASELINES, 0)
    undefined = dict.fromkeys(BASELINES, 0)
    joint = 0
    first: dict[str, object] = {}
    for replicate in range(REPLICATES):
        cohort = tuple(outcomes[int(rng.random() * SLOTS)] for _ in range(family_count))
        contrasts = paired_contrasts(cohort, family_count)
        assert contrasts is not None
        if replicate == 0:
            first = {
                baseline: asdict(result)
                for baseline, result in zip(BASELINES, contrasts, strict=True)
            }
        for baseline, result in zip(BASELINES, contrasts, strict=True):
            marginal[baseline] += result.rejects
            undefined[baseline] += result.t is None
        joint += all(result.rejects for result in contrasts)

    means = [sum(values) / SLOTS for values in zip(*outcomes, strict=True)]
    return {
        "scenario_id": scenario_id,
        "scenario": scenario.name,
        "estimate": "joint_false_positive" if min(means) <= 0 else "joint_detection",
        "family_count": family_count,
        "replicates": REPLICATES,
        "seed": seed,
        "critical_t": CRITICAL_T[family_count],
        "family_pair_weights_vp": scenario.weights,
        "population_mean_vp": dict(zip(BASELINES, means, strict=True)),
        "marginal_rejections": marginal,
        "undefined_contrasts": undefined,
        "joint_rejections": joint,
        "joint_rate": joint / REPLICATES,
        "joint_rate_wilson_95": wilson_interval(joint, REPLICATES),
        "first_replicate": first,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    cells = [
        calibrate_cell(scenario_id, family_count)
        for scenario_id in SCENARIOS
        for family_count in CRITICAL_T
    ]
    print(json.dumps({"design": "stage4-confirmatory-calibration-v1", "cells": cells}, indent=2))


if __name__ == "__main__":
    main()
