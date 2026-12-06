"""Authenticate the original provenance-control fixture without repinning history."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tarfile
import tempfile
from pathlib import Path

from tools.performance_tool_inputs import (
    APPLICABILITY,
    MAP_PATH,
    REPORT_ARCHIVE,
    REPORT_SHA256,
    SPEC_ARCHIVE,
    digest,
)

HISTORICAL_REPORT = "docs/performance/current/source-token-reuse-v1.json.txt"

REVISION = "40a727563355ecd29cc981ad141dd194a5690a99"
INPUT_DIGEST = "5bca782a3ad86167109e6b80f4f18619a7620e3a4383adee58efd557974e85a9"
PROOF_SHA256 = "449161575a758d7e50c062b4610f08805ad3b1c61f085368b19d294b4fc85e84"
MAP_SHA256 = "31ab2200dee42a0d8f72902d51822c4d0f400680b0132aa8466215be2dab86e1"


# Last retained inputs for the historical policy and source-provenance projections.
# These reconstruction exercises never authenticate the live source of a feature PR.
RETAINED_PROJECTION_INPUTS = "b7ca5640d5977d239ecc55b5af15f8f9e8be1e3a"


def projection_input(root: Path, path: str) -> bytes:
    return subprocess.check_output(
        ["git", "show", f"{RETAINED_PROJECTION_INPUTS}:{path}"], cwd=root
    )


def source_scope_projection_input(root: Path) -> bytes:
    """Read the retained predecessor for historical source-scope reconstruction."""
    from tools.performance_wave_frame import BASE as frame_base

    return subprocess.check_output(
        ["git", "show", frame_base + ":tools/source_scope_provenance.py"], cwd=root
    )


def projection_checkout(root: Path, destination: Path, members: tuple[str, ...]) -> None:
    """Materialize a retained source slice for historical admission controls."""
    with tempfile.TemporaryFile() as stream:
        subprocess.run(
            ["git", "archive", RETAINED_PROJECTION_INPUTS, "--", *members],
            cwd=root,
            stdout=stream,
            check=True,
        )
        stream.seek(0)
        with tarfile.open(fileobj=stream) as archive:
            archive.extractall(destination, filter="data")


def archival_fixture(root: Path, destination: Path) -> tuple[dict[str, str], dict[str, object]]:
    paths: dict[str, str] = {}
    tree = subprocess.check_output(["git", "ls-tree", "-r", "-z", REVISION], cwd=root)
    for row in tree.decode().split("\0"):
        if not row:
            continue
        metadata, path = row.split("\t", 1)
        mode, kind, oid = metadata.split()
        if path.startswith(
            ("src/", "tests/", "scripts/", "tools/", "contracts/schemas/")
        ) or path in {
            "uv.lock",
            "pyproject.toml",
            MAP_PATH,
            SPEC_ARCHIVE,
            HISTORICAL_REPORT,
            APPLICABILITY,
        }:
            assert kind == "blob"
            assert mode in {"100644", "100755"}
            paths[path] = oid
    names = sorted(paths)
    payload = subprocess.check_output(
        ["git", "cat-file", "--batch"],
        cwd=root,
        input="".join(paths[name] + "\n" for name in names).encode(),
    )
    offset = 0
    inputs: dict[str, str] = {}
    documents: dict[str, bytes] = {}
    for name in names:
        boundary = payload.index(b"\n", offset)
        oid, kind, length = payload[offset:boundary].decode().split()
        assert oid == paths[name]
        assert kind == "blob"
        start, end = boundary + 1, boundary + 1 + int(length)
        raw = payload[start:end]
        assert payload[end : end + 1] == b"\n"
        offset = end + 1
        if name in {SPEC_ARCHIVE, HISTORICAL_REPORT, APPLICABILITY, MAP_PATH}:
            documents[REPORT_ARCHIVE if name == HISTORICAL_REPORT else name] = raw
        if name not in {SPEC_ARCHIVE, HISTORICAL_REPORT, APPLICABILITY}:
            inputs[name] = hashlib.sha256(raw).hexdigest()
    assert offset == len(payload)
    assert digest(inputs) == INPUT_DIGEST
    assert hashlib.sha256(documents[APPLICABILITY]).hexdigest() == PROOF_SHA256
    assert hashlib.sha256(documents[MAP_PATH]).hexdigest() == MAP_SHA256
    assert hashlib.sha256(documents[REPORT_ARCHIVE]).hexdigest() == REPORT_SHA256
    for name, raw in documents.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    git_dir = (
        subprocess.check_output(["git", "rev-parse", "--absolute-git-dir"], cwd=root)
        .decode()
        .strip()
    )
    (destination / ".git").write_text("gitdir: " + git_dir + "\n", encoding="utf-8")
    return inputs, json.loads(documents[REPORT_ARCHIVE])
