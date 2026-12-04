"""Opt-in native setup, restore, and replay smoke for the submitted Berzerkers mirror."""

import argparse
import json
from hashlib import sha256
from os import fsync, link
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.player_policy import (
    PlayerDecisionContext,
    PolicyAction,
    PolicyRegistration,
    PolicyRoute,
    PolicyRouter,
)
from warhammer40k_core.ai.runner import BoundedPolicyRunner, RunBoundary, RunLimits
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
)
from warhammer40k_core.engine.battlefield_state import ModelPlacement
from warhammer40k_core.engine.deployment import (
    DEPLOYMENT_PROPOSAL_KIND,
    SELECT_DEPLOYMENT_UNIT_DECISION_TYPE,
    SUBMIT_DEPLOYMENT_PLACEMENT_DECISION_TYPE,
    DeploymentPlacementProposal,
    DeploymentPlacementRequest,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import LifecycleStatusKind, SetupStep
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import (
    ReplayProjectionCheckpoint,
    ReplayProjectionSnapshot,
    ReplayRunner,
)
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

_PLAYERS = {"player-a": "berzerkers-a", "player-b": "berzerkers-b"}
_SCENARIO_ID = "berzerkers-v995-setup-to-movement-v1"
_LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"
_SETUP_CHOICES = {
    "select_secondary_missions": (
        SetupStep.SELECT_SECONDARY_MISSIONS,
        "fixed:assassination:bring_it_down",
    ),
    "select_reserve_declaration": (
        SetupStep.DECLARE_BATTLE_FORMATIONS,
        "complete_reserve_declarations",
    ),
    "select_prebattle_action": (SetupStep.RESOLVE_PREBATTLE_ACTIONS, "complete_prebattle_actions"),
}
_DEPLOY_ORDER = (
    "chaos-rhino",
    "khorne-berzerkers-2",
    "exalted-eightbound-1",
    "angron",
    "eightbound-1",
    "eightbound-2",
    "exalted-eightbound-2",
    "forgefiend-1",
    "forgefiend-2",
    "goremongers",
    "jakhals",
)

# Player A's legal coordinates on Purge the Foe layout 1, keyed by physical model.
# Player B uses the same coordinates rotated about the centre of the 44 x 60 board.
_POSITIONS = {
    "chaos-rhino:000002640:chaos-rhino:001": (3.3, 40.5),
    "khorne-berzerkers-2:000002627:khorne-berzerker-champion:001": (14.9, 57.9),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:001": (12.9, 54.5),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:002": (14.9, 54.5),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:003": (16.9, 54.5),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:004": (18.9, 54.5),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:005": (12.9, 56.2),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:006": (14.9, 56.2),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:007": (16.9, 56.2),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:008": (18.9, 56.2),
    "khorne-berzerkers-2:000002627:khorne-berzerkers:009": (12.9, 57.9),
    "lord-invocatus:000002623:lord-invocatus-epic-hero:001": (18.5, 52.1),
    "exalted-eightbound-1:000002631:exalted-eightbound-champion:001": (2.4, 54.8),
    "exalted-eightbound-1:000002631:exalted-eightbound:001": (4.25, 54.8),
    "exalted-eightbound-1:000002631:exalted-eightbound:002": (6.1, 54.8),
    "slaughterbound:000004103:slaughterbound:001": (2.4, 56.65),
    "angron:000002621:angron-epic-hero:001": (6.7, 50.0),
    "eightbound-1:000002630:eightbound-champion:001": (2.4, 35.8),
    "eightbound-1:000002630:eightbound:001": (4.25, 35.8),
    "eightbound-1:000002630:eightbound:002": (6.1, 35.8),
    "eightbound-2:000002630:eightbound-champion:001": (2.4, 58.7),
    "eightbound-2:000002630:eightbound:001": (4.25, 58.7),
    "eightbound-2:000002630:eightbound:002": (6.1, 58.7),
    "exalted-eightbound-2:000002631:exalted-eightbound-champion:001": (15.0, 48.0),
    "exalted-eightbound-2:000002631:exalted-eightbound:001": (16.85, 48.0),
    "exalted-eightbound-2:000002631:exalted-eightbound:002": (18.7, 48.0),
    "forgefiend-1:000002638:forgefiend:001": (18.7, 41.8),
    "forgefiend-2:000002638:forgefiend:001": (3.0, 46.15),
    "goremongers:000004076:blood-herald:001": (7.75, 57.2),
    "goremongers:000004076:goremongers:001": (9.04, 57.2),
    "goremongers:000004076:goremongers:002": (10.33, 57.2),
    "goremongers:000004076:goremongers:003": (11.62, 57.2),
    "goremongers:000004076:goremongers:004": (7.75, 58.62),
    "goremongers:000004076:goremongers:005": (9.04, 58.62),
    "goremongers:000004076:goremongers:006": (10.33, 58.62),
    "goremongers:000004076:goremongers:007": (11.62, 58.62),
    "jakhals:000002628:dishonoured:001": (0.95, 30.9),
    "jakhals:000002628:jakhal-pack-leader:001": (2.45, 30.9),
    "jakhals:000002628:jakhals:001": (3.95, 30.9),
    "jakhals:000002628:jakhals:002": (5.45, 30.9),
    "jakhals:000002628:jakhals:003": (6.95, 30.9),
    "jakhals:000002628:jakhals:004": (8.45, 30.9),
    "jakhals:000002628:jakhals:005": (0.95, 32.35),
    "jakhals:000002628:jakhals:006": (2.45, 32.35),
    "jakhals:000002628:jakhals:007": (0.95, 33.8),
    "jakhals:000002628:jakhals:008": (2.45, 33.8),
}
_ATTACHED = frozenset({"khorne-berzerkers-2", "exalted-eightbound-1"})


def _placements(request: DeploymentPlacementRequest) -> tuple[ModelPlacement, ...]:
    army = _PLAYERS[request.player_id]
    placements = []
    for model_id in request.model_instance_ids:
        (owner,) = (
            unit for unit in request.component_unit_instance_ids if model_id.startswith(f"{unit}:")
        )
        x, y = _POSITIONS[model_id.removeprefix(f"{army}:")]
        if request.player_id == "player-b":
            x, y = 44.0 - x, 60.0 - y
        placements.append(ModelPlacement(army, request.player_id, owner, model_id, Pose.at(x, y)))
    return tuple(placements)


class _OpeningChoices:
    def __init__(self) -> None:
        self.deployed = dict.fromkeys(_PLAYERS, 0)

    def choose(self, context: PlayerDecisionContext) -> PolicyAction:
        actor = context.route.actor_id
        decision_type = context.route.decision_type
        payload = context.request["payload"]
        if decision_type in (
            SELECT_DEPLOYMENT_UNIT_DECISION_TYPE,
            SUBMIT_DEPLOYMENT_PLACEMENT_DECISION_TYPE,
        ):
            unit = _DEPLOY_ORDER[self.deployed[actor]]
            prefix = "attached-unit:" if unit in _ATTACHED else ""
            unit_id = f"{prefix}{_PLAYERS[actor]}:{unit}"
            if decision_type == SELECT_DEPLOYMENT_UNIT_DECISION_TYPE:
                return context.select_option(f"deploy:{unit_id}")
            request = DeploymentPlacementRequest.from_decision_request_payload(payload)
            assert request.unit_instance_id == unit_id
            proposal = DeploymentPlacementProposal(
                proposal_request_id=request.request_id,
                proposal_kind=request.proposal_kind,
                game_id=request.game_id,
                ruleset_descriptor_hash=request.ruleset_descriptor_hash,
                setup_step=SetupStep.DEPLOY_ARMIES,
                player_id=request.player_id,
                unit_instance_id=request.unit_instance_id,
                placement_kind=request.placement_kind,
                model_placements=_placements(request),
                context=request.context,
            )
            self.deployed[actor] += 1
            return context.propose(validate_json_value(proposal.to_payload()))
        if decision_type == SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE:
            assert isinstance(payload, dict)
            if payload.get("submission_kind") == "wrathful_presence_mode":
                assert payload["source_unit_instance_id"] == f"{_PLAYERS[actor]}:angron"
                return context.select_option(source.DRIVEN_BY_ULTIMATE_RAGE_MODE)
            assert payload["effect_kind"] == "world_eaters_blessings_of_khorne"
            return context.select_option("world_eaters:blessings:none")
        return context.select_option(_SETUP_CHOICES[decision_type][1])


def _opening_router() -> PolicyRouter:
    choices = _OpeningChoices()
    setup_routes = (
        *((decision, step, None) for decision, (step, _) in _SETUP_CHOICES.items()),
        (SELECT_DEPLOYMENT_UNIT_DECISION_TYPE, SetupStep.DEPLOY_ARMIES, None),
        (
            SUBMIT_DEPLOYMENT_PLACEMENT_DECISION_TYPE,
            SetupStep.DEPLOY_ARMIES,
            DEPLOYMENT_PROPOSAL_KIND,
        ),
    )
    routes = [
        PolicyRoute(player, decision, "setup", step.value, None, proposal_kind)
        for player in _PLAYERS
        for decision, step, proposal_kind in setup_routes
    ]
    routes.extend(
        PolicyRoute(
            player,
            SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
            "battle",
            None,
            "command",
            None,
        )
        for player in _PLAYERS
    )
    configuration = canonical_json({"layout": _LAYOUT})
    return PolicyRouter(
        tuple(PolicyRegistration(route, _SCENARIO_ID, configuration, choices) for route in routes)
    )


# Mirror the archived, byte-pinned Berzerkers fixture using its existing source builders.
def _new_session() -> LocalGameSession:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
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
            mission_pool_entry_id=f"mission-{_LAYOUT}",
            terrain_layout_id=_LAYOUT,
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


def write_smoke_json(path: Path, payload: JsonValue) -> str:
    """Publish a complete native payload without replacing an existing artifact."""
    data = canonical_json(payload).encode("utf-8")
    with NamedTemporaryFile(dir=path.parent, delete=False) as staged:
        temporary_path = Path(staged.name)
        try:
            staged.write(data)
            staged.flush()
            fsync(staged.fileno())
            staged.close()
            link(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)
    return sha256(data).hexdigest()


def run_case(*, save_checkpoint: Path | None = None) -> dict[str, object]:
    if not __debug__:
        raise RuntimeError("The Berzerkers opening smoke requires assertions.")
    started = perf_counter()
    session = _new_session()
    session_ready = perf_counter()
    assert session.decision_record_count() == 0
    report = BoundedPolicyRunner(
        session=session,
        router=_opening_router(),
        limits=RunLimits(policy_seed=0, max_decisions=54, max_seconds=180.0),
    ).run(stop_at=RunBoundary("battle", "movement"))
    opening_ready = perf_counter()
    assert report.stop_reason == "requested_boundary"
    assert report.final_record_count == 54
    assert all(
        decision.accepted and decision.recorded_decisions == 1 for decision in report.decisions
    )

    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert len(state.battlefield_state.placed_model_ids()) == 92
    assert len(state.embarked_model_ids()) == 22
    assert state.battle_round == 1
    assert session.lifecycle.config.mission_setup is not None
    assert session.lifecycle.config.mission_setup.terrain_layout_id == _LAYOUT
    assert not session.lifecycle.config.allow_legacy_non_strict_rosters
    assert tuple(army.player_id for army in state.army_definitions) == tuple(_PLAYERS)
    for army in state.army_definitions:
        assert army.force_disposition_id == "purge-the-foe"
        assert army.roster_legality_report.is_legal
        assert sum(point.points for point in army.unit_points) == 1985
        assert len(army.units) == 15
        assert sum(len(unit.own_models) for unit in army.units) == 57
        carrier = f"{army.army_id}:chaos-rhino"
        kharn = f"{army.army_id}:kharn-the-betrayer"
        bodyguard = f"{army.army_id}:khorne-berzerkers-1"
        cargo = state.transport_cargo_state_for_transport(carrier)
        assert cargo is not None
        assert set(cargo.embarked_unit_instance_ids) == {kharn, bodyguard}
        passenger_models = set(army.unit_by_id(kharn).own_model_ids()) | set(
            army.unit_by_id(bodyguard).own_model_ids()
        )
        assert len(passenger_models) == 11
        assert passenger_models <= set(state.embarked_model_ids())
        assert passenger_models.isdisjoint(state.battlefield_state.placed_model_ids())

    records = session.lifecycle.decision_controller.records
    assert [
        (record.result.actor_id, record.result.selected_option_id) for record in records[-4:]
    ] == [
        ("player-a", source.DRIVEN_BY_ULTIMATE_RAGE_MODE),
        ("player-a", "world_eaters:blessings:none"),
        ("player-b", source.DRIVEN_BY_ULTIMATE_RAGE_MODE),
        ("player-b", "world_eaters:blessings:none"),
    ]
    opening_view = session.view(viewer_player_id="player-a")
    first_movement = opening_view["pending_decision"]
    assert first_movement is not None
    assert first_movement["decision_type"] == "select_movement_unit"
    restore_started = perf_counter()
    checkpoint: JsonValue = json.loads(
        json.dumps(session.to_persistence_payload(), allow_nan=False)
    )
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    assert restored.view(viewer_player_id="player-a") == opening_view
    restore_finished = perf_counter()

    artifact = session.replay_artifact(artifact_id=_SCENARIO_ID)
    boundary = ReplayProjectionCheckpoint.from_lifecycle(
        lifecycle=session.lifecycle,
        checkpoint_id="first-movement-offer",
        decision_record_index=report.final_record_count,
        viewer_player_id="player-a",
        projection_schema=opening_view["projection_schema"],
        projection_state_hash=opening_view["projection_state_hash"],
    )
    artifact["projection_checkpoints"] = [boundary.to_payload()]

    def project(
        lifecycle: GameLifecycle, boundary: ReplayProjectionCheckpoint
    ) -> ReplayProjectionSnapshot:
        view = LocalGameSession(lifecycle=lifecycle).view(
            viewer_player_id=boundary.viewer_player_id
        )
        return ReplayProjectionSnapshot(
            boundary.viewer_player_id, view["projection_schema"], view["projection_state_hash"]
        )

    replay = ReplayRunner.from_payload(artifact, projection_provider=project).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == report.final_record_count
    if save_checkpoint is not None:
        write_smoke_json(save_checkpoint, checkpoint)
    return {
        "case": _SCENARIO_ID,
        "complete": True,
        "battle_round": state.battle_round,
        "pending_decision": first_movement["decision_type"],
        "accepted_decisions": report.final_record_count,
        "placed_models": len(state.battlefield_state.placed_model_ids()),
        "embarked_models": len(state.embarked_model_ids()),
        "restored_exactly": True,
        "replayed_exactly": replay.reproduced_exactly,
        "replayed_events": replay.reproduced_event_count,
        "seconds": {
            "session_initialization": session_ready - started,
            "live_opening": opening_ready - session_ready,
            "serialize_and_restore": restore_finished - restore_started,
            "capture_and_replay": perf_counter() - restore_finished,
            "total": perf_counter() - started,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-checkpoint", type=Path, help="export the verified opening save")
    args = parser.parse_args()
    print(json.dumps(run_case(save_checkpoint=args.save_checkpoint), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
