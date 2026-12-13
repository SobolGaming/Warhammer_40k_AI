from __future__ import annotations

from functools import cache

from warhammer40k_core.core.deployment_zones import DeploymentZone
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    ChallengerCardDefinition,
    ChapterApprovedMissionSequence,
    DeploymentMapDefinition,
    ForceDispositionDefinition,
    MissionActionDefinition,
    MissionDeckDefinition,
    MissionPackDefinition,
    MissionPackError,
    MissionPackScoringDefinition,
    MissionPoolEntry,
    MissionScoringRuleDefinition,
    MissionSourceStatus,
    ObjectiveMarkerDefinition,
    PrimaryMissionDefinition,
    PrimaryMissionMatrixCell,
    SecondaryMissionAvailability,
    SecondaryMissionDefinition,
    TournamentScoringCaps,
    mission_scoring_resolution_mode_from_token,
    objective_marker_role_from_token,
)
from warhammer40k_core.core.ruleset_descriptor import TerrainFeatureKind
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry, TerrainDisplayPoint
from warhammer40k_core.core.terrain_layouts import (
    TerrainFeatureTemplate,
    TerrainFloorTemplate,
    TerrainLayoutTemplate,
    TerrainWallTemplate,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chapter_approved_2026_27 as source_data,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chapter_approved_battlefield_rows_2026_27 as source_battlefield_rows,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_06 as event_source_data,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    event_companion_2026_12 as december,
)
from warhammer40k_core.rules.stage4_pickup_layouts import (
    load_pickup_releases,
    pickup_pack_from_release,
)

CHAPTER_APPROVED_2026_27_SOURCE_ID = source_data.SOURCE_PACKAGE_ID
CHAPTER_APPROVED_2026_27_SOURCE_VERSION = source_data.SOURCE_VERSION
EVENT_COMPANION_2026_07_SOURCE_ID = event_source_data.SOURCE_PACKAGE_ID
EVENT_COMPANION_2026_07_SOURCE_VERSION = event_source_data.SOURCE_VERSION

_CHAPTER_APPROVED_TYPED_EVENT_LAYOUT_IDS = frozenset(
    {
        *(f"disruption-vs-reconnaissance-layout-{number}" for number in (1, 2, 3)),
        *(f"purge-the-foe-vs-purge-the-foe-layout-{number}" for number in (1, 2, 3)),
        *(f"take-and-hold-vs-take-and-hold-layout-{number}" for number in (1, 2, 3)),
    }
)


@cache
def chapter_approved_2026_27_mission_pack() -> MissionPackDefinition:
    """Build and cache the immutable Chapter Approved 2026-27 mission pack."""

    typed_battlefield_layouts = _chapter_approved_typed_event_layouts(
        event_source_data.battlefield_layout_definitions()
    )
    chapter_approved_rows = source_data.battlefield_layout_rows()
    typed_deployment_maps = _deployment_maps_from_typed_battlefield_layouts(
        typed_battlefield_layouts=typed_battlefield_layouts,
    )
    typed_terrain_layouts = _terrain_layouts_from_typed_battlefield_layouts(
        typed_battlefield_layouts=typed_battlefield_layouts,
    )
    deployment_maps = (
        *_deployment_maps(
            rows=chapter_approved_rows,
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        *typed_deployment_maps,
    )
    terrain_layouts = (
        *_terrain_layouts(
            rows=chapter_approved_rows,
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        *typed_terrain_layouts,
    )
    primary_missions = _primary_missions(
        rows=source_data.primary_mission_rows(),
        source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
    )
    secondary_missions = _secondary_missions(
        rows=source_data.secondary_mission_rows(),
        source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
    )
    mission_actions = _mission_actions(
        rows=source_data.mission_action_rows(),
        source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
    )
    challenger_cards = _challenger_cards(source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID)
    force_dispositions = _force_dispositions(
        rows=source_data.force_disposition_rows(),
        source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
    )
    scoring = source_data.mission_pack_scoring_row()
    return MissionPackDefinition(
        mission_pack_id=source_data.MISSION_PACK_ID,
        name="Chapter Approved 2026-27",
        source_version=CHAPTER_APPROVED_2026_27_SOURCE_VERSION,
        source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        requires_complete_battlefield_graph=False,
        source_package=source_data.source_package_definition(),
        sequence=ChapterApprovedMissionSequence(
            sequence_id="chapter-approved-tournament-sequence",
            steps=(
                "muster_armies",
                "determine_mission",
                "read_mission",
                "place_objective_markers",
                "create_the_battlefield",
                "determine_attacker_and_defender",
                "select_secondary_missions",
                "declare_battle_formations",
                "deploy_armies",
                "determine_first_turn",
                "resolve_prebattle_rules",
                "begin_battle",
            ),
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        deployment_maps=deployment_maps,
        terrain_layout_templates=terrain_layouts,
        terrain_area_footprint_templates=(event_source_data.terrain_area_footprint_templates()),
        terrain_feature_presets=event_source_data.terrain_feature_presets(),
        battlefield_layouts=typed_battlefield_layouts,
        mission_deck=MissionDeckDefinition(
            mission_deck_id="chapter-approved-2026-27-strike-force",
            primary_mission_ids=tuple(mission.primary_mission_id for mission in primary_missions),
            secondary_mission_ids=tuple(
                mission.secondary_mission_id for mission in secondary_missions
            ),
            challenger_card_ids=tuple(card.challenger_card_id for card in challenger_cards),
            deployment_map_ids=tuple(
                deployment_map.deployment_map_id for deployment_map in deployment_maps
            ),
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        primary_missions=primary_missions,
        secondary_missions=secondary_missions,
        mission_actions=mission_actions,
        challenger_cards=challenger_cards,
        force_dispositions=force_dispositions,
        primary_mission_matrix_cells=_primary_mission_matrix_cells(
            rows=source_data.primary_mission_matrix_rows(),
            battlefield_layout_rows=source_data.primary_mission_matrix_rows(),
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        mission_pool_entries=_mission_pool_entries(
            rows=chapter_approved_rows,
            matrix_rows=source_data.primary_mission_matrix_rows(),
            source_id=CHAPTER_APPROVED_2026_27_SOURCE_ID,
        ),
        scoring_caps=TournamentScoringCaps(
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            battle_ready_vp=10,
            total_vp_cap=scoring.total_vp_cap,
            source_id=f"{CHAPTER_APPROVED_2026_27_SOURCE_ID}:tournament-scoring",
        ),
        scoring=MissionPackScoringDefinition(
            game_length_battle_rounds=scoring.game_length_battle_rounds,
            primary_scoring_phase=scoring.primary_scoring_phase,
            primary_scoring_timing=scoring.primary_scoring_timing,
            secondary_vp_per_score=scoring.secondary_vp_per_score,
            mission_action_vp=scoring.mission_action_vp,
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            total_vp_cap=scoring.total_vp_cap,
            secondary_max_vp_per_turn=scoring.secondary_max_vp_per_turn,
            secondary_vp_cap_scope=scoring.secondary_vp_cap_scope,
            end_of_round_scoring_windows=scoring.end_of_round_scoring_windows,
            end_of_game_scoring_windows=scoring.end_of_game_scoring_windows,
            reserve_destruction_timing=scoring.reserve_destruction_timing,
            reserve_destruction_battle_round=scoring.reserve_destruction_battle_round,
            reserve_destruction_excludes_during_battle_strategic_reserves=(
                scoring.reserve_destruction_excludes_during_battle_strategic_reserves
            ),
            reserve_destruction_only_declare_battle_formations=(
                scoring.reserve_destruction_only_declare_battle_formations
            ),
            source_id=f"{CHAPTER_APPROVED_2026_27_SOURCE_ID}:scoring",
        ),
    )


@cache
def warhammer_event_companion_2026_07_mission_pack() -> MissionPackDefinition:
    """Build and cache the immutable Warhammer Event Companion mission pack."""

    deployment_maps = _deployment_maps(
        rows=event_source_data.battlefield_layout_rows(),
        source_id=event_source_data.LAYOUT_SOURCE_PACKAGE_ID,
    )
    terrain_layouts = _terrain_layouts(
        rows=event_source_data.battlefield_layout_rows(),
        source_id=event_source_data.LAYOUT_SOURCE_PACKAGE_ID,
    )
    primary_missions = _primary_missions(
        rows=event_source_data.primary_mission_rows(),
        source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
    )
    secondary_missions = _secondary_missions(
        rows=event_source_data.secondary_mission_rows(),
        source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
    )
    mission_actions = _mission_actions(
        rows=event_source_data.mission_action_rows(),
        source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
    )
    challenger_cards = _challenger_cards(source_id=EVENT_COMPANION_2026_07_SOURCE_ID)
    force_dispositions = _force_dispositions(
        rows=event_source_data.force_disposition_rows(),
        source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
    )
    scoring = event_source_data.mission_pack_scoring_row()
    return MissionPackDefinition(
        mission_pack_id=event_source_data.MISSION_PACK_ID,
        name="Warhammer Event Companion v1.1",
        source_version=EVENT_COMPANION_2026_07_SOURCE_VERSION,
        source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
        requires_complete_battlefield_graph=True,
        source_package=event_source_data.source_package_definition(),
        sequence=ChapterApprovedMissionSequence(
            sequence_id="warhammer-event-mission-sequence",
            steps=tuple(
                step.step_id for step in event_source_data.mission_sequence_descriptor().steps
            ),
            source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
        ),
        deployment_maps=deployment_maps,
        terrain_layout_templates=terrain_layouts,
        terrain_area_footprint_templates=(event_source_data.terrain_area_footprint_templates()),
        terrain_feature_presets=event_source_data.terrain_feature_presets(),
        battlefield_layouts=event_source_data.battlefield_layout_definitions(),
        mission_deck=MissionDeckDefinition(
            mission_deck_id="warhammer-event-companion-v1-strike-force",
            primary_mission_ids=tuple(mission.primary_mission_id for mission in primary_missions),
            secondary_mission_ids=tuple(
                mission.secondary_mission_id for mission in secondary_missions
            ),
            challenger_card_ids=tuple(card.challenger_card_id for card in challenger_cards),
            deployment_map_ids=tuple(
                deployment_map.deployment_map_id for deployment_map in deployment_maps
            ),
            source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
        ),
        primary_missions=primary_missions,
        secondary_missions=secondary_missions,
        mission_actions=mission_actions,
        challenger_cards=challenger_cards,
        force_dispositions=force_dispositions,
        primary_mission_matrix_cells=_primary_mission_matrix_cells(
            rows=event_source_data.primary_mission_matrix_rows(),
            battlefield_layout_rows=event_source_data.primary_mission_matrix_rows(),
            source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
        ),
        mission_pool_entries=_mission_pool_entries(
            rows=event_source_data.battlefield_layout_rows(),
            matrix_rows=event_source_data.primary_mission_matrix_rows(),
            source_id=EVENT_COMPANION_2026_07_SOURCE_ID,
        ),
        scoring_caps=TournamentScoringCaps(
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            battle_ready_vp=10,
            total_vp_cap=scoring.total_vp_cap,
            source_id=f"{EVENT_COMPANION_2026_07_SOURCE_ID}:tournament-scoring",
        ),
        scoring=MissionPackScoringDefinition(
            game_length_battle_rounds=scoring.game_length_battle_rounds,
            primary_scoring_phase=scoring.primary_scoring_phase,
            primary_scoring_timing=scoring.primary_scoring_timing,
            secondary_vp_per_score=scoring.secondary_vp_per_score,
            mission_action_vp=scoring.mission_action_vp,
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            total_vp_cap=scoring.total_vp_cap,
            secondary_max_vp_per_turn=scoring.secondary_max_vp_per_turn,
            secondary_vp_cap_scope=scoring.secondary_vp_cap_scope,
            end_of_round_scoring_windows=scoring.end_of_round_scoring_windows,
            end_of_game_scoring_windows=scoring.end_of_game_scoring_windows,
            reserve_destruction_timing=scoring.reserve_destruction_timing,
            reserve_destruction_battle_round=scoring.reserve_destruction_battle_round,
            reserve_destruction_excludes_during_battle_strategic_reserves=(
                scoring.reserve_destruction_excludes_during_battle_strategic_reserves
            ),
            reserve_destruction_only_declare_battle_formations=(
                scoring.reserve_destruction_only_declare_battle_formations
            ),
            source_id=f"{EVENT_COMPANION_2026_07_SOURCE_ID}:scoring",
        ),
    )


@cache
def warhammer_event_companion_2026_12_mission_pack() -> MissionPackDefinition:
    """Tournament Companion v1.4 with its own registered source and map graph."""
    templates = event_source_data.terrain_area_footprint_templates()
    presets = event_source_data.terrain_feature_presets()
    package = december.source_package_definition()
    layouts, rail, pipes = december.catalog()
    templates = (*templates, rail)
    presets = (*presets, pipes)
    deployment_maps = _deployment_maps_from_typed_battlefield_layouts(
        typed_battlefield_layouts=layouts
    )
    terrain_layouts = _terrain_layouts_from_typed_battlefield_layouts(
        typed_battlefield_layouts=layouts
    )
    primaries = december.primary_mission_rows()
    source_id = package.source_package_id
    primary_missions = _primary_missions(
        rows=primaries,
        source_id=source_id,
    )
    secondary_missions = _secondary_missions(
        rows=event_source_data.secondary_mission_rows(),
        source_id=source_id,
    )
    mission_actions = _mission_actions(
        rows=event_source_data.mission_action_rows(),
        source_id=source_id,
    )
    challenger_cards = _challenger_cards(source_id=source_id)
    force_dispositions = _force_dispositions(
        rows=event_source_data.force_disposition_rows(),
        source_id=source_id,
    )
    scoring = event_source_data.mission_pack_scoring_row()
    return MissionPackDefinition(
        mission_pack_id=package.mission_pack_id,
        name=f"Warhammer Event Companion v{package.source_version}",
        source_version=package.source_version,
        source_id=source_id,
        requires_complete_battlefield_graph=True,
        source_package=package,
        sequence=ChapterApprovedMissionSequence(
            sequence_id="warhammer-event-mission-sequence",
            steps=tuple(
                step.step_id for step in event_source_data.mission_sequence_descriptor().steps
            ),
            source_id=source_id,
        ),
        deployment_maps=deployment_maps,
        terrain_layout_templates=terrain_layouts,
        terrain_area_footprint_templates=templates,
        terrain_feature_presets=presets,
        battlefield_layouts=layouts,
        mission_deck=MissionDeckDefinition(
            mission_deck_id="warhammer-event-companion-v1-strike-force",
            primary_mission_ids=tuple(mission.primary_mission_id for mission in primary_missions),
            secondary_mission_ids=tuple(
                mission.secondary_mission_id for mission in secondary_missions
            ),
            challenger_card_ids=tuple(card.challenger_card_id for card in challenger_cards),
            deployment_map_ids=tuple(
                deployment_map.deployment_map_id for deployment_map in deployment_maps
            ),
            source_id=source_id,
        ),
        primary_missions=primary_missions,
        secondary_missions=secondary_missions,
        mission_actions=mission_actions,
        challenger_cards=challenger_cards,
        force_dispositions=force_dispositions,
        primary_mission_matrix_cells=_primary_mission_matrix_cells(
            rows=event_source_data.primary_mission_matrix_rows(),
            battlefield_layout_rows=event_source_data.primary_mission_matrix_rows(),
            source_id=source_id,
        ),
        mission_pool_entries=_mission_pool_entries(
            rows=event_source_data.battlefield_layout_rows(),
            matrix_rows=event_source_data.primary_mission_matrix_rows(),
            source_id=source_id,
        ),
        scoring_caps=TournamentScoringCaps(
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            battle_ready_vp=10,
            total_vp_cap=scoring.total_vp_cap,
            source_id=f"{source_id}:tournament-scoring",
        ),
        scoring=MissionPackScoringDefinition(
            game_length_battle_rounds=scoring.game_length_battle_rounds,
            primary_scoring_phase=scoring.primary_scoring_phase,
            primary_scoring_timing=scoring.primary_scoring_timing,
            secondary_vp_per_score=scoring.secondary_vp_per_score,
            mission_action_vp=scoring.mission_action_vp,
            primary_vp_cap=scoring.primary_vp_cap,
            secondary_vp_cap=scoring.secondary_vp_cap,
            total_vp_cap=scoring.total_vp_cap,
            secondary_max_vp_per_turn=scoring.secondary_max_vp_per_turn,
            secondary_vp_cap_scope=scoring.secondary_vp_cap_scope,
            end_of_round_scoring_windows=scoring.end_of_round_scoring_windows,
            end_of_game_scoring_windows=scoring.end_of_game_scoring_windows,
            reserve_destruction_timing=scoring.reserve_destruction_timing,
            reserve_destruction_battle_round=scoring.reserve_destruction_battle_round,
            reserve_destruction_excludes_during_battle_strategic_reserves=(
                scoring.reserve_destruction_excludes_during_battle_strategic_reserves
            ),
            reserve_destruction_only_declare_battle_formations=(
                scoring.reserve_destruction_only_declare_battle_formations
            ),
            source_id=f"{source_id}:scoring",
        ),
    )


def _deployment_maps(
    *,
    rows: tuple[source_data.SourceBattlefieldLayoutRow, ...],
    source_id: str,
) -> tuple[DeploymentMapDefinition, ...]:
    return tuple(_deployment_map_from_battlefield_layout(row, source_id=source_id) for row in rows)


@cache
def stage4_pickup_mission_packs() -> tuple[MissionPackDefinition, ...]:
    releases = load_pickup_releases()
    if not releases:
        return ()
    base = warhammer_event_companion_2026_07_mission_pack()
    packs: list[MissionPackDefinition] = []
    for release in releases:
        layouts = tuple(record.layout for record in release.records)
        packs.append(
            pickup_pack_from_release(
                base=base,
                release=release,
                deployment_maps=_deployment_maps_from_typed_battlefield_layouts(
                    typed_battlefield_layouts=layouts,
                ),
                terrain_layouts=_terrain_layouts_from_typed_battlefield_layouts(
                    typed_battlefield_layouts=layouts,
                ),
            )
        )
    return tuple(packs)


def _chapter_approved_typed_event_layouts(
    layouts: tuple[BattlefieldLayoutDefinition, ...],
) -> tuple[BattlefieldLayoutDefinition, ...]:
    layouts_by_id = {layout.battlefield_layout_id: layout for layout in layouts}
    if len(layouts_by_id) != len(layouts):
        raise MissionPackError("Event battlefield layouts must not contain duplicate IDs.")
    missing_layout_ids = _CHAPTER_APPROVED_TYPED_EVENT_LAYOUT_IDS - set(layouts_by_id)
    if missing_layout_ids:
        raise MissionPackError(
            "Chapter Approved typed Event battlefield layouts are missing IDs: "
            f"{', '.join(sorted(missing_layout_ids))}."
        )
    return tuple(
        layouts_by_id[layout_id] for layout_id in sorted(_CHAPTER_APPROVED_TYPED_EVENT_LAYOUT_IDS)
    )


def _deployment_map_from_battlefield_layout(
    row: source_data.SourceBattlefieldLayoutRow,
    *,
    source_id: str,
) -> DeploymentMapDefinition:
    return DeploymentMapDefinition(
        deployment_map_id=row.deployment_map_id,
        name=row.name,
        battlefield_width_inches=row.battlefield_width_inches,
        battlefield_depth_inches=row.battlefield_depth_inches,
        objective_markers=tuple(
            ObjectiveMarkerDefinition(
                objective_marker_id=objective.objective_marker_id,
                name=objective.name,
                objective_role=objective_marker_role_from_token(objective.objective_kind),
                x_inches=objective.x_inches,
                y_inches=objective.y_inches,
                source_id=(
                    f"{source_id}:battlefield-layout:"
                    f"{row.battlefield_layout_id}:objective:{objective.objective_marker_id}"
                ),
            )
            for objective in row.objective_markers
        ),
        deployment_zones=tuple(
            DeploymentZone(
                deployment_zone_id=zone.deployment_zone_id,
                player_id=zone.player_role,
                shape=zone.shape,
            )
            for zone in row.deployment_zones
        ),
        source_id=(f"{source_id}:battlefield-layout:{row.battlefield_layout_id}:deployment-map"),
    )


def _deployment_maps_from_typed_battlefield_layouts(
    *,
    typed_battlefield_layouts: tuple[BattlefieldLayoutDefinition, ...],
) -> tuple[DeploymentMapDefinition, ...]:
    return tuple(
        DeploymentMapDefinition(
            deployment_map_id=layout.deployment_map_id,
            name=layout.name,
            battlefield_width_inches=layout.battlefield_width_inches,
            battlefield_depth_inches=layout.battlefield_depth_inches,
            objective_markers=layout.objective_markers,
            deployment_zones=layout.deployment_zones,
            source_id=f"{layout.source_id}:deployment-map",
        )
        for layout in typed_battlefield_layouts
    )


def _terrain_layouts(
    *,
    rows: tuple[source_data.SourceBattlefieldLayoutRow, ...],
    source_id: str,
) -> tuple[TerrainLayoutTemplate, ...]:
    return tuple(_terrain_layout_from_battlefield_layout(row, source_id=source_id) for row in rows)


def _terrain_layout_from_battlefield_layout(
    row: source_data.SourceBattlefieldLayoutRow,
    *,
    source_id: str,
) -> TerrainLayoutTemplate:
    layout_source_id = f"{source_id}:battlefield-layout:{row.battlefield_layout_id}:terrain-layout"
    return TerrainLayoutTemplate(
        terrain_layout_id=row.terrain_layout_id,
        name=row.name,
        battlefield_width_inches=row.battlefield_width_inches,
        battlefield_depth_inches=row.battlefield_depth_inches,
        terrain_features=tuple(
            _terrain_feature_from_battlefield_layout(
                layout=row,
                feature=feature,
                source_id=source_id,
            )
            for feature in row.terrain_features
        ),
        source_id=layout_source_id,
    )


def _terrain_layouts_from_typed_battlefield_layouts(
    *,
    typed_battlefield_layouts: tuple[BattlefieldLayoutDefinition, ...],
) -> tuple[TerrainLayoutTemplate, ...]:
    return tuple(
        TerrainLayoutTemplate(
            terrain_layout_id=layout.terrain_layout_id,
            name=layout.name,
            battlefield_width_inches=layout.battlefield_width_inches,
            battlefield_depth_inches=layout.battlefield_depth_inches,
            terrain_features=(),
            source_id=f"{layout.source_id}:terrain-layout",
        )
        for layout in typed_battlefield_layouts
    )


def _terrain_feature_from_battlefield_layout(
    *,
    layout: source_data.SourceBattlefieldLayoutRow,
    feature: source_battlefield_rows.SourceBattlefieldTerrainFeatureRow,
    source_id: str,
) -> TerrainFeatureTemplate:
    feature_source_id = (
        f"{source_id}:battlefield-layout:"
        f"{layout.battlefield_layout_id}:terrain:{feature.feature_id}"
    )
    if feature.feature_kind == TerrainFeatureKind.RUINS.value:
        return _ruins_feature(
            feature_id=feature.feature_id,
            x=feature.footprint_center_x_inches,
            y=feature.footprint_center_y_inches,
            width=feature.footprint_width_inches,
            depth=feature.footprint_depth_inches,
            rules_footprint_polygon=feature.rules_footprint_polygon,
            display_geometry=feature.display_geometry,
            source_id=feature_source_id,
        )
    return TerrainFeatureTemplate(
        feature_id=feature.feature_id,
        feature_kind=TerrainFeatureKind(feature.feature_kind),
        footprint_center_x_inches=feature.footprint_center_x_inches,
        footprint_center_y_inches=feature.footprint_center_y_inches,
        footprint_width_inches=feature.footprint_width_inches,
        footprint_depth_inches=feature.footprint_depth_inches,
        rules_footprint_polygon=feature.rules_footprint_polygon,
        display_geometry=feature.display_geometry,
        walls=(),
        floors=(),
        source_id=feature_source_id,
    )


def _ruins_feature(
    *,
    feature_id: str,
    x: float,
    y: float,
    width: float,
    depth: float,
    rules_footprint_polygon: tuple[TerrainDisplayPoint, ...],
    display_geometry: TerrainDisplayGeometry,
    source_id: str,
) -> TerrainFeatureTemplate:
    half_width = width / 2.0
    half_depth = depth / 2.0
    wall_thickness = 0.12
    return TerrainFeatureTemplate(
        feature_id=feature_id,
        feature_kind=TerrainFeatureKind.RUINS,
        footprint_center_x_inches=x,
        footprint_center_y_inches=y,
        footprint_width_inches=width,
        footprint_depth_inches=depth,
        rules_footprint_polygon=rules_footprint_polygon,
        display_geometry=display_geometry,
        walls=(
            TerrainWallTemplate(
                wall_id="east-wall",
                center_x_inches=x + half_width - (wall_thickness / 2.0),
                center_y_inches=y,
                bottom_z_inches=0.0,
                width_inches=wall_thickness,
                depth_inches=half_depth * 2.0,
                height_inches=3.0,
            ),
            TerrainWallTemplate(
                wall_id="north-wall",
                center_x_inches=x,
                center_y_inches=y + half_depth - (wall_thickness / 2.0),
                bottom_z_inches=0.0,
                width_inches=half_width * 2.0,
                depth_inches=wall_thickness,
                height_inches=3.0,
            ),
        ),
        floors=(
            TerrainFloorTemplate(
                floor_id="ground-floor",
                center_x_inches=x,
                center_y_inches=y,
                bottom_z_inches=0.0,
                width_inches=half_width * 2.0,
                depth_inches=half_depth * 2.0,
                thickness_inches=0.12,
            ),
            TerrainFloorTemplate(
                floor_id="upper-floor",
                center_x_inches=x,
                center_y_inches=y,
                bottom_z_inches=3.0,
                width_inches=max(0.12, width - 2.0),
                depth_inches=max(0.12, depth - 2.0),
                thickness_inches=0.12,
            ),
        ),
        source_id=source_id,
    )


def _primary_missions(
    *,
    rows: tuple[source_data.SourcePrimaryMissionRow, ...],
    source_id: str,
) -> tuple[PrimaryMissionDefinition, ...]:
    return tuple(
        PrimaryMissionDefinition(
            primary_mission_id=row.primary_mission_id,
            name=row.name,
            max_vp_per_turn=row.max_vp_per_turn,
            scoring_kind=row.scoring_kind,
            vp_per_controlled_objective=row.vp_per_controlled_objective,
            scoring_rules=_scoring_rules(
                row.scoring_rules,
                source_prefix=f"{source_id}:primary:{row.primary_mission_id}",
            ),
            source_id=f"{source_id}:primary:{row.primary_mission_id}",
        )
        for row in rows
    )


def _secondary_missions(
    *,
    rows: tuple[source_data.SourceSecondaryMissionRow, ...],
    source_id: str,
) -> tuple[SecondaryMissionDefinition, ...]:
    return tuple(
        SecondaryMissionDefinition(
            secondary_mission_id=row.secondary_mission_id,
            name=row.name,
            availability=SecondaryMissionAvailability(row.availability),
            tournament_fixed_allowed=row.tournament_fixed_allowed,
            scoring_rules=_scoring_rules(
                row.scoring_rules,
                source_prefix=f"{source_id}:secondary:{row.secondary_mission_id}",
            ),
            source_id=f"{source_id}:secondary:{row.secondary_mission_id}",
        )
        for row in rows
    )


def _force_dispositions(
    *,
    rows: tuple[source_data.SourceForceDispositionRow, ...],
    source_id: str,
) -> tuple[ForceDispositionDefinition, ...]:
    return tuple(
        ForceDispositionDefinition(
            force_disposition_id=row.force_disposition_id,
            name=row.name,
            source_id=f"{source_id}:force-disposition:{row.force_disposition_id}",
        )
        for row in rows
    )


def _primary_mission_matrix_cells(
    *,
    rows: tuple[source_data.SourcePrimaryMissionMatrixCellRow, ...],
    battlefield_layout_rows: tuple[source_data.SourcePrimaryMissionMatrixCellRow, ...],
    source_id: str,
) -> tuple[PrimaryMissionMatrixCell, ...]:
    battlefield_layout_ids_by_cell = {
        (row.player_force_disposition_id, row.opponent_force_disposition_id): (
            row.battlefield_layout_ids
        )
        for row in battlefield_layout_rows
    }
    if len(battlefield_layout_ids_by_cell) != len(battlefield_layout_rows):
        raise MissionPackError(
            "Primary mission battlefield layout rows must not duplicate matrix cells."
        )
    row_keys = {
        (row.player_force_disposition_id, row.opponent_force_disposition_id) for row in rows
    }
    if set(battlefield_layout_ids_by_cell) != row_keys:
        raise MissionPackError(
            "Primary mission matrix rows and battlefield layout rows must define identical cells."
        )
    return tuple(
        PrimaryMissionMatrixCell(
            player_force_disposition_id=row.player_force_disposition_id,
            opponent_force_disposition_id=row.opponent_force_disposition_id,
            primary_mission_id=row.primary_mission_id,
            battlefield_layout_ids=battlefield_layout_ids_by_cell[
                (row.player_force_disposition_id, row.opponent_force_disposition_id)
            ],
            source_status=MissionSourceStatus(row.source_status),
            source_id=(
                f"{source_id}:primary-mission-matrix:"
                f"{row.player_force_disposition_id}:"
                f"{row.opponent_force_disposition_id}"
            ),
        )
        for row in rows
    )


def _mission_actions(
    *,
    rows: tuple[source_data.SourceMissionActionRow, ...],
    source_id: str,
) -> tuple[MissionActionDefinition, ...]:
    return tuple(
        MissionActionDefinition(
            mission_action_id=row.mission_action_id,
            mission_id=row.mission_id,
            mission_kind=row.mission_kind,
            name=row.name,
            start_phase=row.start_phase,
            start_timing=row.start_timing,
            completion_timing=row.completion_timing,
            eligible_unit_policy=row.eligible_unit_policy,
            target_policy=row.target_policy,
            interruption_conditions=row.interruption_conditions,
            victory_points=row.victory_points,
            scoring_source_id=row.scoring_source_id,
            source_id=f"{source_id}:action:{row.mission_action_id}",
        )
        for row in rows
    )


def _scoring_rules(
    rows: tuple[source_data.SourceScoringRuleRow, ...],
    *,
    source_prefix: str,
) -> tuple[MissionScoringRuleDefinition, ...]:
    return tuple(
        MissionScoringRuleDefinition(
            rule_id=row.rule_id,
            timing=row.timing,
            source_kind=row.source_kind,
            victory_points=row.victory_points,
            cap=row.cap,
            condition=row.condition,
            resolution_mode=mission_scoring_resolution_mode_from_token(row.resolution_mode),
            resolution_group_id=row.resolution_group_id,
            source_id=f"{source_prefix}:scoring-rule:{row.rule_id}",
        )
        for row in rows
    )


def _challenger_cards(*, source_id: str) -> tuple[ChallengerCardDefinition, ...]:
    cards = (
        ("all-in", "All In"),
        ("burst-of-speed", "Burst of Speed"),
        ("force-a-breach", "Force a Breach"),
        ("great-haste", "Great Haste"),
        ("harboured-power", "Harboured Power"),
        ("opportunistic-strike", "Opportunistic Strike"),
        ("pivotal-moment", "Pivotal Moment"),
        ("renewed-focus", "Renewed Focus"),
        ("strategic-retreat", "Strategic Retreat"),
    )
    return tuple(
        ChallengerCardDefinition(
            challenger_card_id=card_id,
            name=name,
            source_id=f"{source_id}:challenger:{card_id}",
        )
        for card_id, name in cards
    )


def _mission_pool_entries(
    *,
    rows: tuple[source_data.SourceBattlefieldLayoutRow, ...],
    matrix_rows: tuple[source_data.SourcePrimaryMissionMatrixCellRow, ...],
    source_id: str,
) -> tuple[MissionPoolEntry, ...]:
    matrix_by_pair = {
        (row.player_force_disposition_id, row.opponent_force_disposition_id): row
        for row in matrix_rows
    }
    if len(matrix_by_pair) != len(matrix_rows):
        raise MissionPackError("Primary mission matrix rows must not duplicate directions.")
    entries: list[MissionPoolEntry] = []
    for row in rows:
        player_matrix_row = matrix_by_pair.get(
            (row.player_force_disposition_id, row.opponent_force_disposition_id)
        )
        opponent_matrix_row = matrix_by_pair.get(
            (row.opponent_force_disposition_id, row.player_force_disposition_id)
        )
        if player_matrix_row is None or opponent_matrix_row is None:
            raise MissionPackError(
                "Battlefield layout row is missing a directional Primary mission matrix row."
            )
        if row.primary_mission_id != player_matrix_row.primary_mission_id:
            raise MissionPackError(
                "Battlefield layout row Primary mission drifted from the directional matrix."
            )
        entries.append(
            MissionPoolEntry(
                mission_pool_entry_id=f"mission-{row.battlefield_layout_id}",
                player_force_disposition_id=row.player_force_disposition_id,
                opponent_force_disposition_id=row.opponent_force_disposition_id,
                player_primary_mission_id=player_matrix_row.primary_mission_id,
                opponent_primary_mission_id=opponent_matrix_row.primary_mission_id,
                deployment_map_id=row.deployment_map_id,
                terrain_layout_ids=(row.terrain_layout_id,),
                source_id=(
                    f"{source_id}:battlefield-layout:{row.battlefield_layout_id}:mission-pool"
                ),
            )
        )
    return tuple(sorted(entries, key=lambda entry: entry.mission_pool_entry_id))
