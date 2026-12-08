"""Diff-bound performance applicability; measurements never enter engine state."""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import math
import statistics
import subprocess
from pathlib import Path
from typing import cast

from tools.performance_order103_exception import RECOGNITION, validate_owner_recognition
from tools.performance_preflight import owner_proof
from tools.performance_s25_rule_semantics import s25_rule_semantics_smoke_operations
from tools.performance_tool_inputs import binding_enabled, validate_binding

POLICY = "rules-engine-performance-v3"
ASSESSMENT = "docs/performance/change-assessment.json"
MAP = "docs/performance/policy-v3/operation-map.json"
ORDER108_SCOPE = "docs/performance/policy-v3/order108-rule-semantics.json"
ORDER115_SCOPE = "docs/performance/policy-v3/order115-rule-semantics.json"
ORDER116_SCOPE = "docs/performance/policy-v3/order116-rule-semantics.json"
ORDER126_SCOPE = "docs/performance/policy-v3/order126-rule-semantics.json"
ORDER128_SCOPE = "docs/performance/policy-v3/order128-rule-semantics.json"
ORDER131_SCOPE = "docs/performance/policy-v3/order131-rule-semantics.json"
ORDER132_SCOPE = "docs/performance/policy-v3/order132-rule-semantics.json"
D04_SCOPE = "docs/performance/policy-v3/d04-rule-semantics.json"
D12_SCOPE = "docs/performance/policy-v3/d12-rule-semantics.json"
D02_SCOPE = "docs/performance/policy-v3/d02-rule-semantics.json"
CATEGORIES = frozenset(
    {
        "governance",
        "rule_semantics",
        "algorithm_or_search",
        "cache_policy",
        "serialization_or_replay_work",
        "hot_query_or_data_structure",
        "measured_workload",
        "dependency_environment",
    }
)
DETAILED = CATEGORIES - {"governance", "rule_semantics", "dependency_environment"}


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_digest(value: object) -> str:
    return digest(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    )


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(
        ["git", "-c", f"safe.directory={root.as_posix()}", *args], cwd=root
    )


def object_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Expected a JSON object with string keys.")
    return cast(dict[str, object], value)


def read_object(path: Path) -> dict[str, object]:
    return object_value(json.loads(path.read_text(encoding="utf-8")))


def _keys(value: dict[str, object], expected: set[str]) -> None:
    if value.keys() != expected:
        raise ValueError(f"Unexpected or missing performance fields: {value.keys() ^ expected}")


def _strings(value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("Expected a list of strings.")
    result = cast(list[str], value)
    if len(set(result)) != len(result):
        raise ValueError("Duplicate performance obligation.")
    return result


@owner_proof
def owner_hashes(path: str, content: bytes | None) -> dict[str, str]:
    if content is None:
        return {}
    if not path.endswith(".py"):
        return {"@document": digest(content)}
    tree = ast.parse(content)
    owners: dict[str, str] = {}
    module = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owners[node.name] = digest(ast.dump(node, include_attributes=False).encode())
        elif isinstance(node, ast.ClassDef):
            # Class metadata and methods remain separately reviewable owners.
            methods = [
                n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            for method in methods:
                owners[f"{node.name}.{method.name}"] = digest(ast.dump(method).encode())
            method_identities = {id(method) for method in methods}
            node.body = [n for n in node.body if id(n) not in method_identities]
            owners[node.name] = digest(ast.dump(node).encode())
        else:
            module.append(node)
    owners["@module"] = digest(ast.dump(ast.Module(body=module, type_ignores=[])).encode())
    return owners


def changed_inputs(root: Path, base_ref: str) -> tuple[str, dict[str, object]]:
    """Use explicit reachable base and actual tracked/untracked working bytes.

    Exactly one self-describing artifact is omitted from its own input hash. Its
    contents, base, coverage, and policy/map identity are still validated below.
    """
    base = git(root, "rev-parse", "--verify", f"{base_ref}^{{commit}}").decode().strip()
    git(root, "merge-base", "--is-ancestor", base, "HEAD")
    old_names = set(git(root, "ls-tree", "-r", "--name-only", "-z", base).decode().split("\0")) - {
        ""
    }
    current_names = set(
        git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        .decode()
        .split("\0")
    ) - {""}
    changed: dict[str, object] = {}
    # Git's path diff is only an optimization; untracked additions are included.
    names = set(git(root, "diff", "--name-only", "-z", base).decode().split("\0")) - {""}
    names |= current_names - old_names
    for name in sorted(names - {ASSESSMENT}):
        before = git(root, "show", f"{base}:{name}") if name in old_names else None
        path = root / name
        after = path.read_bytes() if path.is_file() else None
        # Git checkout line-ending conversion is not a semantic input change.
        if (
            before is not None
            and after is not None
            and before.replace(b"\r\n", b"\n") == after.replace(b"\r\n", b"\n")
        ):
            continue
        old_owners, new_owners = owner_hashes(name, before), owner_hashes(name, after)
        changed[name] = {
            "before_sha256": digest(before) if before is not None else None,
            "after_sha256": digest(after) if after is not None else None,
            "owners": {
                key: {"before": old_owners.get(key), "after": new_owners.get(key)}
                for key in sorted(old_owners.keys() | new_owners.keys())
                if old_owners.get(key) != new_owners.get(key)
            },
        }
    return base, changed


def runtime_inputs(root: Path) -> dict[str, str]:
    """Bind measurement code, all fixture dependencies and runtime/dependency data."""
    names = (
        git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        .decode()
        .split("\0")
    )
    return {
        name: digest((root / name).read_bytes())
        for name in sorted(set(names))
        if name
        and (root / name).is_file()
        and (
            name.startswith(("src/", "tests/", "scripts/", "tools/", "contracts/schemas/"))
            or name in {"uv.lock", "pyproject.toml", MAP}
        )
    }


def _governance(path: str) -> bool:
    return path in {
        "AGENTS.md",
        "scripts/quality_evidence.py",
        "scripts/quality_reporter.py",
        "scripts/quality_runner.py",
        "tools/quality_runtime_successor.py",
        "ci/quality_shards/all.txt",
        "ci/quality_shards/prototype-comparison-deferred.args",
        "ci/quality_shards/baseline-ci53.txt",
        "ci/quality_shards/shard-1.txt",
        "ci/quality_shards/shard-1-modules.txt",
        "ci/quality_shards/shard-2.txt",
        "ci/quality_shards/shard-2-modules.txt",
        "ci/quality_shards/shard-3.txt",
        "ci/quality_shards/shard-3-modules.txt",
        "ci/quality_shards/shard-4.txt",
        "ci/quality_shards/shard-4-modules.txt",
        "README.md",
        ".pre-commit-config.yaml",
        ".gitignore",
        "tools/thousand_sons_perils_preservation.py",
        "data/source_audits/order135/current-inventory-category-migration.json",
    } or path.startswith(
        (
            "docs/",
            ".github/",
            "tests/code_quality/",
            "tools/performance_",
            "tests/performance_evidence_helpers.py",
            "tests/performance_fixture_migration_helpers.py",
            "scripts/check_performance_policy.py",
            "scripts/performance_smoke.py",
        )
    )


def _order108_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Recognize only the owner's exact Order108 terrain-rule repair.

    File and owner hashes authenticate the whole changed row. This affects only
    detailed-family selection; mandatory mappings and live gates still apply.
    """
    if base != "eebdaa2ccadef14b6115aea7caea3cb1c89eb564" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER108_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset({"geometry-search", "visibility-query"})


def _order115_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the authorized absent-M rule repair to its exact changed owner bytes."""
    if base != "7c4765c9e95232c3343abb5130d60c98fe18348c" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER115_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _order116_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the authorized additional-mortal Core seam to exact changed owner bytes."""
    if base != "3b8a29a8fa5a0ddb24e87e0e7a7a76be34c361a2" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER116_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _order126_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the scoped sequential-occupancy rule repair to exact owner bytes."""
    if base != "ab79049bbd52b8da7291d1e37f742c3d49c6afb9" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER126_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _order128_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the owner's bounded whole-model setup rule repair to exact owner bytes."""
    if base != "447d5c34a4fba4ce1605cb494de7badb5304af3e" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER128_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _order131_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the selected objective rule repair to exact changed owner bytes."""
    if base != "5fbde3291e10b0a71fb50c64735e6b8a04cd29e0" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER131_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _order132_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the selected inclusive circular setup repair to exact owner bytes."""
    if base != "f054b52fe912875bfe425cf875de3756294b5c7b" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / ORDER132_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def _d04_smoke_operations(*, base: str, path: str, category: str, change: object) -> frozenset[str]:
    """Bind the selected Combat status correction to its exact source/owner bytes."""
    if base != "7a2da43900757b57ced6b11db4a6e011b7f1297d" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / D04_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def ec_current_rule_semantics_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the two necessary current-source admissions to exact reviewed owner bytes."""
    operations = {
        "tools/ability_support_sources.py": "qualification40-exact-b0712fa66a9cc38e",
        "tools/source_scope_provenance.py": "registered-source-provenance-projection",
    }
    if (
        base != "1e2a8cdee1964bccd638c34e2ccb72ea5ead01ac"
        or path not in operations
        or category != "rule_semantics"
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/ec-current-source-smoke-scope.json"
    )
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    if object_value(scope["smoke_operations"]).get(path) != [operations[path]]:
        raise ValueError("Current EC smoke scope must retain each sole exact operation.")
    return frozenset({operations[path]})


def sorcerer_source_rule_semantics_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the finite current-source admissions to exact reviewed owner bytes."""
    operations = {
        "tools/ability_support_sources.py": "qualification40-exact-b0712fa66a9cc38e",
        "tools/generate_ability_support_matrix.py": "qualification40-exact-ded6452f144f095b",
        "tools/source_scope_provenance.py": "registered-source-provenance-projection",
    }
    if (
        base != "7827235d328bf5b82201c8fece29dab7356ba3e3"
        or path not in operations
        or category != "rule_semantics"
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/sorcerer-source-smoke-scope.json"
    )
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    if object_value(scope["smoke_operations"]).get(path) != [operations[path]]:
        raise ValueError("Sorcerer source smoke scope must retain each sole exact operation.")
    return frozenset({operations[path]})


def aeldari_current_source_rule_semantics_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Recognize only exact Aeldari source admission and historical-base registration."""
    operations = {
        "tools/ability_support_sources.py": "qualification40-exact-b0712fa66a9cc38e",
        "tools/source_scope_provenance.py": "registered-source-provenance-projection",
    }
    owner_sets = {
        "tools/ability_support_sources.py": {
            "@module",
            "ability_support_index_inputs",
            "load_ability_support_sources",
        },
        "tools/source_scope_provenance.py": {"@module", "current_ec_overlay_provenance"},
    }
    scope_names = {
        "5e26b4b4791d0c25579faebc28394ec25bb38b24": "aeldari-current-source-smoke-scope.json",
        "675c3b2274c85e7b1926882648f717bd9ab09feb": "banshee-eldrad-source-smoke-scope.json",
    }
    if base not in scope_names or path not in operations or category != "rule_semantics":
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1] / "docs/performance/policy-v3" / scope_names[base]
    )
    _keys(scope, {"base", "changes", "smoke_operations", "source_obligation", "unchanged_work"})
    bindings = object_value(scope["changes"])
    _keys(bindings, set(operations))
    for binding_path, raw_binding in bindings.items():
        binding = object_value(raw_binding)
        _keys(binding, {"before_sha256", "after_sha256", "owners"})
        owners = object_value(binding["owners"])
        _keys(owners, owner_sets[binding_path])
        file_hashes = {"before": binding["before_sha256"], "after": binding["after_sha256"]}
        for value in (file_hashes, *owners.values()):
            hashes = object_value(value)
            _keys(hashes, {"before", "after"})
            if any(
                not isinstance(digest_value, str)
                or len(digest_value) != 64
                or any(character not in "0123456789abcdef" for character in digest_value)
                for digest_value in hashes.values()
            ):
                raise ValueError("Aeldari source smoke scope requires exact file and owner hashes.")
    if object_value(scope["smoke_operations"]) != {
        name: [operation] for name, operation in operations.items()
    }:
        raise ValueError("Aeldari source smoke scope must retain each sole exact operation.")
    if scope["base"] != base or bindings[path] != change:
        return frozenset()
    return frozenset({operations[path]})


def starfang_deep_strike_policy_predecessor(raw: bytes) -> bytes:
    """Authenticate the finite source-only admissions before historical policy proofs."""
    before = "faa07162fff82c6d960d0f8288f8438f8d1bf8b726a502207b941c228eb8002c"
    if digest(raw) == before:
        return raw
    from tools.performance_daemons_final import daemons_final_policy_predecessor
    from tools.performance_daemons_native import daemons_native_policy_predecessor
    from tools.performance_daemons_next import daemons_next_policy_predecessor
    from tools.performance_private_randomness import private_randomness_policy_predecessor
    from tools.performance_wave_frame import wave_frame_policy_predecessor

    raw = private_randomness_policy_predecessor(raw)
    raw = daemons_final_policy_predecessor(raw)
    raw = daemons_next_policy_predecessor(raw)
    raw = daemons_native_policy_predecessor(raw)
    raw = wave_frame_policy_predecessor(raw)
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/starfang-deep-strike-smoke-scope.json"
    )
    proof = object_value(scope["policy_successor"])
    _keys(
        proof,
        {
            "before_sha256",
            "after_sha256",
            "function_block_sha256",
            "union_call_sha256",
            "predecessor_call_sha256",
        },
    )
    error = "Core description policy: Whispering Web successor: Starfang/Deep Strike"
    if any(
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
        for value in proof.values()
    ):
        raise ValueError(f"{error} requires exact proof hashes.")
    if proof["before_sha256"] != before or digest(raw) != proof["after_sha256"]:
        raise ValueError(f"{error} policy successor bytes drifted.")
    start = raw.index(b"def starfang_deep_strike_policy_predecessor(")
    end = raw.index(b"\ndef whispering_web_policy_predecessor(", start) + 1
    block = raw[start:end]
    call = (
        b"            | starfang_deep_strike_smoke_operations(\n"
        b"                base=base, path=path, category=category, change=changes[path]\n"
        b"            )\n"
    )
    predecessor = b"    raw = starfang_deep_strike_policy_predecessor(raw)\n"
    if any(
        raw.count(part) != 1 or digest(part) != proof[key]
        for part, key in (
            (block, "function_block_sha256"),
            (call, "union_call_sha256"),
            (predecessor, "predecessor_call_sha256"),
        )
    ):
        raise ValueError(f"{error} policy registration drifted.")
    prior = raw.replace(block, b"", 1).replace(call, b"", 1).replace(predecessor, b"", 1)
    if digest(prior) != before:
        raise ValueError(f"{error} policy predecessor bytes drifted.")
    return prior


def starfang_deep_strike_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the exact source inputs, description hook and closed provenance admission."""
    sources = "tools/ability_support_sources.py"
    generator = "tools/generate_ability_support_matrix.py"
    provenance = "tools/source_scope_provenance.py"
    controls = "tests/code_quality/test_registered_source_scopes.py"
    operations = {
        sources: "qualification40-exact-b0712fa66a9cc38e",
        generator: "qualification40-exact-ded6452f144f095b",
        provenance: "registered-source-provenance-projection",
        controls: "registered-source-scope-regression-controls",
    }
    if (
        base != "79a27e4a26e180a28457712818d47e274df7c99a"
        or category != "rule_semantics"
        or path not in operations
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/starfang-deep-strike-smoke-scope.json"
    )
    _keys(
        scope,
        {
            "base",
            "changes",
            "smoke_operations",
            "source_obligation",
            "unchanged_work",
            "policy_successor",
            "helper_move_proof",
        },
    )
    starfang_deep_strike_policy_predecessor(Path(__file__).read_bytes())
    bindings = object_value(scope["changes"])
    _keys(bindings, set(operations))
    proof = object_value(scope["helper_move_proof"])
    if (
        canonical_digest(proof)
        != "88e58238d33c8132d272849df2da4e628edc19ba6a0015d4f26f5804e93a2534"
        or proof["source_change"] != bindings[controls]
        or proof["helper_sha256"]
        != digest(
            (
                Path(__file__).resolve().parents[1] / "tests/support/source_provenance.py"
            ).read_bytes()
        )
    ):
        raise ValueError("Starfang/Deep Strike exact helper-move proof drifted.")
    deleted = {"_historical_report", "historical_snapshot_inputs", "retired_identity_tokens"}
    expected_owners = {
        sources: {"@module", "ability_support_index_inputs", "load_ability_support_sources"},
        generator: {"@module", "_ability_support_catalog_package"},
        provenance: {"@module", "current_ec_overlay_provenance"},
        controls: deleted
        | {
            "@module",
            "test_banshee_eldrad_provenance_successor_preserves_exact_base_and_original_chain",
            "test_old_scope_binding_is_retained_but_cannot_qualify_new_scope",
        },
    }
    for selected, value in bindings.items():
        binding = object_value(value)
        _keys(binding, {"before_sha256", "after_sha256", "owners"})
        owners = object_value(binding["owners"])
        _keys(owners, expected_owners[selected])
        file_hashes = {"before": binding["before_sha256"], "after": binding["after_sha256"]}
        for owner, pair_value in {"@file": file_hashes, **owners}.items():
            pair = object_value(pair_value)
            _keys(pair, {"before", "after"})
            if selected == controls and owner in deleted:
                if pair["after"] is not None:
                    raise ValueError("Starfang/Deep Strike exact moved owner must be deleted.")
                pair = {"before": pair["before"]}
            if any(
                not isinstance(value, str)
                or len(value) != 64
                or any(character not in "0123456789abcdef" for character in value)
                for value in pair.values()
            ):
                raise ValueError("Starfang/Deep Strike smoke scope requires exact hashes.")
    if object_value(scope["smoke_operations"]) != {
        selected: [operation] for selected, operation in operations.items()
    }:
        raise ValueError("Starfang/Deep Strike smoke scope requires each sole exact operation.")
    if scope["base"] != base or bindings[path] != change:
        return frozenset()
    return frozenset({operations[path]})


def whispering_web_policy_predecessor(raw: bytes) -> bytes:
    """Authenticate the bounded source-rule registration and reconstruct prior bytes."""
    before = "a5c9691703b61c3d6689c5c388f3e86de3082b25ebd2e6aa8ab1c5b8c39e64af"
    if digest(raw) == before:
        return raw
    raw = starfang_deep_strike_policy_predecessor(raw)
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/whispering-web-smoke-scope.json"
    )
    proof = object_value(scope["policy_successor"])
    _keys(
        proof,
        {
            "before_sha256",
            "after_sha256",
            "function_block_sha256",
            "union_call_sha256",
            "predecessor_call_sha256",
        },
    )
    if any(
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
        for value in proof.values()
    ):
        raise ValueError("Core description policy: Whispering Web requires exact proof hashes.")
    if proof["before_sha256"] != before or digest(raw) != proof["after_sha256"]:
        raise ValueError("Core description policy: Whispering Web successor bytes drifted.")
    start = raw.index(b"def whispering_web_policy_predecessor(")
    end = raw.index(b"\ndef core_description_policy_predecessor(", start) + 1
    block = raw[start:end]
    call = (
        b"            | whispering_web_smoke_operations(\n"
        b"                base=base, path=path, category=category, change=changes[path]\n"
        b"            )\n"
    )
    predecessor = b"    raw = whispering_web_policy_predecessor(raw)\n"
    if any(
        raw.count(part) != 1 or digest(part) != proof[key]
        for part, key in (
            (block, "function_block_sha256"),
            (call, "union_call_sha256"),
            (predecessor, "predecessor_call_sha256"),
        )
    ):
        raise ValueError("Core description policy: Whispering Web registration drifted.")
    prior = raw.replace(block, b"", 1).replace(call, b"", 1).replace(predecessor, b"", 1)
    if digest(prior) != before:
        raise ValueError("Core description policy: Whispering Web predecessor bytes drifted.")
    return prior


def whispering_web_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Recognize only the exact current source repair and its required source input."""
    completion = "src/warhammer40k_core/engine/attack_completion_triggers.py"
    shooting = "src/warhammer40k_core/engine/phases/shooting_handler.py"
    sources = "tools/ability_support_sources.py"
    operations = {
        completion: "cumulative-exact-008",
        shooting: "order103-src-warhammer40k_core-engine-phases-shooting_handler",
        sources: "qualification40-exact-b0712fa66a9cc38e",
    }
    if (
        base != "3aadf2721f23381cb57088f63ad8e79d19599cbd"
        or category != "rule_semantics"
        or path not in operations
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/whispering-web-smoke-scope.json"
    )
    _keys(
        scope,
        {
            "base",
            "changes",
            "smoke_operations",
            "source_obligation",
            "unchanged_work",
            "policy_successor",
        },
    )
    whispering_web_policy_predecessor(Path(__file__).read_bytes())
    bindings = object_value(scope["changes"])
    _keys(bindings, set(operations))
    expected_owners = {
        completion: {
            "_model_context_for_trigger",
            "attack_context_for_trigger",
            "observe_attack_completion",
        },
        shooting: {
            "@module",
            "ShootingPhaseHandler.advance_out_of_phase_shooting_if_needed",
            "ShootingPhaseHandler.begin_phase",
        },
        sources: {"ability_support_index_inputs"},
    }
    for selected, value in bindings.items():
        binding = object_value(value)
        _keys(binding, {"before_sha256", "after_sha256", "owners"})
        owners = object_value(binding["owners"])
        _keys(owners, expected_owners[selected])
        pairs = {
            "@file": {"before": binding["before_sha256"], "after": binding["after_sha256"]},
            **owners,
        }
        for owner, pair_value in pairs.items():
            pair = object_value(pair_value)
            _keys(pair, {"before", "after"})
            for direction, value in pair.items():
                if (
                    selected == completion
                    and owner == "_model_context_for_trigger"
                    and direction == "before"
                ):
                    if value is not None:
                        raise ValueError(
                            "Whispering Web new completion owner must have no predecessor."
                        )
                    continue
                if (
                    not isinstance(value, str)
                    or len(value) != 64
                    or any(character not in "0123456789abcdef" for character in value)
                ):
                    raise ValueError("Whispering Web smoke scope requires exact hashes.")
    if object_value(scope["smoke_operations"]) != {
        selected: [operation] for selected, operation in operations.items()
    }:
        raise ValueError("Whispering Web smoke scope requires each sole exact operation.")
    if scope["base"] != base or bindings[path] != change:
        return frozenset()
    return frozenset({operations[path]})


def core_description_policy_predecessor(raw: bytes) -> bytes:
    """Authenticate this bounded registration before applying historical policy proofs."""
    raw = whispering_web_policy_predecessor(raw)
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/core-description-smoke-scope.json"
    )
    proof = object_value(scope["policy_successor"])
    _keys(proof, {"before_sha256", "after_sha256", "function_block_sha256", "union_call_sha256"})
    if digest(raw) != proof["after_sha256"]:
        raise ValueError("Core description policy successor bytes drifted.")
    start = raw.index(b"def core_description_policy_predecessor(")
    end = raw.index(b"\ndef deadly_demise_description_smoke_operations(", start) + 1
    block = raw[start:end]
    call = (
        b"            | core_description_smoke_operations(\n"
        b"                base=base, path=path, category=category, change=changes[path]\n"
        b"            )\n"
    )
    old = b'proof["after_sha256"] != digest(Path(__file__).read_bytes())'
    new = (
        b'proof["after_sha256"]\n'
        b"        != digest(core_description_policy_predecessor(Path(__file__).read_bytes()))"
    )
    if (
        raw.count(block) != 1
        or raw.count(call) != 1
        or raw.count(new) != 1
        or digest(block) != proof["function_block_sha256"]
        or digest(call) != proof["union_call_sha256"]
    ):
        raise ValueError("Core description policy registration drifted.")
    prior = raw.replace(block, b"", 1).replace(call, b"", 1).replace(new, old, 1)
    if (
        digest(prior) != proof["before_sha256"]
        or proof["before_sha256"]
        != "78b0fb430315e772f592ae1cd01e95df78ceb98ca4ed91ee9ba74bb87a58efb9"
    ):
        raise ValueError("Core description policy predecessor bytes drifted.")
    return prior


def core_description_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Recognize only this exact base and current description boundary change."""
    selected_path = "tools/generate_ability_support_matrix.py"
    operation = "qualification40-exact-ded6452f144f095b"
    if (
        base != "b27c5d4e5f75dd7f89353a968a88d1b24b2681a4"
        or path != selected_path
        or category != "rule_semantics"
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/core-description-smoke-scope.json"
    )
    _keys(
        scope,
        {
            "base",
            "changes",
            "smoke_operations",
            "source_obligation",
            "unchanged_work",
            "policy_successor",
        },
    )
    core_description_policy_predecessor(Path(__file__).read_bytes())
    bindings = object_value(scope["changes"])
    _keys(bindings, {selected_path})
    binding = object_value(bindings[selected_path])
    _keys(binding, {"before_sha256", "after_sha256", "owners"})
    owners = object_value(binding["owners"])
    _keys(owners, {"@module", "_ability_support_catalog_package"})
    for value in (
        {"before": binding["before_sha256"], "after": binding["after_sha256"]},
        *owners.values(),
    ):
        pair = object_value(value)
        _keys(pair, {"before", "after"})
        if any(
            not isinstance(value, str)
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in pair.values()
        ):
            raise ValueError("Core description smoke scope requires exact hashes.")
    if object_value(scope["smoke_operations"]) != {selected_path: [operation]}:
        raise ValueError("Core description smoke scope requires its sole exact operation.")
    if scope["base"] != base or binding != change:
        return frozenset()
    return frozenset({operation})


def deadly_demise_description_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Recognize only the exact current descriptor transcription declaration."""
    selected_path = "tools/generate_ability_support_matrix.py"
    operation = "qualification40-exact-ded6452f144f095b"
    if (
        base != "b9d5a54999e9d014cd823a7d2d5c654f05ba2666"
        or path != selected_path
        or category != "rule_semantics"
    ):
        return frozenset()
    scope = read_object(
        Path(__file__).resolve().parents[1]
        / "docs/performance/policy-v3/deadly-demise-description-smoke-scope.json"
    )
    _keys(
        scope,
        {
            "base",
            "changes",
            "smoke_operations",
            "source_obligation",
            "unchanged_work",
            "policy_successor",
        },
    )
    proof = object_value(scope["policy_successor"])
    _keys(proof, {"before_sha256", "after_sha256", "function_block_sha256", "union_call_sha256"})
    if (
        proof["before_sha256"] != "8b64320d7e27669a897dc2e441acea3f9c0e37a6629841f3468e03a140f9cd63"
        or proof["after_sha256"]
        != digest(core_description_policy_predecessor(Path(__file__).read_bytes()))
        or any(
            not isinstance(value, str)
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in proof.values()
        )
    ):
        raise ValueError("Descriptor policy source proof drifted.")
    bindings = object_value(scope["changes"])
    _keys(bindings, {selected_path})
    binding = object_value(bindings[selected_path])
    _keys(binding, {"before_sha256", "after_sha256", "owners"})
    owners = object_value(binding["owners"])
    _keys(owners, {"@module", "_ability_support_catalog_package"})
    hashes = (
        {"before": binding["before_sha256"], "after": binding["after_sha256"]},
        *owners.values(),
    )
    for value in hashes:
        pair = object_value(value)
        _keys(pair, {"before", "after"})
        if any(
            not isinstance(digest_value, str)
            or len(digest_value) != 64
            or any(character not in "0123456789abcdef" for character in digest_value)
            for digest_value in pair.values()
        ):
            raise ValueError("Descriptor smoke scope requires exact file and owner hashes.")
    if object_value(scope["smoke_operations"]) != {selected_path: [operation]}:
        raise ValueError("Descriptor smoke scope must retain its sole exact operation.")
    if scope["base"] != base or bindings[path] != change:
        return frozenset()
    return frozenset({operation})


def d12_rule_semantics_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind D12 identity and required continuation repairs to exact owner bytes."""
    if base != "35768d18d398ee1a40061e63d134cb63f8c2b086" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / D12_SCOPE)
    if scope["base"] != base or object_value(scope["changes"]).get(path) != change:
        return frozenset()
    return frozenset(_strings(object_value(scope["smoke_operations"])[path]))


def d02_rule_semantics_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    """Bind the bounded Save-step correction to its exact base and owner bytes."""
    if base != "b3b3ecd423c22c2a7fd47a4df2c9baf0ba5860d5" or category != "rule_semantics":
        return frozenset()
    scope = read_object(Path(__file__).resolve().parents[1] / D02_SCOPE)
    changes = object_value(scope["changes"])
    if scope["base"] != base or path not in changes or changes[path] != change:
        return frozenset()
    operations = frozenset(_strings(object_value(scope["smoke_operations"])[path]))
    if operations != frozenset({"order135-gathered-attack-steps"}):
        raise ValueError("D02 smoke scope must retain its sole exact Save-step operation.")
    return operations


def prototype_comparison_deferral(root: Path, *, base: str) -> dict[str, object] | None:
    """Explicit finite prototype exception; never measurement certification."""
    path = root / "data/source_audits/ci64_provenance_v1/test-cutover.json"
    if not path.is_file():
        return None
    record = read_object(path)
    if "comparison_disposition" not in record:
        return None
    _keys(
        record,
        {
            "schema",
            "source_base",
            "active_roots",
            "native_active_files",
            "active_files",
            "retained_active_files",
            "inactive_legacy_files",
            "inactive_updates",
            "benchmark_files",
            "retirements",
            "coverage",
            "comparison_disposition",
            "deferred_quality_cases",
        },
    )
    if (
        base != "5f509724da25a2f6ded0c2739a8e7c84bdf59c91"
        or record.get("schema") != "finite-test-cutover-v1"
        or record["comparison_disposition"] != "deferred"
    ):
        raise ValueError("Prototype comparison deferral is outside its exact cutover/base.")
    baseline = {
        name: record[name]
        for name in (
            "source_base",
            "active_roots",
            "native_active_files",
            "retained_active_files",
            "inactive_legacy_files",
            "benchmark_files",
        )
    }
    if (
        canonical_digest(baseline)
        != "207e59b1e4f56c209ca35f1839823a3dfa94e0ad71e231334549b3ce74945217"
    ):
        raise ValueError("Prototype native selection baseline changed.")
    cases = _strings(record.get("deferred_quality_cases"))
    if (
        cases != sorted(cases)
        or len(cases) != 260
        or canonical_digest(cases)
        != "e419ac241cf7908e138b1bd78289a523416bddd51cb65a5356c60e6763d167c7"
    ):
        raise ValueError("Prototype comparison/preservation quality deferrals changed.")
    coverage = object_value(record["coverage"])
    restoration = coverage.get("restoration_condition")
    if (
        coverage.keys()
        != {"metric", "source", "current_floor", "restoration_floor", "restoration_condition"}
        or coverage["metric"] != "coverage.py total with branch=true"
        or coverage["source"] != ["warhammer40k_core"]
        or type(coverage["current_floor"]) is not int
        or coverage["current_floor"] != 64
        or type(coverage["restoration_floor"]) is not int
        or coverage["restoration_floor"] != 85
        or not isinstance(restoration, str)
        or len(restoration.strip()) < 30
    ):
        raise ValueError("Prototype full-package coverage/restoration policy changed.")
    return record


def validate_assessment(
    assessment: dict[str, object],
    *,
    base: str,
    changes: dict[str, object],
    runtime_id: str,
    operation_map: dict[str, object],
) -> set[str]:
    deferred = assessment.get("comparison_disposition") == "deferred"
    _keys(
        assessment,
        {
            "policy",
            "base",
            "runtime_build_id",
            "operation_map_sha256",
            "changes",
            "rows",
            "milestone",
            "comparisons",
            "full_game",
        }
        | ({"comparison_disposition"} if deferred else set()),
    )
    if deferred and (
        base != "5f509724da25a2f6ded0c2739a8e7c84bdf59c91"
        or assessment["milestone"] != "ordinary"
        or assessment["full_game"] is not None
    ):
        raise ValueError("Prototype deferral requires its exact ordinary PR base.")
    if assessment["policy"] != POLICY or assessment["base"] != base:
        raise ValueError("Missing/stale policy assessment or exact base.")
    if assessment["runtime_build_id"] != runtime_id or assessment["changes"] != changes:
        raise ValueError("Assessment does not describe the actual current inputs/runtime.")
    if assessment["operation_map_sha256"] != canonical_digest(operation_map):
        raise ValueError("Assessment operation map drifted.")
    operations = object_value(operation_map["operations"])
    families = object_value(operation_map["families"])
    rows = object_value(assessment["rows"])
    if rows.keys() != changes.keys():
        raise ValueError("Every changed input needs exactly one reviewed assessment.")
    selected: set[str] = set()
    # Prepared only at the first row's original matching boundary. Empty rows
    # retain the original lazy handling of operation fields.
    prepared: dict[str, tuple[int, dict[str, object]]] = {}
    literal_paths: dict[str, list[str]] = {}
    glob_paths: list[tuple[str, tuple[str, ...]]] = []
    owner_patterns: dict[str, tuple[str, ...]] = {}
    for path, raw in rows.items():
        row = object_value(raw)
        _keys(
            row,
            {
                "category",
                "operations",
                "selected_families",
                "rationale",
                "source_obligation",
                "unchanged_work",
            },
        )
        category = row["category"]
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValueError(f"Unknown category: {path}")
        if not isinstance(row["rationale"], str) or len(row["rationale"].strip()) < 30:
            raise ValueError(f"Missing bounded assessment rationale: {path}")
        owner_names = object_value(object_value(changes[path])["owners"])
        matching: dict[str, dict[str, object]] = {}
        if not prepared:
            # Keep the first complete traversal in original operation order,
            # including each path/owner validation's conditional boundary.
            for ordinal, (key, value) in enumerate(operations.items()):
                operation = object_value(value)
                paths = _strings(operation["paths"])
                if any(fnmatch.fnmatchcase(path, pattern) for pattern in paths):
                    patterns = tuple(_strings(operation["owners"]))
                    owner_patterns[key] = patterns
                    if any(
                        fnmatch.fnmatchcase(owner, pattern)
                        for owner in owner_names or {"@text": None}
                        for pattern in patterns
                    ):
                        matching[key] = operation
                prepared[key] = ordinal, operation
                globs = []
                for pattern in paths:
                    if any(character in pattern for character in "*?["):
                        globs.append(pattern)
                    else:
                        literal_paths.setdefault(pattern, []).append(key)
                if globs:
                    glob_paths.append((key, tuple(globs)))
        else:
            candidates = set(literal_paths.get(path, ()))
            candidates.update(
                key
                for key, patterns in glob_paths
                if any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)
            )
            # Distinct keys remain distinct even when their values share a dict.
            for key in sorted(candidates, key=lambda name: prepared[name][0]):
                operation = prepared[key][1]
                if key not in owner_patterns:
                    owner_patterns[key] = tuple(_strings(operation["owners"]))
                if any(
                    fnmatch.fnmatchcase(owner, pattern)
                    for owner in owner_names or {"@text": None}
                    for pattern in owner_patterns[key]
                ):
                    matching[key] = operation
        chosen_operations = _strings(row["operations"])
        chosen_families = set(_strings(row["selected_families"]))
        if category == "governance":
            if not _governance(path) or chosen_operations or chosen_families:
                raise ValueError(f"Runtime/workload change cannot be governance: {path}")
        elif not chosen_operations or not set(chosen_operations) <= matching.keys():
            raise ValueError(f"Unknown/missing owner operation mapping: {path}")
        if category != "governance":
            for owner in owner_names or {"@text": None}:
                if not any(
                    fnmatch.fnmatchcase(owner, pattern)
                    for key in chosen_operations
                    for pattern in _strings(matching[key]["owners"])
                ):
                    raise ValueError(f"Changed owner lacks an explicit operation: {path}:{owner}")
        mandatory = {key for key, value in matching.items() if value["mandatory"] is True}
        if not mandatory <= set(chosen_operations):
            raise ValueError(f"Sensitive owner operation omitted: {path}")
        candidates = {
            family for key in chosen_operations for family in _strings(matching[key]["families"])
        }
        if not chosen_families <= candidates or not chosen_families <= families.keys():
            raise ValueError(f"Unmapped detailed family: {path}")
        from tools.performance_daemons_final import daemons_final_smoke_operations
        from tools.performance_daemons_native import daemons_native_smoke_operations
        from tools.performance_daemons_next import daemons_next_smoke_operations
        from tools.performance_dark_pacts import dark_pacts_smoke_operations
        from tools.performance_fools_flight import fools_flight_smoke_operations
        from tools.performance_paid_fall_back import paid_fall_back_smoke_operations
        from tools.performance_private_randomness import private_randomness_smoke_operations
        from tools.performance_wave_frame import wave_frame_smoke_operations

        smoke_operations = (
            _order108_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order115_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order116_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order126_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order128_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order131_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _order132_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | _d04_smoke_operations(base=base, path=path, category=category, change=changes[path])
            | ec_current_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | sorcerer_source_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | aeldari_current_source_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | daemons_final_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | daemons_next_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | daemons_native_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | private_randomness_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | wave_frame_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | starfang_deep_strike_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | whispering_web_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | core_description_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | deadly_demise_description_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | d12_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | s25_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | dark_pacts_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | fools_flight_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | paid_fall_back_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
            | d02_rule_semantics_smoke_operations(
                base=base, path=path, category=category, change=changes[path]
            )
        )
        required = {
            family
            for key in chosen_operations
            if category in DETAILED
            or (matching[key]["sensitive"] is True and key not in smoke_operations)
            for family in _strings(matching[key]["families"])
        }
        if not required <= chosen_families:
            raise ValueError(f"Missing required detailed comparisons: {path}")
        if category == "rule_semantics":
            for field in ("source_obligation", "unchanged_work"):
                explanation = row[field]
                if not isinstance(explanation, str) or len(explanation.strip()) < 30:
                    raise ValueError(f"Rule assessment lacks {field}: {path}")
        # Runtime libraries are sensitive; development-only tools still run smoke.
        if category == "dependency_environment" and (
            not isinstance(row["unchanged_work"], str) or len(row["unchanged_work"].strip()) < 30
        ):
            raise ValueError("Dependency role/impact explanation required.")
        selected |= chosen_families
    if assessment["milestone"] not in {"ordinary", "rules_complete"}:
        raise ValueError("Unknown performance milestone.")
    if assessment["milestone"] == "rules_complete":
        selected |= families.keys()
        if not isinstance(assessment["full_game"], str):
            raise ValueError("Rules-complete profiling is missing.")
    elif assessment["full_game"] is not None:
        raise ValueError("Full-game certification must be explicitly assessed as a milestone.")
    if object_value(assessment["comparisons"]).keys() != (set() if deferred else selected):
        raise ValueError("Missing or extraneous current detailed comparison evidence.")
    referenced = set(object_value(assessment["comparisons"]).values())
    if assessment["full_game"] is not None:
        referenced.add(assessment["full_game"])
    for path, change in changes.items():
        if path.startswith("docs/performance/current/"):
            if object_value(change)["before_sha256"] is not None:
                raise ValueError("Existing measurement records are immutable; use a new path.")
            if path not in referenced:
                from tools.performance_ci60_qualification import retained_historical_report

                if not retained_historical_report(
                    base=base, path=path, change=object_value(change)
                ):
                    raise ValueError("New current evidence is not an assessed obligation.")
    return selected


def validate_comparison(
    report: dict[str, object],
    *,
    base: str,
    runtime_id: str,
    input_digest: str,
    family: str,
    specification: dict[str, object],
    base_runtime_id: str,
    expected_inputs: dict[str, str],
    expected_binding: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    from tools import performance_reconstruction_campaign as campaign

    if family == "cavalcade-authority-comparison":
        from tools.performance_cavalcade_comparison import budget_report

        report = budget_report(
            Path(__file__).resolve().parents[1], report, base=base, specification=specification
        )

    registered_fixture = specification.get("registered_full_game_fixture")
    if registered_fixture is not None:
        root = Path(__file__).resolve().parents[1]
        profiles = object_value(read_object(root / MAP)["full_game_profiles"])
        driver = specification["driver"]
        if not isinstance(registered_fixture, str) or not isinstance(driver, str):
            raise ValueError("Compared full-game workload lacks a typed registered fixture.")
        profile = object_value(profiles.get(driver))
        fixture_path = root / registered_fixture
        if (
            profile["fixture"] != registered_fixture
            or profile["workload_id"] != specification["workload_id"]
            or fixture_path.is_symlink()
            or not fixture_path.is_file()
            or not fixture_path.resolve().is_relative_to(root)
        ):
            raise ValueError("Compared full-game workload lacks its registered fixture.")
        fixture_sha256 = digest(fixture_path.read_bytes())
        if (
            digest(git(root, "show", f"{base}:{registered_fixture}")) != fixture_sha256
            or digest(git(root, "show", f"{base}:{driver}")) != expected_inputs["workload_sha256"]
        ):
            raise ValueError("Registered full-game fixture or driver differs between revisions.")
        expected_inputs = {**expected_inputs, "fixture_sha256": fixture_sha256}

    if campaign.required(base=base, runtime_id=runtime_id, family=family) or (
        report.get("schema") == campaign.SCHEMA or "ordered_pairs" in report
    ):
        return campaign.validate_report(
            report,
            base=base,
            runtime_id=runtime_id,
            input_digest=input_digest,
            family=family,
            specification=specification,
            base_runtime_id=base_runtime_id,
            expected_inputs=expected_inputs,
            expected_binding=expected_binding,
            validate_single=_validate_single_comparison,
        )
    return _validate_single_comparison(
        report,
        base=base,
        runtime_id=runtime_id,
        input_digest=input_digest,
        family=family,
        specification=specification,
        base_runtime_id=base_runtime_id,
        expected_inputs=expected_inputs,
        expected_binding=expected_binding,
    )


def _validate_single_comparison(
    report: dict[str, object],
    *,
    base: str,
    runtime_id: str,
    input_digest: str,
    family: str,
    specification: dict[str, object],
    base_runtime_id: str,
    expected_inputs: dict[str, str],
    expected_binding: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    tool_binding = binding_enabled(family, specification)
    from tools import performance_tool_inputs_v2 as fresh
    from tools import performance_tool_inputs_v3 as current
    from tools import performance_tool_inputs_v4 as exact

    exact_binding = (
        tool_binding and object_value(specification["input_binding"])["schema"] == exact.SCHEMA
    )
    current_binding = (
        tool_binding and object_value(specification["input_binding"])["schema"] == current.SCHEMA
    )
    fresh_binding = (
        tool_binding and object_value(specification["input_binding"])["schema"] == fresh.SCHEMA
    )
    if tool_binding:
        validate_binding(observed=report.get("input_binding"), expected=expected_binding)
        if exact_binding:
            exact.validate_generated_evidence(
                report.get("generated_output_binding"), object_value(expected_binding)
            )
        elif current_binding:
            current.validate_generated_evidence(
                report.get("generated_output_binding"), object_value(expected_binding)
            )
        elif fresh_binding:
            fresh.validate_generated_evidence(
                report.get("generated_output_binding"), object_value(expected_binding)
            )
    elif expected_binding is not None:
        raise ValueError("Tool input roles cannot alter unrelated comparisons.")
    _keys(
        report,
        {
            "policy",
            "family",
            "workload_id",
            "base_revision",
            "head_runtime_build_id",
            "head_input_digest",
            "budget_profile",
            "base",
            "head",
            "historical_failures",
        }
        | ({"owner_exception"} if "owner_exception" in report else set())
        | ({"input_binding"} if tool_binding else set())
        | (
            {"generated_output_binding"}
            if fresh_binding or current_binding or exact_binding
            else set()
        ),
    )
    if (
        report["policy"],
        report["family"],
        report["base_revision"],
        report["head_runtime_build_id"],
        report["head_input_digest"],
    ) != (POLICY, family, base, runtime_id, input_digest):
        raise ValueError("Current comparison has stale or unrelated identities.")
    if report["budget_profile"] != specification["budget_profile"]:
        raise ValueError("Comparison does not use its declared family budget profile.")
    if report["budget_profile"] != "current-change-relative-v1":
        raise ValueError("Unknown current budget profile.")
    if report["workload_id"] != specification["workload_id"]:
        raise ValueError("Current comparison workload version drifted.")
    before, after = object_value(report["base"]), object_value(report["head"])
    for side in (before, after):
        _keys(
            side,
            {
                "runtime_build_id",
                "host",
                "lock_sha256",
                "workload_sha256",
                "fixture_sha256",
                "samples",
                "completed",
                "concurrency",
                "coverage",
            },
        )
        if (
            side["completed"] is not True
            or side["concurrency"] != 1
            or side["coverage"] is not False
        ):
            raise ValueError("Incomplete or contended performance comparison.")
        if not isinstance(side["runtime_build_id"], str) or not side["runtime_build_id"].startswith(
            "warhammer40k-core-v2:runtime-tree-sha256-v1:"
        ):
            raise ValueError("Missing measured runtime identity.")
        _validate_host(side["host"])
    if after["runtime_build_id"] != runtime_id:
        raise ValueError("Comparison head runtime does not match actual runtime.")
    if before["runtime_build_id"] != base_runtime_id:
        raise ValueError("Comparison baseline is not the actual PR base runtime.")
    for key in ("host", "lock_sha256", "workload_sha256", "fixture_sha256"):
        if not before[key] or before[key] != after[key]:
            raise ValueError(f"Unmatched comparison {key}.")
    if expected_inputs.keys() != {"lock_sha256", "workload_sha256", "fixture_sha256"}:
        raise ValueError("Expected actual measurement input inventory is incomplete.")
    for key, expected in expected_inputs.items():
        if after[key] != expected:
            raise ValueError(f"Measured {key} does not describe the actual selected workload.")
    cases = _strings(specification["cases"])
    base_samples, head_samples = object_value(before["samples"]), object_value(after["samples"])
    if set(cases) != base_samples.keys() or set(cases) != head_samples.keys():
        raise ValueError("Hard comparison cases were omitted or changed.")
    count = specification["samples_per_case"]
    recognized = validate_owner_recognition(report)
    approved_failures: list[dict[str, object]] = []
    for case in cases:
        measurements = []
        for side in (base_samples, head_samples):
            values = side[case]
            if not isinstance(values, list) or len(values) != count:
                raise ValueError("Required samples missing.")
            if not all(
                type(value) in (int, float) and math.isfinite(value) and value > 0
                for value in values
            ):
                raise ValueError("Invalid measured duration.")
            measurements.append(cast(list[float], values))
        old, new = measurements
        mean_limit = 1.25 * statistics.mean(old) + 0.05
        if max(new) > 1.5 * max(old) + 0.10:
            raise ValueError(f"Current relative budget exceeded: {family}/{case}")
        if statistics.mean(new) > mean_limit:
            if not recognized or case != RECOGNITION["case"]:
                raise ValueError(f"Current relative budget exceeded: {family}/{case}")
            approved_failures.append(
                {
                    **RECOGNITION,
                    "family": family,
                    "numerical_budget_passed": False,
                    "measured_seconds": statistics.mean(new),
                    "budget_seconds": mean_limit,
                }
            )
    if recognized and len(approved_failures) != 1:
        raise ValueError("Unused owner performance exception.")
    if not isinstance(report["historical_failures"], list):
        raise TypeError("Historical failure qualification must remain explicit.")
    return approved_failures


def _validate_host(value: object) -> None:
    host = object_value(value)
    _keys(host, {"cpu", "memory_bytes", "logical_cpus", "platform", "python", "role"})
    for key in ("cpu", "platform", "python"):
        description = host[key]
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"Measured host qualification is missing: {key}")
    for key in ("memory_bytes", "logical_cpus"):
        count = host[key]
        if type(count) is not int or count <= 0:
            raise ValueError(f"Measured host qualification is invalid: {key}")
    if host["role"] not in {"provisional", "reference"}:
        raise ValueError("Measured host role is missing.")


def validate_full_game(
    report: dict[str, object],
    *,
    base: str,
    runtime_id: str,
    input_digest: str,
    workload_sha256: str,
) -> None:
    if report.get("base_revision") != base or report.get("runtime_build_id") != runtime_id:
        raise ValueError("Full-game evidence is stale.")
    if report.get("normal_completion") is not True or report.get("supported_driver") is not True:
        raise ValueError("Supported complete-game profiling is unavailable/incomplete.")
    if (
        report.get("head_input_digest") != input_digest
        or report.get("workload_sha256") != workload_sha256
    ):
        raise ValueError("Full-game measured workload/input identity is stale.")
    _validate_host(report.get("host"))
    samples = report.get("initialization_through_completion_seconds")
    if (
        not isinstance(samples, list)
        or len(samples) < 3
        or not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in samples)
    ):
        raise ValueError("Full-game samples are missing or invalid.")
    if statistics.mean(samples) >= 60 or max(samples) > 300:
        raise ValueError("Full-game performance objective not met.")
    policy = report.get("decision_policy")
    if not isinstance(policy, str) or not policy.strip() or report.get("policy") != POLICY:
        raise ValueError("Full-game decision policy/version is missing.")
    seeds = report.get("seeds")
    if (
        not isinstance(seeds, list)
        or len(seeds) != len(samples)
        or not all(type(v) is int for v in seeds)
    ):
        raise ValueError("Full-game sample seeds are missing or invalid.")
    for key in ("rosters", "terrain"):
        settings = report.get(key)
        if (
            not isinstance(settings, list)
            or len(settings) != len(samples)
            or not all(isinstance(v, dict) and v for v in settings)
        ):
            raise ValueError(f"Full-game per-sample scene qualification is missing: {key}")
    startup = report.get("startup_seconds")
    if (
        not isinstance(startup, list)
        or len(startup) != len(samples)
        or not all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in startup)
    ):
        raise ValueError("Full-game startup timings are missing or invalid.")
