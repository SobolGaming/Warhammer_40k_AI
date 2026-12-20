"""Stock Great Unclean One, December 2026 MFM and Chaos Daemons pack v1.3 pp. 66-67."""

from __future__ import annotations

import json
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.core.wargear import Wargear
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import mfm_2026_12

SHEET_ID = "000001130"
PAGE_ID = "faction-app:chaos-daemons:datasheet:great-unclean-one"
_PROFILE = "cdc2a26a1d39696a0a898a5627d7ff17b1fe2975777e2a8a19c92e89795ee8f6"
_OBSERVATION = "c01ed2cba07f8ba4d05eb382f1fbefd36bfabd63912225201bdc3d0c360b62fe"
_RULES = "1c24440d570318d988556db2eb0979b64932b6a45b84771f8863026ff8af994c"
_BELL = "4ed0078ed7759f67241964fba059fe5f0fe8426a6c3c65ef5901ac805a954913"


@cache
def component() -> tuple[DatasheetDefinition, tuple[Wargear, ...], ModelGeometryCatalogRecord]:
    """Bind the existing MFM observation without importing an expanded roster."""
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "december_2026/daemons-great-unclean-one.json"
    )
    if sha256(raw).hexdigest() != _PROFILE:
        raise SourcePackageArtifactError("Great Unclean One profile changed.")
    (page,) = (v for v in mfm_2026_12.source_audit().observations if v.source_id == PAGE_ID)
    text = mfm_2026_12.faction_package().source_catalog.source_text_by_id(PAGE_ID).raw_text
    rules, boundary, trailer = text.partition("\n\nSTATS\n")
    if (
        page.source_observation_sha256 != _OBSERVATION
        or text != page.operative_text
        or not boundary
        or "\nIN ARMY LISTS\n" not in trailer
        or sha256(rules.encode()).hexdigest() != _RULES
    ):
        raise SourcePackageArtifactError("Great Unclean One observation changed.")
    row = json.loads(raw)
    sheet = DatasheetDefinition.from_payload(row["datasheet"])
    weapons = tuple(Wargear.from_payload(w) for w in row["wargear"])
    geometry = ModelGeometryCatalogRecord.from_payload(row["geometry"])
    (model,) = sheet.model_profiles
    if (
        sheet.datasheet_id != SHEET_ID
        or sheet.source_ids != (PAGE_ID,)
        or model.model_profile_id != geometry.model_profile_id
        or any(w.source_ids != (PAGE_ID,) for w in weapons)
    ):
        raise SourcePackageArtifactError("Great Unclean One physical profile changed.")
    by_id = {a.ability_id: a for a in sheet.abilities}
    for ability in ("greater-daemon-of-nurgle-aura", "daemon-lord-of-nurgle-aura", "nurgles-rot"):
        entry = by_id[f"{SHEET_ID}:{ability}"]
        if not entry.effect_description or entry.effect_description not in rules:
            raise SourcePackageArtifactError("Great Unclean One clause differs from the card.")
    summons = by_id[f"{SHEET_ID}:reverberating-summons"]
    if (
        "Doomsday bell\nREVERBERATING SUMMONS\nLETHAL HITS\n6\n2+\n7\n-1\n2\n" not in rules
        or summons.source_wargear_id != f"{SHEET_ID}:doomsday-bell"
        or not summons.effect_description
        or sha256(summons.effect_description.encode()).hexdigest() != _BELL
    ):
        raise SourcePackageArtifactError("Doomsday bell differs from the card or pack p. 66.")
    return sheet, weapons, geometry
