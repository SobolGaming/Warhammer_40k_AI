"""December Daemonic Incursion component for the foot Prince (pack v1.3 pp. 1, 116-117)."""

from dataclasses import replace
from functools import cache
from hashlib import sha256

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import CatalogAbilitySupport
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.source_packages.artifact_loader import (
    SourcePackageArtifactError,
    package_artifact_bytes,
)

from . import chaos_daemons_mono_god_rosters_2026_09, mfm_2026_12

PRINCE_ID = "000001149"
DARKNESS_ID = f"{PRINCE_ID}:prince-of-darkness-aura"
PAGE_ID = "faction-app:chaos-daemons:datasheet:daemon-prince-of-chaos"
SOURCE_ID = f"{PAGE_ID}:prince-of-darkness:v1008"
_OBSERVATION = "8d23b8b1d61f4a5d0128e75b516331685f915bc636bc0a4facaaaa3b989eebca"
_COMPONENT = "70fb3c614f478dc37718c6057f79b7daa44d4f2ae184b03399070aa29cfea658"


@cache
def prince_catalog() -> tuple[ArmyCatalog, tuple[ModelGeometryCatalogRecord, ...]]:
    """Preserve both owner lists and the historical always-on aura in their own packages."""
    catalog, geometry = mfm_2026_12.roster_catalog("monster-mash")
    (page,) = (o for o in mfm_2026_12.source_audit().observations if o.source_id == PAGE_ID)
    raw = package_artifact_bytes(
        __name__.rpartition(".")[0], "chaos_daemons_mono_god_roster_components.json"
    )
    if page.source_observation_sha256 != _OBSERVATION or sha256(raw).hexdigest() != _COMPONENT:
        raise SourcePackageArtifactError("Daemon Prince source or retained component drifted.")
    retained = chaos_daemons_mono_god_rosters_2026_09.catalog_package()
    prince = retained.army_catalog.datasheet_by_id(PRINCE_ID)
    (previous,) = (a for a in prince.abilities if a.ability_id == DARKNESS_ID)
    text = page.operative_text.split("\nPrince of Darkness\n\n", 1)[1].split(
        "\nUnholy Vigour\n", 1
    )[0]
    darkness = replace(
        previous,
        source_id=SOURCE_ID,
        effect_description=text,
        support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
        rule_ir_payload=None,
        rule_ir_diagnostics=(),
    )
    updated = replace(
        prince,
        abilities=tuple(darkness if a == previous else a for a in prince.abilities),
    )
    (profile,) = prince.model_profiles
    (footprint,) = (
        g for g in retained.model_geometries if g.model_profile_id == profile.model_profile_id
    )
    weapons = tuple(
        w
        for w in retained.army_catalog.wargear
        if w.wargear_id in (f"{PRINCE_ID}:hellforged-weapons", f"{PRINCE_ID}:infernal-cannon")
    )
    return replace(
        catalog,
        catalog_id="core-v2:chaos-daemons:prince:v1008",
        datasheets=(*catalog.datasheets, updated),
        wargear=(*catalog.wargear, *weapons),
        source_ids=tuple(sorted({*catalog.source_ids, PAGE_ID})),
        detachments=tuple(
            replace(det, unit_datasheet_ids=(*det.unit_datasheet_ids, PRINCE_ID))
            if det.detachment_id == "daemonic-incursion"
            else det
            for det in catalog.detachments
        ),
    ), (*geometry, footprint)
