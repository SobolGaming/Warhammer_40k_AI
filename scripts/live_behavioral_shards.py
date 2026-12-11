"""Build the behavioral CI plan from the current pytest collection."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import cast

import pytest

from scripts.build_test_shards import (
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
ISOLATED_TIMED_SMOKE_CASES = frozenset(
    {
        *QUEUE6_FULL_ROSTER_SMOKE_CASES,
        BERZERKERS_MEATGRINDER_SMOKE_CASE,
        "tests/factions/world_eaters/integration/test_brazen_butchers_two_rounds.py"
        "::test_daemon_engine_terminator_strike_force_plays_two_rounds",
        COURT_SPECTACLE_SMOKE_CASE,
        PRESERVE_SCENARIO_REPLAY_CASE,
        "tests/factions/emperors_children/integration/test_mercurial_coterie_two_rounds.py"
        "::test_mercurial_and_coterie_play_two_rounds_on_official_layout",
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
    (ANVANTH_SMOKE_MODULE, PRESERVE_SCENARIO_MODULE),
    (ANVANTH_SMOKE_MODULE, PRESERVE_SCENARIO_REPLAY_CASE),
)
# Covered runs exceeded shard budgets when these workloads shared a runner.
EXPENSIVE_SELECTOR_PAIRS = (
    (COURT_SPECTACLE_SMOKE_CASE, "tests/infrastructure/adapters/test_training_admission.py"),
    (
        CANONICAL_DEPLOYMENT_COVERAGE_MODULE,
        "tests/infrastructure/adapters/test_normal_move_scenario.py",
    ),
)
# Keep the existing long-running modules divisible between jobs.
SPLIT_MODULES = frozenset(
    {
        "tests/factions/world_eaters/integration/test_queue6_two_rounds.py",
        # Whole-module packing exceeds the 1,620s covered approval budget (~2.5ks observed).
        "tests/factions/world_eaters/unit/test_queue6_detachments.py",
        "tests/infrastructure/adapters/test_canonical_coverage_preflight.py",
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification.py",
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification_layout_b.py",
        "tests/rules/rules04/unit/test_s25_permission_relevance.py",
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

        def workload(selectors: list[str]) -> tuple[float, float]:
            return (
                max(selector_peaks[name] for name in selectors),
                math.fsum(selector_seconds[name] for name in selectors),
            )

        source.remove(neighbor)
        min(destinations, key=workload).append(neighbor)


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
