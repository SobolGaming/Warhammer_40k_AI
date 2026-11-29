"""Admit the exact Horrifying Beauty test and runtime change after the Exalted base."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, cast

from scripts.behavioral_selection_members import (
    _selection_members,  # pyright: ignore[reportPrivateUsage]
    _selection_no_links,  # pyright: ignore[reportPrivateUsage]
    _selection_object,  # pyright: ignore[reportPrivateUsage]
)
from scripts.milli_inch_test_admission import MANIFEST
from warhammer40k_core.build_identity import (
    ENGINE_BUILD_ID_PREFIX,
    EngineBuildManifestPayload,
    EngineBuildResourcePayload,
    canonical_engine_build_manifest_text,
)

BASE = "3709156d3d80b7f1b0dbea80a34dcf235305a4a7"
RECEIPT = "data/source_audits/ci64_provenance_v1/horrifying-beauty-fight-start-v1.json"
RECEIPT_SHA256 = "b45c7aeb6ca402db7c69cad441020b2586cd0ffa8439c2417903093f9372e32f"
OWNER = "tests/factions/chaos_daemons/integration/test_horrifying_beauty.py"


class _ManifestIdentity(TypedDict):
    sha256: str
    fingerprint: str


class _Receipt(TypedDict):
    schema: str
    base: str
    base_manifest: _ManifestIdentity
    manifest: _ManifestIdentity
    sources: dict[str, EngineBuildResourcePayload | None]
    tests: dict[str, dict[str, object]]


@dataclass(frozen=True, slots=True)
class HorrifyingBeautyAdmission:
    raw: bytes
    base_manifest: bytes
    manifest_sha256: str
    fingerprint: str
    sources: dict[str, str | None]
    tests: dict[str, dict[str, object]]


def horrifying_beauty_admission(root: Path) -> HorrifyingBeautyAdmission | None:
    receipt = root / RECEIPT
    _selection_no_links(root, receipt)
    if not receipt.exists():
        return None
    raw = receipt.read_bytes()
    if hashlib.sha256(raw).hexdigest() != RECEIPT_SHA256:
        raise SystemExit("Horrifying Beauty admission source receipt drifted.")
    data = cast(_Receipt, json.loads(raw, object_pairs_hook=_selection_object))
    if (
        data.keys() != _Receipt.__required_keys__
        or data["schema"] != "finite-horrifying-beauty-fight-start-v1"
        or data["base"] != BASE
        or data["tests"].keys() != {OWNER}
    ):
        raise SystemExit("Horrifying Beauty admission inventory drifted.")
    path = root / MANIFEST
    _selection_no_links(root, path)
    manifest = _checked_manifest(path.read_bytes(), data["manifest"])
    live = {entry["path"]: entry for entry in manifest["resources"]}
    retained = dict(live)
    sources: dict[str, str | None] = {}
    for relative, previous in data["sources"].items():
        name = "src/" + relative
        path = root / name
        _selection_no_links(root, path)
        current = live.get(relative)
        if (
            current is None
            or current == previous
            or current["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            raise SystemExit("Horrifying Beauty runtime source drifted: " + name)
        if previous is None:
            del retained[relative]
            sources[name] = None
        else:
            retained[relative] = previous
            sources[name] = previous["sha256"]
    fingerprint = data["base_manifest"]["fingerprint"]
    before = canonical_engine_build_manifest_text(
        {
            **manifest,
            "fingerprint": fingerprint,
            "build_id": ENGINE_BUILD_ID_PREFIX + fingerprint,
            "resource_count": len(retained),
            "resources": [retained[name] for name in sorted(retained)],
        }
    ).encode()
    # The reviewed preimages must reconstruct the exact base manifest without
    # relying on a base commit object in a shallow test checkout.
    _checked_manifest(before, data["base_manifest"])
    return HorrifyingBeautyAdmission(
        raw,
        before,
        data["manifest"]["sha256"],
        data["manifest"]["fingerprint"],
        sources,
        _selection_members(data["tests"], root),
    )


def _checked_manifest(raw: bytes, identity: _ManifestIdentity) -> EngineBuildManifestPayload:
    data = cast(EngineBuildManifestPayload, json.loads(raw, object_pairs_hook=_selection_object))
    if identity != {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "fingerprint": data["fingerprint"],
    }:
        raise SystemExit("Horrifying Beauty runtime manifest identity drifted.")
    return data
