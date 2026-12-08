from __future__ import annotations

import ast
import importlib
from collections.abc import Mapping
from pathlib import Path

import pytest
from tools import generate_faction_content_scaffold

from warhammer40k_core.engine.abilities import (
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.manifest import (
    RuntimeContentModuleFamily,
    RuntimeContentSemanticStatus,
    RuntimeContentSupportStatus,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th import generated_manifest
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
    faction_execution_2026_27,
)

ROOT = Path(__file__).resolve().parents[2]
FACTION_CONTENT_ROOT = ROOT / "src" / "warhammer40k_core" / "engine" / "faction_content"
EDITION_ROOT = FACTION_CONTENT_ROOT / "warhammer_40000_11th"
MAX_FACTION_CONTENT_FILE_LINES = 2000
FORBIDDEN_RUNTIME_IMPORT_TOKENS = (
    "html_sanitizer",
    "rule_compiler",
    "rule_parser",
    "wahapedia",
)
CONTENT_NEUTRAL_MUSTERING_CONSUMERS = (
    ROOT / "src" / "warhammer40k_core" / "engine" / "list_validation.py",
    ROOT / "src" / "warhammer40k_core" / "engine" / "faction_content" / "runtime_evidence.py",
)
EDITION_FACTION_CONTENT_IMPORT_PREFIX = "warhammer40k_core.engine.faction_content.warhammer_40000_"


def test_faction_content_runtime_files_stay_below_line_limit() -> None:
    oversized: list[tuple[str, int]] = []
    for path in sorted(FACTION_CONTENT_ROOT.rglob("*.py")):
        line_count = len(path.read_text(encoding="utf-8").splitlines())
        if line_count > MAX_FACTION_CONTENT_FILE_LINES:
            oversized.append((path.relative_to(ROOT).as_posix(), line_count))

    assert oversized == []


def test_faction_content_runtime_does_not_import_raw_source_or_parser_tooling() -> None:
    offenders: list[tuple[str, str]] = []
    for path in sorted(FACTION_CONTENT_ROOT.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_RUNTIME_IMPORT_TOKENS:
            if token in text:
                offenders.append((path.relative_to(ROOT).as_posix(), token))

    assert offenders == []


def test_generic_mustering_consumers_do_not_import_edition_faction_content() -> None:
    offenders: list[tuple[str, str]] = []
    for path in CONTENT_NEUTRAL_MUSTERING_CONSUMERS:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported_modules: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported_modules.append(node.module)
        offenders.extend(
            (path.relative_to(ROOT).as_posix(), module)
            for module in imported_modules
            if module.startswith(EDITION_FACTION_CONTENT_IMPORT_PREFIX)
        )

    assert offenders == []


def test_generated_faction_runtime_scaffold_is_current() -> None:
    assert generate_faction_content_scaffold.stale_generated_files() == ()


def test_agent_owned_scaffold_check_allows_implemented_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implemented_path = tmp_path / "rule.py"
    implemented_path.write_text(
        "\n".join(
            (
                "from __future__ import annotations",
                "",
                "from warhammer40k_core.engine.faction_content.bundle import "
                "RuntimeContentContribution",
                "",
                'CONTRIBUTION_ID = "implemented:rule"',
                "",
                "",
                "def runtime_contribution() -> RuntimeContentContribution:",
                "    return RuntimeContentContribution(contribution_id=CONTRIBUTION_ID)",
            )
        ),
        encoding="utf-8",
    )
    expected_file = generate_faction_content_scaffold.GeneratedFile(
        path=implemented_path,
        content="placeholder content",
    )

    monkeypatch.setattr(generate_faction_content_scaffold, "expected_generator_owned_files", tuple)
    monkeypatch.setattr(
        generate_faction_content_scaffold,
        "expected_agent_owned_files",
        lambda: (expected_file,),
    )
    monkeypatch.setattr(
        generate_faction_content_scaffold,
        "orphaned_generated_placeholder_files",
        tuple,
    )

    assert generate_faction_content_scaffold.stale_generated_files() == ()


def test_write_expected_files_preserves_implemented_agent_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    implemented_path = tmp_path / "army_rule.py"
    implemented_content = "\n".join(
        (
            "from __future__ import annotations",
            "",
            'CONTRIBUTION_ID = "implemented:army-rule"',
            "",
            "",
            "def runtime_contribution() -> object:",
            "    return CONTRIBUTION_ID",
        )
    )
    placeholder_content = "\n".join(
        (
            generate_faction_content_scaffold.PLACEHOLDER_MARKER,
            'CONTRIBUTION_ID = "placeholder:army-rule"',
            "",
            "",
            "def runtime_contribution() -> object:",
            "    return CONTRIBUTION_ID",
        )
    )
    implemented_path.write_text(implemented_content, encoding="utf-8")
    expected_file = generate_faction_content_scaffold.GeneratedFile(
        path=implemented_path,
        content=placeholder_content,
    )

    monkeypatch.setattr(generate_faction_content_scaffold, "expected_generator_owned_files", tuple)
    monkeypatch.setattr(
        generate_faction_content_scaffold,
        "expected_agent_owned_files",
        lambda: (expected_file,),
    )

    generate_faction_content_scaffold.write_expected_files()
    assert implemented_path.read_text(encoding="utf-8") == implemented_content

    generate_faction_content_scaffold.write_expected_files(force=True)
    assert implemented_path.read_text(encoding="utf-8") == placeholder_content


def test_orphaned_generated_placeholder_files_are_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    orphan_path = tmp_path / "old_generated" / "rule.py"
    orphan_path.parent.mkdir()
    orphan_path.write_text(
        f"{generate_faction_content_scaffold.PLACEHOLDER_MARKER}\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(generate_faction_content_scaffold, "EDITION_ROOT", tmp_path)
    monkeypatch.setattr(generate_faction_content_scaffold, "ROOT", tmp_path)
    monkeypatch.setattr(generate_faction_content_scaffold, "expected_agent_owned_files", tuple)

    assert generate_faction_content_scaffold.orphaned_generated_placeholder_files() == (
        "old_generated/rule.py",
    )


def test_all_generated_factions_have_package_roots() -> None:
    missing: list[str] = []
    for row in faction_detachments_2026_27.faction_rows():
        faction_dir = EDITION_ROOT / generate_faction_content_scaffold.module_name_for_id(
            row.faction_id
        )
        for path in (
            faction_dir / "__init__.py",
            faction_dir / "manifest.py",
            faction_dir / "army_rule.py",
            faction_dir / "detachments" / "__init__.py",
        ):
            if not path.exists():
                missing.append(path.relative_to(ROOT).as_posix())

    assert missing == []


def test_all_generated_detachments_have_required_files() -> None:
    missing: list[str] = []
    for row in faction_detachments_2026_27.detachment_rows():
        faction_module = generate_faction_content_scaffold.module_name_for_id(row.faction_id)
        detachment_module = generate_faction_content_scaffold.module_name_for_id(row.detachment_id)
        detachment_dir = EDITION_ROOT / faction_module / "detachments" / detachment_module
        for filename in (
            "__init__.py",
            "manifest.py",
            "rule.py",
            "enhancements.py",
            "stratagems.py",
        ):
            path = detachment_dir / filename
            if not path.exists():
                missing.append(path.relative_to(ROOT).as_posix())

    assert missing == []


def test_generated_manifest_module_paths_resolve_without_importing_runtime_tree() -> None:
    invalid_rows: list[str] = []
    for row in generated_manifest.generated_runtime_content_rows():
        if row.support_status is not RuntimeContentSupportStatus.SUPPORTED:
            continue
        if row.module_path is None:
            invalid_rows.append(f"{row.content_id}: missing module_path")
            continue
        module_file = _module_path_to_file(row.module_path)
        if not module_file.exists():
            invalid_rows.append(f"{row.content_id}: missing {module_file.relative_to(ROOT)}")
            continue
        export_error = _runtime_module_export_error(module_file)
        if export_error is not None:
            invalid_rows.append(f"{row.content_id}: {export_error}")

    assert invalid_rows == []


@pytest.mark.slow
def test_all_scaffold_modules_export_runtime_contribution() -> None:
    invalid_modules: list[str] = []
    for module_path in generate_faction_content_scaffold.scaffold_runtime_module_paths():
        module = importlib.import_module(module_path)
        factory = getattr(module, "runtime_contribution", None)
        if not callable(factory):
            invalid_modules.append(module_path)
            continue
        contribution = factory()
        if type(contribution) is not RuntimeContentContribution:
            invalid_modules.append(module_path)

    assert invalid_modules == []


@pytest.mark.slow
def test_scaffold_contributions_have_stable_ids_and_placeholders_are_empty() -> None:
    invalid_modules: list[str] = []
    for module_path in generate_faction_content_scaffold.scaffold_runtime_module_paths():
        module = importlib.import_module(module_path)
        contribution = module.runtime_contribution()
        expected_id = generate_faction_content_scaffold.contribution_id_for_module_path(module_path)
        if contribution.contribution_id != expected_id:
            invalid_modules.append(module_path)
            continue
        module_file = Path(module.__file__ or "")
        if generate_faction_content_scaffold.PLACEHOLDER_MARKER not in module_file.read_text(
            encoding="utf-8"
        ):
            continue
        if (
            contribution.ability_records
            or contribution.stratagem_records
            or contribution.ability_handler_bindings
            or contribution.stratagem_handler_bindings
            or contribution.rule_runtime_bindings
            or contribution.event_subscriptions
            or contribution.event_handler_bindings
            or contribution.hook_bindings
            or contribution.battle_formation_hook_bindings
            or contribution.battle_shock_hook_bindings
            or contribution.fall_back_hook_bindings
            or contribution.movement_end_surge_hook_bindings
            or contribution.enhancement_effect_bindings
            or contribution.fight_activation_ability_hook_bindings
            or contribution.phase_end_objective_control_hook_bindings
            or contribution.unit_characteristic_modifier_bindings
            or contribution.hit_roll_modifier_bindings
            or contribution.wound_roll_modifier_bindings
            or contribution.save_option_modifier_bindings
            or contribution.movement_budget_modifier_bindings
            or contribution.objective_control_modifier_bindings
            or contribution.advance_roll_modifier_bindings
            or contribution.charge_roll_modifier_bindings
            or contribution.weapon_profile_modifier_bindings
            or contribution.post_roll_weapon_profile_modifier_bindings
            or contribution.faction_named_handlers
        ):
            invalid_modules.append(module_path)

    assert invalid_modules == []


def test_generated_detachment_manifest_aggregates_agent_owned_rule_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest_module_path = (
        "warhammer40k_core.engine.faction_content.warhammer_40000_11th."
        "orks.detachments.war_horde.manifest"
    )
    rule_module_path = (
        "warhammer40k_core.engine.faction_content.warhammer_40000_11th."
        "orks.detachments.war_horde.rule"
    )
    manifest_module = importlib.import_module(manifest_module_path)
    rule_module = importlib.import_module(rule_module_path)
    sentinel_record = _sentinel_detachment_ability_record()

    def sentinel_runtime_contribution() -> RuntimeContentContribution:
        return RuntimeContentContribution(
            contribution_id="sentinel:war-horde-rule",
            ability_records=(sentinel_record,),
        )

    with monkeypatch.context() as patch:
        patch.setattr(rule_module, "runtime_contribution", sentinel_runtime_contribution)
        manifest_module = importlib.reload(manifest_module)
        contribution = manifest_module.runtime_contribution()

    importlib.reload(manifest_module)

    assert contribution.contribution_id == (
        "warhammer_40000_11th:orks:detachment:war_horde:manifest:scaffold"
    )
    assert contribution.ability_records == (sentinel_record,)


def test_generated_manifest_module_paths_match_scaffold_files() -> None:
    execution_records = faction_execution_2026_27.execution_records()
    records_by_id = {record.execution_id: record for record in execution_records}
    rows_by_content_id = {
        row.content_id: row for row in generated_manifest.generated_runtime_content_rows()
    }

    for faction_row in faction_detachments_2026_27.faction_rows():
        expected_module_path = generate_faction_content_scaffold.current_faction_module_path_for_id(
            faction_row.faction_id
        )
        row = rows_by_content_id[faction_row.faction_id]
        assert row.family is RuntimeContentModuleFamily.FACTION
        assert row.support_status is RuntimeContentSupportStatus.SUPPORTED
        assert row.semantic_status is _expected_semantic_status(
            row.execution_record_ids, records_by_id
        )
        assert row.module_path == expected_module_path
        assert row.source_ids
        assert row.execution_record_ids

    for detachment_row in faction_detachments_2026_27.detachment_rows():
        faction_module = generate_faction_content_scaffold.module_name_for_id(
            detachment_row.faction_id
        )
        detachment_module = generate_faction_content_scaffold.module_name_for_id(
            detachment_row.detachment_id
        )
        expected_module_path = (
            "warhammer40k_core.engine.faction_content.warhammer_40000_11th"
            f".{faction_module}.detachments.{detachment_module}.manifest"
        )
        row = rows_by_content_id[detachment_row.detachment_id]
        assert row.family is RuntimeContentModuleFamily.DETACHMENT
        assert row.support_status is RuntimeContentSupportStatus.SUPPORTED
        assert row.semantic_status is _expected_semantic_status(
            row.execution_record_ids, records_by_id
        )
        assert row.module_path == expected_module_path
        assert row.owner_faction_id == detachment_row.faction_id
        assert row.owner_detachment_id == detachment_row.detachment_id
        assert row.source_ids
        assert row.execution_record_ids

    assert faction_execution_2026_27.execution_records() == execution_records


def test_generated_manifest_covers_every_executable_detachment_subrule() -> None:
    rows_by_identity = {
        (
            row.family,
            row.owner_faction_id,
            row.owner_detachment_id,
            row.content_id,
        ): row
        for row in generated_manifest.generated_runtime_content_rows()
    }
    executable_statuses = {
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_NAMED_HANDLER,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING,
    }
    family_by_coverage_kind = {
        "detachment_enhancement": RuntimeContentModuleFamily.ENHANCEMENT,
        "detachment_stratagem": RuntimeContentModuleFamily.STRATAGEM,
    }

    for record in faction_execution_2026_27.execution_records():
        family = family_by_coverage_kind.get(record.coverage_kind.value)
        if family is None or record.execution_status not in executable_statuses:
            continue
        if record.detachment_id is None or record.rule_id is None:
            raise AssertionError("Executable detachment subrule source identity is incomplete.")
        identity = (
            family,
            record.faction_id,
            record.detachment_id,
            record.rule_id,
        )
        row = rows_by_identity[identity]
        assert row.semantic_status is RuntimeContentSemanticStatus.IMPLEMENTED
        assert record.execution_id in row.execution_record_ids
        assert set(record.source_ids) <= set(row.source_ids)


def test_queue8_execution_and_semantic_coverage_match_the_runtime() -> None:
    from tools.cross_source_semantic_equivalence import (
        _execution_semantic_context,  # pyright: ignore[reportPrivateUsage]
    )
    from tools.generate_ability_support_matrix import runtime_content_semantic_coverage_payload

    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
        manifest as coterie,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.mercurial_host import (  # noqa: E501
        manifest as mercurial,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_coverage_2026_27 as coverage,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_emperors_children_current_coverage as source,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_mercurial_host_ir_support_2026_27 as mercurial_ir,
    )

    archived = coverage.phase17e_archived_coverage_package()
    current = coverage.phase17e_coverage_package()
    historical_rows = {row.descriptor_id: row for row in archived.coverage_rows}
    current_rows = {row.descriptor_id: row for row in current.coverage_rows}
    execution = faction_execution_2026_27.execution_records()
    (faction,) = (
        row
        for row in runtime_content_semantic_coverage_payload()["factions"]
        if row["faction_id"] == source.FACTION_ID
    )
    semantic_by_id = {row["detachment_id"]: row for row in faction["detachments"]}
    for detachment_id, runtime, dp, disposition, archived_disposition in (
        (
            source.MERCURIAL_HOST_ID,
            mercurial.runtime_contribution(),
            2,
            "reconnaissance",
            "reconnaissance",
        ),
        (source.COTERIE_ID, coterie.runtime_contribution(), 3, "priority-assets", "purge-the-foe"),
    ):
        owned = tuple(
            row
            for row in execution
            if row.faction_id == source.FACTION_ID and row.detachment_id == detachment_id
        )
        assert len(owned) == semantic_by_id[detachment_id]["execution_record_count"] == 11
        assert semantic_by_id[detachment_id]["semantic_status"] == "implemented"
        assert all(not row.is_blocked for row in owned)
        bindings: dict[str, set[str]] = {}
        for card in runtime.stratagem_records:
            bindings.setdefault(card.definition.stratagem_id, set()).add(card.record_id)
        assert len(bindings) == 6
        for row in owned:
            historical = historical_rows[row.coverage_descriptor_id]
            active = current_rows[row.coverage_descriptor_id]
            assert (active.source_ids, active.source_pdf_package_id) == (
                historical.source_ids,
                historical.source_pdf_package_id,
            )
            assert (active.detachment_point_cost, active.force_disposition_id) == (dp, disposition)
            assert historical.force_disposition_id == archived_disposition
            if row.coverage_kind is coverage.Phase17ECoverageKind.DETACHMENT_STRATAGEM:
                assert row.rule_id is not None
                assert set(row.runtime_consumer_ids) == bindings[row.rule_id]
            if (
                row.coverage_descriptor_id.removeprefix("phase17e:")
                in mercurial_ir.PASSIVE_ENHANCEMENT_SOURCE_ROW_IDS
            ):
                assert historical.rule_ir_hash is None
                assert active.rule_ir_hash is not None
                assert _execution_semantic_context(row)["points"] in (10, 20)


def test_world_eaters_execution_rows_match_current_runtime_stratagem_sources() -> None:
    import hashlib
    import json
    from dataclasses import replace

    from tools import cross_source_semantic_equivalence
    from tools import generate_ability_support_matrix as matrix

    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.berzerker_warband import (  # noqa: E501
        manifest as warband,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.brazen_engines import (  # noqa: E501
        manifest as brazen,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.butchers_of_khorne import (  # noqa: E501
        manifest as butchers,
    )
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.vessels_of_wrath import (  # noqa: E501
        manifest as vessels,
    )
    from warhammer40k_core.engine.semantic_equivalence import SemanticExecutionStatus
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_coverage_2026_27,
        faction_subrules_2026_27,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_emperors_children_current_coverage as emperors_children,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_brazen_butchers_v995 as pair,
    )
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_faction_pack_2026_09 as source,
    )

    records = faction_execution_2026_27.execution_records()
    current = faction_coverage_2026_27.phase17e_coverage_package()
    current_rows = {row.descriptor_id: row for row in current.coverage_rows}
    current_pdfs = {row.package_id: row for row in current.pdf_records}
    assert current_pdfs[source.SOURCE_PACKAGE_ID].sha256 == source.OFFICIAL_PDF_SHA256
    archived = faction_coverage_2026_27.phase17e_archived_coverage_package()
    archived_pdfs = {row.package_id: row for row in archived.pdf_records}
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        faction_daemons_mono_god_current_coverage as daemons_coverage,
    )

    daemons_pdf = daemons_coverage.september_pdf_record()
    assert current_pdfs == {
        **archived_pdfs,
        source.SOURCE_PACKAGE_ID: current_pdfs[source.SOURCE_PACKAGE_ID],
        daemons_pdf.package_id: daemons_pdf,
    }
    assert source.SOURCE_PACKAGE_ID not in archived_pdfs
    (july_pdf,) = (
        row for row in archived.pdf_records if row.faction_id == source.WORLD_EATERS_FACTION_ID
    )
    (current_scorn,) = (
        row for row in current.coverage_rows if row.rule_id == source.SCORN_THE_WITCH_STRATAGEM_ID
    )
    wrong_version = replace(current_scorn, source_pdf_package_id=july_pdf.package_id)
    with pytest.raises(
        faction_coverage_2026_27.Phase17EFactionCoverageError,
        match=r"September World Eaters source must match its PDF package\.",
    ):
        replace(
            current,
            coverage_rows=tuple(
                wrong_version if row is current_scorn else row for row in current.coverage_rows
            ),
        )
    archived_rows = {row.descriptor_id: row for row in archived.coverage_rows}
    assert {
        archived_rows[descriptor_id].rule_id
        for descriptor_id in archived_rows.keys() - current_rows.keys()
    } == {
        "000009847003",
        "000009847004",
        "000009848003",
        "000009848004",
        "000009848006",
        "000009848007",
    }
    assert {
        current_rows[descriptor_id].rule_id
        for descriptor_id in current_rows.keys() - archived_rows.keys()
    } == {
        source.SCORN_THE_WITCH_STRATAGEM_ID,
        *(
            upgrade.enhancement_id
            for detachment_id in pair.STRATAGEMS_BY_DETACHMENT
            for upgrade in pair.upgrade_definitions(detachment_id)
        ),
        *(card.stratagem_id for cards in pair.STRATAGEMS_BY_DETACHMENT.values() for card in cards),
    }
    current_successor_ids = {
        row.descriptor_id
        for row in archived_rows.values()
        if row.faction_id == emperors_children.FACTION_ID
        and row.detachment_id in emperors_children.DETACHMENT_IDS
    }
    for descriptor_id, row in archived_rows.items():
        if (
            row.faction_id == source.WORLD_EATERS_FACTION_ID
            or descriptor_id in current_successor_ids
        ):
            continue
        current_row = current_rows[descriptor_id]
        if current_row.source_pdf_package_id != daemons_pdf.package_id:
            assert current_row == row
    assert {
        detachment_id: sum(
            binding.detachment_id == detachment_id
            and binding.faction_id == daemons_coverage.FACTION_ID
            and binding.source_pdf_package_id == daemons_pdf.package_id
            and (
                binding.execution_status
                is faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING
            )
            for binding in records
        )
        for detachment_id in ("legion-of-excess", "plague-legion", "scintillating-legion")
    } == {"legion-of-excess": 11, "plague-legion": 11, "scintillating-legion": 11}
    audit = cross_source_semantic_equivalence.cross_source_semantic_audit()
    assert (
        audit.upstream_execution_checksum_sha256
        == (
            faction_execution_2026_27.source_package_identity_payload()[
                "source_payload_checksum_sha256"
            ]
        )
    )
    members = {member.member_id: member.to_payload() for member in audit.members}
    for source_id, text in (
        (
            source.RELENTLESS_RAGE_SOURCE_ID,
            "Friendly World Eaters units' melee attacks have +1 Attack.",
        ),
        (
            f"{source.SOURCE_PACKAGE_ID}:p4:gateways-to-glory",
            "World Eaters Daemon Prince bearer only. The bearer has MOBILE. "
            "Add 1 to the bearer's Charge rolls.",
        ),
    ):
        (audit_member,) = (row for row in audit.members if row.source_text_ids == (source_id,))
        assert audit_member.normalized_text_hash == hashlib.sha256(text.encode()).hexdigest()
    for rule_id, points in (("000008432004", 20), ("000008432005", 20), ("000009847002", 30)):
        (record,) = (
            row for row in records if row.faction_id == "world-eaters" and row.rule_id == rule_id
        )
        member = members[f"runtime-content:{record.execution_id}"]
        expected_context = json.dumps({"points": points}, sort_keys=True, separators=(",", ":"))
        assert (
            member["semantic_context_hash"] == hashlib.sha256(expected_context.encode()).hexdigest()
        )
    for detachment_id, contribution, expected_count in (
        ("berzerker-warband", warband.runtime_contribution(), 11),
        ("vessels-of-wrath", vessels.runtime_contribution(), 6),
        (source.BRAZEN_ENGINES_ID, brazen.runtime_contribution(), 6),
        (source.BUTCHERS_OF_KHORNE_ID, butchers.runtime_contribution(), 6),
    ):
        owned = tuple(
            record
            for record in records
            if record.faction_id == "world-eaters" and record.detachment_id == detachment_id
        )
        assert len(owned) == expected_count
        assert all(
            record.execution_status
            is faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING
            for record in owned
        )
        for record in owned:
            row = current_rows[record.coverage_descriptor_id]
            assert matrix._coverage_row_is_engine_consumed(row)  # pyright: ignore[reportPrivateUsage]
            member = members[f"runtime-content:{record.execution_id}"]
            assert member["execution_status"] == SemanticExecutionStatus.ENGINE_CONSUMED.value
            assert member["runtime_consumer_ids"] == list(record.runtime_consumer_ids)
            if detachment_id in pair.STRATAGEMS_BY_DETACHMENT:
                assert member["equivalence_basis"] == "source_text_unavailable"
                assert member["normalized_text_hash"] is None
        costs = {
            record.definition.stratagem_id: record.definition.command_point_cost
            for record in contribution.stratagem_records
        }
        for record in owned:
            if record.coverage_kind.value != "detachment_stratagem":
                continue
            assert record.rule_id is not None
            context = cross_source_semantic_equivalence._execution_semantic_context(  # pyright: ignore[reportPrivateUsage]
                record
            )
            assert context["command_point_cost"] == costs[record.rule_id]
            if record.rule_id == pair.TRAIL_OF_DESTRUCTION.stratagem_id:
                assert (
                    context["timing"]
                    == "just_after_friendly_unit_selected_to_move:movement:own-turn"
                )
        assert {
            record.rule_id: record.runtime_consumer_ids
            for record in owned
            if record.coverage_kind.value == "detachment_stratagem"
        } == {
            card_id: tuple(
                sorted(
                    record.record_id
                    for record in contribution.stratagem_records
                    if record.definition.stratagem_id == card_id
                )
            )
            for card_id in costs
        }

    current_stratagems = {
        record.rule_id: record for record in records if record.faction_id == "world-eaters"
    }
    apoplectic = current_stratagems[source.APOPLECTIC_FRENZY_STRATAGEM_ID]
    aspire = current_stratagems[source.ASPIRE_TO_INFAMY_STRATAGEM_ID]
    scorn = current_stratagems[source.SCORN_THE_WITCH_STRATAGEM_ID]
    assert apoplectic.timing_descriptor == "just_after_friendly_unit_selected_to_advance:movement"
    assert aspire.rule_category == "epic_deed"
    assert scorn.source_ids == (source.SCORN_THE_WITCH_SOURCE_ID,)
    assert scorn.source_pdf_package_id == source.SOURCE_PACKAGE_ID
    assert members[f"runtime-content:{scorn.execution_id}"]["source_row_ids"] == [
        source.SCORN_THE_WITCH_SOURCE_ID
    ]
    archive = {
        row.stratagem_id: row
        for row in faction_subrules_2026_27.stratagem_rows()
        if row.faction_id == "world-eaters"
    }
    assert archive[source.APOPLECTIC_FRENZY_STRATAGEM_ID].timing_descriptor == (
        "Your turn; Charge phase"
    )
    assert archive[source.ASPIRE_TO_INFAMY_STRATAGEM_ID].category == (
        "Vessels of Wrath - Battle Tactic Stratagem"
    )
    assert {
        row.stratagem_id for row in archive.values() if row.detachment_id == "vessels-of-wrath"
    } == {
        "000009848002",
        "000009848003",
        "000009848004",
        "000009848005",
        "000009848006",
        "000009848007",
    }


def test_selected_detachment_capability_requires_declared_native_consumers() -> None:
    from dataclasses import replace

    from scripts.smoke_berzerkers_opening import _new_session  # pyright: ignore[reportPrivateUsage]

    from warhammer40k_core.adapters.capability_manifest import build_capability_manifest
    from warhammer40k_core.engine.faction_content.runtime import (
        build_runtime_content_bundle_for_armies,
        runtime_content_manifest_for_ruleset,
    )
    from warhammer40k_core.engine.faction_content.runtime_evidence import (
        active_runtime_evidence_inventory,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    session = _new_session()
    state = session.lifecycle.state
    assert state is not None
    config = session.lifecycle.config
    armies = tuple(state.army_definitions)
    bundle = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    manifest = runtime_content_manifest_for_ruleset(
        ruleset_descriptor=config.ruleset_descriptor, config=config
    )
    assert not bundle.activation.selected_enhancement_assignments
    build_capability_manifest(
        config=config, armies=armies, runtime_manifest=manifest, runtime_bundle=bundle
    )
    native_ids = {
        record.execution_id
        for record in bundle.faction_rule_execution_registry.all_records()
        if record.execution_status
        is faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING
    }
    assert len(native_ids) == 17
    assert native_ids <= active_runtime_evidence_inventory(bundle).evidence_ids

    with pytest.raises(GameLifecycleError, match="requires registered consumers"):
        active_runtime_evidence_inventory(replace(bundle, native_catalog_consumer_ids=frozenset()))


def test_generated_manifest_semantic_status_is_source_backed() -> None:
    execution_records = faction_execution_2026_27.execution_records()
    records_by_id = {record.execution_id: record for record in execution_records}
    status_counts = {
        RuntimeContentSemanticStatus.PLACEHOLDER: 0,
        RuntimeContentSemanticStatus.PARTIAL: 0,
        RuntimeContentSemanticStatus.IMPLEMENTED: 0,
    }
    for row in generated_manifest.generated_runtime_content_rows():
        assert row.semantic_status is _expected_semantic_status(
            row.execution_record_ids, records_by_id
        )
        status_counts[row.semantic_status] += 1

    assert status_counts[RuntimeContentSemanticStatus.PARTIAL] > 0
    assert status_counts[RuntimeContentSemanticStatus.IMPLEMENTED] > 0
    assert faction_execution_2026_27.execution_records() == execution_records


def _sentinel_detachment_ability_record() -> AbilityCatalogRecord:
    return AbilityCatalogRecord(
        record_id="record:war-horde-sentinel",
        definition=AbilityDefinition(
            ability_id="ability:war-horde-sentinel",
            name="War Horde Sentinel",
            source_id="source:war-horde-sentinel",
            when_descriptor="test timing",
            effect_descriptor="test effect",
            restrictions_descriptor="test restrictions",
            timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.START_PHASE),
        ),
        source_kind=AbilitySourceKind.DETACHMENT,
        detachment_id="war-horde",
    )


def _expected_semantic_status(
    execution_record_ids: tuple[str, ...],
    records_by_id: Mapping[str, faction_execution_2026_27.Phase17FExecutionRecord],
) -> RuntimeContentSemanticStatus:
    if not execution_record_ids:
        return RuntimeContentSemanticStatus.PLACEHOLDER
    records = tuple(records_by_id[execution_id] for execution_id in execution_record_ids)
    executable_statuses = {
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_NAMED_HANDLER,
        faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_RUNTIME_BINDING,
    }
    executable_count = sum(
        1 for record in records if record.execution_status in executable_statuses
    )
    if executable_count == len(records):
        return RuntimeContentSemanticStatus.IMPLEMENTED
    if executable_count > 0:
        return RuntimeContentSemanticStatus.PARTIAL
    return RuntimeContentSemanticStatus.PLACEHOLDER


def _module_path_to_file(module_path: str) -> Path:
    prefix = "warhammer40k_core."
    if not module_path.startswith(prefix):
        raise AssertionError(f"Runtime module path is outside package: {module_path}")
    return ROOT / "src" / Path(*module_path.split(".")).with_suffix(".py")


def _runtime_module_export_error(path: Path) -> str | None:
    module_ast = ast.parse(path.read_text(encoding="utf-8"))
    if not any(
        isinstance(node, ast.FunctionDef) and node.name == "runtime_contribution"
        for node in module_ast.body
    ):
        return "missing runtime_contribution() export"
    return None
