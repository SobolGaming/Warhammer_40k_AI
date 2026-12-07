"""Classify the complete exact-checkout diff before the performance lane."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import cast

ROOT = Path(__file__).resolve().parents[1]
REASON = "No performance-sensitive or unclassified changes in the complete checkout diff."
_OPERATION_MAP = "docs/performance/policy-v3/operation-map.json"
_FACTION_PACKS = "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/"
_GENERATED_MANIFEST = _FACTION_PACKS + "generated_manifest.py"
_REGISTRY = "src/warhammer40k_core/rules/source_authority_registry.json"
_REGISTRY_LOADER = _REGISTRY.removesuffix(".json") + ".py"
_REGISTRY_PIN = re.compile(
    rb'^EXPECTED_SOURCE_AUTHORITY_REGISTRY_SHA256 = \(\r?\n    "([0-9a-f]{64})"\r?\n\)$',
    re.MULTILINE,
)
_EXEMPT_PREFIXES = (
    "tests/",
    "data/",
    "docs/",
    "ci/",
    "contracts/",
    "conformance/",
    "src/warhammer40k_core/ai/",
    "src/warhammer40k_core/rules/source_packages/",
)
_EXEMPT_FILES = frozenset(
    {
        "AGENTS.md",
        "FACTION_INTEGRATION.md",
        "README.md",
        "src/warhammer40k_core/_engine_build_manifest.json",
        _GENERATED_MANIFEST,
        "src/warhammer40k_core/rules/rule_ir.py",
        "src/warhammer40k_core/rules/source_authority_registry.json",
        ".github/workflows/ci.yml",
        "scripts/build_test_shards.py",
        "scripts/live_behavioral_shards.py",
        "scripts/performance_scope.py",
        "scripts/quality_evidence.py",
        "scripts/quality_runner.py",
        "scripts/run_behavioral_coverage.sh",
        "scripts/build_external_contract.py",
        "scripts/check_performance_policy.py",
        "scripts/measure_vyper_source_binding.py",
        "tools/performance_tool_inputs_content.py",
    }
)
_OFFLINE_GENERATORS = frozenset(
    {
        "cross_source_semantic_equivalence.py",
        "generate_ability_support_matrix.py",
        "generate_faction_content_scaffold.py",
    }
)


def _is_offline_generator(path: str) -> bool:
    directory, _, name = path.rpartition("/")
    return directory == "tools" and (
        name in _OFFLINE_GENERATORS or fnmatch.fnmatchcase(name, "generate_*_catalog.py")
    )


def _git_bytes(root: Path, *args: str) -> bytes:
    return subprocess.check_output(("git", *args), cwd=root)


def _git(root: Path, *args: str) -> str:
    return _git_bytes(root, *args).decode("utf-8")


def _registry_loader_without_pin(root: Path, revision: str) -> bytes | None:
    try:
        loader = _git_bytes(root, "show", f"{revision}:{_REGISTRY_LOADER}")
        registry = _git_bytes(root, "show", f"{revision}:{_REGISTRY}")
    except subprocess.CalledProcessError:
        return None
    pins = tuple(_REGISTRY_PIN.finditer(loader))
    if len(pins) != 1 or pins[0][1] != hashlib.sha256(registry).hexdigest().encode():
        return None
    start, end = pins[0].span(1)
    return loader[:start] + loader[end:]


def _category_exempts(root: Path, path: str, base: str, head: str) -> bool:
    if path.startswith(_FACTION_PACKS):
        package, _, member = path.removeprefix(_FACTION_PACKS).partition("/")
        if member and package != "common":
            return True
    if path == _REGISTRY_LOADER:
        old = _registry_loader_without_pin(root, base)
        return old is not None and old == _registry_loader_without_pin(root, head)
    return path in _EXEMPT_FILES or path.startswith(_EXEMPT_PREFIXES) or _is_offline_generator(path)


def _mandatory_operations(
    root: Path, revision: str
) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    parsed: object = json.loads(_git_bytes(root, "show", f"{revision}:{_OPERATION_MAP}"))
    operations: object = cast(dict[str, object], parsed)["operations"]
    if not isinstance(operations, dict):
        raise TypeError("Invalid performance operation map.")
    selectors = []
    for row in cast(dict[str, dict[str, object]], operations).values():
        if row["mandatory"] is not True or row["sensitive"] is not True:
            continue
        paths, owners = row["paths"], row["owners"]
        if not all(
            isinstance(group, list) and group and all(isinstance(item, str) for item in group)
            for group in (paths, owners)
        ):
            raise ValueError("Invalid mandatory operation selectors.")
        selectors.append((tuple(cast(list[str], paths)), tuple(cast(list[str], owners))))
    return selectors


def _generated_path_table(node: ast.stmt) -> bool:
    """Recognize the generated faction-to-module dictionary without evaluating code."""
    if not (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == "_CURRENT_FACTION_MODULE_PATHS"
        and isinstance(node.value, ast.Dict)
    ):
        return False
    for key, value in zip(node.value.keys, node.value.values, strict=True):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            return False
        match value:
            case ast.Constant(value=str()):
                pass
            case ast.JoinedStr(
                values=[
                    ast.FormattedValue(value=ast.Name(id="_BASE"), conversion=-1, format_spec=None),
                    ast.Constant(value=str()),
                ]
            ):
                pass
            case _:
                return False
    return True


def _source_owners(source: bytes | None, *, generated_manifest: bool) -> dict[str, list[str]]:
    """Use the policy's function, class, method and module owner boundaries."""
    if source is None:
        return {}
    owners: dict[str, list[str]] = {}
    module = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owners.setdefault(node.name, []).append(ast.dump(node))
        elif isinstance(node, ast.ClassDef):
            metadata = []
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    owners.setdefault(f"{node.name}.{member.name}", []).append(ast.dump(member))
                else:
                    metadata.append(member)
            node.body = metadata
            owners.setdefault(node.name, []).append(ast.dump(node))
        elif not (generated_manifest and _generated_path_table(node)):
            module.append(node)
    owners["@module"] = [ast.dump(ast.Module(body=module, type_ignores=[]))]
    return owners


def _changes_mandatory_owner(
    root: Path,
    path: str,
    status: str,
    base: str,
    head: str,
    operations: list[tuple[tuple[str, ...], tuple[str, ...]]],
) -> bool:
    patterns = {
        owner
        for paths, owners in operations
        if any(fnmatch.fnmatchcase(path, pattern) for pattern in paths)
        for owner in owners
    }
    generated = path == _GENERATED_MANIFEST
    if not patterns and not generated:
        return False
    if status not in {"A", "D", "M"}:
        return True
    before = None if status == "A" else _git_bytes(root, "show", f"{base}:{path}")
    after = None if status == "D" else _git_bytes(root, "show", f"{head}:{path}")
    old = _source_owners(before, generated_manifest=generated)
    new = _source_owners(after, generated_manifest=generated)
    return any(
        old.get(owner) != new.get(owner)
        and (generated or any(fnmatch.fnmatchcase(owner, pattern) for pattern in patterns))
        for owner in old.keys() | new.keys()
    )


def skip_receipt(root: Path, base_ref: str, pr_head: str | None) -> dict[str, object] | None:
    base = _git(root, "rev-parse", "--verify", "--end-of-options", f"{base_ref}^{{commit}}").strip()
    head = _git(root, "rev-parse", "HEAD").strip()
    if base == head:
        raise ValueError("Performance scope requires a base distinct from the tested checkout.")
    _git(root, "merge-base", "--is-ancestor", base, head)
    if pr_head is not None:
        pr_head = _git(
            root, "rev-parse", "--verify", "--end-of-options", f"{pr_head}^{{commit}}"
        ).strip()
        _git(root, "merge-base", "--is-ancestor", pr_head, head)
    if _git(root, "status", "--porcelain=v1", "--untracked-files=normal"):
        raise ValueError("Performance scope requires a clean committed checkout.")
    # Treat renames as removal plus addition so we inspect both endpoints.
    diff = _git(root, "diff", "--name-status", "--no-renames", "-z", base, head, "--")
    members = diff.split("\0")[:-1]
    changes = dict(zip(members[1::2], members[::2], strict=True))
    paths = sorted(changes)
    if any(not _category_exempts(root, path, base, head) for path in paths):
        return None
    python_changes = [
        path
        for path in paths
        if path.endswith(".py") and (path.startswith("src/") or _is_offline_generator(path))
    ]
    if python_changes:
        try:
            operations = _mandatory_operations(root, base)
            if _OPERATION_MAP in changes:
                operations.extend(_mandatory_operations(root, head))
            if any(
                _changes_mandatory_owner(root, path, changes[path], base, head, operations)
                for path in python_changes
            ):
                return None
        except subprocess.CalledProcessError, SyntaxError, ValueError, TypeError, KeyError:
            return None
    return {
        "schema": "performance-scope-v1",
        "status": "skipped",
        "reason": REASON,
        "base_revision": base,
        "checkout_head": head,
        "pull_request_head": pr_head,
        "changed_paths": paths,
    }


def write_skip_receipt(output: Path, receipt: dict[str, object]) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(receipt, indent=2) + "\n"
    output.write_text(text, encoding="utf-8")
    attempts = output.parent / "performance-attempts"
    attempts.mkdir(exist_ok=True)
    (attempts / "not-applicable.json").write_text(text, encoding="utf-8")
    print(text, end="")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", required=True)
    parser.add_argument("--pr-head")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    receipt = skip_receipt(ROOT, args.base_ref, args.pr_head or None)
    if receipt is not None:
        write_skip_receipt(args.output, receipt)
    if receipt is None:
        print("Performance assessment and serial smoke required by the checkout diff.")
    if args.github_output is not None:
        with args.github_output.open("a", encoding="utf-8") as handle:
            handle.write(f"required={'false' if receipt is not None else 'true'}\n")


if __name__ == "__main__":
    main()
