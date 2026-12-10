"""Deploy and play two native rounds with each separately mustered Strike Force."""

from typing import cast

import pytest
from scripts.smoke_berzerkers_opening import (
    _POSITIONS as PURGE_THE_FOE_POSITIONS,  # pyright: ignore[reportPrivateUsage]
)
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.queue6_rosters import queue6_game_config

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayArtifactPayload, ReplayRunner
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as goretrack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_slaughterband_v995 as slaughterband,
)

_RHINO_RUSH_LAYOUT = "take-and-hold-vs-take-and-hold-layout-1"
_EIGHTBOUND_LAYOUT = "purge-the-foe-vs-purge-the-foe-layout-1"
_SETUP_OPTIONS = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
}
_RHINO_RUSH_ORIGINS = {
    "chaos-rhino": (3.4, 56.0),
    "chaos-rhino-2": (11.2, 56.0),
    "angron": (19.0, 56.4),
    "forgefiend-1": (27.0, 57.0),
    "forgefiend-2": (36.0, 57.0),
    "exalted-eightbound-1": (3.0, 50.5),
    "slaughterbound": (3.0, 52.35),
    "eightbound-1": (9.4, 49.6),
    "exalted-eightbound-2": (15.6, 49.6),
    "goremongers": (22.8, 51.0),
    "jakhals": (29.0, 52.0),
    "jakhals-2": (36.4, 50.1),
    "lord-invocatus": (4.0, 42.0),
}


def _deployment_pose(layout: str, model_id: str, index: int, player_id: str) -> Pose:
    stem = model_id.removeprefix(f"world-eaters-{player_id[-1]}:")
    if layout == _EIGHTBOUND_LAYOUT:
        x, y = PURGE_THE_FOE_POSITIONS[stem]
    else:
        unit = stem.split(":", 1)[0]
        x, y = _RHINO_RUSH_ORIGINS[unit]
        if unit.startswith("jakhals") or unit == "goremongers":
            columns = 4 if unit == "goremongers" else 5
            x += 1.56 * (index % columns)
            y += 1.56 * (index // columns)
        elif unit in {"exalted-eightbound-1", "exalted-eightbound-2", "eightbound-1"}:
            x += 1.85 * index
    return Pose.at(x, y) if player_id == "player-a" else Pose.at(44.0 - x, 60.0 - y)


def _native_deployment_payload(
    session: LocalGameSession, *, request: DecisionRequest, layout: str
) -> dict[str, JsonValue]:
    placement = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
    physical_slots: dict[str, int] = {}
    component_counts: dict[str, int] = {}
    for model_id in placement.model_instance_ids:
        component = model_id.split(":")[1]
        physical_slots[model_id] = component_counts.get(component, 0)
        component_counts[component] = physical_slots[model_id] + 1
    return deployment_placement_payload_for_request(
        session.lifecycle,
        request=request,
        pose_factory=lambda _index, player, model: _deployment_pose(
            layout, model, physical_slots[model], player
        ),
    )


def _finish_native_deployment(session: LocalGameSession, *, layout: str) -> None:
    state = session.lifecycle.state
    assert state is not None
    for index in range(140):
        status = session.advance_until_decision_or_terminal()
        if state.stage is GameLifecycleStage.BATTLE:
            return
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        request = status.decision_request
        assert request is not None
        result_id = f"queue6:deployment:{index}"
        if request.decision_type == "submit_deployment_placement":
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=_native_deployment_payload(session, request=request, layout=layout),
            )
        else:
            option = (
                request.options[0].option_id
                if request.decision_type in {"select_deployment_unit", "resolve_sequencing_order"}
                else _SETUP_OPTIONS[request.decision_type]
            )
            status = session.submit_option(
                request_id=request.request_id, option_id=option, result_id=result_id
            )
        if status.status_kind is LifecycleStatusKind.INVALID:
            pytest.fail(f"{request.decision_type} rejected {status.payload}")
    pytest.fail("Native Queue 6 deployment exceeded its decision budget.")


@pytest.mark.parametrize(
    "detachment_id",
    [goretrack.DETACHMENT_ID, slaughterband.DETACHMENT_ID],
    ids=["rhino-rush", "eightbound-strike-force"],
)
def test_queue6_plays_two_rounds_with_each_legal_strike_force(detachment_id: str) -> None:
    config = queue6_game_config(detachment_id)
    layout = _RHINO_RUSH_LAYOUT if detachment_id == goretrack.DETACHMENT_ID else _EIGHTBOUND_LAYOUT
    assert config.mission_setup is not None
    assert config.mission_setup.terrain_layout_id == layout
    session = LocalGameSession()
    session.start(config)
    _finish_native_deployment(session, layout=layout)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.mission_setup == config.mission_setup
    assert state.battlefield_state.terrain_features == config.mission_setup.terrain_features
    assert state.battlefield_state.terrain_features
    assert state.current_battle_phase is BattlePhase.COMMAND
    assert state.stage is GameLifecycleStage.BATTLE
    assert not config.allow_legacy_non_strict_rosters
    for army in state.army_definitions:
        assert army.detachment_selection.detachment_ids == (detachment_id,)
        assert army.roster_legality_report.is_legal
        assert (
            sum(row.points for row in army.unit_points)
            + sum(row.points for row in army.enhancement_point_values)
            == 2000
        )

    choices = ContinuationChoices()
    for index in range(240):
        status = session.advance_until_decision_or_terminal()
        if state.battle_round == 3:
            break
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        request = status.decision_request
        assert request is not None
        result_id = f"queue6:{detachment_id}:turn-choice:{index}"
        if request.is_parameterized_submission_request():
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                payload=choices.generate_payload(request=request),
                result_id=result_id,
            )
        else:
            status = session.submit_option(
                request_id=request.request_id,
                option_id=(
                    request.options[0].option_id
                    if request.decision_type == "resolve_sequencing_order"
                    else choices.choose_option(request=request)
                ),
                result_id=result_id,
            )
        assert status.status_kind in (
            LifecycleStatusKind.ADVANCED,
            LifecycleStatusKind.WAITING_FOR_DECISION,
        ), status
    else:
        pytest.fail("The World Eaters mirror exceeded the two-round decision budget.")

    completed: list[tuple[JsonValue, JsonValue, JsonValue]] = []
    for event in session.lifecycle.decision_controller.event_log.records:
        row = event.payload
        if not isinstance(row, dict):
            continue
        if event.event_type == "fight_phase_completed":
            completed.append((row["battle_round"], row["active_player_id"], row["phase"]))
        elif (
            event.event_type == "battle_phase_completed"
            and row["completed_phase"] != BattlePhase.FIGHT.value
        ):
            completed.append((row["battle_round"], row["active_player_id"], row["completed_phase"]))
    assert completed == [
        (battle_round, player_id, phase.value)
        for battle_round in (1, 2)
        for player_id in config.player_ids
        for phase in BattlePhase
    ]

    checkpoint = session.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    artifact = ReplayArtifact.from_payload(
        cast(ReplayArtifactPayload, checkpoint["replay_artifact"])
    )
    replay = ReplayRunner(artifact).run()
    assert replay.reproduced_exactly, replay.to_payload()
    assert replay.final_event_log_hash == checkpoint["event_log_hash"]
