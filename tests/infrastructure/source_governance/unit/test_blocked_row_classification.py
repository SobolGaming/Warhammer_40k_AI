from __future__ import annotations

import re
from collections import Counter
from typing import cast

from tools.cross_source_semantic_equivalence import DEFAULT_SOURCE_JSON_DIR

from tests.shared.category_migration.phase17i_blocked_row_classification import (
    Phase17FExecutionStatus,
    RuleTemplateFamily,
    _payload_checksum,
    classification_source,
    execution_source,
    hashlib,
    json,
    pytest,
    replace,
    rule_template_by_id,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.faction_coverage_2026_27 import (
    Phase17ECoverageKind,
)
from warhammer40k_core.rules.wahapedia_schema import (
    NormalizedSourceRow,
    WahapediaJsonArtifact,
    WahapediaJsonArtifactPayload,
)


def test_phase17i_source_text_boundaries_are_explicit() -> None:
    report = classification_source.phase17i_blocked_row_classification_report()
    source_text_rows = tuple(
        row
        for row in report.classification_rows
        if row.classification_source_kind
        is classification_source.Phase17IClassificationSourceKind.WAHAPEDIA_BRIDGE_TEXT
    )
    metadata_only_rows = tuple(
        row
        for row in report.classification_rows
        if row.classification_source_kind
        is classification_source.Phase17IClassificationSourceKind.PHASE17F_METADATA_ONLY
    )

    execution_records = execution_source.phase17f_execution_package().execution_records
    blocked_by_id = {
        record.execution_id: record
        for record in execution_records
        if record.execution_status is Phase17FExecutionStatus.BLOCKED_STRUCTURED_SEMANTICS_REQUIRED
    }
    source_text_ids = {row.execution_id for row in source_text_rows}
    metadata_only_ids = {row.execution_id for row in metadata_only_rows}
    assert source_text_ids.isdisjoint(metadata_only_ids)
    assert source_text_ids | metadata_only_ids == blocked_by_id.keys()
    assert report.structured_blocked_count == len(blocked_by_id)
    assert len(source_text_rows) + len(metadata_only_rows) == len(blocked_by_id)
    for row in report.classification_rows:
        assert row.source_ids == blocked_by_id[row.execution_id].source_ids

    # The retained artifacts are the source of expected identities for both partitions.
    def name_key(name: str) -> str:
        return "-".join(re.findall("[a-z0-9]+", name.lower()))

    bridge_artifacts = {
        table: WahapediaJsonArtifact.from_payload(
            cast(
                WahapediaJsonArtifactPayload,
                json.loads((DEFAULT_SOURCE_JSON_DIR / f"{table}.json").read_bytes()),
            )
        )
        for table in ("Factions", "Enhancements", "Stratagems", "Detachment_abilities", "Abilities")
    }
    bridge_rows = {table: artifact.rows for table, artifact in bridge_artifacts.items()}
    faction_aliases = {"emperor-s-children": "emperors-children", "t-au-empire": "tau-empire"}
    factions: dict[str, str] = {}
    for faction_row in bridge_rows["Factions"]:
        fields = faction_row.runtime_fields_payload()
        slug = fields["link"].rstrip("/").rsplit("/", maxsplit=1)[-1]
        factions[fields["id"]] = faction_aliases.get(slug, slug)
    linked_rows = {
        f"{table}:{row.source_row_id}": row
        for table in ("Enhancements", "Stratagems")
        for row in bridge_rows[table]
    }
    named_rows: dict[tuple[str, str, str], NormalizedSourceRow] = {}
    for table, name_field in (("Detachment_abilities", "detachment"), ("Abilities", "name")):
        # These owner/name links use the first retained row in source-ID order.
        for bridge_row in sorted(bridge_rows[table], key=lambda item: item.source_row_id):
            fields = bridge_row.runtime_fields_payload()
            owner = factions.get(fields.get("faction_id", ""))
            name = fields.get(name_field)
            if owner is not None and name:
                named_rows.setdefault((table, owner, name_key(name)), bridge_row)

    expected_by_id: dict[str, str | None] = {}
    for execution_id, record in blocked_by_id.items():
        linked = next(
            (
                linked_rows[link]
                for source_id in record.source_ids
                if (link := source_id.partition("bridge-source-row:")[2]) in linked_rows
            ),
            None,
        )
        if linked is None and record.coverage_kind is Phase17ECoverageKind.DETACHMENT_RULE:
            assert record.detachment_name is not None
            linked = named_rows.get(
                ("Detachment_abilities", record.faction_id, name_key(record.detachment_name))
            )
        if linked is None and record.coverage_kind is Phase17ECoverageKind.FACTION_ARMY_RULE:
            linked = named_rows.get(("Abilities", record.faction_id, name_key(record.rule_name)))
        description_id = None
        if linked is not None:
            (field_id,) = (
                field.source_text_id
                for field in linked.text_fields
                if field.column_name == "description"
            )
            prefix = "data-package:wahapedia:source-mirror:"
            assert field_id.startswith(prefix)
            description_id = "wahapedia:" + field_id.removeprefix(prefix)
        expected_by_id[execution_id] = description_id

    def assert_description_identity(
        row: classification_source.Phase17IBlockedRowClassification,
    ) -> None:
        assert row.source_text_source_id == expected_by_id[row.execution_id], (
            f"{row.rule_name} ({row.execution_id}) has the wrong retained bridge description"
        )

    for row in report.classification_rows:
        assert_description_identity(row)

    guiding_presence = next(row for row in source_text_rows if row.rule_name == "Guiding Presence")
    assert expected_by_id[guiding_presence.execution_id] == (
        f"wahapedia:{bridge_artifacts['Enhancements'].source_package_id.version}:"
        "Enhancements:000009769002:description"
    )
    capability = classification_source.Phase17IMissingCapabilityFamily
    omitted_description = replace(
        guiding_presence,
        classification_source_kind=classification_source.Phase17IClassificationSourceKind.PHASE17F_METADATA_ONLY,
        source_text_source_id=None,
        existing_template_ids=(),
        existing_template_families=(),
        missing_capability_families=(
            capability.ENHANCEMENT_ASSIGNMENT_EFFECT,
            capability.GENERIC_IR_EXECUTION_BINDING,
            capability.SOURCE_TEXT_NOT_AVAILABLE,
        ),
        ir_clause_count=0,
        unsupported_clause_count=0,
        unsupported_diagnostic_reasons=(),
    )
    with pytest.raises(AssertionError, match="Guiding Presence.*retained bridge description"):
        assert_description_identity(omitted_description)

    source_text_by_id = {row.execution_id: row.source_text_source_id for row in source_text_rows}
    assert source_text_by_id["phase17f:phase17e:adepta-sororitas:army-of-faith:rule"] == (
        f"wahapedia:{bridge_artifacts['Detachment_abilities'].source_package_id.version}:"
        "Detachment_abilities:000009036:description"
    )
    assert "phase17f:phase17e:adepta-sororitas:chorus-of-condemnation:rule" in metadata_only_ids

    assert len(source_text_rows) == report.source_text_matched_count
    assert len(metadata_only_rows) == report.source_text_missing_count
    assert all(row.source_text_source_id is not None for row in source_text_rows)
    assert all(row.source_text_source_id is None for row in metadata_only_rows)
    assert all(row.ir_clause_count > 0 for row in source_text_rows)
    assert all(row.ir_clause_count == 0 for row in metadata_only_rows)
    assert all(row.unsupported_clause_count == 0 for row in metadata_only_rows)
    assert all(
        classification_source.Phase17IMissingCapabilityFamily.SOURCE_TEXT_NOT_AVAILABLE
        not in row.missing_capability_families
        for row in source_text_rows
    )
    assert all(
        classification_source.Phase17IMissingCapabilityFamily.SOURCE_TEXT_NOT_AVAILABLE
        in row.missing_capability_families
        for row in metadata_only_rows
    )
    (sheathed,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816007"
    ]
    assert sheathed.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert sheathed.rule_ir_hash is not None
    (blood_begets_skulls,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816005"
    ]
    assert blood_begets_skulls.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert blood_begets_skulls.rule_ir_hash == (
        "8477afd53ad9754e1f662fab6407f7aa0e63a1f9e6081f37784c3ffe4c33f730"
    )

    (skulls_beget_blood,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816004"
    ]
    assert skulls_beget_blood.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert skulls_beget_blood.rule_ir_hash == (
        "78f34fe0a7220bea1f16b7190d6879c7e15f93e12d208c184c6329d70ee39970"
    )
    (wrath_undeniable,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816002"
    ]
    assert wrath_undeniable.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert wrath_undeniable.rule_ir_hash == (
        "432609839320500af5714ef183fe2b3f562fd25afd4a2e27df20d6dedb5afd55"
    )
    (onslaught,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816003"
    ]
    assert onslaught.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert onslaught.rule_ir_hash == (
        "b7905db674b31fb7ab48f218106aadaa4ce3ca5af1e49027b06c4c4bfc891a22"
    )

    (fools_flight,) = [
        record
        for record in execution_records
        if record.execution_id
        == "phase17f:phase17e:stratagem:chaos-daemons:blood-legion:000009816006"
    ]
    assert fools_flight.execution_status is Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    assert fools_flight.rule_ir_hash == (
        "4826d02380a2d63ef822b820e6f918d7387145145e62d3c0e0d8083f0a0bfd3c"
    )


def test_phase17i_missing_capability_report_groups_rows_by_family() -> None:
    report = classification_source.phase17i_blocked_row_classification_report()
    summary_by_family = {
        summary.family: summary for summary in report.missing_capability_summaries()
    }

    blocked_counts = Counter(
        record.coverage_kind.value
        for record in execution_source.execution_records()
        if record.execution_status is Phase17FExecutionStatus.BLOCKED_STRUCTURED_SEMANTICS_REQUIRED
    )
    assert summary_by_family["generic_ir_execution_binding"].coverage_kind_counts == blocked_counts
    coverage_kind_by_capability = {
        "stratagem_activation_and_targeting": "detachment_stratagem",
        "stratagem_effect_execution": "detachment_stratagem",
        "enhancement_assignment_effect": "detachment_enhancement",
        "detachment_rule_state": "detachment_rule",
        "army_rule_state": "faction_army_rule",
    }
    for capability, coverage_kind in coverage_kind_by_capability.items():
        assert summary_by_family[capability].coverage_kind_counts == {
            coverage_kind: blocked_counts[coverage_kind]
        }

    assert summary_by_family["source_text_not_available"].coverage_kind_counts == Counter(
        row.coverage_kind.value
        for row in report.classification_rows
        if row.classification_source_kind
        is classification_source.Phase17IClassificationSourceKind.PHASE17F_METADATA_ONLY
    )
    assert summary_by_family["unrepresented_rule_language"].coverage_kind_counts == Counter(
        row.coverage_kind.value
        for row in report.classification_rows
        if row.unsupported_diagnostic_reasons
    )

    by_id = {row.execution_id: row for row in report.classification_rows}
    assert (
        "duration_and_expiry_state"
        in by_id[
            "phase17f:phase17e:adepta-sororitas:champions-of-faith:rule"
        ].missing_capability_families
    )
    assert (
        "faction_resource_ledger"
        in by_id["phase17f:phase17e:drukhari:kabalite-cartel:rule"].missing_capability_families
    )
    assert (
        "stratagem_cost_modifier_runtime"
        in by_id[
            "phase17f:phase17e:enhancement:chaos-knights:lords-of-dread:000010308006"
        ].missing_capability_families
    )

    assert summary_by_family.keys() == {
        family.value
        for row in report.classification_rows
        for family in row.missing_capability_families
    }
    for family, summary in summary_by_family.items():
        member_rows = tuple(
            row for row in report.classification_rows if family in row.missing_capability_families
        )
        assert summary.row_count == len(member_rows)
        assert summary.coverage_kind_counts == Counter(
            row.coverage_kind.value for row in member_rows
        )
        assert summary.example_execution_ids == tuple(
            sorted(row.execution_id for row in member_rows)[:5]
        )


def test_phase17i_existing_template_report_uses_phase17c_template_families() -> None:
    report = classification_source.phase17i_blocked_row_classification_report()
    template_summary_by_family = {
        summary.family: summary for summary in report.existing_template_summaries()
    }
    phase17c_family_values = {family.value for family in RuleTemplateFamily}

    assert set(template_summary_by_family) <= phase17c_family_values
    assert {
        "selected_target_constraint",
        "characteristic_set",
        "keyword_gate",
        "dice_roll_modification",
        "conditional_weapon_ability_grant",
        "characteristic_modification",
        "grant_ability",
    } <= template_summary_by_family.keys()
    for row in report.classification_rows:
        assert set(row.existing_template_families) <= phase17c_family_values
        assert set(row.existing_template_families) == {
            rule_template_by_id(template_id).family.value
            for template_id in row.existing_template_ids
        }
    assert template_summary_by_family.keys() == {
        family for row in report.classification_rows for family in row.existing_template_families
    }
    for family, summary in template_summary_by_family.items():
        member_rows = tuple(
            row for row in report.classification_rows if family in row.existing_template_families
        )
        assert summary.row_count == len(member_rows)
        assert summary.coverage_kind_counts == Counter(
            row.coverage_kind.value for row in member_rows
        )


def test_phase17i_payload_is_deterministic_json_safe_and_round_trips() -> None:
    report = classification_source.phase17i_blocked_row_classification_report()
    payload = report.to_payload()

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    assert " object at 0x" not in encoded
    assert (
        payload["source_payload_checksum_sha256"]
        == classification_source.source_package_identity_payload()["source_payload_checksum_sha256"]
    )
    assert (
        payload["upstream_payload_checksum_sha256"]
        == execution_source.source_package_identity_payload()["source_payload_checksum_sha256"]
    )
    assert (
        classification_source.Phase17IBlockedRowClassificationReport.from_payload(payload) == report
    )

    stale_payload = payload.copy()
    stale_payload["source_payload_checksum_sha256"] = "0" * 64
    with pytest.raises(
        classification_source.Phase17IBlockedRowClassificationError,
        match="payload is stale",
    ):
        classification_source.Phase17IBlockedRowClassificationReport.from_payload(stale_payload)

    drifted_payload = report.to_payload()
    drifted_payload["classification_rows"][0]["rule_name"] = "Drifted Rule Name"
    drifted_payload["source_payload_checksum_sha256"] = _payload_checksum(drifted_payload)
    with pytest.raises(
        classification_source.Phase17IBlockedRowClassificationError,
        match="mismatched rule_name",
    ):
        classification_source.Phase17IBlockedRowClassificationReport.from_payload(drifted_payload)


def test_phase17i_validation_rejects_inconsistent_classification_shapes() -> None:
    report = classification_source.phase17i_blocked_row_classification_report()
    source_text_row = next(
        row
        for row in report.classification_rows
        if row.classification_source_kind
        is classification_source.Phase17IClassificationSourceKind.WAHAPEDIA_BRIDGE_TEXT
    )
    metadata_only_row = next(
        row
        for row in report.classification_rows
        if row.classification_source_kind
        is classification_source.Phase17IClassificationSourceKind.PHASE17F_METADATA_ONLY
    )

    with pytest.raises(
        classification_source.Phase17IBlockedRowClassificationError,
        match="source_text_source_id",
    ):
        replace(source_text_row, source_text_source_id=None)

    missing_without_source_gap = tuple(
        family
        for family in metadata_only_row.missing_capability_families
        if family
        is not classification_source.Phase17IMissingCapabilityFamily.SOURCE_TEXT_NOT_AVAILABLE
    )
    with pytest.raises(
        classification_source.Phase17IBlockedRowClassificationError,
        match="source_text_not_available",
    ):
        replace(
            metadata_only_row,
            missing_capability_families=missing_without_source_gap,
        )

    mismatched_row = replace(
        source_text_row,
        execution_id="phase17f:phase17e:unknown:blocked-row",
    )
    with pytest.raises(
        classification_source.Phase17IBlockedRowClassificationError,
        match="unknown structured-blocked execution row",
    ):
        classification_source.Phase17IBlockedRowClassificationReport(
            classification_rows=(mismatched_row, *report.classification_rows[1:]),
            wahapedia_artifact_hashes=report.wahapedia_artifact_hashes,
        )


__all__: list[str] = []
__all__ += ["Phase17FExecutionStatus", "hashlib"]
