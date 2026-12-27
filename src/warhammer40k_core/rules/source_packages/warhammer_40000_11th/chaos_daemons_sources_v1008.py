"""Exact December datasheet source packages for the reviewed Daemons batch."""

from __future__ import annotations

from functools import cache
from hashlib import sha256

from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceAudit,
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import faction_source_package_from_audit
from warhammer40k_core.rules.source_evidence import RuleSourcePackage
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

BOUNDED_ID = "december-v1008-daemons-and-thralls-2026-12-16"
GNARLMAW_ID = "december-v1008-daemons-gnarlmaw-2026-12-15"
HELLFLAYERS_ID = "december-v1008-daemons-hellflayers-2026-12-23"
_PINS = {
    HELLFLAYERS_ID: (
        "daemons-hellflayers-audit.json",
        "d3b47f58cbc5800eb74a2d91fcef06b136b4bd79a83b9118e37320e83ffd92a7",
        "reviewed-december-v1008-daemons-hellflayers",
    ),
    "december-v1008-shadow-legion-csm-2026-12-17": (
        "shadow-legion-csm-audit.json",
        "e1db58f192a6db5a5827b91c4c1ea4e8f4cc6940f095b5cd300ffadd1edb3a3b",
        "reviewed-december-v1008-shadow-legion-csm",
    ),
    "december-v1008-daemons-beasts-of-nurgle-2026-12-16": (
        "daemons-beasts-of-nurgle-audit.json",
        "c0b84098a7c07065cec32457403ddfd8440b530f817d57a7475c0041ddb89409",
        "reviewed-december-v1008-daemons-beasts-of-nurgle",
    ),
    "december-v1008-daemons-pink-horrors-2026-12-16": (
        "daemons-pink-horrors-audit.json",
        "114d9fcb0791c642c5dfc5777ce94f8c57bb35ccc0418abced9a4a1c37193e40",
        "reviewed-december-v1008-daemons-pink-horrors",
    ),
    BOUNDED_ID: (
        "daemons-rules-audit.json",
        "14dbf3974b078e47290ca1b39d5b0980756b7f1eb3b1e4c79791163981453852",
        "reviewed-december-v1008-daemons-and-thralls",
    ),
    GNARLMAW_ID: (
        "daemons-gnarlmaw-audit.json",
        "1f95841fa4553337012253f93ef059496cc6790f8113715ae1c81c7d733c8dc1",
        "reviewed-december-v1008-daemons-gnarlmaw",
    ),
}


def load_audit_bytes(audit_id: str, raw: bytes) -> FactionSourceAudit:
    if audit_id not in _PINS or sha256(raw).hexdigest() != _PINS[audit_id][1]:
        raise FactionSourceError("Unregistered December datasheet audit bytes or identity.")
    audit = validate_faction_source_audit_bytes(raw)
    if audit.audit_id != audit_id:
        raise FactionSourceError("December datasheet audit identity mismatch.")
    return audit


@cache
def source_audit(audit_id: str) -> FactionSourceAudit:
    if audit_id not in _PINS:
        raise FactionSourceError("Unknown December datasheet audit.")
    path = "december_2026/" + _PINS[audit_id][0]
    raw = package_artifact_bytes(__name__.rpartition(".")[0], path)
    return load_audit_bytes(audit_id, raw)


@cache
def source_package(audit_id: str) -> RuleSourcePackage:
    audit = source_audit(audit_id)
    return faction_source_package_from_audit(audit, package_name=_PINS[audit_id][2])
