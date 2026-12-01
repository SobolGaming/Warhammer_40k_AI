"""Module-scoped native setup for the submitted Berzerkers v995 roster."""

import pytest
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.fixture(scope="module")
def development_session() -> LocalGameSession:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    config = GameConfig(
        game_id="berzerkers-development-purge-the-foe",
        private_rng_seed="b4" * 32,  # Deterministic local test only.
        ruleset_descriptor=(
            RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="berzerkers-development"
            )
        ),
        army_catalog=package.army_catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=package.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"berzerkers-{suffix}",
                player_id=f"player-{suffix}",
            )
            for suffix in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{layout_id}",
            terrain_layout_id=layout_id,
            attacker_player_id="player-a",
            attacker_force_disposition_id=roster.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=roster.force_disposition_id,
        ),
    )
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    return session
