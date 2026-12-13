"""Reviewed Tournament Companion v1.4 package and scoring delta."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from functools import cache

import msgspec

from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    MissionPackError,
    MissionSourcePackageDefinition,
)
from warhammer40k_core.core.terrain_areas import TerrainAreaFootprintTemplate
from warhammer40k_core.core.terrain_layouts import TerrainFeaturePreset
from warhammer40k_core.rules.source_packages.artifact_loader import package_artifact_bytes

from . import chapter_approved_2026_27 as chapter
from . import event_companion_2026_06 as prior
from .event_companion_primary_scoring_2026_06 import PrimaryMissionScoringArtifact

SOURCE_VERSION = "1.4"
SOURCE_PACKAGE_ID = "gw-11e-warhammer-event-companion-v1-4-2026-12"
PDF = "a71bb5889d3b254ce8e76aaee99f0a4fca9b1fe651d5fe8798ad505de135114c"
LAYOUT_HASH = "84f62a288349587b1baa435f19988826deaa3f13eff4d55c9c09a99a05bb8a01"
SCORING_HASH = "df0541e9cb90f427b0b155fc87c0a455869bf1b3cfa2ba3cc68a65694c99eaa2"
EXPECTED_SOURCE_IMPORT_HASH = "8b3cf6d1720c97c340ab6da8b96de53aa59a943139f4466e3e79da138465e10c"


def _read(name: str, expected: str) -> bytes:
    raw = package_artifact_bytes(__name__.rpartition(".")[0], name)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise MissionPackError("December Event Companion source artifact drift.")
    return raw


@cache
def catalog() -> tuple[
    tuple[BattlefieldLayoutDefinition, ...], TerrainAreaFootprintTemplate, TerrainFeaturePreset
]:
    data = json.loads(_read("event_companion_layouts_2026_12.json", LAYOUT_HASH))
    layouts = tuple(BattlefieldLayoutDefinition.from_payload(x) for x in data["layouts"])
    ids = {row.battlefield_layout_id for row in prior.battlefield_layout_rows()}
    if (
        data["pdf"] != PDF
        or len(layouts) != 45
        or {x.battlefield_layout_id for x in layouts} != ids
    ):
        raise MissionPackError("Incomplete December Event Companion catalog.")
    for page, layout, receipt in zip(range(9, 54), layouts, data["receipts"], strict=True):
        digest = hashlib.sha256(
            msgspec.json.encode(layout.to_payload(), order="sorted")
        ).hexdigest()
        if (page, layout.battlefield_layout_id, digest, []) != (
            receipt["page"],
            receipt["layout_id"],
            receipt["projection_sha256"],
            receipt["blockers"],
        ):
            raise MissionPackError("Unverified December layout.")
    return (
        layouts,
        TerrainAreaFootprintTemplate.from_payload(data["template"]),
        TerrainFeaturePreset.from_payload(data["preset"]),
    )


@cache
def primary_mission_rows() -> tuple[chapter.SourcePrimaryMissionRow, ...]:
    review = json.loads(_read("event_companion_page4_2026_12.json", SCORING_HASH))
    if review["source_pdf_sha256"] != PDF or review["source_pdf_page"] != 4:
        raise MissionPackError("Wrong scoring source.")
    mission = msgspec.convert(
        review["determined_acquisition_candidate"], type=PrimaryMissionScoringArtifact
    )
    rules = tuple(
        chapter.SourceScoringRuleRow(
            rule_id=rule.rule_id,
            timing=rule.timing,
            source_kind="primary",
            victory_points=rule.victory_points,
            cap=None,
            condition=rule.condition,
            resolution_mode=rule.resolution_mode,
            resolution_group_id=rule.resolution_group_id,
        )
        for rule in mission.scoring_rules
    )
    return tuple(
        replace(
            r,
            scoring_rules=rules,
            max_vp_per_turn=mission.max_vp_per_turn,
            vp_per_controlled_objective=mission.vp_per_controlled_objective,
            scoring_kind=mission.scoring_kind,
        )
        if r.primary_mission_id == mission.primary_mission_id
        else r
        for r in prior.primary_mission_rows()
    )


@cache
def source_package_definition() -> MissionSourcePackageDefinition:
    parent = prior.source_package_definition()
    catalog()
    rows = primary_mission_rows()
    payload = [
        SOURCE_PACKAGE_ID,
        PDF,
        parent.source_commit_or_import_hash,
        LAYOUT_HASH,
        SCORING_HASH,
        [r.to_payload() for r in rows],
    ]
    digest = hashlib.sha256(msgspec.json.encode(payload, order="sorted")).hexdigest()
    if digest != EXPECTED_SOURCE_IMPORT_HASH:
        raise MissionPackError(f"December import hash drift: {digest}")
    return replace(
        parent,
        mission_pack_id="11e-warhammer-event-companion-2026-12",
        source_package_id=SOURCE_PACKAGE_ID,
        source_version=SOURCE_VERSION,
        source_commit_or_import_hash=digest,
        imported_at_schema_version="core-v2-event-companion-source-v14",
    )
