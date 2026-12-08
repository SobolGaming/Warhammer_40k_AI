"""Authenticate the registered Cavalcade proof before checking measured timing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from tools.performance_policy import MAP, digest, git, object_value

FAMILY = "cavalcade-authority-comparison"
SCHEMA = "cavalcade-exact-provenance-comparison-v2"
COMPARATOR = "scripts/compare_cavalcade_full_game.py"
COMPARATOR_POLICY = "tools/performance_cavalcade_comparison.py"
REGISTRATION = {"driver": COMPARATOR, "schema": SCHEMA}
ARMS = ("base", "head")


def _hex(value: object, length: int) -> str:
    if (
        not isinstance(value, str)
        or len(value) != length
        or any(letter not in "0123456789abcdef" for letter in value)
    ):
        raise ValueError("Malformed Cavalcade comparison provenance digest.")
    return value


def _require_keys(value: dict[str, object], required: set[str]) -> None:
    if value.keys() != required:
        raise ValueError("Cavalcade terminal proof has unexpected or missing fields.")


def registered_hook_ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("Cavalcade move-rule registry IDs must be a nonempty list.")
    hooks: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not item or item in hooks:
            raise ValueError("Malformed or duplicate Cavalcade move-rule registry ID.")
        hooks.append(item)
    return tuple(hooks)


def require_ordered_registry_extension(base: tuple[str, ...], head: tuple[str, ...]) -> None:
    if tuple(hook for hook in head if hook in base) != base:
        raise ValueError("Cavalcade move-rule hooks were removed, renamed, or reordered.")


def _terminal_proof(
    evidence: object, comparator_sha256: str
) -> tuple[str, str, tuple[str, ...], str]:
    proof = object_value(evidence)
    _require_keys(proof, {"comparator_sha256", "expected", "verified"})
    if proof["comparator_sha256"] != comparator_sha256:
        raise ValueError("Cavalcade terminal proof uses a different comparator.")
    expected, verified = object_value(proof["expected"]), object_value(proof["verified"])
    _require_keys(expected, {"revision", "runtime_content_audit_sha256"})
    _require_keys(
        verified,
        {
            "schema",
            "revision",
            "runtime_content_audit_sha256",
            "full_checkpoint_sha256",
            "lifecycle_sha256",
            "gameplay_sha256",
            "raw_event_log_sha256",
            "move_rule_hook_ids",
            "native_restore_and_replay_exact",
        },
    )
    revision = _hex(expected["revision"], 40)
    audit = _hex(expected["runtime_content_audit_sha256"], 64)
    _hex(verified["full_checkpoint_sha256"], 64)
    _hex(verified["lifecycle_sha256"], 64)
    if (
        verified["schema"] != SCHEMA
        or verified["revision"] != revision
        or verified["runtime_content_audit_sha256"] != audit
        or verified["native_restore_and_replay_exact"] is not True
    ):
        raise ValueError("Cavalcade terminal evidence disagrees with its pinned proof.")
    return (
        revision,
        _hex(verified["gameplay_sha256"], 64),
        registered_hook_ids(verified["move_rule_hook_ids"]),
        _hex(verified["raw_event_log_sha256"], 64),
    )


def budget_report(
    root: Path,
    report: dict[str, object],
    *,
    base: str,
    specification: dict[str, object],
) -> dict[str, object]:
    """Authenticate registered terminal evidence and pass the numeric inputs on."""
    before, after = (object_value(report[side]) for side in ARMS)
    base_map = object_value(json.loads(git(root, "show", f"{base}:{MAP}")))
    base_family = object_value(object_value(base_map["families"]).get(FAMILY, {}))
    registration = base_family.get("terminal_comparison")
    if registration is None:
        if any("terminal_comparison" in arm for arm in (before, after)):
            raise ValueError("The Cavalcade comparator must be registered on the comparison base.")
        return report
    if registration != REGISTRATION or specification.get("terminal_comparison") != registration:
        raise ValueError("The two revisions must use the same registered Cavalcade comparator.")
    workload_fields = ("registered_full_game_fixture", "driver", "workload_id")
    if any(
        not isinstance(base_family.get(key), str) or specification.get(key) != base_family[key]
        for key in workload_fields
    ):
        raise ValueError("The registered Cavalcade workload changed between revisions.")
    comparator_at_base = git(root, "show", f"{base}:{COMPARATOR}")
    policy_at_base = git(root, "show", f"{base}:{COMPARATOR_POLICY}")
    if (root / COMPARATOR).read_bytes() != comparator_at_base or (
        root / COMPARATOR_POLICY
    ).read_bytes() != policy_at_base:
        raise ValueError("The registered Cavalcade comparator differs between revisions.")
    digest_at_base = digest(comparator_at_base)
    if any("terminal_comparison" not in arm for arm in (before, after)):
        raise ValueError("Registered Cavalcade terminal proof is required for both arms.")
    base_revision, base_gameplay, base_hooks, base_events = _terminal_proof(
        before["terminal_comparison"], digest_at_base
    )
    head_revision, head_gameplay, head_hooks, _ = _terminal_proof(
        after["terminal_comparison"], digest_at_base
    )
    require_ordered_registry_extension(base_hooks, head_hooks)
    fixture = base_family["registered_full_game_fixture"]
    workload = object_value(json.loads(git(root, "show", f"{base}:{fixture}")))
    if base_events != object_value(workload["expected"])["event_log_sha256"]:
        raise ValueError("Cavalcade base event hash differs from the registered fixture.")
    if base_revision != base or head_revision == base or base_gameplay != head_gameplay:
        raise ValueError("Cavalcade evidence does not bind matching gameplay on exact revisions.")
    git(root, "merge-base", "--is-ancestor", head_revision, "HEAD")
    measurement_paths = (
        "src",
        "tests",
        "scripts",
        "tools",
        "contracts/schemas",
        "uv.lock",
        "pyproject.toml",
        MAP,
    )
    if git(root, "diff", "--name-only", head_revision, "--", *measurement_paths) or git(
        root, "ls-files", "--others", "--exclude-standard", "--", *measurement_paths
    ):
        raise ValueError("Cavalcade terminal evidence predates measurement input changes.")
    return {
        **report,
        "base": {key: value for key, value in before.items() if key != "terminal_comparison"},
        "head": {key: value for key, value in after.items() if key != "terminal_comparison"},
    }
