"""Read-only Linux resource snapshots; never decide or change workload outcomes."""

from __future__ import annotations

import argparse
import json
import os
import platform
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import cast

CPU_COUNTERS = ("user_ticks", "system_ticks", "child_user_ticks", "child_system_ticks")
CPU_SCOPE = (
    "Inner shell plus waited-for descendants (including reaped worker grandchildren); "
    "includes source validation/index, mirror, pytest/reporting and before-snapshot overhead. "
    "Excludes after-snapshot collection, supervisor, unrelated processes and "
    "un-reaped descendants. "
    "Only complete for the waited process tree on normal exit; consult the supervisor receipt "
    "for termination or surviving descendants. Missing after data is incomplete."
)


def parse_process_cpu(text: str, *, boot_id: str, ticks_per_second: int) -> dict[str, object]:
    """Linux stat fields 14-17 include descendants only after their parents wait."""
    pid_text, separator, _command = text.partition(" (")
    _prefix, end, tail = text.rpartition(") ")
    fields = tail.split()
    if not separator or not end or len(fields) < 20 or not boot_id or ticks_per_second <= 0:
        raise ValueError("Missing or malformed process CPU identity/counters.")
    pid = int(pid_text)
    counters = [int(value) for value in fields[11:15]]
    start = int(fields[19])
    if pid <= 0 or start < 0 or any(value < 0 for value in counters):
        raise ValueError("Negative process CPU identity/counter.")
    return {
        "available": True,
        "pid": pid,
        "start_ticks": start,
        "boot_id": boot_id,
        "ticks_per_second": ticks_per_second,
        **dict(zip(CPU_COUNTERS, counters, strict=True)),
    }


def process_cpu(pid: int | None, *, root: Path) -> dict[str, object]:
    if platform.system() != "Linux" or pid is None or pid <= 0:
        return {"available": False, "reason": "Linux workload shell PID unavailable"}
    try:
        sample = parse_process_cpu(
            (root / f"proc/{pid}/stat").read_text(encoding="utf-8"),
            boot_id=(root / "proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip(),
            ticks_per_second=cast(Callable[[str], int], vars(os)["sysconf"])("SC_CLK_TCK"),
        )
    except (OSError, UnicodeError, ValueError) as error:
        return {"available": False, "reason": f"{type(error).__name__}: {error}"}
    if sample["pid"] != pid:
        return {"available": False, "reason": "Workload shell PID mismatch"}
    return sample


def cpu_delta(before: object, after: object, *, workload_status: int | None) -> dict[str, object]:
    unavailable: dict[str, object] = {"available": False, "complete": False, "scope": CPU_SCOPE}
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {**unavailable, "reason": "Missing CPU snapshot"}
    before = cast(dict[str, object], before)
    after = cast(dict[str, object], after)
    if before.get("available") is not True or after.get("available") is not True:
        return {**unavailable, "reason": "CPU snapshot unavailable"}
    identity = ("pid", "start_ticks", "boot_id", "ticks_per_second")
    if any(before.get(key) is None or before.get(key) != after.get(key) for key in identity):
        return {**unavailable, "reason": "CPU scope identity changed"}
    ticks = after.get("ticks_per_second")
    if type(ticks) is not int or ticks <= 0:
        return {**unavailable, "reason": "Malformed CPU clock rate"}
    deltas: list[int] = []
    for key in CPU_COUNTERS:
        first, last = before.get(key), after.get(key)
        if type(first) is not int or type(last) is not int or first < 0 or last < first:
            return {**unavailable, "reason": "Missing, malformed or reset CPU counter"}
        deltas.append(last - first)
    user = (deltas[0] + deltas[2]) / ticks
    system = (deltas[1] + deltas[3]) / ticks
    return {
        "available": True,
        "complete": workload_status == 0,
        "scope": CPU_SCOPE,
        "workload_exit_code": workload_status,
        "user_seconds": user,
        "system_seconds": system,
        "total_seconds": user + system,
        "resolution_seconds": 1 / ticks,
        "reason": "Normal exit" if workload_status == 0 else "Partial: abnormal or unknown exit",
    }


def _read(path: Path, *, scope: str) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        return {
            "available": False,
            "path": str(path),
            "scope": scope,
            "error": {"type": type(error).__name__, "message": str(error)},
        }
    return {"available": True, "path": str(path), "scope": scope, "text": text}


def snapshot(
    *, phase: str, root: Path = Path("/"), workload_pid: int | None = None
) -> dict[str, object]:
    if phase not in {"before", "after"}:
        raise ValueError("Resource snapshot phase must be before or after.")
    vmstat = _read(root / "proc/vmstat", scope="host-wide cumulative; may include unrelated work")
    membership = _read(root / "proc/self/cgroup", scope="snapshot process cgroup membership")
    unified: str | None = None
    if membership["available"]:
        rows = str(membership["text"]).splitlines()
        matches = [row.removeprefix("0::") for row in rows if row.startswith("0::")]
        if len(matches) == 1:
            path = PurePosixPath(matches[0])
            if path.is_absolute() and ".." not in path.parts:
                unified = path.as_posix()
    cgroup: dict[str, object] = {
        "available": False,
        "reason": "No supported unified cgroup path at the standard /sys/fs/cgroup mount",
        "membership": membership,
    }
    if unified is not None:
        directory = root / "sys/fs/cgroup" / unified.lstrip("/")
        readings = {
            name: _read(
                directory / name,
                scope="visible cgroup lifetime, including children; not per-worker attribution",
            )
            for name in (
                "memory.events",
                "memory.events.local",
                "memory.current",
                "memory.peak",
                "memory.max",
                "memory.swap.current",
                "memory.swap.peak",
            )
        }
        cgroup = {
            "available": any(value["available"] for value in readings.values()),
            "version": 2,
            "membership": membership,
            "relative_path": unified,
            "mount_assumption": "standard /sys/fs/cgroup; unavailable files remain explicit",
            "readings": readings,
        }
    oom: dict[str, object] = {"available": False, "reason": "oom_kill counter unavailable"}
    if vmstat["available"]:
        counter_rows = [line.split() for line in str(vmstat["text"]).splitlines()]
        values = [row[1] for row in counter_rows if len(row) == 2 and row[0] == "oom_kill"]
        if len(values) == 1 and values[0].isdigit():
            oom = {"available": True, "value": int(values[0])}
    return {
        "schema": "covered-workload-resource-snapshot-v1",
        "phase": phase,
        "captured_utc": datetime.now(UTC).isoformat(),
        "monotonic_seconds": time.monotonic(),
        "pid": os.getpid(),
        "scope": "Inner covered-workload shell before work or on EXIT; no counter is reset",
        "cpu_sample": process_cpu(workload_pid, root=root),
        "host_oom_kill": {**oom, "source": vmstat},
        "cgroup": cgroup,
        "worker_exit_code": None,
        "worker_exit_code_availability": "Unknown; no public nonblocking worker-exit API used",
        "interpretation": "A counter increase is diagnostic correlation, not proof of a "
        "particular worker's cause of death. memory.peak is the cgroup lifetime peak, "
        "not this workload's measured peak. Missing after snapshots remain incomplete.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workload-pid", type=int)
    parser.add_argument("--workload-status", type=int)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    receipt = snapshot(phase=args.phase, workload_pid=args.workload_pid)
    if args.phase == "after":
        before: object = None
        try:
            saved = json.loads(args.before.read_text(encoding="utf-8")) if args.before else None
            if isinstance(saved, dict):
                saved_object = cast(dict[str, object], saved)
                if saved_object.get("phase") == "before":
                    before = saved_object.get("cpu_sample")
        except (OSError, UnicodeError, ValueError) as error:
            receipt["cpu_before_error"] = f"{type(error).__name__}: {error}"
        receipt["cpu_time"] = cpu_delta(
            before, receipt["cpu_sample"], workload_status=args.workload_status
        )
    args.output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
