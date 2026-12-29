"""Historical integrity and current applicability are separate required gates."""

from __future__ import annotations

import copy
import json
import os
import subprocess
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

import pytest
from scripts.check_performance_policy import validate_current, validate_smoke_report
from scripts.compare_cavalcade_full_game import (
    NativeMoves,
    gameplay_evidence,
    require_matching_gameplay,
)
from scripts.performance_smoke import CASE_LIMIT_SECONDS, CASES, PROCESS_LIMIT_SECONDS, WORKLOAD
from scripts.quality_evidence import encoded, read_json, sha, validate_performance_disposition
from tools.performance_cavalcade_comparison import (
    registered_hook_ids,
    require_ordered_registry_extension,
    workload_hook_ids,
)
from tools.performance_policy import (
    ASSESSMENT,
    MAP,
    ORDER108_SCOPE,
    POLICY,
    canonical_digest,
    changed_inputs,
    object_value,
    read_object,
    validate_assessment,
    validate_comparison,
    validate_full_game,
)
from tools.performance_private_randomness import private_randomness_policy_predecessor

from tests.code_quality.tool_input_history import projection_input
from tests.performance_evidence_helpers import (
    HISTORICAL_BASE,
    assert_historical_report,
    historical_input_bytes,
    verify_historical_inventory,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json

ROOT = Path(__file__).resolve().parents[2]
BUILD = "warhammer40k-core-v2:runtime-tree-sha256-v1:" + "1" * 64
BASE_BUILD = "warhammer40k-core-v2:runtime-tree-sha256-v1:" + "2" * 64
BASE = "a" * 40


def _assessment(
    path: str,
    *,
    owner: str = "@document",
    category: str = "governance",
    operations: tuple[str, ...] = (),
    selected: tuple[str, ...] = (),
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    mapping = read_object(ROOT / MAP)
    changes: dict[str, object] = {
        path: {
            "before_sha256": "a",
            "after_sha256": "b",
            "owners": {owner: {"before": "a", "after": "b"}},
        }
    }
    result: dict[str, object] = {
        "policy": POLICY,
        "base": BASE,
        "runtime_build_id": BUILD,
        "operation_map_sha256": canonical_digest(mapping),
        "changes": changes,
        "rows": {
            path: {
                "category": category,
                "operations": list(operations),
                "selected_families": list(selected),
                "rationale": "Explicit reviewed operation relevance for this exact changed owner.",
                "source_obligation": (
                    "Source-backed ordinary branch correction with unchanged algorithm."
                ),
                "unchanged_work": (
                    "The bounded branch preserves iteration, cache and reconstruction work."
                ),
            }
        },
        "milestone": "ordinary",
        "comparisons": {name: f"docs/performance/current/{name}.json" for name in selected},
        "full_game": None,
    }
    return result, changes, mapping


def _validate(
    value: dict[str, object],
    changes: dict[str, object],
    mapping: dict[str, object],
    *,
    base: str = BASE,
) -> set[str]:
    return validate_assessment(
        value, base=base, changes=changes, runtime_id=BUILD, operation_map=mapping
    )


@pytest.mark.parametrize(
    "path",
    [
        "src/warhammer40k_core/core/visibility.py",
        "src/warhammer40k_core/geometry/pathing.py",
        "src/warhammer40k_core/geometry/terrain.py",
        "src/warhammer40k_core/geometry/terrain_classification.py",
        "src/warhammer40k_core/geometry/terrain_solid.py",
        "src/warhammer40k_core/geometry/terrain_transit.py",
    ],
)
@pytest.mark.parametrize(
    "drift",
    [
        "none",
        "base",
        "path",
        "before_file",
        "after_file",
        "before_owner",
        "after_owner",
        "extra_owner",
        "missing_owner",
        "category",
    ],
)
def test_order108_smoke_scope_authenticates_complete_semantic_rows(path: str, drift: str) -> None:
    scope = read_object(ROOT / ORDER108_SCOPE)
    base = str(scope["base"])
    operation = "visibility-query" if "/core/" in path else "geometry-search"
    operations: tuple[str, ...] = (operation,)
    if path == "src/warhammer40k_core/geometry/pathing.py":
        # The complete current pathing row also routes the scoped terrain capability.
        operations += ("gore-hungry-onslaught-source-backed-terrain",)
    value, changes, mapping = _assessment(path, category="rule_semantics", operations=operations)
    change = copy.deepcopy(object_value(object_value(scope["changes"])[path]))
    changes[path] = change
    value["base"] = base
    rows = object_value(value["rows"])
    row = object_value(rows[path])
    owners = object_value(change["owners"])
    assert owners
    owner = next(iter(owners))
    if drift == "base":
        base = BASE
        value["base"] = base
    elif drift == "path":
        renamed = path.replace(".py", "_other.py")
        changes[renamed] = changes.pop(path)
        rows[renamed] = rows.pop(path)
        # The renamed path retains only the general operation; isolate scope drift.
        row["operations"] = [operation]
    elif drift in {"before_file", "after_file"}:
        change[drift.removesuffix("_file") + "_sha256"] = "0" * 64
    elif drift in {"before_owner", "after_owner"}:
        object_value(owners[owner])[drift.removesuffix("_owner")] = "0" * 64
    elif drift == "extra_owner":
        owners["additional_operation"] = {"before": None, "after": "0" * 64}
    elif drift == "missing_owner":
        owners.pop(owner)
    elif drift == "category":
        row["category"] = "algorithm_or_search"
    if drift == "none":
        assert _validate(value, changes, mapping, base=base) == set()
    else:
        with pytest.raises(ValueError, match="Missing required detailed comparisons"):
            _validate(value, changes, mapping, base=base)


@pytest.mark.parametrize("failure", ["mandatory", "cache", "source", "work"])
def test_order108_scope_preserves_other_assessment_obligations(failure: str) -> None:
    path = "src/warhammer40k_core/geometry/terrain.py"
    scope = read_object(ROOT / ORDER108_SCOPE)
    value, changes, mapping = _assessment(
        path, category="rule_semantics", operations=("geometry-search",)
    )
    value["base"] = scope["base"]
    changes[path] = copy.deepcopy(object_value(scope["changes"])[path])
    row = object_value(object_value(value["rows"])[path])
    if failure == "mandatory":
        row["operations"] = []
        error = "Unknown/missing owner operation mapping"
    elif failure == "cache":
        # Even an authenticated row cannot suppress another sensitive operation.
        object_value(object_value(mapping["operations"])["cache-policy"])["owners"] = ["*"]
        value["operation_map_sha256"] = canonical_digest(mapping)
        row["operations"] = ["geometry-search", "cache-policy"]
        error = "Missing required detailed comparisons"
    else:
        row["source_obligation" if failure == "source" else "unchanged_work"] = ""
        error = "Rule assessment lacks"
    with pytest.raises(ValueError, match=error):
        _validate(value, changes, mapping, base=str(scope["base"]))


def test_governance_and_ordinary_rule_changes_do_not_refresh_all_history() -> None:
    value, changes, mapping = _assessment("README.md")
    assert _validate(value, changes, mapping) == set()
    value, changes, mapping = _assessment(
        "src/warhammer40k_core/engine/game_state.py",
        owner="GameState.clear_turn_action_states",
        category="rule_semantics",
        operations=("phase-rule-branch",),
    )
    assert _validate(value, changes, mapping) == set()
    value["runtime_build_id"] = BUILD.replace("1111", "3333")
    with pytest.raises(ValueError, match="actual current"):
        _validate(value, changes, mapping)


@pytest.mark.parametrize(
    "failure",
    [
        "base",
        "changes",
        "map",
        "missing_row",
        "unknown_category",
        "optout",
        "unknown_operation",
        "runtime_governance",
        "source",
        "work",
        "unknown_owner",
    ],
)
def test_assessment_rejects_missing_stale_or_unmapped_claims(failure: str) -> None:
    path = "src/warhammer40k_core/engine/game_state.py"
    value, changes, mapping = _assessment(
        path,
        owner="GameState.clear_turn_action_states",
        category="rule_semantics",
        operations=("phase-rule-branch",),
    )
    row = object_value(object_value(value["rows"])[path])
    if failure == "base":
        value["base"] = "b" * 40
    elif failure == "changes":
        value["changes"] = {}
    elif failure == "map":
        value["operation_map_sha256"] = "old"
    elif failure == "missing_row":
        value["rows"] = {}
    elif failure == "unknown_category":
        row["category"] = "not_performance_relevant"
    elif failure == "optout":
        row["skip"] = True
    elif failure == "unknown_operation":
        row["operations"] = ["unregistered"]
    elif failure == "runtime_governance":
        row.update(category="governance", operations=[])
    elif failure == "source":
        row["source_obligation"] = ""
    elif failure == "work":
        row["unchanged_work"] = ""
    elif failure == "unknown_owner":
        value, changes, mapping = _assessment(
            "src/warhammer40k_core/unknown_owner.py",
            category="rule_semantics",
            operations=("phase-rule-branch",),
        )
    with pytest.raises(ValueError, match=r".+"):
        _validate(value, changes, mapping)


@pytest.mark.parametrize(
    ("path", "owner", "operation", "families"),
    [
        (
            "src/warhammer40k_core/geometry/polygons.py",
            "solve",
            "geometry-search",
            ("visibility", "movement", "setup"),
        ),
        (
            "src/warhammer40k_core/engine/lifecycle.py",
            "GameLifecycle.from_payload",
            "serialization-replay",
            ("reconstruction", "dice", "dice_sustained"),
        ),
        (
            "src/warhammer40k_core/engine/custom.py",
            "build_cache",
            "cache-policy",
            ("visibility", "reconstruction"),
        ),
        ("scripts/measure_order78.py", "main", "workload-visibility", ("visibility",)),
    ],
)
def test_sensitive_operations_cannot_be_downgraded_or_omitted(
    path: str, owner: str, operation: str, families: tuple[str, ...]
) -> None:
    operations: tuple[str, ...] = (operation,)
    if path == "src/warhammer40k_core/engine/lifecycle.py":
        operations += ("order135-gathered-attack-steps",)
    value, changes, mapping = _assessment(
        path, owner=owner, category="rule_semantics", operations=operations
    )
    with pytest.raises(ValueError, match="detailed comparisons"):
        _validate(value, changes, mapping)
    value, changes, mapping = _assessment(
        path,
        owner=owner,
        category="algorithm_or_search",
        operations=operations,
        selected=families,
    )
    assert _validate(value, changes, mapping) == set(families)
    object_value(object_value(value["rows"])[path])["operations"] = []
    with pytest.raises(ValueError, match=r".+"):
        _validate(value, changes, mapping)


@pytest.mark.parametrize("omitted", ["serialization-replay", "order135-gathered-attack-steps"])
def test_each_lifecycle_sensitive_operation_remains_mandatory(omitted: str) -> None:
    operations = ("serialization-replay", "order135-gathered-attack-steps")
    value, changes, mapping = _assessment(
        "src/warhammer40k_core/engine/lifecycle.py",
        owner="GameLifecycle.from_payload",
        category="algorithm_or_search",
        operations=tuple(operation for operation in operations if operation != omitted),
        selected=("reconstruction", "dice", "dice_sustained"),
    )
    with pytest.raises(ValueError, match="Sensitive owner operation omitted"):
        _validate(value, changes, mapping)


def test_dependency_assessment_uses_the_reviewed_role_and_preserves_runtime_triggers() -> None:
    value, changes, mapping = _assessment(
        "uv.lock", category="dependency_environment", operations=("development-dependency",)
    )
    assert _validate(value, changes, mapping) == set()
    object_value(object_value(value["rows"])["uv.lock"])["operations"] = ["runtime-dependency"]
    with pytest.raises(ValueError, match="detailed comparisons"):
        _validate(value, changes, mapping)


def _comparison() -> tuple[dict[str, object], dict[str, object]]:
    spec: dict[str, object] = {
        "cases": ["easy", "hard"],
        "samples_per_case": 3,
        "budget_profile": "current-change-relative-v1",
        "workload_id": "test-workload-v1",
    }
    side: dict[str, object] = {
        "runtime_build_id": BUILD,
        "host": {
            "cpu": "declared-host",
            "memory_bytes": 32000000000,
            "logical_cpus": 8,
            "platform": "test-os",
            "python": "3.14.5",
            "role": "provisional",
        },
        "lock_sha256": "lock",
        "workload_sha256": "workload",
        "fixture_sha256": "fixture",
        "completed": True,
        "coverage": False,
        "concurrency": 1,
        "samples": {"easy": [1.0] * 3, "hard": [2.0] * 3},
    }
    before = copy.deepcopy(side)
    before["runtime_build_id"] = BASE_BUILD
    return {
        "policy": POLICY,
        "family": "reconstruction",
        "base_revision": BASE,
        "head_runtime_build_id": BUILD,
        "head_input_digest": "inputs",
        "budget_profile": "current-change-relative-v1",
        "workload_id": "test-workload-v1",
        "base": before,
        "head": side,
        "historical_failures": [],
    }, spec


@pytest.mark.parametrize(
    "failure",
    [
        "none",
        "runtime",
        "base_runtime",
        "base",
        "input",
        "host",
        "workload",
        "missing_case",
        "sample_count",
        "timeout",
        "mean_budget",
        "maximum_budget",
        "coverage",
        "optout",
    ],
)
def test_current_comparison_requires_actual_matched_complete_evidence(failure: str) -> None:
    value, spec = _comparison()
    head = object_value(value["head"])
    samples = object_value(head["samples"])
    if failure == "runtime":
        head["runtime_build_id"] = BASE_BUILD
    elif failure == "base_runtime":
        object_value(value["base"])["runtime_build_id"] = BUILD
    elif failure == "base":
        value["base_revision"] = "old-baseline"
    elif failure == "input":
        value["head_input_digest"] = "stale"
    elif failure in {"host", "workload"}:
        head["host" if failure == "host" else "workload_sha256"] = "different"
    elif failure == "missing_case":
        samples.pop("hard")
    elif failure == "sample_count":
        samples["hard"] = [2.0]
    elif failure == "timeout":
        samples["hard"] = [2.0, 2.0, float("inf")]
    elif failure == "mean_budget":
        samples["hard"] = [2.6] * 3
    elif failure == "maximum_budget":
        samples["hard"] = [1.0, 1.0, 3.2]
    elif failure == "coverage":
        head["coverage"] = True
    elif failure == "optout":
        value["budget_profile"] = "waived"
    if failure == "none":
        validate_comparison(
            value,
            base=BASE,
            runtime_id=BUILD,
            input_digest="inputs",
            family="reconstruction",
            specification=spec,
            base_runtime_id=BASE_BUILD,
            expected_inputs={
                "lock_sha256": "lock",
                "workload_sha256": "workload",
                "fixture_sha256": "fixture",
            },
        )
    else:
        with pytest.raises(ValueError, match=r".+"):
            validate_comparison(
                value,
                base=BASE,
                runtime_id=BUILD,
                input_digest="inputs",
                family="reconstruction",
                specification=spec,
                base_runtime_id=BASE_BUILD,
                expected_inputs={
                    "lock_sha256": "lock",
                    "workload_sha256": "workload",
                    "fixture_sha256": "fixture",
                },
            )


def test_rules_complete_milestone_fails_closed_without_full_game_profiling() -> None:
    value, changes, mapping = _assessment("README.md")
    value["milestone"] = "rules_complete"
    with pytest.raises(ValueError, match="profiling is missing"):
        _validate(value, changes, mapping)
    with pytest.raises(ValueError, match="unavailable/incomplete"):
        validate_full_game(
            {"base_revision": BASE, "runtime_build_id": BUILD, "supported_driver": False},
            base=BASE,
            runtime_id=BUILD,
            input_digest="inputs",
            workload_sha256="workload",
        )


@pytest.mark.parametrize(
    "field",
    [
        "host",
        "workload_sha256",
        "head_input_digest",
        "decision_policy",
        "seeds",
        "rosters",
        "terrain",
        "startup_seconds",
    ],
)
def test_full_game_evidence_rejects_null_qualification_and_stale_workload(field: str) -> None:
    comparison, _ = _comparison()
    full: dict[str, object] = {
        "base_revision": BASE,
        "runtime_build_id": BUILD,
        "policy": POLICY,
        "normal_completion": True,
        "supported_driver": True,
        "head_input_digest": "inputs",
        "workload_sha256": "workload",
        "host": object_value(comparison["head"])["host"],
        "initialization_through_completion_seconds": [10.0, 11.0, 12.0],
        "decision_policy": "legal-recorded-decisions-v1",
        "seeds": [1, 2, 3],
        "rosters": [{"model_count": 20}] * 3,
        "terrain": [{"layout_id": "fixed-layout", "features": 8}] * 3,
        "startup_seconds": [0.1, 0.1, 0.1],
    }
    validate_full_game(
        full, base=BASE, runtime_id=BUILD, input_digest="inputs", workload_sha256="workload"
    )
    full[field] = None
    with pytest.raises(ValueError, match=r".+"):
        validate_full_game(
            full, base=BASE, runtime_id=BUILD, input_digest="inputs", workload_sha256="workload"
        )


def _smoke_receipt() -> dict[str, object]:
    return {
        "status": "passed",
        "workload": WORKLOAD,
        "input_digest": "inputs",
        "case_limit_seconds": CASE_LIMIT_SECONDS,
        "process_limit_seconds": PROCESS_LIMIT_SECONDS,
        "total_seconds": 3.0,
        "cases": [
            {
                "case": case,
                "exit_code": 0,
                "timed_out": False,
                "process_seconds": 1.0,
                "result": {"case": case, "complete": True},
            }
            for case in CASES
        ],
    }


@pytest.mark.parametrize(
    "failure",
    ["none", "stale", "missing", "timeout", "case_limit", "process_limit", "failed", "limits"],
)
def test_smoke_validation_rejects_incomplete_stale_or_slow_attempts(failure: str) -> None:
    value = _smoke_receipt()
    rows = value["cases"]
    assert isinstance(rows, list)
    if failure == "stale":
        value["input_digest"] = "old"
    elif failure == "missing":
        rows.pop()
    elif failure == "timeout":
        rows[0]["timed_out"] = True
    elif failure == "case_limit":
        rows[0]["process_seconds"] = CASE_LIMIT_SECONDS + 1
    elif failure == "process_limit":
        value["total_seconds"] = PROCESS_LIMIT_SECONDS + 1
    elif failure == "failed":
        rows[0]["exit_code"] = 1
    elif failure == "limits":
        value["case_limit_seconds"] = 9999
    if failure == "none":
        validate_smoke_report(value, binding={"input_digest": "inputs"})
    else:
        with pytest.raises(ValueError, match=r".+"):
            validate_smoke_report(value, binding={"input_digest": "inputs"})


def test_diff_binding_includes_untracked_and_deleted_files_and_only_excludes_assessment(
    tmp_path: Path,
) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={tmp_path.as_posix()}",
                "-c",
                "user.name=Performance Test",
                "-c",
                "user.email=performance-test@example.invalid",
                *args,
            ],
            cwd=tmp_path,
            text=True,
        ).strip()

    git("init", "-q")
    (tmp_path / "README.md").write_text("before\n")
    (tmp_path / "removed.txt").write_text("remove\n")
    git("add", ".")
    git("commit", "-qm", "baseline")
    base = git("rev-parse", "HEAD")
    (tmp_path / "README.md").write_text("after\n")
    (tmp_path / "removed.txt").unlink()
    (tmp_path / "new.py").write_text("def operation():\n    return 1\n")
    assessment = tmp_path / ASSESSMENT
    assessment.parent.mkdir(parents=True)
    assessment.write_text("{}")
    actual_base, changes = changed_inputs(tmp_path, base)
    assert actual_base == base
    assert set(changes) == {"README.md", "removed.txt", "new.py"}
    assert "operation" in object_value(object_value(changes["new.py"])["owners"])
    with pytest.raises(subprocess.CalledProcessError):
        changed_inputs(tmp_path, "f" * 40)


def test_historical_evidence_is_immutable_and_unknown_inputs_never_fall_back() -> None:
    verify_historical_inventory()
    report = json.loads((ROOT / "docs/performance/order101/head.json").read_text())
    assert_historical_report(report)
    report["runtime_build_id"] = BUILD
    with pytest.raises(ValueError, match="Unregistered or modified"):
        assert_historical_report(report)
    with pytest.raises(ValueError, match="Unregistered historical"):
        historical_input_bytes("src/warhammer40k_core/engine/game_state.py")
    assert historical_input_bytes("uv.lock")
    assert len(HISTORICAL_BASE) == 40


def test_required_current_receipt_matches_this_checkout_and_assessment() -> None:
    report = read_object(ROOT / "reports/performance-smoke.json")
    directory = Path(os.environ["QUALITY_EVIDENCE_DIR"])
    start = read_json(directory / "start.json")
    assert sha(encoded(start)) == os.environ["QUALITY_EVIDENCE_BINDING"]
    validate_performance_disposition(ROOT, report, start["context"])
    if report.get("status") == "skipped":
        return
    assert report["inputs_unchanged"] is True
    base = report["base_revision"]
    pr_head = report["pull_request_head"]
    assert isinstance(base, str)
    assert pr_head is None or isinstance(pr_head, str)
    binding = validate_current(ROOT, base, pr_head=pr_head)
    validate_smoke_report(report, binding=binding)
    assessment = read_object(ROOT / ASSESSMENT)
    if (
        assessment.get("milestone") == "ordinary"
        and assessment.get("comparisons") == {}
        and assessment.get("comparison_disposition") != "deferred"
    ):
        assert binding["base_revision"] == base
        assert binding["selected_families"] == []
        assert "comparison_disposition" not in binding
        assert "historical_comparison_qualification" not in binding
        assert "history_snapshot_digest" not in binding
        assert "current_source_identity" in binding
        assert "dependency_identity" in binding


def test_current_smoke_is_in_the_required_serial_ci_lane() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    quality = workflow.split("  quality-policy:", 1)[1].split("  quality-shards:", 1)[0]
    assert "fetch-depth: 0" in quality
    assert quality.index("scripts.check_performance_policy") < quality.index(
        "scripts.quality_runner run --shard 2"
    )
    assert "--base-ref" in quality
    assert "performance-smoke.json" in quality
    main_push_token = (
        "PERFORMANCE_SQUASH_TOKEN: ${{ github.event_name == 'push' && "
        "github.ref == 'refs/heads/main' && github.token || '' }}"
    )
    assert quality.count(main_push_token) == 2
    for step in ("Current performance assessment and serial smoke", "Code-quality shard 2"):
        step_yaml = quality.split(f"- name: {step}\n", 1)[1].split("- name:", 1)[0]
        assert main_push_token in step_yaml
    assert workflow.count("PERFORMANCE_SQUASH_TOKEN:") == 2
    assert "quality-fast" in workflow
    assert "needs: [ci-preflight, lint, contract-conformance, code-quality" in workflow


def test_smoke_outputs_do_not_change_assessed_inputs_or_hide_unrelated_reports() -> None:
    from tools.performance_policy import git

    outputs = (
        "reports/performance-smoke.json",
        "reports/performance-attempts/example/result.json",
        "reports/quality-timing/gw0.json",
        "reports/timing/gw0.json",
        "reports/code-quality.xml",
        "reports/behavior-timing/gw0.json",
        "reports/behavior-shard-1.xml",
        "reports/behavior-shard-12.xml",
    )
    assert set(git(ROOT, "check-ignore", *outputs).decode().splitlines()) == set(outputs)
    with pytest.raises(subprocess.CalledProcessError):
        git(ROOT, "check-ignore", "reports/unrelated-source.json")


def test_a_recognized_neighbor_cannot_cover_an_unknown_changed_owner() -> None:
    path = "src/warhammer40k_core/engine/lifecycle.py"
    value, changes, mapping = _assessment(
        path,
        owner="GameLifecycle.to_payload",
        category="serialization_or_replay_work",
        operations=("serialization-replay",),
        selected=("reconstruction",),
    )
    object_value(object_value(changes[path])["owners"])["GameLifecycle._advance_once"] = {
        "before": "a",
        "after": "b",
    }
    with pytest.raises(ValueError, match="Changed owner lacks an explicit operation"):
        _validate(value, changes, mapping)


def test_prior_current_measurements_cannot_be_overwritten_as_fresh_evidence() -> None:
    path = "docs/performance/current/prior-comparison.json"
    value, changes, mapping = _assessment(path)
    with pytest.raises(ValueError, match="Existing measurement records are immutable"):
        _validate(value, changes, mapping)
    object_value(changes[path])["before_sha256"] = None
    with pytest.raises(ValueError, match="not an assessed obligation"):
        _validate(value, changes, mapping)

    from tools import performance_ci60_qualification as ci60

    for historical_path, pin in ci60.SUPERSEDED_REPORTS.items():
        preserved, changes, mapping = _assessment(historical_path)
        preserved["base"] = ci60.PR_BASE
        change = object_value(changes[historical_path])
        change["before_sha256"] = None
        change["after_sha256"] = pin
        assert _validate(preserved, changes, mapping, base=ci60.PR_BASE) == set()
        change["after_sha256"] = "f" * 64
        with pytest.raises(ValueError, match="not an assessed obligation"):
            _validate(preserved, changes, mapping, base=ci60.PR_BASE)
        change["after_sha256"] = pin
        change["before_sha256"] = pin
        with pytest.raises(ValueError, match="Existing measurement records are immutable"):
            _validate(preserved, changes, mapping, base=ci60.PR_BASE)
        change["before_sha256"] = None
        preserved["base"] = BASE
        with pytest.raises(ValueError, match="not an assessed obligation"):
            _validate(preserved, changes, mapping)


@pytest.mark.parametrize("field", ["lock_sha256", "workload_sha256", "fixture_sha256"])
def test_equal_stale_measurement_hashes_do_not_authenticate_current_inputs(field: str) -> None:
    value, spec = _comparison()
    object_value(value["base"])[field] = "equal-but-stale"
    object_value(value["head"])[field] = "equal-but-stale"
    with pytest.raises(ValueError, match="actual selected workload"):
        validate_comparison(
            value,
            base=BASE,
            runtime_id=BUILD,
            input_digest="inputs",
            family="reconstruction",
            specification=spec,
            base_runtime_id=BASE_BUILD,
            expected_inputs={
                "lock_sha256": "lock",
                "workload_sha256": "workload",
                "fixture_sha256": "fixture",
            },
        )


def test_comparison_cannot_ignore_a_stricter_family_profile_or_host_qualification() -> None:
    value, spec = _comparison()
    spec["budget_profile"] = "stricter-family-v1"
    with pytest.raises(ValueError, match="declared family budget"):
        validate_comparison(
            value,
            base=BASE,
            runtime_id=BUILD,
            input_digest="inputs",
            family="reconstruction",
            specification=spec,
            base_runtime_id=BASE_BUILD,
            expected_inputs={
                "lock_sha256": "lock",
                "workload_sha256": "workload",
                "fixture_sha256": "fixture",
            },
        )
    value, spec = _comparison()
    object_value(value["base"])["host"] = {"cpu": "only-cpu"}
    object_value(value["head"])["host"] = {"cpu": "only-cpu"}
    with pytest.raises(ValueError, match="Unexpected or missing"):
        validate_comparison(
            value,
            base=BASE,
            runtime_id=BUILD,
            input_digest="inputs",
            family="reconstruction",
            specification=spec,
            base_runtime_id=BASE_BUILD,
            expected_inputs={
                "lock_sha256": "lock",
                "workload_sha256": "workload",
                "fixture_sha256": "fixture",
            },
        )


def test_operation_map_uses_real_driver_and_owner_paths() -> None:
    import fnmatch

    from scripts.build_test_shards import behavioral_selection
    from tools.performance_policy import git

    paths = (
        git(ROOT, "ls-files", "--cached", "--others", "--exclude-standard").decode().splitlines()
    )
    # Retired operation references remain authenticated archive selectors, not live tests.
    selection = behavioral_selection(ROOT)
    paths.extend(name for name in selection.inactive_files if not (ROOT / name).exists())
    mapping = read_object(ROOT / MAP)
    families = object_value(mapping["families"])
    for raw in families.values():
        family = object_value(raw)
        assert (ROOT / str(family["driver"])).is_file()
        assert (ROOT / str(family["historical_workload_reference"])).is_file()
    operations = object_value(mapping["operations"])
    # Retained operations name the original timing input. Live timing hints are optional.
    timing_hint = "ci/test_shards/durations.json"
    archived_timing = json.loads(projection_input(ROOT, timing_hint))
    assert isinstance(archived_timing["case_seconds"], dict)
    retirement = "obsolete-standalone-diagnostic-retirement"
    retired_paths = [
        "scripts/probe_order80_normal_move.py",
        "scripts/probe_order81_revival.py",
        "scripts/probe_order83_revival_anchors.py",
        "scripts/check_rapid_ingress_performance.py",
        "scripts/check_stratagem_cost_performance.py",
        "scripts/check_disembark_eligibility_performance.py",
        "scripts/benchmark_order92_melee.py",
    ]
    assert operations[retirement] == {
        "paths": retired_paths,
        "owners": [
            "@module",
            "main",
            "probe",
            "projection_results",
            "_request",
            "_proposal",
            "_checkpoint_and_replay",
        ],
        "families": [],
        "sensitive": False,
        "mandatory": True,
    }
    for path in retired_paths:
        assert path not in paths, path
        assert not (ROOT / path).exists(), path
        assert historical_input_bytes(path), path
    import hashlib

    from tools import performance_dark_pacts as dark_pact

    retired_pact = dark_pact.RETIRED_COMPLETION_SOURCE
    archived_pact = subprocess.check_output(
        ["git", "show", f"{dark_pact.BASE}:{retired_pact}"],
        cwd=ROOT,
    )
    assert hashlib.sha256(archived_pact).hexdigest() == dark_pact.RETIRED_COMPLETION_SHA256
    assert retired_pact not in paths
    assert not (ROOT / retired_pact).exists()
    # The December Walker erratum retires the direct status replay owner.
    # Authenticate the deletion against its exact base, retaining reconstruction evidence.
    retired_history = "src/warhammer40k_core/engine/direct_battle_shock_history.py"
    history_base = "420d0e48a2732b4bec98a106f76d6eb9a409273f"
    assert hashlib.sha256(git(ROOT, "show", f"{history_base}:{retired_history}")).hexdigest() == (
        "4db7ca33b1ee8159f23889cdd2ff29b70f7d8fd60d5f21aff222084d4b08636c"
    )
    assert retired_history not in paths
    assert not (ROOT / retired_history).exists()
    history_operation = "december-battle-shock-history"
    assert operations[history_operation] == {
        "paths": [retired_history],
        "owners": ["@module", "replay_direct_battle_shock"],
        "families": ["reconstruction"],
        "mandatory": True,
        "sensitive": True,
    }
    for name, raw in operations.items():
        if name == history_operation:
            continue
        if name == dark_pact.RETIRED_COMPLETION_OPERATION:
            operation = object_value(raw)
            assert operation["paths"] == [retired_pact]
            assert operation["families"] == []
            assert operation["mandatory"] is True
            assert operation["sensitive"] is False
            continue
        # Only the exact approved retirement uses hash-authenticated Git source.
        # Do not admit these missing paths for any other operation or live driver.
        if name == retirement:
            continue
        operation = object_value(raw)
        patterns = operation["paths"]
        assert isinstance(patterns, list)
        for pattern in cast(list[object], patterns):
            assert isinstance(pattern, str)
            if pattern != timing_hint:
                assert any(fnmatch.fnmatchcase(path, pattern) for path in paths), pattern


@pytest.fixture(scope="module")
def ci64_original_policy() -> dict[str, Callable[..., Any]]:
    """Independent native E61 functions, with original validation order intact."""
    import ast

    from tools import performance_policy as policy

    source = subprocess.check_output(
        ["git", "show", "620cbe91ae3ddd356eaf7effa7455b931882a39e:tools/performance_policy.py"],
        cwd=ROOT,
    )
    names = {"owner_hashes", "validate_assessment"}
    nodes = [
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    assert {node.name for node in nodes} == names
    for node in nodes:
        node.decorator_list = []
    namespace: dict[str, Any] = dict(vars(policy))
    body: list[ast.stmt] = list(nodes)
    exec(compile(ast.Module(body=body, type_ignores=[]), "<native-E61-policy>", "exec"), namespace)
    return {name: cast(Callable[..., Any], namespace[name]) for name in names}


@pytest.mark.parametrize(
    "source",
    [
        b"class Empty: pass\n",
        b"class Values:\n 'doc'\n value = 1\n class Inner: pass\n",
        b"class Mixed:\n value = 1\n def a(self): pass\n other = 2\n async def b(self): pass\n",
        b"class Duplicate:\n def f(self): return 1\n value = 2\n def f(self): return 3\n",
        (
            b"class Decorated:\n @staticmethod\n def a(): return 1\n"
            b" @classmethod\n async def b(cls): pass\n"
        ),
        (
            b"class Nested:\n class Child:\n  def f(self): pass\n"
            b" def g(self):\n  def local(): pass\n  return local\n"
        ),
        b"async def top(): pass\ndef other(): pass\nconstant = 2\n",
        b"class Many:\n"
        + b"".join(f" def method_{index}(self): return {index}\n".encode() for index in range(64)),
    ],
    ids=[
        "empty",
        "nonmethods",
        "interleaved",
        "duplicate-name",
        "decorated",
        "nested",
        "module",
        "many",
    ],
)
def test_ci64_owner_identity_filter_preserves_native_outputs(
    source: bytes, ci64_original_policy: dict[str, Callable[..., Any]]
) -> None:
    from tools.performance_policy import owner_hashes

    assert owner_hashes("fixture.py", source) == ci64_original_policy["owner_hashes"](
        "fixture.py", source
    )


@pytest.mark.parametrize(
    "variant",
    [
        "ordinary",
        "shared-values",
        "empty-rows",
        "unmatched-owners",
        "matched-owners",
        "late-path-error",
        "early-owner-error",
        "duplicate-paths",
        "partial-owner-coverage",
        "glob-overlap",
        "mandatory-omission",
    ],
)
def test_ci64_operation_index_matches_native_lazy_validation(
    variant: str, ci64_original_policy: dict[str, Callable[..., Any]]
) -> None:
    operation: dict[str, object] = {
        "paths": ["tests/x.py", "tests/y.py"],
        "owners": ["*"],
        "families": [],
        "mandatory": True,
        "sensitive": False,
    }
    operations: dict[str, object] = {"literal": operation}
    value, changes, mapping = _assessment(
        "tests/x.py", owner="owner", category="measured_workload", operations=("literal",)
    )
    rows = object_value(value["rows"])
    changes["tests/y.py"] = copy.deepcopy(changes["tests/x.py"])
    rows["tests/y.py"] = copy.deepcopy(rows["tests/x.py"])
    mapping = {"operations": operations, "families": {}}
    if variant == "shared-values":
        operations["second"] = operation
        for raw in rows.values():
            object_value(raw)["operations"] = ["literal", "second"]
    elif variant == "empty-rows":
        rows.clear()
        changes.clear()
        operations["unused"] = {"paths": None, "owners": None}
    elif variant == "unmatched-owners":
        operations["unused"] = {"paths": ["unmatched.py"], "owners": None}
    elif variant == "matched-owners":
        operations["bad"] = {"paths": ["tests/y.py"], "owners": None}
    elif variant == "late-path-error":
        operations["bad"] = {"paths": None, "owners": []}
    elif variant == "early-owner-error":
        operation["owners"] = ["owner", "owner"]
        operations["later"] = {"paths": None, "owners": []}
    elif variant == "duplicate-paths":
        operation["paths"] = ["tests/x.py", "tests/x.py"]
    elif variant == "partial-owner-coverage":
        operation["owners"] = ["different"]
    elif variant == "glob-overlap":
        operation["paths"] = ["tests/x.py", "tests/[xy].py", "tests/?.py"]
    elif variant == "mandatory-omission":
        object_value(rows["tests/y.py"])["operations"] = []
    value["operation_map_sha256"] = canonical_digest(mapping)

    def outcome(function: Callable[..., Any]) -> tuple[object, ...]:
        try:
            return (
                "returned",
                function(
                    value, base=BASE, changes=changes, runtime_id=BUILD, operation_map=mapping
                ),
            )
        except (ValueError, TypeError, KeyError) as error:
            return (type(error), str(error))

    assert outcome(validate_assessment) == outcome(ci64_original_policy["validate_assessment"])
    # A separate public call must prepare from the new complete map again.
    operation["owners"] = ["*"]
    operations.pop("bad", None)
    operations.pop("later", None)
    value["operation_map_sha256"] = canonical_digest(mapping)
    assert outcome(validate_assessment) == outcome(ci64_original_policy["validate_assessment"])


@pytest.mark.parametrize(
    ("pattern", "path"),
    [
        ("tests/*.py", "tests/nested/x.py"),
        ("tests/[x].py", "tests/x.py"),
        ("tests/?.py", "tests/x.py"),
        ("tests/X.py", "tests/x.py"),
        ("tests/[.py", "tests/[.py"),
        ("tests/ü.py", "tests/ü.py"),
    ],
)
def test_ci64_operation_index_preserves_case_glob_and_literal_paths(
    pattern: str, path: str, ci64_original_policy: dict[str, Callable[..., Any]]
) -> None:
    mapping: dict[str, object]
    value, changes, mapping = _assessment(
        path, category="measured_workload", operations=("candidate",)
    )
    rows = object_value(value["rows"])
    changes["tests/first.py"] = copy.deepcopy(changes[path])
    rows["tests/first.py"] = copy.deepcopy(rows[path])
    # The first inserted row exercises preparation; the second exercises lookup.
    value["rows"] = {"tests/first.py": rows["tests/first.py"], path: rows[path]}
    mapping = {
        "families": {},
        "operations": {
            "candidate": {
                "paths": ["tests/first.py", pattern],
                "owners": ["*"],
                "families": [],
                "mandatory": True,
                "sensitive": False,
            }
        },
    }
    value["operation_map_sha256"] = canonical_digest(mapping)
    expected = ci64_original_policy["validate_assessment"]
    try:
        result = expected(
            value, base=BASE, changes=changes, runtime_id=BUILD, operation_map=mapping
        )
    except ValueError as error:
        with pytest.raises(ValueError, match=str(error)):
            _validate(value, changes, mapping)
    else:
        assert _validate(value, changes, mapping) == result


def _deadly_demise_policy_predecessor(raw: bytes, proof: dict[str, object]) -> bytes:
    import hashlib

    if hashlib.sha256(raw).hexdigest() != proof["after_sha256"]:
        raise ValueError("Descriptor policy successor bytes drifted.")
    start = raw.index(b"def deadly_demise_description_smoke_operations(")
    end = raw.index(b"def d12_rule_semantics_smoke_operations(", start)
    block = raw[start:end]
    call = (
        b"            | deadly_demise_description_smoke_operations(\n"
        b"                base=base, path=path, category=category, change=changes[path]\n"
        b"            )\n"
    )
    if (
        raw.count(block) != 1
        or raw.count(call) != 1
        or hashlib.sha256(block).hexdigest() != proof["function_block_sha256"]
        or hashlib.sha256(call).hexdigest() != proof["union_call_sha256"]
    ):
        raise ValueError("Descriptor policy successor registration drifted.")
    prior = raw.replace(block, b"", 1).replace(call, b"", 1)
    if hashlib.sha256(prior).hexdigest() != proof["before_sha256"]:
        raise ValueError("Descriptor policy predecessor bytes drifted.")
    return prior


def test_deadly_demise_description_smoke_scope_is_exact() -> None:
    from tools.performance_policy import deadly_demise_description_smoke_operations

    scope = read_object(
        ROOT / "docs/performance/policy-v3/deadly-demise-description-smoke-scope.json"
    )
    base = "b9d5a54999e9d014cd823a7d2d5c654f05ba2666"
    path = "tools/generate_ability_support_matrix.py"
    change = object_value(scope["changes"])[path]
    expected = frozenset({"qualification40-exact-ded6452f144f095b"})
    assert (
        deadly_demise_description_smoke_operations(
            base=base, path=path, category="rule_semantics", change=change
        )
        == expected
    )
    for altered_base, altered_path, category in (
        ("a" * 40, path, "rule_semantics"),
        (base, "tools/ability_support_sources.py", "rule_semantics"),
        (base, path, "algorithm_or_search"),
        (base, path, "cache_policy"),
        (base, path, "serialization_or_replay_work"),
    ):
        assert not deadly_demise_description_smoke_operations(
            base=altered_base, path=altered_path, category=category, change=change
        )
    altered = copy.deepcopy(object_value(change))
    altered["after_sha256"] = "0" * 64
    assert not deadly_demise_description_smoke_operations(
        base=base, path=path, category="rule_semantics", change=altered
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-owner",
        "extra-owner",
        "file-hash",
        "operation",
        "extra-binding",
        "extra-field",
        "proof",
    ],
)
def test_deadly_demise_smoke_scope_rejects_unbounded_declarations(
    monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from tools import performance_policy as policy

    scope = read_object(
        ROOT / "docs/performance/policy-v3/deadly-demise-description-smoke-scope.json"
    )
    path = "tools/generate_ability_support_matrix.py"
    change = object_value(scope["changes"])[path]
    altered = copy.deepcopy(scope)
    bindings = object_value(altered["changes"])
    binding = object_value(bindings[path])
    owners = object_value(binding["owners"])
    if mutation == "missing-owner":
        owners.pop("_ability_support_catalog_package")
    elif mutation == "extra-owner":
        owners["unreviewed"] = {"before": "1" * 64, "after": "2" * 64}
    elif mutation == "file-hash":
        binding["after_sha256"] = "not-a-hash"
    elif mutation == "operation":
        object_value(altered["smoke_operations"])[path] = ["cache-policy"]
    elif mutation == "extra-binding":
        bindings["unreviewed.py"] = copy.deepcopy(binding)
    elif mutation == "proof":
        object_value(altered["policy_successor"])["after_sha256"] = "0" * 64
    else:
        altered["unreviewed"] = True

    def altered_scope(_selected: Path) -> dict[str, object]:
        if _selected.name == "deadly-demise-description-smoke-scope.json":
            return altered
        return read_object(_selected)

    monkeypatch.setattr(policy, "read_object", altered_scope)
    with pytest.raises(ValueError, match=r"Unexpected|Descriptor"):
        policy.deadly_demise_description_smoke_operations(
            base="b9d5a54999e9d014cd823a7d2d5c654f05ba2666",
            path=path,
            category="rule_semantics",
            change=change,
        )


def test_deadly_demise_policy_successor_preserves_exact_predecessor() -> None:
    scope = read_object(
        ROOT / "docs/performance/policy-v3/deadly-demise-description-smoke-scope.json"
    )
    proof = object_value(scope["policy_successor"])
    from tools.performance_policy import core_description_policy_predecessor

    raw = core_description_policy_predecessor((ROOT / "tools/performance_policy.py").read_bytes())
    expected = subprocess.check_output(
        ["git", "show", "b9d5a54999e9d014cd823a7d2d5c654f05ba2666:tools/performance_policy.py"],
        cwd=ROOT,
    )
    assert _deadly_demise_policy_predecessor(raw, proof) == expected
    start = raw.index(b"def deadly_demise_description_smoke_operations(")
    end = raw.index(b"def d12_rule_semantics_smoke_operations(", start)
    block = raw[start:end]
    call = (
        b"            | deadly_demise_description_smoke_operations(\n"
        b"                base=base, path=path, category=category, change=changes[path]\n"
        b"            )\n"
    )
    for changed in (
        b"",
        raw + b"\n",
        raw.replace(block, b"", 1),
        raw.replace(block, block + block, 1),
        raw.replace(call, b"", 1),
        raw.replace(call, call + call, 1),
        raw.replace(b"selected_path =", b"altered_path =", 1),
    ):
        assert changed != raw
        assert _deadly_demise_policy_predecessor(raw, proof) == expected
        with pytest.raises(ValueError, match="Descriptor policy"):
            _deadly_demise_policy_predecessor(changed, proof)
        assert _deadly_demise_policy_predecessor(raw, proof) == expected


def test_deadly_demise_scope_keeps_mandatory_mapping_and_detailed_categories() -> None:
    path = "tools/generate_ability_support_matrix.py"
    scope = read_object(
        ROOT / "docs/performance/policy-v3/deadly-demise-description-smoke-scope.json"
    )
    operation = "qualification40-exact-ded6452f144f095b"
    assessment, changes, mapping = _assessment(
        path,
        owner="_ability_support_catalog_package",
        category="rule_semantics",
        operations=(operation,),
    )
    base = "b9d5a54999e9d014cd823a7d2d5c654f05ba2666"
    changes[path] = object_value(scope["changes"])[path]
    assessment["base"] = base
    assert (
        validate_assessment(
            assessment, base=base, changes=changes, runtime_id=BUILD, operation_map=mapping
        )
        == set()
    )
    rows = object_value(assessment["rows"])
    row = object_value(rows[path])
    row["operations"] = []
    with pytest.raises(ValueError, match="operation"):
        validate_assessment(
            assessment, base=base, changes=changes, runtime_id=BUILD, operation_map=mapping
        )
    row["operations"] = [operation]
    for category in ("algorithm_or_search", "cache_policy", "serialization_or_replay_work"):
        row["category"] = category
        with pytest.raises(ValueError, match="Missing required detailed comparisons"):
            validate_assessment(
                assessment, base=base, changes=changes, runtime_id=BUILD, operation_map=mapping
            )


def test_core_description_smoke_scope_and_policy_successor_are_exact() -> None:
    from tools.performance_policy import (
        core_description_policy_predecessor,
        core_description_smoke_operations,
    )

    scope = read_object(ROOT / "docs/performance/policy-v3/core-description-smoke-scope.json")
    base = "b27c5d4e5f75dd7f89353a968a88d1b24b2681a4"
    path = "tools/generate_ability_support_matrix.py"
    change = object_value(scope["changes"])[path]
    assert core_description_smoke_operations(
        base=base, path=path, category="rule_semantics", change=change
    ) == frozenset({"qualification40-exact-ded6452f144f095b"})
    for altered_base, altered_path, category in (
        ("a" * 40, path, "rule_semantics"),
        (base, "tools/ability_support_sources.py", "rule_semantics"),
        (base, path, "algorithm_or_search"),
        (base, path, "cache_policy"),
        (base, path, "serialization_or_replay_work"),
    ):
        assert not core_description_smoke_operations(
            base=altered_base, path=altered_path, category=category, change=change
        )
    altered = copy.deepcopy(object_value(change))
    altered["after_sha256"] = "0" * 64
    assert not core_description_smoke_operations(
        base=base, path=path, category="rule_semantics", change=altered
    )
    raw = private_randomness_policy_predecessor((ROOT / "tools/performance_policy.py").read_bytes())
    predecessor = subprocess.check_output(
        ["git", "show", base + ":tools/performance_policy.py"], cwd=ROOT
    )
    assert core_description_policy_predecessor(raw) == predecessor
    for changed in (b"", raw + b"\n", raw.replace(b"category !=", b"category ==", 1)):
        with pytest.raises(ValueError, match="Core description policy"):
            core_description_policy_predecessor(changed)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-owner",
        "extra-owner",
        "file-hash",
        "operation",
        "extra-binding",
        "extra-field",
        "proof",
    ],
)
def test_core_description_smoke_scope_rejects_unbounded_declarations(
    monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from tools import performance_policy as policy

    scope = read_object(ROOT / "docs/performance/policy-v3/core-description-smoke-scope.json")
    path = "tools/generate_ability_support_matrix.py"
    change = object_value(scope["changes"])[path]
    altered = copy.deepcopy(scope)
    bindings = object_value(altered["changes"])
    binding = object_value(bindings[path])
    owners = object_value(binding["owners"])
    if mutation == "missing-owner":
        owners.pop("_ability_support_catalog_package")
    elif mutation == "extra-owner":
        owners["unreviewed"] = {"before": "1" * 64, "after": "2" * 64}
    elif mutation == "file-hash":
        binding["after_sha256"] = "not-a-hash"
    elif mutation == "operation":
        object_value(altered["smoke_operations"])[path] = ["cache-policy"]
    elif mutation == "extra-binding":
        bindings["unreviewed.py"] = copy.deepcopy(binding)
    elif mutation == "proof":
        object_value(altered["policy_successor"])["after_sha256"] = "0" * 64
    else:
        altered["unreviewed"] = True

    def altered_scope(_selected: Path) -> dict[str, object]:
        return altered

    monkeypatch.setattr(policy, "read_object", altered_scope)
    with pytest.raises(ValueError, match=r"Unexpected|Core description"):
        policy.core_description_smoke_operations(
            base="b27c5d4e5f75dd7f89353a968a88d1b24b2681a4",
            path=path,
            category="rule_semantics",
            change=change,
        )


def test_whispering_web_smoke_scope_and_predecessor_are_exact() -> None:
    from tools import performance_policy as policy

    scope = read_object(ROOT / "docs/performance/policy-v3/whispering-web-smoke-scope.json")
    base = "3aadf2721f23381cb57088f63ad8e79d19599cbd"
    bindings = object_value(scope["changes"])
    operations = object_value(scope["smoke_operations"])
    for path, change in bindings.items():
        expected = operations[path]
        assert isinstance(expected, list)
        assert all(isinstance(operation, str) for operation in cast(list[object], expected))
        assert policy.whispering_web_smoke_operations(
            base=base, path=path, category="rule_semantics", change=change
        ) == frozenset(cast(list[str], expected))
        for changed_base, changed_path, category in (
            ("a" * 40, path, "rule_semantics"),
            (base, "tools/unreviewed.py", "rule_semantics"),
            (base, path, "algorithm_or_search"),
            (base, path, "cache_policy"),
            (base, path, "serialization_or_replay_work"),
        ):
            assert not policy.whispering_web_smoke_operations(
                base=changed_base, path=changed_path, category=category, change=change
            )
        for part in ("file", "owner"):
            changed = copy.deepcopy(object_value(change))
            if part == "file":
                changed["after_sha256"] = "0" * 64
            else:
                owners = object_value(changed["owners"])
                object_value(next(iter(owners.values())))["after"] = "0" * 64
            assert not policy.whispering_web_smoke_operations(
                base=base, path=path, category="rule_semantics", change=changed
            )
    raw = private_randomness_policy_predecessor((ROOT / "tools/performance_policy.py").read_bytes())
    prior = subprocess.check_output(
        ["git", "show", base + ":tools/performance_policy.py"], cwd=ROOT
    )
    assert policy.whispering_web_policy_predecessor(raw) == prior
    assert policy.whispering_web_policy_predecessor(prior) == prior
    for altered_raw in (b"", raw + b"\n", raw.replace(b"category !=", b"category ==", 1)):
        with pytest.raises(ValueError, match="Whispering Web"):
            policy.whispering_web_policy_predecessor(altered_raw)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-owner",
        "extra-owner",
        "file-hash",
        "owner-hash",
        "existing-owner-null",
        "new-owner-predecessor",
        "operation",
        "extra-binding",
        "extra-field",
        "proof-after",
        "proof-before",
        "proof-block",
        "proof-call",
        "proof-predecessor",
        "proof-field",
    ],
)
def test_whispering_web_smoke_scope_rejects_unbounded_declarations(
    monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    from tools import performance_policy as policy

    scope = read_object(ROOT / "docs/performance/policy-v3/whispering-web-smoke-scope.json")
    path = "src/warhammer40k_core/engine/attack_completion_triggers.py"
    change = object_value(scope["changes"])[path]
    altered = copy.deepcopy(scope)
    bindings = object_value(altered["changes"])
    binding = object_value(bindings[path])
    owners = object_value(binding["owners"])
    proof = object_value(altered["policy_successor"])
    if mutation == "missing-owner":
        owners.pop("observe_attack_completion")
    elif mutation == "extra-owner":
        owners["unreviewed"] = {"before": "1" * 64, "after": "2" * 64}
    elif mutation == "file-hash":
        binding["after_sha256"] = "not-a-hash"
    elif mutation == "owner-hash":
        object_value(owners["observe_attack_completion"])["after"] = "not-a-hash"
    elif mutation == "existing-owner-null":
        object_value(owners["observe_attack_completion"])["before"] = None
    elif mutation == "new-owner-predecessor":
        object_value(owners["_model_context_for_trigger"])["before"] = "0" * 64
    elif mutation == "operation":
        object_value(altered["smoke_operations"])[path] = ["cache-policy"]
    elif mutation == "extra-binding":
        bindings["unreviewed.py"] = copy.deepcopy(binding)
    elif mutation.startswith("proof-"):
        key = {
            "proof-after": "after_sha256",
            "proof-before": "before_sha256",
            "proof-block": "function_block_sha256",
            "proof-call": "union_call_sha256",
            "proof-predecessor": "predecessor_call_sha256",
            "proof-field": "unreviewed",
        }[mutation]
        proof[key] = "0" * 64
    else:
        altered["unreviewed"] = True

    def altered_scope(_selected: Path) -> dict[str, object]:
        return altered

    monkeypatch.setattr(policy, "read_object", altered_scope)
    with pytest.raises(ValueError, match=r"Unexpected|Whispering Web"):
        policy.whispering_web_smoke_operations(
            base="3aadf2721f23381cb57088f63ad8e79d19599cbd",
            path=path,
            category="rule_semantics",
            change=change,
        )


def test_milli_inch_map_retains_every_existing_sensitive_operation() -> None:
    """Retain old obligations while allowing separately reviewed additive mappings."""
    prior = object_value(
        json.loads(
            subprocess.check_output(
                ["git", "show", "22f3fde616758008100bdf37d87edd671ed90d9a:" + MAP], cwd=ROOT
            )
        )
    )
    current = read_object(ROOT / MAP)
    operations = object_value(current["operations"])
    for name, paths in {
        "milli-inch-test-admission": [
            "scripts/behavioral_selection_members.py",
            "scripts/milli_inch_test_admission.py",
            "data/source_audits/ci64_provenance_v1/milli-inch-test-addition-v1.json",
            "tests/code_quality/test_ci_performance_gates.py",
        ],
        "milli-inch-arithmetic-regressions": ["tests/rules/section01/test_milli_inch.py"],
    }.items():
        assert operations[name] == {
            "paths": paths,
            "owners": ["*"],
            "families": [],
            "sensitive": False,
            "mandatory": True,
        }
    scope = object_value(operations["scoped-shard-allocation"])
    assert "scripts/milli_inch_shard_admission.py" in set(cast(list[str], scope["paths"]))
    # Historical milli-inch calibration blobs and their blob-pinning quality module
    # were owner-retired with the shard-calibration chain; keep only live selectors.
    assert {
        "tests/code_quality/test_milli_inch_shard_admission.py",
        "ci/test_shards/milli-inch-covered-baseline.json",
        "ci/test_shards/milli-inch-covered-evidence.json",
        "ci/test_shards/milli-inch-derived-assignment.json",
    }.isdisjoint(set(cast(list[str], scope["paths"])))
    retired_shard_selectors = {
        path
        for path in subprocess.check_output(
            [
                "git",
                "diff",
                "--name-only",
                "--diff-filter=D",
                "22f3fde616758008100bdf37d87edd671ed90d9a",
                "HEAD",
                "--",
                "ci/test_shards/",
                "tests/code_quality/",
            ],
            cwd=ROOT,
            text=True,
        ).splitlines()
        if not (ROOT / path).exists()
    }
    for name, old in object_value(prior["operations"]).items():
        previous = object_value(old)
        if previous["sensitive"] is True or previous["mandatory"] is True:
            retained = object_value(operations[name])
            for field in ("paths", "owners", "families"):
                expected = set(cast(list[str], previous[field]))
                if field == "paths":
                    expected -= retired_shard_selectors
                    expected = {
                        path
                        for path in expected
                        if not (
                            path.startswith("ci/test_shards/")
                            and any(character in path for character in "*?[")
                            and not any(ROOT.glob(path))
                        )
                    }
                assert expected <= set(cast(list[str], retained[field]))
            for field in ("sensitive", "mandatory"):
                if previous[field] is True:
                    assert retained[field] is True


def test_milli_inch_arithmetic_keeps_sensitive_geometry_comparison_obligations() -> None:
    value, changes, mapping = _assessment(
        "src/warhammer40k_core/geometry/milli_inch.py",
        owner="inches_to_ticks",
        category="rule_semantics",
        operations=("geometry-search",),
    )
    with pytest.raises(ValueError, match="Missing required detailed comparisons"):
        _validate(value, changes, mapping)
    row = object_value(object_value(value["rows"])[next(iter(changes))])
    row["selected_families"] = ["visibility", "movement", "setup"]
    value["comparisons"] = {
        name: f"docs/performance/current/{name}.json"
        for name in ("visibility", "movement", "setup")
    }
    assert _validate(value, changes, mapping) == {"visibility", "movement", "setup"}


def test_fools_flight_scope_preserves_dark_pact_policy_and_rejects_drift() -> None:
    from tools import performance_fools_flight as flight

    scope = read_object(ROOT / flight.SCOPE)
    change = object_value(scope["change"])
    assert flight.fools_flight_smoke_operations(
        base=flight.BASE, path=flight.PATH, category="rule_semantics", change=change
    ) == {"order135-visibility-hot-consumers"}
    assert not flight.fools_flight_smoke_operations(
        base=flight.BASE,
        path=flight.PATH,
        category="rule_semantics",
        change={**change, "owners": {}},
    )
    policy = "tools/performance_policy.py"
    retained = subprocess.check_output(["git", "show", f"{flight.BASE}:{policy}"], cwd=ROOT)
    assert flight.fools_flight_policy_predecessor((ROOT / policy).read_bytes()) == retained


def test_history_loads_original_policy_blob_without_using_live_validator_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools import performance_policy
    from tools.performance_paid_fall_back import (
        _RETAINED_POLICY_BLOB,  # pyright: ignore[reportPrivateUsage]
        paid_fall_back_policy_predecessor,
    )

    root = Path(__file__).resolve().parents[2]
    git = performance_policy.git
    historical = git(root, "cat-file", "blob", _RETAINED_POLICY_BLOB)
    committed = git(root, "show", "HEAD:tools/performance_policy.py")
    retained_after = sha256(historical).hexdigest()
    assert retained_after == "2423f8e097d903b1c0b79561b3ec3b8c1b43759923f1d4f22388e6be1191083d"
    original_predecessor = paid_fall_back_policy_predecessor(historical)
    assert paid_fall_back_policy_predecessor(committed) == original_predecessor
    with pytest.raises(ValueError, match="policy successor drifted"):
        paid_fall_back_policy_predecessor(committed + b"# uncommitted drift\n")

    future_committed = committed + b"# later reviewed policy change\n"

    def retained_input(checkout: Path, *args: str) -> bytes:
        if args == ("show", "HEAD:tools/performance_policy.py"):
            return future_committed
        return git(checkout, *args)

    monkeypatch.setattr(performance_policy, "git", retained_input)
    assert paid_fall_back_policy_predecessor(future_committed) == original_predecessor

    def substituted_blob(checkout: Path, *args: str) -> bytes:
        if args == ("cat-file", "blob", _RETAINED_POLICY_BLOB):
            return historical + b"# substitute must fail authentication\n"
        return retained_input(checkout, *args)

    monkeypatch.setattr(performance_policy, "git", substituted_blob)
    with pytest.raises(ValueError, match="policy successor drifted"):
        paid_fall_back_policy_predecessor(future_committed)


HOOKS = ("move-a", "move-b")


def _arm(audit: dict[str, JsonValue]) -> tuple[dict[str, object], dict[str, object]]:
    lifecycle: dict[str, object] = {
        "runtime_content_audit": audit,
        "decisions": {"event_log": []},
        "state": {"battle_round": 5, "effects": {"runtime_content_audit": ["gameplay-field"]}},
    }
    origin: dict[str, object] = {
        "runtime_content_audit": audit,
        "decisions": {"event_log": []},
        "state": {"battle_round": 0},
    }
    checkpoint: dict[str, object] = {
        "lifecycle": lifecycle,
        "initial_replay_lifecycle": origin,
        "replay_artifact": {
            "initial_lifecycle": dict(origin),
            "decision_records": [{"id": "decision-1", "result": "accept"}],
            "event_records": [{"id": "event-1", "damage": 1}],
        },
        "rng_state": {"state": 0},
    }
    terminal: dict[str, object] = {
        "result": {"score": [0, 8]},
        "viewers": {
            "player-a": {"view": {"units": ["unit-a"]}, "events": [{"id": "event-1"}]},
            "player-b": {"view": {"units": ["unit-b"]}, "events": [{"id": "event-1"}]},
        },
    }
    _seal(checkpoint)
    return checkpoint, terminal


def _seal(checkpoint: dict[str, object]) -> None:
    checkpoint["lifecycle_hash"] = sha256(
        canonical_json(checkpoint["lifecycle"]).encode()
    ).hexdigest()
    checkpoint["event_log_hash"] = sha256(
        canonical_json(
            object_value(object_value(checkpoint["lifecycle"])["decisions"])["event_log"]
        ).encode()
    ).hexdigest()
    checkpoint.pop("content_hash", None)
    checkpoint["content_hash"] = sha256(canonical_json(checkpoint).encode()).hexdigest()


def _audit(package: str, hooks: tuple[str, ...] = HOOKS) -> dict[str, JsonValue]:
    return {"packages": [package], "move_completion_rule_hook_ids": list(hooks)}


def _replace(root: dict[str, object], path: str, value: object) -> None:
    owner: object = root
    *parts, field = path.split(".")
    for part in parts:
        owner = (
            cast(list[object], owner)[int(part)] if part.isdecimal() else object_value(owner)[part]
        )
    object_value(owner)[field] = value


def test_registered_gameplay_allows_exact_per_arm_provenance() -> None:
    before, after = _audit("old"), _audit("new")
    left, right = _arm(before), _arm(after)
    assert left[0]["content_hash"] != right[0]["content_hash"]
    assert require_matching_gameplay(
        gameplay_evidence(
            *left, expected_audit=canonical_digest(before), moves=NativeMoves(_bindings(HOOKS), ())
        ),
        gameplay_evidence(
            *right, expected_audit=canonical_digest(after), moves=NativeMoves(_bindings(HOOKS), ())
        ),
    )


@pytest.mark.parametrize(
    "path",
    [
        "lifecycle.runtime_content_audit",
        "initial_replay_lifecycle.runtime_content_audit",
        "replay_artifact.initial_lifecycle.runtime_content_audit",
    ],
)
def test_registered_gameplay_rejects_unexpected_provenance(path: str) -> None:
    audit = _audit("known")
    checkpoint, terminal = _arm(audit)
    _replace(checkpoint, path, {"packages": ["unknown"]})
    _seal(checkpoint)
    with pytest.raises(ValueError, match=r"runtime_content_audit differs|replay origin differs"):
        gameplay_evidence(
            checkpoint,
            terminal,
            expected_audit=canonical_digest(audit),
            moves=NativeMoves(_bindings(HOOKS), ()),
        )


@pytest.mark.parametrize(
    ("container", "path", "value", "match"),
    [
        ("checkpoint", "lifecycle.state.battle_round", 4, r"lifecycle.state.battle_round"),
        (
            "checkpoint",
            "lifecycle.state.effects.runtime_content_audit",
            ["substantive"],
            r"state.effects.runtime_content_audit",
        ),
        (
            "checkpoint",
            "replay_artifact.decision_records.0.result",
            "decline",
            r"decision_records\[0\].result",
        ),
        ("checkpoint", "replay_artifact.event_records.0.damage", 2, r"event_records\[0\].damage"),
        ("checkpoint", "rng_state.state", 1, r"rng_state.state"),
        ("terminal", "result.score", [8, 0], r"terminal.result.score"),
        ("terminal", "viewers.player-a.view.units", ["other"], r"player-a.view.units"),
        ("terminal", "viewers.player-b.events.0.id", "event-2", r"player-b.events\[0\].id"),
    ],
)
def test_registered_gameplay_rejects_nonprovenance_drift(
    container: str, path: str, value: object, match: str
) -> None:
    before, after = _audit("old"), _audit("new")
    unchanged = gameplay_evidence(
        *_arm(before),
        expected_audit=canonical_digest(before),
        moves=NativeMoves(_bindings(HOOKS), ()),
    )
    checkpoint, terminal = _arm(after)
    _replace({"checkpoint": checkpoint, "terminal": terminal}, f"{container}.{path}", value)
    _seal(checkpoint)
    changed = gameplay_evidence(
        checkpoint,
        terminal,
        expected_audit=canonical_digest(after),
        moves=NativeMoves(_bindings(HOOKS), ()),
    )
    with pytest.raises(ValueError, match=match):
        require_matching_gameplay(unchanged, changed)


def test_registered_gameplay_requires_the_unprojected_checkpoint_hash() -> None:
    audit = _audit("known")
    checkpoint, terminal = _arm(audit)
    _replace(checkpoint, "lifecycle.state.battle_round", 4)
    with pytest.raises(ValueError, match="checkpoint lifecycle_hash drifted"):
        gameplay_evidence(
            checkpoint,
            terminal,
            expected_audit=canonical_digest(audit),
            moves=NativeMoves(_bindings(HOOKS), ()),
        )


def _receipt(base: str, head: str, comparator: str) -> dict[str, object]:
    from tools.performance_cavalcade_comparison import SCHEMA

    report: dict[str, object] = {}
    for side, revision, audit in (("base", base, "b" * 64), ("head", head, "c" * 64)):
        pin = {"revision": revision, "runtime_content_audit_sha256": audit}
        report[side] = {
            "terminal_comparison": {
                "comparator_sha256": comparator,
                "expected": pin,
                "verified": {
                    **pin,
                    "schema": SCHEMA,
                    "full_checkpoint_sha256": "d" * 64,
                    "lifecycle_sha256": "e" * 64,
                    "gameplay_sha256": "a" * 64,
                    "raw_event_log_sha256": "f" * 64,
                    "move_rule_hook_ids": list(HOOKS),
                    "native_restore_and_replay_exact": True,
                },
            },
            "completed": True,
        }
    return report


@pytest.fixture
def cavalcade_receipt(
    tmp_path: Path,
) -> tuple[str, str, str, dict[str, object], dict[str, object]]:
    from tools.performance_cavalcade_comparison import (
        COMPARATOR,
        COMPARATOR_POLICY,
        FAMILY,
        REGISTRATION,
    )
    from tools.performance_policy import MAP, digest, git

    def commit(label: str) -> str:
        git(tmp_path, "add", ".")
        git(
            tmp_path,
            "-c",
            "user.name=Cavalcade Test",
            "-c",
            "user.email=fixture@example.test",
            "commit",
            "--quiet",
            "-m",
            label,
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    git(tmp_path, "init", "--quiet")
    map_path = tmp_path / MAP
    map_path.parent.mkdir(parents=True)
    map_path.write_text(json.dumps({"families": {}}), encoding="utf-8")
    legacy_base = commit("Legacy registration")
    comparator = tmp_path / COMPARATOR
    comparator.parent.mkdir()
    comparator.write_bytes(b"# exact comparator\\n")
    policy = tmp_path / COMPARATOR_POLICY
    policy.parent.mkdir()
    policy.write_bytes(b"# exact comparator policy\\n")
    fixture = tmp_path / "scripts/fixtures/cavalcade_full_game_v1.json"
    fixture.parent.mkdir()
    fixture.write_text(json.dumps({"expected": {"event_log_sha256": "f" * 64}}), encoding="utf-8")
    spec: dict[str, object] = {
        "terminal_comparison": REGISTRATION,
        "registered_full_game_fixture": "scripts/fixtures/cavalcade_full_game_v1.json",
        "driver": "scripts/measure_cavalcade_full_game.py",
        "workload_id": "cavalcade-v995-setup-to-complete-v1",
    }
    map_path.write_text(json.dumps({"families": {FAMILY: spec}}), encoding="utf-8")
    base = commit("Register comparator")
    runtime = tmp_path / "src" / "runtime.py"
    runtime.parent.mkdir()
    runtime.write_bytes(b"# measured runtime\n")
    head = commit("Measured runtime")

    report = _receipt(base, head, digest(comparator.read_bytes()))
    return legacy_base, base, head, spec, report


def test_policy_reuses_legacy_budget_only_after_registered_proof(
    tmp_path: Path, cavalcade_receipt: tuple[str, str, str, dict[str, object], dict[str, object]]
) -> None:
    from tools.performance_cavalcade_comparison import COMPARATOR_POLICY, budget_report

    legacy_base, base, _, spec, report = cavalcade_receipt
    legacy: dict[str, object] = {"base": {"completed": True}, "head": {"completed": True}}
    assert budget_report(tmp_path, legacy, base=legacy_base, specification=spec) == legacy
    assert budget_report(tmp_path, report, base=base, specification=spec) == legacy
    with pytest.raises(ValueError, match="registered on the comparison base"):
        budget_report(tmp_path, report, base=legacy_base, specification=spec)
    with pytest.raises(ValueError, match="terminal proof is required"):
        budget_report(tmp_path, legacy, base=base, specification=spec)

    with pytest.raises(ValueError, match="registered Cavalcade workload changed"):
        budget_report(tmp_path, report, base=base, specification={**spec, "driver": None})

    drifted = copy.deepcopy(report)
    arm = object_value(object_value(drifted["head"])["terminal_comparison"])
    object_value(arm["verified"])["gameplay_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="matching gameplay on exact revisions"):
        budget_report(tmp_path, drifted, base=base, specification=spec)

    before = object_value(object_value(report["base"])["terminal_comparison"])
    object_value(before["verified"])["raw_event_log_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="base event hash differs"):
        budget_report(tmp_path, report, base=base, specification=spec)
    object_value(before["verified"])["raw_event_log_sha256"] = "f" * 64

    policy = tmp_path / COMPARATOR_POLICY
    policy.write_bytes(b"# changed comparator policy\\n")
    with pytest.raises(ValueError, match="comparator differs"):
        budget_report(tmp_path, report, base=base, specification=spec)
    policy.write_bytes(b"# exact comparator policy\\n")

    (tmp_path / "src/unexpected.py").write_bytes(b"# unmeasured input\n")
    with pytest.raises(ValueError, match="predates measurement input changes"):
        budget_report(tmp_path, report, base=base, specification=spec)


@pytest.mark.parametrize(
    ("variant", "failure"),
    [
        ("valid", ""),
        ("pull_request", "genuine GitHub main push"),
        ("other_ref", "genuine GitHub main push"),
        ("wrong_repository", "exact main push and checkout"),
        ("wrong_base", "exact main push and checkout"),
        ("wrong_landed", "exact main push and checkout"),
        ("full_and_draft", ""),
        ("draft_and_full", ""),
        ("draft_only", "one full"),
        ("two_full", "one full"),
        ("two_drafts", "one full"),
        ("incomplete_runs", "run inventory"),
        ("duplicate_run", "duplicate PR"),
        ("wrong_draft_head", "authenticate the exact PR head"),
        ("wrong_draft_checkout", "different quality checkouts"),
        ("missing_shard", "behavioral evidence"),
        ("extra_shard", "behavioral evidence"),
        ("old_count", "behavioral evidence"),
        ("failed_added", "behavioral evidence"),
        ("failed_shard", "behavioral evidence"),
        ("missing_gate", "behavioral evidence"),
        ("failed_gate", "behavioral evidence"),
        ("duplicate_job", "duplicate job"),
        ("wrong_attempt", "authenticate the CI job"),
        ("wrong_job_head", "authenticate the CI job"),
        ("unknown_draft", "behavioral evidence"),
        ("partial_jobs", "job inventory"),
        ("direct_push", "one merged PR"),
        ("ambiguous_pr", "one merged PR"),
        ("wrong_pr_base", "landed commit and push base"),
        ("wrong_pr_repository", "landed commit and push base"),
        ("wrong_pr_head", "commit has unexpected parents"),
        ("wrong_run_head", "authenticate the exact PR head"),
        ("failed_run", "authenticate the exact PR head"),
        ("no_artifact", "one exact quality checkout"),
        ("ambiguous_artifact", "one exact quality checkout"),
        ("wrong_artifact_run", "authenticate the PR CI attempt"),
        ("wrong_tree", "tested merge and landed squash trees differ"),
        ("missing_object", "returned non-zero exit status"),
        ("unrelated_measured", "returned non-zero exit status"),
        ("input_drift", "predates measurement input changes"),
    ],
)
def test_policy_requires_authenticated_exact_squash_handoff(
    tmp_path: Path,
    cavalcade_receipt: tuple[str, str, str, dict[str, object], dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
    variant: str,
    failure: str,
) -> None:
    from tools import performance_cavalcade_comparison as comparison
    from tools.performance_policy import git

    _, base, measured, spec, receipt = cavalcade_receipt
    repo = {"id": 71, "full_name": "fixture/repository"}

    def commit(tree: str, label: str, *parents: str) -> str:
        ancestry = [arg for parent in parents for arg in ("-p", parent)]
        return (
            git(
                tmp_path,
                "-c",
                "user.name=Cavalcade Test",
                "-c",
                "user.email=fixture@example.test",
                "commit-tree",
                tree,
                *ancestry,
                "-m",
                label,
            )
            .decode()
            .strip()
        )

    tree = git(tmp_path, "rev-parse", f"{measured}^{{tree}}").decode().strip()
    base_tree = git(tmp_path, "rev-parse", f"{base}^{{tree}}").decode().strip()
    unrelated = commit(tree, "Unrelated same-tree commit", base)
    pr_head = commit(tree, "Publish measured receipt", measured)
    tested_tree = base_tree if variant == "wrong_tree" else tree
    tested = commit(tested_tree, "GitHub PR checkout", base, pr_head)
    landed = commit(tree, "GitHub squash", base)
    git(tmp_path, "checkout", "--quiet", "--detach", landed)
    git(tmp_path, "remote", "add", "origin", f"https://github.com/{repo['full_name']}")
    with pytest.raises(subprocess.CalledProcessError):
        git(tmp_path, "merge-base", "--is-ancestor", measured, landed)
    monkeypatch.delenv("PERFORMANCE_SQUASH_TOKEN", raising=False)
    with pytest.raises(subprocess.CalledProcessError):
        comparison.budget_report(tmp_path, receipt, base=base, specification=spec)

    event_path = tmp_path.parent / f"{tmp_path.name}-event.json"
    event = {
        "repository": {**repo, "id": 72} if variant == "wrong_repository" else repo,
        "ref": "refs/heads/main",
        "before": unrelated if variant == "wrong_base" else base,
        "after": unrelated if variant == "wrong_landed" else landed,
        "created": False,
        "deleted": False,
        "forced": False,
    }
    event_path.write_text(json.dumps(event), encoding="utf-8")
    environment = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": str(repo["full_name"]),
        "GITHUB_REPOSITORY_ID": str(repo["id"]),
        "GITHUB_EVENT_NAME": "pull_request" if variant == "pull_request" else "push",
        "GITHUB_REF": "refs/heads/topic" if variant == "other_ref" else "refs/heads/main",
        "GITHUB_SHA": landed,
        "GITHUB_EVENT_PATH": str(event_path),
        "PERFORMANCE_SQUASH_TOKEN": "fixture-token",
    }
    for key, value in environment.items():
        monkeypatch.setenv(key, value)

    actual_pr_head = unrelated if variant == "wrong_pr_head" else pr_head
    pr = {
        "state": "closed",
        "merged_at": "2026-12-01T00:00:00Z",
        "merge_commit_sha": landed,
        "base": {
            "repo": {**repo, "id": 72} if variant == "wrong_pr_repository" else repo,
            "ref": "main",
            "sha": unrelated if variant == "wrong_pr_base" else base,
        },
        "head": {"repo": repo, "sha": actual_pr_head},
    }
    run = {
        "id": 84,
        "path": ".github/workflows/ci.yml",
        "event": "pull_request",
        "head_sha": unrelated if variant == "wrong_run_head" else actual_pr_head,
        "status": "completed",
        "conclusion": "failure" if variant == "failed_run" else "success",
        "repository": repo,
        "head_repository": repo,
        "run_attempt": 2,
    }
    witness = "f" * 40 if variant == "missing_object" else tested
    artifact = {
        "name": f"quality-71-84-2-{witness}-2",
        "expired": False,
        "workflow_run": {
            "id": 85 if variant == "wrong_artifact_run" else 84,
            "repository_id": 71,
            "head_repository_id": 71,
            "head_sha": actual_pr_head,
        },
    }
    artifact_rows = [artifact] * {"no_artifact": 0, "ambiguous_artifact": 2}.get(variant, 1)
    prefix = f"/repos/{repo['full_name']}"
    draft_run = dict(
        run, id=85, head_sha=unrelated if variant == "wrong_draft_head" else actual_pr_head
    )
    paired = variant in {
        "full_and_draft",
        "draft_and_full",
        "two_full",
        "two_drafts",
        "duplicate_run",
        "wrong_draft_head",
        "wrong_draft_checkout",
        "unknown_draft",
    }
    runs = [run, draft_run] if paired else [run]
    if variant == "draft_and_full":
        runs.reverse()
    if variant == "duplicate_run":
        runs[1] = run
    draft_tree = unrelated if variant == "wrong_draft_checkout" else witness
    routes: dict[str, object] = {
        f"{prefix}/commits/{landed}/pulls?per_page=2": (
            [pr] * {"direct_push": 0, "ambiguous_pr": 2}.get(variant, 1)
        ),
        f"{prefix}/actions/workflows/ci.yml/runs?event=pull_request&head_sha={actual_pr_head}"
        "&status=success&per_page=2": {
            "total_count": 2 if variant == "incomplete_runs" else len(runs),
            "workflow_runs": runs,
        },
        f"{prefix}/actions/runs/84/artifacts?per_page=100": {
            "total_count": len(artifact_rows),
            "artifacts": artifact_rows,
        },
        f"{prefix}/actions/runs/85/artifacts?per_page=100": {
            "total_count": 1,
            "artifacts": [
                {
                    "name": f"quality-71-85-2-{draft_tree}-2",
                    "expired": False,
                    "workflow_run": {
                        "id": 85,
                        "repository_id": 71,
                        "head_repository_id": 71,
                        "head_sha": actual_pr_head,
                    },
                }
            ],
        },
    }
    for run_id in (84, 85):
        draft = variant in {"draft_only", "two_drafts"} or (run_id == 85 and variant != "two_full")
        names = (
            ["behavior-shard-${{ matrix.shard_id }}"]
            if draft
            else [f"behavior-shard-{index}" for index in range(1, 17)]
        )
        if variant == "extra_shard":
            names.append("behavior-shard-17")
        if variant == "old_count":
            names = names[:12]
        if variant == "missing_shard" or (draft and variant == "unknown_draft"):
            names.pop()
        if variant != "missing_gate":
            names.append("coverage-gate")
        if variant == "duplicate_job":
            names.append("coverage-gate")
        jobs = [
            {
                "id": run_id * 100 + i,
                "name": name,
                "run_id": run_id,
                "head_sha": unrelated if variant == "wrong_job_head" else actual_pr_head,
                "run_attempt": 1 if variant == "wrong_attempt" else 2,
                "status": "completed",
                "conclusion": "skipped" if draft else "success",
            }
            for i, name in enumerate(names)
        ]
        if variant == "failed_added" and not draft:
            jobs[15]["conclusion"] = "failure"
        if variant in {"failed_shard", "failed_gate"}:
            jobs[0 if variant == "failed_shard" else -1]["conclusion"] = "failure"
        routes[f"{prefix}/actions/runs/{run_id}/jobs?per_page=100"] = {
            "total_count": len(jobs) + int(variant == "partial_jobs"),
            "jobs": jobs,
        }

    def response(path: str, token: str) -> object:
        assert token == "fixture-token"
        return routes[path]

    def without_network(root: Path, *args: str) -> bytes:
        if args[0] == "fetch":
            assert args[1:] == ("--no-tags", "--no-recurse-submodules", "origin", "f" * 40)
            raise subprocess.CalledProcessError(1, ["git", *args])
        return git(root, *args)

    monkeypatch.setattr(comparison, "_github_object", response)
    monkeypatch.setattr(comparison, "git", without_network)
    if variant == "unrelated_measured":
        comparator = tmp_path / comparison.COMPARATOR
        receipt = _receipt(base, unrelated, sha256(comparator.read_bytes()).hexdigest())
    if variant == "input_drift":
        (tmp_path / "src/runtime.py").write_bytes(b"# modified after measurement\n")

    if not failure:
        expected = {"base": {"completed": True}, "head": {"completed": True}}
        actual = comparison.budget_report(tmp_path, receipt, base=base, specification=spec)
        assert actual == expected
    else:
        with pytest.raises((ValueError, subprocess.CalledProcessError), match=failure):
            comparison.budget_report(tmp_path, receipt, base=base, specification=spec)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("runtime_content_audit_sha256", "f" * 64),
        ("native_restore_and_replay_exact", False),
        ("revision", "f" * 40),
    ],
)
def test_policy_rejects_invalid_terminal_proof(field: str, value: object) -> None:
    from tools.performance_cavalcade_comparison import (
        _terminal_proof,  # pyright: ignore[reportPrivateUsage]
    )

    base, head, tool_digest = "1" * 40, "2" * 40, "3" * 64
    report = _receipt(base, head, tool_digest)
    proof = object_value(object_value(report["head"])["terminal_comparison"])
    assert _terminal_proof(proof, tool_digest, trace={}) == (head, "a" * 64, HOOKS, "f" * 64)
    object_value(proof["verified"])[field] = value
    with pytest.raises(ValueError, match="terminal evidence disagrees"):
        _terminal_proof(proof, tool_digest, trace={})


def _bindings(hooks: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    return tuple((hook, "rule-" + hook) for hook in hooks)


def _observation(participants: list[object], active: tuple[str, ...]) -> dict[str, object]:
    return {
        "event_id": "event-3",
        "event_type": "move_rule_candidates_observed",
        "payload": {
            "game_id": "game-1",
            "trigger_event_id": "event-1",
            "participants": participants,
            "hook_ids": list(active),
        },
    }


def _observed_arm(
    hooks: tuple[str, ...],
    *,
    participants: list[object] | None = None,
    active: tuple[str, ...] = (),
) -> tuple[dict[str, JsonValue], dict[str, object], dict[str, object]]:
    audit = _audit("known", hooks)
    checkpoint, terminal = _arm(audit)
    entry = _observation([] if participants is None else participants, active)
    _replace(checkpoint, "lifecycle.decisions.event_log", [entry])
    _replace(checkpoint, "replay_artifact.event_records", [entry])
    _replace(
        checkpoint,
        "lifecycle.psychic_modifier_history_origin",
        {"runtime_content_audit": audit, "decisions": {"event_log": [entry]}, "state": {"hp": 2}},
    )
    _seal(checkpoint)
    return audit, checkpoint, terminal


def _observed_gameplay(
    arm: tuple[dict[str, JsonValue], dict[str, object], dict[str, object]],
    hooks: tuple[str, ...],
    *,
    participants: list[object] | None = None,
    active: tuple[str, ...] = (),
) -> dict[str, object]:
    audit, checkpoint, terminal = arm
    native = _observation([] if participants is None else participants, active)
    return gameplay_evidence(
        checkpoint,
        terminal,
        expected_audit=canonical_digest(audit),
        moves=NativeMoves(_bindings(hooks), (canonical_json(native),)),
    )


def test_empty_observations_allow_only_verified_appended_registry_members() -> None:
    new_hooks = ("move-a", "new-hook", "move-b")
    base, head = _observed_arm(HOOKS), _observed_arm(new_hooks)
    require_ordered_registry_extension(HOOKS, new_hooks)
    assert base[1]["event_log_hash"] == head[1]["event_log_hash"]
    assert base[1]["lifecycle_hash"] != head[1]["lifecycle_hash"]
    assert _observed_gameplay(_observed_arm(()), ())
    trace: dict[str, object] = {"move_completion_rule_hook_ids": [], "event_log_sha256": "a" * 64}
    assert workload_hook_ids([], expected=trace, raw_event_hash="a" * 64) == ()
    with pytest.raises(ValueError, match="nonempty"):
        registered_hook_ids([])
    with pytest.raises(ValueError, match="nonempty"):
        workload_hook_ids([], expected={}, raw_event_hash="a" * 64)
    with pytest.raises(ValueError, match="nonempty"):
        workload_hook_ids([], expected=trace, raw_event_hash="b" * 64)
    unprojected = canonical_digest(head[1])
    assert require_matching_gameplay(
        _observed_gameplay(base, HOOKS), _observed_gameplay(head, new_hooks)
    )
    assert canonical_digest(head[1]) == unprojected


@pytest.mark.parametrize("hooks", [[], ["move-a"], ["move-a", "renamed"], ["move-b", "move-a"]])
def test_empty_observation_rejects_tampered_ordered_registry(hooks: list[str]) -> None:
    # An empty observation does not permit a changed full audit.
    with pytest.raises(ValueError, match="registry"):
        _observed_gameplay(_observed_arm(tuple(hooks)), HOOKS)
    if hooks:
        arm = _observed_arm(HOOKS)
        _replace(arm[1], "replay_artifact.event_records.0.payload.hook_ids", hooks)
        _seal(arm[1])
        with pytest.raises(ValueError, match="participating registry"):
            _observed_gameplay(arm, HOOKS)
    # Both sources participate in reverse discovery order. The middle hook is inactive.
    registry = ("move-a", "inactive", "move-b")
    participants: list[object] = [
        {"participant_id": "p1", "source_rule_id": "rule-move-b"},
        {"participant_id": "p2", "source_rule_id": "rule-move-a"},
    ]
    mixed = _observed_arm(registry, participants=participants, active=HOOKS)
    assert _observed_gameplay(mixed, registry, participants=participants, active=HOOKS)
    _replace(mixed[1], "replay_artifact.event_records.0.payload.hook_ids", hooks)
    _seal(mixed[1])
    with pytest.raises(ValueError, match="participating registry"):
        _observed_gameplay(mixed, registry, participants=participants, active=HOOKS)


@pytest.mark.parametrize("hooks", [("move-a",), ("move-a", "renamed"), ("move-b", "move-a")])
def test_matching_revisions_reject_removal_rename_and_reorder(hooks: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="removed, renamed, or reordered"):
        require_ordered_registry_extension(HOOKS, hooks)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("event_id", "event-4"),
        ("payload.trigger_event_id", "event-2"),
        ("payload.game_id", "game-2"),
        ("payload.participants", [{"participant_id": "participant-1"}]),
    ],
)
def test_shared_event_checks_still_require_trigger_payload_and_identity_equality(
    path: str, value: object
) -> None:
    new_hooks = (*HOOKS, "new-hook")
    base, head = _observed_arm(HOOKS), _observed_arm(new_hooks)
    _replace(head[1], f"replay_artifact.event_records.0.{path}", value)
    _seal(head[1])
    assert _observed_gameplay(base, HOOKS)
    with pytest.raises(ValueError, match=r"native replay|no native source"):
        _observed_gameplay(head, new_hooks)


def test_equal_nonempty_participants_still_require_matching_hook_fields() -> None:
    new_hooks = (*HOOKS, "new-hook")
    participants: list[object] = [{"participant_id": "real", "source_rule_id": "rule-move-a"}]
    active = ("move-a",)
    base = _observed_arm(HOOKS, participants=participants, active=active)
    head = _observed_arm(new_hooks, participants=participants, active=active)
    before = _observed_gameplay(base, HOOKS, participants=participants, active=active)
    assert require_matching_gameplay(
        before, _observed_gameplay(head, new_hooks, participants=participants, active=active)
    )
    with pytest.raises(ValueError, match="participating registry"):
        _observed_gameplay(
            _observed_arm(new_hooks, participants=participants, active=new_hooks),
            new_hooks,
            participants=participants,
            active=active,
        )
    replaced: list[object] = [{"participant_id": "other", "source_rule_id": "rule-move-a"}]
    changed = _observed_arm(new_hooks, participants=replaced, active=active)
    with pytest.raises(ValueError, match="native replay"):
        _observed_gameplay(changed, new_hooks, participants=participants, active=active)
    with pytest.raises(ValueError, match="terminal gameplay differs"):
        require_matching_gameplay(
            before, _observed_gameplay(changed, new_hooks, participants=replaced, active=active)
        )


def test_checkpoint_move_registry_never_comes_from_its_own_audit() -> None:
    with pytest.raises(ValueError, match="audit differs from its native ordered"):
        _observed_gameplay(_observed_arm((*HOOKS, "forged")), HOOKS)


def test_raw_event_log_hash_cannot_be_forged_with_resealed_content() -> None:
    arm = _observed_arm(HOOKS)
    checkpoint = arm[1]
    checkpoint["event_log_hash"] = "0" * 64
    checkpoint.pop("content_hash")
    checkpoint["content_hash"] = sha256(canonical_json(checkpoint).encode()).hexdigest()
    with pytest.raises(ValueError, match="event_log_hash drifted"):
        _observed_gameplay(arm, HOOKS)
