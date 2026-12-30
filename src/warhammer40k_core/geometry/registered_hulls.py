"""Immutable source and projection identities for reviewed raised hull assemblies."""

from __future__ import annotations

import hashlib
import json
from math import isfinite
from pathlib import Path
from types import MappingProxyType

import msgspec


def hull_digest(value: object) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


class RaisedHull(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    anchor: str
    record: str
    projection: str
    profile: str
    root_height_inches: float
    sheet: str
    sheet_digest: str
    owner: str
    weapons: tuple[tuple[str, str], ...]
    loadouts: tuple[str, ...]
    sources: tuple[str, ...]
    height_source: str


class _Registry(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    version: int
    bindings: dict[str, RaisedHull]


def _read() -> MappingProxyType[str, RaisedHull]:
    raw = Path(__file__).with_name("registered_hulls_v1.json").read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "6699852e3466dcc77bc29aa67d0089ce8260b416094dff42e463cffd8ca9b57f"
    ):
        raise ValueError("Raised hull source identity changed.")
    table = msgspec.json.decode(raw, type=_Registry)
    if table.version != 1 or not table.bindings:
        raise ValueError("Invalid raised hull registry.")
    for key, row in table.bindings.items():
        if (
            not key
            or row.anchor not in table.bindings
            or table.bindings[row.anchor].anchor != row.anchor
            or table.bindings[row.anchor].profile != row.profile
            or not row.profile
            or not row.sheet
            or not row.sources
            or not row.height_source
            or not row.owner
            or not row.weapons
            or len(dict(row.weapons)) != len(row.weapons)
            or not row.loadouts
            or len(set(row.loadouts)) != len(row.loadouts)
            or not isfinite(row.root_height_inches)
            or row.root_height_inches <= 0
        ):
            raise ValueError("Incomplete raised hull binding.")
    return MappingProxyType(table.bindings)


RAISED_HULLS = _read()
RAISED_HEIGHT_SOURCES = frozenset(r.height_source for r in RAISED_HULLS.values())
RAISED_PROFILES = frozenset(r.profile for r in RAISED_HULLS.values())
