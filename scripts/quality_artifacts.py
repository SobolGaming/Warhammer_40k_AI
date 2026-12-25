"""Resolve sealed quality uploads to their actual GitHub Actions executions."""

from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts.quality_evidence import artifact_name, require, unique_object


def _time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo is not None, "Missing Actions timestamp zone")
    return stamp


def _producer(jobs: list[dict[str, Any]], name: str, expected: dict[str, str]) -> dict[str, Any]:
    current = int(expected["run_attempt"])
    history = [j for j in jobs if j["name"] == name]
    url = f"https://api.github.com/repos/{expected['repository']}/actions/runs/{expected['run_id']}"
    require(
        all(
            type(j["run_attempt"]) is int
            and type(j["id"]) is int
            and j["id"] > 0
            and j["run_url"] == url
            for j in history
        )
        and len({j["id"] for j in history}) == len(history),
        "Invalid job identity",
    )
    by_attempt = {j["run_attempt"]: j for j in history}
    require(
        len(history) == len(by_attempt) and set(by_attempt) == set(range(1, current + 1)),
        f"Missing or duplicate job for {name}",
    )
    latest = by_attempt[current]
    # GitHub copies a successful job into a retry under a new job ID. Its
    # runner, execution timestamps and original upload step remain unchanged.
    origin = current
    while origin > 1 and all(
        by_attempt[origin - 1][k] == latest[k] for k in ("runner_id", "started_at", "completed_at")
    ):
        origin -= 1
    for attempt in range(origin, current + 1):
        job = by_attempt[attempt]
        require(
            job["run_id"] == int(expected["run_id"])
            and job["head_sha"] == (expected["pr_head"] or expected["checkout"])
            and job["status"] == "completed"
            and job["conclusion"] == "success"
            and job["steps"] == latest["steps"]
            and type(job["runner_id"]) is int
            and job["runner_id"] > 0,
            f"Unverified producer for {name}",
        )
    producer = by_attempt[origin]
    require(
        _time(producer["created_at"]) <= _time(producer["started_at"]),
        "Missing original producer execution",
    )
    return producer


def resolve(
    expected: dict[str, str], jobs: list[dict[str, Any]], artifacts: list[dict[str, Any]]
) -> dict[str, tuple[str, dict[str, Any]]]:
    selected: dict[str, tuple[str, dict[str, Any]]] = {}
    for shard in ("1", "2", "3", "4"):
        name = "quality-policy" if shard == "2" else f"quality-shard-{shard}"
        job = _producer(jobs, name, expected)
        uploads = [s for s in job["steps"] if s["name"] == "Upload quality evidence"]
        require(
            len(uploads) == 1 and uploads[0]["conclusion"] == "success", "Missing successful upload"
        )
        attempt = str(job["run_attempt"])
        label = artifact_name(expected | {"run_attempt": attempt}, shard)
        matches = [a for a in artifacts if a["name"] == label]
        require(len(matches) == 1, "Missing or duplicate producer artifact")
        artifact = matches[0]
        run = artifact["workflow_run"]
        require(
            run["id"] == int(expected["run_id"])
            and run["repository_id"] == int(expected["repository_id"])
            and run["head_sha"] == job["head_sha"]
            and artifact["expired"] is False
            and type(artifact["id"]) is int
            and artifact["id"] > 0
            and re.fullmatch("sha256:[0-9a-f]{64}", artifact["digest"]) is not None
            and _time(job["started_at"])
            <= _time(uploads[0]["started_at"])
            <= _time(artifact["created_at"])
            <= _time(uploads[0]["completed_at"])
            <= _time(job["completed_at"]),
            "Wrong artifact origin or digest",
        )
        selected[shard] = (attempt, artifact)
    require(len({a["id"] for _, a in selected.values()}) == 4, "Duplicate artifact ID")
    return selected


def unpack(directory: Path, payload: bytes, digest: str) -> None:
    require("sha256:" + hashlib.sha256(payload).hexdigest() == digest, "Artifact digest mismatch")
    directory.mkdir()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for entry in archive.infolist():
            relative = Path(entry.filename)
            require(
                not relative.is_absolute() and ".." not in relative.parts, "Invalid artifact path"
            )
            if not entry.is_dir():
                target = directory / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    output.write(archive.read(entry))


def download(directory: Path, expected: dict[str, str]) -> dict[str, str]:
    api = f"repos/{expected['repository']}/actions"

    def listing(key: str) -> list[dict[str, Any]]:
        endpoint = f"{api}/runs/{expected['run_id']}/{key}?per_page=100"
        if key == "jobs":
            endpoint += "&filter=all"
        raw = subprocess.check_output(["gh", "api", "--paginate", "--slurp", endpoint], timeout=60)
        pages = json.loads(raw, object_pairs_hook=unique_object)
        rows: list[dict[str, Any]] = [item for page in pages for item in page[key]]
        require(
            bool(pages) and all(page["total_count"] == len(rows) for page in pages),
            "Incomplete Actions listing",
        )
        return rows

    selected = resolve(expected, listing("jobs"), listing("artifacts"))
    directory.mkdir(parents=True)
    for shard, (attempt, artifact) in selected.items():
        print(f"Quality shard {shard}: attempt {attempt}, artifact {artifact['id']}", flush=True)
        raw = subprocess.check_output(
            ["gh", "api", f"{api}/artifacts/{artifact['id']}/zip"], timeout=60
        )
        unpack(directory / artifact["name"], raw, artifact["digest"])
    return {shard: attempt for shard, (attempt, _) in selected.items()}
