"""Strict 2,000-point World Eaters fixtures from the retained v995 export."""

from dataclasses import replace
from unittest.mock import patch

from tools import generate_berzerkers_development_catalog as catalog_generator
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.core.detachment import EnhancementDefinition
from warhammer40k_core.core.model_geometry_catalog import (
    GeometryEvidenceKind,
    GeometryReviewStatus,
    GeometrySourceUnits,
)
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import EnhancementAssignment
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.data_package import DataPackageId
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as goretrack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as slaughterband,
)
from warhammer40k_core.rules.wahapedia_bridge import build_wahapedia_canonical_bridge_artifacts
from warhammer40k_core.rules.wahapedia_bridge_defaults import ModelHeightOverride
from warhammer40k_core.rules.wahapedia_bridge_rows import SelectedSourceRows
from warhammer40k_core.rules.wahapedia_schema import WahapediaJsonArtifact


def queue6_game_config(
    detachment_id: str,
    *,
    focused_bearer_enhancement: EnhancementDefinition | None = None,
    starting_scout_bearer_embarked: bool = True,
    bearer_in_starting_rhino: bool = False,
    berzerkers_on_foot: bool = False,
) -> GameConfig:
    stock = load_player_army_list(ROSTER_PATH)
    if detachment_id == goretrack.DETACHMENT_ID:
        roster = _rhino_rush(stock)
    elif detachment_id == slaughterband.DETACHMENT_ID:
        roster = _eightbound_strike_force(stock)
    else:
        raise ValueError("Unknown Queue 6 detachment.")
    catalog_roster = stock
    if focused_bearer_enhancement is not None:
        roster = _focused_enhancement_roster(roster)
        bearer_id = "slaughterbound"
        if (
            focused_bearer_enhancement.enhancement_id == goretrack.AGGRESSIVE_DEPLOYMENT_ID
            or bearer_in_starting_rhino
        ):
            roster = _with_master_of_executions(
                roster, embarked=starting_scout_bearer_embarked and not berzerkers_on_foot
            )
            if berzerkers_on_foot:
                roster = replace(
                    roster,
                    dedicated_transport_manifests=tuple(
                        replace(row, embarked_unit_selection_ids=("master-of-executions",))
                        for row in roster.dedicated_transport_manifests
                    ),
                )
            catalog_roster = roster
            bearer_id = "master-of-executions"
        roster = _with_enhancement(roster, focused_bearer_enhancement, bearer_id=bearer_id)
    elif detachment_id == slaughterband.DETACHMENT_ID:
        roster = _with_enhancement(
            roster, slaughterband.killing_clarity_definition(), bearer_id="slaughterbound"
        )
    package = _queue6_catalog(roster, catalog_roster)
    catalog = package.army_catalog
    layout = f"{roster.force_disposition_id}-vs-{roster.force_disposition_id}-layout-1"
    return GameConfig(
        game_id=f"world-eaters-v995-{detachment_id}",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v995"
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"world-eaters-{side}",
                player_id=f"player-{side}",
            )
            for side in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id=roster.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=roster.force_disposition_id,
        ),
    )


def _rhino_rush(stock: PlayerArmyList) -> PlayerArmyList:
    by_id = {row.selection.unit_selection_id: row for row in stock.units}
    rhino = by_id["chaos-rhino"]
    jakhals = by_id["jakhals"]
    (starting_transport,) = stock.dedicated_transport_manifests
    return replace(
        stock,
        army_list_id="rhino-rush",
        name="Rhino Rush",
        detachment_selection=replace(
            stock.detachment_selection, detachment_ids=(goretrack.DETACHMENT_ID,)
        ),
        force_disposition_id="take-and-hold",
        declared_total_points=2000,
        units=(
            *(row for row in stock.units if row.selection.unit_selection_id != "eightbound-2"),
            replace(rhino, selection=replace(rhino.selection, unit_selection_id="chaos-rhino-2")),
            replace(jakhals, selection=replace(jakhals.selection, unit_selection_id="jakhals-2")),
        ),
        attachment_declarations=tuple(
            row
            for row in stock.attachment_declarations
            if row.source_unit_selection_id != "lord-invocatus"
        ),
        dedicated_transport_manifests=(
            starting_transport,
            replace(
                starting_transport,
                transport_unit_selection_id="chaos-rhino-2",
                embarked_unit_selection_ids=("khorne-berzerkers-2",),
                source_id="player-army-list:rhino-rush:second-starting-transport",
            ),
        ),
    )


def _eightbound_strike_force(stock: PlayerArmyList) -> PlayerArmyList:
    return replace(
        stock,
        army_list_id="eightbound-strike-force",
        name="Eightbound Strike Force",
        detachment_selection=replace(
            stock.detachment_selection,
            detachment_ids=(slaughterband.DETACHMENT_ID,),
        ),
    )


def _focused_enhancement_roster(roster: PlayerArmyList) -> PlayerArmyList:
    needed = {
        "angron",
        "chaos-rhino",
        "exalted-eightbound-1",
        "exalted-eightbound-2",
        "forgefiend-1",
        "kharn-the-betrayer",
        "khorne-berzerkers-1",
        "slaughterbound",
    }
    units = tuple(row for row in roster.units if row.selection.unit_selection_id in needed)
    return replace(
        roster,
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        attachment_declarations=tuple(
            row
            for row in roster.attachment_declarations
            if row.source_unit_selection_id in needed and row.bodyguard_unit_selection_id in needed
        ),
        dedicated_transport_manifests=tuple(
            row
            for row in roster.dedicated_transport_manifests
            if row.transport_unit_selection_id in needed
        ),
    )


def _with_enhancement(
    roster: PlayerArmyList, definition: EnhancementDefinition, *, bearer_id: str
) -> PlayerArmyList:
    (bearer,) = (
        row.selection for row in roster.units if row.selection.unit_selection_id == bearer_id
    )
    (bearer_profile,) = bearer.model_profile_selections
    (points_row,) = (
        enhancement
        for detachment in mfm_2026_10.faction_record(roster.faction_id).detachments
        if detachment.detachment_id in roster.detachment_selection.detachment_ids
        for enhancement in detachment.enhancements
        if enhancement.enhancement_id == definition.enhancement_id
    )
    return replace(
        roster,
        detachment_selection=replace(
            roster.detachment_selection, enhancement_ids=(definition.enhancement_id,)
        ),
        declared_total_points=roster.declared_total_points + points_row.points,
        units=tuple(
            replace(row, declared_points=row.declared_points + points_row.points)
            if row.selection.unit_selection_id == bearer_id
            else row
            for row in roster.units
        ),
        enhancement_assignments=(
            EnhancementAssignment(
                model_profile_id=bearer_profile.model_profile_id,
                model_index=1,
                enhancement_id=definition.enhancement_id,
                target_unit_selection_id=bearer_id,
                source_id=points_row.source_id,
            ),
        ),
    )


def _with_master_of_executions(roster: PlayerArmyList, *, embarked: bool) -> PlayerArmyList:
    bearer_id = "master-of-executions"
    replaced_id = "kharn-the-betrayer"
    selection = UnitMusterSelection(
        unit_selection_id=bearer_id,
        datasheet_id="000002626",
        model_profile_selections=(ModelProfileSelection("000002626:master-of-executions", 1),),
    )
    units = tuple(
        PlayerArmyListUnit(selection=selection, declared_points=60)
        if row.selection.unit_selection_id == replaced_id
        else row
        for row in roster.units
    )
    return replace(
        roster,
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        attachment_declarations=tuple(
            replace(row, source_unit_selection_id=bearer_id)
            if row.source_unit_selection_id == replaced_id
            else row
            for row in roster.attachment_declarations
            if row.source_unit_selection_id != replaced_id or embarked
        ),
        dedicated_transport_manifests=tuple(
            replace(
                row,
                embarked_unit_selection_ids=tuple(
                    bearer_id if unit_id == replaced_id else unit_id
                    for unit_id in row.embarked_unit_selection_ids
                    if unit_id != replaced_id or embarked
                ),
            )
            for row in roster.dedicated_transport_manifests
        ),
    )


def _queue6_catalog(roster: PlayerArmyList, selected: PlayerArmyList) -> CanonicalCatalogPackage:
    rows = retained_source_rows(selected)
    if "000002626" not in rows.datasheet_ids:
        return build_catalog_package(roster, rows)
    with patch.object(
        catalog_generator, "build_wahapedia_canonical_bridge_artifacts", _bridge_with_master
    ):
        return build_catalog_package(roster, rows)


def _bridge_with_master(
    *,
    source_artifacts: SelectedSourceRows,
    bridge_package_id: DataPackageId,
    datasheet_ids: tuple[str, ...],
    height_overrides: tuple[ModelHeightOverride, ...],
) -> tuple[WahapediaJsonArtifact, ...]:
    # This fixture exercises cargo and Scout entitlement before geometry is used.
    master = ModelHeightOverride(
        datasheet_id="000002626",
        model_name="Master of Executions",
        height=50,
        height_units=GeometrySourceUnits.MILLIMETERS,
        height_source_id="queue6:scouts-fixture:representative-height",
        height_document_reference="tests/factions/world_eaters/queue6_rosters.py",
        reviewer_status=GeometryReviewStatus.PROVISIONAL_ESTIMATE,
        evidence_kind=GeometryEvidenceKind.UNVERIFIED_ESTIMATE,
    )
    return build_wahapedia_canonical_bridge_artifacts(
        source_artifacts=source_artifacts,
        bridge_package_id=bridge_package_id,
        datasheet_ids=datasheet_ids,
        height_overrides=(*height_overrides, master),
    )
