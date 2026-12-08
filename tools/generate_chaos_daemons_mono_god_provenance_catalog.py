"""Bind the three mono-god roster components to retained v995 source evidence."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.rules.catalog_package import (
    CanonicalCatalogPackage,
    CanonicalCatalogPackagePayload,
)
from warhammer40k_core.rules.data_package import DataPackageId
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_schema import WahapediaJsonArtifact

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("src/warhammer40k_core/rules/source_packages/warhammer_40000_11th")
ACTIVE = PACKAGE / "chaos_daemons_mono_god_roster_components.json"
EVIDENCE = Path("data/source_audits/daemons_mono_god_v995_roster")
HISTORICAL = EVIDENCE / "legacy-catalog.json.gz"
LINKS = EVIDENCE / "source-links.json"
AUDIT = PACKAGE / "daemons_final_four_2026_11.audit.json"
NATIVE = Path("data/source_audits/source_fixture_history_2026_11/native.json")
WAHAPEDIA = Path("data/source_snapshots/wahapedia/10th-edition/2026-06-14/json")
LEGACY_BRIDGE = "data-package:core-v2:wahapedia-10e-bridge:phase17k-generated:"
LEGACY_EXPORT = "data-package:wahapedia:source-mirror:10th-edition-2026-06-14:"
OWNERS = {
    "000001149": "daemon-prince-of-chaos",
    "000001151": "soul-grinder",
    "000002758": "daemon-prince-of-chaos-with-wings",
}
TABLES = (
    "Abilities",
    "Datasheets",
    "Datasheets_abilities",
    "Datasheets_keywords",
    "Datasheets_leader",
    "Datasheets_models",
    "Datasheets_models_cost",
    "Datasheets_options",
    "Datasheets_unit_composition",
    "Datasheets_wargear",
    "Factions",
)
RECORD_KEYS = (
    "damaged_effect_id",
    "ability_id",
    "profile_id",
    "wargear_id",
    "option_id",
    "model_geometry_id",
    "model_profile_id",
    "datasheet_id",
    "rule_id",
    "faction_id",
    "catalog_id",
)
SECTIONS = {
    "Datasheets": "DATASHEET",
    "Datasheets_abilities": "UNIT ABILITIES",
    "Datasheets_keywords": "KEYWORDS",
    "Datasheets_models": "MODELS",
    "Datasheets_models_cost": "COSTS",
    "Datasheets_mustering_options": "UNIT ABILITIES",
    "Datasheets_options": "WARGEAR OPTIONS",
    "Datasheets_unit_composition": "UNIT COMPOSITION",
}
BOUNDARIES = {
    *SECTIONS.values(),
    "UPDATES",
    "RANGED WEAPONS",
    "MELEE WEAPONS",
    "CORE ABILITIES",
    "FACTION ABILITIES",
    "DAMAGED: 1-5 WOUNDS REMAINING",
    "STATS",
}


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _legacy(value: str) -> bool:
    return value.startswith((LEGACY_BRIDGE, LEGACY_EXPORT))


def _all_legacy(value: object) -> set[str]:
    if isinstance(value, str):
        return {value} if _legacy(value) else set()
    if isinstance(value, dict):
        return _all_legacy(list(cast(dict[str, object], value).values()))
    if isinstance(value, list):
        return set().union(*(_all_legacy(item) for item in cast(list[object], value)))
    return set()


def _verified_bytes(root: Path, path: Path, expected: str) -> bytes:
    raw = (root / path).read_bytes()
    if _sha(raw) != expected:
        raise ValueError(f"Reviewed source receipt drifted: {path}")
    return raw


def _normalize(value: str) -> str:
    return " ".join(value.casefold().replace("\u2013", "-").replace("\u2014", "-").split())


def _section(text: str, heading: str) -> tuple[int, int]:
    start = text.index(f"\n{heading}\n") + 1
    following = text.index("\n", start) + 1
    matches = [text.find(f"\n{boundary}\n", following) for boundary in BOUNDARIES - {heading}]
    return start, min((item for item in matches if item >= 0), default=len(text))


def _named_span(
    text: str, start: int, end: int, name: str, *, exact: bool = False
) -> tuple[int, int]:
    expected = _normalize(name.removesuffix(" (Aura)"))
    matches = [
        (start + line.start(), start + line.end())
        for line in re.finditer(r"[^\n]+", text[start:end])
        if _normalize(line[0]) == expected
        or (not exact and _normalize(line[0]).startswith((expected + " ", expected + ":")))
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected a unique current source record for {name!r}.")
    return matches[0]


def _bridge_rows(root: Path, catalog: dict[str, Any]) -> dict[str, dict[str, str]]:
    artifacts = tuple(
        WahapediaJsonArtifact.from_payload(
            json.loads((root / WAHAPEDIA / f"{table}.json").read_bytes())
        )
        for table in TABLES
    )
    generated = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=artifacts,
        bridge_package_id=DataPackageId(
            namespace="core-v2", package_name="wahapedia-10e-bridge", version="phase17k-generated"
        ),
        datasheet_ids=("000001149", "000002758", "000001151"),
        report_missing_height=True,
    )
    table = next(
        artifact for artifact in generated if artifact.source_table == "Datasheets_wargear"
    )
    expected = next(
        row["artifact_hash"]
        for row in catalog["source_artifacts"]
        if row["artifact_name"] == "Datasheets_wargear.json"
    )
    if table.artifact_hash() != expected:
        raise ValueError("Reviewed generated wargear receipt drifted.")
    profiles = {
        profile["source_ids"][0]: (profile["profile_id"], profile["source_ids"][1])
        for wargear in catalog["army_catalog"]["wargear"]
        for profile in wargear["weapon_profiles"]
    }
    evidence = {}
    for row in table.rows:
        fields = row.runtime_fields_payload()
        source = f"{LEGACY_BRIDGE}Datasheets_wargear:{row.source_row_id}"
        if profiles.get(source) != (fields["weapon_profile_id"], fields["source_ids"]):
            raise ValueError(f"Wargear profile and original export row drifted: {source}")
        evidence[source] = {
            "bridge_artifact_sha256": expected,
            "bridge_row_sha256": _sha(_json_bytes(row.to_payload())),
            "origin_row_id": fields["source_ids"],
            "weapon_profile_id": fields["weapon_profile_id"],
        }
    return evidence


def _section_key(
    table: str, record: str, descriptor: dict[str, Any] | None, path: tuple[str | int, ...]
) -> tuple[str, str | None]:
    if "damaged_effects" in path:
        return "DAMAGED: 1-5 WOUNDS REMAINING", None
    if table == "Datasheets_wargear":
        assert descriptor is not None
        return str(descriptor["section"]), str(descriptor["name"])
    if table in {"Datasheets_mustering_options", "Datasheets_abilities"}:
        if "mustering_options" in path or table == "Datasheets_mustering_options":
            return "UNIT ABILITIES", "DAEMONIC ALLEGIANCE"
        assert descriptor is not None
        return str(descriptor["section"]), str(descriptor["name"])
    if table == "Datasheets_keywords":
        keyword = record.split(":")[1]
        if keyword == "Legiones Daemonica":
            return "FACTION ABILITIES", None
        return "KEYWORDS", None if keyword == "Shadow Legion" else keyword
    return SECTIONS[table], None


def _record_descriptors(catalog: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    records: dict[tuple[str, str, str], dict[str, Any]] = {}
    for sheet in catalog["datasheets"]:
        for ability in sheet["abilities"]:
            sid = ability["source_id"]
            if not _legacy(sid):
                continue
            parts = sid.split(":")
            name = ability["name"]
            section = "UNIT ABILITIES"
            if name in {"Deadly Demise", "Deep Strike"}:
                section = "CORE ABILITIES"
            if name == "The Shadow of Chaos":
                section = "FACTION ABILITIES"
            records[(parts[4], parts[5], parts[6])] = {
                "id": ability["ability_id"],
                "name": name,
                "section": section,
                "text": (ability.get("rule_ir_payload") or {}).get("normalized_text"),
            }
    for wargear in catalog["wargear"]:
        for profile in wargear["weapon_profiles"]:
            heading = {
                "Hellforged weapons - strike": "\u27a4 Hellforged weapons (strike)",
                "Hellforged weapons - sweep": "\u27a4 Hellforged weapons (sweep)",
            }.get(profile["name"], profile["name"])
            for sid in profile["source_ids"]:
                parts = sid.split(":")
                if _legacy(sid):
                    records[(parts[4], parts[5], ":".join(parts[6:8]))] = {
                        "id": profile["profile_id"],
                        "name": heading,
                        "section": "MELEE WEAPONS"
                        if profile["range_profile"]["kind"] == "melee"
                        else "RANGED WEAPONS",
                    }
    return records


def _bind_scuttling_walker_ir(payload: dict[str, Any], original: dict[str, Any]) -> None:
    prior = next(
        ability["rule_ir_payload"]
        for sheet in original["army_catalog"]["datasheets"]
        for ability in sheet["abilities"]
        if ability["ability_id"] == "000001151:scuttling-walker"
    )
    current = next(
        ability["rule_ir_payload"]
        for sheet in payload["army_catalog"]["datasheets"]
        for ability in sheet["abilities"]
        if ability["ability_id"] == "000001151:scuttling-walker"
    )
    current["ir_hash"] = _sha(_json_bytes({**current, "ir_hash": ""}))
    if (
        RuleIR.from_payload(cast(RuleIRPayload, prior)).semantic_hash()
        != RuleIR.from_payload(cast(RuleIRPayload, current)).semantic_hash()
    ):
        raise ValueError("Scuttling Walker gameplay semantics changed.")


def render(root: Path) -> tuple[bytes, bytes]:
    historical = gzip.decompress((root / HISTORICAL).read_bytes())
    if _sha(historical) != "f94bd78971fbdd9bd2d3d78e3a907b5e4e6d7451d7fdd4cb0a3da1faefe62d7a":
        raise ValueError("Retained mono-god roster receipt drifted.")
    original = json.loads(historical)
    package = CanonicalCatalogPackage.from_payload(cast(CanonicalCatalogPackagePayload, original))
    native = _verified_bytes(
        root, NATIVE, "3b751a9d7d0960bc28d92e860121b85fb8966fa37aeed91a625ddd8d3833be37"
    )
    audit = _verified_bytes(
        root, AUDIT, "3cd1615fe1ced5db286c9fd5dc25c9db1b5d8aec24394b44329cc01228257c12"
    )
    observations = {row["source_id"]: row for row in json.loads(audit)["observations"]}
    if tuple(sheet["datasheet_id"] for sheet in original["army_catalog"]["datasheets"]) != tuple(
        OWNERS
    ):
        raise ValueError("Mono-god provenance is limited to the three reviewed datasheets.")
    legacy_ids = _all_legacy(original)
    native_ids = legacy_ids & _all_legacy(json.loads(native))
    descriptors = _record_descriptors(original["army_catalog"])
    links: dict[str, Any] = {}
    occurrences = []

    def link(value: str, path: tuple[str | int, ...], record: str) -> str:
        prefix, _ns, _name, _version, table, owner, *row = value.split(":")
        if prefix != "data-package" or (
            owner not in OWNERS and table not in {"Abilities", "Factions"}
        ):
            raise ValueError(f"Unexpected historical source owner at {path}.")
        if record[:9] in OWNERS and record[:9] != owner:
            raise ValueError(f"Cross-owner historical source at {path}.")
        name: str | None
        if table in {"Abilities", "Factions"}:
            if value not in {
                f"{LEGACY_BRIDGE}Factions:CD",
                f"{LEGACY_EXPORT}Factions:CD",
                f"{LEGACY_EXPORT}Abilities:000008433:CD",
            }:
                raise ValueError(f"Unreviewed shared faction source at {path}.")
            evidence_owners = tuple(OWNERS)
            section, name = "FACTION ABILITIES", "The Shadow of Chaos"
            key = "chaos-daemons:shadow-of-chaos"
        else:
            evidence_owners = (owner,)
            segment = ":".join(row[:2]) if table == "Datasheets_wargear" else ":".join(row[:1])
            descriptor = descriptors.get((table, owner, segment))
            section, name = _section_key(table, f"{owner}:{segment}", descriptor, path)
            key = f"{owner}:{_normalize(section)}"
            if name is not None:
                anchor_id = str(descriptor["id"]) if descriptor else _normalize(name)
                key = anchor_id if anchor_id.startswith(owner + ":") else f"{owner}:{anchor_id}"
            if table == "Datasheets_keywords" and name is not None:
                key = f"{owner}:keyword:{_normalize(name)}"
        source_id = "roster:chaos-daemons:v995:" + re.sub(r"[^a-z0-9:-]+", "-", key.casefold())
        word = path[-1]
        identity = (
            f"{source_id}:rule"
            if word == "rule_id"
            else f"{source_id}:clause:001"
            if word == "clause_id"
            else source_id
        )
        evidence = []
        for source_owner in evidence_owners:
            document_id = f"faction-app:chaos-daemons:datasheet:{OWNERS[source_owner]}"
            row = observations[document_id]
            operative = row["operative_text"]
            start, end = _section(operative, section)
            if name is not None:
                start, end = _named_span(
                    operative, start, end, name, exact=table == "Datasheets_keywords"
                )
                if name == "Scuttling Walker":
                    description = re.search(r"\n\s*([^\n]+)", operative[end:])
                    if description is None or _normalize(description[1]) != _normalize(
                        descriptors[("Datasheets_abilities", owner, "4")]["text"]
                    ):
                        raise ValueError(
                            "Scuttling Walker clause text differs from the v995 capture."
                        )
                    end += description.end()
            if (
                table == "Datasheets_keywords"
                and section == "KEYWORDS"
                and name is None
                and "shadow legion" in _normalize(operative[start:end])
            ):
                raise ValueError("Ordinary Shadow Legion keyword correction drifted.")
            evidence.append(
                {
                    "document_id": document_id,
                    "observation_sha256": row["source_observation_sha256"],
                    "start": start,
                    "end": end,
                    "span_sha256": _sha(operative[start:end].encode()),
                }
            )
        source = {
            "owner": owner if len(evidence_owners) == 1 else "chaos-daemons",
            "section": section,
            "evidence": evidence,
            "source_id": source_id,
        }
        if links.setdefault(identity, source) != source:
            raise ValueError(f"Conflicting current source link: {identity}")
        occurrences.append(
            {
                "owner": source["owner"],
                "record": record,
                "field_path": list(path),
                "historical_id": value,
                "current_id": identity,
            }
        )
        return identity

    def rewrite(value: Any, path: tuple[str | int, ...], record: str) -> Any:
        if isinstance(value, str) and _legacy(value):
            return link(value, path, record)
        if isinstance(value, dict):
            record = next(
                (
                    str(value[key])
                    for key in RECORD_KEYS
                    if key in value and not _legacy(str(value[key]))
                ),
                record,
            )
            return {key: rewrite(child, (*path, key), record) for key, child in value.items()}
        if isinstance(value, list):
            result = [rewrite(child, (*path, i), record) for i, child in enumerate(value)]
            return list(dict.fromkeys(result)) if path[-1] == "source_ids" else result
        return value

    active = rewrite(original, (), "mono-god-roster")
    if len(occurrences) != 223 or len({tuple(row["field_path"]) for row in occurrences}) != 223:
        raise ValueError("Reviewed per-field source inventory drifted.")
    if {row["historical_id"] for row in occurrences} != legacy_ids or _all_legacy(active):
        raise ValueError("Active and historical roster provenance inventories disagree.")
    bridge_rows = _bridge_rows(root, original)
    if len(native_ids) != 109 or legacy_ids - native_ids != bridge_rows.keys():
        raise ValueError("Reviewed historical roster inventory drifted.")
    _bind_scuttling_walker_ir(active, original)
    payload = cast(CanonicalCatalogPackagePayload, active)
    active_bytes = replace(
        package,
        army_catalog=ArmyCatalog.from_payload(payload["army_catalog"]),
        model_geometries=tuple(
            ModelGeometryCatalogRecord.from_payload(row) for row in payload["model_geometries"]
        ),
    ).to_json_bytes()
    receipt = {
        "schema": "mono-god-roster-source-links-v1",
        "historical_sha256": _sha(historical),
        "active_sha256": _sha(active_bytes),
        "historical_native_fixture": {
            "receipt_sha256": _sha(native),
            "source_ids": sorted(native_ids),
        },
        "historical_generated_wargear": bridge_rows,
        "inventory": {"legacy_ids": len(legacy_ids), "occurrences": len(occurrences)},
        "repository_source_ids": links,
        "historical_occurrences": occurrences,
    }
    return active_bytes, (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()


def validate_repository(root: Path) -> None:
    for path, expected in zip((ACTIVE, LINKS), render(root), strict=True):
        if (root / path).read_bytes() != expected:
            raise ValueError(f"Reviewed mono-god roster binding drifted: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        validate_repository(ROOT)
        return
    for path, content in zip((ACTIVE, LINKS), render(ROOT), strict=True):
        (ROOT / path).write_bytes(content)


if __name__ == "__main__":
    main()
