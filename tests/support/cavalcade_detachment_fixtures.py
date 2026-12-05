"""Shared Cavalcade scenarios and physical premises for lifecycle tests."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from math import cos, radians, sin
from typing import cast

from tests.deployment_submission_helpers import submit_all_deployments_if_pending
from tests.phase10o_fall_back_helpers import (
    decision_request,
    fall_back_deployment_pose,
    fall_back_state,
)
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.catalog_package_fixtures import bloodcrushers_package

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import (
    DatasheetDefinition,
    DatasheetKeywordSet,
    DatasheetWargearOption,
)
from warhammer40k_core.core.detachment import (
    DetachmentDefinition,
    EnhancementDefinition,
    EnhancementSubtype,
)
from warhammer40k_core.core.detachment import (
    StratagemDefinition as CatalogStratagemDefinition,
)
from warhammer40k_core.core.faction import FactionDefinition
from warhammer40k_core.core.ruleset_descriptor import (
    RulesetDescriptor,
)
from warhammer40k_core.engine.army_mustering import (
    ArmyMusterRequest,
    EnhancementAssignment,
)
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelDisplacementKind,
    ModelDisplacementRecord,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import (
    CommandPointGainStatus,
    CommandPointSourceKind,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import (
    PARAMETERIZED_DECISION_OPTION_ID,
    DecisionRequest,
)
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos import (  # noqa: E501
    enhancements,
    rule,
    stratagems,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_proposals import (
    PLACEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.movement import (
    SELECT_MOVEMENT_UNIT_DECISION_TYPE,
    FallBackModeKind,
    MovementPhaseActionKind,
)
from warhammer40k_core.engine.reserve_declarations import (
    SELECT_RESERVE_DECLARATION_DECISION_TYPE,
)
from warhammer40k_core.engine.reserves import (
    ReserveUnitPointValue,
)
from warhammer40k_core.engine.setup_flow import SECONDARY_MISSION_DECISION_TYPE
from warhammer40k_core.engine.stratagems import (
    STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE,
    stratagem_decline_payload,
)
from warhammer40k_core.engine.wargear_selections import (
    ModelProfileSelection,
    WargearSelection,
)
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import (
    TerrainFeatureDefinition,
    TerrainFeatureKind,
    TerrainWallDefinition,
)
from warhammer40k_core.rules.mission_pack_import import (
    chapter_approved_2026_27_mission_pack,
    warhammer_event_companion_2026_07_mission_pack,
)

CAVALCADE_TEST_DATASHEET_ID = "phase17g-cavalcade-mounted-daemon"
CAVALCADE_UNIT_ID = "army-alpha:intercessor-unit-1"
_BLOODCRUSHERS_UNIT_SELECTION_ID = "bloodcrushers-1"
BLOODCRUSHERS_UNIT_ID = f"army-alpha:{_BLOODCRUSHERS_UNIT_SELECTION_ID}"
CAVALCADE_RESERVE_UNIT_ID = "army-alpha:reserve-unit"
ENEMY_UNIT_ID = "army-beta:intercessor-unit-2"
_PHASE17N_EXACT_LAYOUT_ID = "purge-the-foe-vs-purge-the-foe-layout-1"
_PHASE17N_EXACT_POOL_ENTRY_ID = "mission-purge-the-foe-vs-purge-the-foe-layout-1"
_PHASE17N_TRAVERSAL_RUIN_ID = f"{_PHASE17N_EXACT_LAYOUT_ID}-terrain-area-07-component-01"
_WARP_RIDERS_TRAVERSAL_DISTANCE_INCHES = 6.5
ORDERED_FALL_BACK_OPTION_ID = (
    f"{MovementPhaseActionKind.FALL_BACK.value}:{FallBackModeKind.ORDERED_RETREAT.value}"
)


def move_enemy_unit_into_coherent_side_engagement(lifecycle: GameLifecycle) -> None:
    state = fall_back_state(lifecycle)
    battlefield = state.battlefield_state
    if battlefield is None:
        raise AssertionError("test state requires battlefield_state")
    friendly = battlefield.unit_placement_by_id(CAVALCADE_UNIT_ID)
    enemy = battlefield.unit_placement_by_id(ENEMY_UNIT_ID)
    target_x = friendly.model_placements[0].pose.position.x - 2.0
    first_enemy_pose = enemy.model_placements[0].pose
    second_enemy_pose = enemy.model_placements[1].pose
    spacing = second_enemy_pose.position.x - first_enemy_pose.position.x
    updated_enemy = enemy.with_model_placements(
        tuple(
            placement.with_pose(
                Pose.at(
                    target_x,
                    friendly.model_placements[0].pose.position.y + (index * spacing),
                    placement.pose.position.z,
                    facing_degrees=placement.pose.facing.degrees,
                )
            )
            for index, placement in enumerate(enemy.model_placements)
        )
    )
    transition = BattlefieldTransitionBatch(
        displacements=tuple(
            ModelDisplacementRecord(
                model_instance_id=before.model_instance_id,
                displacement_kind=ModelDisplacementKind.TRIGGERED_MOVE,
                start_pose=before.pose,
                end_pose=after.pose,
                path_witness=PathWitness.for_paths(
                    ((before.model_instance_id, (before.pose, after.pose)),)
                ),
                source_phase=BattlePhase.MOVEMENT.value,
                source_step="triggered_movement",
                source_rule_id="test:phase17g:inescapable:engagement-fixture",
            )
            for before, after in zip(
                enemy.model_placements,
                updated_enemy.model_placements,
                strict=True,
            )
        )
    )
    lifecycle.decision_controller.event_log.append(
        "triggered_movement_resolved",
        {
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": state.active_player_id,
            "phase": BattlePhase.MOVEMENT.value,
            "unit_instance_id": ENEMY_UNIT_ID,
            "triggered_movement_kind": "reactive",
            "source_rule_id": "test:phase17g:inescapable:engagement-fixture",
            "phase_body_status": "triggered_movement_resolved",
            "transition_batch": transition.to_payload(),
        },
    )
    state.replace_battlefield_state(battlefield.with_unit_placement(updated_enemy))


def rehydrate_lifecycle_with_empty_decisions(lifecycle: GameLifecycle) -> GameLifecycle:
    payload = lifecycle.to_payload()
    payload["decisions"]["queue"] = DecisionController().to_payload()["queue"]
    return GameLifecycle.from_payload(payload)


def advance_to_movement_unit_selection_with_reserve(
    config: GameConfig,
    *,
    pose_factory: Callable[[int, str, str], Pose] | None = None,
) -> tuple[GameLifecycle, LifecycleStatus]:
    lifecycle = GameLifecycle()
    lifecycle.start(config)
    status = lifecycle.advance_until_decision_or_terminal()
    secondary_index = 1
    while (
        status.decision_request is not None
        and status.decision_request.decision_type == SECONDARY_MISSION_DECISION_TYPE
    ):
        request = decision_request(status)
        status = lifecycle.submit_decision(
            DecisionResult.for_request(
                result_id=f"phase17g-reserve-secondary-{secondary_index:06d}",
                request=request,
                selected_option_id="fixed:assassination:bring_it_down",
            )
        )
        secondary_index += 1
    reserve_index = 1
    while (
        status.decision_request is not None
        and status.decision_request.decision_type == SELECT_RESERVE_DECLARATION_DECISION_TYPE
    ):
        request = decision_request(status)
        declare_option_id = f"declare_strategic_reserves:{CAVALCADE_RESERVE_UNIT_ID}"
        option_ids = {option.option_id for option in request.options}
        selected_option_id = (
            declare_option_id
            if declare_option_id in option_ids
            else "complete_reserve_declarations"
        )
        status = lifecycle.submit_decision(
            DecisionResult.for_request(
                result_id=f"phase17g-reserve-declaration-{reserve_index:06d}",
                request=request,
                selected_option_id=selected_option_id,
            )
        )
        reserve_index += 1
    movement_status = submit_all_deployments_if_pending(
        lifecycle,
        status,
        result_id_prefix="phase17g-reserve-deploy",
        pose_factory=pose_factory,
    )
    assert decision_request(movement_status).decision_type == SELECT_MOVEMENT_UNIT_DECISION_TYPE
    return lifecycle, movement_status


def cavalcade_config(
    *,
    apocalyptic_steeds: bool = False,
    soul_shattering_charge: bool = False,
    friendly_keywords: tuple[str, ...] = (rule.MOUNTED, "Khorne"),
    enemy_faction_id: str = "core-marine-force",
    enemy_detachment_id: str = "core-combined-arms",
    enemy_datasheet_id: str = "core-intercessor-like-infantry",
    turn_order: tuple[str, str] = ("player-a", "player-b"),
    include_reserve_unit: bool = False,
) -> GameConfig:
    catalog = cavalcade_catalog(friendly_keywords=friendly_keywords)
    return GameConfig(
        game_id="phase17g-cavalcade-unholy-avalanche",
        private_rng_seed="a1" * 32,
        allow_legacy_non_strict_rosters=True,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh(
            descriptor_version="core-v2-phase17g-cavalcade-test"
        ),
        army_catalog=catalog,
        army_muster_requests=(
            army_muster_request(
                catalog=catalog,
                army_id="army-alpha",
                player_id="player-a",
                faction_id=rule.CHAOS_DAEMONS_FACTION_ID,
                detachment_id=rule.CAVALCADE_DETACHMENT_ID,
                unit_selection_id="intercessor-unit-1",
                datasheet_id=CAVALCADE_TEST_DATASHEET_ID,
                apocalyptic_steeds=apocalyptic_steeds,
                soul_shattering_charge=soul_shattering_charge,
                extra_unit_selection_ids=("reserve-unit",) if include_reserve_unit else (),
            ),
            army_muster_request(
                catalog=catalog,
                army_id="army-beta",
                player_id="player-b",
                faction_id=enemy_faction_id,
                detachment_id=enemy_detachment_id,
                unit_selection_id="intercessor-unit-2",
                datasheet_id=enemy_datasheet_id,
            ),
        ),
        player_ids=("player-a", "player-b"),
        turn_order=turn_order,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission_setup(),
        reserve_unit_points=(
            (
                ReserveUnitPointValue(
                    unit_instance_id=CAVALCADE_RESERVE_UNIT_ID,
                    points=100,
                    source_id="phase17g:test:cavalcade-reserve-unit:points",
                ),
            )
            if include_reserve_unit
            else ()
        ),
    )


def bloodcrushers_cavalcade_config_with_traversal_ruins() -> GameConfig:
    config = cavalcade_config()
    source_package = bloodcrushers_package()
    source_catalog = source_package.army_catalog
    bloodcrushers_datasheet = source_catalog.datasheet_by_id("000001115")
    catalog = replace(
        config.army_catalog,
        datasheets=(
            *(
                datasheet
                for datasheet in config.army_catalog.datasheets
                if datasheet.datasheet_id != CAVALCADE_TEST_DATASHEET_ID
            ),
            bloodcrushers_datasheet,
        ),
        wargear=(*config.army_catalog.wargear, *source_catalog.wargear),
        detachments=tuple(
            replace(detachment, unit_datasheet_ids=(bloodcrushers_datasheet.datasheet_id,))
            if detachment.detachment_id == rule.CAVALCADE_DETACHMENT_ID
            else detachment
            for detachment in config.army_catalog.detachments
        ),
    )
    player_a_request, player_b_request = config.army_muster_requests
    bloodcrushers_request = replace(
        player_a_request,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        unit_selections=(
            UnitMusterSelection(
                unit_selection_id=_BLOODCRUSHERS_UNIT_SELECTION_ID,
                datasheet_id=bloodcrushers_datasheet.datasheet_id,
                model_profile_selections=(
                    ModelProfileSelection(
                        model_profile_id="000001115:bloodcrushers",
                        model_count=5,
                    ),
                    ModelProfileSelection(
                        model_profile_id="000001115:bloodhunter",
                        model_count=1,
                    ),
                ),
                wargear_selections=(
                    WargearSelection(
                        option_id="000001115:daemonic-icon:option-2",
                        model_profile_id="000001115:bloodcrushers",
                        wargear_ids=("000001115:daemonic-icon",),
                    ),
                    WargearSelection(
                        option_id="000001115:instrument-of-chaos:option-1",
                        model_profile_id="000001115:bloodcrushers",
                        wargear_ids=("000001115:instrument-of-chaos",),
                    ),
                ),
            ),
        ),
    )
    mission_setup = config.mission_setup
    if mission_setup is None:
        raise AssertionError("Cavalcade terrain test requires mission_setup")
    ruins = _exact_phase17n_warp_riders_ruin(
        battlefield_width_inches=mission_setup.battlefield_width_inches,
        battlefield_depth_inches=mission_setup.battlefield_depth_inches,
    )
    return replace(
        config,
        army_catalog=catalog,
        army_muster_requests=(bloodcrushers_request, player_b_request),
        model_geometries=source_package.model_geometries,
        mission_setup=replace(
            mission_setup,
            battlefield_layout_id=None,
            deployment_map_id="phase17g-cavalcade-map",
            terrain_layout_id="phase17g-cavalcade-layout",
            battlefield_regions=(),
            terrain_areas=(),
            objective_terrain_areas=(),
            terrain_features=(ruins,),
        ),
    )


def cavalcade_catalog(
    *,
    friendly_keywords: tuple[str, ...] = (rule.MOUNTED, "Khorne"),
) -> ArmyCatalog:
    base_catalog = ArmyCatalog.phase9a_canonical_content_pack()
    base_datasheet = base_catalog.datasheet_by_id("core-intercessor-like-infantry")
    daemon_datasheet = _cavalcade_datasheet(base_datasheet, keywords=friendly_keywords)
    return replace(
        base_catalog,
        datasheets=(*base_catalog.datasheets, daemon_datasheet),
        factions=(
            *base_catalog.factions,
            FactionDefinition(
                faction_id=rule.CHAOS_DAEMONS_FACTION_ID,
                name="Chaos Daemons",
                faction_keywords=("Legiones Daemonica",),
                source_ids=("gw-11e-faction-detachments-2026-27:faction:chaos-daemons",),
            ),
        ),
        detachments=(
            *base_catalog.detachments,
            DetachmentDefinition(
                canonical_detachment_id=rule.CAVALCADE_DETACHMENT_ID,
                detachment_id=rule.CAVALCADE_DETACHMENT_ID,
                name="Cavalcade of Chaos",
                faction_id=rule.CHAOS_DAEMONS_FACTION_ID,
                detachment_point_cost=1,
                unit_datasheet_ids=(CAVALCADE_TEST_DATASHEET_ID,),
                force_disposition_ids=(
                    "phase17g-force",
                    "take-and-hold",
                    "purge-the-foe",
                ),
                enhancement_ids=(
                    enhancements.ENHANCEMENT_ID,
                    enhancements.SOUL_SHATTERING_CHARGE_ENHANCEMENT_ID,
                ),
                stratagem_ids=(
                    stratagems.WARP_RIDERS_STRATAGEM_ID,
                    stratagems.FROM_BEYOND_THE_VEIL_STRATAGEM_ID,
                    stratagems.INESCAPABLE_MANIFESTATIONS_STRATAGEM_ID,
                ),
                source_ids=(
                    "gw-11e-faction-detachments-2026-27:detachment:"
                    "chaos-daemons:cavalcade-of-chaos",
                ),
            ),
        ),
        enhancements=(
            *base_catalog.enhancements,
            EnhancementDefinition(
                enhancement_id=enhancements.ENHANCEMENT_ID,
                name="Apocalyptic Steeds Upgrade",
                source_id=enhancements.APOCALYPTIC_STEEDS_SOURCE_RULE_ID,
                subtypes=(EnhancementSubtype.UPGRADE,),
                points=0,
                target_required_keywords=(rule.MOUNTED,),
                target_required_faction_keywords=(rule.LEGIONES_DAEMONICA,),
            ),
            EnhancementDefinition(
                enhancement_id=enhancements.SOUL_SHATTERING_CHARGE_ENHANCEMENT_ID,
                name="Soul-Shattering Charge Upgrade",
                source_id=enhancements.SOUL_SHATTERING_CHARGE_SOURCE_RULE_ID,
                subtypes=(EnhancementSubtype.UPGRADE,),
                points=0,
                target_required_keywords=(rule.MOUNTED,),
                target_required_faction_keywords=(rule.LEGIONES_DAEMONICA,),
            ),
        ),
        stratagems=(
            *base_catalog.stratagems,
            CatalogStratagemDefinition(
                stratagem_id=stratagems.WARP_RIDERS_STRATAGEM_ID,
                name="Warp-Riders",
                source_id=stratagems.WARP_RIDERS_SOURCE_RULE_ID,
                command_point_cost=1,
                timing_tags=("movement:selected-to-move",),
            ),
            CatalogStratagemDefinition(
                stratagem_id=stratagems.FROM_BEYOND_THE_VEIL_STRATAGEM_ID,
                name="From Beyond the Veil",
                source_id=stratagems.FROM_BEYOND_THE_VEIL_SOURCE_RULE_ID,
                command_point_cost=2,
                timing_tags=("movement:end-phase", "strategic-reserves:ingress"),
            ),
            CatalogStratagemDefinition(
                stratagem_id=stratagems.INESCAPABLE_MANIFESTATIONS_STRATAGEM_ID,
                name="Inescapable Manifestations",
                source_id=stratagems.INESCAPABLE_MANIFESTATIONS_SOURCE_RULE_ID,
                command_point_cost=1,
                timing_tags=("movement:selected-to-fall-back",),
            ),
        ),
    )


def _cavalcade_datasheet(
    base_datasheet: DatasheetDefinition,
    *,
    keywords: tuple[str, ...],
) -> DatasheetDefinition:
    return replace(
        base_datasheet,
        datasheet_id=CAVALCADE_TEST_DATASHEET_ID,
        name="Mounted Manifestation Daemon",
        keywords=DatasheetKeywordSet(
            keywords=keywords,
            faction_keywords=("Legiones Daemonica",),
        ),
        wargear_options=(
            *base_datasheet.wargear_options,
            DatasheetWargearOption(
                option_id=f"{CAVALCADE_TEST_DATASHEET_ID}:melee-wargear",
                model_profile_id="core-intercessor-like",
                default_wargear_ids=("core-leader-blade",),
                allowed_wargear_ids=("core-leader-blade",),
                min_selections=1,
                max_selections=1,
            ),
        ),
        attachment_eligibilities=(),
        source_ids=("phase17g:test:chaos-daemons:cavalcade-mounted-daemon",),
    )


def mission_setup() -> MissionSetup:
    return MissionSetup.from_mission_pack(
        mission_pack=chapter_approved_2026_27_mission_pack(),
        mission_pool_entry_id="mission-take-and-hold-vs-purge-the-foe-layout-3",
        terrain_layout_id="take-and-hold-vs-purge-the-foe-layout-3",
        attacker_player_id="player-a",
        attacker_force_disposition_id="take-and-hold",
        defender_player_id="player-b",
        defender_force_disposition_id="purge-the-foe",
    )


def army_muster_request(
    *,
    catalog: ArmyCatalog,
    army_id: str,
    player_id: str,
    faction_id: str,
    detachment_id: str,
    unit_selection_id: str,
    datasheet_id: str,
    apocalyptic_steeds: bool = False,
    soul_shattering_charge: bool = False,
    extra_unit_selection_ids: tuple[str, ...] = (),
) -> ArmyMusterRequest:
    selected_enhancement_ids = _selected_cavalcade_enhancement_ids(
        faction_id=faction_id,
        detachment_id=detachment_id,
        apocalyptic_steeds=apocalyptic_steeds,
        soul_shattering_charge=soul_shattering_charge,
    )
    return ArmyMusterRequest(
        army_id=army_id,
        player_id=player_id,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection(
            faction_id=faction_id,
            detachment_ids=(detachment_id,),
            enhancement_ids=selected_enhancement_ids,
        ),
        force_disposition_id=("take-and-hold" if player_id == "player-a" else "purge-the-foe"),
        unit_selections=(
            _unit_muster_selection(
                unit_selection_id=unit_selection_id,
                datasheet_id=datasheet_id,
            ),
            *(
                _unit_muster_selection(
                    unit_selection_id=extra_unit_selection_id,
                    datasheet_id=datasheet_id,
                )
                for extra_unit_selection_id in extra_unit_selection_ids
            ),
        ),
        enhancement_assignments=(
            tuple(
                EnhancementAssignment(
                    model_profile_id="core-intercessor-like",
                    model_index=1,
                    enhancement_id=enhancement_id,
                    target_unit_selection_id=unit_selection_id,
                    source_id=f"phase17g:test:{enhancement_id}:assignment",
                )
                for enhancement_id in selected_enhancement_ids
            )
        ),
    )


def _unit_muster_selection(
    *,
    unit_selection_id: str,
    datasheet_id: str,
) -> UnitMusterSelection:
    return UnitMusterSelection(
        unit_selection_id=unit_selection_id,
        datasheet_id=datasheet_id,
        model_profile_selections=(
            ModelProfileSelection(
                model_profile_id="core-intercessor-like",
                model_count=5,
            ),
        ),
    )


def _selected_cavalcade_enhancement_ids(
    *,
    faction_id: str,
    detachment_id: str,
    apocalyptic_steeds: bool,
    soul_shattering_charge: bool,
) -> tuple[str, ...]:
    if not (
        faction_id == rule.CHAOS_DAEMONS_FACTION_ID
        and detachment_id == rule.CAVALCADE_DETACHMENT_ID
    ):
        return ()
    selected: list[str] = []
    if apocalyptic_steeds:
        selected.append(enhancements.ENHANCEMENT_ID)
    if soul_shattering_charge:
        selected.append(enhancements.SOUL_SHATTERING_CHARGE_ENHANCEMENT_ID)
    return tuple(selected)


def place_warp_riders_ruins_traversal_positions(state: GameState) -> None:
    ruins = warp_riders_traversal_ruin_from_state(state)
    ground_wall = _longest_ground_wall(ruins)
    wall_rotation_radians = radians(ground_wall.rotation_degrees)
    tangent_x = cos(wall_rotation_radians)
    tangent_y = sin(wall_rotation_radians)
    traversal_dx, traversal_dy = warp_riders_ruins_traversal_vector(state)
    normal_x = traversal_dx / _WARP_RIDERS_TRAVERSAL_DISTANCE_INCHES
    normal_y = traversal_dy / _WARP_RIDERS_TRAVERSAL_DISTANCE_INCHES
    friendly_placement = _with_model_poses(
        require_unit_placement(state, BLOODCRUSHERS_UNIT_ID),
        poses=tuple(
            Pose.at(
                ground_wall.center_x_inches
                + ((index % 3) * 3.7 * tangent_x)
                - (traversal_dx / 2.0)
                + (((index // 3) - 0.5) * 2.2 * normal_x),
                ground_wall.center_y_inches
                + ((index % 3) * 3.7 * tangent_y)
                - (traversal_dy / 2.0)
                + (((index // 3) - 0.5) * 2.2 * normal_y),
                facing_degrees=ground_wall.rotation_degrees,
            )
            for index in range(6)
        ),
    )
    if state.battlefield_state is None:
        raise AssertionError("test state requires battlefield_state")
    state.replace_battlefield_state(state.battlefield_state.with_unit_placement(friendly_placement))


def _exact_phase17n_warp_riders_ruin(
    *,
    battlefield_width_inches: float,
    battlefield_depth_inches: float,
) -> TerrainFeatureDefinition:
    exact_setup = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id=_PHASE17N_EXACT_POOL_ENTRY_ID,
        attacker_player_id="player-a",
        attacker_force_disposition_id="purge-the-foe",
        defender_player_id="player-b",
        defender_force_disposition_id="purge-the-foe",
    )
    matching_ruins = tuple(
        feature
        for feature in exact_setup.terrain_features
        if feature.feature_kind is TerrainFeatureKind.RUINS
        and feature.feature_id == _PHASE17N_TRAVERSAL_RUIN_ID
    )
    if len(matching_ruins) != 1:
        raise AssertionError("Phase 17N exact layout requires the selected generated ruin")
    ruins = matching_ruins[0]
    min_x, min_y, max_x, max_y = ruins.bounds()
    if (
        min_x < 0.0
        or min_y < 0.0
        or max_x > battlefield_width_inches
        or max_y > battlefield_depth_inches
    ):
        raise AssertionError("Selected Phase 17N ruin must fit the test battlefield")
    return ruins


def warp_riders_traversal_ruin_from_state(state: GameState) -> TerrainFeatureDefinition:
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise AssertionError("Warp Riders traversal test requires battlefield state")
    ruins = tuple(
        feature
        for feature in battlefield_state.terrain_features
        if feature.feature_kind is TerrainFeatureKind.RUINS
    )
    if len(ruins) != 1:
        raise AssertionError("Warp Riders traversal test requires exactly one generated ruin")
    ruins_feature = ruins[0]
    if not ruins_feature.feature_id.startswith(_PHASE17N_EXACT_LAYOUT_ID):
        raise AssertionError("Warp Riders traversal ruin must come from the Phase 17N exact layout")
    if ruins_feature.source_id is None or ":battlefield-layout:" not in ruins_feature.source_id:
        raise AssertionError("Warp Riders traversal ruin requires Event Companion provenance")
    return ruins_feature


def _longest_ground_wall(ruins: TerrainFeatureDefinition) -> TerrainWallDefinition:
    ground_walls = tuple(wall for wall in ruins.walls if wall.bottom_z_inches == 0.0)
    if not ground_walls:
        raise AssertionError("Warp Riders traversal ruin requires a ground-floor wall")
    return max(ground_walls, key=lambda wall: wall.width_inches)


def warp_riders_ruins_traversal_vector(state: GameState) -> tuple[float, float]:
    ground_wall = _longest_ground_wall(warp_riders_traversal_ruin_from_state(state))
    wall_rotation_radians = radians(ground_wall.rotation_degrees)
    return (
        -sin(wall_rotation_radians) * _WARP_RIDERS_TRAVERSAL_DISTANCE_INCHES,
        cos(wall_rotation_radians) * _WARP_RIDERS_TRAVERSAL_DISTANCE_INCHES,
    )


def bloodcrushers_deployment_pose(
    index: int,
    player_id: str,
    model_instance_id: str,
) -> Pose:
    if model_instance_id.startswith(f"{BLOODCRUSHERS_UNIT_ID}:"):
        return Pose.at(
            3.0 + ((index % 2) * 4.0),
            20.0 + ((index // 2) * 2.2),
        )
    return fall_back_deployment_pose(index, player_id, model_instance_id)


def require_unit_placement(state: GameState, unit_instance_id: str) -> UnitPlacement:
    if state.battlefield_state is None:
        raise AssertionError("test state requires battlefield_state")
    return state.battlefield_state.unit_placement_by_id(unit_instance_id)


def strategic_reserve_placement(state: GameState, *, unit_instance_id: str) -> UnitPlacement:
    army = state.army_definition_for_player("player-a")
    if army is None:
        raise AssertionError("player-a army is missing")
    unit = army.unit_by_id(unit_instance_id)
    return UnitPlacement(
        army_id=army.army_id,
        player_id=army.player_id,
        unit_instance_id=unit.unit_instance_id,
        model_placements=tuple(
            ModelPlacement(
                army_id=army.army_id,
                player_id=army.player_id,
                unit_instance_id=unit.unit_instance_id,
                model_instance_id=model.model_instance_id,
                pose=Pose.at(3.0, 32.0 + index * 2.0, facing_degrees=0.0),
            )
            for index, model in enumerate(unit.own_models)
        ),
    )


def submit_placement_proposal(
    lifecycle: GameLifecycle,
    *,
    request: DecisionRequest,
    result_id: str,
    unit_instance_id: str,
    placement_kind: BattlefieldPlacementKind,
    attempted_placement: UnitPlacement,
) -> LifecycleStatus:
    proposal_request = MovementProposalRequest.from_decision_request_payload(request.payload)
    payload = PlacementProposalPayload(
        proposal_request_id=request.request_id,
        proposal_kind=proposal_request.proposal_kind,
        unit_instance_id=unit_instance_id,
        placement_kind=placement_kind,
        attempted_placement=attempted_placement,
    )
    return lifecycle.submit_decision(
        DecisionResult(
            result_id=result_id,
            request_id=request.request_id,
            decision_type=PLACEMENT_PROPOSAL_DECISION_TYPE,
            actor_id=request.actor_id,
            selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
            payload=validate_json_value(payload.to_payload()),
        )
    )


def _with_model_poses(
    unit_placement: UnitPlacement,
    *,
    poses: tuple[Pose, ...],
) -> UnitPlacement:
    if len(poses) != len(unit_placement.model_placements):
        raise AssertionError("test pose fixture must match unit model count")
    return UnitPlacement(
        army_id=unit_placement.army_id,
        player_id=unit_placement.player_id,
        unit_instance_id=unit_placement.unit_instance_id,
        model_placements=tuple(
            ModelPlacement(
                army_id=placement.army_id,
                player_id=placement.player_id,
                unit_instance_id=placement.unit_instance_id,
                model_instance_id=placement.model_instance_id,
                pose=pose,
            )
            for placement, pose in zip(unit_placement.model_placements, poses, strict=True)
        ),
    )


def grant_cp(state: GameState, *, player_id: str, amount: int) -> None:
    result = state.gain_command_points(
        player_id=player_id,
        amount=amount,
        source_id=f"phase17g-grant:{player_id}:{amount}",
        source_kind=CommandPointSourceKind.COMMAND_PHASE_START,
    )
    assert result.status is CommandPointGainStatus.APPLIED


def soul_shattering_charge_fixture() -> tuple[GameLifecycle, str, str]:
    config = cavalcade_config(soul_shattering_charge=True)
    friendly_poses = (
        Pose.at(10.0, 20.0),
        Pose.at(10.0, 21.9),
        Pose.at(10.0, 23.8),
        Pose.at(10.0, 25.7),
        Pose.at(10.0, 27.6),
    )
    enemy_poses = (
        Pose.at(12.15, 20.0),
        Pose.at(14.05, 20.0),
        Pose.at(15.95, 20.0),
        Pose.at(17.85, 20.0),
        Pose.at(19.75, 20.0),
    )
    lifecycle, _units = fight_lifecycle(
        alpha_unit_ids=("intercessor-unit-1",),
        enemy_unit_ids=("intercessor-unit-2",),
        origins={
            "intercessor-unit-1": friendly_poses[0],
            "intercessor-unit-2": enemy_poses[0],
        },
        game_id=config.game_id,
        charge_fights_first_unit_keys=("intercessor-unit-1",),
        config=config,
        poses_by_unit_key={
            "intercessor-unit-1": friendly_poses,
            "intercessor-unit-2": enemy_poses,
        },
    )
    state = fall_back_state(lifecycle)
    army = state.army_definition_for_player("player-a")
    if army is None:
        raise AssertionError("test state requires player-a army")
    unit = army.unit_by_id(CAVALCADE_UNIT_ID)
    engaged_model_id = unit.own_models[0].model_instance_id
    extended_model_id = unit.own_models[1].model_instance_id

    lifecycle = rehydrate_lifecycle_with_empty_decisions(lifecycle)
    return lifecycle, engaged_model_id, extended_model_id


def runtime_content_bundle(lifecycle: GameLifecycle) -> RuntimeContentBundle:
    require_runtime_content_bundle = cast(
        Callable[[], RuntimeContentBundle],
        object.__getattribute__(lifecycle, "_require_runtime_content_bundle"),
    )
    return require_runtime_content_bundle()


def event_payload(lifecycle: GameLifecycle, event_type: str) -> dict[str, JsonValue]:
    for event in lifecycle.decision_controller.event_log.records:
        if event.event_type == event_type:
            return cast(dict[str, JsonValue], event.payload)
    raise AssertionError(f"missing event {event_type}")


def decline_stratagem_target_proposal_if_present(
    lifecycle: GameLifecycle,
    status: LifecycleStatus,
    *,
    result_id: str,
) -> LifecycleStatus:
    if (
        status.status_kind is not LifecycleStatusKind.WAITING_FOR_DECISION
        or status.decision_request is None
    ):
        return status
    request = decision_request(status)
    if request.decision_type != STRATAGEM_TARGET_PROPOSAL_DECISION_TYPE:
        return status
    return lifecycle.submit_decision(
        DecisionResult(
            result_id=result_id,
            request_id=request.request_id,
            decision_type=request.decision_type,
            actor_id=request.actor_id,
            selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
            payload=stratagem_decline_payload(),
        )
    )


def required_option_id_containing(request: DecisionRequest, expected_fragment: str) -> str:
    option_ids = tuple(option.option_id for option in request.options)
    matches = tuple(option_id for option_id in option_ids if expected_fragment in option_id)
    if len(matches) != 1:
        raise AssertionError(f"expected one option containing {expected_fragment}: {option_ids}")
    return matches[0]
