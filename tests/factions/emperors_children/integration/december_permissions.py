"""December Court muster and replay checks shared by the deployed tests."""

from dataclasses import replace

from tests.factions.emperors_children.court_spectacle_v995 import (
    LAYOUT,
    PLAYERS,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12


def court_session(*, warlords_only: bool = False) -> LocalGameSession:
    attacker, defender = (
        current_tournament_muster("court-of-slaughter", army_id=f"court-{p[-1]}", player_id=p)
        for p in PLAYERS
    )
    mission = MissionSetup.from_mission_pack(
        mission_pack=attacker.mission_pack,
        mission_pool_entry_id=f"mission-{LAYOUT}",
        terrain_layout_id=LAYOUT,
        attacker_player_id=PLAYERS[0],
        defender_player_id=PLAYERS[1],
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="disruption",
    )
    requests: tuple[ArmyMusterRequest, ...] = (
        attacker.request,
        replace(defender.request, force_disposition_id="disruption"),
    )
    for request in requests:
        assert request.roster_legality_required
        assert request.points_source_package_id == "gw-11e-mfm-2026-12"
        prices = calculate_mfm_army_points(catalog=attacker.catalog, request=request)
        assert prices.total_points == 2000
        assert len(prices.unit_lines) == 14
        assert len(request.attachment_declarations) == 4
        assert request.warlord_selection is not None
        assert request.warlord_selection.unit_selection_id == "fulgrim"
    if warlords_only:
        base = player_army_list_from_json_bytes(mfm_2026_12.roster_bytes("court-of-slaughter"))
        (warlord,) = (u for u in base.units if u.selection.unit_selection_id == "fulgrim")
        roster = replace(
            base,
            army_list_id="court-punishment",
            units=(warlord,),
            declared_total_points=315,
            attachment_declarations=(),
            enhancement_assignments=(),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests = tuple(
            army_muster_request_from_player_army_list(
                catalog=attacker.catalog,
                army_list=replace(roster, force_disposition_id=r.force_disposition_id),
                army_id=r.army_id,
                player_id=r.player_id,
                points_source_package=mfm_2026_12.source_package(),
            )
            for r in requests
        )
    config = GameConfig(
        game_id="december-court-of-slaughter",
        private_rng_seed="c7" * 32,
        ruleset_descriptor=runtime_ruleset_descriptor_for_mission_setup(
            mission, rules_overlay_ids=()
        ),
        army_catalog=attacker.catalog,
        army_muster_requests=requests,
        player_ids=PLAYERS,
        turn_order=PLAYERS,
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=attacker.model_geometries,
        mission_setup=mission,
    )
    session = LocalGameSession()
    session.start(config)
    return session


def verify_views_and_replay(session: LocalGameSession, artifact_id: str) -> None:
    saved = session.to_persistence_payload()
    assert isinstance(saved, dict)
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    for player in PLAYERS:
        view = session.view(viewer_player_id=player)
        assert view["viewer_player_id"] == player
        assert restored.view(viewer_player_id=player) == view
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id=artifact_id)).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]


def live(s: LocalGameSession) -> GameState:
    state = s.lifecycle.state
    assert state is not None
    return state
