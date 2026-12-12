"""Build the behavioral CI plan from the current pytest collection."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import cast

import pytest

from scripts.build_test_shards import (
    BEHAVIORAL_CI_WORKERS,
    SERIAL_BEHAVIORAL_CASE,
    _balanced_shards,
    _parse_junit_profiles,
    behavioral_selection,
    covered_native_checkpoint_cohort,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASE_SECONDS = 2.5
CANONICAL_DEPLOYMENT_COVERAGE_MODULE = (
    "tests/infrastructure/adapters/test_canonical_deployment_coverage.py"
)
CANONICAL_REFERENCE_CASE_PREFIX = (
    f"{CANONICAL_DEPLOYMENT_COVERAGE_MODULE}::"
    "test_reference_case_ordinary_prefixes_geometry_and_feasible_gaps["
)
# These games have short internal deadlines and timed out under worker contention.
COURT_SPECTACLE_SMOKE_CASE = (
    "tests/factions/emperors_children/integration/test_court_spectacle_two_rounds.py"
    "::test_court_spectacle_plays_two_rounds_on_official_layout"
)
BERZERKERS_MEATGRINDER_SMOKE_CASE = (
    "tests/factions/world_eaters/integration/test_berzerkers_two_rounds.py"
    "::test_berzerkers_plays_two_rounds_on_official_meatgrinder_layout"
)
# These games have matched observations from a runner with no overlapping test cases.
QUEUE6_TWO_ROUND_TEST = (
    "tests/factions/world_eaters/integration/test_queue6_two_rounds.py"
    "::test_queue6_plays_two_rounds_with_each_legal_strike_force"
)
QUEUE6_FULL_ROSTER_SMOKE_CASES = frozenset(
    {
        f"{QUEUE6_TWO_ROUND_TEST}[eightbound-strike-force]",
        f"{QUEUE6_TWO_ROUND_TEST}[rhino-rush]",
    }
)
PRESERVE_SCENARIO_MODULE = "tests/infrastructure/adapters/test_preserve_scenario.py"
PRESERVE_SCENARIO_REPLAY_CASE = (
    f"{PRESERVE_SCENARIO_MODULE}"
    "::test_preserve_prefix_persists_replays_and_rejects_changed_closed_evidence"
)
ANVANTH_SMOKE_MODULE = "tests/factions/aeldari/integration/test_anvanth_two_rounds.py"
_ANVANTH_SMOKE_CASE = (
    f"{ANVANTH_SMOKE_MODULE}::test_anvanth_plays_two_rounds_on_official_reconnaissance_layout"
)
MERCURIAL_COTERIE_SMOKE_CASE = (
    "tests/factions/emperors_children/integration/test_mercurial_coterie_two_rounds.py"
    "::test_mercurial_and_coterie_play_two_rounds_on_official_layout"
)
ISOLATED_TIMED_SMOKE_CASES = frozenset(
    {
        *QUEUE6_FULL_ROSTER_SMOKE_CASES,
        BERZERKERS_MEATGRINDER_SMOKE_CASE,
        "tests/factions/world_eaters/integration/test_brazen_butchers_two_rounds.py"
        "::test_daemon_engine_terminator_strike_force_plays_two_rounds",
        COURT_SPECTACLE_SMOKE_CASE,
        PRESERVE_SCENARIO_REPLAY_CASE,
        MERCURIAL_COTERIE_SMOKE_CASE,
    }
)
ISOLATED_TIMED_SMOKE_MODULES = frozenset(
    node.partition("::")[0] for node in ISOLATED_TIMED_SMOKE_CASES
)
# These selectors contended in covered runs with a full-roster smoke.
CONTENDING_SMOKE_SELECTORS = (
    (
        BERZERKERS_MEATGRINDER_SMOKE_CASE,
        COURT_SPECTACLE_SMOKE_CASE,
    ),
    (_ANVANTH_SMOKE_CASE, PRESERVE_SCENARIO_MODULE),
    (_ANVANTH_SMOKE_CASE, PRESERVE_SCENARIO_REPLAY_CASE),
    # Hosted mercurial smoke cleared approval by <1s with these neighbors present.
    (
        MERCURIAL_COTERIE_SMOKE_CASE,
        "tests/rules/section07/test_mission_boundary.py"
        "::test_fixed_secondary_keeps_native_menu_ownership[secure-asset]",
    ),
    (
        MERCURIAL_COTERIE_SMOKE_CASE,
        "tests/factions/world_eaters/unit/test_queue6_detachments.py"
        "::test_paid_rhino_disembark_places_one_passenger_unit_and_replays[fury-tactical]",
    ),
    (
        MERCURIAL_COTERIE_SMOKE_CASE,
        "tests/infrastructure/adapters/test_deployment_experiment.py"
        "::test_runner_dataset_joins_ranked_choice_and_keeps_failed_run_rows_excluded[False]",
    ),
)
# Covered runs exceeded shard budgets when these workloads shared a runner.
# After SPLIT_MODULES expansion, pairs must name concrete selectors (nodes or
# unsplittable modules), not split module paths that no longer exist as groups.
_COMPLETE_CANONICAL_COVERAGE_CASE = (
    f"{CANONICAL_DEPLOYMENT_COVERAGE_MODULE}::"
    "test_complete_canonical_coverage_reconciles_reproduces_and_rejects_false_denominator"
)
_MATCHED_REPORT_CASE = (
    "tests/infrastructure/adapters/test_matched_attack_scenario.py"
    "::test_matched_report_replays_both_branches_and_stays_export_only"
)
_MATCHED_BOTH_ATTACKS_CASE = (
    "tests/infrastructure/adapters/test_matched_attack_scenario.py"
    "::test_both_ordinary_attacks_have_matched_timing_cooperation_and_local_outcomes"
)
_CANONICAL_PREFLIGHT_TAMPER_CASE = (
    "tests/infrastructure/adapters/test_canonical_coverage_preflight.py"
    "::test_consistent_tampering_still_reproduces_the_real_engine"
)
_MONO_GOD_PLAGUE_CASE = (
    "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
    "::test_mono_god_legions_play_two_rounds_on_official_layout[plague-vs-excess]"
)
_MONO_GOD_SCINTILLATING_CASE = (
    "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
    "::test_mono_god_legions_play_two_rounds_on_official_layout[scintillating-vs-excess]"
)
_NORMAL_MOVE_REPLAY_CASE = (
    "tests/infrastructure/adapters/test_normal_move_scenario.py"
    "::test_normal_move_json_restore_exact_replay_and_closed_receipt"
)
_OPPOSING_SHOOTER_CASE = (
    "tests/infrastructure/adapters/test_opposing_shooter_scenario.py"
    "::test_exact_pair_shooter_diagnostics_and_ordinary_opposing_attack_replay"
)
_DAEMONS_MONSTER_MASH_CAVALCADE_CASE = (
    "tests/factions/chaos_daemons/integration/test_daemons_two_rounds.py"
    "::test_monster_mash_and_cavalcade_play_two_rounds"
)
_FOLLOWTHROUGH_PAIR_JSON_CASE = (
    "tests/infrastructure/adapters/test_followthrough_scenario.py"
    "::test_pair_json_replay_closed_receipt_and_declined_reaction_continuation"
)
# Top cases that must not share a non-smoke runner with each other. Kept to five
# so the twelve-shard plan still has an empty parallel lane per case after the
# seven isolated timed smokes claim their own runners.
_MEGA_CASE_SEPARATION_CLIQUE = (
    _MATCHED_REPORT_CASE,
    _MONO_GOD_PLAGUE_CASE,
    _COMPLETE_CANONICAL_COVERAGE_CASE,
    _CANONICAL_PREFLIGHT_TAMPER_CASE,
    _MONO_GOD_SCINTILLATING_CASE,
)
# Keep only the approval-critical cases off isolated-smoke runners. Mid-tier
# multi-minute cases may share a light smoke runner; forcing all of them onto the
# five non-smoke shards overfills those jobs.
_MEGA_CASES_OFF_ISOLATED_SMOKE = frozenset(_MEGA_CASE_SEPARATION_CLIQUE)
# Hosted parallel-only runners timed out when several mid-mega cases stacked.
_MID_MEGA_SEPARATION_CASES = (
    _MATCHED_BOTH_ATTACKS_CASE,
    _ANVANTH_SMOKE_CASE,
    _OPPOSING_SHOOTER_CASE,
    _NORMAL_MOVE_REPLAY_CASE,
    _DAEMONS_MONSTER_MASH_CAVALCADE_CASE,
    _FOLLOWTHROUGH_PAIR_JSON_CASE,
)
# Hosted court-spectacle smoke + monster/cavalcade two-round exceeded approval.
_HEAVY_CASES_OFF_ISOLATED_SMOKE = _MEGA_CASES_OFF_ISOLATED_SMOKE | frozenset(
    _MID_MEGA_SEPARATION_CASES
)


def _pairwise_expensive_pairs(cases: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    return tuple((left, right) for index, left in enumerate(cases) for right in cases[index + 1 :])


EXPENSIVE_SELECTOR_PAIRS = (
    (
        COURT_SPECTACLE_SMOKE_CASE,
        "tests/infrastructure/adapters/test_training_admission.py"
        "::test_target_rejects_unverified_value_evidence_producer_and_horizon[evidence]",
    ),
    (
        _MONO_GOD_SCINTILLATING_CASE,
        "tests/factions/aeldari/unit/test_lhykhis.py"
        "::test_later_native_ranged_attacks_use_mark_and_resume_pending_work",
    ),
    # Hosted plague mega + monster/cavalcade two-round blew a parallel-only shard.
    (
        _MONO_GOD_PLAGUE_CASE,
        _DAEMONS_MONSTER_MASH_CAVALCADE_CASE,
    ),
    # Plague mega + followthrough pair-json pushed a parallel-only shard over approval.
    (
        _MONO_GOD_PLAGUE_CASE,
        _FOLLOWTHROUGH_PAIR_JSON_CASE,
    ),
    *_pairwise_expensive_pairs(_MEGA_CASE_SEPARATION_CLIQUE),
    *_pairwise_expensive_pairs(_MID_MEGA_SEPARATION_CASES),
)
# Keep the existing long-running modules divisible between jobs.
# Whole-module packing of these workloads has exceeded the 1,620s covered approval
# budget when LPT leaves the blob on one runner with other heavy selectors.
SPLIT_MODULES = frozenset(
    {
        "tests/factions/aeldari/integration/test_anvanth_two_rounds.py",
        "tests/factions/aeldari/unit/test_battle_focus_consumers.py",
        "tests/factions/aeldari/unit/test_lhykhis.py",
        "tests/factions/aeldari/unit/test_wave1_detachments.py",
        # cavalcade_native_screen_prefix stays whole-module: covered checkpoint cohort key.
        "tests/factions/chaos_daemons/integration/test_cavalcade_v995_roster.py",
        "tests/factions/chaos_daemons/integration/test_daemons_two_rounds.py",
        "tests/factions/chaos_daemons/integration/test_dark_master.py",
        "tests/factions/chaos_daemons/integration/test_disease_of_mirth.py",
        "tests/factions/chaos_daemons/integration/test_horrifying_beauty.py",
        "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py",
        "tests/factions/chaos_daemons/integration/test_post_shoot_movement_status.py",
        "tests/factions/chaos_daemons/unit/test_mono_god_legion_bindings.py",
        "tests/factions/emperors_children/integration/test_court_spectacle_baseline.py",
        "tests/factions/emperors_children/test_selected_consumers.py",
        "tests/factions/emperors_children/test_shared_attack_consumers.py",
        "tests/factions/world_eaters/integration/test_queue6_two_rounds.py",
        "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py",
        "tests/factions/world_eaters/unit/test_brazen_butchers_v995.py",
        "tests/factions/world_eaters/unit/test_favoured_of_khorne.py",
        "tests/factions/world_eaters/unit/test_queue6_detachments.py",
        "tests/factions/world_eaters/unit/test_v995_detachments.py",
        "tests/factions/world_eaters/unit/test_vessels_enhancements.py",
        "tests/infrastructure/adapters/test_canonical_coverage_preflight.py",
        "tests/infrastructure/adapters/test_canonical_deployment.py",
        "tests/infrastructure/adapters/test_canonical_deployment_coverage.py",
        "tests/infrastructure/adapters/test_finite_candidates.py",
        "tests/infrastructure/adapters/test_followthrough_scenario.py",
        "tests/infrastructure/adapters/test_matched_attack_scenario.py",
        "tests/infrastructure/adapters/test_normal_move_scenario.py",
        "tests/infrastructure/adapters/test_opposing_shooter_scenario.py",
        "tests/infrastructure/adapters/test_runner_accounting.py",
        "tests/infrastructure/adapters/test_training_admission.py",
        "tests/infrastructure/adapters/unit/test_linux_authority.py",
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification.py",
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification_layout_b.py",
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification_layout_c.py",
        "tests/infrastructure/source/unit/test_core_catalog_descriptions.py",
        "tests/infrastructure/source/unit/test_deadly_demise_descriptions.py",
        "tests/infrastructure/source/unit/test_starfang_deep_strike.py",
        "tests/rules/rules04/unit/test_s25_permission_relevance.py",
        "tests/rules/rules24/unit/test_facade_evidence.py",
        "tests/rules/section07/test_mission_boundary.py",
        "tests/rules/section09/test_fortification_engagement.py",
        "tests/rules/section09/test_native_ordered_retreat.py",
    }
)


def timing_hints(path: Path) -> dict[str, float]:
    if not path.exists():
        return {}
    payload: object = json.loads(path.read_bytes())
    if not isinstance(payload, dict) or not isinstance(payload.get("case_seconds"), dict):
        raise TypeError("Behavioral timing hints require a case_seconds object.")
    hints: dict[str, float] = {}
    for node, value in cast(dict[str, object], payload["case_seconds"]).items():
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"Invalid behavioral scheduling weight for {node}.")
        hints[node] = float(value)
    return hints


def case_weights(nodes: tuple[str, ...], hints: dict[str, float]) -> dict[str, float]:
    return {node: hints.get(node, DEFAULT_CASE_SECONDS) for node in nodes}


def _assignment_workload(
    selectors: list[str],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> tuple[float, float]:
    return (
        max(selector_peaks[name] for name in selectors),
        math.fsum(selector_seconds[name] for name in selectors),
    )


def _separate_selector_pairs(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
    pairs: tuple[tuple[str, str], ...],
) -> None:
    """Move the right-hand selector when a banned pair shares a runner."""
    for left, right in pairs:
        source = next(
            (selectors for selectors in assignments if left in selectors and right in selectors),
            None,
        )
        if source is None:
            continue
        destinations = [
            selectors
            for selectors in assignments
            if selectors is not source
            and right not in selectors
            and left not in selectors
            and SERIAL_BEHAVIORAL_CASE not in selectors
            and (
                right not in ISOLATED_TIMED_SMOKE_CASES
                or ISOLATED_TIMED_SMOKE_CASES.isdisjoint(selectors)
            )
            and not (
                right in _HEAVY_CASES_OFF_ISOLATED_SMOKE
                and not ISOLATED_TIMED_SMOKE_CASES.isdisjoint(selectors)
            )
        ]
        if not destinations:
            continue
        source.remove(right)
        min(
            destinations,
            key=lambda selectors: _assignment_workload(selectors, selector_seconds, selector_peaks),
        ).append(right)


def _separate_contending_smokes(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Move only the neighbor of a smoke when they share a covered runner."""
    for smoke, neighbor in CONTENDING_SMOKE_SELECTORS:
        source = next(
            (
                selectors
                for selectors in assignments
                if smoke in selectors and neighbor in selectors
            ),
            None,
        )
        if source is None:
            continue
        destinations = [
            selectors
            for selectors in assignments
            if selectors is not source
            and SERIAL_BEHAVIORAL_CASE not in selectors
            and (
                neighbor not in ISOLATED_TIMED_SMOKE_CASES
                or ISOLATED_TIMED_SMOKE_CASES.isdisjoint(selectors)
            )
            and not any(
                selector.partition("::")[0].endswith("_two_rounds.py") for selector in selectors
            )
        ]
        if not destinations:
            continue
        source.remove(neighbor)
        min(
            destinations,
            key=lambda selectors: _assignment_workload(selectors, selector_seconds, selector_peaks),
        ).append(neighbor)


def _separate_megas_from_isolated_smokes(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Keep multi-hundred-second cases off isolated-smoke runners."""
    clique = frozenset(_MEGA_CASE_SEPARATION_CLIQUE)
    parked: list[str] = []
    # Only pull heavies off smoke/serial runners. Re-parking from parallel-only
    # runners recombines banned pairs onto one destination.
    for source in assignments:
        if ISOLATED_TIMED_SMOKE_CASES.isdisjoint(source) and SERIAL_BEHAVIORAL_CASE not in source:
            continue
        for mega in sorted(_HEAVY_CASES_OFF_ISOLATED_SMOKE.intersection(source)):
            source.remove(mega)
            parked.append(mega)
    if not parked:
        return
    # Keep megas off isolated smokes and the serial mirror: mirror already burns
    # exclusive lane time, and hosted variance near approval cannot absorb a mega.
    parallel_only = [
        selectors
        for selectors in assignments
        if ISOLATED_TIMED_SMOKE_CASES.isdisjoint(selectors)
        and SERIAL_BEHAVIORAL_CASE not in selectors
    ]
    if not parallel_only:
        # No legal parallel-only runner remains; restore in place.
        assignments[0].extend(parked)
        return
    for mega in sorted(parked, key=lambda name: (-selector_seconds[name], name)):
        without_clique_mate = [
            selectors
            for selectors in parallel_only
            if mega not in clique or clique.isdisjoint(selectors)
        ]
        without_other_megas = [
            selectors
            for selectors in without_clique_mate
            if _HEAVY_CASES_OFF_ISOLATED_SMOKE.isdisjoint(selectors)
        ]

        # Four parallel-only runners absorb megas/heavies without the mirror lane.
        mega_cap = 3
        under_cap = [
            selectors
            for selectors in (without_other_megas or without_clique_mate or parallel_only)
            if len(_HEAVY_CASES_OFF_ISOLATED_SMOKE.intersection(selectors)) < mega_cap
        ]
        destinations = under_cap or without_other_megas or without_clique_mate or parallel_only
        # Prefer total work, then peak. Peak-first scoring piles every trailing mega
        # onto the runner whose current peak is merely the smallest mega.
        min(
            destinations,
            key=lambda selectors: (
                math.fsum(selector_seconds[name] for name in [*selectors, mega]),
                max(selector_peaks[name] for name in [*selectors, mega]),
            ),
        ).append(mega)


# Hosted smoke remainders have finished at ~1.3x rem/4 under worker contention.
_SMOKE_REMAINDER_CONTENTION = 1.35


def _estimated_parallel_wall(
    selectors: list[str],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
    *,
    serial_cases: frozenset[str],
    contention: float = 1.0,
) -> float:
    serial = math.fsum(selector_seconds[name] for name in selectors if name in serial_cases)
    parallel = [name for name in selectors if name not in serial_cases]
    if not parallel:
        return serial
    parallel_sum = math.fsum(selector_seconds[name] for name in parallel)
    parallel_peak = max(selector_peaks[name] for name in parallel)
    parallel_wall = max(parallel_sum / BEHAVIORAL_CI_WORKERS, parallel_peak)
    if contention == 1.0:
        return serial + parallel_wall
    return serial + contention * parallel_wall


def _strip_mirror_to_cohort(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Keep the serial mirror runner to checkpoint cohort work only."""
    # Hosted mirror+cohort rem finished at ~1.4x rem/4; non-cohort neighbors pushed
    # approval over even when plain rem/4 looked safe.
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cohort = covered_native_checkpoint_cohort()
    pinned = serial_cases | cohort | _HEAVY_CASES_OFF_ISOLATED_SMOKE
    mirror = next(
        (selectors for selectors in assignments if SERIAL_BEHAVIORAL_CASE in selectors),
        None,
    )
    if mirror is None:
        return

    def wall(selectors: list[str]) -> float:
        if serial_cases.isdisjoint(selectors):
            return _estimated_parallel_wall(
                selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
            )
        return _estimated_parallel_wall(
            selectors,
            selector_seconds,
            selector_peaks,
            serial_cases=serial_cases,
            contention=_SMOKE_REMAINDER_CONTENTION,
        )

    mirror_target = 1350.0
    for _ in range(len(selector_seconds)):
        if wall(mirror) <= mirror_target:
            return
        movable = sorted(
            (
                name
                for name in mirror
                if name not in pinned and name.partition("::")[0] not in cohort
            ),
            key=lambda name: (-selector_seconds[name], name),
        )
        if not movable:
            return
        candidate = movable[0]
        # Prefer parallel-only runners, but spill onto smoke remainders that still
        # keep a contended cushion under approval after the move.
        smoke_cap = 1520.0
        candidates: list[tuple[float, float, list[str]]] = []
        for destination in assignments:
            if destination is mirror:
                continue
            grown = [*destination, candidate]
            new_dest_wall = wall(grown)
            is_smoke = not serial_cases.isdisjoint(destination)
            if is_smoke and new_dest_wall > smoke_cap:
                continue
            # Parallel-only first (0), then smoke (1); lightest wall within class.
            candidates.append((1.0 if is_smoke else 0.0, new_dest_wall, destination))
        if not candidates:
            return
        _class, _dest_wall, destination = min(candidates, key=lambda item: (item[0], item[1]))
        mirror.remove(candidate)
        destination.append(candidate)


def _lighten_serial_runners(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Move ordinary selectors off smoke/serial runners that still model over budget."""
    # Pack smoke remainders against contended walls; non-smoke rem/4 still
    # overestimates hosted finish times enough to absorb the drained work.
    target_wall = 1480.0
    non_smoke_cap = 2300.0
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cohort = covered_native_checkpoint_cohort()
    pinned = serial_cases | cohort | _HEAVY_CASES_OFF_ISOLATED_SMOKE

    def wall(selectors: list[str]) -> float:
        if serial_cases.isdisjoint(selectors):
            return _estimated_parallel_wall(
                selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
            )
        return _estimated_parallel_wall(
            selectors,
            selector_seconds,
            selector_peaks,
            serial_cases=serial_cases,
            contention=_SMOKE_REMAINDER_CONTENTION,
        )

    for _ in range(len(selector_seconds)):
        overloaded = [
            selectors
            for selectors in assignments
            if not serial_cases.isdisjoint(selectors) and wall(selectors) > target_wall
        ]
        if not overloaded:
            return
        source = max(overloaded, key=wall)
        source_wall = wall(source)
        movable = sorted(
            (
                name
                for name in source
                if name not in pinned and name.partition("::")[0] not in cohort
            ),
            key=lambda name: (-selector_seconds[name], name),
        )[:40]
        if not movable:
            return
        best: tuple[float, float, float, list[str], str] | None = None
        for candidate in movable:
            shrunk = [name for name in source if name != candidate]
            new_source_wall = wall(shrunk)
            for destination in assignments:
                if destination is source or not serial_cases.isdisjoint(destination):
                    continue
                grown = [*destination, candidate]
                new_dest_wall = wall(grown)
                if new_source_wall >= source_wall or new_dest_wall > non_smoke_cap:
                    continue
                score = (new_source_wall, new_dest_wall, -selector_seconds[candidate])
                if best is None or score < best[:3]:
                    best = (*score, destination, candidate)
        if best is None:
            return
        _max_wall, _dest_wall, _neg_weight, destination, candidate = best
        source.remove(candidate)
        destination.append(candidate)


def _rebalance_parallel_runners(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Drain smoke remainders, then equalize parallel-only runners among themselves."""
    # Pack smoke against contended rem/4; non-smoke rem/4 still overestimates enough
    # to absorb drained work when composition stays off mega/daemon cliques.
    smoke_target = 1480.0
    # Mega placement can already leave parallel-only runners above rem/4 of 1,850;
    # still allow smoke drains onto them because hosted non-smoke finishes lower.
    non_smoke_cap = 2300.0
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cohort = covered_native_checkpoint_cohort()
    pinned = serial_cases | cohort | _HEAVY_CASES_OFF_ISOLATED_SMOKE

    def has_serial(selectors: list[str]) -> bool:
        return not serial_cases.isdisjoint(selectors)

    def wall(selectors: list[str]) -> float:
        if has_serial(selectors):
            return _estimated_parallel_wall(
                selectors,
                selector_seconds,
                selector_peaks,
                serial_cases=serial_cases,
                contention=_SMOKE_REMAINDER_CONTENTION,
            )
        return _estimated_parallel_wall(
            selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
        )

    def movable_names(source: list[str]) -> list[str]:
        candidates = sorted(
            (
                name
                for name in source
                if name not in pinned and name.partition("::")[0] not in cohort
            ),
            key=lambda name: (-selector_seconds[name], name),
        )
        preferred = [name for name in candidates if selector_seconds[name] <= 220.0][:40]
        return preferred or candidates[:40]

    # Phase 1: drain smoke/serial runners onto parallel-only destinations.
    for _ in range(len(selector_seconds)):
        smoke_over = [
            selectors
            for selectors in assignments
            if has_serial(selectors) and wall(selectors) > smoke_target
        ]
        if not smoke_over:
            break
        source = max(smoke_over, key=wall)
        source_wall = wall(source)
        movable = movable_names(source)
        if not movable:
            break
        best: tuple[float, float, float, list[str], str] | None = None
        for candidate in movable:
            shrunk = [name for name in source if name != candidate]
            new_source_wall = wall(shrunk)
            for destination in assignments:
                if destination is source or has_serial(destination):
                    continue
                grown = [*destination, candidate]
                new_dest_wall = wall(grown)
                if new_source_wall >= source_wall or new_dest_wall > non_smoke_cap:
                    continue
                score = (new_source_wall, new_dest_wall, -selector_seconds[candidate])
                if best is None or score < best[:3]:
                    best = (*score, destination, candidate)
        if best is None:
            break
        _max_wall, _dest_wall, _neg_weight, destination, candidate = best
        source.remove(candidate)
        destination.append(candidate)

    # Phase 2: equalize parallel-only runners so a multi-mega shard sheds rem.
    parallel_only = [selectors for selectors in assignments if not has_serial(selectors)]
    for _ in range(len(selector_seconds)):
        if len(parallel_only) < 2:
            return
        source = max(parallel_only, key=wall)
        destination = min(parallel_only, key=wall)
        source_wall = wall(source)
        dest_wall = wall(destination)
        if source_wall - dest_wall < 40.0:
            return
        movable = movable_names(source)
        if not movable:
            return
        best_move: tuple[float, float, str] | None = None
        for candidate in movable:
            if candidate in _HEAVY_CASES_OFF_ISOLATED_SMOKE and (
                len(_HEAVY_CASES_OFF_ISOLATED_SMOKE.intersection(destination)) >= 1
            ):
                continue
            shrunk = [name for name in source if name != candidate]
            grown = [*destination, candidate]
            new_source_wall = wall(shrunk)
            new_dest_wall = wall(grown)
            new_span = abs(new_source_wall - new_dest_wall)
            old_span = source_wall - dest_wall
            if new_source_wall >= source_wall or new_span >= old_span:
                continue
            move_score = (new_span, max(new_source_wall, new_dest_wall), candidate)
            if best_move is None or move_score[:2] < best_move[:2]:
                best_move = move_score
        if best_move is None:
            return
        _span, _peak, candidate = best_move
        source.remove(candidate)
        destination.append(candidate)


def _cap_mid_megas_per_runner(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Keep at most two mid-mega cases on any parallel-only runner."""
    mid = frozenset(_MID_MEGA_SEPARATION_CASES)
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cap = 2

    def wall(selectors: list[str]) -> float:
        return _estimated_parallel_wall(
            selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
        )

    for _ in range(len(selector_seconds)):
        overloaded = [
            selectors
            for selectors in assignments
            if serial_cases.isdisjoint(selectors) and len(mid.intersection(selectors)) > cap
        ]
        if not overloaded:
            return
        source = max(overloaded, key=lambda selectors: len(mid.intersection(selectors)))
        extras = sorted(
            mid.intersection(source),
            key=lambda name: (-selector_seconds[name], name),
        )[cap:]
        for candidate in extras:
            destinations = [
                selectors
                for selectors in assignments
                if selectors is not source
                and serial_cases.isdisjoint(selectors)
                and candidate not in selectors
                and len(mid.intersection(selectors)) < cap
            ]
            if not destinations:
                return
            source.remove(candidate)
            min(
                destinations,
                key=lambda selectors: (len(mid.intersection(selectors)), wall(selectors)),
            ).append(candidate)


def _cap_s25_permission_load(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Spread s25 permission-relevance cases when one runner owns too many."""
    s25_module = "tests/rules/rules04/unit/test_s25_permission_relevance.py"
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    target_sum = 1100.0

    def wall(selectors: list[str]) -> float:
        return _estimated_parallel_wall(
            selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
        )

    def s25_sum(selectors: list[str]) -> float:
        return math.fsum(
            selector_seconds[name] for name in selectors if name.startswith(s25_module)
        )

    for _ in range(len(selector_seconds)):
        overloaded = [selectors for selectors in assignments if s25_sum(selectors) > target_sum]
        if not overloaded:
            return
        source = max(overloaded, key=s25_sum)
        candidates = sorted(
            (name for name in source if name.startswith(s25_module)),
            key=lambda name: (-selector_seconds[name], name),
        )
        if not candidates:
            return
        candidate = candidates[0]
        source_sum = s25_sum(source)
        destinations = [
            selectors
            for selectors in assignments
            if selectors is not source
            and s25_sum(selectors) < source_sum
            and (serial_cases.isdisjoint(selectors) or wall([*selectors, candidate]) <= 1540.0)
        ]
        if not destinations:
            return
        source.remove(candidate)
        min(
            destinations,
            key=lambda selectors: (s25_sum(selectors), wall(selectors)),
        ).append(candidate)


def _fill_light_smokes_from_parallel(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Move ordinary rem from overloaded parallel runners onto light smoke remainders."""
    smoke_cap = 1540.0
    parallel_target = 2100.0
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cohort = covered_native_checkpoint_cohort()
    pinned = serial_cases | cohort | _HEAVY_CASES_OFF_ISOLATED_SMOKE

    def wall(selectors: list[str]) -> float:
        if serial_cases.isdisjoint(selectors):
            return _estimated_parallel_wall(
                selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
            )
        return _estimated_parallel_wall(
            selectors,
            selector_seconds,
            selector_peaks,
            serial_cases=serial_cases,
            contention=_SMOKE_REMAINDER_CONTENTION,
        )

    for _ in range(len(selector_seconds)):
        parallel_over = [
            selectors
            for selectors in assignments
            if serial_cases.isdisjoint(selectors) and wall(selectors) > parallel_target
        ]
        smoke_room = [
            selectors
            for selectors in assignments
            if not serial_cases.isdisjoint(selectors)
            and SERIAL_BEHAVIORAL_CASE not in selectors
            and wall(selectors) < smoke_cap
        ]
        if not parallel_over or not smoke_room:
            return
        source = max(parallel_over, key=wall)
        source_wall = wall(source)
        movable = sorted(
            (
                name
                for name in source
                if name not in pinned
                and name.partition("::")[0] not in cohort
                and not name.startswith(CANONICAL_REFERENCE_CASE_PREFIX)
            ),
            key=lambda name: (-selector_seconds[name], name),
        )[:40]
        if not movable:
            return
        best: tuple[float, float, list[str], str] | None = None
        for candidate in movable:
            shrunk = [name for name in source if name != candidate]
            new_source_wall = wall(shrunk)
            for destination in smoke_room:
                grown = [*destination, candidate]
                new_dest_wall = wall(grown)
                if new_source_wall >= source_wall or new_dest_wall > smoke_cap:
                    continue
                score = (new_dest_wall, new_source_wall)
                if best is None or score < best[:2]:
                    best = (*score, destination, candidate)
        if best is None:
            return
        _dest_wall, _src_wall, destination, candidate = best
        source.remove(candidate)
        destination.append(candidate)


def _spread_canonical_reference_cases(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Keep at most one heavy canonical reference case per runner."""
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}

    def wall(selectors: list[str]) -> float:
        return _estimated_parallel_wall(
            selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
        )

    for _ in range(len(selector_seconds)):
        overloaded = [
            selectors
            for selectors in assignments
            if sum(1 for name in selectors if name.startswith(CANONICAL_REFERENCE_CASE_PREFIX)) > 1
        ]
        if not overloaded:
            return
        source = max(
            overloaded,
            key=lambda selectors: sum(
                selector_seconds[name]
                for name in selectors
                if name.startswith(CANONICAL_REFERENCE_CASE_PREFIX)
            ),
        )
        refs = sorted(
            (name for name in source if name.startswith(CANONICAL_REFERENCE_CASE_PREFIX)),
            key=lambda name: (-selector_seconds[name], name),
        )
        # Keep the heaviest reference; move the rest.
        for candidate in refs[1:]:
            destinations = [
                selectors
                for selectors in assignments
                if selectors is not source
                and SERIAL_BEHAVIORAL_CASE not in selectors
                and not any(name.startswith(CANONICAL_REFERENCE_CASE_PREFIX) for name in selectors)
            ]
            if not destinations:
                return
            source.remove(candidate)
            min(destinations, key=wall).append(candidate)


def _lighten_heavy_parallel_runners(
    assignments: list[list[str]],
    selector_seconds: dict[str, float],
    selector_peaks: dict[str, float],
) -> None:
    """Drain ordinary rem off mega/heavy parallel runners past a plain-wall cap."""
    target_wall = 2050.0
    dest_cap = 2400.0
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    cohort = covered_native_checkpoint_cohort()
    pinned = serial_cases | cohort | _HEAVY_CASES_OFF_ISOLATED_SMOKE

    def wall(selectors: list[str]) -> float:
        return _estimated_parallel_wall(
            selectors, selector_seconds, selector_peaks, serial_cases=serial_cases
        )

    def has_heavy(selectors: list[str]) -> bool:
        return not _HEAVY_CASES_OFF_ISOLATED_SMOKE.isdisjoint(selectors)

    for _ in range(len(selector_seconds)):
        heavy_sources = [
            selectors
            for selectors in assignments
            if has_heavy(selectors)
            and serial_cases.isdisjoint(selectors)
            and wall(selectors) > target_wall
        ]
        if not heavy_sources:
            return
        source = max(heavy_sources, key=wall)
        source_wall = wall(source)
        movable = sorted(
            (
                name
                for name in source
                if name not in pinned and name.partition("::")[0] not in cohort
            ),
            key=lambda name: (-selector_seconds[name], name),
        )[:40]
        if not movable:
            return
        best: tuple[float, float, float, list[str], str] | None = None
        for candidate in movable:
            shrunk = [name for name in source if name != candidate]
            new_source_wall = wall(shrunk)
            for destination in assignments:
                if destination is source or not serial_cases.isdisjoint(destination):
                    continue
                if candidate in _HEAVY_CASES_OFF_ISOLATED_SMOKE and (
                    len(_HEAVY_CASES_OFF_ISOLATED_SMOKE.intersection(destination)) >= 1
                ):
                    continue
                if candidate.startswith(CANONICAL_REFERENCE_CASE_PREFIX) and any(
                    name.startswith(CANONICAL_REFERENCE_CASE_PREFIX) for name in destination
                ):
                    continue
                grown = [*destination, candidate]
                new_dest_wall = wall(grown)
                if new_source_wall >= source_wall or new_dest_wall > dest_cap:
                    continue
                # Prefer destinations without heavies when walls tie.
                score = (
                    new_source_wall,
                    new_dest_wall,
                    1.0 if has_heavy(destination) else 0.0,
                )
                if best is None or score < best[:3]:
                    best = (*score, destination, candidate)
        if best is None:
            return
        _src, _dst, _heavy_flag, destination, candidate = best
        source.remove(candidate)
        destination.append(candidate)


def assign_nodes(
    nodes: tuple[str, ...], hints: dict[str, float], shard_count: int
) -> tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]:
    if shard_count < 1 or len(nodes) != len(set(nodes)):
        raise ValueError("Behavioral sharding requires unique nodes and a positive shard count.")
    groups: dict[str, list[str]] = defaultdict(list)
    # Ensure that zero-second observations still distribute across nonempty jobs.
    weights = {node: max(1e-9, seconds) for node, seconds in case_weights(nodes, hints).items()}
    for node in sorted(nodes):
        owner, separator, _ = node.partition("::")
        if not separator or "\n" in node or "\r" in node:
            raise ValueError(f"Invalid pytest node ID: {node!r}")
        selector = owner
        if (
            node == SERIAL_BEHAVIORAL_CASE
            or node in ISOLATED_TIMED_SMOKE_CASES
            or owner in SPLIT_MODULES
            or node.startswith(CANONICAL_REFERENCE_CASE_PREFIX)
        ):
            selector = node
        groups[selector].append(node)
    if not covered_native_checkpoint_cohort() <= groups.keys():
        raise ValueError("Behavioral collection omitted a mirror/native checkpoint test selector.")
    seconds = {
        selector: math.fsum(weights[node] for node in members)
        for selector, members in groups.items()
    }
    shards = _balanced_shards(
        durations=seconds,
        case_seconds=weights,
        shard_count=shard_count,
        additional_serial_cases=ISOLATED_TIMED_SMOKE_CASES,
        separate_selectors=EXPENSIVE_SELECTOR_PAIRS,
    )
    assignments = [list(shard.test_files) for shard in shards]
    peaks = {
        selector: max(weights[node] for node in members) for selector, members in groups.items()
    }
    _separate_contending_smokes(assignments, seconds, peaks)
    # Lighten smoke/serial remainders before parking megas so the non-smoke
    # runners still have capacity when megas are redistributed.
    _lighten_serial_runners(assignments, seconds, peaks)
    _separate_megas_from_isolated_smokes(assignments, seconds, peaks)
    _rebalance_parallel_runners(assignments, seconds, peaks)
    # Contending neighbors must stay off smoke runners after rebalance drains.
    _separate_contending_smokes(assignments, seconds, peaks)
    banned_pairs = (
        (_MONO_GOD_PLAGUE_CASE, _DAEMONS_MONSTER_MASH_CAVALCADE_CASE),
        (_MONO_GOD_PLAGUE_CASE, _FOLLOWTHROUGH_PAIR_JSON_CASE),
        *_pairwise_expensive_pairs(_MEGA_CASE_SEPARATION_CLIQUE),
        *_pairwise_expensive_pairs(_MID_MEGA_SEPARATION_CASES),
    )
    # Expensive pairs can recombine during rem drains; force them apart again.
    _separate_selector_pairs(assignments, seconds, peaks, banned_pairs)
    # Mirror+cohort rem is pinned; strip every other neighbor after rebalance.
    _strip_mirror_to_cohort(assignments, seconds, peaks)
    # Re-equalize parallel-only runners after the mirror dump, then re-split pairs.
    _rebalance_parallel_runners(assignments, seconds, peaks)
    _separate_contending_smokes(assignments, seconds, peaks)
    _separate_selector_pairs(assignments, seconds, peaks, banned_pairs)
    _strip_mirror_to_cohort(assignments, seconds, peaks)
    _spread_canonical_reference_cases(assignments, seconds, peaks)
    _cap_mid_megas_per_runner(assignments, seconds, peaks)
    _cap_s25_permission_load(assignments, seconds, peaks)
    _lighten_heavy_parallel_runners(assignments, seconds, peaks)
    _fill_light_smokes_from_parallel(assignments, seconds, peaks)
    # Keep invariants after rem drains. Re-park heavies off smoke only after drains.
    _separate_megas_from_isolated_smokes(assignments, seconds, peaks)
    _lighten_heavy_parallel_runners(assignments, seconds, peaks)
    _separate_selector_pairs(assignments, seconds, peaks, banned_pairs)
    _separate_contending_smokes(assignments, seconds, peaks)
    _strip_mirror_to_cohort(assignments, seconds, peaks)
    _separate_megas_from_isolated_smokes(assignments, seconds, peaks)
    _cap_s25_permission_load(assignments, seconds, peaks)
    _separate_selector_pairs(assignments, seconds, peaks, banned_pairs)
    # Re-split mega clique mates that recombined on parallel-only runners.
    _separate_selector_pairs(assignments, seconds, peaks, banned_pairs)
    # Final smoke drain after mirror/s25/pair moves.
    _lighten_serial_runners(assignments, seconds, peaks)
    # Mid-mega cap absolutely last so later pair splits cannot restack them.
    _cap_mid_megas_per_runner(assignments, seconds, peaks)
    plan: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    for assignment in assignments:
        selectors: list[str] = []
        members: list[str] = []
        for selector in sorted(assignment):
            members.extend(groups[selector])
            if (
                selector == CANONICAL_DEPLOYMENT_COVERAGE_MODULE
                or selector in ISOLATED_TIMED_SMOKE_MODULES
            ):
                # Preserve grouping while allowing the runner to select each case once.
                selectors.extend(groups[selector])
            else:
                selectors.append(selector)
        plan.append((tuple(selectors), tuple(sorted(members))))
    if sorted(node for _, members in plan for node in members) != sorted(nodes):
        raise ValueError("Behavioral shard plan does not cover every collected node exactly once.")
    return tuple(plan)


class Collection:
    nodes: tuple[str, ...] = ()

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.nodes = tuple(item.nodeid for item in session.items)


def build_plan(hint_path: Path, shard_count: int, output: Path | None) -> None:
    selected = behavioral_selection(ROOT)
    collection = Collection()
    outcome = pytest.main(
        ["--collect-only", "-qq", "-n0", "--no-cov", *selected.active_files], plugins=[collection]
    )
    if outcome != pytest.ExitCode.OK:
        raise SystemExit(outcome)
    owners = {node.split("::", 1)[0] for node in collection.nodes}
    differing_files = owners ^ set(selected.active_files)
    if differing_files:
        raise ValueError(
            f"Behavioral collection differs from selected files: {sorted(differing_files)}"
        )
    # A newly collected long case can have an observed hosted time before the
    # next complete scheduled run records it. Prefer scheduled observations.
    focused_hints = timing_hints(ROOT / "ci" / "behavioral-hosted-timing-hints.json")
    hints = focused_hints | timing_hints(hint_path)
    # The exact full-roster cases now run in an isolated lane, as measured in these observations.
    # Cached timings can include a previous run where other workers were active during the game.
    hints.update(
        {
            node: focused_hints[node]
            for node in QUEUE6_FULL_ROSTER_SMOKE_CASES.intersection(focused_hints)
        }
    )
    plan = assign_nodes(collection.nodes, hints, shard_count)
    if output is not None:
        output.mkdir(parents=True, exist_ok=False)
        (output / "durations.json").write_text(
            json.dumps({"case_seconds": hints}, sort_keys=True) + "\n", encoding="utf-8"
        )
        for index, (selectors, nodes) in enumerate(plan, 1):
            (output / f"shard-{index}.txt").write_text(
                "\n".join(selectors) + "\n", encoding="utf-8"
            )
            (output / f"shard-{index}.json").write_text(
                json.dumps(nodes, indent=2) + "\n", encoding="utf-8"
            )
    unknown = len(set(collection.nodes) - hints.keys())
    print(
        f"Collected {len(collection.nodes)} unique nodes in {len(plan)} shards. "
        f"{unknown} use default weight."
    )


def refresh_hints(junit: Path, plan: Path, output: Path, source: str) -> None:
    members = [plan / f"shard-{index}.json" for index in range(1, 13)]
    if set(members) != set(plan.glob("shard-*.json")):
        raise ValueError("Weekly refresh requires the complete twelve-shard collection plan.")
    reports = sorted(junit.rglob("behavior-shard-*.xml"))
    reports_by_name = {path.name: path for path in reports}
    case_seconds: dict[str, float] = {}
    hashes: list[str] = []
    expected_reports: set[str] = set()
    for index, member in enumerate(members, 1):
        nodes = cast(list[str], json.loads(member.read_bytes()))
        if not nodes or len(nodes) != len(set(nodes)) or case_seconds.keys() & set(nodes):
            raise ValueError("Weekly timing inventory must have disjoint nonempty shards.")
        timed_smokes = ISOLATED_TIMED_SMOKE_CASES.intersection(nodes)
        report_names = []
        if set(nodes) - timed_smokes - {SERIAL_BEHAVIORAL_CASE}:
            report_names.append(f"behavior-shard-{index}.xml")
        if SERIAL_BEHAVIORAL_CASE in nodes:
            report_names.append(f"behavior-shard-{index}-isolated-mirror.xml")
        if timed_smokes:
            report_names.append(f"behavior-shard-{index}-isolated-smokes.xml")
        expected_reports.update(report_names)
        files = frozenset(node.split("::", 1)[0] for node in nodes)
        observed: dict[str, float] = {}
        _, shard_hashes, _ = _parse_junit_profiles(
            (
                (path, path.read_bytes())
                for name in report_names
                if (path := reports_by_name.get(name))
            ),
            expected=files,
            case_seconds=observed,
        )
        if observed.keys() != set(nodes):
            raise ValueError("Weekly JUnit and collection differ in behavioral node membership.")
        case_seconds.update(observed)
        hashes.extend(shard_hashes)
    if len(reports) != len(expected_reports) or expected_reports != reports_by_name.keys():
        raise ValueError("Weekly JUnit reports are missing, duplicated or unexpected.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"source": source, "junit_sha256": sorted(hashes), "case_seconds": case_seconds},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
