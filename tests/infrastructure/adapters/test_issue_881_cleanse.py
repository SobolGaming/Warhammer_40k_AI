from __future__ import annotations

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import (
    DeploymentPoseFactory,
    deployment_placement_payload_for_request,
)
from tests.sequential_translation_helpers import leading_first_translation_paths
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.setup_smoke import canonical_setup_prebattle_smoke_config
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.missions import deterministic_tactical_secondary_draw
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems_requests import (
    stratagem_decline_payload,
    stratagem_window_context_from_request,
)
from warhammer40k_core.geometry.pathing import ModelPath, PathWitness
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("vehicle_deployed", [False, True], ids=["last-unit", "vehicle-remains"])
def test_issue_881_tactical_cleanse_scores_for_both_shooting_exit_routes(
    vehicle_deployed: bool,
) -> None:
    """Drive the two issue-881 layouts from real secondary choices to native scoring."""
    game_id = f"issue-881-{vehicle_deployed}"
    config = canonical_setup_prebattle_smoke_config(game_id=game_id)
    mission_setup = config.mission_setup
    assert mission_setup is not None
    assert config.tactical_secondary_draw_count == 2
    # Select a public test seed by looking at the ordinary deterministic deal.
    # The started session must still request and perform the actual draw.
    seed = next(
        f"{candidate:064x}"
        for candidate in range(1, 257)
        if set(
            deterministic_tactical_secondary_draw(
                mission_setup=mission_setup,
                private_rng_seed=f"{candidate:064x}",
                draw_id="tactical-draw:0",
                player_id="player-a",
                battle_round=1,
                draw_count=2,
            )
        )
        == {"cleanse", "assassination"}
    )
    session = LocalGameSession()
    session.start(replace(config, private_rng_seed=seed))
    scouts = "army-alpha:scout-redeploy-unit"
    vehicle = "army-alpha:strategic-reserve-unit"
    deep_strike = "army-alpha:deep-strike-unit"

    def deployment_poses(
        positions: tuple[tuple[float, float], ...], angle: int
    ) -> DeploymentPoseFactory:
        return lambda i, _player, _model: Pose.at(*positions[i], facing_degrees=angle)

    deployment: dict[str, tuple[tuple[float, float], ...]] = {
        scouts: ((37.6, 43), (37.6, 44.8), (37.6, 46.6), (35.8, 43), (35.8, 44.8)),
        "army-beta:scout-redeploy-unit": ((3, 3), (3, 4.8), (3, 6.6), (4.8, 3), (4.8, 4.8)),
        vehicle: ((7, 57),),
    }
    reserved: set[str] = set()
    stationary: set[str] = set()
    movement_unit: str | None = None
    moved = cleanse_started = vehicle_shooting_skipped = cleanse_scored = False
    declined_overwatch = False
    cleanse_result_id: str | None = None
    target_id: str | None = None
    for step in range(40):
        request = session.advance_until_decision_or_terminal().decision_request
        assert request is not None
        kind = request.decision_type
        options = {option.option_id: option for option in request.options}
        result_id = f"{game_id}-{step}"
        selected: str
        if kind == "select_secondary_missions":
            assert set(options) == {
                "tactical",
                "fixed:assassination:bring-it-down",
                "fixed:a-grievous-blow:assassination",
                "fixed:a-grievous-blow:bring-it-down",
            }
            selected = (
                "tactical"
                if request.actor_id == "player-a"
                else "fixed:assassination:bring-it-down"
            )
        elif kind == "select_reserve_declaration":
            selected = "complete_reserve_declarations"
            if request.actor_id == "player-a":
                deep = f"declare_deep_strike:{deep_strike}"
                strategic = f"declare_strategic_reserves:{vehicle}"
                if deep not in reserved:
                    selected = deep
                elif not vehicle_deployed and strategic not in reserved:
                    selected = strategic
                if selected != "complete_reserve_declarations":
                    reserved.add(selected)
        elif kind == "select_deployment_unit":
            selected = next(f"deploy:{unit}" for unit in deployment if f"deploy:{unit}" in options)
        elif kind == "submit_deployment_placement":
            context = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
            unit_id = context.unit_instance_id
            assert unit_id in deployment
            coords = deployment[unit_id]
            deployment_facing = 0 if request.actor_id == "player-a" else 180
            payload = deployment_placement_payload_for_request(
                session.lifecycle,
                request=request,
                pose_factory=deployment_poses(coords, deployment_facing),
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id, payload=payload, result_id=result_id
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
            continue
        elif kind == "select_redeploy_unit":
            selected = "complete_redeploys"
        elif kind == "select_prebattle_action":
            selected = "complete_prebattle_actions"
        elif kind == "draw_tactical_secondary_missions":
            assert request.actor_id == "player-a"
            assert options["draw"].payload == {"battle_round": 1, "draw_count": 2}
            selected = "draw"
        elif kind == "select_movement_unit":
            assert request.actor_id == "player-a"
            if moved:
                assert set(options) == {deep_strike, vehicle} - stationary
                selected = deep_strike if deep_strike in options else vehicle
            else:
                assert set(options) == {scouts, deep_strike, vehicle}
                selected = scouts
            movement_unit = selected
        elif kind == "select_movement_action":
            assert request.actor_id == "player-a"
            assert movement_unit is not None
            selected = "normal_move" if movement_unit == scouts else "remain_stationary"
            movement_option = options[selected].payload
            assert isinstance(movement_option, dict)
            assert movement_option["unit_instance_id"] == movement_unit
            if movement_unit != scouts:
                if movement_unit == deep_strike or not vehicle_deployed:
                    assert set(options) == {"remain_stationary", "ingress"}
                    assert movement_option["unit_location"] == "strategic_reserves"
                assert movement_option["movement_inches"] == 0
                stationary.add(movement_unit)
        elif kind == "submit_movement_proposal" and not moved:
            state = session.lifecycle.state
            assert state is not None
            assert state.battlefield_state is not None
            (formation,) = (
                unit
                for army in state.battlefield_state.placed_armies
                for unit in army.unit_placements
                if unit.unit_instance_id == scouts
            )
            paths: list[ModelPath] = []
            for model in formation.model_placements:
                pose = model.pose
                x, y, z = pose.position.x, pose.position.y, pose.position.z
                facing = pose.facing.degrees
                paths.append(
                    (
                        model.model_instance_id,
                        (
                            pose,
                            Pose.at(x, y - 1.5, z, facing_degrees=facing),
                            Pose.at(x, y - 3, z, facing_degrees=facing),
                        ),
                    )
                )
            movement = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert movement.unit_instance_id == scouts
            assert movement.proposal_kind is ProposalKind.NORMAL_MOVE
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=validate_json_value(
                    MovementProposalPayload(
                        proposal_request_id=movement.request_id,
                        proposal_kind=ProposalKind.NORMAL_MOVE,
                        unit_instance_id=scouts,
                        movement_phase_action="normal_move",
                        movement_mode="normal",
                        witness=PathWitness.for_paths(
                            leading_first_translation_paths(tuple(paths), dx=0, dy=-3)
                        ),
                    ).to_payload()
                ),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
            moved = True
            continue
        elif kind == "start_mission_action":
            assert request.actor_id == "player-a"
            assert moved
            assert declined_overwatch
            assert not cleanse_started
            (selected,) = (
                option.option_id
                for option in request.options
                if isinstance(option.payload, dict)
                and option.payload.get("mission_action_id") == "cleanse-objective"
                and option.payload.get("unit_instance_id") == scouts
                and "Expansion Objective 1" in option.label
            )
            action = options[selected].payload
            assert isinstance(action, dict)
            target = action["target_id"]
            assert isinstance(target, str)
            target_id = target
            assert selected == f"start:cleanse-objective:{scouts}:{target_id}"
            cleanse_result_id = result_id
            cleanse_started = True
        elif kind == "select_shooting_unit":
            assert cleanse_started
            assert vehicle_deployed
            assert not vehicle_shooting_skipped
            assert request.actor_id == "player-a"
            selected = "complete_shooting_phase"
            assert set(options) == {vehicle, selected}
            skip = options[selected].payload
            assert isinstance(skip, dict)
            assert skip["skipped_unit_ids"] == [vehicle]
            vehicle_shooting_skipped = True
        elif kind == "resolve_sequencing_order":
            assert request.actor_id == "player-a"
            assert cleanse_started
            assert cleanse_result_id is not None
            selected = f"next:secondary-action:mission-action:{cleanse_result_id}"
            (primary,) = (
                key for key in options if key.startswith("next:primary-scoring:player-a:")
            )
            assert set(options) == {selected, primary}
        elif kind == "score_tactical_secondary_mission" and "score:cleanse" in options:
            assert request.actor_id == "player-a"
            assert cleanse_started
            selected = "score:cleanse"
            cleanse_scored = True
        elif kind in ("use_stratagem", "submit_stratagem_target_proposal"):
            window = stratagem_window_context_from_request(request)
            assert window.player_id == request.actor_id
            is_overwatch = (
                request.actor_id == "player-b"
                and moved
                and not cleanse_started
                and window.phase.value == "movement"
                and window.active_player_id == "player-a"
                and (window.timing_window_id or "").startswith("fire-overwatch-")
            )
            if is_overwatch:
                assert not declined_overwatch
                declined_overwatch = True
            if kind == "use_stratagem":
                status = session.submit_option(
                    request_id=request.request_id,
                    option_id=options["decline_stratagem_window"].option_id,
                    result_id=result_id,
                )
                assert status.status_kind not in (
                    LifecycleStatusKind.INVALID,
                    LifecycleStatusKind.UNSUPPORTED,
                ), status.payload
                continue
            assert isinstance(request.payload, dict)
            assert request.payload["declinable"] is True
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=result_id,
                payload=stratagem_decline_payload(),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
            continue
        else:
            # Only the remaining known exits before the first Tactical score.
            assert request.actor_id == "player-a"
            selected = {
                "replace_tactical_secondary_mission": "decline_tactical_secondary_replacement",
                "select_charging_unit": "complete_charge_phase",
            }[kind]
        assert selected in options, (kind, request.actor_id, tuple(options))
        status = session.submit_option(
            request_id=request.request_id, option_id=selected, result_id=result_id
        )
        assert status.status_kind not in (
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        ), status.payload
        if cleanse_scored:
            break

    assert cleanse_started
    assert cleanse_scored
    assert declined_overwatch
    assert target_id is not None
    expected_reservations = {f"declare_deep_strike:{deep_strike}"}
    assert stationary == {deep_strike, vehicle}
    if not vehicle_deployed:
        expected_reservations.add(f"declare_strategic_reserves:{vehicle}")
    assert reserved == expected_reservations
    assert vehicle_shooting_skipped is vehicle_deployed
    records = session.lifecycle.decision_controller.event_log.records
    (drawn,) = (
        record.payload
        for record in records
        if record.event_type == "tactical_secondary_missions_drawn"
    )
    assert isinstance(drawn, dict)
    assert drawn["player_id"] == "player-a"
    cards = drawn["secondary_mission_card_states"]
    assert isinstance(cards, list)
    assert len(cards) == 2
    drawn_ids: set[str] = set()
    for card in cards:
        assert isinstance(card, dict)
        mission_id = card["secondary_mission_id"]
        assert isinstance(mission_id, str)
        drawn_ids.add(mission_id)
    assert drawn_ids == {"cleanse", "assassination"}
    (action_started,) = (
        record.payload
        for record in records
        if record.event_type == "mission_action_started"
        and isinstance(record.payload, dict)
        and record.payload.get("mission_action_id") == "cleanse-objective"
    )
    assert isinstance(action_started, dict)
    assert action_started["player_id"] == "player-a"
    assert action_started["phase"] == "shooting"
    assert action_started["target_id"] == target_id
    (completed,) = (
        record.payload
        for record in records
        if record.event_type == "mission_action_completed"
        and isinstance(record.payload, dict)
        and record.payload.get("mission_action_id") == "cleanse-objective"
    )
    assert isinstance(completed, dict)
    assert completed["target_id"] == target_id
    assert completed["player_id"] == "player-a"
    (score,) = (
        record.payload
        for record in records
        if record.event_type == "tactical_secondary_mission_scored"
        and isinstance(record.payload, dict)
        and isinstance(score_transaction := record.payload.get("victory_point_transaction"), dict)
        and score_transaction.get("source_id") == "cleanse"
    )
    assert isinstance(score, dict)
    assert score["player_id"] == "player-a"
    transaction = score["victory_point_transaction"]
    assert isinstance(transaction, dict)
    assert transaction["amount"] == 2
    metadata = transaction["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["scoring_rule_ids"] == ["cleanse-tactical-one-objective"]
    (shooting_complete,) = (
        record.payload
        for record in records
        if record.event_type == "shooting_phase_completed"
        and isinstance(record.payload, dict)
        and record.payload.get("active_player_id") == "player-a"
    )
    assert isinstance(shooting_complete, dict)
    assert shooting_complete["skipped_unit_ids"] == ([vehicle] if vehicle_deployed else [])
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=game_id)).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == restored.decision_record_count() > 0
