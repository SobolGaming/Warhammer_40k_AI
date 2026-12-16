"""December tournament configuration for Vehicle Zerkers fixtures."""

from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.tournament import current_tournament_muster

LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-2"


def config_for_vehicles() -> GameConfig:
    first, second = (
        current_tournament_muster(
            "vehicle-zerkers", army_id="vehicles-" + side, player_id="player-" + side
        )
        for side in ("a", "b")
    )
    return GameConfig(
        game_id="vehicle-zerkers",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=first.catalog,
        model_geometries=first.model_geometries,
        army_muster_requests=(first.request, second.request),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=first.mission_pack,
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id="purge-the-foe",
            defender_player_id="player-b",
            defender_force_disposition_id="purge-the-foe",
        ),
    )
