"""Strict mirrored December deployments using the current tournament mission."""

from dataclasses import replace

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine import missions
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)


def mirrored_support_config(
    first: ArmyMusterRequest,
    cat: ArmyCatalog,
    geo: tuple[ModelGeometryCatalogRecord, ...],
    game_id: str,
) -> GameConfig:
    assert first.roster_legality_required
    second = replace(first, army_id="army-b", player_id="player-b")
    disposition = first.force_disposition_id
    layout = f"{disposition}-vs-{disposition}-layout-1"
    setup = MissionSetup.from_mission_pack(
        mission_pack=missions.current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="player-a",
        defender_player_id="player-b",
        attacker_force_disposition_id=disposition,
        defender_force_disposition_id=disposition,
    )
    players = ("player-a", "player-b")
    return GameConfig(
        game_id=game_id,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            setup, rules_overlay_ids=()
        ),
        army_catalog=cat,
        army_muster_requests=(first, second),
        player_ids=players,
        turn_order=players,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        private_rng_seed="6a" * 32,
        model_geometries=geo,
        mission_setup=setup,
    )
