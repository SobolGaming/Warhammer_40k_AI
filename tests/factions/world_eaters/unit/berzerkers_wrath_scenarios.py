"""Shared native berzerkers wrath detachment scenarios."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.factions.world_eaters.berzerkers_v995_fixtures import (
    development_session as development_session,
)
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    shooting_request,
    weapon_rows,
)
from tests.support.section21_fixtures import submit_surge
from tools.generate_berzerkers_development_catalog import ROSTER_PATH

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionError
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.shooting_surge_distance import DISTANCE_USE_KEY, SURGE_PARTICIPANT_KEY
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.engine.triggered_movement import (
    DECLINE_TRIGGERED_MOVEMENT_OPTION_ID,
    SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE,
)
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

BERZERKERS = "berzerkers-a:khorne-berzerkers-2"


INVOCATUS = "berzerkers-a:lord-invocatus"


FORMATION = f"attached-unit:{BERZERKERS}"


SHOOTER = "berzerkers-b:forgefiend-1"


NEAREST_ENEMY = "berzerkers-b:chaos-rhino"


PLAYER = "player-a"


def build_shooting_session(development_session: LocalGameSession) -> LocalGameSession:
    # Keep the actual catalog, both detachments, and the original transport cargo.
    # Reduce unrelated unit activations on the staged Shooting battlefield.
    config = development_session.lifecycle.config
    roster = load_player_army_list(ROSTER_PATH)
    shared = {"angron", "chaos-rhino", "kharn-the-betrayer", "khorne-berzerkers-1"}
    musters: list[ArmyMusterRequest] = []
    for side, extra in (
        ("a", {"lord-invocatus", "khorne-berzerkers-2", "jakhals"}),
        ("b", {"forgefiend-1"}),
    ):
        selections = shared | extra
        units = tuple(row for row in roster.units if row.selection.unit_selection_id in selections)
        trimmed = replace(
            roster,
            units=units,
            declared_total_points=sum(row.declared_points for row in units),
            attachment_declarations=tuple(
                row
                for row in roster.attachment_declarations
                if row.source_unit_selection_id in selections
            ),
        )
        musters.append(
            army_muster_request_from_player_army_list(
                catalog=config.army_catalog,
                army_list=trimmed,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"berzerkers-{side}",
                player_id=f"player-{side}",
            )
        )
    session = LocalGameSession()
    session.start(replace(config, army_muster_requests=tuple(musters)))
    pending_request(session)
    return session


def _checkpoint(opening: LocalGameSession, *, command_points: int) -> GameLifecyclePayload:
    lifecycle = opening.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.mission_setup is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:berzerkers-wrath-deployment",
        terrain_layout_id="constructed:berzerkers-wrath-terrain",
    )
    state.mission_setup = mission
    board = replace(state.battlefield_state, battlefield_width_inches=120.0, terrain_features=())
    fixed_positions = {
        BERZERKERS: (41.0, 25.5),
        INVOCATUS: (32.25, 26.0),
        SHOOTER: (62.0, 11.0),
        "berzerkers-a:jakhals": (42.0, 40.0),
        "berzerkers-a:angron": (7.0, 48.0),
        "berzerkers-a:chaos-rhino": (15.0, 44.0),
        "berzerkers-b:angron": (108.0, 48.0),
        # A flat facing lets each survivor's straight path attain maximum approach.
        NEAREST_ENEMY: (58.0, 26.0),
    }
    embarked = set(state.embarked_model_ids())
    assert len(embarked) == 22
    for army in state.army_definitions:
        offset = 7.0 if army.player_id == PLAYER else 76.0
        for index, unit in enumerate(army.units):
            if set(unit.own_model_ids()) <= embarked:
                continue
            x, y = fixed_positions.get(
                unit.unit_instance_id, (offset + 9 * (index % 4), 5.0 + 14 * (index // 4))
            )
            board = board.with_added_unit_placement(
                UnitPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    tuple(
                        ModelPlacement(
                            army.army_id,
                            army.player_id,
                            unit.unit_instance_id,
                            model.model_instance_id,
                            Pose.at(x - 1.6 * (i // 2), y + 1.6 * (i % 2)),
                        )
                        for i, model in enumerate(unit.own_models)
                    ),
                )
            )
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    decisions = DecisionController()
    placed = tuple(
        ModelPlacementRecord(
            model_instance_id=model.model_instance_id,
            placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
            pose=model.pose,
            source_phase="setup",
            source_step="deploy_armies",
        )
        for army in board.placed_armies
        for unit in army.unit_placements
        for model in unit.model_placements
    )
    transition = BattlefieldTransitionBatch(
        placements=tuple(sorted(placed, key=lambda row: row.model_instance_id))
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": BattlefieldPlacementKind.DEPLOYMENT.value,
            "placed_model_count": len(placed),
            "transition_batch": cast(JsonValue, transition.to_payload()),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    if command_points:
        gained = state.gain_command_points(
            player_id=PLAYER,
            amount=command_points,
            source_id="fixture:berzerkers-wrath-command-point",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
        decisions.event_log.append("command_points_gained", gained.to_payload())
    initial = lifecycle.to_payload()
    assert initial["config"] is not None
    initial["config"]["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    return initial


def _fire_at(session: LocalGameSession, target: str) -> None:
    request = pending_request(session)
    while request.decision_type == "use_stratagem":
        assert isinstance(request.payload, dict)
        assert SURGE_PARTICIPANT_KEY not in request.payload
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        request = pending_request(session)
    request = shooting_request(session, SHOOTER)
    weapons = [
        row for row in weapon_rows(request) if str(row["wargear_id"]).endswith(":hades-autocannon")
    ]
    assert len(weapons) == 2
    declare_shooting(session, request, weapons, [target, target])
    decisions = session.lifecycle.decision_controller
    for _ in range(100):
        if any(
            event.event_type == "attack_sequence_completed" for event in decisions.event_log.records
        ):
            return
        request = pending_request(session)
        assert request.decision_type != "submit_shooting_declaration"
        option = next(
            (
                o.option_id
                for o in request.options
                if o.option_id
                in {DECLINE_STRATAGEM_WINDOW_OPTION_ID, "decline", "keep", "keep_all_modifiers"}
            ),
            request.options[0].option_id,
        )
        choose(session, request, option)
    raise AssertionError("Native Shooting attack did not complete.")


def _surge_event(session: LocalGameSession) -> dict[str, JsonValue]:
    (event,) = (
        row
        for row in session.lifecycle.decision_controller.event_log.records
        if row.event_type == "shooting_end_surge_triggered"
    )
    assert isinstance(event.payload, dict)
    return event.payload


def _surge_rolls(session: LocalGameSession) -> int:
    return sum(
        row.event_type == "dice_rolled"
        and isinstance(row.payload, dict)
        and isinstance(spec := row.payload.get("spec"), dict)
        and spec.get("roll_type") == "shooting_end_surge.distance"
        for row in session.lifecycle.decision_controller.event_log.records
    )


def _restored(session: LocalGameSession) -> LocalGameSession:
    payload = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(payload)
    assert restored.to_persistence_payload() == payload
    return restored


def exercise_berzerkers_wrath_pays_once_replaces_the_roll_and_replays(
    shooting_session: LocalGameSession,
) -> None:
    initial = _checkpoint(shooting_session, command_points=1)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    _fire_at(session, FORMATION)
    request = pending_request(session)
    assert request.decision_type == "use_stratagem"
    assert request.actor_id == PLAYER
    assert isinstance(request.payload, dict)
    assert SURGE_PARTICIPANT_KEY in request.payload
    (paid,) = (o for o in request.options if o.option_id != DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert isinstance(paid.payload, dict)
    assert (
        cast(dict[str, JsonValue], paid.payload["target_binding"])["target_unit_instance_id"]
        == FORMATION
    )
    assert not any(
        event.event_type == "shooting_end_surge_triggered"
        for event in session.lifecycle.decision_controller.event_log.records
    )
    count = session.decision_record_count()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="berzerkers-wrath:illegal-target",
            option_id=f"{paid.option_id}:different-unit",
        )
    assert pending_request(session) == request
    assert session.decision_record_count() == count
    continuation = session.lifecycle.to_payload()
    declined = LocalGameSession(GameLifecycle.from_payload(continuation))
    assert _surge_rolls(session) == 0

    choose(declined, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    normal = _surge_event(declined)
    assert DISTANCE_USE_KEY not in normal
    roll = normal["surge_distance_roll"]
    assert isinstance(roll, dict)
    assert normal["max_distance_bonus_inches"] == 2
    assert _surge_rolls(declined) == 1
    assert isinstance(normal["descriptor"], dict)
    assert normal["descriptor"]["max_distance_inches"] in range(3, 9)
    assert declined.lifecycle.state is not None
    assert declined.lifecycle.state.command_point_total(PLAYER) == 1
    assert not declined.lifecycle.state.stratagem_use_records
    choose(declined, pending_request(declined), DECLINE_TRIGGERED_MOVEMENT_OPTION_ID)

    choose(session, request, paid.option_id)
    state = session.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.source_id == source.BERZERKERS_WRATH_SOURCE_ID
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id is not None
    assert state.command_point_total(PLAYER) == 0
    fixed = _surge_event(session)
    assert fixed[DISTANCE_USE_KEY] == use.use_id
    assert fixed["surge_distance_roll"] is None
    assert _surge_rolls(session) == 0
    assert fixed["max_distance_bonus_inches"] == 0
    assert isinstance(fixed["descriptor"], dict)
    assert fixed["descriptor"]["max_distance_inches"] == 8
    assert fixed["trigger_event_id"] == normal["trigger_event_id"]
    assert fixed["descriptor"]["source_rule_id"] == source.BLOOD_SURGE_SOURCE_ID
    assert pending_request(session).decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
    session = _restored(session)
    choose(session, pending_request(session), f"surge:{FORMATION}:target:{NEAREST_ENEMY}")

    request = pending_request(session)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    models = tuple(
        model
        for unit_id in (BERZERKERS, INVOCATUS)
        for model in state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    )

    def advance(distance: float) -> PathWitness:
        return PathWitness.for_paths(
            tuple(
                (
                    model.model_instance_id,
                    (model.pose, Pose.at(model.pose.position.x + distance, model.pose.position.y)),
                )
                # Earlier models occupy their final poses in later path checks.
                for model in sorted(models, key=lambda model: -model.pose.position.x)
            )
        )

    rejected = submit_surge(session, request, advance(8.25), result_id="wrath:over-budget")
    assert rejected.status_kind is LifecycleStatusKind.INVALID
    assert "movement_distance_exceeded" in str(rejected.to_payload())
    request = pending_request(session)
    legal = advance(8)
    applied = submit_surge(session, request, legal, result_id="wrath:at-cap")
    if applied.status_kind is LifecycleStatusKind.INVALID:
        assert isinstance(applied.payload, dict)
        keys = ("coherency_result", "restriction_violations", "surge_model_endpoints")
        pytest.fail(json.dumps({key: applied.payload.get(key) for key in keys}))

    assert state.battlefield_state is not None
    committed = {
        model.model_instance_id: model.pose
        for unit_id in (BERZERKERS, INVOCATUS)
        for model in state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    }
    assert committed == {
        model.model_instance_id: legal.final_pose_for_model(model.model_instance_id)
        for model in models
    }
    (resolved,) = (
        event
        for event in session.lifecycle.decision_controller.event_log.records
        if event.event_type == "triggered_movement_resolved"
    )
    assert isinstance(resolved.payload, dict)
    assert resolved.payload["unit_instance_id"] == FORMATION
    assert resolved.payload["surge_target_unit_instance_id"] == NEAREST_ENEMY
    assert resolved.payload["result_id"] == "wrath:at-cap"
    assert state.stratagem_use_records == [use]
    assert state.command_point_total(PLAYER) == 0
    assert _surge_rolls(session) == 0
    session = _restored(session)

    for branch, label in ((session, "paid"), (declined, "declined")):
        artifact = ReplayArtifact.capture(
            artifact_id=f"berzerkers-wrath-{label}",
            initial_lifecycle_payload=continuation,
            final_lifecycle=branch.lifecycle,
        )
        assert ReplayRunner(artifact).run().reproduced_exactly


def exercise_berzerkers_wrath_requires_cp_and_a_native_surge_grant(
    shooting_session: LocalGameSession, command_points: int
) -> None:
    initial = _checkpoint(shooting_session, command_points=command_points)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    _fire_at(session, FORMATION if command_points == 0 else "berzerkers-a:jakhals")
    request = pending_request(session)
    assert request.decision_type != "use_stratagem"
    state = session.lifecycle.state
    assert state is not None
    assert state.command_point_total(PLAYER) == command_points
    assert not state.stratagem_use_records
    if command_points == 0:
        assert request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
        assert _surge_event(session)["surge_distance_roll"] is not None
