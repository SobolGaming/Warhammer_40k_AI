"""Verify byte ranges for the reviewed December rules-only datasheet batch.

Bounds are package evidence, never selected by observations or calculated by
searching for the first analytics heading. Validation grants no package authority.
"""

from __future__ import annotations

from hashlib import sha256

import msgspec

from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    FactionSourceObservation,
)
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

_BOUNDS_SHA256 = "62ef2b150f6b7cb6bdfa5a3f66175b834dfdd3e11b3f69bead9273498289bdff"


class _Range(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    source_id: str
    url: str
    observed_at: str
    capture_sha256: str
    start: int
    end: int
    rules_sha256: str
    trailer_sha256: str


class _Review(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    audit_id: str
    audit_sha256: str
    records: tuple[_Range, ...]


_BOUNDS_BY_AUDIT_SHA256 = {
    "d3b47f58cbc5800eb74a2d91fcef06b136b4bd79a83b9118e37320e83ffd92a7": (
        "daemons-hellflayers-bounds.json",
        "75d03e49859335b64c3c09ac1391409c1cc4b48ab0eeaadeb8924afcd946de02",
    ),
    "e1db58f192a6db5a5827b91c4c1ea4e8f4cc6940f095b5cd300ffadd1edb3a3b": (
        "shadow-legion-csm-bounds.json",
        "9f35b8819f0a0c3acb51fdee8ea20bdead9aa6373c534b8f3f2f7addd2400e08",
    ),
    "14dbf3974b078e47290ca1b39d5b0980756b7f1eb3b1e4c79791163981453852": (
        "daemons-rules-bounds.json",
        _BOUNDS_SHA256,
    ),
    "c0b84098a7c07065cec32457403ddfd8440b530f817d57a7475c0041ddb89409": (
        "daemons-beasts-of-nurgle-bounds.json",
        "2c23e222bc00a89fc8ebbd1d33289044400700ab55e73f4a04883419c087f43d",
    ),
    "114d9fcb0791c642c5dfc5777ce94f8c57bb35ccc0418abced9a4a1c37193e40": (
        "daemons-pink-horrors-bounds.json",
        "682b9c33e4f62561b67a126af8643407293f6459d9aab631384f688a1839309a",
    ),
}


def _review(audit_sha256: str) -> _Review:
    pin = _BOUNDS_BY_AUDIT_SHA256.get(audit_sha256)
    if pin is None:
        raise FactionSourceError("Bounded faction audit bytes differ from review.")
    filename, expected_sha256 = pin
    try:
        raw = package_artifact_bytes(
            "warhammer40k_core.rules.source_packages.warhammer_40000_11th",
            "december_2026/" + filename,
        )
        if sha256(raw).hexdigest() != expected_sha256:
            raise FactionSourceError("Reviewed faction source bounds drifted.")
        return msgspec.json.decode(raw, type=_Review)
    except (OSError, SourcePackageArtifactError, msgspec.DecodeError) as exc:
        raise FactionSourceError("Reviewed faction source bounds are unavailable.") from exc


def _check_range(row: FactionSourceObservation, pin: _Range) -> None:
    capture = row.captured_text.encode("utf-8")
    start, end = pin.start, pin.end  # UTF-8 bytes, exclusive end including last rules newline.
    if (
        row.content_kind != "datasheet"
        or row.source_id != pin.source_id
        or row.source_url != pin.url
        or row.observed_at != pin.observed_at
        or row.operative_start != "MODELS"
        or not 0 < start < end < len(capture)
        or not capture[:start].endswith(b"\nUPDATES\n")
        or not capture[start:end].startswith(b"MODELS\n")
        or not capture[end - 1 :].startswith(b"\n\nSTATS\n")
        or capture.count(b"\nSTATS\n") != 1
        or capture.count(b"\nIN ARMY LISTS\n") != 1
        or b"\nIN ARMY LISTS\n" not in capture[end:]
    ):
        raise FactionSourceError("Faction datasheet boundaries or identity drifted.")
    if (
        sha256(capture).hexdigest() != pin.capture_sha256
        or sha256(capture[end:]).hexdigest() != pin.trailer_sha256
        or sha256(capture[start:end]).hexdigest() != pin.rules_sha256
        or capture[start:end] != row.operative_text.encode("utf-8")
    ):
        raise FactionSourceError("Faction datasheet differs from the reviewed byte ranges.")


def validate_reviewed_bounds(audit: FactionSourceAudit, raw: bytes) -> None:
    """Require exact coverage, immutable page bytes and the reviewed audit envelope."""
    review = _review(sha256(raw).hexdigest())
    if (
        audit.audit_schema != "core-v2-faction-source-audit-v3"
        or audit.app_version != "1008"
        or audit.audit_id != review.audit_id
        or not review.records
        or audit.selected_source_ids != tuple(pin.source_id for pin in review.records)
        or len(audit.observations) != len(review.records)
    ):
        raise FactionSourceError("Faction audit lacks its reviewed bounds inventory.")
    for row, pin in zip(audit.observations, review.records, strict=True):
        _check_range(row, pin)
    if sha256(raw).hexdigest() != review.audit_sha256:
        raise FactionSourceError("Bounded faction audit bytes differ from review.")
