"""Opt-in per-worker timing evidence; never changes selection or test outcomes."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

_started = 0.0
_collection_seconds = 0.0
_collected: list[str] = []
_reports: list[dict[str, str | float]] = []
_progress_path: Path | None = None


_diagnostics: Path | None = None
_pending: dict[str, tuple[subprocess.Popen[bytes], bool]] = {}


def _host_oom_kills() -> int | None:
    try:
        with Path("/proc/vmstat").open() as stream:
            for line in stream:
                key, _, count = line.partition(" ")
                if key == "oom_kill":
                    return int(count)
    except (OSError, ValueError) as _error:
        return None
    return None


def _memory_snapshot(
    membership: Path = Path("/proc/self/cgroup"), root: Path = Path("/sys/fs/cgroup")
) -> dict[str, str | None]:
    """Shared cgroup v2 counters. Deltas alone cannot identify an OOM victim."""
    fields = ("memory.current", "memory.peak", "memory.max", "memory.events")
    snapshot: dict[str, str | None] = dict.fromkeys(fields)
    try:
        groups = membership.read_text().splitlines()
    except (OSError, UnicodeError) as _error:
        return snapshot
    for group in groups:
        if not group.startswith("0::/"):
            continue
        relative = Path(group[4:])
        if relative.is_absolute() or ".." in relative.parts:
            return snapshot
        for field in fields:
            try:
                snapshot[field] = (root / relative / field).read_text().strip()
            except (OSError, UnicodeError) as _error:
                snapshot[field] = None
    return snapshot


def _observe(
    event: str,
    worker: str | None = None,
    process: subprocess.Popen[bytes] | None = None,
    error: bool = False,
) -> None:
    if _diagnostics is None:
        return
    try:
        code = process.poll() if process is not None else None
        if worker is not None and process is not None and code is None:
            _pending[worker] = (process, error)
        record = {
            "event": event,
            "worker": worker,
            "pid": process.pid if process is not None else None,
            "error": error,
            "returncode": code,
            "signal": -code if os.name == "posix" and code is not None and code < 0 else None,
            "monotonic_seconds": time.perf_counter(),
            "github_run_id": os.getenv("GITHUB_RUN_ID"),
            "github_run_attempt": os.getenv("GITHUB_RUN_ATTEMPT"),
            "github_sha": os.getenv("GITHUB_SHA"),
            "cgroup": _memory_snapshot(),
            "host_oom_kills": _host_oom_kills(),
        }
        _diagnostics.mkdir(parents=True, exist_ok=True)
        with (_diagnostics / "controller.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record) + "\n")
    except OSError:
        return  # Auxiliary diagnostics must never replace the original outcome.


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: object, error: object | None) -> None:
    if _diagnostics is None:
        return
    gateway = getattr(node, "gateway", None)
    process = getattr(getattr(gateway, "_io", None), "popen", None)
    # Only local popen gateways expose the worker status (not an SSH wrapper).
    local = getattr(getattr(gateway, "spec", None), "popen", False)
    _observe(
        "down",
        getattr(gateway, "id", None),
        cast(subprocess.Popen[bytes], process)
        if local and isinstance(process, subprocess.Popen)
        else None,
        error is not None,
    )


def pytest_unconfigure(config: pytest.Config) -> None:
    global _diagnostics
    # Channel EOF may precede process exit. Never block or infer a status.
    for worker, (process, error) in tuple(_pending.items()):
        _observe("final_poll", worker, process, error)
    _pending.clear()
    _diagnostics = None


def _isolate_fault_stream(config: pytest.Config, directory: Path, worker: str) -> None:
    # Pinned pytest uses this private duplicate for fatal and timeout dumps.
    # Leave stderr, the timeout policy and descriptor lifetime under pytest control.
    try:
        from _pytest.faulthandler import fault_handler_stderr_fd_key

        fd = config.stash.get(fault_handler_stderr_fd_key, None)
        if fd is None or fd <= 2:
            return
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / f"{worker}.fault.log").open("ab") as stream:
            os.dup2(stream.fileno(), fd, inheritable=False)
    except (ImportError, OSError) as _error:
        return  # Keep pytest's original destination when unavailable.


def pytest_sessionstart(session: pytest.Session) -> None:
    global _started, _progress_path, _diagnostics
    _started = time.perf_counter()
    _reports.clear()
    _progress_path = None
    progress = os.environ.get("TEST_TIMING_PROGRESS")
    if progress is None:
        return
    if progress != "1" or not os.environ.get("TEST_TIMING_DIR"):
        raise pytest.UsageError("TEST_TIMING_PROGRESS requires value 1 and TEST_TIMING_DIR.")
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    directory = Path(os.environ["TEST_TIMING_DIR"])
    if worker is None:
        if getattr(session.config.option, "numprocesses", None):
            _diagnostics = directory / "diagnostics"
            _observe("start")
        return
    _isolate_fault_stream(session.config, directory / "diagnostics", worker)
    directory.mkdir(parents=True, exist_ok=True)
    _progress_path = directory / f"{worker}.progress.jsonl"
    _append_progress(
        "session_start",
        schema="pytest-worker-progress-v1",
        worker=worker,
        pid=os.getpid(),
        started_utc=datetime.now(UTC).isoformat(),
        monotonic_origin_seconds=_started,
        github_run_id=os.environ.get("GITHUB_RUN_ID"),
        github_run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
        github_sha=os.environ.get("GITHUB_SHA"),
        worker_count=os.environ.get("PYTEST_XDIST_WORKER_COUNT"),
    )


def pytest_collection_finish(session: pytest.Session) -> None:
    global _collection_seconds
    if "TEST_TIMING_DIR" in os.environ:
        _collection_seconds = time.perf_counter() - _started
        _collected[:] = [item.nodeid for item in session.items]
        _append_progress(
            "collection", seconds=_collection_seconds, count=len(_collected), nodeids=_collected
        )


def _append_progress(event: str, **fields: object) -> None:
    """Close each complete line; a process kill can still leave a partial last line.

    This diagnostic journal is not a durable or authenticated timing receipt.
    Its .jsonl suffix keeps incomplete progress outside final .json calibration.
    """
    if _progress_path is not None:
        payload = {"event": event, "elapsed_seconds": time.perf_counter() - _started, **fields}
        with _progress_path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(payload, separators=(",", ":")) + "\n")


def pytest_runtest_logstart(nodeid: str, location: tuple[str, int | None, str]) -> None:
    _append_progress("test_start", nodeid=nodeid)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if "TEST_TIMING_DIR" in os.environ:
        phase: dict[str, str | float] = {
            "nodeid": report.nodeid,
            "phase": report.when,
            "seconds": report.duration,
            "outcome": report.outcome,
        }
        _reports.append(phase)
        _append_progress("phase", **phase)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if "TEST_TIMING_DIR" not in os.environ:
        return
    _append_progress("session_finish", exit_status=int(exitstatus))
    directory = Path(os.environ["TEST_TIMING_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    worker = os.environ.get("PYTEST_XDIST_WORKER", "controller")
    memory_path = Path("/proc/meminfo")
    payload = {
        "worker": worker,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "linux_meminfo": memory_path.read_text() if memory_path.is_file() else None,
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_sha": os.environ.get("GITHUB_SHA"),
        "worker_count": os.environ.get("PYTEST_XDIST_WORKER_COUNT"),
        "elapsed_seconds": time.perf_counter() - _started,
        "collection_seconds": _collection_seconds,
        "exit_status": int(exitstatus),
        "collected_nodeids": _collected,
        "reports": _reports,
    }
    (directory / f"{worker}.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
