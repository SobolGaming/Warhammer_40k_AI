"""Exact reviewed historical provenance contexts for registered source scopes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tools import performance_tool_inputs as inputs
from tools import performance_tool_inputs_content as content
from tools import performance_tool_inputs_v4 as scopes

EC_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "emperors_children_profiles_2026_10.overlay-pack.json"
)
EC_OVERLAY_SHA256 = "856706535c9d16c51832d700377105082191a340b0880498b4146cc683fbd451"


@dataclass(frozen=True)
class ProvenanceRecord:
    """One reviewed overlay and its exact registered comparison contexts."""

    scope_base: str
    overlay_path: str
    overlay_sha256: str
    schema: str
    target_edition: str
    historical_identity: tuple[tuple[str, str], ...]


PROVENANCE_RECORDS = (
    ProvenanceRecord(
        scopes.EC_BASE,
        EC_OVERLAY,
        EC_OVERLAY_SHA256,
        "phase17-source-overlay-v1",
        "warhammer-40000-11th",
        (
            ("namespace", "wahapedia"),
            ("package_name", "source-mirror"),
            ("version", "10th-edition-2026-06-14"),
        ),
    ),
)


# No overlay is added by the Acts timing repair. Only its exact comparison
# documents contain the independently authenticated historical input paths.
COMPARISON_ONLY_SCOPE_BASES = (
    scopes.ACTS_BASE,
    scopes.DEFILER_BASE,
    scopes.PR2_BASE,
    scopes.NUMERICAL_IDENTITY_BASE,
    scopes.NUMERICAL_IDENTITY_MAIN692_BASE,
    scopes.GAMEPLAY_MOVEMENT_BUDGET_BASE,
    scopes.TERRAIN_COVER_BASE,
    scopes.FORGEFIEND_LOS_BASE,
    scopes.BERZERKERS_BASE,
    scopes.EXALTED_FLAMER_BASE,
    scopes.SCORN_THE_WITCH_BASE,
    scopes.VESSELS_ENHANCEMENTS_BASE,
    scopes.RELENTLESS_RAGE_BASE,
    scopes.GOADED_TO_FURY_BASE,
    scopes.BERZERKERS_WRATH_BASE,
    scopes.WORLD_EATERS_FIGHT_BASE,
    scopes.BERZERKER_GLAIVE_BASE,
    scopes.FAVOURED_AVALANCHE_BASE,
    scopes.SKULLS_BASE,
    scopes.BATTLE_LUST_BASE,
    scopes.APOPLECTIC_FRENZY_BASE,
    scopes.HACK_AND_SLASH_BASE,
    scopes.FAVOURED_OF_KHORNE_BASE,
    scopes.HELM_OF_BRAZEN_IRE_BASE,
    scopes.BLOOD_OFFERING_BASE,
)

# Current source-only admission: historical base metadata remains exact and immutable.
CURRENT_EC_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "emperors_children_current_2026_11.overlay-pack.json"
)
CURRENT_EC_OVERLAY_SHA256 = "eb081b3b482fb52d8ebdca367937675134199359f799607aeb98d93984b80d59"

SORCERER_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "emperors_children_sorcerer_2026_11.overlay-pack.json"
)
SORCERER_OVERLAY_SHA256 = "735e021d0df16ee20f54f742a562152bed109c77ea600e35c90420abc8c7ab7a"

AELDARI_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "aeldari_current_2026_11.overlay-pack.json"
)
AELDARI_OVERLAY_SHA256 = "e51d507c9852821b12e6a250d413dbf3c1c13fed27325a8506acaf3cd26605d5"


DAEMONS_NATIVE_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "daemons_native_2026_11.overlay-pack.json"
)
DAEMONS_NATIVE_OVERLAY_SHA256 = "b0ccc944e022622bbeded025608a5b2d7ddd224c0f4cae9cca30b59f7adaf4aa"


WAVE_FRAME_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "wave_serpent_frame_2026_11.overlay-pack.json"
)
WAVE_FRAME_OVERLAY_SHA256 = "0e1eefbb84497d8204f91e9add31c3e9ece010f6783000c30f6c26a0eaf2b66a"


STARFANG_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "starfang_keyword_2026_11.overlay-pack.json"
)
STARFANG_OVERLAY_SHA256 = "477ce675ddebbf0f86ea4478a3b4ebf0656b59b9cbfe0e0e1b693406c5c16c78"


BANSHEE_ELDRAD_OVERLAY = (
    "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
    "aeldari_banshee_eldrad_2026_11.overlay-pack.json"
)
BANSHEE_ELDRAD_OVERLAY_SHA256 = "cd9d05b05d32dfd29cd01db15bdf4ab9e7e758e55df7ef1fb8506c10ee317a06"


def current_ec_overlay_provenance(root: Path, path: Path, raw: bytes) -> str | None:
    reviewed_hash = {
        root / CURRENT_EC_OVERLAY: CURRENT_EC_OVERLAY_SHA256,
        root / SORCERER_OVERLAY: SORCERER_OVERLAY_SHA256,
        root / AELDARI_OVERLAY: AELDARI_OVERLAY_SHA256,
        root / DAEMONS_NATIVE_OVERLAY: DAEMONS_NATIVE_OVERLAY_SHA256,
        root / WAVE_FRAME_OVERLAY: WAVE_FRAME_OVERLAY_SHA256,
        root / STARFANG_OVERLAY: STARFANG_OVERLAY_SHA256,
        root / BANSHEE_ELDRAD_OVERLAY: BANSHEE_ELDRAD_OVERLAY_SHA256,
    }.get(path)
    if reviewed_hash is None:
        return None
    if path.is_symlink() or hashlib.sha256(raw).hexdigest() != reviewed_hash:
        raise ValueError("Current EC overlay requires its exact reviewed bytes.")
    value = inputs.input_object(json.loads(raw, object_pairs_hook=inputs.unique_input_object))
    historical = {
        "namespace": "wahapedia",
        "package_name": "source-mirror",
        "version": "10th-edition-2026-06-14",
    }
    if (
        value["schema_version"] != "phase17-source-overlay-v1"
        or value["target_edition"] != "warhammer-40000-11th"
        or value["base_source_package_id"] != historical
    ):
        raise ValueError("Current EC overlay historical base identity changed.")
    del value["base_source_package_id"]["version"]
    return json.dumps(value)


def registered_provenance_context(
    relative: str,
) -> tuple[ProvenanceRecord, scopes.ReviewedScope] | None:
    """Resolve the closed table, rejecting ambiguous contexts before projection."""
    contexts: dict[str, tuple[ProvenanceRecord, scopes.ReviewedScope]] = {}
    for record in PROVENANCE_RECORDS:
        scope = scopes.registered_scope(record.scope_base)
        for context in (record.overlay_path, scope.spec_path, scope.report_path):
            if context in contexts:
                raise ValueError("Registered provenance contexts must be unique.")
            contexts[context] = (record, scope)
    for base in COMPARISON_ONLY_SCOPE_BASES:
        scope = scopes.registered_scope(base)
        record = ProvenanceRecord(base, "", "", "", "", ())
        for context in (scope.spec_path, scope.report_path):
            if context in contexts:
                raise ValueError("Registered provenance contexts must be unique.")
            contexts[context] = (record, scope)
    return contexts.get(relative)


def registered_provenance_text(
    root: Path,
    path: Path,
    raw: bytes,
    historical_inputs: Callable[[], dict[str, str]],
) -> str | None:
    """Project only authenticated historical fields; absence keeps normal scanning."""
    if not path.is_relative_to(root):
        return None
    relative = path.relative_to(root).as_posix()
    if relative == "tests/rules/section25/test_mfm.py":
        # The December default required explicit October pricing in this module.
        # Authenticate the original fixture by content, independent of branch history.
        from tools.performance_policy import git

        if path.is_symlink() or hashlib.sha256(raw).hexdigest() != (
            "19cd134672d540161c931dca8ca60d6ca407d33c821538a75237f561ca011813"
        ):
            raise AssertionError("Vyper provenance document requires its exact reviewed bytes.")
        prior = git(root, "cat-file", "blob", "45da4cd186562f39823a3a9a55f014bea3193536")
        marker = b"def test_current_vyper_title_preserves_model_and_rule_identity("
        if (
            hashlib.sha256(prior).hexdigest()
            != "6d2758590363c16f2f72048780631028cf67cc59e297740ca96b5f5c93e5696a"
            or prior.count(marker) != 1
            or raw.count(marker) != 1
            or prior.partition(marker)[2] != raw.partition(marker)[2]
        ):
            raise ValueError("The historical Vyper identity proof changed.")
        literal = json.dumps(
            "data-package:wahapedia:source-mirror:10th-edition-2026-06-14:Datasheets:000000605"
        )
        text = raw.decode("utf-8")
        if text.count(literal) != 1 or literal.encode() not in raw.partition(marker)[2]:
            raise ValueError("Expected one historical source in the Vyper identity proof.")
        return text.replace(literal, '""')
    current = current_ec_overlay_provenance(root, path, raw)
    if current is not None:
        return current
    # The report hashes this module. Its separately reviewed byte pin must
    # remain outside those inputs so refreshing evidence cannot hash itself.
    daemons_reports = {
        "docs/performance/current/revival-5b3eff01-external_contract_source_reuse.json": (
            "docs/performance/revival-5b3eff01-external-contract.sha256"
        ),
        "docs/performance/current/independent-cbdd7e6f-external_contract_source_reuse.json": (
            "docs/performance/independent-cbdd7e6f-external-contract.sha256"
        ),
        "docs/performance/current/daemon-four-60b702c3-external_contract_source_reuse.json": (
            "docs/performance/daemon-four-60b702c3-external-contract.sha256"
        ),
        "docs/performance/current/geometry-p03-719e8bb5-external_contract_source_reuse.json": (
            "docs/performance/geometry-p03-719e8bb5-external-contract.sha256"
        ),
        "docs/performance/current/daemon-history-f6228ae3-external_contract_source_reuse.json": (
            "docs/performance/daemon-history-f6228ae3-external-contract.sha256"
        ),
        "docs/performance/current/replay16-f0af84b8-external_contract_source_reuse.json": (
            "docs/performance/replay16-f0af84b8-external-contract.sha256"
        ),
        "docs/performance/current/ci-index-8e2299db-external_contract_source_reuse.json": (
            "docs/performance/ci-index-8e2299db-external-contract.sha256"
        ),
        "docs/performance/current/geometry-p02-8834d83c-external_contract_source_reuse.json": (
            "docs/performance/geometry-p02-8834d83c-external-contract.sha256"
        ),
        "docs/performance/current/roster-p01-r41-external_contract_source_reuse.json": (
            "docs/performance/roster-p01-r41-external-contract.sha256"
        ),
        "docs/performance/current/marks-275cd2ff-external_contract_source_reuse.json": (
            "docs/performance/marks-275cd2ff-external-contract.sha256"
        ),
        "docs/performance/current/paid-authority-58057e67-external_contract_source_reuse.json": (
            "docs/performance/paid-authority-58057e67-external-contract.sha256"
        ),
        "docs/performance/current/ap-reroll-b371abbc-external_contract_source_reuse.json": (
            "docs/performance/ap-reroll-b371abbc-external-contract.sha256"
        ),
        "docs/performance/current/tacoma-d9aabc4b-external_contract_source_reuse.json": (
            "docs/performance/tacoma-d9aabc4b-external-contract.sha256"
        ),
        "docs/performance/current/december-901-reviewed-external_contract_source_reuse.json": (
            "docs/performance/december-901-reviewed-external-contract.sha256"
        ),
        "docs/performance/historical/december-901-606e266a/"
        "december-combined-606e266a8f6e-external_contract_source_reuse.json": (
            "docs/performance/december-combined-606e266a8f6e-external-contract.sha256"
        ),
        "docs/performance/current/combined-5429e041/external_contract_source_reuse.json": (
            "docs/performance/combined-5429e041-external-contract.sha256"
        ),
        "docs/performance/current/daemons-v1008-a55a2870/external_contract_source_reuse.json": (
            "docs/performance/daemons-v1008-external-contract.sha256"
        ),
        "docs/performance/current/daemons-shadow-155da9ed/external_contract_source_reuse.json": (
            "docs/performance/daemons-shadow-155da9ed-external-contract.sha256"
        ),
        "docs/performance/current/daemons-pair-4a102aef/external_contract_source_reuse.json": (
            "docs/performance/daemons-pair-4a102aef-external-contract.sha256"
        ),
        "docs/performance/current/"
        "bane-rage-c58b367d-static-fix/external_contract_source_reuse.json": (
            "docs/performance/bane-rage-v1008-static-fix-external-contract.sha256"
        ),
        "docs/performance/current/"
        "issue-881-command-secondary/external_contract_source_reuse.json": (
            "docs/performance/issue-881-command-secondary-external-contract.sha256"
        ),
        "docs/performance/current/"
        "paired-enumeration-6a634979/external_contract_source_reuse.json": (
            "docs/performance/paired-enumeration-6a634979-external-contract.sha256"
        ),
        "docs/performance/current/aeldari-foot-warlock-v1008/external_contract_source_reuse.json": (
            "docs/performance/aeldari-foot-warlock-v1008-external-contract.sha256"
        ),
        "docs/performance/current/trigger-history-refresh/external_contract_source_reuse.json": (
            "docs/performance/trigger-history-refresh-external-contract.sha256"
        ),
        "docs/performance/current/visibility-tactical-events/external_contract_source_reuse.json": (
            "docs/performance/visibility-tactical-events-external-contract.sha256"
        ),
        "docs/performance/current/daemon-closure-c6d23c9f/external_contract_source_reuse.json": (
            "docs/performance/daemon-closure-c6d23c9f-external-contract.sha256"
        ),
        "docs/performance/current/"
        "december-target-profile-5275762c-external_contract_source_reuse.json": (
            "docs/performance/december-target-profile-5275762c-external-contract.sha256"
        ),
        "docs/performance/current/december-reactive-389ec226-external_contract_source_reuse.json": (
            "docs/performance/december-reactive-389ec226-external-contract.sha256"
        ),
        "docs/performance/current/december-grants-0ae87e34-external_contract_source_reuse.json": (
            "docs/performance/december-grants-0ae87e34-external-contract.sha256"
        ),
        "docs/performance/current/december-sticky-3ade4bbe-external_contract_source_reuse.json": (
            "docs/performance/december-sticky-3ade4bbe-external-contract.sha256"
        ),
        "docs/performance/current/quality-retry-e5a03bba-external_contract_source_reuse.json": (
            "docs/performance/quality-retry-e5a03bba-external-contract.sha256"
        ),
        "docs/performance/current/shared-gameplay-6a127c1b-external_contract_source_reuse.json": (
            "docs/performance/shared-gameplay-6a127c1b-external-contract.sha256"
        ),
    }
    if relative in daemons_reports:
        pin = root / daemons_reports[relative]
        if (
            pin.is_symlink()
            or not pin.is_file()
            or pin.read_bytes() != hashlib.sha256(raw).hexdigest().encode("ascii") + b"\n"
        ):
            raise ValueError("Daemon comparison requires its exact reviewed bytes.")
    if relative in {
        *daemons_reports,
        "docs/performance/current/"
        "court-spectacle-v995-requalified-external_contract_source_reuse.json",
        "docs/performance/current/pre-wave2-hygiene-external-contract-source-reuse.json",
        "docs/performance/current/queue5-world-eaters-external-contract-source-reuse.json",
        "docs/performance/current/queue10-daemons-external_contract_source_reuse.json",
        "docs/performance/historical/queue8-b887b2d9/"
        "queue8-470a7cd5-external-contract-source-reuse.json",
        "docs/performance/current/queue8-21e155c2-external-contract-source-reuse.json",
        "docs/performance/current/queue6-334aa879-external_contract_source_reuse.json",
        "docs/performance/current/december-420d0e48-external_contract_source_reuse.json",
        "docs/performance/current/twilight-flickers-80cb5c50-external-contract-source-reuse.json",
        "docs/performance/current/wire-867-868-6d812d58-external-contract-source-reuse.json",
        "docs/performance/current/"
        "wire-867-868-6d812d58-requalified-external-contract-source-reuse.json",
        "docs/performance/current/issue-870-8ef38e6e-external-contract-source-reuse.json",
        "docs/performance/current/"
        "q7-devoted-murderlust-1292fd24-external-contract-source-reuse.json",
    }:
        if path.is_symlink():
            raise ValueError("Registered provenance must be a regular file.")
        report = inputs.input_object(json.loads(raw, object_pairs_hook=inputs.unique_input_object))
        comparison_binding = inputs.input_object(report["input_binding"])
        common = inputs.input_object(comparison_binding["common"])
        if (
            comparison_binding.keys()
            != {
                "schema",
                "family",
                "head_input_digest",
                "inventories_sha256",
                "common",
                "common_sha256",
                "contract_trees_sha256",
            }
            or common.keys() != content.HARNESS | inputs.REQUIRED
            or any(
                inputs.input_object(comparison_binding[field]).keys() != {"base", "head"}
                for field in ("inventories_sha256", "contract_trees_sha256")
            )
            or report["policy"] != "rules-engine-performance-v3"
            or report["family"] != inputs.FAMILY
            or report["workload_id"] != inputs.WORKLOAD_ID
            or comparison_binding["schema"] != content.SCHEMA
            or comparison_binding["family"] != inputs.FAMILY
            or comparison_binding["head_input_digest"] != report["head_input_digest"]
            or comparison_binding["common_sha256"] != inputs.digest(common)
        ):
            raise ValueError("Registered comparison common inventory changed.")
        historical = historical_inputs()
        snapshots = inputs.AUDIT_INPUTS - {inputs.AUDIT_MANIFEST, inputs.AUDIT_PDF}
        for reference in snapshots:
            if reference not in historical or common[reference] != historical[reference]:
                raise ValueError("Registered historical inventory path/hash changed.")
            del common[reference]
        return json.dumps(report)
    context = registered_provenance_context(relative)
    if context is None:
        return None
    record, scope = context
    if path.is_symlink():
        raise ValueError("Registered provenance must be a regular file.")
    value: dict[str, Any] = inputs.input_object(
        json.loads(raw, object_pairs_hook=inputs.unique_input_object)
    )
    if relative == record.overlay_path:
        if hashlib.sha256(raw).hexdigest() != record.overlay_sha256:
            raise ValueError("Registered overlay requires its exact reviewed bytes.")
        if (
            value["schema_version"] != record.schema
            or value["target_edition"] != record.target_edition
            or value["base_source_package_id"] != dict(record.historical_identity)
        ):
            raise ValueError("Registered overlay historical identity changed.")
        del value["base_source_package_id"]["version"]
    elif relative == scope.spec_path:
        if hashlib.sha256(raw).hexdigest() != scope.spec_raw_sha256:
            raise ValueError("Registered role provenance requires its exact reviewed bytes.")
        scopes.validate_spec(value, scope_base=scope.base)
        historical = historical_inputs()
        required = value["required_dependencies"]
        for reference in sorted(scope.required & historical.keys()):
            if required.count(reference) != 1:
                raise ValueError("Registered historical dependency path changed.")
            required.remove(reference)
    else:
        binding: dict[str, Any] = inputs.input_object(value["input_binding"])
        scopes.validate_scope_binding(str(value["base_revision"]), binding)
        if (
            value["policy"] != "rules-engine-performance-v3"
            or value["family"] != inputs.FAMILY
            or value["base_revision"] != scope.base
            or binding["family"] != inputs.FAMILY
            or binding["sides"]["base"]["revision"] != scope.base
        ):
            raise ValueError("Registered comparison historical context changed.")
        historical = historical_inputs()
        for inventory in (
            binding["common"],
            binding["sides"]["base"]["inventory"],
            binding["sides"]["head"]["inventory"],
        ):
            for reference, digest in historical.items():
                if inventory.get(reference) != digest:
                    raise ValueError("Registered historical inventory path/hash changed.")
                del inventory[reference]
    return json.dumps(value)
