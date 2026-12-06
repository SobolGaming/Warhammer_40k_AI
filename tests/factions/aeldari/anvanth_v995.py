"""Native Anvanth selection and the frozen October MFM points view."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from tests.support.faction_batch01 import unit_placement
from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section02_fixtures import Section02Definitions
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points, catalog_with_mfm_points
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    court_of_slaughter_anvanth_2026_08,
    mfm_2026_07,
    mfm_2026_10,
)

ROSTER_PATH = Path(__file__).resolve().parents[3] / "data" / "army_lists" / "anvanth-11th.json"


def pinned_anvanth(catalog: ArmyCatalog) -> tuple[ArmyCatalog, PlayerArmyList]:
    """Reprice the original selection without replacing the historical export."""
    original = load_player_army_list(ROSTER_PATH)
    previous = mfm_2026_07.source_package()
    points = mfm_2026_10.source_package()
    historical = army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=original,
        points_source_package=previous,
        army_id="anvanth",
        player_id="player-a",
    )
    # The inherited catalog carries July source IDs, including its qualified Upgrade IDs.
    # Resolve their local source keys explicitly in the pinned October faction record.
    faction = points.faction_by_id(original.faction_id)
    old_prefix = f"{previous.source_package_id}:faction:{original.faction_id}:detachment:"
    sources = {
        row.enhancement_id: faction.enhancement_by_id(row.source_id.rsplit(":", 1)[1])
        for row in catalog.enhancements
        if row.source_id.startswith(old_prefix)
    }
    catalog = replace(
        catalog,
        enhancements=tuple(
            replace(row, source_id=sources[row.enhancement_id].source_id)
            if row.enhancement_id in sources
            else row
            for row in catalog.enhancements
        ),
    )
    catalog = catalog_with_mfm_points(
        catalog=catalog,
        faction_id=original.faction_id,
        source_package=points,
    )
    assignments = tuple(
        replace(row, source_id=sources[row.enhancement_id].source_id)
        for row in original.enhancement_assignments
    )
    request = replace(
        historical,
        enhancement_assignments=assignments,
        points_source_package_id=None,
        unit_points=(),
        enhancement_point_values=(),
    )
    calculation = calculate_mfm_army_points(
        catalog=catalog,
        request=request,
        source_package=points,
    )
    unit_points = {line.unit_selection_id: line.total_points for line in calculation.unit_lines}
    for line in calculation.enhancement_lines:
        unit_points[line.target_unit_selection_id] += line.points
    repriced = replace(
        original,
        declared_total_points=calculation.total_points,
        units=tuple(
            replace(row, declared_points=unit_points[row.selection.unit_selection_id])
            for row in original.units
        ),
        enhancement_assignments=assignments,
        provenance=replace(original.provenance, points_source_package_id=points.source_package_id),
    )
    return catalog, repriced


def october_muster_request(
    catalog: ArmyCatalog,
    roster: PlayerArmyList,
    *,
    army_id: str,
    player_id: str,
) -> ArmyMusterRequest:
    return army_muster_request_from_player_army_list(
        catalog=catalog,
        army_list=roster,
        points_source_package=mfm_2026_10.source_package(),
        army_id=army_id,
        player_id=player_id,
    )


def anvanth_mirror_config() -> GameConfig:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog, roster = pinned_anvanth(package.army_catalog)
    players = ("player-a", "player-b")
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    return GameConfig(
        game_id="anvanth-v995-mirror",
        private_rng_seed=fixture_private_rng_seed("anvanth-v995-mirror"),
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="anvanth-v995-mirror"
        ),
        army_catalog=catalog,
        army_muster_requests=tuple(
            october_muster_request(
                catalog, roster, army_id=f"anvanth-{player[-1]}", player_id=player
            )
            for player in players
        ),
        player_ids=players,
        turn_order=players,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id="reconnaissance",
            defender_player_id="player-b",
            defender_force_disposition_id="reconnaissance",
        ),
    )


def component_detachment_definitions(*detachment_ids: str) -> Section02Definitions:
    package = court_of_slaughter_anvanth_2026_08.catalog_package()
    catalog = replace(
        package.army_catalog,
        detachments=tuple(
            replace(
                row,
                force_disposition_ids=(
                    *row.force_disposition_ids,
                    "take-and-hold",
                    "purge-the-foe",
                ),
            )
            if row.detachment_id in detachment_ids
            else row
            for row in package.army_catalog.detachments
        ),
    )
    # Use the existing component scene and its fixed dispositions. Full roster
    # legality remains covered separately by the October muster fixture.
    return Section02Definitions(replace(package, army_catalog=catalog), 0.0)


def detachment_checkpoint(*, phase: BattlePhase) -> GameState:
    """Stage real mustered units for isolated rule queries."""
    config = anvanth_mirror_config()
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    assert config.mission_setup is not None
    # The selected component query only needs one attached defender and one shooter.
    owner, enemy = armies
    shrouds = owner.unit_by_id("anvanth-a:shroud-runners-1")
    voidreavers = enemy.unit_by_id("anvanth-b:corsair-voidreavers-1")
    kharseth = enemy.unit_by_id("anvanth-b:kharseth")
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            "aeldari-detachment-checkpoint",
            config.mission_setup.battlefield_width_inches,
            config.mission_setup.battlefield_depth_inches,
            placed_armies=(
                PlacedArmy(
                    owner.army_id,
                    owner.player_id,
                    (
                        unit_placement(
                            owner.army_id,
                            owner.player_id,
                            shrouds,
                            tuple(Pose.at(12, 31 + i * 2) for i in range(3)),
                        ),
                    ),
                ),
                PlacedArmy(
                    enemy.army_id,
                    enemy.player_id,
                    (
                        unit_placement(
                            enemy.army_id,
                            enemy.player_id,
                            voidreavers,
                            tuple(Pose.at(23 + i % 3 * 1.5, 30 + i // 3 * 1.5) for i in range(5)),
                        ),
                        unit_placement(
                            enemy.army_id, enemy.player_id, kharseth, (Pose.at(23, 33),)
                        ),
                    ),
                ),
            ),
            terrain_features=config.mission_setup.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.battle_round = 1
    state.active_player_id = "player-a"
    return state


def pathstone_component_muster_requests(
    base: GameConfig, *, player_without_pathstone: str | None = None
) -> tuple[ArmyMusterRequest, ...]:
    _, roster = pinned_anvanth(court_of_slaughter_anvanth_2026_08.catalog_package().army_catalog)
    selection_ids = {"autarch-wayleaper", "corsair-voidreavers-1", "kharseth"}
    units = tuple(row for row in roster.units if row.selection.unit_selection_id in selection_ids)
    roster = replace(
        roster,
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        detachment_selection=replace(
            roster.detachment_selection, enhancement_ids=("webway-pathstone",)
        ),
        attachment_declarations=tuple(
            row
            for row in roster.attachment_declarations
            if row.source_unit_selection_id == "kharseth"
        ),
        enhancement_assignments=tuple(
            row
            for row in roster.enhancement_assignments
            if row.enhancement_id == "webway-pathstone"
        ),
    )
    roster_by_player = dict.fromkeys(base.player_ids, roster)
    if player_without_pathstone is not None:
        (pathstone,) = roster.enhancement_assignments
        (enhancement,) = (
            row
            for row in base.army_catalog.enhancements
            if row.enhancement_id == "webway-pathstone"
        )
        assert enhancement.points is not None
        roster_by_player[player_without_pathstone] = replace(
            roster,
            units=tuple(
                replace(row, declared_points=row.declared_points - enhancement.points)
                if row.selection.unit_selection_id == pathstone.target_unit_selection_id
                else row
                for row in units
            ),
            declared_total_points=roster.declared_total_points - enhancement.points,
            detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
            enhancement_assignments=(),
        )
    return tuple(
        october_muster_request(
            base.army_catalog,
            roster_by_player[player],
            army_id=f"anvanth-{player[-1]}",
            player_id=player,
        )
        for player in base.player_ids
    )
