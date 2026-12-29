"""Build the behavioral CI plan from the current pytest collection."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from scripts.behavioral_deadline import APPROVAL_SECONDS
from scripts.build_test_shards import (
    BEHAVIORAL_CI_WORKERS,
    SERIAL_BEHAVIORAL_CASE,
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
EC_MUSTER_MODULE = "tests/factions/emperors_children/integration/test_december_muster.py"
EC_MUSTER_REPLAY = f"{EC_MUSTER_MODULE}::test_december_ec_muster_two_rounds_and_exact_replay"
EC_RAPID_REPLAY = f"{EC_MUSTER_MODULE}::test_rapid_two_round_restore_and_replay"

EC_COURT_MODULE = "tests/factions/emperors_children/integration/test_december_court.py"
EC_COURT_REPLAY = f"{EC_COURT_MODULE}::test_december_court_of_slaughter_two_rounds_and_replay"
EC_COURT_CASES = frozenset(
    {
        EC_COURT_REPLAY,
        f"{EC_COURT_MODULE}::test_december_court_setup_views_and_replay",
        f"{EC_COURT_MODULE}::test_december_punishment_through_first_turn_and_exact_replay",
    }
)
CULT_MODULE = "tests/factions/world_eaters/integration/test_cult_destruction.py"
CULT_CASES = frozenset(
    f"{CULT_MODULE}::test_paid_destruction_window[{case}]" for case in ("drawn", "vengeance")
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
BRAZEN_BUTCHERS_SMOKE_CASE = (
    "tests/factions/world_eaters/integration/test_brazen_butchers_two_rounds.py"
    "::test_daemon_engine_terminator_strike_force_plays_two_rounds"
)
ISOLATED_TIMED_SMOKE_CASES = frozenset(
    {
        *QUEUE6_FULL_ROSTER_SMOKE_CASES,
        BERZERKERS_MEATGRINDER_SMOKE_CASE,
        BRAZEN_BUTCHERS_SMOKE_CASE,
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
# Four costly fixture families fit the four parallel lanes left after the mirror
# and seven isolated smokes. The two coverage consumers share an existing cache;
# matched-attack cases share a module fixture. Keep their measured weights intact.
MATCHED_ATTACK_MODULE = "tests/infrastructure/adapters/test_matched_attack_scenario.py"
FIXTURE_REUSE_GROUPS = (
    frozenset(
        {
            _MATCHED_REPORT_CASE,
            _MATCHED_BOTH_ATTACKS_CASE,
            f"{MATCHED_ATTACK_MODULE}::test_matched_report_rejects_wrong_config_unreached_and_extra_ordinary_decisions",
            f"{MATCHED_ATTACK_MODULE}::test_matched_report_rejects_same_count_endpoint_drift",
        }
    ),
    frozenset({_COMPLETE_CANONICAL_COVERAGE_CASE, _CANONICAL_PREFLIGHT_TAMPER_CASE}),
)
_MEGA_FAMILIES = (
    FIXTURE_REUSE_GROUPS[0],
    FIXTURE_REUSE_GROUPS[1],
    frozenset({_MONO_GOD_PLAGUE_CASE}),
    frozenset({_MONO_GOD_SCINTILLATING_CASE}),
)
_MID_CASES = frozenset(
    {
        _ANVANTH_SMOKE_CASE,
        _OPPOSING_SHOOTER_CASE,
        _NORMAL_MOVE_REPLAY_CASE,
        _DAEMONS_MONSTER_MASH_CAVALCADE_CASE,
        _FOLLOWTHROUGH_PAIR_JSON_CASE,
    }
)
_HEAVY_CASES = frozenset(name for family in (*_MEGA_FAMILIES, _MID_CASES) for name in family)
# Retain named exclusions from the covered-run investigation and separate four
# costly fixture families. A six-case mid-sized clique cannot fit four lanes;
# co-location alone does not establish the cause of a timeout.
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
    (_MONO_GOD_PLAGUE_CASE, _DAEMONS_MONSTER_MASH_CAVALCADE_CASE),
    (_MONO_GOD_PLAGUE_CASE, _FOLLOWTHROUGH_PAIR_JSON_CASE),
    (_MATCHED_BOTH_ATTACKS_CASE, _OPPOSING_SHOOTER_CASE),
    (_ANVANTH_SMOKE_CASE, _DAEMONS_MONSTER_MASH_CAVALCADE_CASE),
    (_COMPLETE_CANONICAL_COVERAGE_CASE, _NORMAL_MOVE_REPLAY_CASE),
    *(
        (left, right)
        for index, family in enumerate(_MEGA_FAMILIES)
        for other in _MEGA_FAMILIES[index + 1 :]
        for left in sorted(family)
        for right in sorted(other)
    ),
)
# Keep the existing long-running modules divisible between jobs.
# Whole-module packing of these workloads has exceeded the 1,620s covered approval
# budget when LPT leaves the blob on one runner with other heavy selectors.
SPLIT_MODULES = frozenset(
    {
        "tests/factions/chaos_daemons/unit/test_shadow_legion_allies.py",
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
        EC_MUSTER_MODULE,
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
        MATCHED_ATTACK_MODULE,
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


# Retain the observed smoke-remainder allowance as a planning estimate only.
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
    return serial + contention * max(
        math.fsum(selector_seconds[name] for name in parallel) / BEHAVIORAL_CI_WORKERS,
        max(selector_peaks[name] for name in parallel),
    )


def _validate_assignments(assignments: list[list[str]], expected: set[str]) -> None:
    flattened = [name for batch in assignments for name in batch]
    if (
        len(flattened) != len(expected)
        or set(flattened) != expected
        or any(not batch for batch in assignments)
    ):
        raise ValueError(
            "Behavioral plan requires every selector exactly once and nonempty shards."
        )
    cohort = covered_native_checkpoint_cohort()
    serial = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    pairs = (*EXPENSIVE_SELECTOR_PAIRS, *CONTENDING_SMOKE_SELECTORS)
    for batch in assignments:
        names = set(batch)
        if len(serial.intersection(names)) > 1:
            raise ValueError("Behavioral plan combined isolated serial cases.")
        if SERIAL_BEHAVIORAL_CASE in names and not cohort <= names:
            raise ValueError("Behavioral mirror must own its complete checkpoint cohort.")
        if not serial.isdisjoint(names) and not _HEAVY_CASES.isdisjoint(names):
            raise ValueError("Behavioral heavy case shares an isolated smoke runner.")
        if len(_MID_CASES.intersection(names)) > 2:
            raise ValueError("Behavioral plan stacked more than two mid-sized heavy cases.")
        if sum(name.startswith(CANONICAL_REFERENCE_CASE_PREFIX) for name in names) > 1:
            raise ValueError("Behavioral plan stacked canonical reference cases.")
        if any(left in names and right in names for left, right in pairs):
            raise ValueError("Behavioral plan combined an expensive selector pair.")
    if not any(cohort <= set(batch) for batch in assignments):
        raise ValueError("Behavioral plan split the covered checkpoint cohort.")
    for reuse in FIXTURE_REUSE_GROUPS:
        present = reuse.intersection(expected)
        if present and not any(present <= set(batch) for batch in assignments):
            raise ValueError("Behavioral plan split a shared fixture group.")


def peerless_transfer(
    assignments: list[list[str]], groups: dict[str, list[str]], hints: dict[str, float]
) -> tuple[str, ...]:
    """Recognize the default-weight collision in hosted run 51171040468."""
    if len(assignments) != 12:
        return ()
    donor, receiver = assignments[8], assignments[11]
    peerless = f"{EC_MUSTER_MODULE}::test_peerless_two_round_restore_and_replay"
    modules = (
        "tests/factions/chaos_daemons/integration/test_epidemius_v1008.py",
        "tests/factions/world_eaters/integration/test_december_maulerfiend.py",
        "tests/factions/chaos_daemons/integration/test_discordant_disruption_v1008.py",
    )
    if (
        peerless not in donor
        or not FIXTURE_REUSE_GROUPS[1].issubset(donor)
        or not set(modules).issubset(donor)
        or _MONO_GOD_PLAGUE_CASE not in receiver
        or EC_COURT_MODULE in receiver
        or any(name.startswith(f"{EC_MUSTER_MODULE}::") for name in receiver)
        or not (ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}).isdisjoint(receiver)
        or any(not group.isdisjoint(modules) for group in FIXTURE_REUSE_GROUPS)
    ):
        return ()
    for module, size in zip(modules, (15, 11, 10), strict=True):
        if len(groups[module]) != size or any(node in hints for node in groups[module]):
            return ()
    if f"{modules[0]}::test_fresh_threshold_after_full_reset" not in groups[modules[0]]:
        return ()
    return modules


def apply_peerless_transfer(
    assignments: list[list[str]],
    groups: dict[str, list[str]],
    hints: dict[str, float],
    allowed: Callable[[tuple[str, ...], int], bool],
    score: Callable[[tuple[str, ...], int], tuple[float, float, int]],
) -> None:
    # Keep Peerless first and the two canonical coverage consumers together.
    # Move only intact unmeasured modules, without modifying their weights.
    transfer = peerless_transfer(assignments, groups, hints)
    if (
        transfer
        and allowed(transfer, 11)
        and score(transfer, 11)[0] < min(APPROVAL_SECONDS, score((), 8)[0])
    ):
        for name in transfer:
            assignments[8].remove(name)
        assignments[11].extend(transfer)


def _shard_11_transfers(
    assignments: list[list[str]], groups: dict[str, list[str]]
) -> tuple[tuple[int, tuple[str, ...]], ...]:
    # Both attempts of 49501740805 expired on shard 11. Keep the long games
    # and shared fixtures in place. Only move the donor's existing slices
    # when the same games and isolated receivers coincide after packing.
    if len(assignments) != 12:
        return ()
    source = assignments[10]
    cult = CULT_MODULE
    anchors = {
        f"{EC_MUSTER_MODULE}::test_december_ec_second_layout_restore_and_replay",
        _MONO_GOD_SCINTILLATING_CASE,
        _DAEMONS_MONSTER_MASH_CAVALCADE_CASE,
        cult,
    }
    if (
        not anchors.issubset(source)
        or BERZERKERS_MEATGRINDER_SMOKE_CASE not in assignments[3]
        or BRAZEN_BUTCHERS_SMOKE_CASE not in assignments[7]
        or set(groups[cult]) != CULT_CASES
    ):
        return ()

    def on_donor(module: str) -> tuple[str, ...]:
        return tuple(name for name in source if name.startswith(f"{module}::"))

    bindings = on_donor("tests/factions/chaos_daemons/unit/test_mono_god_legion_bindings.py")
    layout_c = on_donor(
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification_layout_c.py"
    )
    training = on_donor("tests/infrastructure/adapters/test_training_admission.py")
    if not bindings or not layout_c or not training:
        return ()
    return ((3, bindings + layout_c), (7, (*training, cult)))


def court_collision(
    assignments: list[list[str]], groups: dict[str, list[str]], hints: dict[str, float]
) -> bool:
    """Recognize the unmeasured Court/Cult collision after ordinary packing."""
    if len(assignments) != 12:
        return False
    donor, receiver = assignments[6], assignments[11]
    return (
        {EC_COURT_MODULE, CULT_MODULE, PRESERVE_SCENARIO_REPLAY_CASE}.issubset(donor)
        and set(groups[EC_COURT_MODULE]) == EC_COURT_CASES
        and set(groups[CULT_MODULE]) == CULT_CASES
        and (EC_COURT_CASES | CULT_CASES).isdisjoint(hints)
        and _MONO_GOD_PLAGUE_CASE in receiver
        and (ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}).isdisjoint(receiver)
        and not any(name.startswith(f"{EC_MUSTER_MODULE}::") for name in receiver)
        and all(EC_COURT_MODULE not in group for group in FIXTURE_REUSE_GROUPS)
    )


def court_priority(
    selectors: list[str], nodes: tuple[str, ...], hints: dict[str, float], workers: int
) -> str | None:
    # Only the guarded move emits Court ahead of an earlier selector. A normally
    # sorted manifest containing Court on shard 12 must retain ordinary dispatch.
    if (
        workers == BEHAVIORAL_CI_WORKERS
        and selectors[:1] == [EC_COURT_MODULE]
        and min(selectors) < EC_COURT_MODULE
        and _MONO_GOD_PLAGUE_CASE in nodes
        and {n for n in nodes if n.startswith(f"{EC_COURT_MODULE}::")} == EC_COURT_CASES
        and (EC_COURT_CASES | CULT_CASES).isdisjoint(hints)
        and CULT_CASES.isdisjoint(nodes)
    ):
        return EC_COURT_REPLAY
    return None


# Run 51229827361, attempt 1. Bind the original post-packing groups and hints.
# A changed plan retires this transfer.
def _layout_digest(layout: object) -> str:
    encoded = json.dumps(layout, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def transfer_completed_selectors(
    assignments: list[list[str]],
    transfers: dict[int, tuple[str, ...]],
    allowed: Callable[[tuple[str, ...], int], bool],
    score: Callable[[tuple[str, ...], int], tuple[float, float, int]],
) -> None:
    # Check combined bundles before changing any shard.
    donor = assignments[6]
    for shard, bundle in transfers.items():
        index = shard - 1
        if (
            not set(bundle).issubset(donor)
            or not allowed(bundle, index)
            or score(bundle, index)[0] >= APPROVAL_SECONDS
        ):
            return
    for shard, bundle in transfers.items():
        for name in bundle:
            donor.remove(name)
        assignments[shard - 1].extend(bundle)


def reassign_completed_selectors(
    assignments: list[list[str]],
    moves: list[tuple[int, int, str]],
    seconds: dict[str, float],
    peaks: dict[str, float],
) -> list[list[str]]:
    """Apply one plan atomically before assign_nodes validates the entire partition."""
    serial = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    protected = serial | _HEAVY_CASES | covered_native_checkpoint_cohort()
    result = [batch.copy() for batch in assignments]
    seen: set[str] = set()
    receivers: set[int] = set()
    for donor, receiver, name in moves:
        if (
            not 2 <= donor <= len(assignments)
            or not 2 <= receiver <= len(assignments)
            or donor == receiver
            or name in protected
            or name in seen
            or name not in assignments[donor - 1]
        ):
            raise ValueError("Invalid completed selector transfer.")
        seen.add(name)
        receivers.add(receiver - 1)
        result[donor - 1].remove(name)
        result[receiver - 1].append(name)
    for index in receivers:
        batch = result[index]
        if (
            _estimated_parallel_wall(
                batch,
                seconds,
                peaks,
                serial_cases=serial,
                contention=1.0 if serial.isdisjoint(batch) else _SMOKE_REMAINDER_CONTENTION,
            )
            >= APPROVAL_SECONDS
        ):
            raise ValueError("Completed selector transfers exceed the receiver budget.")
    return result


def _capacity_assignments(
    groups: dict[str, list[str]], seconds: dict[str, float], peaks: dict[str, float]
) -> list[list[str]]:
    """Replay the measured cohort partition, moving only completed selectors."""
    raw = (ROOT / "ci/behavioral-capacity-v1.json").read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "da119a226c790381757d8f2dfe88a63ce5e24f8ab5764233f367f690a4412747"
    ):
        raise ValueError("Behavioral capacity data changed.")
    data = cast(dict[str, object], json.loads(raw))
    if _layout_digest(groups) != data["groups_sha256"]:
        raise ValueError("Behavioral selector grouping changed.")
    origins = cast(list[int], data["original_shard_by_sorted_selector"])
    original: list[list[str]] = [[] for _ in range(12)]
    for name, shard in zip(sorted(groups), origins, strict=True):
        if type(shard) is not int or not 1 <= shard <= 12:
            raise ValueError("Invalid original behavioral shard.")
        original[shard - 1].append(name)
    _validate_assignments(original, set(groups))
    moves = cast(list[tuple[int, int, str]], data["completed_transfers"])
    if any(not 13 <= receiver <= 16 for _, receiver, _ in moves):
        raise ValueError("Invalid capacity transfer receiver.")
    return reassign_completed_selectors([*original, [], [], [], []], moves, seconds, peaks)


def _final_assignments(
    groups: dict[str, list[str]],
    seconds: dict[str, float],
    peaks: dict[str, float],
    shard_count: int,
    hints: dict[str, float],
) -> tuple[list[list[str]], bool]:
    """Place constrained bundles once, then LPT-fill without breaking constraints."""
    cohort = covered_native_checkpoint_cohort()
    smokes = sorted(ISOLATED_TIMED_SMOKE_CASES.intersection(groups), key=lambda n: (-seconds[n], n))
    families = sum(not family.isdisjoint(groups) for family in _MEGA_FAMILIES)
    if shard_count < 1 + len(smokes) + families:
        raise ValueError(
            "Not enough behavioral shards for the mirror, isolated smokes and heavy families."
        )
    assignments = [sorted(cohort), *([name] for name in smokes)]
    assignments.extend([] for _ in range(shard_count - len(assignments)))
    pinned = cohort | set(smokes)
    bundles: list[tuple[str, ...]] = [(name,) for name in sorted(groups.keys() - pinned)]
    for reuse in FIXTURE_REUSE_GROUPS:
        present = reuse.intersection(groups)
        if present:
            bundles = [bundle for bundle in bundles if present.isdisjoint(bundle)]
            bundles.append(tuple(sorted(present)))
    serial = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    pairs = (*EXPENSIVE_SELECTOR_PAIRS, *CONTENDING_SMOKE_SELECTORS)

    def allowed(bundle: tuple[str, ...], index: int) -> bool:
        names = set(assignments[index]).union(bundle)
        # Leave room for the mirror's covered startup and contended consumers;
        # this planning cushion does not change either execution deadline.
        if index == 0 and (
            not _HEAVY_CASES.isdisjoint(names)
            or _estimated_parallel_wall(
                [*assignments[index], *bundle],
                seconds,
                peaks,
                serial_cases=serial,
                contention=_SMOKE_REMAINDER_CONTENTION,
            )
            > 1300.0
        ):
            return False
        return (
            (serial.isdisjoint(names) or _HEAVY_CASES.isdisjoint(names))
            and len(_MID_CASES.intersection(names)) <= 2
            and sum(name.startswith(CANONICAL_REFERENCE_CASE_PREFIX) for name in names) <= 1
            and not any(left in names and right in names for left, right in pairs)
        )

    def score(bundle: tuple[str, ...], index: int) -> tuple[float, float, int]:
        names = [*assignments[index], *bundle]
        contention = _SMOKE_REMAINDER_CONTENTION if not serial.isdisjoint(names) else 1.0
        return (
            _estimated_parallel_wall(
                names, seconds, peaks, serial_cases=serial, contention=contention
            ),
            math.fsum(seconds[name] for name in names),
            index,
        )

    # Run 49432111136 stacked this independent replay behind Rapid on one
    # worker. Prefer the mirror's parallel remainder only when it still fits.
    replay = (EC_MUSTER_REPLAY,)
    if replay in bundles and allowed(replay, 0):
        bundles.remove(replay)
        assignments[0].extend(replay)

    constrained_names = _HEAVY_CASES | frozenset(name for pair in pairs for name in pair)
    constrained = [bundle for bundle in bundles if not constrained_names.isdisjoint(bundle)]
    ordinary = [bundle for bundle in bundles if constrained_names.isdisjoint(bundle)]

    def order(bundle: tuple[str, ...]) -> tuple[float, tuple[str, ...]]:
        return (-math.fsum(seconds[name] for name in bundle), bundle)

    # Search only the small constrained set. Backtrack on infeasibility instead
    # of silently accepting a collision; ties and traversal are deterministic.
    constrained.sort(key=order)

    def place(position: int) -> bool:
        if position == len(constrained):
            return True
        bundle = constrained[position]
        eligible = sorted(
            (index for index in range(shard_count) if allowed(bundle, index)),
            key=lambda index: score(bundle, index),
        )
        seen: set[tuple[str, ...]] = set()
        for index in eligible:
            signature = tuple(assignments[index])
            if signature in seen:
                continue
            seen.add(signature)
            assignments[index].extend(bundle)
            if place(position + 1):
                return True
            del assignments[index][-len(bundle) :]
        return False

    if not place(0):
        raise ValueError("No feasible behavioral plan for the constrained selectors.")
    for bundle in sorted(ordinary, key=order):
        eligible = [index for index in range(shard_count) if allowed(bundle, index)]
        if not eligible:
            raise ValueError("No feasible behavioral shard for " + repr(bundle))
        assignments[min(eligible, key=lambda index: score(bundle, index))].extend(bundle)
    # Both attempts of 49461526028 ran late with Rapid beside Plague.
    # Move only this independent replay after packing, leaving all other
    # selectors in place. Require the observed donor and receiver layout.
    donor, receiver = 11, 9  # zero-based shards 12 and 10
    rapid = (EC_RAPID_REPLAY,)
    if (
        shard_count == 12
        and EC_RAPID_REPLAY in assignments[donor]
        and _MONO_GOD_PLAGUE_CASE in assignments[donor]
        and FIXTURE_REUSE_GROUPS[0].issubset(assignments[receiver])
        and not any(name.startswith(f"{EC_MUSTER_MODULE}::") for name in assignments[receiver])
        and allowed(rapid, receiver)
        and score(rapid, receiver)[0] < APPROVAL_SECONDS
    ):
        assignments[donor].remove(EC_RAPID_REPLAY)
        assignments[receiver].extend(rapid)
    transfers = _shard_11_transfers(assignments, groups)
    if transfers and all(
        allowed(batch, target) and score(batch, target)[0] < APPROVAL_SECONDS
        for target, batch in transfers
    ):
        for target, batch in transfers:
            for name in batch:
                assignments[10].remove(name)
            assignments[target].extend(batch)
    # Keep the three Court cases together. Moving them alone leaves the
    # two-round replay behind a long prefix in its initial worksteal chunk.
    court = (EC_COURT_MODULE,)
    moved = (
        court_collision(assignments, groups, hints)
        and any(name < EC_COURT_MODULE for name in assignments[11])
        and allowed(court, 11)
        and score(court, 11)[0] < APPROVAL_SECONDS
    )
    if moved:
        assignments[6].remove(EC_COURT_MODULE)
        assignments[11].extend(court)
    apply_peerless_transfer(assignments, groups, hints, allowed, score)
    layout = _layout_digest(([sorted(batch) for batch in assignments], groups, hints))
    if (
        shard_count == 12
        and layout == "b06d5a20411a2ac26944e82ede4a53c55a28103f79a2391a797c76704d4945f1"
    ):
        # Keep incomplete and unseen cases in place. Transfer only whole selectors.
        transfer_completed_selectors(
            assignments,
            {
                3: ("tests/factions/world_eaters/unit/test_blood_offering.py",),
                4: (
                    "tests/rules/rules04/unit/test_s25_permission_relevance.py::test_normal_native_relevant_operations_and_owned_selected_sources[duplicate-rapid-fire-player-b]",
                ),
                5: ("tests/factions/chaos_daemons/integration/test_december_deployment.py",),
                6: ("tests/infrastructure/missions/unit/test_step6g_secondary_certification.py",),
                8: (
                    "tests/rules/rules04/unit/test_s25_permission_relevance.py::test_normal_native_relevant_operations_and_owned_selected_sources[unused-characteristics-player-a]",
                ),
                10: (
                    "tests/rules/rules04/unit/test_s25_permission_relevance.py::test_normal_native_relevant_operations_and_owned_selected_sources[unused-wound-one-player-a]",
                ),
                11: (
                    "tests/factions/world_eaters/unit/test_queue6_detachments.py::test_daemonic_strength_uses_the_allocated_models_keywords",
                    "tests/factions/chaos_daemons/integration/test_penumbral_puppetry_v1008.py",
                ),
                12: (
                    "tests/rules/section07/test_mission_boundary.py::test_fixed_secondary_keeps_native_menu_ownership[vital-link]",
                ),
            },
            allowed,
            score,
        )
    # Bind both cache paths to exact inventory, grouping, weights and placement.
    # Any change to those inputs retires the corresponding transfers.
    elif shard_count == 12 and layout in {
        # 8,489 cases, completed selectors from run 51250410683.
        "d9f374dfd002f3537118ff18b47ed20ab6c60211322fa8791c6288ceb76e0c53",
        "0e0314a64a141a6465190bd1f9176bb0033bf990bd893b7243533230a9c67a1e",
        # 8,490 cases. Only move selectors completed in PR run 51307489893.
        "118549d3f417c447d4b35cbc7086b3c06bf705e17cf0172467db549b1705933d",
        "a2181a222d182927e934eae1a03108a7c3fb3c0ea963ee24c7b03f1b92717f32",
        # 8,491 cases. Only selectors completed in both Warlock runs.
        "7219d61193353ff652c80a99391afeeb65ca64fa3747f41ee340332c3846449b",
        "b991e835551018ba0fdbb73a69ae2c79f5ba0946ac767e0a8267eda2e41b5fc4",
        # 8,517 cases. Only selectors completed in all five prior timing samples.
        "7c2884fc16988b98603489337e2bb6b7a7d6f76cc7bf22b479347e9cc5e4c89c",
        "40c5ad6ddecbfec362c51eab686f6cd462b8029aed665ed7054fdb0e5d319b65",
        # 8,776 cases. Only completed selectors from run 51524389209.
        "a65d4dd4155a82d4058b720ada365b35df86dd0b121615d7a0dc16594926434d",
        "30c7726a860724f13d3e7b69d684c7ebdcea6deecd5776c2beaa35877ac7d486",
        # 8,777 cases. Only selectors completed in run 51551410278.
        "cf7ecbd1e7efff71d65fa4bea96756854032bd99982e4fd8c8c0cce26dde2c82",
        "26a26e2fc7920345ab1ca933e8206e0ec7d30c3ff601aef66c6a84f99ecb0557",
        # 8,929 cases. Completed selectors from PR 51718312816 and main 51789585341.
        "48b18562464c2f86ee413de5e8b227963507bfe465f46a68d8d916686121c813",
        "2e8cfdfd79172f9cb3a3a5cf9d3acf7ed1d185f29f37a2b25308baf48300a886",
        # 8,953 cases. Completed selectors from runs 51803832053 and 51811389941.
        "dc44268040a30b94c456bc6ea451ebdbf43bf00173ac163ee5a5be41c300af14",
        "34fd38934ae51554cf2ad743ecc147087e136bb9a3cec2273b849692aef00ada",
        # 8,996 cases. Completed selectors only. Exclude unmeasured sticky cases.
        "4e57a400c4237e165f98f0d26f73cb5d9b9f56f2a658b0ce16b6784891f37334",
        "6de21b22eb6e989119854b4f18baea68c82dc5fa376d21a14c445e62b0734ebb",
        # 9,075 cases. Retain 51876762064 moves and add selectors completed in
        # both main run 51972634153 and PR run 52076867411.
        "44001bc60478bc1cdabe17e6e02d02156f1f47feb7764f32b882832989dc9603",
        "03e2038cf6249260681ffc985788278c5e33252a7da4ec484dbfb2312d573412",
        # 9,238 cases. Warm and fallback layouts, completed selectors from four runs.
        "eb4f07e658a3601939ecef26f6e694269ed7f7787b2a9131149795aa74157a6e",
        "4cd71739d14caed058e0f576b10875d93c76c1f5419d0266e863b4eb247110ff",
        # 9,649 cases, cached weights. Whole modules completed in runs
        # 52338075382, 52359321031 and 52383241641, plus run 52409752950.
        # Keep all incomplete cases on their original shard.
        "1575abcc0baa7cbe8aa5fe6a0d1fea5753f43fd1df2f2b5835ca1d6909fc593d",
    }:
        raw = (ROOT / "ci/behavioral-selector-transfers-v1.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != (
            "6eb98224dd09f6618c41759f8bc394b1394ce6150bd1c032c7c44bad378c36e3"
        ):
            raise ValueError("Behavioral selector transfer data changed.")
        moves = cast(list[tuple[int, int, str]], json.loads(raw)[layout])
        assignments = reassign_completed_selectors(assignments, moves, seconds, peaks)
    return assignments, moved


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
    peaks = {
        selector: max(weights[node] for node in members) for selector, members in groups.items()
    }
    # Pin membership only for the measured collection. A changed node inventory
    # uses live packing. Timing hints still drive dispatch within each job.
    if (
        shard_count == 16
        and _layout_digest(sorted(nodes))
        == "afbff8903f7d8d58c53f61a9877b6a35e01d7d8f03dc76df8c2a89c17a553cca"
    ):
        assignments = _capacity_assignments(groups, seconds, peaks)
        moved = False
    else:
        assignments, moved = _final_assignments(groups, seconds, peaks, shard_count, hints)
    _validate_assignments(assignments, set(groups))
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
        if moved and EC_COURT_MODULE in selectors:
            # The runner passes this explicit priority through pytest's path arguments.
            selectors.remove(EC_COURT_MODULE)
            selectors.insert(0, EC_COURT_MODULE)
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


def refresh_hints(junit: Path, plan: Path, output: Path, source: str, *, shard_count: int) -> None:
    if shard_count < 1:
        raise ValueError("Weekly refresh requires a positive shard count.")
    members = [plan / f"shard-{index}.json" for index in range(1, shard_count + 1)]
    if set(members) != set(plan.glob("shard-*.json")):
        raise ValueError("Weekly refresh requires the complete collection plan.")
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
