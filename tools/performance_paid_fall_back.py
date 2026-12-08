"""Bind two paid Fall Back source edits to the serial smoke on their exact base."""

from __future__ import annotations

import hashlib
from pathlib import Path

BASE = "6b9cfb8ebb00d74b2dd23212dffbab7a60a20025"
SCOPE = "docs/performance/policy-v3/punish-the-craven-smoke-scope.json"
SCOPE_SHA256 = "4e1101f5247e104f6ae8e7e0b8ef6fedd8b8b16088ceef8fcb9ec9c0c28b1048"
_POLICY_BEFORE = "b50d348363bd0926f6b8bbc09f15a4269ec2e723ef05f28841bf7d6ed1b66358"
_POLICY_AFTER = "2423f8e097d903b1c0b79561b3ec3b8c1b43759923f1d4f22388e6be1191083d"
_RETAINED_POLICY_BLOB = "de769a8948312343bc1cb0d2ccbf4e2d564c68a8"
_IMPORT = b"        from tools.performance_paid_fall_back import paid_fall_back_smoke_operations\n"
_CALL = (
    b"            | paid_fall_back_smoke_operations(\n"
    b"                base=base, path=path, category=category, change=changes[path]\n"
    b"            )\n"
)
_OPERATIONS = {
    "src/warhammer40k_core/engine/stratagems_eligibility.py": "order135-visibility-hot-consumers",
    "tools/generate_berzerkers_development_catalog.py": "berzerkers-v995-faction-catalog-generator",
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def paid_fall_back_smoke_operations(
    *, base: str, path: str, category: str, change: object
) -> frozenset[str]:
    if base != BASE or path not in _OPERATIONS or category != "rule_semantics":
        return frozenset()
    from tools.performance_policy import object_value, read_object

    file = Path(__file__).resolve().parents[1] / SCOPE
    if _sha(file.read_bytes()) != SCOPE_SHA256:
        raise ValueError("Paid Fall Back performance scope bytes drifted.")
    scope = read_object(file)
    expected = object_value(scope["changes"]).get(path)
    if scope["base"] != base or expected != change:
        return frozenset()
    return frozenset({_OPERATIONS[path]})


def paid_fall_back_policy_predecessor(raw: bytes) -> bytes:
    """Recover the preceding policy for its existing historical validation."""
    if _IMPORT not in raw and _CALL not in raw:
        return raw
    if _sha(raw) != _POLICY_AFTER:
        from tools.performance_policy import git

        root = Path(__file__).resolve().parents[1]
        if raw != git(root, "show", "HEAD:tools/performance_policy.py"):
            raise ValueError("Paid Fall Back performance policy successor drifted.")
        # Only the committed live source selects the historical input. The
        # original policy is read from its immutable blob and verified below.
        raw = git(root, "cat-file", "blob", _RETAINED_POLICY_BLOB)
    if _sha(raw) != _POLICY_AFTER or raw.count(_IMPORT) != 1 or raw.count(_CALL) != 1:
        raise ValueError("Paid Fall Back performance policy successor drifted.")
    retained = raw.replace(_IMPORT, b"", 1).replace(_CALL, b"", 1)
    if _sha(retained) != _POLICY_BEFORE:
        raise ValueError("Paid Fall Back performance policy predecessor drifted.")
    return retained
