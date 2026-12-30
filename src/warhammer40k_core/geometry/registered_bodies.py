"""Authenticated physical components of models measured from a support base or FRAME."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from pathlib import Path
from types import MappingProxyType

import msgspec

from warhammer40k_core.geometry.model_body import (
    ModelBodyPart,
    ModelBodyPartPayload,
    validate_body_parts,
)
from warhammer40k_core.geometry.pose import GeometryError


class _Entry(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    profile: str
    owner: str
    record: str
    projection: str
    height_source: str
    root_height_inches: float
    body: tuple[ModelBodyPartPayload, ...]


class _Profiles(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    version: int
    source: str
    bindings: dict[str, _Entry]


@dataclass(frozen=True, slots=True)
class RegisteredBody:
    profile: str
    owner: str
    record: str
    projection: str
    height_source: str
    root_height_inches: float
    body: tuple[ModelBodyPart, ...]


def _read() -> MappingProxyType[str, RegisteredBody]:
    raw = Path(__file__).with_name("registered_bodies_v1.json").read_bytes()
    if (
        sha256(raw).hexdigest()
        != "efcab7299e380ebad8defe4298447f46a69934f38bdfbe9e69df243688f90c28"
    ):
        raise GeometryError("Model body registry digest changed.")
    registry = msgspec.json.decode(raw, type=_Profiles)
    if registry.version != 1 or not registry.source or not registry.bindings:
        raise GeometryError("Invalid body registry.")
    bindings: dict[str, RegisteredBody] = {}
    for key, row in registry.bindings.items():
        parts = tuple(ModelBodyPart.from_payload(item) for item in row.body)
        validate_body_parts(parts)
        if (
            not all(
                (key, row.profile, row.owner, row.record, row.projection, row.height_source, parts)
            )
            or not isfinite(row.root_height_inches)
            or row.root_height_inches <= 0
            or any(p.is_hull_projection for p in parts)
            or any(r.profile == row.profile for r in bindings.values())
        ):
            raise GeometryError("Incomplete or ambiguous model body authority.")
        bindings[key] = RegisteredBody(
            row.profile,
            row.owner,
            row.record,
            row.projection,
            row.height_source,
            row.root_height_inches,
            parts,
        )
    return MappingProxyType(bindings)


BODIES = _read()
BODY_PROFILES = frozenset(r.profile for r in BODIES.values())
BODY_HEIGHT_SOURCES = frozenset(r.height_source for r in BODIES.values())
