"""Resolve pinned per-model assemblies without changing profile uniqueness."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from types import MappingProxyType

import msgspec

from warhammer40k_core.core.model_geometry_catalog import (
    ModelGeometryCatalogRecord,
    ModelGeometryCatalogRecordPayload,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.registered_hulls import RAISED_HULLS, RAISED_PROFILES, hull_digest


def _load() -> MappingProxyType[str, ModelGeometryCatalogRecord]:
    data = Path(__file__).with_name("registered_assemblies_v1.json").read_bytes()
    if (
        sha256(data).hexdigest()
        != "f0ceda89353402a528d599cc27442f54695d9dc2ffd7a08e23532828cbcb860d"
    ):
        raise ValueError("Registered assembly bytes changed.")
    rows = msgspec.json.decode(data, type=dict[str, ModelGeometryCatalogRecordPayload])
    if set(rows) != {k for k, v in RAISED_HULLS.items() if k != v.anchor}:
        raise ValueError("Registered assembly inventory changed.")
    out: dict[str, ModelGeometryCatalogRecord] = {}
    for key, row in rows.items():
        record = ModelGeometryCatalogRecord.from_payload(row)
        fit = RAISED_HULLS[key]
        if (
            record.stable_identity() != key
            or record.model_profile_id != fit.profile
            or hull_digest(row) != fit.record
            or record.to_payload() != row
        ):
            raise ValueError("Registered assembly source mismatch.")
        out[key] = record
    return MappingProxyType(out)


_ALTERNATES = _load()


def resolve_assembly(
    selection: ModelProfileSelection,
    anchor: ModelGeometryCatalogRecord | None,
    *,
    error: type[ValueError],
) -> ModelGeometryCatalogRecord | None:
    key = selection.geometry_variant_id
    if key is None:
        if selection.model_profile_id in RAISED_PROFILES:
            raise error("Registered physical assembly requires an explicit layout.")
        return anchor
    fit = RAISED_HULLS[key]
    if (
        anchor is None
        or anchor.stable_identity() != fit.anchor
        or hull_digest(anchor.to_payload()) != RAISED_HULLS[fit.anchor].record
    ):
        raise error("Registered physical assembly anchor mismatch.")
    return anchor if key == fit.anchor else _ALTERNATES[key]
