"""Attempt-aware quality evidence and immutable archive admission."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from scripts import quality_evidence as evidence


def test_quality_retry_selects_real_producers_and_rejects_stale_uploads() -> None:
    from scripts.quality_artifacts import resolve

    expected = {
        "repository": "org/repo",
        "repository_id": "12",
        "run_id": "23",
        "run_attempt": "1",
        "checkout": "a" * 40,
        "pr_head": "b" * 40,
    }
    jobs: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []

    def produce(shard: int, attempt: int) -> None:
        name = "quality-policy" if shard == 2 else f"quality-shard-{shard}"
        start = f"2026-12-25T1{attempt}:01:00Z"
        end = f"2026-12-25T1{attempt}:02:00Z"
        jobs.append(
            {
                "id": 10 * attempt + shard,
                "name": name,
                "run_id": 23,
                "run_url": "https://api.github.com/repos/org/repo/actions/runs/23",
                "run_attempt": attempt,
                "head_sha": "b" * 40,
                "runner_id": shard,
                "status": "completed",
                "conclusion": "success",
                "created_at": start,
                "started_at": start,
                "completed_at": end,
                "steps": [
                    {
                        "name": "Upload quality evidence",
                        "conclusion": "success",
                        "started_at": start,
                        "completed_at": end,
                    }
                ],
            }
        )
        artifacts.append(
            {
                "id": 100 * attempt + shard,
                "expired": False,
                "digest": "sha256:" + "d" * 64,
                "name": evidence.artifact_name(expected, str(shard)),
                "created_at": end,
                "workflow_run": {"id": 23, "repository_id": 12, "head_sha": "b" * 40},
            }
        )

    for i in range(1, 5):
        produce(i, 1)
    assert [row[0] for row in resolve(expected, jobs, artifacts).values()] == ["1"] * 4
    jobs[-1]["conclusion"] = "failure"
    expected["run_attempt"] = "2"
    for job in jobs[:3]:
        jobs.append(
            job | {"id": job["id"] + 10, "run_attempt": 2, "created_at": "2026-12-25T12:00:00Z"}
        )
    produce(4, 2)
    assert [row[0] for row in resolve(expected, jobs, artifacts).values()] == ["1", "1", "1", "2"]
    for bad_jobs, bad_artifacts in (
        (jobs, artifacts[:-1]),
        (jobs, [*artifacts, artifacts[-1]]),
        ([*jobs, jobs[-1]], artifacts),
        (jobs[:-1], artifacts),
        (jobs[1:], artifacts),
    ):
        with pytest.raises(evidence.EvidenceError):
            resolve(expected, bad_jobs, bad_artifacts)
    for key, value in (
        ("conclusion", "failure"),
        ("run_id", 65),
        ("run_url", "https://api.github.com/repos/org/other/actions/runs/23"),
        ("head_sha", "f" * 40),
        ("steps", list[dict[str, str]]()),
    ):
        with pytest.raises(evidence.EvidenceError):
            resolve(expected, [*jobs[:-1], jobs[-1] | {key: value}], artifacts)
    for key, artifact_value in (
        ("workflow_run", {"id": 23, "repository_id": 42, "head_sha": "b" * 40}),
        ("digest", "sha256:invalid"),
        ("expired", True),
        ("created_at", artifacts[0]["created_at"]),
    ):
        with pytest.raises(evidence.EvidenceError):
            resolve(expected, jobs, [*artifacts[:-1], artifacts[-1] | {key: artifact_value}])


def test_quality_retry_verifies_bytes_before_lane_admission(tmp_path: Path) -> None:
    import zipfile

    from scripts.quality_artifacts import unpack

    archive = tmp_path / "artifact.zip"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("files.json", json.dumps({"start.json": evidence.sha(b"{}")}))
        output.writestr("start.json", b"{}")
    payload = archive.read_bytes()
    with pytest.raises(evidence.EvidenceError):
        unpack(tmp_path / "bad", payload, "sha256:" + "0" * 64)
    target = tmp_path / "ok"
    unpack(target, payload, "sha256:" + evidence.sha(payload))
    evidence.verify_seal(target)
    (target / "start.json").write_text("changed")
    with pytest.raises(evidence.EvidenceError):
        evidence.verify_seal(target)
