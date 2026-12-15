"""Measure one combined collect against the same four ordered static inventories."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts.quality_evidence import inventory, read_json
from scripts.section07_live_inputs import verify_live_inputs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scratch", type=Path, required=True)
    args = parser.parse_args()
    root = Path.cwd()
    if args.scratch.resolve().is_relative_to(root):
        raise RuntimeError("scratch must be outside checkout")
    if set(os.environ) & {
        "PYTEST_ADDOPTS",
        "PYTEST_PLUGINS",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD",
        "PYTHONPYCACHEPREFIX",
    }:
        raise RuntimeError("unexpected collection override")
    fingerprints = read_json(root / "tests/rules/section07/coverage.json")["authenticated_inputs"]
    verify_live_inputs(root, fingerprints)
    subprocess.run(
        [sys.executable, "-B", "scripts/build_engine_build_identity.py", "--check"],
        cwd=root,
        check=True,
    )
    inv = inventory(root)
    shards = [inv["shards"][str(i)] for i in range(1, 5)]
    modules = [path for shard in shards for path in shard["modules"]]
    expected = [node for shard in shards for node in shard["nodes"]]
    deferred = [node for shard in shards for node in shard["deferred"]]

    class Observer:
        def __init__(self) -> None:
            self.nodes: list[str] = []
            self.deselections: list[list[str]] = []
            self.errors: list[tuple[str, str]] = []

        def pytest_collectreport(self, report: pytest.CollectReport) -> None:
            if report.failed or report.skipped:
                self.errors.append((report.nodeid, report.outcome))

        def pytest_deselected(self, items: list[pytest.Item]) -> None:
            self.deselections.append([item.nodeid for item in items])

        @pytest.hookimpl(trylast=True)
        def pytest_collection_finish(self, session: pytest.Session) -> None:
            self.nodes = [item.nodeid for item in session.items]

    observer = Observer()
    begin = time.monotonic()
    status = pytest.main(
        [
            *modules,
            "-q",
            "--no-cov",
            "--collect-only",
            "-n0",
            "--basetemp",
            str(args.scratch / "pytest-temp"),
            "-o",
            "cache_dir=" + str(args.scratch / "pytest-cache"),
            *("--deselect=" + node for node in deferred),
        ],
        plugins=[observer],
    )
    valid = (
        status == 0
        and not observer.errors
        and observer.nodes == expected
        and observer.deselections == ([deferred] if deferred else [])
    )
    print(
        "SHADOW",
        json.dumps(
            {
                "ok": valid,
                "seconds": round(time.monotonic() - begin, 3),
                "collected": len(observer.nodes),
                "expected": len(expected),
                "deselected": [len(v) for v in observer.deselections],
                "expected_deselected": len(deferred),
                "collect_errors": observer.errors,
                "missing": sorted(set(expected) - set(observer.nodes)),
                "extra": sorted(set(observer.nodes) - set(expected)),
                "same_order": observer.nodes == expected,
                "effect": "none",
            }
        ),
    )
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main())
