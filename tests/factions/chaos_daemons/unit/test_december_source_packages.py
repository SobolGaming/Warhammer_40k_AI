"""December source package boundaries and ordinary roster isolation."""

from dataclasses import replace

import pytest

from warhammer40k_core.rules.faction_source_governance import (
    FactionSourceError,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.source_authority_registry import (
    SourceAuthorityRegistryError,
    source_authority_registry,
)
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as mfm

_VECTORS = (
    (
        "december-v1008-daemons-and-thralls-2026-12-16",
        "daemons-rules-audit.json",
        "2d62aace84b7ef993472646535b488e31603a65f53f013245c1129cf79666253",
        12,
    ),
    (
        "december-v1008-daemons-gnarlmaw-2026-12-15",
        "daemons-gnarlmaw-audit.json",
        "269a9d7fd30e97ce55a3a46b52c3dbd63950fb51beac66975289a1be99abb7aa",
        1,
    ),
    (
        "december-v1008-daemons-beasts-of-nurgle-2026-12-16",
        "daemons-beasts-of-nurgle-audit.json",
        "6694a2b9a10d766765ff317b2d80e7248721daed9b828da312083f6a0bbec6cd",
        1,
    ),
    (
        "december-v1008-daemons-pink-horrors-2026-12-16",
        "daemons-pink-horrors-audit.json",
        "22cbd8938b182a7b0e2884046678763bc21fe72522f47fd395d7b032208b64f4",
        1,
    ),
)


@pytest.mark.parametrize("index", range(len(_VECTORS)), ids=["legacy", "tree", "beasts", "pink"])
def test_december_audits_bind_one_registered_catalog(index: int) -> None:
    audit_id, name, expected_hash, count = _VECTORS[index]
    other_id, _, other_hash, _ = _VECTORS[(index + 1) % len(_VECTORS)]
    raw = package_artifact_bytes(mfm.__name__.rpartition(".")[0], "december_2026/" + name)
    audit = sources.load_audit_bytes(audit_id, raw)
    assert len(audit.observations) == count
    catalog = sources.source_package(audit_id).source_catalog
    assert catalog.catalog_sha256() == expected_hash

    with pytest.raises(FactionSourceError, match="Unregistered December"):
        sources.load_audit_bytes(other_id, raw)
    with pytest.raises(FactionSourceError, match="Unregistered December"):
        sources.load_audit_bytes(audit_id, raw + b" ")
    with pytest.raises(SourceAuthorityRegistryError, match="catalog hash"):
        source_authority_registry().authorize_source_package(
            scope_id="warhammer_40000_11th_factions",
            namespace=catalog.package_id.namespace,
            package_name=catalog.package_id.package_name,
            version=audit.package_version(),
            rule_source_ids=tuple(sorted(audit.selected_source_ids)),
            catalog_sha256=other_hash,
        )
    if audit_id != sources.GNARLMAW_ID:
        old = b"core-v2-faction-source-audit-v2"
        changed = raw.replace(b"core-v2-faction-source-audit-v3", old, 1)
        assert changed != raw
        with pytest.raises(FactionSourceError):
            validate_faction_source_audit_bytes(changed)


def test_december_owner_catalogs_keep_their_identity_and_isolate_berzerkers() -> None:
    first, geometry = mfm.roster_catalog("monster-mash")
    second, other_geometry = mfm.roster_catalog("cavalcade-shadow-bloodthirster")
    assert first.catalog_id != second.catalog_id
    assert replace(first, catalog_id=second.catalog_id) == second
    assert geometry == other_geometry
    for name in ("monster-mash", "cavalcade-shadow-bloodthirster"):
        base, original_geometry = mfm.retained_roster_catalog(name)
        expanded, records = mfm.roster_catalog(name)
        assert expanded.catalog_id == base.catalog_id
        assert all(sheet in expanded.datasheets for sheet in base.datasheets)
        assert all(record in records for record in original_geometry)
    assert mfm.roster_catalog("berzerkers") == mfm.retained_roster_catalog("berzerkers")
