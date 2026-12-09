"""Generate a native development catalog for the submitted Berzerkers export."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import cast

from tools.ability_support_sources import REQUIRED_TABLES
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.attributes import Characteristic, CharacteristicValue
from warhammer40k_core.core.datasheet import (
    CatalogAbilitySourceKind,
    CatalogAbilitySupport,
    CatalogJsonObject,
    DatasheetAbilityDescriptor,
    DatasheetDefinition,
)
from warhammer40k_core.core.detachment import DetachmentDefinition, StratagemDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryMeasurementKind,
    GeometryReviewStatus,
    GeometryRulesFootprintPolicy,
    GeometrySourceUnits,
    ModelFootprintDefinition,
    ModelFootprintKind,
    ModelFootprintPartDefinition,
    ModelGeometryCatalogRecord,
    ModelGeometrySourceEvidence,
    ModelHeightDefinition,
)
from warhammer40k_core.engine.army_points import catalog_with_mfm_points
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.goretrack_onslaught.stratagems import (  # noqa: E501
    runtime_contribution as goretrack_stratagem_contribution,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.possessed_slaughterband.stratagems import (  # noqa: E501
    runtime_contribution as slaughterband_stratagem_contribution,
)
from warhammer40k_core.engine.player_army_list import PlayerArmyList, load_player_army_list
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.rules.catalog_generation import build_canonical_catalog_report
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import CatalogVersion, DataPackageId
from warhammer40k_core.rules.mfm_source import source_label_slug
from warhammer40k_core.rules.source_catalog import SourceArtifactHash
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_detachments_2026_27,
    mfm_2026_10,
    world_eaters_berzerker_warband_enhancements_v995,
    world_eaters_brazen_butchers_v995,
    world_eaters_faction_pack_2026_09,
    world_eaters_favoured_of_khorne_v995,
    world_eaters_goretrack_v995,
    world_eaters_slaughterband_v995,
    world_eaters_vessels_enhancements_2026_09,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import (
    MAULERFIEND_HEIGHT_OVERRIDES,
    WORLD_EATERS_CHAOS_TERMINATORS_HEIGHT_OVERRIDES,
    ModelHeightOverride,
)
from warhammer40k_core.rules.wahapedia_bridge_rows import SelectedSourceRows
from warhammer40k_core.rules.wahapedia_schema import (
    NormalizedSourceRow,
    NormalizedSourceRowPayload,
    WahapediaJsonArtifactPayload,
)

ROOT = Path(__file__).resolve().parents[1]
ROSTER_PATH = ROOT / "data/army_lists/berzerkers.json"
SNAPSHOT = ROOT / "data/source_snapshots/wahapedia/10th-edition/2026-06-14/json"
GEOMETRY_PATH = ROOT / "data/source_audits/berzerkers_v995/geometry-development.json"
LORD_GEOMETRY_PATH = GEOMETRY_PATH.with_name("lord-of-skulls-geometry.json")
FACTION_PACK_ARTIFACT_NAME = "eng_30-09_wh40k_faction_pack_world_eaters-rxxj1fzeoh-kfx1cectxb.pdf"
FACTION_PACK_SHA256 = world_eaters_faction_pack_2026_09.OFFICIAL_PDF_SHA256
RHINO = "000002640"
BERZERKERS = "000002627"
CHAOS_TERMINATORS = "000002629"
KHARN = "000002622"
INVOCATUS = "000002623"
INTAKE_ID = DataPackageId("core-v2", "berzerkers-source-intake", "2026-11-v995")
INTAKE_VERSION = CatalogVersion.dated(
    version_id="berzerkers-source-intake-2026-11-v995", source_date=date(2026, 11, 27)
)


def retained_source_rows(roster: PlayerArmyList) -> SelectedSourceRows:
    payloads = {
        name: cast(
            WahapediaJsonArtifactPayload, json.loads((SNAPSHOT / f"{name}.json").read_bytes())
        )["rows"]
        for name in REQUIRED_TABLES
    }
    ids = _source_datasheet_ids(roster, payloads["Datasheets"])
    linked = {
        row["fields"]["ability_id"]
        for row in payloads["Datasheets_abilities"]
        if row["fields"]["datasheet_id"] in ids and row["fields"]["ability_id"]
    }
    rows = tuple(
        (
            name,
            tuple(
                NormalizedSourceRow.from_payload(row)
                for row in payload
                if row["fields"].get("datasheet_id") in ids
                or (name == "Datasheets" and row["fields"]["id"] in ids)
                or (name == "Datasheets_leader" and row["fields"]["leader_id"] in ids)
                or (name == "Abilities" and row["fields"]["id"] in linked)
                or (name == "Factions" and row["fields"]["id"] == "WE")
            ),
        )
        for name, payload in payloads.items()
    )
    return SelectedSourceRows(tables=rows, datasheet_ids=ids)


def _source_datasheet_ids(
    roster: PlayerArmyList, datasheet_rows: list[NormalizedSourceRowPayload]
) -> tuple[str, ...]:
    """Close selected sheets over the pinned MFM's Leader and Support targets."""
    names = {
        row["fields"]["id"]: source_label_slug(row["fields"]["name"])
        for row in datasheet_rows
        if row["fields"]["faction_id"] == "WE"
    }
    units = mfm_2026_10.faction_record(roster.faction_id).units
    by_record_id = {unit.record_id: unit for unit in units}
    by_unit_id = {unit.unit_id: unit for unit in units}
    selected = {unit.selection.datasheet_id for unit in roster.units}
    pending = sorted(selected)
    while pending:
        datasheet_id = pending.pop()
        name = names[datasheet_id]
        unit = by_record_id.get(datasheet_id) or by_record_id.get(name)
        if unit is None:
            unit = by_unit_id.get(datasheet_id) or by_unit_id[name]
        for allowance in (unit.leader_allowance, unit.support_allowance):
            if allowance is None:
                continue
            for bodyguard in allowance.allowed_bodyguard_unit_ids:
                matches = tuple(
                    candidate for candidate, slug in names.items() if bodyguard in (candidate, slug)
                )
                if len(matches) != 1:
                    raise ValueError(
                        f"MFM attachment target does not resolve to one sheet: {bodyguard}."
                    )
                (candidate,) = matches
                if candidate not in selected:
                    selected.add(candidate)
                    pending.append(candidate)
    return tuple(sorted(selected))


def build_catalog_package(
    roster: PlayerArmyList,
    retained_source_rows: SelectedSourceRows,
) -> CanonicalCatalogPackage:
    # This source-derived provisional geometry supports local engineering checks.
    raw = GEOMETRY_PATH.read_bytes()
    geometry = json.loads(raw)
    status = GeometryReviewStatus(geometry["reviewer_status"])
    if (
        geometry["schema"] != "berzerkers-development-geometry-v1"
        or status is not GeometryReviewStatus.PROVISIONAL_ESTIMATE
    ):
        raise ValueError("The development geometry receipt has drifted.")
    heights = tuple(
        ModelHeightOverride(
            datasheet_id=height["model_profile_id"].split(":")[0],
            model_name=height["model_name"],
            height=height["height_mm"],
            height_units=GeometrySourceUnits.MILLIMETERS,
            height_source_id=f"berzerkers-v995:geometry:{height['source']}",
            height_document_reference=GEOMETRY_PATH.relative_to(ROOT).as_posix(),
            reviewer_status=status,
            evidence_kind=GeometryEvidenceKind(height["evidence_kind"]),
        )
        for height in geometry["heights"]
    )
    hull = geometry["hull"]
    profile_id = hull["model_profile_id"]
    footprint = ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=f"{profile_id}:footprint",
        evidence_kind=GeometryEvidenceKind(hull["footprint_evidence_kind"]),
        measurement_kind=GeometryMeasurementKind.FOOTPRINT,
        source_id="berzerkers-v995:geometry:rhino-chassis",
        source_units=GeometrySourceUnits.MILLIMETERS,
        source_dimensions=(("length", hull["length_mm"]), ("width", hull["width_mm"])),
        document_reference=GEOMETRY_PATH.relative_to(ROOT).as_posix(),
        reviewer_status=status,
        url=geometry["owner_measurements"]["rhino"],
    )
    height_evidence = ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=f"{profile_id}:height",
        evidence_kind=GeometryEvidenceKind(hull["height_evidence_kind"]),
        measurement_kind=GeometryMeasurementKind.HEIGHT,
        source_id="berzerkers-v995:geometry:rhino-havoc",
        source_units=GeometrySourceUnits.MILLIMETERS,
        source_dimensions=(("height", hull["armed_height_mm"]),),
        document_reference=GEOMETRY_PATH.relative_to(ROOT).as_posix(),
        reviewer_status=status,
        url=geometry["photos"]["rhino-havoc"]["url"],
    )
    kind = ModelFootprintKind(hull["footprint_kind"])
    rhino_geometry = ModelGeometryCatalogRecord(
        model_geometry_id=profile_id,
        model_profile_id=profile_id,
        rules_footprint_policy=GeometryRulesFootprintPolicy.USE_HULL,
        footprint=ModelFootprintDefinition.single_part(
            footprint_id=f"{profile_id}:hull",
            footprint_kind=kind,
            part=ModelFootprintPartDefinition.from_evidence(
                part_id="chassis", footprint_kind=kind, evidence=footprint
            ),
        ),
        support_base=None,
        z_offset=None,
        height=ModelHeightDefinition.from_evidence(height_evidence),
        evidence=(footprint, height_evidence),
        source_ids=(footprint.source_id, height_evidence.source_id),
    )
    lord_geometry_artifacts: tuple[SourceArtifactHash, ...] = ()
    hulls: tuple[ModelGeometryCatalogRecord, ...] = (rhino_geometry,)
    if world_eaters_faction_pack_2026_09.KHORNE_LORD_OF_SKULLS_DATASHEET_ID in (
        retained_source_rows.datasheet_ids
    ):
        lord_raw = LORD_GEOMETRY_PATH.read_bytes()
        lord_hull, lord_height = _lord_of_skulls_geometry(lord_raw)
        hulls += (lord_hull,)
        heights += (lord_height,)
        lord_geometry_artifacts = (
            SourceArtifactHash(
                artifact_name=LORD_GEOMETRY_PATH.name,
                artifact_hash=sha256(lord_raw).hexdigest(),
            ),
        )
    rows = build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=retained_source_rows,
        bridge_package_id=INTAKE_ID,
        datasheet_ids=retained_source_rows.datasheet_ids,
        height_overrides=(
            *heights,
            *WORLD_EATERS_CHAOS_TERMINATORS_HEIGHT_OVERRIDES,
            *MAULERFIEND_HEIGHT_OVERRIDES,
            ModelHeightOverride(
                datasheet_id=RHINO,
                model_name="Chaos Rhino",
                height=hull["armed_height_mm"],
                height_units=GeometrySourceUnits.MILLIMETERS,
                height_source_id=height_evidence.source_id,
                height_document_reference=GEOMETRY_PATH.relative_to(ROOT).as_posix(),
                reviewer_status=status,
                evidence_kind=height_evidence.evidence_kind,
            ),
        ),
    )
    package = build_canonical_catalog_report(
        package_id=INTAKE_ID,
        catalog_version=INTAKE_VERSION,
        source_artifacts=rows,
        geometry_overrides=hulls,
    ).require_success()
    catalog = _september_datasheet_updates(package.army_catalog)
    (faction,) = catalog.factions
    detachment_ids = set(roster.detachment_selection.detachment_ids)
    pack = world_eaters_faction_pack_2026_09
    vessels_enhancements = (
        world_eaters_vessels_enhancements_2026_09.vessels_enhancement_definitions()
        if pack.VESSELS_OF_WRATH_ID in detachment_ids
        else ()
    )
    warband_enhancements = (
        (
            world_eaters_berzerker_warband_enhancements_v995.battle_lust_definition(),
            world_eaters_berzerker_warband_enhancements_v995.berzerker_glaive_definition(),
            world_eaters_berzerker_warband_enhancements_v995.helm_of_brazen_ire_definition(),
            world_eaters_favoured_of_khorne_v995.favoured_of_khorne_definition(),
        )
        if pack.BERZERKER_WARBAND_ID in detachment_ids
        else ()
    )
    pair = world_eaters_brazen_butchers_v995
    pair_upgrades = {
        detachment_id: pair.upgrade_definitions(detachment_id)
        for detachment_id in pair.STRATAGEMS_BY_DETACHMENT
        if detachment_id in detachment_ids
    }
    enhancements_by_detachment = {
        **pair_upgrades,
        pack.BERZERKER_WARBAND_ID: warband_enhancements,
        pack.VESSELS_OF_WRATH_ID: vessels_enhancements,
    }
    # The shared activation inventory also contains the superseded Vessels and
    # legacy Berzerker Warband timings. Only admit independently pinned rules.
    adopted_stratagem_ids: dict[str, tuple[str, ...]] = {
        pack.BERZERKER_WARBAND_ID: (
            pack.APOPLECTIC_FRENZY_STRATAGEM_ID,
            pack.BERZERKERS_WRATH_STRATAGEM_ID,
            pack.BLOOD_OFFERING_STRATAGEM_ID,
            pack.FRENZIED_RESILIENCE_STRATAGEM_ID,
            pack.HACK_AND_SLASH_STRATAGEM_ID,
            pack.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID,
        ),
        **{
            detachment_id: tuple(card.stratagem_id for card in cards)
            for detachment_id, cards in pair.STRATAGEMS_BY_DETACHMENT.items()
        },
        pack.VESSELS_OF_WRATH_ID: (
            pack.ASPIRE_TO_INFAMY_STRATAGEM_ID,
            pack.PUNISH_THE_CRAVEN_STRATAGEM_ID,
            pack.SCORN_THE_WITCH_STRATAGEM_ID,
        ),
    }
    stratagems: tuple[StratagemDefinition, ...] = (
        StratagemDefinition(
            stratagem_id=pack.ASPIRE_TO_INFAMY_STRATAGEM_ID,
            name="Aspire to Infamy",
            source_id=pack.ASPIRE_TO_INFAMY_SOURCE_ID,
            command_point_cost=pack.ASPIRE_TO_INFAMY_CP,
            timing_tags=("fight",),
        ),
        StratagemDefinition(
            stratagem_id=pack.PUNISH_THE_CRAVEN_STRATAGEM_ID,
            name="Punish the Craven",
            source_id=pack.PUNISH_THE_CRAVEN_SOURCE_ID,
            command_point_cost=pack.PUNISH_THE_CRAVEN_CP,
            timing_tags=("movement",),
        ),
        StratagemDefinition(
            stratagem_id=pack.SCORN_THE_WITCH_STRATAGEM_ID,
            name="Scorn the Witch",
            source_id=pack.SCORN_THE_WITCH_SOURCE_ID,
            command_point_cost=pack.SCORN_THE_WITCH_CP,
            timing_tags=("any_phase",),
        ),
    )
    if pack.BERZERKER_WARBAND_ID in detachment_ids:
        # The Warband timings use the owner-identified v995 cards.
        stratagems += (
            StratagemDefinition(
                stratagem_id=pack.SKULLS_FOR_THE_SKULL_THRONE_STRATAGEM_ID,
                name="Skulls for the Skull Throne!",
                source_id=pack.SKULLS_FOR_THE_SKULL_THRONE_SOURCE_ID,
                command_point_cost=pack.SKULLS_FOR_THE_SKULL_THRONE_CP,
                timing_tags=("fight",),
            ),
            StratagemDefinition(
                stratagem_id=pack.APOPLECTIC_FRENZY_STRATAGEM_ID,
                name="Apoplectic Frenzy",
                source_id=pack.APOPLECTIC_FRENZY_SOURCE_ID,
                command_point_cost=pack.APOPLECTIC_FRENZY_CP,
                timing_tags=("movement",),
            ),
            StratagemDefinition(
                stratagem_id=pack.BERZERKERS_WRATH_STRATAGEM_ID,
                name="Berzerker's Wrath",
                source_id=pack.BERZERKERS_WRATH_SOURCE_ID,
                command_point_cost=pack.BERZERKERS_WRATH_CP,
                timing_tags=("shooting",),
            ),
            StratagemDefinition(
                stratagem_id=pack.BLOOD_OFFERING_STRATAGEM_ID,
                name="Blood Offering",
                source_id=pack.BLOOD_OFFERING_SOURCE_ID,
                command_point_cost=pack.BLOOD_OFFERING_CP,
                timing_tags=("any_phase",),
            ),
            StratagemDefinition(
                stratagem_id=pack.FRENZIED_RESILIENCE_STRATAGEM_ID,
                name="Frenzied Resilience",
                source_id=pack.FRENZIED_RESILIENCE_SOURCE_ID,
                command_point_cost=pack.FRENZIED_RESILIENCE_CP,
                timing_tags=("fight",),
            ),
            StratagemDefinition(
                stratagem_id=pack.HACK_AND_SLASH_STRATAGEM_ID,
                name="Hack and Slash",
                source_id=pack.HACK_AND_SLASH_SOURCE_ID,
                command_point_cost=pack.HACK_AND_SLASH_CP,
                timing_tags=("fight",),
            ),
        )
    stratagems += tuple(
        card
        for detachment_id, cards in pair.STRATAGEMS_BY_DETACHMENT.items()
        if detachment_id in detachment_ids
        for card in cards
    )
    additional_rule_sources: dict[str, tuple[str, ...]] = {}
    for detachment_id, enhancements, contribution, rule_source in (
        (
            world_eaters_goretrack_v995.DETACHMENT_ID,
            world_eaters_goretrack_v995.enhancement_definitions,
            goretrack_stratagem_contribution,
            world_eaters_goretrack_v995.RUSH_TO_THE_FRAY_SOURCE_ID,
        ),
        (
            world_eaters_slaughterband_v995.DETACHMENT_ID,
            world_eaters_slaughterband_v995.enhancement_definitions,
            slaughterband_stratagem_contribution,
            world_eaters_slaughterband_v995.BRAZEN_FURY_SOURCE_ID,
        ),
    ):
        if detachment_id not in detachment_ids:
            continue
        enhancements_by_detachment[detachment_id] = enhancements()
        native_cards = _core_stratagem_definitions(contribution().stratagem_records)
        adopted_stratagem_ids[detachment_id] = tuple(card.stratagem_id for card in native_cards)
        additional_rule_sources[detachment_id] = (rule_source,)
        stratagems += native_cards
    detachments = tuple(
        DetachmentDefinition(
            canonical_detachment_id=row.detachment_id,
            detachment_id=row.detachment_id,
            name=row.name,
            faction_id=roster.faction_id,
            detachment_point_cost=row.detachment_point_cost,
            unit_datasheet_ids=retained_source_rows.datasheet_ids,
            force_disposition_ids=(row.force_disposition_id,),
            enhancement_ids=tuple(
                enhancement.enhancement_id
                for enhancement in enhancements_by_detachment.get(row.detachment_id, ())
            ),
            rule_source_ids=(
                (pack.RELENTLESS_RAGE_SOURCE_ID,)
                if row.detachment_id == pack.BERZERKER_WARBAND_ID
                else (pack.ADAMANTINE_AVALANCHE_SOURCE_ID,)
                if row.detachment_id == pack.BUTCHERS_OF_KHORNE_ID
                else (pair.RAMPAGING_TERRORS_SOURCE_ID,)
                if row.detachment_id == pack.BRAZEN_ENGINES_ID
                else additional_rule_sources.get(row.detachment_id, row.source_ids)
            ),
            stratagem_ids=adopted_stratagem_ids[row.detachment_id],
            source_ids=(
                (*row.source_ids, pack.FRENZIED_RESILIENCE_V995_CARD_REFERENCE)
                if row.detachment_id == pack.BERZERKER_WARBAND_ID
                else row.source_ids
            ),
        )
        for row in faction_detachments_2026_27.detachment_rows()
        if row.faction_id == roster.faction_id and row.detachment_id in detachment_ids
    )
    catalog = catalog_with_mfm_points(
        catalog=replace(
            catalog,
            factions=(replace(faction, faction_id=roster.faction_id),),
            detachments=detachments,
            enhancements=(
                *catalog.enhancements,
                *(
                    upgrade
                    for upgrades in enhancements_by_detachment.values()
                    for upgrade in upgrades
                ),
            ),
            stratagems=(*catalog.stratagems, *stratagems),
        ),
        faction_id=roster.faction_id,
        source_package=mfm_2026_10.source_package(),
    )
    return replace(
        package,
        army_catalog=catalog,
        source_artifacts=(
            *package.source_artifacts,
            *lord_geometry_artifacts,
            SourceArtifactHash(
                artifact_name=FACTION_PACK_ARTIFACT_NAME,
                artifact_hash=FACTION_PACK_SHA256,
            ),
            SourceArtifactHash(
                artifact_name=GEOMETRY_PATH.name,
                artifact_hash=sha256(raw).hexdigest(),
            ),
        ),
    )


def _core_stratagem_definitions(
    records: tuple[StratagemCatalogRecord, ...],
) -> tuple[StratagemDefinition, ...]:
    first_by_card = {record.definition.stratagem_id: record.definition for record in records}
    definitions: list[StratagemDefinition] = []
    for stratagem_id, card in sorted(first_by_card.items()):
        phases = tuple(
            sorted(
                {
                    definition.timing.phase.value
                    for record in records
                    if (definition := record.definition).stratagem_id == stratagem_id
                    and definition.timing.phase is not None
                }
            )
        )
        definitions.append(
            StratagemDefinition(
                stratagem_id=stratagem_id,
                name=card.name,
                source_id=card.source_id,
                command_point_cost=card.command_point_cost,
                timing_tags=phases,
            )
        )
    return tuple(definitions)


def _lord_of_skulls_geometry(
    raw: bytes,
) -> tuple[ModelGeometryCatalogRecord, ModelHeightOverride]:
    datasheet_id = world_eaters_faction_pack_2026_09.KHORNE_LORD_OF_SKULLS_DATASHEET_ID
    profile_id = f"{datasheet_id}:khorne-lord-of-skulls"
    evidence = json.loads(raw)
    if (
        evidence["schema"] != "lord-of-skulls-development-geometry-v1"
        or evidence["model_profile_id"] != profile_id
        or GeometryReviewStatus(evidence["reviewer_status"])
        is not GeometryReviewStatus.PROVISIONAL_ESTIMATE
        or GeometryRulesFootprintPolicy(evidence["footprint_policy"])
        is not GeometryRulesFootprintPolicy.USE_HULL
    ):
        raise ValueError("The Lord of Skulls development geometry receipt has drifted.")
    doc = LORD_GEOMETRY_PATH.relative_to(ROOT).as_posix()
    footprint = ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=f"{profile_id}:footprint",
        evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
        measurement_kind=GeometryMeasurementKind.FOOTPRINT,
        source_id="berzerkers-v995:geometry:lord-of-skulls:provisional-hull",
        source_units=GeometrySourceUnits.INCHES,
        source_dimensions=(
            ("length", evidence["length_inches"]),
            ("width", evidence["width_inches"]),
        ),
        document_reference=doc,
        reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        url=evidence["footprint_url"],
    )
    height = ModelGeometrySourceEvidence.from_source_dimensions(
        evidence_id=f"{profile_id}:height",
        evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
        measurement_kind=GeometryMeasurementKind.HEIGHT,
        source_id="berzerkers-v995:geometry:lord-of-skulls:approximate-height",
        source_units=GeometrySourceUnits.INCHES,
        source_dimensions=(("height", evidence["height_inches"]),),
        document_reference=doc,
        reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        url=evidence["height_url"],
    )
    kind = ModelFootprintKind.RECTANGULAR
    hull = ModelGeometryCatalogRecord(
        model_geometry_id=profile_id,
        model_profile_id=profile_id,
        rules_footprint_policy=GeometryRulesFootprintPolicy.USE_HULL,
        footprint=ModelFootprintDefinition.single_part(
            footprint_id=f"{profile_id}:hull",
            footprint_kind=kind,
            part=ModelFootprintPartDefinition.from_evidence(
                part_id="chassis", footprint_kind=kind, evidence=footprint
            ),
        ),
        support_base=None,
        z_offset=None,
        height=ModelHeightDefinition.from_evidence(height),
        evidence=(footprint, height),
        source_ids=(footprint.source_id, height.source_id),
    )
    return hull, ModelHeightOverride(
        datasheet_id=datasheet_id,
        model_name="Khorne Lord of Skulls",
        height=evidence["height_inches"],
        height_units=GeometrySourceUnits.INCHES,
        height_source_id=height.source_id,
        height_document_reference=doc,
        reviewer_status=height.reviewer_status,
        evidence_kind=height.evidence_kind,
    )


def _september_datasheet_updates(catalog: ArmyCatalog) -> ArmyCatalog:
    """Replace the retained rows explicitly superseded by the September pack."""
    source = world_eaters_faction_pack_2026_09.SOURCE_PACKAGE_ID
    frame_sources = {
        RHINO: f"{source}:p8:chaos-rhino:frame",
        world_eaters_faction_pack_2026_09.KHORNE_LORD_OF_SKULLS_DATASHEET_ID: (
            f"{source}:p8:khorne-lord-of-skulls:frame"
        ),
    }
    toughness_source = f"{source}:p7:datasheet-toughness"
    weapon_sources = {
        f"{RHINO}:combi-bolter": f"{source}:p7:combi-weapons",
        f"{RHINO}:combi-weapon": f"{source}:p7:combi-weapons",
        f"{CHAOS_TERMINATORS}:combi-bolter": f"{source}:p7:combi-weapons",
        f"{CHAOS_TERMINATORS}:combi-weapon": f"{source}:p7:combi-weapons",
        f"{BERZERKERS}:bolt-pistol": f"{source}:p7:bolt-pistol",
        f"{INVOCATUS}:bolt-pistol": f"{source}:p7:bolt-pistol",
        f"{BERZERKERS}:chainblade": f"{source}:p7:chainblade",
    }
    armor_penetration_unchanged = {f"{BERZERKERS}:chainblade"}
    pack = world_eaters_faction_pack_2026_09
    compiled_updates = {
        pack.FIRE_RIDERS_ABILITY_ID: pack.fire_riders_rule_ir(),
        pack.BLOODY_STAMPEDE_ABILITY_ID: pack.bloody_stampede_rule_ir(),
        "000004103:lord-of-the-eightbound": pack.lord_of_the_eightbound_rule_ir(),
        "000002630:beacons-of-rage-aura": pack.beacons_of_rage_rule_ir(),
        "000002622:legendary-killer": pack.legendary_killer_rule_ir(),
        "000002638:furious-onslaught": pack.furious_onslaught_rule_ir(),
        f"{BERZERKERS}:blood-surge": pack.blood_surge_rule_ir(),
        "000004076:loping-speed": pack.loping_speed_rule_ir(),
        "000002631:rend-and-tear": pack.rend_and_tear_rule_ir(),
    }
    updates = {
        f"{CHAOS_TERMINATORS}:bloody-fury": (
            8,
            "Reroll ranged hits against the closest eligible target. On declaring a charge, "
            "the unit can reroll it if its charge move ends engaged with the closest target.",
        ),
        f"{RHINO}:meet-any-challenge": (
            7,
            "In your opponent's Movement phase, eligible enemy setup or completion of a "
            "Normal, Advance or Fall Back move within 8 inches allows embarked units to disembark.",
        ),
    }
    wrathful_modes = world_eaters_faction_pack_2026_09.WRATHFUL_PRESENCE_MODES
    descriptor_updates = {
        pack.THE_BETRAYER_ABILITY_ID: (
            pack.THE_BETRAYER_SOURCE_ID,
            "At the end of your Charge phase, if this unit is on the battlefield, "
            "unengaged and contains a Bodyguard model, make a Leadership roll. On failure, "
            "one Bodyguard model is destroyed.",
        ),
        pack.RAGE_ETERNAL_ABILITY_ID: (
            pack.RAGE_ETERNAL_SOURCE_ID,
            "In your Command phase, this model can return one destroyed Bodyguard "
            "to the unit it is leading.",
        ),
        world_eaters_faction_pack_2026_09.WRATHFUL_PRESENCE_ABILITY_ID: (
            world_eaters_faction_pack_2026_09.WRATHFUL_PRESENCE_SOURCE_ID,
            "At the start of each battle round, choose one Wrathful Presence ability "
            "for this model until the start of the next round.",
        ),
        **{
            f"000002621:{key}": (mode.source_id, mode.description)
            for key, mode in wrathful_modes.items()
        },
    }
    sheets: list[DatasheetDefinition] = []
    for sheet in catalog.datasheets:
        abilities: list[DatasheetAbilityDescriptor] = []
        for ability in sheet.abilities:
            update = updates.get(ability.ability_id)
            compiled = compiled_updates.get(ability.ability_id)
            if compiled is not None:
                ability = replace(
                    ability,
                    source_id=compiled.source_id,
                    effect_description=compiled.normalized_text,
                    support=CatalogAbilitySupport.GENERIC_RULE_IR,
                    rule_ir_payload=cast(CatalogJsonObject, compiled.to_payload()),
                    rule_ir_diagnostics=(),
                )
            elif ability.ability_id == world_eaters_faction_pack_2026_09.REBORN_IN_BLOOD_ABILITY_ID:
                ability = replace(
                    ability,
                    source_id=world_eaters_faction_pack_2026_09.REBORN_IN_BLOOD_SOURCE_ID,
                    effect_description=(
                        "At the start of the battle round while destroyed, use three sixes "
                        "from your Blessings roll instead of activating any Blessings. "
                        "Return with 8 wounds via Deep Strike in your next Reinforcements step."
                    ),
                    support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                    rule_ir_payload=None,
                    rule_ir_diagnostics=(),
                )
            elif ability.ability_id in descriptor_updates:
                source_id, description = descriptor_updates[ability.ability_id]
                ability = replace(
                    ability,
                    source_id=source_id,
                    effect_description=description,
                    support=CatalogAbilitySupport.DESCRIPTOR_ONLY,
                    rule_ir_payload=None,
                    rule_ir_diagnostics=(),
                )
            elif update is not None:
                page, description = update
                ability = replace(
                    ability,
                    source_id=f"{source}:p{page}:{ability.ability_id}",
                    effect_description=description,
                    support=CatalogAbilitySupport.UNSUPPORTED,
                    rule_ir_payload=None,
                    rule_ir_diagnostics=(),
                )
            abilities.append(ability)
        if sheet.datasheet_id == BERZERKERS:
            rule_ir = world_eaters_faction_pack_2026_09.murderous_charge_rule_ir()
            abilities.append(
                DatasheetAbilityDescriptor(
                    ability_id=f"{BERZERKERS}:murderous-charge",
                    name="Murderous Charge",
                    source_id=rule_ir.source_id,
                    support=CatalogAbilitySupport.GENERIC_RULE_IR,
                    source_kind=CatalogAbilitySourceKind.DATASHEET,
                    effect_description=rule_ir.normalized_text,
                    rule_ir_payload=cast(CatalogJsonObject, rule_ir.to_payload()),
                )
            )
        if sheet.datasheet_id in {BERZERKERS, KHARN, CHAOS_TERMINATORS}:
            sheet = replace(
                sheet,
                model_profiles=tuple(
                    replace(
                        profile,
                        characteristics=tuple(
                            CharacteristicValue.from_raw(
                                Characteristic.TOUGHNESS,
                                6 if sheet.datasheet_id == CHAOS_TERMINATORS else 5,
                            )
                            if value.characteristic is Characteristic.TOUGHNESS
                            else value
                            for value in profile.characteristics
                        ),
                        source_ids=(*profile.source_ids, toughness_source),
                    )
                    for profile in sheet.model_profiles
                ),
            )
        if sheet.datasheet_id in frame_sources:
            sheet = replace(
                sheet,
                keywords=replace(sheet.keywords, keywords=(*sheet.keywords.keywords, "FRAME")),
                source_ids=(*sheet.source_ids, frame_sources[sheet.datasheet_id]),
            )
        sheets.append(
            replace(sheet, abilities=tuple(abilities), source_ids=(*sheet.source_ids, source))
        )
    return replace(
        catalog,
        datasheets=tuple(sheets),
        model_keyword_assignments=tuple(
            replace(
                row,
                keywords=(*row.keywords, "FRAME"),
                source_ids=(*row.source_ids, frame_sources[row.datasheet_id]),
            )
            if row.datasheet_id in frame_sources
            else row
            for row in catalog.model_keyword_assignments
        ),
        wargear=tuple(
            replace(
                gear,
                weapon_profiles=tuple(
                    replace(
                        profile,
                        strength=CharacteristicValue.from_raw(Characteristic.STRENGTH, 5),
                        armor_penetration=(
                            profile.armor_penetration
                            if gear.wargear_id in armor_penetration_unchanged
                            else CharacteristicValue.from_raw(Characteristic.ARMOR_PENETRATION, -1)
                        ),
                        source_ids=(*profile.source_ids, weapon_sources[gear.wargear_id]),
                    )
                    for profile in gear.weapon_profiles
                ),
                source_ids=(*gear.source_ids, weapon_sources[gear.wargear_id]),
            )
            if gear.wargear_id in weapon_sources
            else gear
            for gear in catalog.wargear
        ),
        source_ids=(*catalog.source_ids, source),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    args.output.write_bytes(package.to_json_bytes())
    print(f"{package.package_hash()}  {args.output}")


if __name__ == "__main__":
    main()
