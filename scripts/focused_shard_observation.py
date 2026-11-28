"""An add-only, source-bound observation for a retained ordinary shard profile."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tools.performance_policy import canonical_digest, object_value, runtime_inputs

from scripts.behavioral_selection_members import (
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)

SCHEMA = "focused-shard-observation-v1"
BASELINE_RAW_SHA256 = "49b0344332d7954e2a702f604eaa8210a7c6b594d888506a55ee4bf1d4dc58b6"
BASELINE_WEIGHTS_SHA256 = "ca6cd972d81452f76c7d8cb8af8901095762889a870af626a37dd296b71a5c50"
BASELINE_KEYS = ("profiles", "files", "case_seconds")


@dataclass(frozen=True, slots=True)
class Observation:
    node: str
    seconds: float
    prior_file_seconds: float

    @property
    def owner(self) -> str:
        return self.node.partition("::")[0]


def source_digest(root: Path) -> str:
    return canonical_digest(runtime_inputs(root))


def verify_baseline(summary: dict[str, object]) -> None:
    if canonical_digest({key: summary[key] for key in BASELINE_KEYS}) != BASELINE_WEIGHTS_SHA256:
        raise SystemExit("Focused scheduling would replace authenticated baseline measurements.")


def baseline_inputs(
    record: dict[str, object], files: dict[str, float], cases: dict[str, float]
) -> tuple[dict[str, float], dict[str, float]]:
    node = cast(str, record["node"])
    prior = cast(float, record["prior_file_seconds"])
    return files | {node.partition("::")[0]: prior}, {
        name: seconds for name, seconds in cases.items() if name != node
    }


def validate_composite(
    root: Path,
    record: dict[str, object],
    summary: dict[str, object],
    files: dict[str, float],
    cases: dict[str, float],
) -> None:
    observation = read_observation(root, record)
    if cases.get(observation.node) != observation.seconds or files.get(observation.owner) != round(
        observation.prior_file_seconds + observation.seconds, 3
    ):
        raise SystemExit(
            "Focused observation does not match the new dispatch weight or file total."
        )
    original_files, original_cases = baseline_inputs(record, files, cases)
    verify_baseline(summary | {"files": original_files, "case_seconds": original_cases})


def read_observation(root: Path, record: dict[str, object]) -> Observation:
    from scripts import congruent_ellipse_los_test_admission as ellipse
    from scripts.build_test_shards import (
        _parse_junit_profiles,  # pyright: ignore[reportPrivateUsage]
    )
    from scripts.hosted_timing_calibration import (
        _seconds,  # pyright: ignore[reportPrivateUsage]
    )

    admitted = ellipse.congruent_ellipse_los_test_successor(root)
    context = object_value(record.get("context"))
    if admitted is None or (
        record.keys()
        != {
            "schema",
            "base_revision",
            "baseline_raw_sha256",
            "prior_file_seconds",
            "node",
            "admission_sha256",
            "context",
            "source_before",
            "source_after",
            "junit",
            "timing",
        }
        or record["schema"] != SCHEMA
        or record["base_revision"] != ellipse.BASE
        or record["baseline_raw_sha256"] != BASELINE_RAW_SHA256
        or record["node"] != ellipse.CASE
        or admitted[0]["added_cases"] != [ellipse.CASE]
        or record["admission_sha256"] != hashlib.sha256(admitted[1]).hexdigest()
        or context != {"platform": "Windows", "execution": "serial", "coverage": False}
        or context["coverage"] is not False
        or record["source_before"] != record["source_after"]
    ):
        raise SystemExit("Focused scheduling observation does not match its reviewed admission.")

    snapshot = object_value(record["source_before"])
    if snapshot.keys() != {"head", "tree", "input_digest"} or not all(
        isinstance(value := snapshot[key], str) and re.fullmatch(rf"[0-9a-f]{{{width}}}", value)
        for key, width in (("head", 40), ("tree", 40), ("input_digest", 64))
    ):
        raise SystemExit("Malformed focused scheduling producer identity.")

    junit = _raw_artifact(record["junit"])
    report = ET.fromstring(junit)
    suites = list(report.iter("testsuite"))
    if (
        report.tag != "testsuites"
        or len(suites) != 1
        or suites[0].get("tests") != "1"
        or any(suites[0].get(key) != "0" for key in ("failures", "errors", "skipped"))
    ):
        raise SystemExit("Focused scheduling requires one passing JUnit case.")
    weights: dict[str, float] = {}
    _parse_junit_profiles(
        ((Path("focused.xml"), junit),), expected=frozenset({ellipse.OWNER}), case_seconds=weights
    )
    if weights.keys() != {ellipse.CASE} or weights[ellipse.CASE] <= 0:
        raise SystemExit("Focused scheduling requires the exact admitted node and positive timing.")
    timing = object_value(
        json.loads(_raw_artifact(record["timing"]), object_pairs_hook=_selection_object)
    )
    _validate_timing(timing, ellipse.CASE, weights[ellipse.CASE])
    return Observation(ellipse.CASE, weights[ellipse.CASE], _seconds(record["prior_file_seconds"]))


def load_record(path: Path) -> dict[str, object]:
    return object_value(json.loads(path.read_bytes(), object_pairs_hook=_selection_object))


def require_local_producer(root: Path, record: dict[str, object]) -> None:
    identities = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], cwd=root, text=True
    ).splitlines()
    snapshot = object_value(record["source_before"])
    if identities != [snapshot["head"], snapshot["tree"]] or subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=root
    ):
        raise SystemExit("Prepare focused scheduling from the exact recorded producer checkout.")
    if snapshot["input_digest"] != source_digest(root):
        raise SystemExit("Focused scheduling producer inputs differ from the recorded snapshots.")


def _raw_artifact(value: object) -> bytes:
    """Decode producer bytes before parsing, preserving their original CRLF if present."""
    item = object_value(value)
    encoded = item.get("base64")
    if item.keys() != {"base64", "sha256"} or not isinstance(encoded, str):
        raise SystemExit("Malformed focused scheduling artifact.")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise SystemExit("Malformed focused scheduling artifact encoding.") from error
    if (
        base64.b64encode(raw).decode("ascii") != encoded
        or hashlib.sha256(raw).hexdigest() != item["sha256"]
    ):
        raise SystemExit("Focused scheduling artifact raw SHA-256 changed.")
    return raw


def _validate_timing(report: dict[str, object], node: str, junit_seconds: float) -> None:
    from scripts.hosted_timing_calibration import (
        _object,  # pyright: ignore[reportPrivateUsage]
        _seconds,  # pyright: ignore[reportPrivateUsage]
    )

    phases = report.get("reports")
    platform = report.get("platform")
    if (
        not isinstance(platform, str)
        or not platform.startswith("Windows-")
        or report.get("worker") != "controller"
        or report.get("worker_count") is not None
        or type(report.get("exit_status")) is not int
        or report["exit_status"] != 0
        or report.get("collected_nodeids") != [node]
        or not isinstance(phases, list)
        or len(cast(list[object], phases)) != 3
    ):
        raise SystemExit("Focused scheduling requires one complete Windows serial collection.")
    total = 0.0
    for phase, raw in zip(("setup", "call", "teardown"), cast(list[object], phases), strict=True):
        row = _object(raw, {"nodeid", "phase", "seconds", "outcome"}, "focused scheduling phase")
        if (row["nodeid"], row["phase"], row["outcome"]) != (node, phase, "passed"):
            raise SystemExit("Focused scheduling requires all three passing phases.")
        total += _seconds(row["seconds"])
    if float(f"{total:.3f}") != junit_seconds:
        raise SystemExit("Focused timing phases disagree with JUnit elapsed time.")
