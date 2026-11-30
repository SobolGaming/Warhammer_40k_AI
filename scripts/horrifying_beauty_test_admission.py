"""Authenticate consecutive Fight-start runtime and test additions."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict, cast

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
DARK_MASTER_RECEIPT_SHA256 = "1cb82bfc614191c263f040613729f45f2457d1d575b081cab0bf3d019e5d4070"
DARK_MASTER_OWNER = "tests/factions/chaos_daemons/integration/test_dark_master.py"
CRAVEN_BASE = "6b9cfb8ebb00d74b2dd23212dffbab7a60a20025"
CRAVEN_RECEIPT = "data/source_audits/ci64_provenance_v1/punish-the-craven-v1.json"
CRAVEN_RECEIPT_SHA256 = "7c53a527a8eb2763e24dcb241325498abccac1e59a1b03287f0294e8d4ce3ff7"
CRAVEN_OWNER = "tests/factions/world_eaters/unit/test_berzerkers_v995_roster_source.py"
CRAVEN_TOOL = "tools/generate_berzerkers_development_catalog.py"

DARK_MASTER_BEHAVIOR_RECEIPT = (
    "data/source_audits/ci64_provenance_v1/dark-master-behavior-fix-v1.json"
)
DARK_MASTER_BEHAVIOR_SHA256 = "b022681779508a879b3e012e384222cbe6a52aa25464a135d9dec86b1ca3b8d0"
CHARGE_POLICY_OWNER = "tests/infrastructure/adapters/test_charge_cp_policy.py"
DEADLY_DEMISE_OWNER = "tests/infrastructure/source/unit/test_deadly_demise_descriptions.py"


def dark_master_behavior_test_successors(
    root: Path,
    *,
    charge_tests: dict[str, dict[str, object]],
    retained_cutover_sha256: str,
) -> tuple[dict[str, dict[str, object]], bytes]:
    from scripts.build_test_shards import CUTOVER_PATH

    path = root / DARK_MASTER_BEHAVIOR_RECEIPT
    _selection_no_links(root, path)
    if not path.exists():
        return {}, b""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DARK_MASTER_BEHAVIOR_SHA256:
        raise SystemExit("Dark Master behavioral test receipt drifted.")
    record = json.loads(raw, object_pairs_hook=_selection_object)
    if (
        record.keys() != {"schema", "base", "tests"}
        or record["schema"] != "finite-dark-master-behavior-fix-v1"
        or record["base"] != DARK_MASTER_BASE
        or record["tests"].keys() != {CHARGE_POLICY_OWNER, DEADLY_DEMISE_OWNER}
    ):
        raise SystemExit("Dark Master behavioral test inventory drifted.")

    cutover = root / CUTOVER_PATH
    _selection_no_links(root, cutover)
    cutover_raw = cutover.read_bytes()
    if hashlib.sha256(cutover_raw).hexdigest() != retained_cutover_sha256:
        raise SystemExit("Dark Master behavioral test cutover preimage drifted.")
    historical = json.loads(cutover_raw, object_pairs_hook=_selection_object)
    before = {
        CHARGE_POLICY_OWNER: charge_tests[CHARGE_POLICY_OWNER],
        DEADLY_DEMISE_OWNER: historical["active_files"][DEADLY_DEMISE_OWNER],
    }
    after = {}
    for owner, old in before.items():
        change = record["tests"][owner]
        if (
            change.keys() != {"before", "after"}
            or change["before"] != old
            or change["after"] == old
        ):
            raise SystemExit(f"Dark Master behavioral test predecessor differs: {owner}")
        after[owner] = change["after"]
    return _selection_members(after, root), raw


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
    source_tools: NotRequired[dict[str, dict[str, str]]]


@dataclass(frozen=True, slots=True)
class FightStartAdmission:
    raw: bytes
    base_manifest: bytes
    manifest_sha256: str
    fingerprint: str
    sources: dict[str, str | None]
    tests: dict[str, dict[str, object]]
    source_preimages: dict[str, str | None]


def primary_choice_source_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-primary-choice-source-runtime-v1.json",
        receipt_digest="0459b18314b098a8b7f4b9d5f6282eb3e299e7210a19a69aa88ee48daff18735",
        name="Stage 4 Primary choice source",
        schema="finite-stage4-primary-choice-source-runtime-v1",
        base="9c76b72915cd354b6114be23e2417bd268a77cf0",
        owner=None,
    )


def viewer_marker_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-viewer-marker-runtime-v1.json",
        receipt_digest="f47788fa4de34a54026a89f1c936414e94c9c914fa2f6d7922a2aff8d0359baf",
        name="Stage 4 viewer marker",
        schema="finite-stage4-viewer-marker-runtime-v1",
        base="13b1f6fac2546df626b077bf4795f6620581430f",
        owner=None,
        successor=primary_choice_source_runtime_admission(root),
    )


def fractured_fronts_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-fractured-fronts-runtime-v1.json",
        receipt_digest="f959c4d36521e4848796f482116acd223b3ff8f2aa59d4e0838fd0d63d07b309",
        name="Stage 4 Fractured Fronts",
        schema="finite-stage4-fractured-fronts-runtime-v1",
        base="a82b1485ad273587c7bf77da4d6240bc6d625ab6",
        owner=None,
        successor=viewer_marker_runtime_admission(root),
    )


def punish_the_craven_admission(root: Path) -> FightStartAdmission | None:
    from scripts.engine_numerical_identity_test_admission import selection_craven_admission

    return selection_craven_admission(root, _validate_punish_the_craven_admission)


def _validate_punish_the_craven_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=CRAVEN_RECEIPT,
        receipt_digest=CRAVEN_RECEIPT_SHA256,
        name="Punish the Craven",
        schema="finite-punish-the-craven-v1",
        base=CRAVEN_BASE,
        owner=CRAVEN_OWNER,
        successor=fractured_fronts_runtime_admission(root),
    )


def pickup_layout_runtime_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name="data/source_audits/ci64_provenance_v1/stage4-pickup-layout-runtime-v1.json",
        receipt_digest="23987c9b1be5f0a5e84f8bf9ffc8d9302ecb1c99578f366e404f6bd9bbe882ba",
        name="Stage 4 pickup layout",
        schema="finite-stage4-pickup-layout-runtime-v1",
        base="00769a90e7e0c23afda7281de42d5b2ddf65f71c",
        owner=None,
        successor=punish_the_craven_admission(root),
    )


def dark_master_admission(root: Path) -> FightStartAdmission | None:
    return _load_admission(
        root,
        receipt_name=DARK_MASTER_RECEIPT,
        receipt_digest=DARK_MASTER_RECEIPT_SHA256,
        name="Dark Master",
        schema="finite-dark-master-shadow-v1",
        base=DARK_MASTER_BASE,
        owner=DARK_MASTER_OWNER,
        successor=pickup_layout_runtime_admission(root),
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
    owner: str | None,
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
    expected_keys = _Receipt.__required_keys__ - {"source_tools"}
    if base == CRAVEN_BASE:
        expected_keys = expected_keys | {"source_tools"}
    if (
        data.keys() != expected_keys
        or data["schema"] != schema
        or data["base"] != base
        or data["tests"].keys() != ({owner} if owner is not None else set())
    ):
        raise SystemExit(f"{name} admission inventory drifted.")
    path = root / MANIFEST
    _selection_no_links(root, path)
    raw_manifest = path.read_bytes() if successor is None else successor.base_manifest
    manifest = _checked_manifest(raw_manifest, data["manifest"], name)
    live = {entry["path"]: entry for entry in manifest["resources"]}
    retained = dict(live)
    sources: dict[str, str | None] = {}
    inherited_preimages = {} if successor is None else successor.source_preimages
    for relative, previous in data["sources"].items():
        relative_source = "src/" + relative
        path = root / relative_source
        _selection_no_links(root, path)
        current = live.get(relative)
        observed = (
            inherited_preimages[relative_source]
            if relative_source in inherited_preimages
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
    if base == CRAVEN_BASE:
        tools = data.get("source_tools")
        if tools is None or tools.keys() != {CRAVEN_TOOL}:
            raise SystemExit("Punish the Craven source tool inventory drifted.")
        tool = root / CRAVEN_TOOL
        _selection_no_links(root, tool)
        change = tools[CRAVEN_TOOL]
        if (
            change.keys() != {"before", "after"}
            or change["before"] == change["after"]
            or hashlib.sha256(tool.read_bytes()).hexdigest() != change["after"]
        ):
            raise SystemExit("Punish the Craven source tool drifted.")
        sources[CRAVEN_TOOL] = change["before"]
        if successor is not None:
            # The earlier pickup receipt needs the verified registry preimage
            # across this intervening transition.
            sources = {**successor.sources, **sources}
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
        {} if owner is None else _selection_members(data["tests"], root),
        {**inherited_preimages, **sources},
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
