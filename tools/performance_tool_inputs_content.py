"""Compact input identity for current matched external-contract measurements."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from tools import performance_tool_inputs as workload

SCHEMA = "tool-input-content-v1"
HARNESS = frozenset(
    {
        "scripts/ci_attribution_supervisor.py",
        "scripts/check_ci_attribution_supervisor.py",
        "scripts/source_reuse_experiment.py",
    }
)
_SHARED = HARNESS | workload.REQUIRED | {workload.WORKLOAD, "uv.lock", "pyproject.toml"}
_CODE_ROOTS = ("src", "tests", "scripts", "tools")
_INPUT_ROOTS = (*_CODE_ROOTS, "contracts", "schemas", "data")
_INPUT_PREFIXES = tuple(f"{directory}/" for directory in _INPUT_ROOTS)
_CODE_CACHES = frozenset({"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"})


def _selected(path: str) -> bool:
    return path in _SHARED or path.startswith(_INPUT_PREFIXES)


def _object_inventory(root: Path, revision: str) -> dict[str, tuple[str, str]]:
    from tools.performance_policy import git

    entries: dict[str, tuple[str, str]] = {}
    for row in git(root, "ls-tree", "-rz", revision).decode().split("\0"):
        if row:
            identity, path = row.split("\t", 1)
            mode, kind, oid = identity.split()
            if _selected(path):
                if kind != "blob" or mode not in {"100644", "100755"}:
                    raise ValueError(f"Measurement input must be a regular Git file: {path}")
                entries[path] = mode, oid
    return entries


def validate_physical_inventory(root: Path, expected_digest: object) -> None:
    """Check the measured filesystem even when Git ignores a physical input."""
    from tools.performance_policy import canonical_digest, git

    tracked_modes = {}
    for row in git(root, "ls-files", "--stage", "-z").decode().split("\0"):
        if row:
            identity, name = row.split("\t", 1)
            mode, _, stage = identity.split()
            if _selected(name):
                if stage != "0":
                    raise ValueError(f"Unmerged measurement input: {name}")
                tracked_modes[name] = mode
    names = set(tracked_modes)
    for directory in _INPUT_ROOTS:
        source = root / directory
        if source.is_symlink():
            raise ValueError(f"Measurement input directory must not be a symlink: {directory}")
        for folder, directories, files in source.walk():
            if directory in _CODE_ROOTS:
                directories[:] = [name for name in directories if name not in _CODE_CACHES]
            names.update((folder / name).relative_to(root).as_posix() for name in files)

    inventory = {}
    for name in sorted(names):
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Measurement input must be a physical regular file: {name}")
        raw = path.read_bytes()
        oid = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False)
        mode = (
            tracked_modes.get(name, "100644")
            if os.name == "nt"
            else "100755"
            if path.stat().st_mode & stat.S_IXUSR
            else "100644"
        )
        inventory[name] = (mode, oid.hexdigest())
    if canonical_digest(inventory) != expected_digest:
        raise ValueError("Measured physical input inventory differs from committed content.")


def _blob_sha(root: Path, oid: str) -> str:
    from tools.performance_policy import git

    return hashlib.sha256(git(root, "cat-file", "blob", oid)).hexdigest()


def contract_tree(root: Path, revision: str) -> dict[str, str]:
    """Derive the expected generated tree from committed contract bytes."""
    import subprocess

    inventory = {
        path.removeprefix("contracts/"): oid
        for path, (_, oid) in _object_inventory(root, revision).items()
        if path.startswith("contracts/")
    }
    if not inventory:
        raise ValueError("The compared revision has no generated contract tree.")
    received = subprocess.check_output(
        ("git", "cat-file", "--batch"),
        cwd=root,
        input="".join(f"{oid}\n" for oid in inventory.values()).encode(),
    )
    offset = 0
    hashes: dict[str, str] = {}
    for path, oid in inventory.items():
        newline = received.index(b"\n", offset)
        found, kind, size = received[offset:newline].decode().split()
        end = newline + 1 + int(size)
        if found != oid or kind != "blob" or received[end : end + 1] != b"\n":
            raise ValueError("The compared contract blob could not be authenticated.")
        hashes[path] = hashlib.sha256(received[newline + 1 : end]).hexdigest()
        offset = end + 1
    if offset != len(received):
        raise ValueError("Unexpected content in the compared contract tree.")
    return hashes


def comparison_inputs(root: Path, *, base: str, head_input_digest: str) -> dict[str, object]:
    """Bind the actual comparison using content identities and unchanged harness bytes."""
    from tools.performance_policy import canonical_digest

    before = _object_inventory(root, base)
    after = _object_inventory(root, "HEAD")
    if not before.keys() & after.keys() >= _SHARED or any(
        before[path] != after[path] for path in _SHARED
    ):
        raise ValueError("External-contract comparison requires the same harness and dependencies.")
    head_inventory_digest = canonical_digest(after)
    validate_physical_inventory(root, head_inventory_digest)
    shared = {path: _blob_sha(root, after[path][1]) for path in sorted(_SHARED)}
    return {
        "schema": SCHEMA,
        "family": workload.FAMILY,
        "head_input_digest": head_input_digest,
        "inventories_sha256": {
            "base": canonical_digest(before),
            "head": head_inventory_digest,
        },
        "common": shared,
        "common_sha256": canonical_digest(shared),
        "contract_trees_sha256": {
            "base": canonical_digest(contract_tree(root, base)),
            "head": canonical_digest(contract_tree(root, "HEAD")),
        },
    }


def validate_generated_evidence(observed: object, binding: dict[str, object]) -> None:
    trees = workload.input_object(binding["contract_trees_sha256"])
    records = workload.input_object(observed)
    if records.keys() != trees.keys() or any(
        records[side] != [digest] * 3 for side, digest in trees.items()
    ):
        raise ValueError("Three complete matching generated trees are required on both arms.")


def budget_evidence(
    root: Path,
    report: dict[str, object],
    binding: dict[str, object],
    *,
    base: str,
) -> tuple[dict[str, object], dict[str, object]]:
    """Validate compact evidence and supply full tree maps to the existing budget checker."""
    from tools import performance_tool_inputs_v4 as measured
    from tools.performance_policy import canonical_digest

    workload.validate_binding(observed=report.get("input_binding"), expected=binding)
    validate_generated_evidence(report.get("generated_output_binding"), binding)
    trees = {"base": contract_tree(root, base), "head": contract_tree(root, "HEAD")}
    if {side: canonical_digest(tree) for side, tree in trees.items()} != binding[
        "contract_trees_sha256"
    ]:
        raise ValueError("Contract tree changed during validation.")
    # The original numeric/host/sample checker also checks the full tree maps.
    # Reconstruct those maps in memory without requiring a registered V4 scope.
    expanded: dict[str, object] = {
        "schema": measured.SCHEMA,
        "sides": {
            side: {"inventory": {"contracts/" + path: value for path, value in tree.items()}}
            for side, tree in trees.items()
        },
    }
    return (
        {
            **report,
            "input_binding": expanded,
            "generated_output_binding": {side: [tree] * 3 for side, tree in trees.items()},
        },
        expanded,
    )
