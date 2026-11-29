"""Exact Exalted Flamer successor for the finite behavioral selection."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)

RECEIPT = "data/source_audits/ci64_provenance_v1/exalted-flamer-source-successor-v1.json"
RECEIPT_SHA256 = "06e1f23b8019ffa75bc09bd79e8f5659ad4eee458c16d07dae5f256f16b52452"
BASE = "1afe660c3de53ffd1876aee3d858a8abb97163ed"
CROSSING_SHA256 = "5530f2843b0d79b973dca88c20e1ed4b092a0b310f8e4b98ca466ce39775b19c"
OWNER = "tests/factions/chaos_daemons/integration/test_post_shoot_movement_status.py"
ENHANCEMENTS_OWNER = "tests/rules/section25/test_enhancements.py"
BRIDGE = "src/warhammer40k_core/rules/wahapedia_bridge.py"
FORTIFICATION_SOURCES = frozenset(
    {
        "src/warhammer40k_core/rules/specialized_rule_parser.py",
        "src/warhammer40k_core/engine/ability_coverage.py",
    }
)


class ExaltedRuntimeIdentity(TypedDict):
    manifest_sha256: str
    fingerprint: str


class ExaltedTestChange(TypedDict):
    before: dict[str, object]
    after: dict[str, object]


class ExaltedSourceChange(TypedDict):
    before: str | None
    after: str


class ExaltedFlamerReceipt(TypedDict):
    schema: str
    base: str
    retained_crossing_sha256: str
    sources: dict[str, ExaltedSourceChange]
    retained_runtime: ExaltedRuntimeIdentity
    retained_live_runtime: ExaltedRuntimeIdentity
    runtime: ExaltedRuntimeIdentity
    live_runtime: ExaltedRuntimeIdentity
    added_files: dict[str, dict[str, object]]
    enhancements_test: ExaltedTestChange


def exalted_flamer_receipt(root: Path) -> tuple[ExaltedFlamerReceipt | None, bytes]:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
        _retained_source,  # pyright: ignore[reportPrivateUsage]
        move_crossing_receipt,
    )

    path = root / RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return None, b""
    raw = _checked_bytes(root, RECEIPT, RECEIPT_SHA256)
    receipt = cast(ExaltedFlamerReceipt, json.loads(raw, object_pairs_hook=_selection_object))
    crossing, crossing_raw = move_crossing_receipt(root)
    if (
        receipt.keys() != ExaltedFlamerReceipt.__required_keys__
        or receipt["schema"] != "finite-exalted-flamer-source-successor-v1"
        or receipt["base"] != BASE
        or receipt["retained_crossing_sha256"] != CROSSING_SHA256
        or hashlib.sha256(crossing_raw).hexdigest() != CROSSING_SHA256
        or receipt["retained_live_runtime"] != crossing["live_runtime"]
        or receipt["added_files"].keys() != {OWNER}
        or not {BRIDGE, *FORTIFICATION_SOURCES} <= receipt["sources"].keys()
        or any(change.keys() != {"before", "after"} for change in receipt["sources"].values())
    ):
        raise SystemExit("Exalted Flamer receipt differs from the exact move-crossing predecessor.")
    crossing_manifest = cast(dict[str, str], crossing["runtime_manifest"])["after"]
    crossing_fingerprint = cast(dict[str, str], crossing["runtime_fingerprint"])["after"]
    if receipt["retained_runtime"] != {
        "manifest_sha256": crossing_manifest,
        "fingerprint": crossing_fingerprint,
    }:
        raise SystemExit("Exalted Flamer runtime preimage differs.")
    for name, change in receipt["sources"].items():
        _retained_source(root, name, change["after"], {})
    return receipt, raw


def retained_exalted_sources(root: Path, names: frozenset[str]) -> dict[str, dict[str, str]]:
    receipt, _ = exalted_flamer_receipt(root)
    if receipt is None:
        return {}
    successors: dict[str, dict[str, str]] = {}
    for name in names:
        change = receipt["sources"][name]
        before = change["before"]
        if before is None:
            raise SystemExit("Exalted Flamer retained source has no preimage: " + name)
        successors[name] = {"before": before, "after": change["after"]}
    return successors


def enhancements_test_successor(
    root: Path, receipt: ExaltedFlamerReceipt, retained_cutover_sha256: str
) -> dict[str, dict[str, object]]:
    from scripts.build_test_shards import CUTOVER_PATH
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    cutover = json.loads(
        _checked_bytes(root, CUTOVER_PATH, retained_cutover_sha256),
        object_pairs_hook=_selection_object,
    )
    change = receipt["enhancements_test"]
    if change.keys() != {"before", "after"} or (
        change["before"] != cutover["active_files"][ENHANCEMENTS_OWNER]
    ):
        raise SystemExit("Exalted Flamer Enhancement test preimage differs.")
    return _selection_members({ENHANCEMENTS_OWNER: change["after"]}, root)
