"""Exact selected Daemons successor projections for retained historical controls."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.source_catalog import SourceArtifactHash


@cache
def daemons_audit(name: str) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(Path("data/source_audits/daemons_native_2026_11", name + ".json").read_bytes()),
    )


def _hash(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def before_daemons_native(package: CanonicalCatalogPackage) -> CanonicalCatalogPackage:
    from tests.daemons_next_three_preservation import before_daemons_next_three

    package = before_daemons_next_three(package)
    audit = daemons_audit("catalog-delta")
    if package.army_catalog.catalog_id != "chaos-daemons-bridge-catalog":
        assert package.package_hash() in audit["unchanged_counterparts"].values()
        return package
    if package.package_hash() == audit["prior_package_hash"]:
        return package
    assert package.package_hash() == audit["current_package_hash"]
    previous: dict[str, DatasheetDefinition] = {}
    for record in audit["rows"]:
        row = package.army_catalog.datasheet_by_id(record["datasheet_id"])
        assert _hash(row.to_payload()) == record["current_sha256"]
        assert "SHADOW LEGION" not in row.keywords.keywords
        effects = row.damaged_effects
        if row.datasheet_id == "000001148":
            assert len(effects) == 1
            assert effects[0].wounds_max == 7
            effects = (replace(effects[0], wounds_max=6),)
        prior = replace(
            row,
            keywords=replace(
                row.keywords, keywords=tuple(sorted((*row.keywords.keywords, "SHADOW LEGION")))
            ),
            damaged_effects=effects,
            source_ids=tuple(record["prior"]["source_ids"]),
        )
        assert prior.to_payload() == record["prior"]
        previous[row.datasheet_id] = prior
    projected = replace(
        package,
        army_catalog=replace(
            package.army_catalog,
            datasheets=tuple(
                previous.get(row.datasheet_id, row) for row in package.army_catalog.datasheets
            ),
            source_ids=tuple(audit["prior_source_ids"]),
        ),
        source_artifacts=tuple(
            SourceArtifactHash(**row) for row in audit["prior_source_artifacts"]
        ),
    )
    assert projected.package_hash() == audit["prior_package_hash"]
    return projected


def before_daemons_registry(value: dict[str, Any]) -> dict[str, Any]:
    from tests.daemons_next_three_preservation import before_next_three_registry

    value = before_next_three_registry(value)
    audit = daemons_audit("registry-delta")
    if _hash(value) == audit["prior_sha256"]:
        return value
    assert _hash(value) == audit["current_sha256"]
    prior = deepcopy(value)
    assert prior["scopes"][1]["audit_rows"][-2:] == audit["audit_rows"]
    del prior["scopes"][1]["audit_rows"][-2:]
    assert prior["scopes"][1]["source_packages"].pop() == audit["source_package"]
    assert _hash(prior) == audit["prior_sha256"]
    return prior


def before_pr2_comparison_provenance(raw: bytes) -> bytes:
    """Authenticate only the additive PR2 comparison registration before older proofs."""
    # Source-data projection only: preserve every original PR2 and older proof.
    addition = b"    scopes.FAVOURED_AVALANCHE_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "ac08d79980f07e99dce26c8734e27926bc5fa55371997bde692527fa31c06038"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "7dcd88f68fc4dd67f0f5ab622d04c7e707e251b46504880fe93f267c366be9ba"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.SKULLS_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "7dcd88f68fc4dd67f0f5ab622d04c7e707e251b46504880fe93f267c366be9ba"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "3fae471fb31698fa9c103720e9aff45a37ca0e5f1290d9709c1fe5aa00eb5d7d"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.BATTLE_LUST_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "3fae471fb31698fa9c103720e9aff45a37ca0e5f1290d9709c1fe5aa00eb5d7d"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "166885807ade96e6d7aa5f081f34be40d58f0fb41ea59be7ade378f4d34d26c3"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.APOPLECTIC_FRENZY_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "166885807ade96e6d7aa5f081f34be40d58f0fb41ea59be7ade378f4d34d26c3"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "d3080e69afc6777a73027eececab9937ee790fced6dde75d8567cc8ab6a5f5bb"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.HACK_AND_SLASH_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "d3080e69afc6777a73027eececab9937ee790fced6dde75d8567cc8ab6a5f5bb"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "720251cc7b47809824d792e8e9f6cf7ec7c6ba0102281357aa4253d500468887"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.FAVOURED_OF_KHORNE_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "720251cc7b47809824d792e8e9f6cf7ec7c6ba0102281357aa4253d500468887"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "d703a214d915478c44c9075e092c662dbec5fd5c904a211c20c1139bd16d9083"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.HELM_OF_BRAZEN_IRE_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "d703a214d915478c44c9075e092c662dbec5fd5c904a211c20c1139bd16d9083"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "87bb8cd316b713cda9772be2bf15d090b515a9d3e1d0d71c3ce7fd033cad3a5d"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.BLOOD_OFFERING_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "87bb8cd316b713cda9772be2bf15d090b515a9d3e1d0d71c3ce7fd033cad3a5d"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "7570cbdb3756d3b29ae025977e6be3cb0f60aa352318e35752ce52083e02f5b1"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.BERZERKER_GLAIVE_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "7570cbdb3756d3b29ae025977e6be3cb0f60aa352318e35752ce52083e02f5b1"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "3e00878cac385c59a95ec93d9489182cef960052d6026a88c745219bfc6d0fdf"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.WORLD_EATERS_FIGHT_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "3e00878cac385c59a95ec93d9489182cef960052d6026a88c745219bfc6d0fdf"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "a99a934e25b85ad1bf7f2882d8465431509190b16974ad8da83a9c6f982306a9"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.BERZERKERS_WRATH_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "a99a934e25b85ad1bf7f2882d8465431509190b16974ad8da83a9c6f982306a9"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "6d8deb55c6075b2be6a6bdcd7e1456d49941bec4ea9f73d18615cd355f422975"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.GOADED_TO_FURY_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "6d8deb55c6075b2be6a6bdcd7e1456d49941bec4ea9f73d18615cd355f422975"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "576e91c6eaf33a4effe99d2c7378337b85a070c8aeb28d77368d2a84e939a8e9"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.RELENTLESS_RAGE_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "576e91c6eaf33a4effe99d2c7378337b85a070c8aeb28d77368d2a84e939a8e9"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "18c6ba747f0c6d843184991be91a70342f4e283708ecbf6f56921bd011f019be"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.VESSELS_ENHANCEMENTS_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "18c6ba747f0c6d843184991be91a70342f4e283708ecbf6f56921bd011f019be"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "8e42d29fbeca1a5851297aad3012e98162fc729e8c4604eeea96b598c968dc8e"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.SCORN_THE_WITCH_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "8e42d29fbeca1a5851297aad3012e98162fc729e8c4604eeea96b598c968dc8e"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "71aa178dcf60123b19c0a078cb63ff77785963652baa34c4e5fb40f8dbc30263"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.EXALTED_FLAMER_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "71aa178dcf60123b19c0a078cb63ff77785963652baa34c4e5fb40f8dbc30263"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
    addition = b"    scopes.BERZERKERS_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "d5349c1057297d6e4c0f24f4ef0b837bd233c73bb0b2175a8c7e9df48ac0003f"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "6ea91c49ba66ea98b1e8dad288e06bab64eff68b86604eb4570fd905f714e545"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.FORGEFIEND_LOS_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "6ea91c49ba66ea98b1e8dad288e06bab64eff68b86604eb4570fd905f714e545"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "ca25825dd2513e19638db1811a550350a355f045ab5509af1586225ce72836c8"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.TERRAIN_COVER_BASE,\n"
    if addition in raw:
        if raw.count(addition) != 1 or sha256(raw).hexdigest() != (
            "ca25825dd2513e19638db1811a550350a355f045ab5509af1586225ce72836c8"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if sha256(raw).hexdigest() != (
            "32d50981912240150793b0a24626a550671aac23932f5d573c4dc997aed2d75a"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = b"    scopes.GAMEPLAY_MOVEMENT_BUDGET_BASE,\n"
    if addition in raw:
        if (
            sha256(raw).hexdigest()
            != "32d50981912240150793b0a24626a550671aac23932f5d573c4dc997aed2d75a"
            or raw.count(addition) != 1
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if (
            sha256(raw).hexdigest()
            != "a2aa483416d8989c08858c7303daba3dece1b4d1e9db84b02199b12340c45714"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    # The post692 registration is an exact additive source-data projection.
    if b"scopes.NUMERICAL_IDENTITY_MAIN692_BASE" in raw:
        addition = b"    scopes.NUMERICAL_IDENTITY_MAIN692_BASE,\n"
        if (
            sha256(raw).hexdigest()
            != "a2aa483416d8989c08858c7303daba3dece1b4d1e9db84b02199b12340c45714"
            or raw.count(addition) != 1
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, b"", 1)
        if (
            sha256(raw).hexdigest()
            != "03070ad06f7cdb63be600372b2d629d5059864cff391352ee430c28bc0a0297d"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    if b"scopes.NUMERICAL_IDENTITY_BASE" in raw:
        addition = (
            b"\n"
            b"    scopes.ACTS_BASE,\n"
            b"    scopes.DEFILER_BASE,\n"
            b"    scopes.PR2_BASE,\n"
            b"    scopes.NUMERICAL_IDENTITY_BASE,\n"
        )
        predecessor = b"scopes.ACTS_BASE, scopes.DEFILER_BASE, scopes.PR2_BASE"
        if (
            sha256(raw).hexdigest()
            != "03070ad06f7cdb63be600372b2d629d5059864cff391352ee430c28bc0a0297d"
            or raw.count(addition) != 1
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
        raw = raw.replace(addition, predecessor, 1)
        if (
            sha256(raw).hexdigest()
            != "84ee00289dbffa00eafcd889a9e047c541077e46970a1f6a933d6f3da3a77668"
        ):
            raise ValueError("Exact registered edition provenance inputs changed.")
    addition = (
        b"COMPARISON_ONLY_SCOPE_BASES = (scopes.ACTS_BASE, scopes.DEFILER_BASE, scopes.PR2_BASE)"
    )
    predecessor = b"COMPARISON_ONLY_SCOPE_BASES = (scopes.ACTS_BASE, scopes.DEFILER_BASE)"
    if b"scopes.PR2_BASE" not in raw:
        return raw
    error = "Exact registered edition provenance inputs changed."
    if (
        sha256(raw).hexdigest()
        != "84ee00289dbffa00eafcd889a9e047c541077e46970a1f6a933d6f3da3a77668"
        or raw.count(addition) != 1
    ):
        raise ValueError(error)
    prior = raw.replace(addition, predecessor, 1)
    if (
        sha256(prior).hexdigest()
        != "95244250ad88ac287f6bcef1c89eea29fe4f70318d9383e9a92b7c103240670d"
    ):
        raise ValueError(error)
    return prior


def before_daemons_provenance(raw: bytes) -> bytes:
    raw = before_pr2_comparison_provenance(raw)
    if b"DAEMONS_NATIVE_OVERLAY" not in raw:
        return raw
    audit = daemons_audit("provenance-delta")
    if sha256(raw).hexdigest() != audit["current_sha256"]:
        raise ValueError("Exact registered edition provenance inputs changed.")
    block, entry = audit["block"].encode(), audit["entry"].encode()
    if raw.count(block) != 1 or raw.count(entry) != 1:
        raise ValueError("Exact registered edition provenance inputs changed.")
    prior = raw.replace(block, b"", 1).replace(entry, b"", 1)
    if sha256(prior).hexdigest() != audit["prior_sha256"]:
        raise ValueError("Exact registered edition provenance inputs changed.")
    return prior
