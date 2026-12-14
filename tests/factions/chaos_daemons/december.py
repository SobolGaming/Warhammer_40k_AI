"""Focused December components on the two analytical fixture dispositions."""

from dataclasses import replace

from tests.support.section02_fixtures import Section02Definitions
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11,
    mfm_2026_12,
)


def december_definitions() -> Section02Definitions:
    catalog, geometry = mfm_2026_12.roster_catalog("monster-mash")
    return Section02Definitions(
        replace(
            chaos_daemons_monster_mash_2026_11.catalog_package(),
            army_catalog=replace(
                catalog,
                detachments=tuple(
                    replace(d, force_disposition_ids=("take-and-hold", "purge-the-foe"))
                    if d.detachment_id == "daemonic-incursion"
                    else d
                    for d in catalog.detachments
                ),
            ),
            model_geometries=geometry,
        ),
        0.0,
    )
