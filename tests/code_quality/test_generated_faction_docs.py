from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import cast

import msgspec
import pytest
from tools.canonical_json_hash import canonical_json_sha256
from tools.cross_source_semantic_equivalence import (
    DEFAULT_SOURCE_JSON_DIR,
    _compile_source_text,  # pyright: ignore[reportPrivateUsage]
    _current_datasheet_ability_source_text,  # pyright: ignore[reportPrivateUsage]
    _load_artifact,  # pyright: ignore[reportPrivateUsage]
    cross_source_semantic_audit,
)
from tools.emperors_children_december_inventory import (
    CAPTURE,
    Observation,
    compare_card,
    observed_cards,
)
from tools.faction_pack_datasheet_review import faction_pack_datasheet_review
from tools.generate_ability_support_matrix import (
    DATASHEET_SUPPORT_CATALOG_ONLY,
    FACTION_SUPPORT_SECTION_TITLES,
    DatasheetSupportRow,
    _chaos_daemons_datasheet_review_groups,  # pyright: ignore[reportPrivateUsage]
    _detachment_rule_support_rows_for_faction,  # pyright: ignore[reportPrivateUsage]
    _faction_support_markdown,  # pyright: ignore[reportPrivateUsage]
    _guide_units,  # pyright: ignore[reportPrivateUsage]
    _world_eaters_detachment_options,  # pyright: ignore[reportPrivateUsage]
    datasheet_support_rows,
    faction_support_markdown_files,
)
from tools.maulerfiend_cross_faction_support import maulerfiend_cross_faction_support

from tests.support.cross_worker_fixture_cache import load_or_build_json_fixture
from warhammer40k_core.engine.ability_coverage import (
    AbilityCoverageSupportStage,
    ability_clause_coverage_rows_for_rule_ir,
    ability_coverage_rows_from_catalog,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_coverage_2026_27,
    faction_detachments_2026_27,
    mfm_2026_10,
    mfm_2026_12,
)

ROOT = Path(__file__).resolve().parents[2]
FACTION_DOCS_DIR = ROOT / "docs" / "factions"
FACTION_DOCUMENT_FILENAMES = tuple(
    f"{row.faction_id}.md" for row in faction_detachments_2026_27.faction_rows()
)


@pytest.mark.parametrize("filename", FACTION_DOCUMENT_FILENAMES)
def test_generated_faction_documents_are_current(
    filename: str, generated_faction_documents: dict[str, str]
) -> None:
    generated = generated_faction_documents
    _check_december_defensive_rows(filename, generated)
    _check_reactive_moves(filename, generated)
    _check_weapon_grants(filename, generated)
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
    generated_faction_documents: dict[str, str],
) -> None:
    document = generated_faction_documents[filename]

    assert "## At a glance" in document
    assert "Partial" in document
    assert "| Content | Supported | Partial | Missing |" in document
    if filename == "chaos-daemons.md":
        assert "Full-game support remains unverified" in document
        assert "capability_manifest" in document
        return
    if filename != "world-eaters.md":
        assert "capability_manifest" in document
        assert "Earlier tests" in document
        assert "Current source package:" not in re.sub(r"<!--.*?-->", "", document)
        assert "July 22, 2026" not in document
        assert "Faction Pack Review" not in document
        assert "<details>" not in document
        if filename == "emperors-children.md":
            _verify_december_ec_support(document)
        return
    assert "**Supported**" in document
    assert "**Missing**" in document
    assert "This is not a full-game support claim." in document
    assert "Phase 17O capabilities" in document
    assert "<summary>Datasheet component coverage</summary>" in document
    assert "A `blocked_structured_semantics` label means this audit cannot transfer" in document
    assert "source-local named runtime consumer can still provide execution evidence" in document
    assert "Supported detachments" not in document


def _verify_december_exact_inventory_and_costs() -> None:
    cards = observed_cards()
    assert len(cards) == 4
    assert sum(len(c.enhancement_names) for c in cards.values()) == 16
    costs = {name: cost for card in cards.values() for name, cost in card.stratagem_costs}
    assert len(costs) == 24
    assert {name: cp for name, cp in costs.items() if cp != 1} == {
        "CUT DOWN THE WEAK": 2,
        "DEATH ECSTASY": 2,
        "DARK APPARITIONS": 2,
        "VIOLENT CRESCENDO": 2,
    }
    assert costs["ON TO THE NEXT"] == 1
    assert "ONTO THE NEXT" not in costs


def _verify_december_carnival_owner_and_capture_drift() -> None:
    raw = json.loads((ROOT / CAPTURE).read_bytes())
    (page,) = (
        msgspec.convert(entry, type=Observation)
        for entry in raw["observations"]
        if entry["operative_start"] == "Carnival of Excess"
    )
    faction = mfm_2026_12.source_package().faction_by_id("emperors-children")
    (row,) = (d for d in faction.detachments if d.detachment_id == "carnival-of-excess")
    assert compare_card(page, row) == observed_cards()["carnival-of-excess"]
    with pytest.raises(ValueError, match="owner or identity"):
        compare_card(
            msgspec.structs.replace(
                page, source_url=page.source_url.replace("legions-of-excess", "emperors-children")
            ),
            row,
        )
    with pytest.raises(ValueError, match="transcription"):
        compare_card(msgspec.structs.replace(page, captured_text=page.captured_text[:-1]), row)
    with pytest.raises(ValueError, match="DP or disposition"):
        compare_card(page, replace(row, detachment_point_cost=2))
    cheaper = replace(row.enhancements[0], points=5)
    with pytest.raises(ValueError, match="enhancement"):
        compare_card(page, replace(row, enhancements=(cheaper, *row.enhancements[1:])))


def _verify_december_ec_support(document: str) -> None:
    # Keep the evidence checks independent of the short, public guide.
    faction = next(
        f for f in faction_detachments_2026_27.faction_rows() if f.faction_id == "emperors-children"
    )
    semantic = cross_source_semantic_audit()
    components = datasheet_support_rows()
    evidence = _faction_support_markdown(
        faction,
        audit=True,
        datasheet_support_rows=tuple(r for r in components if r.faction_id == faction.faction_id),
        ability_rows_by_id={},
        leader_attachment_evidence_datasheet_ids=frozenset(),
        semantic_audit=semantic,
        maulerfiend_support=maulerfiend_cross_faction_support(
            datasheet_support_rows=components, semantic_audit=semantic
        ),
    )
    assert (
        tuple(line[3:] for line in evidence.splitlines() if line.startswith("## "))
        == FACTION_SUPPORT_SECTION_TITLES
    )
    assert "65 exact source rows" in evidence
    assert "ec_detachments_v1008_2026_12_14.ax.json" in evidence
    assert "Frenzied Host | Yes | Physical PDF page 3 | `reconnaissance`" in evidence
    assert "exclusive HOST" not in evidence
    assert evidence.count("Implemented (v1008 opt-in)") == 2
    _verify_december_exact_inventory_and_costs()
    _verify_december_carnival_owner_and_capture_drift()
    matrix = (ROOT / "docs/ABILITY_SUPPORT_MATRIX_V2.md").read_text(encoding="utf-8")
    assert "Emperor's Children | 10 | 8 | 0 | 2 | 65 |" in matrix
    rules = {
        row.detachment_id: row
        for row in _detachment_rule_support_rows_for_faction("emperors-children")
    }
    assert {key for key, row in rules.items() if row.documentation == "December v1008 opt-in"} == {
        "peerless-bladesmen",
        "rapid-evisceration",
        "elegant-brutes",
        "frenzied-host",
    }
    host = rules["frenzied-host"]
    assert "Sustained Hits 1 to Battleline models' attacks until turn end" in host.engine
    assert "selected to Advance or Fall Back" in host.engine
    assert "No new HOST restriction" in host.notes
    assert "Terminators +1 to charge rolls after setup" in rules["elegant-brutes"].engine
    assert "| [Unit datasheets](#unit-datasheets) | 15 | 3 | 5 |" in document
    assert (
        "| Chaos Rhino<br>Chaos Spawn<br>Maulerfiend<br>Defiler | None | "
        "Chaos Land Raider<br>Heldrake |" in document
    )
    assert "Exhaust and launcher positions are unmodeled." in document
    assert "| Fiends<br>Seekers<br>Shalaxi Helbane |" in document
    assert "| [Detachments](#detachments) | 8 | 0 | 2 |" in document
    assert "| [Detachment rules](#detachment-rules) | 9 | 0 | 2 |" in document
    assert "| [Enhancements](#enhancements) | 22 | 0 | 12 |" in document
    assert "| [Stratagems](#stratagems) | 34 | 0 | 17 |" in document
    assert "emperor_s_children-o6qrh1sdv7-x6x4lzlllh.pdf" in document
    assert "ec-additional-detachments.json" in document
    assert "MFM v1.7" in document
    assert "v1008 opt-in" in document
    assert "Sensational Performance<br>Master of the Pageant" in document
    for key in (
        "carnival-of-excess",
        "peerless-bladesmen",
        "rapid-evisceration",
        "slaaneshs-chosen",
    ):
        owner = "legions-of-excess" if key == "carnival-of-excess" else "emperors-children"
        assert f"https://www.40k.app/1008/factions/{owner}/detachments/{key})" in document
    assert "emperors-children/detachments/carnival-of-excess" not in document
    assert "ON TO THE NEXT<br>" in document
    assert "provisional kit geometry" in document
    assert "slaaneshs-chosen) | 1 | purge-the-foe |" in document
    assert "| Rapid Evisceration | Mechanised Murder | None | None |" in document
    assert "| Frenzied Host | Frantic Focus | None | None |" in document
    assert "| Elegant Brutes | Eager to Kill | None | None |" in document
    for title, count in (("Enhancements", 2), ("Stratagems", 3)):
        section = document.split(f"## {title}\n", 1)[1].split("\n##", 1)[0]
        by_name = {row[0]: row[1:] for row in _table_rows(section)[1:]}
        for name in ("Frenzied Host", "Elegant Brutes"):
            supported, partial, missing = by_name[name]
            assert len(_item_names([supported])) == count
            assert partial == missing == "None"
        for card in observed_cards().values():
            supported, partial, missing = by_name[card.label]
            choices = (
                card.enhancement_names
                if title == "Enhancements"
                else tuple(n for n, _ in card.stratagem_costs)
            )
            assert sorted(_item_names([supported, missing])) == sorted(choices)
            assert partial == "None"
            if card.label == "Peerless Bladesmen":
                assert missing == "None"
            elif card.label == "Rapid Evisceration" and title == "Stratagems":
                assert supported == "CEASELESS ONSLAUGHT"
            else:
                assert supported == "None"


@pytest.mark.parametrize("filename", FACTION_DOCUMENT_FILENAMES)
def test_generated_faction_documents_share_one_section_structure(
    filename: str, generated_faction_documents: dict[str, str]
) -> None:
    document = generated_faction_documents[filename]
    section_titles = tuple(
        line.removeprefix("## ") for line in document.splitlines() if line.startswith("## ")
    )

    expected: tuple[str, ...] = (
        "At a glance",
        "Source",
        "Detachments",
        "Detachment rules",
        "Enhancements",
        "Stratagems",
        "Unit datasheets",
    )
    if filename == "aeldari.md":
        assert "| [Detachment rules](#detachment-rules) | 4 | 0 | 13 |" in document
        assert "| Twilight Flickers | Dance of Distortion | None | None |" in document
        assert "Relentless Raiders<br>Veterans of the Void" in document
        assert "Veterans of the Void<br>Yriel's Own" in document
        component = next(r for r in datasheet_support_rows() if r.faction_id == "aeldari")
        with pytest.raises(ValueError, match="identity drifted"):
            _guide_units("aeldari", (replace(component, datasheet_name="Drifted"),))
    if filename in {"chaos-daemons.md", "world-eaters.md", "emperors-children.md"}:
        expected = (*expected[:2], "Playing the December lists", *expected[2:])
    assert section_titles == expected
    if filename in {"chaos-daemons.md", "world-eaters.md"}:
        return
    faction_id = filename.removesuffix(".md")
    rules = _detachment_rule_support_rows_for_faction(faction_id)
    detachments = _table_rows(document.split("## Detachments\n", 1)[1].split("\n## ", 1)[0])
    for cell, status in zip(detachments[1], ("Full", "Partial", "None"), strict=True):
        assert sorted(_item_names([cell])) == sorted(
            r.detachment for r in rules if r.overall == status
        )
    source = document.split("## Source\n", 1)[1].split("\n## ", 1)[0]
    if filename.removesuffix(".md") in {
        "adeptus-custodes",
        "black-templars",
        "blood-angels",
        "dark-angels",
        "deathwatch",
        "orks",
        "space-marines",
        "space-wolves",
    }:
        assert "en-gb/downloads/warhammer-40000/" in source
        assert "has not been verified" in source
    else:
        assert "https://assets.warhammer-community.com/eng_09-12_" in source
        assert ".pdf)" in source
    overview = _table_rows(document.split("## Source", 1)[0])[1:]
    assert len(overview) == 5
    for title, (link, *counts) in zip(expected[-5:], overview, strict=True):
        assert link == f"[{title}](#{title.lower().replace(' ', '-')})"
        section = document.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
        rows = _table_rows(section)
        if not rows:
            assert title in {"Enhancements", "Stratagems"}
            assert filename in {
                "black-templars.md",
                "blood-angels.md",
                "dark-angels.md",
                "deathwatch.md",
                "space-wolves.md",
            }
            assert counts == ["—"] * 3
            assert "No reviewed inventory" in section
            continue
        assert rows[0][-3:] == ["Supported", "Partial", "Missing"]
        actual = [len(_item_names([row[index] for row in rows[1:]])) for index in (-3, -2, -1)]
        assert actual == list(map(int, counts))
        if title == "Unit datasheets":
            review = faction_pack_datasheet_review(filename.removesuffix(".md"))
            if faction_id not in {"emperors-children", "aeldari"}:
                names = _item_names([cell for row in rows[1:] for cell in row[-3:]])
                assert sorted(names) == sorted(r.datasheet_name for r in review.rows)
                partials = _item_names([row[-2] for row in rows[1:]])
                assert sorted(partials) == sorted(
                    {
                        "orks": ["Rukkatrukk Squigbuggy"],
                        "adeptus-mechanicus": ["Corpuscarii Electro-priests"],
                        "tyranids": ["Barbgaunts"],
                        "chaos-space-marines": ["Defiler", "Maulerfiend"],
                        "thousand-sons": ["Defiler", "Maulerfiend"],
                        "death-guard": ["Defiler"],
                    }.get(faction_id, [])
                )
            assert sum(actual) == len(review.rows)


def test_chaos_daemons_document_scopes_checked_in_roster_evidence(
    generated_faction_documents: dict[str, str],
) -> None:
    document = generated_faction_documents["chaos-daemons.md"]
    visible = re.sub(r"<!--.*?-->", "", document, flags=re.DOTALL)
    assert "Current source package:" not in visible

    assert (
        "## Source\n\n[Chaos Daemons faction pack v1.3, 9 December 2026]"
        "(https://assets.warhammer-community.com/eng_09-12_warhammer_40000_faction_pack_"
        "chaos_daemons-rvibmnb3g1-t9nu1ouxda.pdf)" in visible
    )
    assert "App data v1008 and December MFM v1.7" in document
    assert "1,995 points" in document
    assert "1,990 points" in document
    assert "Skullmaster uses 68 mm" in document
    assert "40 mm" in document
    assert "Raised Icons have no separate height adjustment" in document
    assert "July" not in document
    assert "Unit Datasheet Source Treatments" not in document
    assert "Earlier rule tests" in document
    assert "Infected Outbreak" in document
    assert "applies Penumbral Puppetry automatically" in document
    assert "Earlier rule tests are historical evidence" in visible
    # Phase 17E still audits the promoted package independently of the gameplay baseline.
    (source,) = (
        row
        for row in faction_coverage_2026_27.faction_pdf_records()
        if row.faction_id == "chaos-daemons"
    )
    marker = (
        f"<!-- Phase 17E coverage | Current source package: `{source.package_id}` "
        f"| PDF: `{source.pdf_filename}` -->"
    )
    assert document.count(marker) == 1
    assert source.package_id not in visible
    assert source.pdf_filename not in visible
    assert "Fire Overwatch" in document
    assert "A Bilesword kill cannot" in document
    assert "provisional 105 mm height estimate" in document
    assert "the bearer to hit the selected Infantry unit" in document
    assert "The detachment rating covers stock builds" in document
    assert "Epidemius \u2014 Tally of Pestilence" not in document
    assert "This is a rules interpretation." in document
    assert "Harmonic Alignment" in document
    assert "Discordant Disruption" in document
    assert "Rotigus can select" in document
    assert "Rotigus \u2014 Virulent Blessing" not in document
    assert (
        "Thralls of the First Prince<br>Keywords<br>First Prince of Chaos | None | None" in document
    )
    assert "triggers Prince of Darkness" in document
    assert "Prince of Darkness outside the Shooting phase" not in document
    assert "First Prince of Chaos still needs" not in document
    assert "| [Detachments](#detachments) | 9 | 0 | 0 |" in document
    assert "| [Detachment rules](#detachment-rules) | 13 | 0 | 0 |" in document
    assert "| [Enhancements](#enhancements) | 29 | 0 | 0 |" in document
    assert "| [Stratagems](#stratagems) | 46 | 0 | 0 |" in document
    assert "| [Unit datasheets](#unit-datasheets) | 52 | 1 | 0 |" in document
    assert "Altered Reality can change one of its own" in visible
    assert "Seed the Garden of Nurgle" in visible
    assert "Beast Handler" in visible
    assert "Heroic Intervention" in visible
    assert "Delightful Agonies" in visible
    assert "first destruction" in visible
    assert "Formless Horror" in visible
    assert "Mischief and Confusion" in visible
    assert "Fluxmaster — Altered Reality" not in visible
    assert "Horticulous Slimux — Seed the Garden of Nurgle" not in visible
    reviews = {r.datasheet_id: r for g in _chaos_daemons_datasheet_review_groups() for r in g.rows}
    reviewed_abilities = {
        "000001119": "000001119:sorcerous-barrages",
        "000001647": "000001647:horrible-fascination",
        "000002583": "000002583:exploding-horrors",
        "000004100": "000004100:hysterical-frenzy",
    }
    catalog, _ = mfm_2026_12.roster_catalog("monster-mash")
    abilities = ability_coverage_rows_from_catalog(
        catalog=catalog, datasheet_ids=tuple(reviewed_abilities)
    )
    for sheet_id, ability_id in reviewed_abilities.items():
        assert reviews[sheet_id].ir_coverage == "All consumed"
        sheet_rows = [entry for entry in abilities if entry.datasheet_id == sheet_id]
        assert sum(entry.ability_id == ability_id for entry in sheet_rows) == 1
        assert all(
            entry.support_stage is AbilityCoverageSupportStage.ENGINE_CONSUMED
            and entry.runtime_consumer_ids
            for entry in sheet_rows
        )
    beast = reviews["000001134"]
    assert "Grotesque Regeneration restores" in beast.supported_semantics
    assert "Representative height remains unreviewed" in beast.catalog_blockers
    snapshot = document.split("## Unit datasheets\n", 1)[1]
    groups = [row.split("|")[1:-1] for row in snapshot.splitlines() if row.startswith("| ")][2:]
    (nurgle,) = (row for row in groups if row[0].strip() == "Nurgle")
    assert "Beasts of Nurgle" in nurgle[1]
    assert "Plaguebearers" in nurgle[1]
    assert "Rotigus" in nurgle[1]
    for allegiance, unit in (
        ("Nurgle", "Epidemius"),
        ("Nurgle", "Horticulous Slimux"),
        ("Slaanesh", "Infernal Enrapturess"),
        ("Slaanesh", "Syll'esske"),
        ("Nurgle", "Great Unclean One"),
        ("Tzeentch", "Changecaster"),
        ("Tzeentch", "Fluxmaster"),
        ("Tzeentch", "The Changeling"),
        ("Undivided", "Daemon Prince of Chaos"),
    ):
        (row,) = (g for g in groups if g[0].strip() == allegiance)
        assert unit in row[1].strip().split("<br>")
        assert unit not in row[2].strip().split("<br>")
    assert "Nurglings" in nurgle[1]
    assert "Sloppity Bilepiper" in nurgle[1]
    (slaanesh,) = (row for row in groups if row[0].strip() == "Slaanesh")
    assert "Daemonettes" in slaanesh[1]
    (tzeentch,) = (row for row in groups if row[0].strip() == "Tzeentch")
    assert "Exalted Flamer" in tzeentch[1]
    for row, pair in (
        (tzeentch, ("Blue Horrors", "The Blue Scribes")),
        (slaanesh, ("Contorted Epitome", "Tormentbringer")),
    ):
        assert row[2].strip() == "None"
        assert set(pair) <= set(row[1].strip().split("<br>"))
    assert "closest legal position on a supported surface" in visible
    assert "strike and sweep profiles" in visible
    assert "focused Infernal Gaze" in visible
    assert "can each lead Blue Horrors or Pink Horrors" in visible
    assert "outside the shared roster catalog" in visible
    assert nurgle[2].strip() == "Feculent Gnarlmaw"
    assert "follows v1008 over pack page 78" in visible
    assert "greater control at the end of a phase" in visible
    assert "catalog warning remains open" not in visible
    for allegiance, name in (("Khorne", "Bloodthirster"), ("Tzeentch", "Lord of Change")):
        (group,) = (row for row in groups if row[0].strip() == allegiance)
        assert name in group[1]
    names = [
        name.upper()
        for row in groups
        for cell in row[1:]
        if cell.strip() != "None"
        for name in cell.strip().split("<br>")
    ]
    (faction,) = (
        f for f in mfm_2026_12.source_package().factions if f.faction_id == "chaos-daemons"
    )
    assert sorted(names) == sorted(unit.name for unit in faction.units)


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


def test_world_eaters_document_keeps_catalog_only_datasheets_missing() -> None:
    component = next(
        row
        for row in datasheet_support_rows()
        if row.faction_id == "world-eaters" and row.datasheet_id == "000004207"
    )
    terminators = replace(
        component,
        datasheet_id="000002629",
        datasheet_name="Chaos Terminators",
        overall=DATASHEET_SUPPORT_CATALOG_ONLY,
        ability_coverage_row_ids=(),
    )
    document = _world_eaters_report_without_local_abilities((terminators,))

    detail = next(row for row in _table_rows(document) if row[0] == "Chaos Terminators")
    assert detail == [
        "Chaos Terminators",
        "Rules update",
        "Missing",
        "None",
        "Bloody Fury (compiled IR, execution unverified)",
        "Stock kit and printed swaps admitted with provisional geometry.",
    ]
    snapshot = document.split("## Unit datasheets\n", 1)[1].split("<details>", 1)[0]
    _, _, _, partial, missing = _table_rows(snapshot)[1]
    assert "Chaos Terminators" in _item_names([missing])
    assert "Chaos Terminators" not in _item_names([partial])


def test_world_eaters_document_uses_supplied_component_evidence(
    generated_faction_documents: dict[str, str],
) -> None:
    with_evidence = generated_faction_documents["world-eaters.md"]
    without_evidence = _world_eaters_report_without_local_abilities(())

    def catalog_rows(document: str) -> dict[str, list[str]]:
        coverage = document.split("<summary>Datasheet component coverage</summary>", 1)[1].split(
            "</details>", 1
        )[0]
        return {
            name: [source, readiness, supported, gaps, catalog]
            for name, source, readiness, supported, gaps, catalog in _table_rows(coverage)
            if name != "Datasheet"
        }

    with_catalog = catalog_rows(with_evidence)
    without_catalog = catalog_rows(without_evidence)
    review = faction_pack_datasheet_review("world-eaters")
    assert len(with_catalog) == 30
    assert (
        with_catalog.keys() == without_catalog.keys() == {row.datasheet_name for row in review.rows}
    )
    assert "Structured; interaction gaps" in with_catalog["Defiler"][-1]
    assert without_catalog["Defiler"][-1] == "No exact World Eaters catalog component evidence."
    assert "Deadly Demise" in with_catalog["Defiler"][2]
    assert "Deadly Demise" not in without_catalog["Defiler"][2]

    for name, proof in {
        "Chaos Rhino": "Firing Deck 2",
        "Khorne Berzerkers": "Blood Surge offers a D6+2 move",
        "Lord Invocatus": "Fire Riders grants the led formation Deep Strike and movement transit",
    }.items():
        _, readiness, supported, _, catalog = with_catalog[name]
        assert readiness == "Provisional native execution"
        assert proof in supported
        assert "Admitted for the v995 loadout" in catalog

    assert with_catalog["Chaos Spawn"][1:] == [
        "Partial",
        "To Slake its Rage (Advance-and-Charge)",
        "Full source and interaction review remains open.",
        "No exact World Eaters catalog component evidence.",
    ]
    assert with_catalog["Master of Executions"] == without_catalog["Master of Executions"]
    _, readiness, supported, gaps, catalog = with_catalog["Skarbrand"]
    assert readiness == "Partial"
    assert "Murderlust (Advance-and-Charge)" in supported
    assert "Rage Embodied adds one melee Attack" in supported
    assert "separate damaged +2 and exact replay" in supported
    assert "Rage Embodied" not in gaps
    assert "December Khorne Daemonkin opt-in muster" in catalog
    assert "Blood Tithe remains unverified" in catalog
    _, readiness, supported, gaps, catalog = with_catalog["Helbrute"]
    assert readiness == "Partial"
    assert "Devoted to Destruction adds two attacks" in supported
    assert "retained Fight after accepting Total Carnage" in supported
    assert gaps == "Frenzy (execution unverified)"
    assert "December Warband stock and melee swaps" in catalog
    assert not re.search(r"\b\d{9}\b", with_evidence)


def test_world_eaters_document_credits_only_consumed_split_clauses(
    generated_faction_documents: dict[str, str],
) -> None:
    artifact = _load_artifact(source_json_dir=DEFAULT_SOURCE_JSON_DIR, table="Datasheets_abilities")
    ability_ids = {"000002626:3", "000002626:4"}
    stages: dict[str, tuple[AbilityCoverageSupportStage, ...]] = {}
    for row in artifact.rows:
        if row.source_row_id not in ability_ids:
            continue
        source_text = _current_datasheet_ability_source_text(row)
        rule_ir, _ = _compile_source_text(
            member_id=f"datasheet-ability:{row.source_row_id}",
            source_text=source_text,
            source_row_id=row.source_row_id,
        )
        name = row.runtime_fields_payload()["name"]
        stages[name] = tuple(
            clause.support_stage
            for clause in ability_clause_coverage_rows_for_rule_ir(
                source_ability_id=row.stable_source_id(), ability_name=name, rule_ir=rule_ir
            )
        )
    assert stages == {
        "A Worthy Skull": (
            AbilityCoverageSupportStage.ENGINE_CONSUMED,
            AbilityCoverageSupportStage.IR_COMPILED_UNSUPPORTED,
        ),
        "Forwards, for Blood!": (AbilityCoverageSupportStage.IR_COMPILED_UNSUPPORTED,),
    }

    document = generated_faction_documents["world-eaters.md"]
    detail = next(row for row in _table_rows(document) if row[0] == "Master of Executions")
    assert detail[2:] == [
        "Partial",
        "A Worthy Skull (shared melee Hit and Wound rerolls against CHARACTER units)",
        "Forwards, for Blood! (execution unverified)<br>A Worthy Skull (1 CP effect unverified)",
        "No exact World Eaters catalog component evidence.",
    ]


def test_world_eaters_snapshot_matches_the_reviewed_inventory(
    generated_faction_documents: dict[str, str],
) -> None:
    document = generated_faction_documents["world-eaters.md"]
    snapshot = document.split("## Playing the December lists\n", 1)[1].split("<details>", 1)[0]
    sections = dict(section.split("\n", 1) for section in snapshot.split("\n## ")[1:])
    assert tuple(sections) == (
        "Detachments",
        "Detachment rules",
        "Enhancements",
        "Stratagems",
        "Unit datasheets",
    )

    detachments = {
        row.detachment_id: row.name
        for row in faction_detachments_2026_27.detachment_rows()
        if row.faction_id == "world-eaters"
    }
    overview = _table_rows(sections["Detachments"])
    assert overview[0] == ["Supported", "Partial", "Missing"]
    assert len(overview) == 2
    assert len(detachments) == 8
    assert set(_item_names(overview[1])) == set(detachments.values())
    assert overview[1][:2] == [
        "Berzerker Warband<br>Brazen Engines<br>Butchers of Khorne<br>Goretrack Onslaught"
        "<br>Possessed Slaughterband<br>Vessels of Wrath",
        "Cult of Blood",
    ]

    def by_detachment(section: str) -> dict[str, list[str]]:
        rows = _table_rows(sections[section])
        assert rows[0] == ["Detachment", "Supported", "Partial", "Missing"]
        assert [row[0] for row in rows[1:]] == sorted(detachments.values())
        return {name: statuses for name, *statuses in rows[1:]}

    assert "| [Detachments](#detachments) | 6 | 1 | 1 |" in document
    assert "Vehicle Zerkers (1,990 points)" in document
    assert "six-inch gap is too close to certify" in document
    rules = by_detachment("Detachment rules")
    assert rules["Cult of Blood"] == ["None", "Keywords<br>Idols of Khorne", "None"]
    assert rules["Berzerker Warband"] == ["Relentless Rage", "None", "None"]
    assert rules["Brazen Engines"] == ["Rampaging Terrors", "None", "None"]
    assert rules["Butchers of Khorne"] == ["Adamantine Avalanche", "None", "None"]
    assert rules["Goretrack Onslaught"] == ["Rush to the Fray", "None", "None"]
    assert rules["Possessed Slaughterband"] == ["Brazen Fury", "None", "None"]
    assert rules["Vessels of Wrath"] == ["Wrath of Khorne", "None", "None"]
    assert rules["Khorne Daemonkin"] == ["None", "None", "Restrictions<br>Blood Tithe"]

    enhancements = by_detachment("Enhancements")
    assert enhancements["Berzerker Warband"] == [
        "Battle-lust<br>Berzerker Glaive<br>Favoured of Khorne<br>Helm of Brazen Ire",
        "None",
        "None",
    ]
    assert enhancements["Brazen Engines"] == [
        "Murder-forged Entity (Upgrade)<br>Talons of Butchery (Upgrade)",
        "None",
        "None",
    ]
    assert enhancements["Butchers of Khorne"] == [
        "Gore-stained Veterans (Upgrade)<br>Sanctified in Slaughter (Upgrade)",
        "None",
        "None",
    ]
    points = mfm_2026_10.faction_record("world-eaters")
    assert sum(len(_item_names(statuses)) for statuses in enhancements.values()) == 26
    for detachment in points.detachments:
        assert sorted(_item_names(enhancements[detachments[detachment.detachment_id]])) == sorted(
            row.name for row in detachment.enhancements
        )

    stratagems = by_detachment("Stratagems")
    assert sum(len(_item_names(statuses)) for statuses in stratagems.values()) == 39
    assert stratagems["Vessels of Wrath"] == [
        "Aspire to Infamy<br>Punish the Craven<br>Scorn the Witch",
        "None",
        "None",
    ]
    assert stratagems["Berzerker Warband"] == [
        "Apoplectic Frenzy<br>Berzerker's Wrath<br>Blood Offering<br>Frenzied Resilience"
        "<br>Hack and Slash<br>Skulls for the Skull Throne!",
        "None",
        "None",
    ]
    assert stratagems["Brazen Engines"] == [
        "Apoplectic Clarity<br>Goaded to Fury<br>Trail of Destruction",
        "None",
        "None",
    ]
    assert stratagems["Butchers of Khorne"] == [
        "A Trophy for the Throne<br>Focused Ferocity<br>Wrath Beyond Reason",
        "None",
        "None",
    ]
    reprinted = {"Brazen Engines", "Butchers of Khorne", "Vessels of Wrath"}
    for name in set(stratagems) - reprinted:
        assert {item.casefold() for item in _item_names(stratagems[name])} == {
            row.rule_name.casefold()
            for row in faction_coverage_2026_27.coverage_rows()
            if row.faction_id == "world-eaters"
            and row.detachment_name == name
            and row.coverage_kind
            is faction_coverage_2026_27.Phase17ECoverageKind.DETACHMENT_STRATAGEM
        }

    datasheets = _table_rows(sections["Unit datasheets"])
    assert datasheets[0] == [
        "Group",
        "All listed clauses consumed",
        "Provisional native execution",
        "Partial",
        "Missing",
    ]
    assert len(datasheets) == 3
    names = [name for row in datasheets[1:] for name in _item_names(row[1:])]
    assert len(names) == len(set(names)) == 30
    assert set(names) == {
        row.datasheet_name for row in faction_pack_datasheet_review("world-eaters").rows
    }
    assert len(_item_names([datasheets[1][2]])) == 11
    assert "Master of Executions" in _item_names([datasheets[1][3]])
    assert "Master of Executions" not in _item_names([datasheets[1][4]])
    assert {"Chaos Land Raider", "Khorne Lord of Skulls", "Maulerfiend"} <= set(
        _item_names([datasheets[1][3]])
    )

    details = document.split("<summary>Detachment rule evidence</summary>", 1)[1].split(
        "</details>", 1
    )[0]
    rule_rows = _table_rows(details)
    assert rule_rows[0] == [
        "Detachment",
        "Rule status",
        "Runtime evidence",
        "Focused tests",
        "What remains / notes",
    ]
    assert [row[0] for row in rule_rows[1:]] == sorted(detachments.values())
    assert "Native Invocatus Fight on either turn, with opponent-only Warband" in details
    assert "Reborn in Blood sequencing" in details


def test_world_eaters_document_rejects_missing_stratagem_references() -> None:
    detachments = {
        row.detachment_id: row.name
        for row in faction_detachments_2026_27.detachment_rows()
        if row.faction_id == "world-eaters"
    }
    stratagems = tuple(
        row
        for row in faction_coverage_2026_27.coverage_rows()
        if row.faction_id == "world-eaters"
        and row.coverage_kind is faction_coverage_2026_27.Phase17ECoverageKind.DETACHMENT_STRATAGEM
        and row.rule_name != "FRENZIED RESILIENCE"
    )
    with pytest.raises(ValueError, match="native Stratagem evidence has no current inventory item"):
        _world_eaters_detachment_options("world-eaters", detachments, (), stratagems)


def _table_rows(markdown: str) -> list[list[str]]:
    return [
        line.removeprefix("| ").removesuffix(" |").split(" | ")
        for line in markdown.splitlines()
        if line.startswith("| ") and not line.startswith("| ---")
    ]


def _item_names(cells: list[str]) -> list[str]:
    return [item for cell in cells if cell != "None" for item in cell.split("<br>")]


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


@pytest.fixture(scope="module")
def generated_faction_documents(
    tmp_path_factory: pytest.TempPathFactory,
    pytestconfig: pytest.Config,
) -> dict[str, str]:
    def build() -> JsonValue:
        # Canonical JSON sorts object keys. Pairs retain the renderer's faction order.
        return [
            [filename, content] for filename, content in faction_support_markdown_files().items()
        ]

    return load_or_build_json_fixture(
        key="generated-faction-documents-v1",
        source_files=(Path(__file__), ROOT / "tools/generate_ability_support_matrix.py"),
        tmp_path_factory=tmp_path_factory,
        pytestconfig=pytestconfig,
        build_payload=build,
        restore_value=lambda raw: dict(cast(list[list[str]], raw)),
    )


def _check_december_defensive_rows(
    filename: str,
    generated_faction_documents: dict[str, str],
) -> None:
    from tools.target_profile_report import responses

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
        profiles,
    )

    cards = {p.card.source_id: p for p in profiles()}
    rows = responses()
    assert len(rows) == len(cards) == 15
    assert len({r["source_id"] for r in rows}) == 15
    assert sum(len(r["inherited_views"]) for r in rows) == 47
    for row in rows:
        if filename != f"{row['owner']}.md":
            continue
        p = cards[row["source_id"]]
        assert row["stratagem_id"] == p.card.stratagem_id
        assert row["detachment_id"] == p.detachment
        assert row["owner"] == p.owner
        assert set(row["inherited_views"]) == set(p.views) - {p.owner}
        for view in p.views:
            if view == "anathema-psykana":
                assert "Anathema Psykana" in generated_faction_documents["adeptus-custodes.md"]
                continue
            guide = (FACTION_DOCS_DIR / "guides" / f"{view}.md").read_text(encoding="utf-8")
            assert f"| {row['detachment']} | {p.name} | {p.cost} |" in guide
            view_file = f"{view}.md"
            if view_file in generated_faction_documents:
                doc = generated_faction_documents[view_file]
                assert doc.count(p.card.source_id) == 1
                section = doc.split("## Stratagems\n", 1)[1].split("\n## ", 1)[0]
                by_det = {name: columns for name, *columns in _table_rows(section)[1:]}
                columns = by_det[row["detachment"]]
                assert p.name in _item_names([columns[0 if view == p.owner else 1]])
                assert p.name not in _item_names([columns[2]])
                if p.detachment == "crusher-stampede":
                    assert "MASSIVE IMPACT" not in _item_names(columns)


def _check_reactive_moves(filename: str, generated: dict[str, str]) -> None:
    from tools.reactive_move_report import responses

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
        profiles,
    )

    by_id = {p.card.source_id: p for p in profiles()}
    rows = responses()
    assert len(rows) == len(by_id) == 12
    assert sum(1 + len(r["inherited_views"]) for r in rows) == 25
    for row in rows:
        if filename != f"{row['owner']}.md":
            continue
        p = by_id[row["source_id"]]
        assert p.card.stratagem_id == row["stratagem_id"]
        assert set(p.views) == {row["owner"], *row["inherited_views"]}
        for view in p.views:
            if view == "anathema-psykana":
                assert "Anathema Psykana inherits both" in (
                    FACTION_DOCS_DIR / "guides" / filename
                ).read_text(encoding="utf-8")
                continue
            guide = (FACTION_DOCS_DIR / "guides" / f"{view}.md").read_text(encoding="utf-8")
            assert guide.count(p.card.stratagem_id) == 1
            if f"{view}.md" in generated:
                assert generated[f"{view}.md"].count(p.card.source_id) == 1


def _check_weapon_grants(filename: str, generated: dict[str, str]) -> None:
    from tools.weapon_grant_report import rows

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th.weapon_grants_v1008 import (
        grants,
    )

    coverage = ROOT / "data/generated/ability_coverage/runtime_content_semantic_coverage.json"
    records = rows()
    assert json.loads(coverage.read_bytes())["december_weapon_grants"] == records
    cards = {p.card.source_id: p for p in grants()}
    assert len(records) == len(cards) == 11
    assert sum(len(r["tests"]) for r in records) == 14
    assert sum(len(r["inherited_views"]) for r in records) == 23
    for row in records:
        if filename != f"{row['owner']}.md" and not (
            filename == "space-marines.md" and row["owner"] == "iron-hands"
        ):
            continue
        card = cards[row["source_id"]]
        assert row["owner"] == card.owner
        assert row["target"] == card.target
        assert row["when"] == card.when
        assert set(row["inherited_views"]) == set(card.views) - {card.owner}
        for view in card.views:
            if view == "anathema-psykana":
                assert "Anathema Psykana shares the card" in (
                    FACTION_DOCS_DIR / "adeptus-custodes.md"
                ).read_text(encoding="utf-8")
                continue
            guide = (FACTION_DOCS_DIR / "guides" / f"{view}.md").read_text(encoding="utf-8")
            (line,) = [
                line
                for line in guide.splitlines()
                if line.startswith(f"| {card.label} | {card.name} | {card.cost} |")
            ]
            evidence = "Stock session" if view == card.owner else f"Inherited from {card.owner}"
            assert line.endswith(f"| {evidence} |")
            if f"{view}.md" in generated:
                assert generated[f"{view}.md"].count(card.card.source_id) == 1
