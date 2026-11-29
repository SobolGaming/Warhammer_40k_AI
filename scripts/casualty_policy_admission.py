"""Preserve the retained behavioral selection across the added AI policy."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, cast

from scripts.behavioral_selection_members import (
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)
from scripts.milli_inch_test_admission import MANIFEST

if TYPE_CHECKING:
    from warhammer40k_core.build_identity import EngineBuildResourcePayload

_POLICY = "warhammer40k_core/ai/casualty_coherency.py"
_RUNNER = "warhammer40k_core/ai/runner.py"
_REPAIR_IMPORT = b"""from warhammer40k_core.ai.casualty_coherency import (
    CASUALTY_COHERENCY_RISK_POLICY_ID,
    choose_registered_casualty,
)
"""
_REPAIR_DISPATCH = b"""                if policy_id == CASUALTY_COHERENCY_RISK_POLICY_ID:
                    action = choose_registered_casualty(
                        entry.policy, self._session, context, native_request_id=request_id
                    )
                else:
                    action = entry.policy.choose(context)
"""
_OUT_OF_SCOPE = "Casualty policy changes the retained behavioral runtime outside its scope."


def casualty_policy_runtime(
    root: Path,
    *,
    retained_manifest: str,
    retained_fingerprint: str,
    manifest_bytes: bytes | None = None,
) -> tuple[str, str]:
    policy = root / "src" / _POLICY
    _selection_no_links(root, policy)
    if not policy.is_file():
        return retained_manifest, retained_fingerprint

    from warhammer40k_core.build_identity import (
        ENGINE_BUILD_ID_PREFIX,
        EngineBuildManifestPayload,
        canonical_engine_build_manifest_text,
    )

    manifest_path = root / MANIFEST
    _selection_no_links(root, manifest_path)
    raw = manifest_path.read_bytes() if manifest_bytes is None else manifest_bytes
    manifest = cast(
        EngineBuildManifestPayload, json.loads(raw, object_pairs_hook=_selection_object)
    )
    runner = root / "src" / _RUNNER
    _selection_no_links(root, runner)
    policy_bytes = policy.read_bytes().replace(b"\r\n", b"\n")
    runner_bytes = runner.read_bytes().replace(b"\r\n", b"\n")
    retained_runner = retained_casualty_runner_bytes(runner_bytes)
    live_entries = {entry["path"]: entry for entry in manifest["resources"]}
    resources = [
        _resource(_RUNNER, retained_runner) if entry["path"] == _RUNNER else entry
        for entry in manifest["resources"]
        if entry["path"] != _POLICY
    ]
    retained: EngineBuildManifestPayload = {
        **manifest,
        "fingerprint": retained_fingerprint,
        "build_id": ENGINE_BUILD_ID_PREFIX + retained_fingerprint,
        "resource_count": len(resources),
        "resources": resources,
    }
    fingerprint_input = {
        "schema_version": manifest["schema_version"],
        "algorithm": manifest["algorithm"],
        "resources": manifest["resources"],
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_input, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()
    if (
        live_entries.get(_POLICY) != _resource(_POLICY, policy_bytes)
        or live_entries.get(_RUNNER) != _resource(_RUNNER, runner_bytes)
        or hashlib.sha256(canonical_engine_build_manifest_text(retained).encode()).hexdigest()
        != retained_manifest
        or manifest["resource_count"] != len(resources) + 1
        or manifest["fingerprint"] != fingerprint
        or manifest["build_id"] != ENGINE_BUILD_ID_PREFIX + fingerprint
        or raw != canonical_engine_build_manifest_text(manifest).encode()
    ):
        raise SystemExit(_OUT_OF_SCOPE)
    return hashlib.sha256(raw).hexdigest(), fingerprint


def _resource(path: str, content: bytes) -> EngineBuildResourcePayload:
    return {
        "path": path,
        "byte_length": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def retained_casualty_runner_bytes(raw: bytes) -> bytes:
    """Recover the exact pre-policy dispatch from an authenticated live successor."""
    if raw.count(_REPAIR_IMPORT) != 1 or raw.count(_REPAIR_DISPATCH) != 1:
        raise SystemExit(_OUT_OF_SCOPE)
    return raw.replace(_REPAIR_IMPORT, b"").replace(
        _REPAIR_DISPATCH, b"                action = entry.policy.choose(context)\n"
    )
