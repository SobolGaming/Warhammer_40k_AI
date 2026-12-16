"""December Berzerkers catalog in staged Take and Hold battle scenes."""

from dataclasses import replace
from hashlib import sha256

from tests.support.section02_fixtures import Section02Definitions
from tools.generate_december_berzerkers_prince import ROSTER

from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.source_catalog import SourceArtifactHash


def december_berzerkers_definitions() -> Section02Definitions:
    named = current_tournament_muster("berzerkers", army_id="own", player_id="owner")
    catalog = replace(
        named.catalog,
        detachments=tuple(
            replace(d, force_disposition_ids=(*d.force_disposition_ids, "take-and-hold"))
            if d.detachment_id == "berzerker-warband"
            else d
            for d in named.catalog.detachments
        ),
    )
    return Section02Definitions(
        CanonicalCatalogPackage(
            package_id=DataPackageId("fixture", "december-defiler", "v1008"),
            catalog_version=CatalogVersion("v1008", "2026-12-09"),
            source_edition="warhammer-40000-11th",
            source_artifacts=(
                SourceArtifactHash(ROSTER.name, sha256(ROSTER.read_bytes()).hexdigest()),
            ),
            army_catalog=catalog,
            model_geometries=named.model_geometries,
        ),
        0.0,
    )
