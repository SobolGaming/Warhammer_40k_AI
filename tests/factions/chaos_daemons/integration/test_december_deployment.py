from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.visibility import TerrainVisibilityContext
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.tournament import current_tournament_muster
from warhammer40k_core.geometry.pose import Point3, Pose
from warhammer40k_core.geometry.terrain import ObstacleVolume
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

LAYOUT = "take-and-hold-vs-purge-the-foe-layout-1"


def _config() -> GameConfig:
    mash = current_tournament_muster("monster-mash", army_id="mash", player_id="player-a")
    cavalry = current_tournament_muster(
        "cavalcade-shadow-bloodthirster", army_id="cav", player_id="player-b"
    )
    assert set(cavalry.model_geometries) <= set(mash.model_geometries)
    assert all(d in mash.catalog.datasheets for d in cavalry.catalog.datasheets)
    # A session requires both requests to use the same catalog. Monster Mash is the superset.
    request = army_muster_request_from_player_army_list(
        catalog=mash.catalog,
        army_list=player_army_list_from_json_bytes(
            prices.roster_bytes("cavalcade-shadow-bloodthirster")
        ),
        army_id="cav",
        player_id="player-b",
    )
    return GameConfig(
        game_id="daemons-december",
        private_rng_seed="a1" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
        army_catalog=mash.catalog,
        army_muster_requests=(mash.request, request),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=mash.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=mash.mission_pack,
            mission_pool_entry_id=f"mission-{LAYOUT}",
            terrain_layout_id=LAYOUT,
            attacker_player_id="player-a",
            attacker_force_disposition_id=mash.request.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=cavalry.request.force_disposition_id,
        ),
    )


# Coordinates in inches on the registered December layout. The attached leader
# and its six Bloodcrushers share one placement request.
_FORMATIONS = {
    "cav:bloodcrushers-1": (2.1, 1.3, 4, 3.75, 2.3),
    "cav:skullmaster": (2.1, 1.3, 4, 3.75, 2.3),
    "cav:bloodcrushers-2": (17.2, 1.3, 3, 3.75, 2.3),
    "cav:bloodcrushers-3": (28.5, 1.3, 3, 3.75, 2.3),
    "cav:belakor": (40.8, 2.4, 1, 0, 0),
    "cav:bloodthirster": (4, 6.8, 1, 0, 0),
    "cav:lord-of-change-1": (10, 6.9, 1, 0, 0),
    "cav:plaguebearers": (17.4, 5.7, 5, 1.5, 1.5),
    "cav:seekers": (33, 6.3, 3, 2.55, 1.6),
    "mash:belakor": (2.7, 57, 1, 0, 0),
    "mash:kairos-fateweaver": (8, 57, 1, 0, 0),
    "mash:rotigus": (13.4, 57, 1, 0, 0),
    "mash:shalaxi-helbane": (19, 57, 1, 0, 0),
    "mash:skarbrand": (24.5, 57, 1, 0, 0),
    "mash:bloodletters": (28, 56, 5, 1.5, 1.5),
    "mash:daemonettes": (36, 56, 5, 1.4, 1.4),
    "mash:plaguebearers": (28, 52.8, 5, 1.5, 1.5),
    "mash:nurglings": (36, 53, 3, 1.8, 1.8),
    "mash:flamers": (2, 51, 3, 1.6, 1.6),
}


def _pose(index: int, player: str, model: str) -> Pose:
    x, y, cols, dx, dy = _FORMATIONS[":".join(model.split(":")[:2])]
    return Pose.at(x + dx * (index % cols), y + dy * (index // cols))


def test_december_daemons_deployment_and_replay() -> None:
    session = LocalGameSession()
    session.start(_config())
    status = session.advance_until_decision_or_terminal()
    state = session.lifecycle.state
    assert state is not None
    for i in range(40):
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        family = request.decision_type
        result_id = f"daemons:{i}"
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=_pose
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=result_id, payload=payload
            )
        else:
            option = (
                request.options[0].option_id
                if family == "select_deployment_unit"
                else {
                    "select_secondary_missions": "fixed:assassination:bring_it_down",
                    "select_reserve_declaration": "complete_reserve_declarations",
                }[family]
            )
            status = session.submit_option(
                request_id=request.request_id, result_id=result_id, option_id=option
            )
    battlefield = state.battlefield_state
    assert battlefield is not None
    assert {
        army.army_id: sum(len(u.model_placements) for u in army.unit_placements)
        for army in battlefield.placed_armies
    } == {"mash": 41, "cav": 37}
    assert {
        m.model_instance_id
        for a in battlefield.placed_armies
        for u in a.unit_placements
        for m in u.model_placements
    } == {
        m.model_instance_id for a in state.army_definitions for u in a.units for m in u.own_models
    }
    assert len(state.army_definitions[1].attached_units) == 1
    _check_sight(session)
    stored = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(stored).to_persistence_payload() == stored
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="december-daemons")
    ).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count()


def _check_sight(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    units = {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    squad = units["mash:daemonettes"]
    leader = units["cav:skullmaster"]
    target_model = squad.own_models[0]
    (shooter,) = leader.own_models
    target = geometry_model_at_pose(model=target_model, pose=Pose.at(20, 10))
    observer = geometry_model_at_pose(model=shooter, pose=Pose.at(10, 10))
    for height, visible in ((1.8, True), (2.8, False)):
        wall = ObstacleVolume(
            terrain_id="wall", bottom_center=Point3(15, 10, 0), width=0.2, depth=15, height=height
        )
        context = TerrainVisibilityContext.from_ruleset_descriptor(
            ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(),
            los_cache_key="daemons-height",
            observer_model=observer,
            target_models=(target,),
            target_model_keywords=((target.model_id, target_model.keywords),),
            terrain_volumes=(wall,),
            observer_keywords=shooter.keywords,
        )
        assert context.has_line_of_sight(use_result_cache=False) is visible
