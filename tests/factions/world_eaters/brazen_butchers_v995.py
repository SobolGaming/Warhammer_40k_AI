"""Native source-backed Brazen Engines and Butchers mirror fixtures."""

from dataclasses import replace
from functools import cache
from pathlib import Path

from tools.generate_berzerkers_development_catalog import (
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyList,
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.rules.catalog_package import CanonicalCatalogPackage
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10

ROOT = Path(__file__).resolve().parents[3]
ROSTER_PATH = ROOT / "data/army_lists/daemon-engine-terminator-strike-force.json"
LAYOUT = "take-and-hold-vs-disruption-layout-1"


@cache
def roster_and_catalog() -> tuple[PlayerArmyList, CanonicalCatalogPackage]:
    roster = load_player_army_list(ROSTER_PATH)
    return roster, build_catalog_package(roster, retained_source_rows(roster))


def muster_request(roster: PlayerArmyList, *, suffix: str) -> ArmyMusterRequest:
    _, package = roster_and_catalog()
    return army_muster_request_from_player_army_list(
        catalog=package.army_catalog,
        army_list=roster,
        points_source_package=mfm_2026_10.source_package(),
        army_id=f"army-{suffix}",
        player_id=f"player-{suffix}",
    )


def pair_config() -> GameConfig:
    roster, package = roster_and_catalog()
    return GameConfig(
        game_id="daemon-engine-terminator-strike-force",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="v995-mfm-1.6",
        ),
        army_catalog=package.army_catalog,
        army_muster_requests=(
            muster_request(roster, suffix="a"),
            muster_request(replace(roster, force_disposition_id="disruption"), suffix="b"),
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id="take-and-hold",
            defender_player_id="player-b",
            defender_force_disposition_id="disruption",
        ),
    )


def pair_session() -> LocalGameSession:
    session = LocalGameSession()
    session.start(pair_config())
    return session
