from __future__ import annotations

import hashlib
import json
from functools import cache
from typing import cast

import msgspec

from warhammer40k_core.rules.faction_source_governance import FactionSourceError
from warhammer40k_core.rules.source_overlay import (
    SourceOverlayPack,
    SourceOverlayPackDraftPayload,
    SourceReleaseManifest,
)
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

from . import mfm_2026_12, starfang_keyword_2026_11

ARTIFACT_NAME = "december_2026/foot-warlock-overlay.json"
ARTIFACT_SHA256 = "8389a1cc4c3e598e6808ebd1ab83b57a62e56e1794b49c44bdadc81058903296"
OBSERVATION_ID = "faction-app:aeldari:datasheet:warlock:app-data-1008"
OBSERVATION_SHA256 = "978d20ae86d907ddee6d4d7d9b20dd725624307db1c2549803560e3b036d44f1"
SOURCE_URL = "https://www.40k.app/1008/factions/aeldari/units/warlock"
_SOURCE_ROWS = (("000000585:3", "Runes of Fortune"), ("000000585:4", "Psychic Communion"))


@cache
def overlay_pack() -> SourceOverlayPack:
    mfm_2026_12.faction_package()
    matches = tuple(
        row
        for row in mfm_2026_12.source_audit().observations
        if row.observation_id == OBSERVATION_ID
    )
    if len(matches) != 1:
        raise FactionSourceError("Expected one admitted v1008 foot Warlock observation.")
    source = matches[0]
    if (
        source.app_version != "1008"
        or source.source_url != SOURCE_URL
        or source.source_observation_sha256 != OBSERVATION_SHA256
    ):
        raise FactionSourceError("Foot Warlock source identity changed.")
    raw = package_artifact_bytes(__name__.rpartition(".")[0], ARTIFACT_NAME)
    decoded: object = json.loads(raw)
    if type(decoded) is not dict:
        raise FactionSourceError("Foot Warlock overlay must inherit its base package identity.")
    payload: dict[str, object] = {}
    for key, value in cast(dict[object, object], decoded).items():
        if not isinstance(key, str):
            raise FactionSourceError("Foot Warlock overlay keys must be strings.")
        payload[key] = value
    if payload.keys() != {
        "package_id",
        "catalog_version",
        "target_edition",
        "effective_date",
        "schema_version",
        "operations",
    }:
        raise FactionSourceError("Foot Warlock overlay must inherit its base package identity.")
    prior = starfang_keyword_2026_11.source_release_manifest()
    package_id = payload.pop("package_id")
    catalog_version = payload.pop("catalog_version")
    complete: dict[str, object] = {
        "package_id": package_id,
        "catalog_version": catalog_version,
        "base_source_package_id": prior.base_source_package_id.to_payload(),
        **payload,
    }
    pinned = json.dumps(complete, ensure_ascii=False, indent=2).encode("utf-8")
    if hashlib.sha256(pinned).hexdigest() != ARTIFACT_SHA256:
        raise FactionSourceError("Foot Warlock source overlay bytes changed.")
    draft = msgspec.json.decode(pinned, type=SourceOverlayPackDraftPayload)
    operations = draft["operations"]
    if len(operations) != len(_SOURCE_ROWS):
        raise FactionSourceError("Foot Warlock source overlay row scope changed.")
    for operation, (row_id, heading) in zip(operations, _SOURCE_ROWS, strict=True):
        fields = operation["fields"]
        if (
            operation["operation_kind"] != "update_row"
            or operation["source_table"] != "Datasheets_abilities"
            or operation["source_row_id"] != row_id
            or operation["source_reference"] != source.source_url
            or fields.keys() != {"description"}
            or f"\n{heading}\n\n{fields['description']}\n\n" not in source.operative_text
        ):
            raise FactionSourceError("Foot Warlock source overlay is outside its admitted text.")
    return SourceOverlayPack.from_unhashed_payload(draft)


def source_release_manifest() -> SourceReleaseManifest:
    pack = overlay_pack()
    prior = starfang_keyword_2026_11.source_release_manifest()
    return SourceReleaseManifest(
        release_id="aeldari-foot-warlock-source-release-2026-12",
        catalog_version=pack.catalog_version,
        base_source_package_id=pack.base_source_package_id,
        base_source_edition=prior.base_source_edition,
        target_edition=pack.target_edition,
        overlay_package_ids=(pack.package_id,),
    )
