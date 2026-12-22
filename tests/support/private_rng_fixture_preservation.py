"""Authenticate the finite test-fixture migration before historical proof reads.

Live references still execute current modules. This boundary reconstructs only
reviewed pre-migration test evidence; it never accepts a runtime save or replay.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, TypedDict, cast

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = "data/source_audits/private_rng_fixture_preimages_v1.json"
EVIDENCE_SHA256 = "9ac0a8797daf82c33832d94d81a93592b9ca9ffc1a6a746b626c4ffe0fb57fba"
BASE = "2b640ffca912f72d74e3b08cec0c0c4b12ce776a"


class FixtureEdit(TypedDict):
    added: str
    removed: str
    offset: int


class FixtureRecord(TypedDict):
    before_sha256: str
    after_sha256: str
    edits: list[FixtureEdit]


def private_rng_fixture_records() -> dict[str, FixtureRecord]:
    raw = (ROOT / EVIDENCE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != EVIDENCE_SHA256:
        raise ValueError("Private RNG fixture evidence bytes drifted.")
    value = cast(dict[str, Any], json.loads(raw))
    if (
        type(value) is not dict
        or set(value) != {"schema", "base", "records"}
        or value["schema"] != "private-rng-fixture-preimages-v1"
        or value["base"] != BASE
        or type(value["records"]) is not dict
    ):
        raise ValueError("Private RNG fixture evidence identity drifted.")
    records = cast(dict[str, FixtureRecord], value["records"])
    for relative, record in records.items():
        if (
            not relative.startswith("tests/")
            or ".." in Path(relative).parts
            or set(record) != {"before_sha256", "after_sha256", "edits"}
            or any(
                type(digest) is not str
                or len(digest) != 64
                or any(character not in "0123456789abcdef" for character in digest)
                for digest in (record["before_sha256"], record["after_sha256"])
            )
            or not record["edits"]
        ):
            raise ValueError("Private RNG fixture record drifted.")
        offsets: list[int] = []
        for edit in record["edits"]:
            if (
                set(edit) != {"added", "removed", "offset"}
                or type(edit["added"]) is not str
                or type(edit["removed"]) is not str
                or type(edit["offset"]) is not int
                or edit["offset"] < 0
            ):
                raise ValueError("Private RNG fixture edit shape drifted.")
            offsets.append(edit["offset"])
        if offsets != sorted(set(offsets)):
            raise ValueError("Private RNG fixture edit order drifted.")
    return records


def private_rng_fixture_predecessor(relative: str, current: bytes, *, root: Path = ROOT) -> bytes:
    """Reconstruct exactly pinned test evidence, preserving every unrelated byte."""
    records = private_rng_fixture_records()
    if relative not in records:
        return current
    record = records[relative]
    digest = hashlib.sha256(current).hexdigest()
    if relative == _ISSUE_881_FIXTURE and digest == _ISSUE_881_SUCCESSOR_SHA256:
        current = issue_881_fixture_predecessor(root, relative, current)
        digest = hashlib.sha256(current).hexdigest()
    if digest == record["before_sha256"]:
        return current
    if digest != record["after_sha256"]:
        current = _stage4_grey_knights_predecessor(root, relative, digest, record["after_sha256"])
        if hashlib.sha256(current).hexdigest() != record["after_sha256"]:
            raise ValueError("Private RNG fixture successor bytes drifted: " + relative)
    predecessor = current
    for edit in reversed(record["edits"]):
        added = edit["added"].encode()
        offset = edit["offset"]
        if predecessor[offset : offset + len(added)] != added:
            raise ValueError("Private RNG fixture edit bytes drifted: " + relative)
        predecessor = (
            predecessor[:offset] + edit["removed"].encode() + predecessor[offset + len(added) :]
        )
    if hashlib.sha256(predecessor).hexdigest() != record["before_sha256"]:
        raise ValueError("Private RNG fixture predecessor bytes drifted: " + relative)
    return predecessor


def _stage4_grey_knights_predecessor(
    root: Path, relative: str, successor_digest: str, predecessor_digest: str
) -> bytes:
    from scripts.engine_numerical_identity_test_admission import (
        STAGE4_GREY_KNIGHTS_OWNER,
        stage4_turn_end_primary_test_receipt,
    )

    drift = "Private RNG fixture successor bytes drifted: " + relative
    if relative != STAGE4_GREY_KNIGHTS_OWNER:
        raise ValueError(drift)
    try:
        transition, _ = stage4_turn_end_primary_test_receipt(root)
    except SystemExit as error:
        raise ValueError(drift) from error
    change = transition["tests"][relative]
    # The December caller supplies the roster to the move completion registry.
    # Authenticate both versions before following the original Stage 4 chain.
    if successor_digest == "1c5feb1b1e6bfded5e3a56aa023a7951c0df089aa1a67669ff28341b8a8e991d":
        december_base = "420d0e48a2732b4bec98a106f76d6eb9a409273f"
        prior = subprocess.check_output(["git", "show", f"{december_base}:{relative}"], cwd=root)
        successor_digest = hashlib.sha256(prior).hexdigest()
    if (
        successor_digest != change["after"]["sha256"]
        or predecessor_digest != change["before"]["sha256"]
    ):
        raise ValueError(drift)
    return subprocess.check_output(["git", "show", f"{transition['base']}:{relative}"], cwd=root)


_ISSUE_881_BASE = "5429e04139c7378ed6e5e95ee0ec537a90f53a95"
_ISSUE_881_FIXTURE = "tests/shared/category_migration/phase18f_session_commands.py"
_ISSUE_881_PREDECESSOR_SHA256 = "5d63c68c6bd91fca2ef80148bf80769e2ceaee871fbb90f199e1718688c910ff"
_ISSUE_881_SUCCESSOR_SHA256 = "dd369082a076c612129f904948e0a5e680e04fda019c4b0e09efc1bdb7374c46"


def issue_881_fixture_predecessor(root: Path, relative: str, current: bytes) -> bytes:
    """Admit only reviewed live fixture bytes before serving historical proof."""
    from tests.d07_geometry_containment import read_owned_geometry_member
    from tools.performance_policy import git

    if relative != _ISSUE_881_FIXTURE:
        raise ValueError("Issue 881 fixture has no declared current successor: " + relative)
    live = read_owned_geometry_member(root, relative)
    if live != current or hashlib.sha256(live).hexdigest() != _ISSUE_881_SUCCESSOR_SHA256:
        raise ValueError("Issue 881 fixture successor bytes drifted: " + relative)
    prior = git(root, "show", f"{_ISSUE_881_BASE}:{relative}")
    if hashlib.sha256(prior).hexdigest() != _ISSUE_881_PREDECESSOR_SHA256:
        raise ValueError("Issue 881 fixture predecessor bytes drifted: " + relative)
    return prior
