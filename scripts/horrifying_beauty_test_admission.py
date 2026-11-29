"""Authenticate consecutive Fight-start runtime and test additions."""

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
RECEIPT_SHA256 = "48c357662de49ac97b9733d7ef7ba4db9780f4f92c929d4c7fd20d2c4b629814"
OWNER = "tests/factions/chaos_daemons/integration/test_horrifying_beauty.py"
DISEASE_BASE = "b4c47e76b61c4b9fc67e9a1931c83c4a08144f82"
DISEASE_RECEIPT = "data/source_audits/ci64_provenance_v1/disease-of-mirth-fight-start-v1.json"
DISEASE_RECEIPT_SHA256 = "3bb2ed5c45b064f8c79ea4a0f89bc609cc4656c5c303e98aca8d4e415ea6e52f"
DISEASE_OWNER = "tests/factions/chaos_daemons/integration/test_disease_of_mirth.py"
DARK_MASTER_BASE = "0735816f1e3bcfb11bc1d5386461a4aa6cf3ac95"
DARK_MASTER_RECEIPT = "data/source_audits/ci64_provenance_v1/dark-master-shadow-v1.json"
DARK_MASTER_RECEIPT_SHA256 = "b0b809db9b8425b7b1ae21c5ea867915d45d960c58020d1b4c7342716910aa68"
DARK_MASTER_OWNER = "tests/factions/chaos_daemons/integration/test_dark_master.py"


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
class FightStartAdmission:
    raw: bytes
    base_manifest: bytes
    manifest_sha256: str
    fingerprint: str
    sources: dict[str, str | None]
    tests: dict[str, dict[str, object]]


def dark_master_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=DARK_MASTER_RECEIPT,
        receipt_digest=DARK_MASTER_RECEIPT_SHA256,
        name="Dark Master",
        schema="finite-dark-master-shadow-v1",
        base=DARK_MASTER_BASE,
        owner=DARK_MASTER_OWNER,
    )


def disease_of_mirth_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=DISEASE_RECEIPT,
        receipt_digest=DISEASE_RECEIPT_SHA256,
        name="Disease of Mirth",
        schema="finite-disease-of-mirth-fight-start-v1",
        base=DISEASE_BASE,
        owner=DISEASE_OWNER,
        successor=dark_master_admission(root),
    )


def horrifying_beauty_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=RECEIPT,
        receipt_digest=RECEIPT_SHA256,
        name="Horrifying Beauty",
        schema="finite-horrifying-beauty-fight-start-v1",
        base=BASE,
        owner=OWNER,
        successor=disease_of_mirth_admission(root),
    )


def _load_admission(
    root: Path,
    *,
    receipt_name: str,
    receipt_digest: str,
    name: str,
    schema: str,
    base: str,
    owner: str,
    successor: FightStartAdmission | None = None,
) -> FightStartAdmission | None:
    receipt = root / receipt_name
    _selection_no_links(root, receipt)
    if not receipt.exists():
        if successor is not None:
            raise SystemExit(f"{name} admission is required by its successor.")
        return None
    raw = receipt.read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_digest:
        raise SystemExit(f"{name} admission source receipt drifted.")
    data = cast(_Receipt, json.loads(raw, object_pairs_hook=_selection_object))
    if (
        data.keys() != _Receipt.__required_keys__
        or data["schema"] != schema
        or data["base"] != base
        or data["tests"].keys() != {owner}
    ):
        raise SystemExit(f"{name} admission inventory drifted.")
    path = root / MANIFEST
    _selection_no_links(root, path)
    raw_manifest = path.read_bytes() if successor is None else successor.base_manifest
    manifest = _checked_manifest(raw_manifest, data["manifest"], name)
    live = {entry["path"]: entry for entry in manifest["resources"]}
    retained = dict(live)
    sources: dict[str, str | None] = {}
    for relative, previous in data["sources"].items():
        relative_source = "src/" + relative
        path = root / relative_source
        _selection_no_links(root, path)
        current = live.get(relative)
        observed = (
            successor.sources[relative_source]
            if successor is not None and relative_source in successor.sources
            else hashlib.sha256(path.read_bytes()).hexdigest()
        )
        if current is None or current == previous or current["sha256"] != observed:
            raise SystemExit(f"{name} runtime source drifted: {relative_source}")
        if previous is None:
            del retained[relative]
            sources[relative_source] = None
        else:
            retained[relative] = previous
            sources[relative_source] = previous["sha256"]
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
    _checked_manifest(before, data["base_manifest"], name)
    return FightStartAdmission(
        raw,
        before,
        data["manifest"]["sha256"],
        data["manifest"]["fingerprint"],
        sources,
        _selection_members(data["tests"], root),
    )


def _checked_manifest(
    raw: bytes, identity: _ManifestIdentity, name: str
) -> EngineBuildManifestPayload:
    data = cast(EngineBuildManifestPayload, json.loads(raw, object_pairs_hook=_selection_object))
    if identity != {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "fingerprint": data["fingerprint"],
    }:
        raise SystemExit(f"{name} runtime manifest identity drifted.")
    return data
