"""Shared strict Reconnaissance setup and replay for restricted equipment projections."""

from tests.support.private_randomness import fixture_private_rng_seed
from tests.support.section11_fixtures import begin, choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.model_geometry_catalog import ModelGeometryCatalogRecord
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.replay import ReplayRunner


def replay_muster(
    catalog: ArmyCatalog,
    geo: tuple[ModelGeometryCatalogRecord, ...],
    requests: tuple[ArmyMusterRequest, ...],
    game_id: str,
) -> LocalGameSession:
    assert len(requests) == 2
    assert all(r.roster_legality_required for r in requests)
    a, b = requests
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=a.player_id,
        attacker_force_disposition_id=a.force_disposition_id,
        defender_player_id=b.player_id,
        defender_force_disposition_id=b.force_disposition_id,
    )
    game = LocalGameSession()
    game.start(
        GameConfig(
            private_rng_seed=fixture_private_rng_seed(game_id),
            game_id=game_id,
            ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
                mission, rules_overlay_ids=()
            ),
            army_catalog=catalog,
            army_muster_requests=(a, b),
            model_geometries=geo,
            player_ids=(a.player_id, b.player_id),
            turn_order=(a.player_id, b.player_id),
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            mission_setup=mission,
        )
    )
    begin(game)
    choose(game, "fixed:assassination:bring_it_down")

    saved = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=game_id)).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 1
    return restored
