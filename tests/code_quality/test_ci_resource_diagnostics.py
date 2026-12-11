from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest
from scripts.ci_resource_diagnostics import cpu_delta, parse_process_cpu, snapshot

ROOT = Path(__file__).resolve().parents[2]


def process_stat(*, user: str = "10", child_user: str = "30", start: str = "100") -> str:
    fields = ["S"] + ["0"] * 49
    fields[11:15] = [user, "20", child_user, "40"]
    fields[19] = start
    return "123 (shell ) name) " + " ".join(fields)


def test_cpu_totals_include_waited_descendants_and_bind_process_identity() -> None:
    before = parse_process_cpu(process_stat(), boot_id="boot", ticks_per_second=100)
    after = parse_process_cpu(
        process_stat(user="60", child_user="180"), boot_id="boot", ticks_per_second=100
    )
    total = cpu_delta(before, after, workload_status=0)
    assert total["available"] is True
    assert total["user_seconds"] == 2.0
    assert total["system_seconds"] == 0.0
    assert total["total_seconds"] == 2.0
    assert total["complete"] is True
    assert cpu_delta(before, after, workload_status=143)["complete"] is False
    for field in ("pid", "start_ticks", "boot_id", "ticks_per_second"):
        changed = {**after, field: "different"}
        assert cpu_delta(before, changed, workload_status=0)["available"] is False


@pytest.mark.parametrize(
    "field", ["user_ticks", "system_ticks", "child_user_ticks", "child_system_ticks"]
)
def test_cpu_missing_malformed_or_reset_counters_are_unavailable(field: str) -> None:
    before = parse_process_cpu(process_stat(), boot_id="boot", ticks_per_second=100)
    for invalid in (None, "bad", -1, True):
        assert (
            cpu_delta(before, {**before, field: invalid}, workload_status=0)["available"] is False
        )
    assert cpu_delta(before, {**before, field: 0}, workload_status=0)["available"] is False
    assert cpu_delta(None, before, workload_status=0)["available"] is False


@pytest.mark.parametrize(
    "text", ["", "123 (shell) S", process_stat(user="bad"), process_stat(child_user="-1")]
)
def test_malformed_process_cpu_sample_is_rejected(text: str) -> None:
    with pytest.raises(ValueError, match=r"Missing|Negative|invalid literal"):
        parse_process_cpu(text, boot_id="boot", ticks_per_second=100)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux process accounting smoke.")
def test_inner_entry_point_accounts_for_reaped_worker_grandchildren(tmp_path: Path) -> None:
    # Only the expensive source/selection setup is substituted. Diagnostics,
    # shell, pytest, xdist worker and its waited subprocess tree execute for real.
    executable = tmp_path / "uv"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "if 'scripts.validate_source_history' in args: sys.exit(0)\n"
        "if 'pytest' in args:\n"
        "    args = ['-m', 'pytest', 'test_cpu.py', '-q', '-n', '1', '--no-cov']\n"
        "else:\n"
        "    args = args[args.index('python') + 1:]\n"
        "os.execv(sys.executable, [sys.executable, *args])\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    (tmp_path / "test_cpu.py").write_text(
        "import subprocess, sys\n"
        "def test_waited_tree():\n"
        "    burn = 'import time\\nend=time.process_time()+0.25\\n' "
        "+ 'while time.process_time()<end: pass'\n"
        "    parent = 'import subprocess,sys; subprocess.run([sys.executable, ' "
        "+ repr('-c') + ', ' + repr(burn) + '], check=True)'\n"
        "    subprocess.run([sys.executable, '-c', parent], check=True)\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "shard.txt"
    manifest.write_text("test_cpu.py\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/run_behavioral_coverage.sh")],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "PYTHONPATH": str(ROOT),
            "SHARD_MANIFEST": str(manifest),
            "SHARD_ID": "smoke",
            "SELECTED_INDEX_CACHE_HIT": "true",
            "SELECTED_ARMY_SOURCE_INDEX": "unused.json",
            "BEHAVIOR_EXECUTION_DEADLINE": "1800",
            "TEST_TIMING_DIR": "reports/timing",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads((tmp_path / "reports/resource-after.json").read_text())
    total = receipt["cpu_time"]
    assert total["available"] is True, total
    assert total["complete"] is True
    assert total["user_seconds"] + total["system_seconds"] >= 0.25
    assert total["total_seconds"] == total["user_seconds"] + total["system_seconds"]
    assert receipt["cpu_sample"]["child_user_ticks"] > 0


def test_resource_snapshots_are_read_only_and_label_counter_scope(tmp_path: Path) -> None:
    files = {
        "proc/vmstat": "pgfault 20\noom_kill 8\n",
        "proc/self/cgroup": "0::/job\n",
        "sys/fs/cgroup/job/memory.events": "low 0\noom 2\noom_kill 1\n",
        "sys/fs/cgroup/job/memory.peak": "2048\n",
        "sys/fs/cgroup/job/memory.current": "1024\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    before = snapshot(phase="before", root=tmp_path)
    after = snapshot(phase="after", root=tmp_path)
    assert {name: (tmp_path / name).read_text() for name in files} == files
    assert cast(dict[str, object], before["host_oom_kill"])["value"] == 8
    cgroup = cast(dict[str, object], after["cgroup"])
    readings = cast(dict[str, dict[str, object]], cgroup["readings"])
    assert readings["memory.peak"]["text"] == "2048\n"
    assert readings["memory.events"]["text"] == "low 0\noom 2\noom_kill 1\n"
    assert readings["memory.max"]["available"] is False
    assert "lifetime" in str(after["interpretation"])
    assert "not proof" in str(after["interpretation"])
    assert after["worker_exit_code"] is None
    assert "Unknown" in str(after["worker_exit_code_availability"])


@pytest.mark.parametrize("membership", [None, "4:memory:/job\n", "0::/../../outside\n"])
def test_unavailable_or_unsupported_resource_scope_is_explicit(
    tmp_path: Path,
    membership: str | None,
) -> None:
    if membership is not None:
        path = tmp_path / "proc/self/cgroup"
        path.parent.mkdir(parents=True)
        path.write_text(membership, encoding="utf-8")
    receipt = snapshot(phase="after", root=tmp_path)
    assert cast(dict[str, object], receipt["host_oom_kill"])["available"] is False
    assert cast(dict[str, object], receipt["cgroup"])["available"] is False
    assert receipt["worker_exit_code"] is None


@pytest.mark.skipif(os.name != "posix", reason="Hosted inner workload is a POSIX shell.")
@pytest.mark.parametrize(
    ("history", "pytest_status", "expected"), [(0, 0, 0), (0, 7, 1), (23, 0, 23)]
)
def test_diagnostic_failure_never_masks_inner_workload_status(
    tmp_path: Path,
    history: int,
    pytest_status: int,
    expected: int,
) -> None:
    executable = tmp_path / "uv"
    executable.write_text(
        "#!/bin/bash\n"
        'case "$*" in\n'
        ' *scripts.ci_resource_diagnostics*) echo "diagnostic $*" >> calls; exit 9;;\n'
        ' *scripts.validate_source_history*) exit "$HISTORY_STATUS";;\n'
        " *scripts.live_behavioral_shards*) exit 0;;\n"
        ' *pytest*) exit "$PYTEST_STATUS";;\n'
        " *) exit 77;;\n"
        "esac\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    manifest = tmp_path / "shard.txt"
    manifest.write_text("tests/selected.py\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/run_behavioral_coverage.sh")],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "HISTORY_STATUS": str(history),
            "PYTEST_STATUS": str(pytest_status),
            "SHARD_MANIFEST": str(manifest),
            "SHARD_ID": "1",
            "SELECTED_INDEX_CACHE_HIT": "true",
            "SELECTED_ARMY_SOURCE_INDEX": "unused.json",
            "BEHAVIOR_EXECUTION_DEADLINE": "1800",
            "TEST_TIMING_DIR": "reports/timing",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == expected
    calls = (tmp_path / "calls").read_text().splitlines()
    assert len(calls) == 2
    assert "--phase before" in calls[0]
    assert "--phase after" in calls[1]
    assert result.stderr.count("workload status is unchanged") == 2


def test_invalid_snapshot_phase_is_rejected() -> None:
    with pytest.raises(ValueError, match="before or after"):
        snapshot(phase="during")


@pytest.mark.skipif(os.name != "posix", reason="Hosted inner workload is a POSIX shell.")
@pytest.mark.parametrize(
    "selection",
    [
        "parallel",
        "mirror",
        "native",
        "both",
        "native-only",
        "timed",
        "both-plus-timed",
        "only-timed",
    ],
)
@pytest.mark.parametrize(("serial_status", "parallel_status"), [(0, 0), (7, 0), (0, 9)])
def test_bounded_setup_lane_preserves_selection_coverage_and_failure(
    tmp_path: Path,
    selection: str,
    serial_status: int,
    parallel_status: int,
) -> None:
    from scripts.build_test_shards import SERIAL_BEHAVIORAL_CASE
    from scripts.current_shard_compatibility import NATIVE_PREFIX_OWNER, NEW_NODES
    from scripts.engine_numerical_identity_test_admission import OPENING_MOVEMENT_UNIT_OWNER
    from scripts.live_behavioral_shards import ISOLATED_TIMED_SMOKE_CASES

    mirror_owner = SERIAL_BEHAVIORAL_CASE.split("::", 1)[0]
    ordinary = "tests/ordinary.py"
    selectors = [] if selection in {"native-only", "only-timed"} else [ordinary]
    mirror_selectors: list[str] = []
    timed_selectors: list[str] = []
    if selection in {"mirror", "both", "both-plus-timed"}:
        selectors.extend([mirror_owner, SERIAL_BEHAVIORAL_CASE])
        mirror_selectors.append(SERIAL_BEHAVIORAL_CASE)
    if selection in {"native", "both", "both-plus-timed"}:
        selectors.append(NATIVE_PREFIX_OWNER)
    if selection in {"both", "both-plus-timed", "native-only"}:
        selectors.append(OPENING_MOVEMENT_UNIT_OWNER)
    if selection in {"timed", "both-plus-timed", "only-timed"}:
        timed_selectors = sorted(ISOLATED_TIMED_SMOKE_CASES)
        selectors.extend(timed_selectors)
    selectors.sort()  # Real manifests put the native filename before the mirror node.
    serial_selectors = set(mirror_selectors + timed_selectors)
    parallel_selectors = [item for item in selectors if item not in serial_selectors]
    selector_nodes = {
        mirror_owner: [SERIAL_BEHAVIORAL_CASE, f"{mirror_owner}::test_neighbor"],
        NATIVE_PREFIX_OWNER: sorted(
            node for node in NEW_NODES if node.split("::", 1)[0] == NATIVE_PREFIX_OWNER
        ),
    }
    expected_nodes = {
        node
        for selector in selectors
        for node in selector_nodes.get(
            selector, [selector if "::" in selector else f"{selector}::test_case"]
        )
    }
    expected_manifest = tmp_path / "expected.json"
    expected_manifest.write_text(json.dumps(sorted(expected_nodes)), encoding="utf-8")
    executable = tmp_path / "uv"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "if '-c' in args:\n"
        "    os.execv(sys.executable, [sys.executable, '-B', *args[args.index('-c'):]])\n"
        "if 'pytest' in args:\n"
        "    expected = Path(os.environ['BEHAVIORAL_EXPECTED_NODES'])\n"
        "    with Path('pytest-calls.jsonl').open('a') as stream:\n"
        "        stream.write(json.dumps({'args': args, "
        "'expected': json.loads(expected.read_bytes()), "
        "'timing': os.environ['TEST_TIMING_DIR'], "
        "'mirror': os.environ.get('BEHAVIORAL_ISOLATED_MIRROR'), "
        "'fixture_root': os.environ['WH40K_COVERED_FIXTURE_CACHE'], "
        "'fixture_run': os.environ['WH40K_COVERED_FIXTURE_RUN_ID']}) + '\\n')\n"
        "    lane = 'SERIAL_STATUS' if args[args.index('-n') + 1] == '1' "
        "else 'PARALLEL_STATUS'\n"
        "    sys.exit(int(os.environ[lane]))\n"
        "if any(name in args for name in "
        "('scripts.ci_resource_diagnostics', 'scripts.validate_source_history')):\n"
        "    sys.exit(0)\n"
        "sys.exit(77)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    manifest = tmp_path / "shard.txt"
    manifest.write_text("\n".join(selectors) + "\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/run_behavioral_coverage.sh")],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
            "SERIAL_STATUS": str(serial_status),
            "BEHAVIORAL_EXPECTED_NODES": str(expected_manifest),
            "PYTHONPATH": str(ROOT),
            "PARALLEL_STATUS": str(parallel_status),
            "SHARD_MANIFEST": str(manifest),
            "SHARD_ID": "2",
            "SELECTED_INDEX_CACHE_HIT": "true",
            "SELECTED_ARMY_SOURCE_INDEX": "unused.json",
            "BEHAVIOR_EXECUTION_DEADLINE": "1800",
            "TEST_TIMING_DIR": "reports/timing",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        text=True,
        capture_output=True,
        check=False,
    )
    if selection in {"mirror", "native", "native-only"}:
        assert result.returncode == 1
        assert "Mirror/native checkpoint cohort must be selected together" in result.stderr
        assert not (tmp_path / "pytest-calls.jsonl").exists()
        return
    expected_failure = bool(
        (serial_selectors and serial_status) or (parallel_selectors and parallel_status)
    )
    assert result.returncode == int(expected_failure), result.stdout + result.stderr
    calls = [
        cast(dict[str, object], json.loads(line))
        for line in (tmp_path / "pytest-calls.jsonl").read_text().splitlines()
    ]
    expected_lanes = [
        (lane, selected)
        for lane, selected in (
            ("isolated-mirror", mirror_selectors),
            ("isolated-smokes", timed_selectors),
            ("parallel", parallel_selectors),
        )
        if selected
    ]
    assert len(calls) == len(expected_lanes)
    assert len({str(call["fixture_root"]) for call in calls}) == 1
    assert len({str(call["fixture_run"]) for call in calls}) == 1
    assert all(call["fixture_run"] for call in calls)
    observed_selection: list[str] = []
    observed_authorized_nodes: list[str] = []
    for index, (call, (lane, expected_selection)) in enumerate(
        zip(calls, expected_lanes, strict=True)
    ):
        args = cast(list[str], call["args"])
        start = args.index("pytest") + 1
        stop = next(
            position for position in range(start, len(args)) if args[position].startswith("-")
        )
        selected = args[start:stop]
        assert selected == expected_selection
        observed_selection.extend(selected)
        assert args[args.index("-n") + 1] == ("auto" if lane == "parallel" else "1")
        assert args.count("--cov=warhammer40k_core") == 1
        assert args.count("--cov-append") == int(index > 0)
        assert "--cov-fail-under=0" in args
        assert "--dist=worksteal" in args
        assert call["mirror"] == ("1" if lane == "isolated-mirror" else None)
        authorized = set(cast(list[str], call["expected"]))
        if lane == "isolated-mirror":
            assert authorized == expected_nodes
            authorized.intersection_update({SERIAL_BEHAVIORAL_CASE})
        elif lane == "parallel":
            assert authorized == expected_nodes.difference(timed_selectors)
            authorized.discard(SERIAL_BEHAVIORAL_CASE)
        else:
            assert authorized == set(timed_selectors)
        observed_authorized_nodes.extend(authorized)
        if lane == "parallel":
            assert {args[i + 1] for i, arg in enumerate(args) if arg == "--deselect"} == {
                SERIAL_BEHAVIORAL_CASE,
                *timed_selectors,
            }
            assert call["timing"] == (
                "reports/timing/remainder" if serial_selectors else "reports/timing"
            )
        else:
            assert call["timing"] == f"reports/timing/{lane}"
            assert f"--junitxml=reports/behavior-shard-2-{lane}.xml" in args
    assert sorted(observed_selection) == sorted(selectors)
    assert sorted(observed_authorized_nodes) == sorted(expected_nodes)
    assert json.loads(expected_manifest.read_bytes()) == sorted(expected_nodes)
    # Expand the one file that must keep all six real cases together. The mirror
    # node is selected only in the serial lane and deselected from its owner file.
    native_nodes = {node for node in NEW_NODES if node.split("::", 1)[0] == NATIVE_PREFIX_OWNER}
    assert len(native_nodes) == 6
    assert observed_selection.count(NATIVE_PREFIX_OWNER) == int(NATIVE_PREFIX_OWNER in selectors)
    assert observed_selection.count(SERIAL_BEHAVIORAL_CASE) == int(
        SERIAL_BEHAVIORAL_CASE in selectors
    )
