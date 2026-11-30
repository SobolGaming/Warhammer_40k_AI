from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest
from tools.canonical_json_hash import canonical_json_sha256
from tools.cross_source_semantic_equivalence import cross_source_semantic_audit
from tools.faction_pack_datasheet_review import faction_pack_datasheet_review
from tools.generate_ability_support_matrix import (
    FACTION_SUPPORT_SECTION_TITLES,
    DatasheetSupportRow,
    _faction_support_markdown,  # pyright: ignore[reportPrivateUsage]
    datasheet_support_rows,
    faction_support_markdown_files,
)
from tools.maulerfiend_cross_faction_support import maulerfiend_cross_faction_support

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
)

ROOT = Path(__file__).resolve().parents[2]
FACTION_DOCS_DIR = ROOT / "docs" / "factions"
FACTION_DOCUMENT_FILENAMES = tuple(
    f"{row.faction_id}.md" for row in faction_detachments_2026_27.faction_rows()
)


@pytest.mark.parametrize("filename", FACTION_DOCUMENT_FILENAMES)
def test_generated_faction_documents_are_current(filename: str) -> None:
    generated = _generated_faction_documents()
    committed_filenames = {path.name for path in FACTION_DOCS_DIR.glob("*.md")}

    assert tuple(generated) == FACTION_DOCUMENT_FILENAMES
    assert set(generated) == committed_filenames == set(FACTION_DOCUMENT_FILENAMES)
    assert generated[filename] == (FACTION_DOCS_DIR / filename).read_text(encoding="utf-8")


def test_generated_json_dependency_hashes_ignore_checkout_line_endings(tmp_path: Path) -> None:
    lf_path = tmp_path / "lf.json"
    crlf_path = tmp_path / "crlf.json"
    payload = b'{\n  "rows": [\n    {"id": "source-row"}\n  ]\n}\n'
    lf_path.write_bytes(payload)
    crlf_path.write_bytes(payload.replace(b"\n", b"\r\n"))

    assert canonical_json_sha256(lf_path) == canonical_json_sha256(crlf_path)


@pytest.mark.parametrize("filename", FACTION_DOCUMENT_FILENAMES)
def test_generated_faction_documents_separate_component_evidence_from_game_support(
    filename: str,
) -> None:
    document = _generated_faction_documents()[filename]

    assert "## At a glance" in document
    assert "Implemented / executable" in document
    assert "Partial" in document
    assert "Source-only" in document
    assert "This is not a full-game support claim." in document
    assert "Phase 17O capabilities" in document
    assert "## Datasheet component coverage" in document
    assert "A `blocked_structured_semantics` label means this audit cannot transfer" in document
    assert "source-local named runtime consumer can still provide execution evidence" in document
    assert "Supported detachments" not in document


@pytest.mark.parametrize("filename", FACTION_DOCUMENT_FILENAMES)
def test_generated_faction_documents_share_one_section_structure(filename: str) -> None:
    document = _generated_faction_documents()[filename]
    section_titles = tuple(
        line.removeprefix("## ") for line in document.splitlines() if line.startswith("## ")
    )

    assert section_titles == FACTION_SUPPORT_SECTION_TITLES


def test_chaos_daemons_document_scopes_checked_in_roster_evidence() -> None:
    document = _generated_faction_documents()["chaos-daemons.md"]

    assert "declares 2,000 points in nine units and 39 models" in document
    assert "declared unit prices match the October MFM" in document
    assert "220, 220, and 260 points for the upgraded Bloodcrusher units" in document
    assert "catalog reconciles Nurglings and Seekers" in document
    assert "seven provisional height estimates" in document
    assert "strict mirror regression deploys all 78 models" in document
    assert "Cavalcade of Chaos and Shadow Legion runtime bundles" in document
    assert "does not claim `FULL_GAME_SUPPORTED` or `REPLAY_VERIFIED`" in document

    summary = document.split("### Unit Datasheets\n", 1)[1].split("\n### ", 1)[0]
    nurgle = next(line for line in summary.splitlines() if line.startswith("| Nurgle |"))
    (_, _, all_consumed, *_) = nurgle.split("|")
    assert "Beasts of Nurgle (`000001134`)" in all_consumed
    detailed_row = next(
        line
        for line in document.splitlines()
        if line.startswith("| Beasts of Nurgle (`000001134`)")
    )
    assert "Grotesque Regeneration restores" in detailed_row
    assert "Representative height remains unreviewed" in detailed_row


def test_world_eaters_document_rejects_missing_ability_references() -> None:
    defiler = next(
        row
        for row in datasheet_support_rows()
        if row.faction_id == "world-eaters" and row.datasheet_id == "000004207"
    )
    assert defiler.ability_coverage_row_ids
    with pytest.raises(
        ValueError, match="Datasheet support detail row references unknown ability coverage"
    ):
        _world_eaters_report_without_local_abilities((defiler,))


def test_world_eaters_document_uses_supplied_component_evidence() -> None:
    with_evidence = _generated_faction_documents()["world-eaters.md"]
    without_evidence = _world_eaters_report_without_local_abilities(())

    def catalog_rows(document: str) -> dict[str, str]:
        coverage = document.split("## Datasheet component coverage\n", 1)[1]
        world_eaters = coverage.split("### Exact catalog ability evidence\n", 1)[0]
        khorne = coverage.split("### Khorne\n", 1)[1].split("\n## ", 1)[0]
        rows = [
            line.split(" | ")[0].removeprefix("| ")
            for section in (world_eaters, khorne)
            for line in section.splitlines()
            if line.startswith("| ") and "(`" in line
        ]
        ids = [row.rsplit("(`", 1)[1].removesuffix("`)") for row in rows]
        assert len(ids) == len(set(ids)) == 30
        return dict(zip(ids, rows, strict=True))

    reviewed_ids = {row.datasheet_id for row in faction_pack_datasheet_review("world-eaters").rows}
    assert catalog_rows(with_evidence).keys() == catalog_rows(without_evidence).keys()
    assert catalog_rows(with_evidence).keys() == reviewed_ids
    assert "| Chaos Spawn (`000002633`) |" in without_evidence
    assert "| Defiler (`000004207`) | complete pdf | No component evidence |" in without_evidence
    defiler_binding = (
        "| Defiler (`000004207`) | Blessings of Khorne (`000008428`) | "
        "`faction` | `engine_consumed`"
    )
    assert defiler_binding not in without_evidence
    assert defiler_binding in with_evidence

    roster_and_shared_proofs = {
        "000002633": "To Slake its Rage grants Advance-and-Charge (`engine_consumed`)",
        "000002640": "Firing Deck 2",
        "000002627": "Blood Surge offers a D6+2 move",
        "000002623": "Fire Riders grants the led formation Deep Strike and movement transit",
    }
    for datasheet_id, proof in roster_and_shared_proofs.items():
        row = next(
            line
            for line in with_evidence.splitlines()
            if line.startswith("| ") and f"(`{datasheet_id}`) |" in line
        )
        assert "| No component evidence |" in row
        assert proof in row


def _world_eaters_report_without_local_abilities(
    components: tuple[DatasheetSupportRow, ...],
) -> str:
    faction = next(
        row
        for row in faction_detachments_2026_27.faction_rows()
        if row.faction_id == "world-eaters"
    )
    semantic_audit = cross_source_semantic_audit()
    return _faction_support_markdown(
        faction,
        datasheet_support_rows=components,
        ability_rows_by_id={},
        leader_attachment_evidence_datasheet_ids=frozenset(),
        semantic_audit=semantic_audit,
        maulerfiend_support=maulerfiend_cross_faction_support(
            datasheet_support_rows=(), semantic_audit=semantic_audit
        ),
    )


@cache
def _generated_faction_documents() -> dict[str, str]:
    return faction_support_markdown_files()
