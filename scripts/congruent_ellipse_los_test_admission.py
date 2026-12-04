"""Byte-bound admission of the congruent ellipse LOS regression."""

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
from scripts.terrain_cover_test_admission import RECEIPT_SHA256 as TERRAIN_COVER_SHA256
from warhammer40k_core.build_identity import (
    ENGINE_BUILD_ID_PREFIX,
    EngineBuildManifestPayload,
    canonical_engine_build_manifest_text,
)

RECEIPT = "data/source_audits/ci64_provenance_v1/congruent-ellipse-los-test-v1.json"
RECEIPT_SHA256 = "a9cff20749de6ae4907c78adbbfea5100261969f59b17b1188d864589134a602"
BASE = "bdfca2271f4bf0b179fa6ad2fb5113d385b67f99"
OVAL_WALL_RECEIPT = "data/source_audits/ci64_provenance_v1/oval-wall-los-test-v1.json"
OVAL_WALL_RECEIPT_SHA256 = "e4741e1063421a5685f70ed9a8e28bb81858c070a13336d5b88f01aba1b3e8c7"
OVAL_WALL_BASE = "f2ca8638c91446c602af05568c0d3928544d3bda"
OWNER = "tests/rules/section06/test_visibility.py"
CASE = f"{OWNER}::test_congruent_ellipse_wall_preserves_full_visibility_authority"
SOURCES = (
    "src/warhammer40k_core/geometry/continuous_visibility.py",
    "src/warhammer40k_core/geometry/visibility_witnesses.py",
)


class CongruentEllipseLosReceipt(TypedDict):
    schema: str
    base: str
    retained_terrain_cover_sha256: str
    retained_shalaxi_sha256: str
    runtime_manifest: dict[str, str]
    runtime_fingerprint: dict[str, str]
    sources: dict[str, dict[str, str]]
    test: dict[str, dict[str, object]]
    added_cases: list[str]


def congruent_ellipse_los_test_successor(
    root: Path,
) -> tuple[CongruentEllipseLosReceipt, bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        ROUND3_SHALAXI_SHA256,
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    _selection_no_links(root, root / RECEIPT)
    if not (root / RECEIPT).exists():
        return None
    raw = _checked_bytes(root, RECEIPT, RECEIPT_SHA256)
    receipt = cast(CongruentEllipseLosReceipt, json.loads(raw, object_pairs_hook=_selection_object))
    if (
        receipt.keys() != CongruentEllipseLosReceipt.__required_keys__
        or receipt["schema"] != "finite-congruent-ellipse-los-test-v1"
        or receipt["base"] != BASE
        or receipt["retained_terrain_cover_sha256"] != TERRAIN_COVER_SHA256
        or receipt["retained_shalaxi_sha256"] != ROUND3_SHALAXI_SHA256
        or receipt["added_cases"] != [CASE]
        or receipt["test"].keys() != {"before", "after"}
        or receipt["test"]["before"] == receipt["test"]["after"]
        or receipt["sources"].keys() != set(SOURCES)
        or any(
            change.keys() != {"before", "after"} or change["before"] == change["after"]
            for change in (
                receipt["runtime_manifest"],
                receipt["runtime_fingerprint"],
                *receipt["sources"].values(),
            )
        )
    ):
        raise SystemExit("Congruent ellipse LOS test admission differs.")
    current_sources, current_test = current_ellipse_los_inputs(root, receipt)
    for path, change in current_sources.items():
        _checked_bytes(root, path, change["after"])
    _selection_members({OWNER: current_test["after"]}, root)
    return receipt, raw


class OvalWallLosReceipt(TypedDict):
    schema: str
    base: str
    retained_congruent_ellipse_sha256: str
    runtime_manifest: dict[str, str]
    runtime_fingerprint: dict[str, str]
    source_preimage_lengths: dict[str, int]
    sources: dict[str, dict[str, str]]
    test: dict[str, dict[str, object]]


def _oval_wall_los_receipt(
    root: Path, predecessor: CongruentEllipseLosReceipt
) -> tuple[OvalWallLosReceipt, bytes] | None:
    from scripts.engine_numerical_identity_test_admission import (
        _checked_bytes,  # pyright: ignore[reportPrivateUsage]
    )

    receipt_path = root / OVAL_WALL_RECEIPT
    _selection_no_links(root, receipt_path)
    if not receipt_path.exists():
        return None
    raw = _checked_bytes(root, OVAL_WALL_RECEIPT, OVAL_WALL_RECEIPT_SHA256)
    receipt = cast(OvalWallLosReceipt, json.loads(raw, object_pairs_hook=_selection_object))
    if (
        receipt.keys() != OvalWallLosReceipt.__required_keys__
        or receipt["schema"] != "finite-oval-wall-los-test-v1"
        or receipt["base"] != OVAL_WALL_BASE
        or receipt["retained_congruent_ellipse_sha256"] != RECEIPT_SHA256
        or receipt["sources"].keys() != set(SOURCES)
        or receipt["test"].keys() != {"before", "after"}
        or receipt["test"]["before"] != predecessor["test"]["after"]
        or receipt["source_preimage_lengths"].keys() != set(SOURCES)
        or any(
            type(length) is not int or length <= 0
            for length in receipt["source_preimage_lengths"].values()
        )
        or receipt["test"]["before"] == receipt["test"]["after"]
        or any(
            change.keys() != {"before", "after"} or change["before"] == change["after"]
            for change in (receipt["runtime_manifest"], receipt["runtime_fingerprint"])
        )
        or any(
            row.keys() != {"before", "after"}
            or row["before"] != predecessor["sources"][path]["after"]
            or row["before"] == row["after"]
            for path, row in receipt["sources"].items()
        )
    ):
        raise SystemExit("Oval wall LOS test/source transition differs from its predecessor.")
    return receipt, raw


def current_ellipse_los_inputs(
    root: Path, predecessor: CongruentEllipseLosReceipt
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, object]]]:
    """Compose the source/test transitions while retaining historic receipt identity."""
    loaded = _oval_wall_los_receipt(root, predecessor)
    if loaded is None:
        return predecessor["sources"], predecessor["test"]
    receipt, _ = loaded
    return (
        {
            path: {"before": predecessor["sources"][path]["before"], "after": row["after"]}
            for path, row in receipt["sources"].items()
        },
        {"before": predecessor["test"]["before"], "after": receipt["test"]["after"]},
    )


def current_ellipse_los_runtime(
    root: Path,
    predecessor: CongruentEllipseLosReceipt,
    *,
    manifest: str,
    fingerprint: str,
) -> tuple[str, str, bytes] | None:
    loaded = _oval_wall_los_receipt(root, predecessor)
    if loaded is None:
        return None
    receipt, raw = loaded
    manifest_change = receipt["runtime_manifest"]
    fingerprint_change = receipt["runtime_fingerprint"]
    if (manifest, fingerprint) != (manifest_change["before"], fingerprint_change["before"]):
        raise SystemExit("Oval wall LOS requires its exact current runtime predecessor.")
    return manifest_change["after"], fingerprint_change["after"], raw


def oval_wall_los_manifest_preimage(root: Path, manifest_bytes: bytes) -> bytes:
    """Recover the authenticated pre-change manifest for the preceding admission."""
    historical = congruent_ellipse_los_test_successor(root)
    if historical is None:
        return manifest_bytes
    loaded = _oval_wall_los_receipt(root, historical[0])
    if loaded is None:
        return manifest_bytes
    receipt, _ = loaded
    current = cast(
        EngineBuildManifestPayload,
        json.loads(manifest_bytes, object_pairs_hook=_selection_object),
    )
    if (
        hashlib.sha256(manifest_bytes).hexdigest() != receipt["runtime_manifest"]["after"]
        or current["fingerprint"] != receipt["runtime_fingerprint"]["after"]
    ):
        raise SystemExit("Oval wall LOS current manifest differs from the reviewed successor.")
    resources = {entry["path"]: entry for entry in current["resources"]}
    for path, change in receipt["sources"].items():
        name = path.removeprefix("src/")
        entry = resources[name]
        if entry["sha256"] != change["after"]:
            raise SystemExit("Oval wall LOS changed resource differs from its current manifest.")
        resources[name] = {
            **entry,
            "byte_length": receipt["source_preimage_lengths"][path],
            "sha256": change["before"],
        }
    fingerprint = receipt["runtime_fingerprint"]["before"]
    preimage = canonical_engine_build_manifest_text(
        {
            **current,
            "fingerprint": fingerprint,
            "build_id": ENGINE_BUILD_ID_PREFIX + fingerprint,
            "resources": [resources[name] for name in sorted(resources)],
        }
    ).encode()
    if hashlib.sha256(preimage).hexdigest() != receipt["runtime_manifest"]["before"]:
        raise SystemExit(
            "Oval wall LOS source preimages do not reconstruct the preceding manifest."
        )
    return preimage
