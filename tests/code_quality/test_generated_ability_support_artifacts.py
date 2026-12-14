from __future__ import annotations

import json
from dataclasses import dataclass, replace
from functools import cache, cached_property
from pathlib import Path
from typing import cast

import pytest
from tools.aeldari_datasheet_semantic_coverage import aeldari_datasheet_semantic_coverage
from tools.aeldari_support_report import (
    _catalog_blocker_description,  # pyright: ignore[reportPrivateUsage]
)
from tools.cross_source_semantic_equivalence import (
    DEFAULT_DOCS_PATH as DEFAULT_SEMANTIC_EQUIVALENCE_DOCS_PATH,
)
from tools.cross_source_semantic_equivalence import (
    DEFAULT_OUTPUT_PATH as DEFAULT_SEMANTIC_EQUIVALENCE_OUTPUT_PATH,
)
from tools.cross_source_semantic_equivalence import (
    DEFAULT_SOURCE_JSON_DIR as DEFAULT_SEMANTIC_EQUIVALENCE_SOURCE_JSON_DIR,
)
from tools.cross_source_semantic_equivalence import (
    cross_source_semantic_audit,
    semantic_equivalence_markdown,
)
from tools.generate_ability_support_matrix import (
    DatasheetSupportRow,
    MusteringSupportRow,
    RuntimeContentSemanticCoveragePayload,
    _ability_support_catalog_package,  # pyright: ignore[reportPrivateUsage]
    _ability_support_matrix_rows_from_package,  # pyright: ignore[reportPrivateUsage]
    _datasheet_support_rows_from_package,  # pyright: ignore[reportPrivateUsage]
    datasheet_support_rows_payload,
    mustering_support_rows,
    mustering_support_rows_payload,
    runtime_content_semantic_coverage_payload,
    support_matrix_markdown,
)
from tools.maulerfiend_cross_faction_support import (
    MaulerfiendCrossFactionSupportPayload,
    maulerfiend_cross_faction_support,
)

from tests.support.cross_worker_fixture_cache import load_or_build_json_fixture
from warhammer40k_core.engine.ability_coverage import (
    AbilityCoverageCategoryRow,
    AbilityCoverageRow,
    ability_coverage_category_rows,
    ability_coverage_category_rows_payload,
    ability_coverage_rows_payload,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.semantic_equivalence import (
    CrossSourceSemanticAudit,
    CrossSourceSemanticAuditPayload,
    SemanticContentKind,
    SemanticEquivalenceBasis,
    SemanticEquivalenceError,
    SemanticExecutionStatus,
    SemanticSupportTransfer,
    load_cross_source_semantic_audit,
)
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.wahapedia_schema import (
    WahapediaJsonArtifact,
    WahapediaJsonArtifactPayload,
)

ROOT = Path(__file__).resolve().parents[2]

_GENERATED_ARTIFACTS = (
    "data/generated/ability_coverage/ability_coverage_rows.json",
    "data/generated/ability_coverage/ability_support_category_rows.json",
    "data/generated/ability_coverage/datasheet_support_rows.json",
    "data/generated/ability_coverage/mustering_support_rows.json",
    "data/generated/ability_coverage/runtime_content_semantic_coverage.json",
    "data/generated/ability_coverage/maulerfiend_cross_faction_support.json",
    "data/generated/ability_coverage/cross_source_semantic_equivalence.json",
    "docs/ABILITY_SUPPORT_MATRIX_V2.md",
    "docs/CROSS_SOURCE_SEMANTIC_EQUIVALENCE.md",
)


@pytest.mark.parametrize("relative_path", _GENERATED_ARTIFACTS)
def test_generated_ability_support_artifacts_are_current(
    relative_path: str, support_inputs: _GeneratedSupportInputs
) -> None:
    path = ROOT / relative_path
    expected = (
        cast(object, json.loads(path.read_text(encoding="utf-8")))
        if path.suffix == ".json"
        else path.read_text(encoding="utf-8")
    )

    assert _generated_artifact(relative_path, support_inputs) == expected


def _generated_artifact(relative_path: str, support_inputs: _GeneratedSupportInputs) -> object:
    if relative_path.endswith("ability_coverage_rows.json"):
        return ability_coverage_rows_payload(support_inputs.ability_rows)
    if relative_path.endswith("ability_support_category_rows.json"):
        return ability_coverage_category_rows_payload(support_inputs.category_rows)
    if relative_path.endswith("datasheet_support_rows.json"):
        return datasheet_support_rows_payload(support_inputs.datasheet_rows)
    if relative_path.endswith("mustering_support_rows.json"):
        return mustering_support_rows_payload(_mustering_support_rows())
    if relative_path.endswith("runtime_content_semantic_coverage.json"):
        return _runtime_semantic_payload()
    if relative_path.endswith("maulerfiend_cross_faction_support.json"):
        return support_inputs.maulerfiend_payload
    if relative_path.endswith("cross_source_semantic_equivalence.json"):
        return support_inputs.semantic_audit.to_payload()
    if relative_path == "docs/ABILITY_SUPPORT_MATRIX_V2.md":
        return support_matrix_markdown(
            ability_coverage_category_rows_payload(support_inputs.category_rows),
            ability_rows=ability_coverage_rows_payload(support_inputs.ability_rows),
            runtime_semantic_coverage=_runtime_semantic_payload(),
            maulerfiend_support=support_inputs.maulerfiend_payload,
        )
    if relative_path == "docs/CROSS_SOURCE_SEMANTIC_EQUIVALENCE.md":
        return semantic_equivalence_markdown(support_inputs.semantic_audit)
    raise AssertionError(f"Unknown generated support artifact: {relative_path}.")


@dataclass
class _GeneratedSupportInputs:
    tmp_path_factory: pytest.TempPathFactory
    pytestconfig: pytest.Config

    @cached_property
    def semantic_audit(self) -> CrossSourceSemanticAudit:
        # Work stealing can place this module on every worker. Build from source
        # once per run and validate the full payload on every consuming worker.
        return load_or_build_json_fixture(
            key="generated-cross-source-semantic-audit-v1",
            source_files=(Path(__file__), ROOT / "tools/cross_source_semantic_equivalence.py"),
            tmp_path_factory=self.tmp_path_factory,
            pytestconfig=self.pytestconfig,
            build_payload=lambda: cast(JsonValue, cross_source_semantic_audit().to_payload()),
            restore_value=lambda raw: CrossSourceSemanticAudit.from_payload(
                cast(CrossSourceSemanticAuditPayload, raw)
            ),
        )

    @cached_property
    def package(self) -> CanonicalCatalogPackage:
        return _ability_support_catalog_package()

    @cached_property
    def ability_rows(self) -> tuple[AbilityCoverageRow, ...]:
        return _ability_support_matrix_rows_from_package(self.package)

    @cached_property
    def category_rows(self) -> tuple[AbilityCoverageCategoryRow, ...]:
        return ability_coverage_category_rows(self.ability_rows)

    @cached_property
    def datasheet_rows(self) -> tuple[DatasheetSupportRow, ...]:
        return _datasheet_support_rows_from_package(
            package=self.package, ability_rows=self.ability_rows
        )

    @cached_property
    def maulerfiend_payload(self) -> MaulerfiendCrossFactionSupportPayload:
        return maulerfiend_cross_faction_support(
            datasheet_support_rows=self.datasheet_rows,
            semantic_audit=self.semantic_audit,
        )


@pytest.fixture(scope="session")
def support_inputs(
    tmp_path_factory: pytest.TempPathFactory, pytestconfig: pytest.Config
) -> _GeneratedSupportInputs:
    return _GeneratedSupportInputs(tmp_path_factory, pytestconfig)


@cache
def _mustering_support_rows() -> tuple[MusteringSupportRow, ...]:
    return mustering_support_rows()


@cache
def _runtime_semantic_payload() -> RuntimeContentSemanticCoveragePayload:
    return runtime_content_semantic_coverage_payload()


def test_cross_source_semantic_audit_default_paths_are_platform_neutral() -> None:
    expected_paths = {
        DEFAULT_SEMANTIC_EQUIVALENCE_SOURCE_JSON_DIR: (
            "data/source_snapshots/wahapedia/" + "1" + "0" + "th-edition/2026-06-14/json"
        ),
        DEFAULT_SEMANTIC_EQUIVALENCE_OUTPUT_PATH: (
            "data/generated/ability_coverage/cross_source_semantic_equivalence.json"
        ),
        DEFAULT_SEMANTIC_EQUIVALENCE_DOCS_PATH: "docs/CROSS_SOURCE_SEMANTIC_EQUIVALENCE.md",
    }

    for path, expected_relative_path in expected_paths.items():
        assert path.is_absolute()
        assert path.relative_to(ROOT).as_posix() == expected_relative_path


def test_cross_source_semantic_audit_covers_every_supported_content_surface(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    audit = support_inputs.semantic_audit
    counts = {
        kind: sum(member.content_kind is kind for member in audit.members)
        for kind in SemanticContentKind
    }

    assert {member.content_kind for member in audit.members} == set(SemanticContentKind)
    assert counts == {
        SemanticContentKind.FACTION_RULE: 28,
        SemanticContentKind.DATASHEET_ABILITY: 2049,
        SemanticContentKind.DETACHMENT_RULE: 266,
        # The active audit includes four September Brazen Engines and Butchers of Khorne
        # Upgrades and six Stratagems.
        SemanticContentKind.ENHANCEMENT: 703,
        SemanticContentKind.STRATAGEM: 1053,
    }
    assert CrossSourceSemanticAudit.from_payload(audit.to_payload()) == audit
    assert (
        load_cross_source_semantic_audit(
            ROOT
            / "data"
            / "generated"
            / "ability_coverage"
            / "cross_source_semantic_equivalence.json"
        )
        == audit
    )
    assert audit.equivalence_groups()
    assert all(
        member.support_transfer is SemanticSupportTransfer.NONE
        for member in audit.members
        if member.semantic_hash is None
    )

    stale_payload = audit.to_payload()
    stale_payload["members"][0]["rule_name"] = "Drifted rule name"
    with pytest.raises(SemanticEquivalenceError, match="payload is stale"):
        CrossSourceSemanticAudit.from_payload(stale_payload)


def test_cross_source_semantic_audit_does_not_transfer_mismatched_consumer_evidence(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    source_audit = support_inputs.semantic_audit
    source_member = source_audit.member(
        content_kind=SemanticContentKind.DATASHEET_ABILITY,
        owner_id="000001648",
        rule_name="No Prey Can Evade",
    )
    audit = CrossSourceSemanticAudit(
        generated_by="consumer-evidence-regression",
        upstream_execution_checksum_sha256=source_audit.upstream_execution_checksum_sha256,
        source_artifact_hashes=source_audit.source_artifact_hashes,
        members=(
            replace(
                source_member,
                member_id="consumer-evidence:left",
                runtime_consumer_ids=("catalog-ir:consumer-a",),
            ),
            replace(
                source_member,
                member_id="consumer-evidence:right",
                runtime_consumer_ids=("catalog-ir:consumer-b",),
            ),
        ),
    )

    group = CrossSourceSemanticAudit.from_payload(audit.to_payload()).equivalence_groups()[0]

    assert all(
        member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
        and member.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
        for member in audit.members
    )
    assert len({member.semantic_hash for member in audit.members}) == 1
    assert len({member.equivalence_hash for member in audit.members}) == 1
    assert group.support_transfer is SemanticSupportTransfer.NONE
    assert group.runtime_consumer_ids == ()


def test_cross_source_semantic_audit_transfers_identical_consumer_evidence(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    source_audit = support_inputs.semantic_audit
    source_member = source_audit.member(
        content_kind=SemanticContentKind.DATASHEET_ABILITY,
        owner_id="000001648",
        rule_name="No Prey Can Evade",
    )
    common_consumer_ids = (
        "catalog-ir:consumer-a",
        "catalog-ir:consumer-b",
    )
    audit = CrossSourceSemanticAudit(
        generated_by="consumer-evidence-regression",
        upstream_execution_checksum_sha256=source_audit.upstream_execution_checksum_sha256,
        source_artifact_hashes=source_audit.source_artifact_hashes,
        members=(
            replace(
                source_member,
                member_id="consumer-evidence:left",
                runtime_consumer_ids=common_consumer_ids,
            ),
            replace(
                source_member,
                member_id="consumer-evidence:right",
                runtime_consumer_ids=common_consumer_ids,
            ),
        ),
    )

    group = CrossSourceSemanticAudit.from_payload(audit.to_payload()).equivalence_groups()[0]

    assert group.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
    assert group.runtime_consumer_ids == common_consumer_ids


def test_cross_source_semantic_audit_reports_both_shalaxi_sources_as_engine_consumed(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    audit = support_inputs.semantic_audit
    expected_consumers = {
        "No Prey Can Evade": (
            "catalog-ir:advance-roll-reroll",
            "catalog-ir:charge-roll-reroll",
        ),
        "Monarch of the Hunt": (
            "catalog-ir:tracked-target-destroyed-reselect",
            "catalog-ir:tracked-target-reroll",
            "catalog-ir:tracked-target-selection",
        ),
    }

    for ability_name, consumer_ids in expected_consumers.items():
        chaos_daemons = audit.member(
            content_kind=SemanticContentKind.DATASHEET_ABILITY,
            owner_id="000001648",
            rule_name=ability_name,
        )
        emperors_children = audit.member(
            content_kind=SemanticContentKind.DATASHEET_ABILITY,
            owner_id="000004094",
            rule_name=ability_name,
        )

        assert chaos_daemons.semantic_hash == emperors_children.semantic_hash
        assert chaos_daemons.equivalence_hash == emperors_children.equivalence_hash
        assert chaos_daemons.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
        assert emperors_children.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
        assert chaos_daemons.runtime_consumer_ids == consumer_ids
        assert emperors_children.runtime_consumer_ids == consumer_ids
        assert chaos_daemons.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
        assert (
            emperors_children.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
        )


def test_fortification_generated_support_keeps_both_source_occurrences(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    audit = support_inputs.semantic_audit
    source_rows = ("000001470:5", "000001588:5")
    source_path = DEFAULT_SEMANTIC_EQUIVALENCE_SOURCE_JSON_DIR / "Datasheets_abilities.json"
    source = WahapediaJsonArtifact.from_payload(
        cast(WahapediaJsonArtifactPayload, json.loads(source_path.read_bytes()))
    )
    source_ids = {
        row.source_row_id: row.stable_source_id()
        for row in source.rows
        if row.source_row_id in source_rows
    }
    members = tuple(
        audit.member(
            content_kind=SemanticContentKind.DATASHEET_ABILITY,
            owner_id=source_row.split(":")[0],
            rule_name="Fortification",
        )
        for source_row in source_rows
    )
    assert members[0].equivalence_hash == members[1].equivalence_hash
    for source_row, member in zip(source_rows, members, strict=True):
        assert member.rule_id == source_row
        assert member.runtime_consumer_ids == (
            "catalog-ir:fortification-desperate-escape",
            "catalog-ir:fortification-target-permission",
        )
        assert member.source_row_ids == (source_ids[source_row],)
        assert member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED

    cover = audit.member(
        content_kind=SemanticContentKind.DATASHEET_ABILITY,
        owner_id="000001470",
        rule_name="Diseased Cover",
    )
    assert cover.rule_id == "000001470:4"
    assert cover.equivalence_basis is SemanticEquivalenceBasis.STRUCTURED_RULE_IR
    assert cover.execution_status is SemanticExecutionStatus.NAMED_HANDLER_EXECUTABLE
    assert cover.support_transfer is SemanticSupportTransfer.NONE
    assert cover.runtime_consumer_ids == ("catalog-ir:fortification-cover",)


def test_cross_source_semantic_audit_uses_exact_non_materialization_static_rule_ir(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    member = support_inputs.semantic_audit.member(
        content_kind=SemanticContentKind.DATASHEET_ABILITY,
        owner_id="000004091",
        rule_name="Glutton for Punishment",
    )

    assert member.equivalence_basis is SemanticEquivalenceBasis.STRUCTURED_RULE_IR
    assert member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
    assert member.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
    assert member.runtime_consumer_ids == (
        "catalog-ir:hit-roll-modifier",
        "catalog-ir:wound-roll-modifier",
    )


@pytest.mark.parametrize(
    ("owner_id", "rule_name", "runtime_consumer_ids"),
    [
        (
            "000001029",
            "Snarling Protector",
            (
                "catalog-ir:friendly-engaged-anchor-charge-reroll",
                "catalog-ir:stratagem-cost-modifier",
                "catalog-ir:stratagem-phase-use-exception",
            ),
        ),
        (
            "000002639",
            "The Scent of Blood",
            ("catalog-ir:charge-roll-modifier",),
        ),
        (
            "000002639",
            "Savage Exaltation",
            (
                "catalog-ir:hit-roll-modifier",
                "catalog-ir:wound-roll-modifier",
            ),
        ),
    ],
)
def test_cross_source_semantic_audit_uses_exact_other_maulerfiend_static_rule_ir(
    support_inputs: _GeneratedSupportInputs,
    owner_id: str,
    rule_name: str,
    runtime_consumer_ids: tuple[str, ...],
) -> None:
    member = support_inputs.semantic_audit.member(
        content_kind=SemanticContentKind.DATASHEET_ABILITY,
        owner_id=owner_id,
        rule_name=rule_name,
    )

    assert member.equivalence_basis is SemanticEquivalenceBasis.STRUCTURED_RULE_IR
    assert member.execution_status is SemanticExecutionStatus.ENGINE_CONSUMED
    assert member.support_transfer is SemanticSupportTransfer.CONTENT_NEUTRAL_GENERIC_IR
    assert member.runtime_consumer_ids == runtime_consumer_ids


def test_maulerfiend_cross_faction_report_separates_generic_and_local_support(
    support_inputs: _GeneratedSupportInputs,
) -> None:
    payload = support_inputs.maulerfiend_payload
    rows_by_key = {row["key"]: row for row in payload["rows"]}

    assert set(rows_by_key) == {
        "chaos-space-marines:000000968",
        "emperors-children:000004091",
        "thousand-sons:000001029",
        "world-eaters:000002639",
    }
    assert all(row["faction_id"] != "death-guard" for row in payload["rows"])
    assert payload["absent_factions"] == [
        {
            "faction_id": "death-guard",
            "faction_name": "Death Guard",
            "status": "not_present_in_current_source_review",
            "evidence": (
                "The exhaustive current Death Guard Faction Pack review and MFM faction "
                "inventory contain no Maulerfiend row; no synthetic support row is emitted."
            ),
        }
    ]
    mechanic_ids = {mechanic["mechanic_id"] for mechanic in payload["generic_mechanics"]}
    assert mechanic_ids == {
        "counted-wargear-replacement",
        "deterministic-weapon-copy-identity",
        "shooting-weapon-copy-contract",
    }
    assert all(set(row["reusable_generic_mechanic_ids"]) == mechanic_ids for row in payload["rows"])
    for row in rows_by_key.values():
        component_support = row["component_support"]
        assert component_support is not None
        assert component_support["overall"] == "Playable"
        assert component_support["datasheet_ability_status"] == "Full"
        assert component_support["faction_interaction_status"] == "Partial"

    assert {
        key: {
            rule["rule_name"]: (
                rule["execution_status"],
                tuple(rule["runtime_consumer_ids"]),
            )
            for rule in row["faction_local_rules"]
        }
        for key, row in rows_by_key.items()
    } == {
        "chaos-space-marines:000000968": {
            "Siege Crawler": (
                "engine_consumed",
                ("catalog-ir:modifier-ignore-permission",),
            ),
        },
        "emperors-children:000004091": {
            "Glutton for Punishment": (
                "engine_consumed",
                (
                    "catalog-ir:hit-roll-modifier",
                    "catalog-ir:wound-roll-modifier",
                ),
            ),
        },
        "thousand-sons:000001029": {
            "Snarling Protector": (
                "engine_consumed",
                (
                    "catalog-ir:friendly-engaged-anchor-charge-reroll",
                    "catalog-ir:stratagem-cost-modifier",
                    "catalog-ir:stratagem-phase-use-exception",
                ),
            ),
        },
        "world-eaters:000002639": {
            "Savage Exaltation": (
                "engine_consumed",
                (
                    "catalog-ir:hit-roll-modifier",
                    "catalog-ir:wound-roll-modifier",
                ),
            ),
            "The Scent of Blood": (
                "engine_consumed",
                ("catalog-ir:charge-roll-modifier",),
            ),
        },
    }
    assert {
        key: tuple(
            (
                bracket["unit_number_min"],
                bracket["unit_number_max"],
                bracket["model_count"],
                bracket["points"],
            )
            for bracket in row["current_points"]["brackets"]
        )
        for key, row in rows_by_key.items()
    } == {
        "chaos-space-marines:000000968": ((1, None, 1, 130),),
        "emperors-children:000004091": ((1, 2, 1, 120), (3, None, 1, 130)),
        "thousand-sons:000001029": ((1, 2, 1, 120), (3, None, 1, 130)),
        "world-eaters:000002639": ((1, 2, 1, 140), (3, None, 1, 150)),
    }


@pytest.mark.parametrize("drift", ["current_name", "historical_name", "datasheet_id", "faction_id"])
def test_current_vyper_report_preserves_source_identity_guard(
    drift: str, support_inputs: _GeneratedSupportInputs
) -> None:
    semantic = next(
        row for row in aeldari_datasheet_semantic_coverage().rows if row.datasheet_id == "000000605"
    )
    support = next(row for row in support_inputs.datasheet_rows if row.datasheet_id == "000000605")
    assert semantic.datasheet_name == "Vypers"
    assert support.datasheet_name == "Vyper"
    _catalog_blocker_description(semantic_row=semantic, support_row=support)
    if drift == "current_name":
        support = replace(support, datasheet_name="Unreviewed title")
    elif drift == "historical_name":
        semantic = replace(semantic, datasheet_name="Unreviewed predecessor")
    elif drift == "datasheet_id":
        support = replace(support, datasheet_id="000004195")
    else:
        support = replace(support, faction_id="world-eaters")
    with pytest.raises(ValueError, match=r"(identity drifted|predecessor differs)"):
        _catalog_blocker_description(semantic_row=semantic, support_row=support)


@pytest.mark.parametrize(
    ("qualifier", "expected_keywords"),
    [
        ("Nurgle Legiones Daemonica", ("NURGLE", "LEGIONES_DAEMONICA")),
        ("Nurgle or Tzeentch", ()),
        ("either Nurgle or Tzeentch", ()),
        ("Nurgle excluding Monsters", ()),
        ("Nurgle, Tzeentch", ()),
        ("Nurgle Unreviewed", ()),
        ("Nurgle Tzeentch Khorne Slaanesh Legiones Daemonica", ()),
    ],
)
@pytest.mark.parametrize("aura_tag", ["", "Aura: "])
def test_fortification_stealth_requires_known_conjunctive_keywords(
    qualifier: str, expected_keywords: tuple[str, ...], aura_tag: str
) -> None:
    from warhammer40k_core.engine.catalog_rule_consumption import catalog_rule_ir_consumers_for_rule
    from warhammer40k_core.rules.objective_terminology import ObjectiveRuleScope
    from warhammer40k_core.rules.rule_compiler import compile_rule_source_text
    from warhammer40k_core.rules.rule_ir import RuleConditionKind, RuleTargetKind, parameter_payload
    from warhammer40k_core.rules.source_data import RuleSourceText
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        datasheet_keyword_lexicon_2026_06_14 as keyword_lexicon,
    )

    source = RuleSourceText.from_raw(
        objective_scope=ObjectiveRuleScope.CORE_RULES,
        source_id="test:fortification-stealth-qualifier",
        raw_text=(
            f'{aura_tag}While a friendly {qualifier} unit is within 6" of this Fortification, '
            "models in that unit have the Stealth ability."
        ),
    )
    ir = compile_rule_source_text(
        source,
        source_keyword_sequence_parts=keyword_lexicon.canonical_datasheet_keyword_sequence_parts(),
    ).rule_ir
    (clause,) = ir.clauses
    if not expected_keywords:
        assert not clause.is_supported
        assert clause.effects == ()
        (diagnostic,) = clause.diagnostics
        assert diagnostic.blocking
        assert diagnostic.source_span.text == qualifier
        assert catalog_rule_ir_consumers_for_rule(ir) == ()
        return
    assert clause.is_supported
    assert clause.target is not None
    assert clause.target.kind is RuleTargetKind.AURA_UNITS
    target_parameters = parameter_payload(clause.target.parameters)
    assert target_parameters["allegiance"] == "friendly"
    assert target_parameters["required_keyword_sequence"] == expected_keywords
    assert {
        parameter_payload(condition.parameters)["required_keyword"]
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.KEYWORD_GATE
    } == set(expected_keywords)
    assert catalog_rule_ir_consumers_for_rule(ir) == ("catalog-ir:aura-ability:stealth",)
