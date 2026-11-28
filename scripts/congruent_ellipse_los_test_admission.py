"""Byte-bound admission of the congruent ellipse LOS regression."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)
from scripts.terrain_cover_test_admission import RECEIPT_SHA256 as TERRAIN_COVER_SHA256

RECEIPT = "data/source_audits/ci64_provenance_v1/congruent-ellipse-los-test-v1.json"
RECEIPT_SHA256 = "a9cff20749de6ae4907c78adbbfea5100261969f59b17b1188d864589134a602"
BASE = "bdfca2271f4bf0b179fa6ad2fb5113d385b67f99"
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
    for path, change in receipt["sources"].items():
        _checked_bytes(root, path, change["after"])
    _selection_members({OWNER: receipt["test"]["after"]}, root)
    return receipt, raw
