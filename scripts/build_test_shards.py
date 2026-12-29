from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import re
import stat
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import product
from pathlib import Path, PurePosixPath
from statistics import median
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING:
    from scripts.scoped_shard_evidence import ScopedEvidence
    from scripts.shard_execution_model import Cohort

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
TESTS_ROOT = REPOSITORY_ROOT / "tests"
EXCLUDED_TEST_DIRECTORIES = {"benchmarks", "code_quality"}
SHARD_STRATEGY = "largest-processing-time-by-derived-selector-weight"
FOCUSED_OBSERVATION = "focused_observation"
BEHAVIORAL_CI_WORKERS = 4
SERIAL_BEHAVIORAL_CASE = (
    "tests/factions/chaos_daemons/integration/test_cavalcade_v995_roster.py::"
    "test_exact_mirror_deploys_all_78_models_and_replays_to_battle"
)


class ProfileEvidence(TypedDict):
    source: str
    junit_sha256: list[str]
    test_cases: int
    test_files: int


@dataclass(frozen=True, slots=True)
class Shard:
    shard_id: int
    duration_seconds: float
    test_files: tuple[str, ...]


def main() -> int:
    if __package__ in (None, ""):
        sys.path.insert(0, str(REPOSITORY_ROOT))
    parser = argparse.ArgumentParser(
        description="Build or verify duration-balanced behavioral pytest shard manifests."
    )
    parser.add_argument("--check", action="store_true", help="Check current pytest shard coverage.")
    parser.add_argument("--write-live-plan", type=Path, help="Write the current shard selectors.")
    parser.add_argument("--hint-path", type=Path, help="Use an explicitly supplied timing hint.")
    parser.add_argument(
        "--refresh-hints", type=Path, help="Write timing hints from complete JUnit."
    )
    parser.add_argument("--verify-hints-inventory", type=Path, help="Use a collected live plan.")
    parser.add_argument(
        "--junit",
        type=Path,
        action="append",
        help="Complete run: XML file or directory of shard XMLs; repeat for medians.",
    )
    parser.add_argument(
        "--profile-source",
        action="append",
        help="Run URL, commit and runner description, one per --junit.",
    )
    parser.add_argument(
        "--focused-observation",
        type=Path,
        help="Admit one measured node into the retained LPT profile.",
    )
    parser.add_argument("--shard-count", type=int, default=12)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPOSITORY_ROOT / "ci" / "test_shards",
    )
    args = parser.parse_args()
    if args.shard_count < 1:
        parser.error("--shard-count must be positive")
    output_dir = args.output_dir.resolve()
    if args.focused_observation is not None:
        if args.check or args.junit is not None or args.profile_source is not None:
            parser.error("--focused-observation is a separate scheduling preparation mode")
        _prepare_focused_profile(output_dir, args.focused_observation, args.shard_count)
        return 0
    if args.check or args.write_live_plan is not None:
        from scripts.live_behavioral_shards import build_plan

        build_plan(
            args.hint_path or output_dir / "durations.json",
            args.shard_count,
            args.write_live_plan,
        )
        return 0
    if args.refresh_hints is not None:
        from scripts.live_behavioral_shards import refresh_hints

        if args.junit is None or len(args.junit) != 1 or args.verify_hints_inventory is None:
            parser.error("--refresh-hints requires one --junit and --verify-hints-inventory")
        if args.profile_source is None or len(args.profile_source) != 1:
            parser.error("--refresh-hints requires one --profile-source")
        refresh_hints(
            args.junit[0],
            args.verify_hints_inventory,
            args.refresh_hints,
            args.profile_source[0],
            shard_count=args.shard_count,
        )
        return 0
    if args.junit is None:
        parser.error("--junit is required unless --check is used")
    if args.profile_source is None or len(args.profile_source) != len(args.junit):
        parser.error("one --profile-source is required per --junit")
    durations, profiles = _profile_medians(tuple(args.junit), tuple(args.profile_source))
    case_seconds = _case_profile_medians(tuple(args.junit))
    durations = _rounded_durations(_partitioned_durations(durations, case_seconds=case_seconds))
    from scripts import current_shard_compatibility as compatibility

    if compatibility.enabled(output_dir):
        payload, result = compatibility.derive_summary(
            REPOSITORY_ROOT, output_dir, durations, case_seconds, profiles, args.shard_count
        )
        groups = result.groups
        for index, group in enumerate(groups, 1):
            (output_dir / f"shard-{index}.txt").write_text("\n".join(group) + "\n")
        (output_dir / "durations.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n"
        )
        _check_manifests(output_dir=output_dir, shard_count=args.shard_count)
        return 0
    planning, calibrated, _ = _planning_inputs(output_dir, durations, case_seconds)
    shards = _balanced_shards(
        durations=planning,
        shard_count=args.shard_count,
        case_seconds=calibrated,
        cohorts=_allocation_cohorts(output_dir, calibrated),
        scope=_scoped_evidence(output_dir, calibrated),
    )
    _write_manifests(
        output_dir=output_dir,
        shards=shards,
        durations=durations,
        profiles=profiles,
        case_seconds=case_seconds,
    )
    return 0


CUTOVER_PATH = "data/source_audits/ci64_provenance_v1/test-cutover.json"
CUTOVER_BASE = "5734eace50abe8fe99bbe46282652e4ab3c021b4"
CUTOVER_TREE = "29eb413bb3c6c698c7f12a74e96b373e1084fd46"
CUTOVER_LEDGER_SHA256 = "207e59b1e4f56c209ca35f1839823a3dfa94e0ad71e231334549b3ce74945217"
RETIRED_TEST_COUNT = 92
RETIRED_TEST_PATHS_SHA256 = "a60c2ab82c17e8703ae1faec743b8b1ff463094252e4249876cb7cca14800bf0"
RETIRED_TEST_ROWS_SHA256 = "30ce81d57e4fe404dfac0de28662f1ae428d716a29ef095d711f520a4315ad46"
ACTIVE_TEST_ROOTS = ("tests/rules", "tests/factions", "tests/infrastructure", "tests/performance")
RETAINED_ACTIVE_FILES = (
    "tests/unit/test_dice.py",
    "tests/unit/test_phase10i_terrain_movement.py",
)


@dataclass(frozen=True, slots=True)
class BehavioralSelection:
    active_files: tuple[str, ...]
    inactive_files: tuple[str, ...]
    quality_files: tuple[str, ...]
    benchmark_files: tuple[str, ...]
    manifest_sha256: str

    def check_explicit(self, root: Path, arguments: tuple[str, ...]) -> None:
        """Reject explicit quarantined files; pytest otherwise bypasses ignore lists."""
        for argument in arguments:
            name = argument.split("::", 1)[0]
            path = Path(name)
            if ".." in path.parts:
                raise SystemExit("Test selector must not contain parent aliases: " + name)
            candidate = path if path.is_absolute() else root / path
            _selection_no_links(root, candidate)
            if candidate.is_dir():
                if candidate != root and not candidate.is_relative_to(root / "tests"):
                    raise SystemExit("Test selector escaped tests: " + name)
                continue
            relative = candidate.relative_to(root).as_posix()
            if relative in self.inactive_files:
                raise SystemExit("Explicit inactive legacy test is quarantined: " + relative)
            if relative not in (*self.active_files, *self.quality_files, *self.benchmark_files):
                raise SystemExit("Explicit test is outside the declared cutover: " + relative)


def _selection_no_links(root: Path, path: Path) -> None:
    from scripts.behavioral_selection_members import _selection_no_links as validate

    validate(root, path)


def _selection_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    from scripts.behavioral_selection_members import _selection_object as parse

    return parse(pairs)


def _selection_members(
    value: object, root: Path, *, current: dict[str, dict[str, object]] | None = None
) -> dict[str, dict[str, object]]:
    from scripts.behavioral_selection_members import _selection_members as members

    return members(value, root, current=current)


def _selection_retirements(root: Path, value: object, native: object) -> frozenset[str]:
    """Fresh exact tombstones and owned native text archives; no virtual live bytes."""
    if not isinstance(value, list) or not isinstance(native, dict):
        raise SystemExit("Retirement data must be an exact list over the native ledger.")
    paths: list[str] = []
    rows: dict[str, object] = {}
    for row in value:
        if (
            not isinstance(row, dict)
            or row.keys() != {"path", "archive", "native"}
            or not isinstance(row["path"], str)
            or not isinstance(row["archive"], str)
        ):
            raise SystemExit("Malformed finite retirement row.")
        name = row["path"]
        if name in rows or name not in native or row["native"] != native[name]:
            raise SystemExit("Retirement native membership or identity changed.")
        archive = "data/source_audits/ci64_provenance_v1/retired-tests/" + name + ".txt"
        if row["archive"] != archive:
            raise SystemExit("Retirement archive path is not the exact owned location.")
        paths.append(name)
        rows[name] = row["native"]
    if (
        paths != sorted(paths)
        or len(paths) != RETIRED_TEST_COUNT
        or hashlib.sha256(json.dumps(paths, separators=(",", ":")).encode()).hexdigest()
        != RETIRED_TEST_PATHS_SHA256
        or hashlib.sha256(
            json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        != RETIRED_TEST_ROWS_SHA256
    ):
        raise SystemExit("Approved finite retirement set changed.")
    for row in value:
        name = row["path"]
        path = root / name
        _selection_no_links(root, path)
        if path.exists() or path.is_symlink():
            raise SystemExit("Retired test path reappeared: " + name)
        archive = root / row["archive"]
        _selection_no_links(root, archive)
        try:
            resolved_before = archive.resolve(strict=True)
            before = archive.lstat()
        except FileNotFoundError as error:
            raise SystemExit("Retirement archive is missing before acquisition.") from error
        if resolved_before != archive:
            raise SystemExit("Retirement archive has a physical path alias.")
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or (os.name != "nt" and before.st_mode & 0o111)
        ):
            raise SystemExit("Retirement archive must be an owned regular non-executable file.")
        fields = (
            "st_dev",
            "st_ino",
            "st_mode",
            "st_nlink",
            "st_size",
            "st_mtime_ns",
            "st_ctime_ns",
        )
        before_identity = tuple(getattr(before, name) for name in fields)
        try:
            stream = archive.open("rb")
        except FileNotFoundError as error:
            raise SystemExit("Retirement archive disappeared before open.") from error
        with stream:
            opened = os.fstat(stream.fileno())
            opened_identity = tuple(getattr(opened, name) for name in fields)
            # Windows lstat/fstat ctime meanings can differ: compare it only within
            # the same API. All remaining ownership/identity fields must agree.
            if opened_identity[:-1] != before_identity[:-1]:
                raise SystemExit("Retirement archive handle identity differs from its path.")
            raw = stream.read()
            finished = os.fstat(stream.fileno())
            if tuple(getattr(finished, name) for name in fields) != opened_identity:
                raise SystemExit("Retirement archive changed while its handle was open.")
        _selection_no_links(root, archive)
        try:
            resolved_after = archive.resolve(strict=True)
            after = archive.lstat()
        except FileNotFoundError as error:
            raise SystemExit("Retirement archive disappeared during acquisition.") from error
        if resolved_after != archive:
            raise SystemExit("Retirement archive physical path changed during acquisition.")
        if tuple(getattr(after, name) for name in fields) != before_identity:
            raise SystemExit("Retirement archive path identity changed during acquisition.")
        expected = row["native"]
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False)
        if (
            len(raw) != expected["bytes"]
            or hashlib.sha256(raw).hexdigest() != expected["sha256"]
            or blob.hexdigest() != expected["blob_sha1"]
        ):
            raise SystemExit("Retirement archive differs from authentic native bytes: " + name)
    return frozenset(paths)


def deferred_comparison_cases(value: object) -> tuple[str, ...]:
    """The owner's finite PR591 comparison exception, not behavioral deselection."""
    if not isinstance(value, dict):
        raise SystemExit("Invalid comparison deferral record.")
    nodes = value["deferred_quality_cases"]
    if (
        value["comparison_disposition"] != "deferred"
        or not isinstance(nodes, list)
        or len(nodes) != 260
        or not all(isinstance(node, str) for node in nodes)
        or nodes != sorted(set(nodes))
        or hashlib.sha256(
            json.dumps(nodes, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
        != "e419ac241cf7908e138b1bd78289a523416bddd51cb65a5356c60e6763d167c7"
    ):
        raise SystemExit("Comparison deferral differs from the approved 260 quality cases.")
    ledger = {
        name: value[name]
        for name in (
            "source_base",
            "active_roots",
            "native_active_files",
            "retained_active_files",
            "inactive_legacy_files",
            "benchmark_files",
        )
    }
    if (
        hashlib.sha256(
            json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        != CUTOVER_LEDGER_SHA256
    ):
        raise SystemExit("Comparison deferral changed the native behavioral ledger.")
    coverage = value["coverage"]
    if (
        coverage["metric"] != "coverage.py total with branch=true"
        or coverage["source"] != ["warhammer40k_core"]
        or type(coverage["current_floor"]) is not int
        or coverage["current_floor"] != 64
    ):
        raise SystemExit("Comparison deferral changed full-package branch coverage.")
    return tuple(nodes)


def validate_acts_inactive_source(root: Path) -> None:
    """Authenticate the single reviewed inactive API successor independently of its ledger."""
    exact = {
        "tests/unit/test_phase17g_adepta_sororitas_army_rule.py": (
            "cb7c48432f4c26fc42af074122e3cf2a377f9892aa9bb8eac9a2188ffd985362"
        ),
        "docs/performance/policy-v3/acts-provenance-20261031/inactive-acts-predecessor.py.txt": (
            "c4fe28349415081f36acaf612cd6715d8a383c6892e70830ad1bcc1d6a4e968e"
        ),
        "docs/performance/policy-v3/acts-provenance-20261031/inactive-acts-api-recipe.json": (
            "7206bee260fe831e3c9626042dd4e7954dea5e074590a32f9cb40cd6161e82fa"
        ),
    }
    for relative, expected in exact.items():
        target = root / relative
        _selection_no_links(root, target)
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise SystemExit("Acts inactive API successor/preimage changed.")


def validate_private_rng_inactive_source(root: Path, before: dict[str, object]) -> None:
    """Permit six fixture seed/draw pairs; preserve every native source byte."""
    path = root / "tests/unit/test_phase11e_mission_scoring_cleanup.py"
    _selection_no_links(root, path)
    raw, count = re.subn(
        rb'(?m)^([ ]+)private_rng_seed="f0" \* 32,\r?\n\1draw_id="fixture-draw",\r?\n',
        b"",
        path.read_bytes(),
    )
    if (
        count != 6
        or len(raw) != before["bytes"]
        or hashlib.sha256(raw).hexdigest() != before["sha256"]
    ):
        raise SystemExit("Private RNG inactive API maintenance changed native test semantics.")


def behavioral_selection(root: Path) -> BehavioralSelection:
    """Discover current tests within the approved roots and preserve legacy quarantine."""
    root = root.resolve(strict=True)
    path = root / CUTOVER_PATH
    _selection_no_links(root, path)
    value = json.loads(path.read_bytes(), object_pairs_hook=_selection_object)
    deferred_comparison_cases(value)
    active = set(RETAINED_ACTIVE_FILES)
    inactive = set(value["inactive_legacy_files"])
    retired = _selection_retirements(root, value["retirements"], value["inactive_legacy_files"])
    benchmark = set(value["benchmark_files"])
    quality: set[str] = set()
    found = _discover_test_files(root)
    for name in found:
        if name.startswith(tuple(prefix + "/" for prefix in ACTIVE_TEST_ROOTS)):
            active.add(name)
        if name.startswith("tests/code_quality/"):
            quality.add(name)
    declared = active | (inactive - retired) | benchmark | quality
    if found != declared or found & retired or active & (inactive | benchmark):
        raise SystemExit("Cutover test membership changed: " + repr(sorted(found ^ declared)))
    identity = json.dumps(
        [sorted(active), sorted(inactive), sorted(quality), sorted(benchmark)],
        separators=(",", ":"),
    )
    return BehavioralSelection(
        tuple(sorted(active)),
        tuple(sorted(inactive)),
        tuple(sorted(quality)),
        tuple(sorted(benchmark)),
        hashlib.sha256(identity.encode()).hexdigest(),
    )


def _discover_test_files(root: Path) -> set[str]:
    tests_root = root / "tests"
    _selection_no_links(root, tests_root)
    for name in ACTIVE_TEST_ROOTS:
        if not (root / name).is_dir():
            raise SystemExit("Missing active test root: " + name)
    found: set[str] = set()
    for directory, directories, filenames in os.walk(tests_root, followlinks=False):
        base = Path(directory)
        for entry in directories:
            _selection_no_links(root, base / entry)
        for filename in filenames:
            if filename.endswith("_test.py") and not filename.startswith("test_"):
                raise SystemExit("Undeclared alternate pytest naming: " + str(base / filename))
            if filename.startswith("test_") and filename.endswith(".py"):
                member = base / filename
                _selection_no_links(root, member)
                found.add(member.relative_to(root).as_posix())
    if len({name.casefold() for name in found}) != len(found):
        raise SystemExit("Case aliases in physical test membership.")
    return found


def historical_behavioral_selection(root: Path) -> BehavioralSelection:
    """Replay the retained finite cutover ledger for historical controls."""
    root = root.resolve(strict=True)
    path = root / CUTOVER_PATH
    _selection_no_links(root, path)
    raw = path.read_bytes()
    value = json.loads(raw, object_pairs_hook=_selection_object)
    fields = {
        "schema",
        "source_base",
        "active_roots",
        "active_files",
        "retained_active_files",
        "inactive_legacy_files",
        "inactive_updates",
        "native_active_files",
        "benchmark_files",
        "retirements",
        "coverage",
        "comparison_disposition",
        "deferred_quality_cases",
    }
    if (
        not isinstance(value, dict)
        or value.keys() != fields
        or value["schema"] != "finite-test-cutover-v1"
    ):
        raise SystemExit("Invalid finite test cutover schema.")
    deferred_comparison_cases(value)
    if value["source_base"] != {"commit": CUTOVER_BASE, "tree": CUTOVER_TREE}:
        raise SystemExit("Test cutover source authority changed.")
    if value["active_roots"] != list(ACTIVE_TEST_ROOTS):
        raise SystemExit("Test cutover roots or approved retirement set changed.")
    expected_coverage = {
        "metric": "coverage.py total with branch=true",
        "source": ["warhammer40k_core"],
        "current_floor": 64,
        "restoration_floor": 85,
        "restoration_condition": (
            "post-merge rebuild until complete selected behavioral coverage meets85; then restore85"
        ),
    }
    if (
        value["coverage"] != expected_coverage
        or type(value["coverage"]["current_floor"]) is not int
        or type(value["coverage"]["restoration_floor"]) is not int
    ):
        raise SystemExit("Test cutover coverage authority changed.")
    ledger_fields = (
        "source_base",
        "active_roots",
        "native_active_files",
        "retained_active_files",
        "inactive_legacy_files",
        "benchmark_files",
    )
    ledger = {name: value[name] for name in ledger_fields}
    if (
        hashlib.sha256(
            json.dumps(ledger, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        != CUTOVER_LEDGER_SHA256
    ):
        raise SystemExit("Native behavioral classification ledger changed.")
    if not isinstance(value["native_active_files"], dict):
        raise SystemExit("Native active file ledger must be an object.")
    updates = value["inactive_updates"]
    allowed_updates = {
        "tests/unit/test_phase11e_mission_scoring_cleanup.py": (
            "explicit-private-tactical-draw-seed-v1"
        ),
        "tests/unit/test_phase17g_adepta_sororitas_army_rule.py": "acts-turn-api-maintenance-v1",
        "tests/unit/test_phase15c_fight_order.py": "add-pending-decision-requests-v1",
        "tests/unit/test_phase13b_shooting_declarations.py": "add-pending-decision-requests-v1",
        "tests/integration/test_embarked_ability_authority.py": "type-only-battle-phase-cast-v1",
        "tests/unit/test_phase18e_server_api.py": "type-only-server-session-test-access-v1",
    }
    if not isinstance(updates, dict) or set(updates) - allowed_updates.keys():
        raise SystemExit("Inactive update membership changed.")
    current: dict[str, dict[str, object]] = {}
    for name, update in updates.items():
        if (
            not isinstance(update, dict)
            or update.keys() != {"before", "after", "recipe"}
            or update["recipe"] != allowed_updates[name]
            or not isinstance(value["inactive_legacy_files"], dict)
            or update["before"] != value["inactive_legacy_files"].get(name)
        ):
            raise SystemExit("Inactive update native preimage/recipe changed.")
        current.update(_selection_members({name: update["after"]}, root))
        if update["recipe"] == "explicit-private-tactical-draw-seed-v1":
            validate_private_rng_inactive_source(root, update["before"])
    if "tests/unit/test_phase17g_adepta_sororitas_army_rule.py" in current:
        validate_acts_inactive_source(root)
    retired = _selection_retirements(root, value["retirements"], value["inactive_legacy_files"])
    if current.keys() & retired:
        raise SystemExit("A retired test cannot also carry a live inactive update.")
    present_inactive = {
        name: row for name, row in value["inactive_legacy_files"].items() if name not in retired
    }
    from scripts.dark_pact_test_admission import dark_pact_inactive_successors

    for name, after in dark_pact_inactive_successors(root, present_inactive).items():
        if name in current:
            raise SystemExit("Dark Pact fixture updates overlap a predecessor selection.")
        current[name] = after
    from scripts.fortification_engagement_test_admission import (
        gnarlmaw_inactive_test_successor,
        move_crossing_inactive_test_successor,
    )

    for name, after in gnarlmaw_inactive_test_successor(root, present_inactive).items():
        if name in current:
            raise SystemExit("Gnarlmaw fixture update overlaps a predecessor selection.")
        current[name] = after
    for name, after in move_crossing_inactive_test_successor(root, present_inactive).items():
        if name in current:
            raise SystemExit("Move-crossing fixture update overlaps a predecessor selection.")
        current[name] = after
    inactive = _selection_members(present_inactive, root, current=current)
    inactive.update({name: value["inactive_legacy_files"][name] for name in retired})
    benchmarks = _selection_members(value["benchmark_files"], root)
    # Preserve retained source diagnostics before the successor's complete cutover pin.
    # Active replacements depend on that successor, so admit them after legacy checks.
    from scripts.canonical_circle_test_admission import circle_test_transition
    from scripts.canonical_polygon_pairs_test_admission import polygon_pairs_test_transition
    from scripts.canonical_polygon_queries_test_admission import polygon_queries_test_transition
    from scripts.canonical_polygon_test_admission import polygon_test_transition
    from scripts.engine_numerical_identity_test_admission import (
        engine_numerical_identity_test_transition,
        exact_movement_test_transition,
    )
    from scripts.exact_contact_test_admission import exact_contact_test_transition
    from scripts.precision_profile_test_admission import profile_test_transition
    from scripts.speedup_test_admission import speedup_test_transition
    from scripts.symbolic_milli_inch_test_admission import symbolic_test_transition

    cutover_digest = hashlib.sha256(raw).hexdigest()
    profile_transition = exact_movement_test_transition(root, cutover_digest)
    if profile_transition is None:
        profile_transition = engine_numerical_identity_test_transition(root, cutover_digest)
    if profile_transition is None:
        profile_transition = speedup_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = exact_contact_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = polygon_pairs_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = polygon_queries_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = circle_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = polygon_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = symbolic_test_transition(root, hashlib.sha256(raw).hexdigest())
    if profile_transition is None:
        profile_transition = profile_test_transition(root, hashlib.sha256(raw).hexdigest())
    updates_for_profile = profile_transition[0] if profile_transition is not None else None
    if (
        updates_for_profile is not None
        and not updates_for_profile.keys() <= value["active_files"].keys()
    ):
        raise SystemExit("Precision-profile replacement is outside the retained active selection.")
    active = _selection_members(value["active_files"], root, current=updates_for_profile)
    if not value["native_active_files"].keys() <= active.keys():
        raise SystemExit("A native active Core/regression file was omitted.")
    retained = _selection_members(value["retained_active_files"], root)
    from scripts.milli_inch_test_admission import precision_test_addition

    addition = (
        (profile_transition[1], profile_transition[2])
        if profile_transition is not None
        else precision_test_addition(root, hashlib.sha256(raw).hexdigest())
    )
    if addition is not None:
        members, addition_raw = addition
        if active.keys() & members.keys():
            raise SystemExit("Precision test addition overlaps the retained selection.")
        active.update(_selection_members(members, root))
        raw += b"\0" + addition_raw
    if tuple(sorted(retained)) != RETAINED_ACTIVE_FILES or any(
        active.get(n) != row for n, row in retained.items()
    ):
        raise SystemExit("Retained active regression files changed.")
    if set(active) & set(inactive) or (set(active) | set(inactive)) & set(benchmarks):
        raise SystemExit("Cutover status memberships overlap.")
    if any(
        not any(name.startswith(prefix + "/") for prefix in ACTIVE_TEST_ROOTS)
        and name not in retained
        for name in active
    ):
        raise SystemExit("Active file is outside approved roots and retained files.")
    if any(
        not name.startswith(("tests/unit/", "tests/integration/", "tests/replay/"))
        for name in inactive
    ):
        raise SystemExit("Inactive file is outside the finite legacy roots.")
    if any(not name.startswith("tests/benchmarks/") for name in benchmarks):
        raise SystemExit("Measurement file is outside benchmark root.")
    found: set[str] = set()
    tests_root = root / "tests"
    _selection_no_links(root, tests_root)
    for directory, directories, filenames in os.walk(tests_root, followlinks=False):
        base = Path(directory)
        for entry in directories:
            _selection_no_links(root, base / entry)
        for filename in filenames:
            if filename.endswith("_test.py") and not filename.startswith("test_"):
                raise SystemExit("Undeclared alternate pytest naming: " + str(base / filename))
            if filename.startswith("test_") and filename.endswith(".py"):
                member = base / filename
                _selection_no_links(root, member)
                found.add(member.relative_to(root).as_posix())
    quality = {name for name in found if name.startswith("tests/code_quality/")}
    declared = set(active) | (set(inactive) - retired) | set(benchmarks) | quality
    if found != declared:
        raise SystemExit("Cutover test membership changed: " + repr(sorted(found ^ declared)))
    if len({name.casefold() for name in found}) != len(found):
        raise SystemExit("Case aliases in physical test membership.")
    for name in ACTIVE_TEST_ROOTS:
        if not (root / name).is_dir():
            raise SystemExit("Missing active test root: " + name)
    for name in retired:
        path = root / name
        _selection_no_links(root, path)
        if path.exists() or path.is_symlink():
            raise SystemExit("Retired test path reappeared before admission closed: " + name)
    return BehavioralSelection(
        tuple(sorted(active)),
        tuple(sorted(inactive)),
        tuple(sorted(quality)),
        tuple(sorted(benchmarks)),
        hashlib.sha256(raw).hexdigest(),
    )


def _behavioral_test_files() -> tuple[str, ...]:
    return behavioral_selection(REPOSITORY_ROOT).active_files


CASE_PARTITION_PATH = "ci/test_shards/case-partitions.json"
CASE_PARTITION_FILE = "tests/rules/rules04/unit/test_s25_permission_relevance.py"
CASE_PARTITION_SHA256 = "07164b58a1f5ec57cef3c3ca8146b8b193f991bf0535716d9023f40f1403589a"
HISTORICAL_CASE_PARTITION_SHA256 = (
    "be09d3680ac4ac47c248a1962b24846a3791824821c14a5a4080f5cab8b73c07"
)


def _literal_partition_nodes(root: Path) -> tuple[str, ...]:
    path = root / CASE_PARTITION_FILE
    _selection_no_links(root, path)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() not in {
        CASE_PARTITION_SHA256,
        HISTORICAL_CASE_PARTITION_SHA256,
    }:
        raise SystemExit("Finite case partition source changed; regeneration/review required.")
    module = ast.parse(raw.decode(), filename=CASE_PARTITION_FILE)
    functions = [
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]
    if (
        len(functions) != 1
        or functions[0].name != "test_normal_native_relevant_operations_and_owned_selected_sources"
    ):
        raise SystemExit("Finite case partition test function changed.")
    function = functions[0]
    if len(function.decorator_list) != 2:
        raise SystemExit("Finite case partition decorators changed.")
    axes: list[tuple[str, ...]] = []
    for decorator, name, count in zip(
        reversed(function.decorator_list), ("mode", "player"), (10, 2), strict=True
    ):
        if (
            not isinstance(decorator, ast.Call)
            or ast.unparse(decorator.func) != "pytest.mark.parametrize"
            or len(decorator.args) != 2
            or decorator.keywords
            or not isinstance(decorator.args[0], ast.Constant)
            or decorator.args[0].value != name
            or not isinstance(decorator.args[1], ast.List)
        ):
            raise SystemExit("Only the reviewed literal parameter axes are admitted.")
        values: list[str] = []
        for value in decorator.args[1].elts:
            if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                raise SystemExit("Partition parameters must be literal strings.")
            values.append(value.value)
        if len(values) != count or len(set(values)) != count:
            raise SystemExit("Partition parameter count or uniqueness changed.")
        axes.append(tuple(values))
    nodes = tuple(
        CASE_PARTITION_FILE + "::" + function.name + "[" + "-".join(row) + "]"
        for row in product(*axes)
    )
    if len(nodes) != 20 or len(set(nodes)) != 20:
        raise SystemExit("Finite partition must contain exactly twenty unique nodes.")
    return nodes


def duration_worksteal_order(
    nodeids: tuple[str, ...],
    *,
    workers: int,
    selector_seconds: dict[str, float],
    priority: str | None = None,
) -> tuple[int, ...]:
    """Balance initial worksteal chunks, then retain module fixtures within each."""
    if type(workers) is not int or workers < 1 or len(nodeids) != len(set(nodeids)):
        raise SystemExit("Duration dispatch requires positive workers and unique nodes.")
    if not isinstance(selector_seconds, dict):
        raise SystemExit("Duration dispatch requires measured scheduling weights.")
    file_counts: dict[str, int] = {}
    for node in nodeids:
        file = node.split("::", 1)[0]
        file_counts[file] = file_counts.get(file, 0) + 1
    costs: list[float] = []
    for node in nodeids:
        file = node.split("::", 1)[0]
        selector = node if node in selector_seconds else file
        if selector not in selector_seconds:
            raise SystemExit(f"Missing scheduling weight for {node}.")
        weight = selector_seconds[selector]
        if type(weight) not in (int, float) or not math.isfinite(weight) or weight < 0:
            raise SystemExit(f"Invalid scheduling weight for {selector}.")
        costs.append(float(weight) / (1 if selector == node else file_counts[file]))
    capacities: list[int] = []
    remaining = len(nodeids)
    for worker in range(workers):
        capacity = remaining // (workers - worker)
        capacities.append(capacity)
        remaining -= capacity
    buckets: list[list[int]] = [[] for _ in range(workers)]
    totals = [0.0] * workers
    for index in sorted(range(len(nodeids)), key=lambda index: (-costs[index], nodeids[index])):
        worker = min(
            (worker for worker in range(workers) if len(buckets[worker]) < capacities[worker]),
            key=lambda worker: (totals[worker], worker),
        )
        buckets[worker].append(index)
        totals[worker] += costs[index]
    for bucket in buckets:
        modules: dict[str, list[int]] = {}
        # Buckets already have descending costs and stable node-identity ties. First
        # occurrence prioritizes each module's longest case and keeps that case
        # first; grouping changes neither worker membership nor capacity.
        for index in bucket:
            modules.setdefault(nodeids[index].split("::", 1)[0], []).append(index)
        bucket[:] = [index for group in modules.values() for index in group]
        if priority is not None:
            for position, index in enumerate(bucket):
                if nodeids[index] == priority:
                    bucket.insert(0, bucket.pop(position))
                    break
    order = tuple(index for bucket in buckets for index in bucket)
    if priority is None and workers == 4 and len(order) == 980:
        # Run 51229827361 dispatched Court after 150 earlier cases in its queue.
        # Bind the grouped order and aligned weights for model and worker alike.
        ordered = tuple(nodeids[i] for i in order)
        payload = json.dumps((ordered, [costs[i] for i in order]), separators=(",", ":"))
        if (
            hashlib.sha256(payload.encode()).hexdigest()
            == "80aed850c3b1b351104dbe65f530abc5b637290f9c75878f14a1a2fa30e79682"
        ):
            return lead_third_queue(order, 640)
    return order


def lead_third_queue(order: tuple[int, ...], position: int) -> tuple[int, ...]:
    """Promote one case within its existing third queue, preserving peer order."""
    start = len(order) // 2
    if len(order) % 4 or not start <= position < start + len(order) // 4:
        raise ValueError("Priority case must belong to the third of four equal queues.")
    return (*order[:start], order[position], *order[start:position], *order[position + 1 :])


def worksteal_relevance_order(nodeids: tuple[str, ...], *, workers: int) -> tuple[int, ...]:
    """Start the finite expensive S25 cases on distinct existing worker chunks.

    Worksteal initially sends floor(remaining / remaining workers) consecutive
    items. Adjacent expensive cases otherwise become an unstealable serial tail.
    Keep both relative orders and leave every other collection untouched.
    """
    original = tuple(range(len(nodeids)))
    heavy = tuple(
        index for index, node in enumerate(nodeids) if node.startswith(CASE_PARTITION_FILE + "::")
    )
    if workers < 2 or not 1 <= len(heavy) <= workers or len(nodeids) < 2 * workers:
        return original
    declared = frozenset(_literal_partition_nodes(REPOSITORY_ROOT))
    if any(nodeids[index] not in declared for index in heavy):
        raise SystemExit("Worksteal relevance ordering requires declared finite cases.")
    ordinary = iter(index for index in original if index not in heavy)
    ordered: list[int] = []
    for worker in range(workers):
        count = (len(nodeids) - len(ordered)) // (workers - worker)
        first = (heavy[worker],) if worker < len(heavy) else ()
        ordered.extend(first)
        ordered.extend(next(ordinary) for _ in range(count - len(first)))
    return tuple(ordered)


def _case_partition(root: Path, files: frozenset[str]) -> dict[str, float]:
    if CASE_PARTITION_FILE not in files:
        return {}
    path = root / CASE_PARTITION_PATH
    _selection_no_links(root, path)
    value = json.loads(path.read_bytes(), object_pairs_hook=_selection_object)
    fields = {"schema", "source_file", "source_sha256", "nodes", "weights", "evidence"}
    source_path = root / CASE_PARTITION_FILE
    _selection_no_links(root, source_path)
    observed_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if (
        observed_sha not in {CASE_PARTITION_SHA256, HISTORICAL_CASE_PARTITION_SHA256}
        or not isinstance(value, dict)
        or value.keys() != fields
        or value["schema"] != "finite-behavior-node-partition-v1"
        or value["source_file"] != CASE_PARTITION_FILE
        or value["source_sha256"] != observed_sha
    ):
        raise SystemExit("Finite node partition schema or source identity changed.")
    nodes = _literal_partition_nodes(root)
    if (
        value["nodes"] != list(nodes)
        or not isinstance(value["weights"], dict)
        or value["weights"].keys() != set(nodes)
    ):
        raise SystemExit("Finite node partition is not the complete exact literal inventory.")
    result: dict[str, float] = {}
    for node in nodes:
        weight = value["weights"][node]
        if (
            isinstance(weight, bool)
            or not isinstance(weight, int | float)
            or not math.isfinite(weight)
            or weight <= 0
        ):
            raise SystemExit("Finite partition weights must be positive finite scheduling values.")
        result[node] = float(weight)
    evidence = value["evidence"]
    if (
        not isinstance(evidence, dict)
        or evidence.get("purpose")
        != "Derived scheduling weights only; not current performance or full-suite qualification"
    ):
        raise SystemExit("Finite partition must retain its scheduling-only evidence label.")
    return result


def _behavioral_shard_selectors() -> tuple[str, ...]:
    from scripts.finite_case_partitions import partition_selectors

    files = frozenset(_behavioral_test_files())
    partition = _case_partition(REPOSITORY_ROOT, files)
    selectors = (files - {CASE_PARTITION_FILE}) | partition.keys() if partition else set(files)
    if SERIAL_BEHAVIORAL_CASE.split("::", 1)[0] in files:
        # That file selector is its remainder; CI deselects this separately owned node.
        selectors = set(selectors) | {SERIAL_BEHAVIORAL_CASE}
    return tuple(sorted(partition_selectors(REPOSITORY_ROOT, set(selectors))))


def _partitioned_durations(
    durations: dict[str, float], *, case_seconds: dict[str, float] | None = None
) -> dict[str, float]:
    """Preserve file totals; node ratios are derived scheduling weights, not case profiles."""
    from scripts.finite_case_partitions import partition_durations

    partition = _case_partition(REPOSITORY_ROOT, frozenset(durations))
    result = dict(durations)
    if partition:
        total = result.pop(CASE_PARTITION_FILE)
        denominator = sum(partition.values())
        result.update({node: total * weight / denominator for node, weight in partition.items()})
    owner = SERIAL_BEHAVIORAL_CASE.split("::", 1)[0]
    if owner in result:
        if case_seconds is None or SERIAL_BEHAVIORAL_CASE not in case_seconds:
            raise SystemExit("Partitioning requires the complete serial mirror case profile.")
        serial = case_seconds[SERIAL_BEHAVIORAL_CASE]
        if not 0 <= serial <= result[owner]:
            raise SystemExit("Serial mirror cost exceeds its measured file total.")
        result[owner] -= serial
        result[SERIAL_BEHAVIORAL_CASE] = serial
    return partition_durations(REPOSITORY_ROOT, result)


def _profile_medians(
    paths: tuple[Path, ...],
    sources: tuple[str, ...],
) -> tuple[dict[str, float], tuple[ProfileEvidence, ...]]:
    if not paths or len(paths) != len(sources) or any(not source.strip() for source in sources):
        raise SystemExit("Each complete JUnit run requires a non-empty source description.")
    profiles: list[ProfileEvidence] = []
    measurements: list[dict[str, float]] = []
    for path, source in zip(paths, sources, strict=True):
        durations, hashes, case_count = _read_junit_profile(path)
        measurements.append(durations)
        profiles.append(
            ProfileEvidence(
                source=source,
                junit_sha256=list(hashes),
                test_cases=case_count,
                test_files=len(durations),
            )
        )
    return (
        {name: median(run[name] for run in measurements) for name in measurements[0]},
        tuple(profiles),
    )


def _durations_from_junit(junit_path: Path) -> dict[str, float]:
    return _read_junit_profile(junit_path)[0]


def _case_profile_medians(paths: tuple[Path, ...]) -> dict[str, float]:
    measurements: list[dict[str, float]] = []
    for path in paths:
        cases: dict[str, float] = {}
        _read_junit_profile(path, case_seconds=cases)
        if measurements and cases.keys() != measurements[0].keys():
            raise SystemExit("Complete JUnit case inventories differ across profile runs.")
        measurements.append(cases)
    if not measurements:
        raise SystemExit("Case scheduling requires a complete JUnit profile.")
    return {node: median(run[node] for run in measurements) for node in measurements[0]}


def _read_junit_profile(
    junit_path: Path, *, case_seconds: dict[str, float] | None = None
) -> tuple[dict[str, float], tuple[str, ...], int]:
    paths = tuple(sorted(junit_path.rglob("*.xml"))) if junit_path.is_dir() else (junit_path,)
    if not paths or any(not path.is_file() for path in paths):
        raise SystemExit(f"JUnit profile does not exist or is empty: {junit_path}")
    return _parse_junit_profiles(
        ((path, path.read_bytes()) for path in paths),
        expected=frozenset(_behavioral_test_files()),
        case_seconds=case_seconds,
    )


def _parse_junit_profiles(
    payloads: Iterable[tuple[Path, bytes]],
    *,
    expected: frozenset[str],
    case_seconds: dict[str, float] | None = None,
) -> tuple[dict[str, float], tuple[str, ...], int]:
    durations: dict[str, float] = {}
    seen: set[tuple[str, str, str]] = set()
    hashes: list[str] = []
    for path, content in payloads:
        hashes.append(hashlib.sha256(content).hexdigest())
        root = ET.fromstring(content)
        for suite in root.iter("testsuite"):
            declared = suite.get("tests")
            if (
                declared is None
                or not declared.isdecimal()
                or int(declared) != len(list(suite.iter("testcase")))
            ):
                raise SystemExit(f"JUnit suite testcase count is missing or drifted: {path}")
        for testcase in root.iter("testcase"):
            if any(testcase.find(tag) is not None for tag in ("failure", "error", "skipped")):
                raise SystemExit(f"JUnit profile contains unsuccessful cases: {path}")
            duration_text = testcase.get("time")
            if duration_text is None:
                raise SystemExit("Every JUnit testcase must contain a time attribute.")
            test_file = _test_file_from_testcase(testcase, expected=expected)
            name = testcase.get("name")
            if not name:
                raise SystemExit("Every JUnit testcase must have a non-empty name.")
            identity = (test_file, testcase.get("classname", ""), name)
            if identity in seen:
                raise SystemExit(f"Duplicate JUnit testcase: {identity}")
            seen.add(identity)
            try:
                duration = float(duration_text)
            except ValueError as error:
                raise SystemExit(
                    f"JUnit testcase has an invalid duration: {duration_text}"
                ) from error
            if not math.isfinite(duration) or duration < 0.0:
                raise SystemExit(
                    f"JUnit testcase duration must be finite and non-negative: {duration_text}"
                )
            durations[test_file] = durations.get(test_file, 0.0) + duration
            if case_seconds is not None:
                module = test_file[:-3].replace("/", ".")
                classname = testcase.get("classname", "")
                if classname != module and not classname.startswith(module + "."):
                    raise SystemExit("JUnit case scheduling requires an unambiguous module/class.")
                classes = classname[len(module) :].lstrip(".").replace(".", "::")
                node = test_file + "::" + (classes + "::" if classes else "") + name
                if node in case_seconds:
                    raise SystemExit("Duplicate JUnit scheduling node: " + node)
                case_seconds[node] = duration
    missing = sorted(set(expected) - set(durations))
    unexpected = sorted(set(durations) - set(expected))
    if missing or unexpected:
        raise SystemExit(_coverage_error(missing=missing, unexpected=unexpected))
    return durations, tuple(sorted(hashes)), len(seen)


def _test_file_from_testcase(
    testcase: ET.Element,
    *,
    expected: frozenset[str],
) -> str:
    file_attribute = testcase.get("file")
    if file_attribute is not None:
        normalized = file_attribute.replace("\\", "/")
        file_path = PurePosixPath(normalized)
        if file_path.is_absolute() or ".." in file_path.parts:
            raise SystemExit(f"JUnit testcase file is not repository-relative: {file_attribute}")
        test_file = file_path.as_posix()
        if test_file not in expected:
            raise SystemExit(f"JUnit testcase file is not a behavioral test: {file_attribute}")
        return test_file

    classname = testcase.get("classname")
    if classname is None:
        raise SystemExit("Every JUnit testcase must contain a file or classname attribute.")
    classname_parts = classname.split(".")
    for part_count in range(len(classname_parts), 0, -1):
        candidate = "/".join(classname_parts[:part_count]) + ".py"
        if candidate in expected:
            return candidate
    raise SystemExit(f"JUnit testcase classname does not identify a behavioral test: {classname}")


def _rounded_durations(durations: dict[str, float]) -> dict[str, float]:
    return {path: round(duration, 3) for path, duration in durations.items()}


def _execution_weights(
    durations: dict[str, float], case_seconds: dict[str, float] | None
) -> dict[str, float]:
    weights = dict(durations)
    owner = SERIAL_BEHAVIORAL_CASE.split("::", 1)[0]
    if owner in weights or SERIAL_BEHAVIORAL_CASE in weights:
        if case_seconds is None or SERIAL_BEHAVIORAL_CASE not in case_seconds:
            raise SystemExit("Scheduling profile lacks the serial mirror case.")
        if SERIAL_BEHAVIORAL_CASE not in weights:
            raise SystemExit("Scheduling profile lacks the separate serial mirror selector.")
        serial = case_seconds[SERIAL_BEHAVIORAL_CASE]
        if type(serial) not in (int, float) or not math.isfinite(serial) or serial < 0:
            raise SystemExit("Invalid serial mirror execution cost.")
        if not math.isclose(weights[SERIAL_BEHAVIORAL_CASE], serial, rel_tol=0, abs_tol=0.001):
            raise SystemExit("Serial mirror selector cost differs from its complete case profile.")
        weights[SERIAL_BEHAVIORAL_CASE] *= BEHAVIORAL_CI_WORKERS
        if not math.isfinite(weights[SERIAL_BEHAVIORAL_CASE]):
            raise SystemExit("Invalid serial mirror execution cost.")
    return weights


def covered_native_checkpoint_cohort() -> frozenset[str]:
    """Same-job producer and consumers for the fresh covered command checkpoint."""
    return frozenset(
        (
            SERIAL_BEHAVIORAL_CASE,
            "tests/factions/chaos_daemons/integration/test_cavalcade_native_screen_prefix.py",
            "tests/factions/chaos_daemons/integration/test_cavalcade_opening_movement_unit.py",
        )
    )


def _balanced_shards(
    *,
    durations: dict[str, float],
    shard_count: int,
    case_seconds: dict[str, float] | None = None,
    cohorts: tuple[Cohort, ...] = (),
    scope: ScopedEvidence | None = None,
    additional_serial_cases: frozenset[str] = frozenset(),
    separate_selectors: tuple[tuple[str, str], ...] = (),
) -> tuple[Shard, ...]:
    if cohorts:
        from scripts.shard_execution_model import allocate

        if case_seconds is None:
            raise SystemExit("Cohort allocation requires complete case scheduling weights.")
        weights = _execution_weights(durations, case_seconds)
        if scope is None:
            groups = allocate(weights, case_seconds, cohorts, shard_count)
        else:
            from scripts.scoped_shard_allocation import allocate_scoped

            groups = allocate_scoped(weights, case_seconds, cohorts, shard_count, scope)
        return tuple(
            Shard(index + 1, math.fsum(durations[name] for name in group), group)
            for index, group in enumerate(groups)
        )
    assignments: list[list[str]] = [[] for _ in range(shard_count)]
    totals = [0.0] * shard_count
    weights = _execution_weights(durations, case_seconds)
    for selector in additional_serial_cases.intersection(weights) - {SERIAL_BEHAVIORAL_CASE}:
        weights[selector] *= BEHAVIORAL_CI_WORKERS
    serial_cases = additional_serial_cases | {SERIAL_BEHAVIORAL_CASE}
    separated: dict[str, set[str]] = {}
    for left, right in separate_selectors:
        separated.setdefault(left, set()).add(right)
        separated.setdefault(right, set()).add(left)
    peaks = _selector_case_peaks(durations, case_seconds)
    parallel_totals = [0.0] * shard_count
    serial_totals = [0.0] * shard_count
    largest_cases = [0.0] * shard_count
    # The cold covered mirror publishes the checkpoint for the parallel consumers.
    # Keep the whole cohort in one bucket without changing measured costs.
    cohort = covered_native_checkpoint_cohort()
    paired = cohort <= weights.keys()
    ordered = sorted(weights.items(), key=lambda item: (-item[1], item[0]))
    if paired:
        ordered = [(name, weights[name]) for name in sorted(cohort)] + [
            item for item in ordered if item[0] not in cohort
        ]
    for test_file, duration in ordered:
        serial = test_file in serial_cases
        cost = durations[test_file]

        scores = [
            (
                serial_totals[index]
                + (cost if serial else 0)
                + max(
                    (parallel_totals[index] + (0 if serial else cost)) / BEHAVIORAL_CI_WORKERS,
                    largest_cases[index],
                    0 if serial else peaks[test_file],
                ),
                totals[index],
                index,
            )
            for index in range(shard_count)
        ]
        conflicts = separated.get(test_file, set())
        eligible = [score for score in scores if conflicts.isdisjoint(assignments[score[2]])]
        # A serial case adds its full duration to the runner's parallel phase.
        idle = [score for score in eligible if not serial_totals[score[2]]] if serial else []
        shard_index = 0 if paired and test_file in cohort else min(idle or eligible or scores)[2]
        assignments[shard_index].append(test_file)
        totals[shard_index] += duration
        if serial:
            serial_totals[shard_index] += cost
        else:
            parallel_totals[shard_index] += cost
            largest_cases[shard_index] = max(largest_cases[shard_index], peaks[test_file])
    if not assignments or any(not entries for entries in assignments):
        raise SystemExit("Every behavioral shard must be nonempty.")
    # Preserve the grouped buckets and give shard 1 the smallest modeled load.
    # The dedicated preflight owns cold-index construction on every CI run.
    cold_index = min(
        range(shard_count),
        key=lambda index: (
            serial_totals[index]
            + max(
                math.fsum(
                    durations[name] for name in assignments[index] if name not in serial_cases
                )
                / BEHAVIORAL_CI_WORKERS,
                largest_cases[index],
            ),
            index,
        ),
    )
    assignments[0], assignments[cold_index] = assignments[cold_index], assignments[0]
    return tuple(
        Shard(
            shard_id=index + 1,
            duration_seconds=sum(durations[name] for name in assignments[index]),
            test_files=tuple(sorted(assignments[index])),
        )
        for index in range(shard_count)
    )


def _selector_case_peaks(
    durations: dict[str, float], case_seconds: dict[str, float] | None
) -> dict[str, float]:
    if case_seconds is None:
        return dict.fromkeys(durations, 0.0)
    file_peaks: dict[str, float] = {}
    for node, seconds in case_seconds.items():
        owner = node.split("::", 1)[0]
        file_peaks.setdefault(owner, 0.0)
        if node != SERIAL_BEHAVIORAL_CASE:
            file_peaks[owner] = max(file_peaks[owner], seconds)
    peaks: dict[str, float] = {}
    for selector in durations:
        source = case_seconds if "::" in selector else file_peaks
        if selector not in source:
            raise SystemExit("Missing complete case scheduling weights for " + selector)
        peaks[selector] = source[selector]
    return peaks


def _write_manifests(
    *,
    output_dir: Path,
    shards: tuple[Shard, ...],
    durations: dict[str, float],
    profiles: tuple[ProfileEvidence, ...] = (),
    case_seconds: dict[str, float] | None = None,
) -> None:
    if not shards or any(not shard.test_files for shard in shards):
        raise SystemExit("Every behavioral shard must be nonempty.")
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale_manifest in output_dir.glob("shard-*.txt"):
        stale_manifest.unlink()
    for shard in shards:
        manifest_path = output_dir / f"shard-{shard.shard_id}.txt"
        manifest_path.write_text("\n".join(shard.test_files) + "\n", encoding="utf-8", newline="\n")
    _, planning_seconds, calibration_sha256 = _planning_inputs(output_dir, durations, case_seconds)
    summary = _summary_payload(
        shards=shards,
        durations=durations,
        profiles=profiles,
        case_seconds=case_seconds,
        planning_seconds=planning_seconds,
        calibration_sha256=calibration_sha256,
    )
    _add_allocation_summary(summary, output_dir, shards, planning_seconds)
    (output_dir / "durations.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    _check_manifests(output_dir=output_dir, shard_count=len(shards))


def _check_manifests(*, output_dir: Path, shard_count: int) -> None:
    expected = set(_behavioral_shard_selectors())
    manifest_names = {path.name for path in output_dir.glob("shard-*.txt")}
    if manifest_names != {f"shard-{index}.txt" for index in range(1, shard_count + 1)}:
        raise SystemExit("Shard manifest count does not match --shard-count.")
    seen: dict[str, int] = {}
    manifest_entries: dict[int, tuple[str, ...]] = {}
    for shard_id in range(1, shard_count + 1):
        manifest_path = output_dir / f"shard-{shard_id}.txt"
        if not manifest_path.is_file():
            raise SystemExit(f"Missing shard manifest: {manifest_path}")
        entries = tuple(
            line.strip()
            for line in manifest_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if entries != tuple(sorted(entries)):
            raise SystemExit(f"Shard manifest must be sorted: {manifest_path}")
        manifest_entries[shard_id] = entries
        for entry in entries:
            seen[entry] = seen.get(entry, 0) + 1

    missing = sorted(expected - set(seen))
    unexpected = sorted(set(seen) - expected)
    duplicates = sorted(path for path, count in seen.items() if count != 1)
    if missing or unexpected or duplicates:
        detail = _coverage_error(missing=missing, unexpected=unexpected)
        if duplicates:
            detail += "\nDuplicate test files:\n" + "\n".join(duplicates)
        raise SystemExit(detail)

    summary_path = output_dir / "durations.json"
    if not summary_path.is_file():
        raise SystemExit(f"Missing shard duration summary: {summary_path}")
    try:
        summary: object = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit(f"Shard duration summary is not valid JSON: {summary_path}") from error
    durations = _summary_durations(summary=summary, expected=expected)
    case_seconds = (
        summary_case_seconds(summary)
        if "case_seconds" in cast(dict[str, object], summary)
        else None
    )
    from scripts import current_shard_compatibility as compatibility

    summary_fields = cast(dict[str, object], summary)
    focused = FOCUSED_OBSERVATION in summary_fields
    if compatibility.enabled(output_dir, summary_fields):
        if focused:
            raise SystemExit("Focused scheduling requires the ordinary LPT profile.")
        if case_seconds is None:
            raise SystemExit("Runtime compatibility requires complete current case evidence.")
        expected_summary, result = compatibility.derive_summary(
            REPOSITORY_ROOT,
            output_dir,
            durations,
            case_seconds,
            _summary_profiles(summary),
            shard_count,
        )
        groups = result.groups
        if summary != expected_summary or tuple(manifest_entries.values()) != groups:
            raise SystemExit(
                "Runtime compatibility manifests or summary differ from the reviewed derivation."
            )
        return
    planning, calibrated, calibration_sha256 = _planning_inputs(output_dir, durations, case_seconds)
    if focused:
        if (
            calibrated is None
            or calibration_sha256 is not None
            or _allocation_cohorts(output_dir, calibrated)
        ):
            raise SystemExit("Focused scheduling requires the ordinary LPT profile.")
        from tools.performance_policy import object_value

        from scripts.focused_shard_observation import baseline_inputs

        planning, calibrated = baseline_inputs(
            object_value(summary_fields[FOCUSED_OBSERVATION]), durations, calibrated
        )
    shards = _balanced_shards(
        durations=planning,
        shard_count=shard_count,
        case_seconds=calibrated,
        cohorts=_allocation_cohorts(output_dir, calibrated),
        scope=_scoped_evidence(output_dir, calibrated),
    )
    for shard in shards:
        if manifest_entries[shard.shard_id] != shard.test_files:
            manifest_path = output_dir / f"shard-{shard.shard_id}.txt"
            raise SystemExit(
                f"Shard manifest does not match the duration-balanced assignment: {manifest_path}"
            )
    profiles = _summary_profiles(summary)
    expected_summary = _summary_payload(
        shards=shards,
        durations=durations,
        profiles=profiles,
        case_seconds=case_seconds,
        planning_seconds=calibrated,
        calibration_sha256=calibration_sha256,
    )
    if focused:
        expected_summary[FOCUSED_OBSERVATION] = summary_fields[FOCUSED_OBSERVATION]
    _add_allocation_summary(expected_summary, output_dir, shards, calibrated)
    if summary != expected_summary:
        raise SystemExit("Shard duration summary does not match the committed manifests.")


def _prepare_focused_profile(output_dir: Path, evidence: Path, shard_count: int) -> None:
    from tools.performance_policy import read_object

    from scripts import focused_shard_observation as focused

    _check_manifests(output_dir=output_dir, shard_count=shard_count)
    path = output_dir / "durations.json"
    previous = path.read_bytes()
    if hashlib.sha256(previous.replace(b"\r\n", b"\n")).hexdigest() != focused.BASELINE_RAW_SHA256:
        raise SystemExit("Focused scheduling requires the authenticated retained profile.")
    summary = read_object(path)
    cases = summary_case_seconds(summary)
    files = _summary_durations(summary=summary, expected=set(_behavioral_shard_selectors()))
    record = focused.load_record(evidence)
    observation = focused.read_observation(REPOSITORY_ROOT, record)
    focused.require_local_producer(REPOSITORY_ROOT, record)
    owner, node = observation.owner, observation.node
    if (
        node in cases
        or owner not in files
        or files[owner] != observation.prior_file_seconds
        or any(selector.startswith(owner + "::") for selector in files)
    ):
        raise SystemExit("Focused scheduling requires a new node in an ordinary existing selector.")
    shards = _balanced_shards(durations=files, shard_count=shard_count, case_seconds=cases)
    files[owner] = round(files[owner] + observation.seconds, 3)
    cases[node] = observation.seconds
    result = _summary_payload(
        shards=shards, durations=files, profiles=_summary_profiles(summary), case_seconds=cases
    )
    result[FOCUSED_OBSERVATION] = record
    summary_case_seconds(result)
    staging = path.with_suffix(".json.stage")
    staging.mkdir()
    staged = staging / path.name
    try:
        with staged.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        if path.read_bytes() != previous:
            raise SystemExit("The retained profile changed during preparation.")
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)
        staging.rmdir()


def _allocation_cohorts(directory: Path, cases: dict[str, float] | None) -> tuple[Cohort, ...]:
    from scripts.shard_execution_model import PROFILE_FILE, load_cohorts

    if cases is None:
        if (directory / PROFILE_FILE).exists():
            raise SystemExit("Cohort allocation requires complete case scheduling weights.")
        return ()
    return load_cohorts(directory, root=REPOSITORY_ROOT, nodes=set(cases))


def _scoped_evidence(directory: Path, cases: dict[str, float] | None) -> ScopedEvidence | None:
    from scripts.scoped_shard_evidence import load_declared_scope

    return load_declared_scope(directory, root=REPOSITORY_ROOT, costs=cases)


def _add_allocation_summary(
    summary: dict[str, object],
    directory: Path,
    shards: tuple[Shard, ...],
    cases: dict[str, float] | None,
) -> None:
    from scripts.shard_execution_model import metadata

    cohorts = _allocation_cohorts(directory, cases)
    if cohorts:
        if cases is None:
            raise SystemExit("Cohort allocation requires complete case scheduling weights.")
        summary["strategy"] = "coherent-worker-chunks-with-role-residual-ceil-and-selector-moves-v3"
        execution = cast(dict[str, object], summary["execution_model"])
        execution["cold_shard_assignment"] = (
            "minimum-rounded-role-residual-score-existing-bucket-v3"
        )
        summary["allocation_model"] = metadata(
            directory, tuple(shard.test_files for shard in shards), cases, cohorts
        )
        scope = _scoped_evidence(directory, cases)
        if scope is not None:
            from scripts.scoped_shard_allocation import scoped_metadata

            summary["strategy"] = (
                "extended-partial-mirror-first-budgeted-selector-moves-v1"
                if scope.extension
                else "scoped-mirror-first-coherent-selector-moves-v1"
            )
            execution["cold_shard_assignment"] = (
                "minimum-rounded-planning-score-eligible-parallel-bucket-v2"
                if scope.extension
                else "minimum-rounded-known-score-eligible-bucket-v1"
            )
            complete_model = cast(dict[str, object], summary["allocation_model"])
            complete_model["planning_score_scope"] = (
                f"{len(cohorts)} complete cohorts only; raw partial scores, explicit unknowns "
                "and separately derived stress are in scoped_allocation.shards"
            )
            summary["scoped_allocation"] = scoped_metadata(
                tuple(shard.test_files for shard in shards), cases, cohorts, scope
            )


def _summary_payload(
    *,
    shards: tuple[Shard, ...],
    durations: dict[str, float],
    profiles: tuple[ProfileEvidence, ...] = (),
    case_seconds: dict[str, float] | None = None,
    planning_seconds: dict[str, float] | None = None,
    calibration_sha256: str | None = None,
) -> dict[str, object]:
    summary: dict[str, object] = {
        "strategy": SHARD_STRATEGY,
        "profiles": list(profiles),
        "shard_count": len(shards),
        "total_test_duration_seconds": round(sum(durations.values()), 3),
        "files": {path: round(duration, 3) for path, duration in sorted(durations.items())},
        "shards": [
            {
                "shard_id": shard.shard_id,
                "duration_seconds": round(sum(durations[name] for name in shard.test_files), 3),
                "test_file_count": len(shard.test_files),
            }
            for shard in shards
        ],
    }
    if case_seconds is not None:
        from scripts.finite_case_partitions import add_metadata
        from scripts.preflight_case_partition import OWNER, source_metadata, validate_case_inventory

        add_metadata(REPOSITORY_ROOT, summary, case_seconds)
        validate_case_inventory(case_seconds)
        if any(node.split("::", 1)[0] == OWNER for node in case_seconds):
            summary["preflight_partition"] = source_metadata(REPOSITORY_ROOT)
        summary["case_seconds"] = dict(sorted(case_seconds.items()))
        if calibration_sha256 is not None:
            from scripts.hosted_timing_calibration import FILENAME, FORMULA, ROLE

            if planning_seconds is None:
                raise SystemExit("Calibration requires derived case planning costs.")
            durations = _calibrated_selectors(durations, planning_seconds)
            case_seconds = planning_seconds
            summary["calibration"] = {
                "file": FILENAME,
                "sha256": calibration_sha256,
                "role": ROLE,
                "formula": FORMULA,
            }
            summary["planning_selector_seconds"] = dict(sorted(durations.items()))
        weights = _execution_weights(durations, case_seconds)
        peaks = _selector_case_peaks(durations, case_seconds)
        summary["execution_model"] = {
            "parallel_workers": BEHAVIORAL_CI_WORKERS,
            "cold_shard_id": 1,
            "cold_shard_assignment": "minimum-unrounded-modeled-test-load-existing-bucket-v1",
            "serial_cases": [SERIAL_BEHAVIORAL_CASE],
            "shard_worker_seconds": {
                str(shard.shard_id): round(sum(weights[name] for name in shard.test_files), 3)
                for shard in shards
            },
            "assignment_wall_lower_bound_seconds": {
                str(shard.shard_id): round(
                    (
                        durations[SERIAL_BEHAVIORAL_CASE]
                        if SERIAL_BEHAVIORAL_CASE in shard.test_files
                        else 0
                    )
                    + max(
                        math.fsum(
                            durations[name]
                            for name in shard.test_files
                            if name != SERIAL_BEHAVIORAL_CASE
                        )
                        / BEHAVIORAL_CI_WORKERS,
                        max(
                            (
                                peaks[name]
                                for name in shard.test_files
                                if name != SERIAL_BEHAVIORAL_CASE
                            ),
                            default=0.0,
                        ),
                    ),
                    3,
                )
                for shard in shards
            },
        }
    return summary


def summary_case_seconds(summary: object) -> dict[str, float]:
    """Require declared complete node costs; never substitute file averages in CI."""
    if not isinstance(summary, dict) or not isinstance(summary.get("case_seconds"), dict):
        raise SystemExit("Missing complete case scheduling weights.")
    cases = cast(dict[object, object], summary["case_seconds"])
    result: dict[str, float] = {}
    for node, weight in cases.items():
        if not isinstance(node, str) or "::" not in node:
            raise SystemExit("Invalid case scheduling weight identity.")
        if (
            isinstance(weight, bool)
            or not isinstance(weight, int | float)
            or not math.isfinite(weight)
            or weight < 0
        ):
            raise SystemExit("Invalid case scheduling weight.")
        result[node] = float(weight)
    if not isinstance(summary.get("profiles"), list) or not isinstance(summary.get("files"), dict):
        raise SystemExit("Case scheduling weights require complete profile evidence.")
    focused = FOCUSED_OBSERVATION in summary
    profiles = _summary_profiles(summary)
    owners = {node.split("::", 1)[0] for node in result}
    files = cast(dict[object, object], summary["files"])
    if (
        not profiles
        or any(
            profile["test_cases"] != len(result) - int(focused)
            or profile["test_files"] != len(owners)
            for profile in profiles
        )
        or any(not isinstance(selector, str) for selector in files)
        or {str(selector).split("::", 1)[0] for selector in files} != owners
    ):
        raise SystemExit("Case scheduling weights do not cover the complete profile inventory.")
    declared = _summary_durations(summary=summary, expected={str(selector) for selector in files})
    if focused:
        fields = cast(dict[str, object], summary)
        if {"calibration", "allocation_model", "scoped_allocation"} & fields.keys():
            raise SystemExit("Focused scheduling requires the ordinary LPT profile.")
        from tools.performance_policy import object_value

        from scripts.focused_shard_observation import validate_composite

        record = object_value(fields[FOCUSED_OBSERVATION])
        validate_composite(REPOSITORY_ROOT, record, fields, declared, result)
    owner_totals: dict[str, float] = {}
    for selector, seconds in declared.items():
        owner = selector.split("::", 1)[0]
        owner_totals[owner] = owner_totals.get(owner, 0.0) + seconds
    if any(not math.isfinite(total) for total in owner_totals.values()) or any(
        seconds > owner_totals[node.split("::", 1)[0]] + 0.001 for node, seconds in result.items()
    ):
        raise SystemExit("Case scheduling weight exceeds its measured file total.")
    return result


def _calibrated_selectors(baseline: dict[str, float], cases: dict[str, float]) -> dict[str, float]:
    # Finite selectors use their exact derived node cost, never historical ratios.
    groups: dict[str, list[float]] = {selector: [] for selector in baseline}
    for node in sorted(cases):
        owner = node if node in groups else node.split("::", 1)[0]
        if owner not in groups:
            raise SystemExit("Calibration case has no selected owner: " + node)
        groups[owner].append(cases[node])
    return {owner: math.fsum(values) for owner, values in groups.items()}


def _planning_inputs(
    directory: Path, baseline: dict[str, float], cases: dict[str, float] | None
) -> tuple[dict[str, float], dict[str, float] | None, str | None]:
    from scripts.hosted_timing_calibration import FILENAME, load_planning_seconds

    path = directory / FILENAME
    if not path.exists():
        return baseline, cases, None
    if cases is None:
        raise SystemExit("Calibration requires complete baseline case evidence.")
    planning, digest = load_planning_seconds(path, baseline=cases, root=REPOSITORY_ROOT)
    return _calibrated_selectors(baseline, planning), planning, digest


def dispatch_case_seconds(summary: object, profile: Path) -> dict[str, float]:
    from scripts.hosted_timing_calibration import FILENAME, FORMULA, ROLE, load_planning_seconds

    baseline = summary_case_seconds(summary)
    fields = cast(dict[str, object], summary)
    from scripts.finite_case_partitions import validate_metadata as validate_finite_metadata
    from scripts.preflight_case_partition import OWNER, validate_case_inventory, validate_metadata

    validate_finite_metadata(REPOSITORY_ROOT, fields, baseline)
    validate_case_inventory(baseline)
    if any(node.split("::", 1)[0] == OWNER for node in baseline):
        validate_metadata(REPOSITORY_ROOT, fields.get("preflight_partition"))
    from scripts import current_shard_compatibility as compatibility

    if compatibility.enabled(profile.parent, fields):
        if FOCUSED_OBSERVATION in fields:
            raise SystemExit("Focused scheduling requires the ordinary LPT profile.")
        return compatibility.dispatch(REPOSITORY_ROOT, profile.parent, fields)
    if "allocation_model" in fields:
        from scripts.shard_execution_model import MODEL, PROFILE_FILE

        allocation = fields["allocation_model"]
        path = profile.parent / PROFILE_FILE
        if (
            not isinstance(allocation, dict)
            or allocation.get("model") != MODEL
            or allocation.get("index") != PROFILE_FILE
            or not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != allocation.get("index_sha256")
        ):
            raise SystemExit("Allocation cohort index is missing or changed.")
        if "scoped_allocation" in fields:
            from scripts.scoped_shard_evidence import validate_reference

            index = json.loads(path.read_bytes())
            validate_reference(profile.parent, index.get("scoped_evidence"))
            if "scoped_extension" in index:
                from scripts.scoped_shard_extension import validate_reference as validate_extension

                validate_extension(profile.parent, index["scoped_extension"])
    if "calibration" not in fields:
        return baseline
    metadata = fields["calibration"]
    if not isinstance(metadata, dict) or metadata.keys() != {"file", "sha256", "role", "formula"}:
        raise SystemExit("Invalid calibration summary fields.")
    if metadata["file"] != FILENAME or metadata["role"] != ROLE or metadata["formula"] != FORMULA:
        raise SystemExit("Invalid calibration summary identity.")
    return load_planning_seconds(
        profile.parent / FILENAME,
        baseline=baseline,
        root=REPOSITORY_ROOT,
        expected_sha256=metadata["sha256"],
    )[0]


def _summary_profiles(summary: object) -> tuple[ProfileEvidence, ...]:
    if not isinstance(summary, dict) or not isinstance(summary.get("profiles"), list):
        raise SystemExit("Shard summary requires profile evidence.")
    profiles = cast(list[object], summary["profiles"])
    for item in profiles:
        if not isinstance(item, dict) or set(item) != {
            "source",
            "junit_sha256",
            "test_cases",
            "test_files",
        }:
            raise SystemExit("Shard profile evidence fields are invalid.")
        if not isinstance(item["source"], str) or not item["source"].strip():
            raise SystemExit("Shard profile requires a source description.")
        hashes = item["junit_sha256"]
        if (
            not isinstance(hashes, list)
            or not hashes
            or any(
                not isinstance(value, str)
                or len(value) != 64
                or set(value) - set("0123456789abcdef")
                for value in hashes
            )
        ):
            raise SystemExit("Shard profile requires SHA-256 report identities.")
        if any(type(item[key]) is not int or item[key] < 1 for key in ("test_cases", "test_files")):
            raise SystemExit("Shard profile requires positive inventory counts.")
    return tuple(cast(ProfileEvidence, item) for item in profiles)


def _summary_durations(*, summary: object, expected: set[str]) -> dict[str, float]:
    if not isinstance(summary, dict):
        raise SystemExit("Shard duration summary must be a JSON object.")
    summary_fields = cast(dict[str, object], summary)
    files_value = summary_fields.get("files")
    if not isinstance(files_value, dict):
        raise SystemExit("Shard duration summary must contain a files object.")
    files = cast(dict[object, object], files_value)
    durations: dict[str, float] = {}
    for path, duration in files.items():
        if not isinstance(path, str):
            raise SystemExit("Shard duration summary file paths must be strings.")
        if isinstance(duration, bool) or not isinstance(duration, int | float):
            raise SystemExit(f"Shard duration for {path} must be numeric.")
        normalized_duration = float(duration)
        if not math.isfinite(normalized_duration) or normalized_duration < 0.0:
            raise SystemExit(f"Shard duration for {path} must be finite and non-negative.")
        durations[path] = normalized_duration

    measured = set(durations)
    missing = sorted(expected - measured)
    unexpected = sorted(measured - expected)
    if missing or unexpected:
        raise SystemExit(_coverage_error(missing=missing, unexpected=unexpected))
    return durations


def _coverage_error(*, missing: list[str], unexpected: list[str]) -> str:
    details = ["Behavioral test shard coverage is not exact."]
    if missing:
        details.append("Missing test files:\n" + "\n".join(missing))
    if unexpected:
        details.append("Unexpected test files:\n" + "\n".join(unexpected))
    return "\n".join(details)


if __name__ == "__main__":
    raise SystemExit(main())
