from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import cast

import pytest
from tools.build_faction_source_governance import (
    AUDIT_PATH,
    REPORT_PATH,
    review_markdown,
    validate_official_artifacts,
    validate_registry,
)

from warhammer40k_core.rules.faction_source_governance import (
    FACTION_AUDIT_PATH,
    FactionSourceError,
    faction_source_audit,
    load_faction_source_audit_bytes,
    observation_fingerprint,
    validate_faction_source_audit_bytes,
)
from warhammer40k_core.rules.faction_source_package import (
    faction_source_package,
    faction_source_package_from_audit,
)
from warhammer40k_core.rules.source_authority_registry import (
    SourceAuthorityRegistryError,
    source_authority_registry,
)
from warhammer40k_core.rules.source_evidence import RuleEvidenceError


def test_f00_retained_generated_and_registered_evidence_agrees() -> None:
    audit = faction_source_audit()
    assert FACTION_AUDIT_PATH.read_bytes() == AUDIT_PATH.read_bytes()
    assert REPORT_PATH.read_text() == review_markdown(audit)
    validate_registry(audit)
    validate_official_artifacts(audit)
    package = faction_source_package()
    assert len(package.evidence_required_source_ids) == 3
    scope = source_authority_registry().scope("warhammer_40000_11th_factions")
    owned_packages = tuple(
        registered
        for registered in scope.source_packages
        if registered.package_name == package.source_catalog.package_id.package_name
        and registered.namespace == package.source_catalog.package_id.namespace
    )
    assert len(owned_packages) == 1
    assert owned_packages[0].catalog_sha256 == package.source_catalog.catalog_sha256()
    assert package.source_catalog.package_id.version == audit.package_version()


def test_f00_source_governance_has_no_live_fetch_or_engine_dependency() -> None:
    paths = (
        Path("src/warhammer40k_core/rules/faction_source_governance.py"),
        Path("src/warhammer40k_core/rules/faction_source_package.py"),
        Path("tools/build_faction_source_governance.py"),
    )
    forbidden = (
        "requests",
        "httpx",
        "http.client",
        "urllib.request",
        "socket",
        "subprocess",
        "warhammer40k_core.engine",
        "warhammer40k_core.adapters",
    )
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                imports = tuple(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imports = (node.module,)
            else:
                continue
            assert not any(
                name == prefix or name.startswith(prefix + ".")
                for name in imports
                for prefix in forbidden
            ), path


def test_f00_policy_preserves_holds_and_distinguishes_source_from_execution() -> None:
    policy = Path("docs/FACTION_RULES_SOURCE_POLICY.md").read_text()
    for required in (
        "Forge World",
        "Crusade",
        "Boarding Action",
        "Kill Team",
        "Legends",
        "Warbuggies",
        "ModelGeometryCatalogRecord",
        "946",
        "39k PRO",
        "F01",
        "official_primary",
        "non-affiliated",
        "structural completeness",
        "Human review",
        "provider-page completeness",
        "globally unique source IDs",
    ):
        assert required in policy
    for record in faction_source_package().source_evidence_catalog.records:
        assert record.semantic_execution_status == "not_certified"
        assert not record.runtime_consumer_ids


def test_aeldari_current_source_evidence_overlay_and_index_dependencies_agree() -> None:
    import hashlib
    import json

    from tools.ability_support_sources import ability_support_index_inputs
    from tools.aeldari_datasheet_semantic_coverage import SOURCE_JSON_DIR
    from tools.generate_aeldari_current_source import generated_overlay_pack

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        aeldari_current_2026_11 as current,
    )

    root = Path(__file__).resolve().parents[2]
    source_dir = SOURCE_JSON_DIR
    data = root / "data/source_audits/aeldari_current_2026_11"
    audit = current.source_audit()
    assert (data / "source.audit.json").read_bytes() == Path(current.__file__).with_name(
        current.AUDIT_ARTIFACT_NAME
    ).read_bytes()
    validate_official_artifacts(audit)
    package = current.source_package()
    scope = source_authority_registry().scope("warhammer_40000_11th_factions")
    registered = next(
        row for row in scope.source_packages if row.package_name == current.SOURCE_PACKAGE_NAME
    )
    assert registered.catalog_sha256 == package.source_catalog.catalog_sha256()
    assert generated_overlay_pack().to_payload() == current.overlay_pack().to_payload()
    inputs = set(ability_support_index_inputs(source_dir))
    assert Path(current.__file__).with_name(current.ARTIFACT_NAME) in inputs
    assert Path(current.__file__).with_name(current.AUDIT_ARTIFACT_NAME) in inputs
    assert root / "src/warhammer40k_core/rules/source_authority_registry.json" in inputs
    captures = json.loads((data / "browser-captures.json").read_bytes())
    assert hashlib.sha256(captures["version_feed"]["text"].encode()).hexdigest() == (
        "cd829c4c4b04d96ce0afe32582c6a80917bfea368c8b271e24eff0fc8b03e205"
    )
    for label, row in zip(("army_rules", "voidscarred"), audit.observations, strict=True):
        assert captures[label]["captured_text"] == row.captured_text
    assert all(
        record.semantic_execution_status == "not_certified"
        for record in package.source_evidence_catalog.records
    )


def _observations(payload: dict[str, object]) -> list[dict[str, object]]:
    rows = payload["observations"]
    assert isinstance(rows, list)
    return cast(list[dict[str, object]], rows)


def _versioned_faction_candidate() -> dict[str, object]:
    # Reuse a complete synthetic test preimage. No December source claim is made by this fixture.
    payload: dict[str, object] = json.loads(FACTION_AUDIT_PATH.read_bytes())
    payload["app_version"] = "1008"
    version = payload["version_evidence"]
    assert isinstance(version, dict)
    version["source_url"] = "https://www.40k.app/1008/factions/updates"
    version["statement"] = "Version 1008\nReleased 2026-12-10."
    version["transcription_sha256"] = hashlib.sha256(version["statement"].encode()).hexdigest()
    rows = _observations(payload)
    for row in rows:
        row["app_version"] = "1008"
        url = row["source_url"]
        assert isinstance(url, str)
        row["source_url"] = url.replace("/factions/", "/1008/factions/", 1)
        row["source_observation_sha256"] = observation_fingerprint(row)
    return payload


def test_f00_versioned_candidate_retains_existing_authority_gate() -> None:
    payload = _versioned_faction_candidate()
    raw = json.dumps(payload).encode()
    audit = validate_faction_source_audit_bytes(raw)
    assert audit.app_version == "1008"
    assert all("/1008/factions/" in row.source_url for row in audit.observations)
    with pytest.raises(FactionSourceError, match="reviewed pin"):
        load_faction_source_audit_bytes(raw)

    rows = _observations(payload)
    text = rows[0]["captured_text"]
    assert isinstance(text, str)
    rows[0]["captured_text"] = text + "modified page"
    rows[0]["source_observation_sha256"] = observation_fingerprint(rows[0])
    with pytest.raises(FactionSourceError, match="retained text hash"):
        validate_faction_source_audit_bytes(json.dumps(payload).encode())


@pytest.mark.parametrize(
    "source_url",
    [
        "https://www.40k.app.example/1008/factions/adepta-sororitas/army-rules",
        "https://www.40k.app@attacker.example/1008/factions/adepta-sororitas/army-rules",
        "http://www.40k.app/1008/factions/adepta-sororitas/army-rules",
        "https://www.40k.app/1008/factions/orks/army-rules",
        "https://www.40k.app/1008/factions/adepta-sororitas/army-rules/updates",
        "https://www.40k.app/1008/factions/adepta-sororitas/army-rules?",
        "https://www.40k.app/1008/factions/adepta-sororitas/army-rules#star-engines",
        "https://www.40k.app/995/factions/adepta-sororitas/army-rules",
        "https://www.40k.app/01008/factions/adepta-sororitas/army-rules",
        "https://www.40k.app/factions/adepta-sororitas/army-rules",
    ],
)
def test_f00_versioned_candidate_rejects_rehashed_wrong_url(source_url: str) -> None:
    payload = _versioned_faction_candidate()
    rows = _observations(payload)
    rows[0]["source_url"] = source_url
    rows[0]["source_observation_sha256"] = observation_fingerprint(rows[0])
    with pytest.raises(FactionSourceError, match=r"canonical HTTPS|page identity|page kind"):
        validate_faction_source_audit_bytes(json.dumps(payload).encode())


def test_f00_versioned_candidate_rejects_wrong_release_feed() -> None:
    payload = _versioned_faction_candidate()
    version = payload["version_evidence"]
    assert isinstance(version, dict)
    version["source_url"] = "https://www.40k.app/995/factions/updates"
    with pytest.raises(FactionSourceError, match="retained update feed"):
        validate_faction_source_audit_bytes(json.dumps(payload).encode())


def test_f00_unregistered_versioned_candidate_reaches_registry_gate() -> None:
    audit = validate_faction_source_audit_bytes(json.dumps(_versioned_faction_candidate()).encode())
    with pytest.raises(RuleEvidenceError) as raised:
        faction_source_package_from_audit(audit, package_name="unregistered-v1008-test-source")
    assert isinstance(raised.value.__cause__, SourceAuthorityRegistryError)
