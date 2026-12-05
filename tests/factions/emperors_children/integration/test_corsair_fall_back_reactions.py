"""Native sequencing for both Wave 1 reactions to one completed Fall Back."""

from __future__ import annotations

from tests.factions.aeldari.anvanth_v995 import component_detachment_definitions
from tests.movement_submission_helpers import (
    straight_line_witness_for_unit,
    submit_movement_proposal,
)
from tests.support.faction_batch01 import anchor, events, locate, request, scene, selection
from tests.support.section03_fixtures import grid
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.charge_eligibility import charge_after_fall_back_allowed_by_effects
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.phases.movement import FallBackModeKind, MovementPhaseActionKind
from warhammer40k_core.engine.stratagems import stratagem_window_context_from_request
from warhammer40k_core.engine.timing_batch_runtime import (
    TIMING_BATCH_EVENT_TYPE,
    timing_batch_from_event,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind


def test_corsair_and_spectacle_fall_back_reactions_survive_strict_restore() -> None:
    definitions = component_detachment_definitions("corsair-coterie", "spectacle-of-slaughter")
    battle = scene(
        definitions,
        (
            selection(definitions, "000002531", "retreat"),
            selection(definitions, "000002531", "spare"),
        ),
        (selection(definitions, "000004089", "blades"),),
        detachment_id_by_faction={
            "aeldari": "corsair-coterie",
            "emperors-children": "spectacle-of-slaughter",
        },
        seed="wave1-corsair-spectacle-fall-back",
    )
    corsairs = battle.units["own:retreat"]
    spare = battle.units["own:spare"]
    blades = battle.units["foe:blades"]
    corsair_id = corsairs.unit_instance_id
    blades_id = blades.unit_instance_id
    locate(battle, corsair_id, grid(corsairs, 12, 10))
    locate(battle, spare.unit_instance_id, grid(spare, 29, 28))
    locate(battle, blades_id, grid(blades, 12, 14))
    for player_id in battle.state.player_ids:
        battle.state.gain_command_points(
            player_id=player_id,
            amount=1,
            source_id=f"{player_id}:fund-fall-back-reaction",
            source_kind=CommandPointSourceKind.OTHER,
        )
    anchor(battle)

    session = battle.session
    opening = begin(session)
    assert (opening.decision_type, opening.actor_id) == ("select_movement_unit", "owner")
    action = choose(session, corsair_id, result_id="corsair-select")
    assert action.decision_type == "select_movement_action"
    grant = choose(session, "fall_back:ordered_retreat", result_id="corsair-fall-back")
    assert grant.decision_type == "select_movement_action_grant"
    proposal = choose(session, "decline_movement_action_grant", result_id="corsair-decline-grant")
    assert proposal.decision_type == "submit_movement_proposal"
    ruse = request(
        submit_movement_proposal(
            session.lifecycle,
            request=proposal,
            result_id="corsair-fall-back-witness",
            unit_instance_id=corsair_id,
            movement_phase_action=MovementPhaseActionKind.FALL_BACK,
            movement_mode=MovementMode.FALL_BACK,
            fall_back_mode=FallBackModeKind.ORDERED_RETREAT,
            witness=straight_line_witness_for_unit(
                session.lifecycle, unit_instance_id=corsair_id, dy=-4
            ),
        ),
        "use_stratagem",
    )
    assert ruse.actor_id == "owner"
    log = session.lifecycle.decision_controller.event_log.records
    (completion,) = (event for event in log if event.event_type == "movement_activation_completed")
    assert isinstance(completion.payload, dict)
    assert completion.payload["unit_instance_id"] == corsair_id
    assert completion.payload["movement_phase_action"] == "fall_back"
    batch = next(
        candidate
        for event in log
        if event.event_type == TIMING_BATCH_EVENT_TYPE
        and (candidate := timing_batch_from_event(event)).context.timing_window.trigger_event_id
        == completion.event_id
    )
    assert batch.context.active_player_id == "owner"
    assert {participant.player_id for participant in batch.participants} == {"owner", "opponent"}
    (ruse_participant,) = batch.eligible_participants()
    assert ruse_participant.player_id == "owner"
    (triumph_participant,) = (
        participant for participant in batch.participants if participant.player_id == "opponent"
    )
    assert isinstance(ruse.payload, dict)
    assert ruse.payload["timing_participant_id"] == ruse_participant.participant_id
    ruse_context = stratagem_window_context_from_request(ruse)
    assert ruse_context.trigger_kind is TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_FALLS_BACK
    assert isinstance(ruse_context.trigger_payload, dict)
    assert (
        ruse_context.trigger_payload["movement_activation_completed_event_id"]
        == completion.event_id
    )
    (ruse_option,) = (
        option for option in ruse.options if option.option_id.startswith("use-stratagem:")
    )
    assert ruse_option.option_id == (
        f"use-stratagem:aeldari:corsair-coterie:lethal-ruse:target:{corsair_id}"
        f":effect:engaged_enemy_unit:{blades_id}"
    )

    following = choose(session, ruse_option.option_id, result_id="corsair-accept-ruse")
    for model in blades.own_model_ids():
        if following.decision_type != SELECT_MORTAL_WOUND_MODEL_DECISION_TYPE:
            break
        assert following.actor_id == "opponent"
        following = choose(
            session, following.options[0].option_id, result_id=f"ruse-allocate:{model}"
        )
    triumph = following
    assert (triumph.decision_type, triumph.actor_id) == ("use_stratagem", "opponent")
    assert isinstance(triumph.payload, dict)
    assert triumph.payload["timing_participant_id"] == triumph_participant.participant_id
    triumph_context = stratagem_window_context_from_request(triumph)
    assert triumph_context.trigger_kind is TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
    assert isinstance(triumph_context.trigger_payload, dict)
    assert triumph_context.trigger_payload["fall_back_completion_event_id"] == completion.event_id
    (triumph_option,) = (
        option for option in triumph.options if option.option_id.startswith("use-stratagem:")
    )
    assert triumph_option.option_id == f"use-stratagem:000010901004:target:{blades_id}"

    payload = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(payload)
    assert restored.to_persistence_payload() == payload
    assert restored.lifecycle.pending_decision_request() == triumph
    state = restored.lifecycle.state
    assert state is not None
    assert state.command_point_total("owner") == 0
    assert state.command_point_total("opponent") == 1
    assert charge_after_fall_back_allowed_by_effects(state=state, unit_instance_id=corsair_id)

    movement = choose(restored, triumph_option.option_id, result_id="spectacle-accept-triumph")
    assert (movement.decision_type, movement.actor_id) == ("select_triggered_movement", "opponent")
    (event,) = events(restored, "generic_stratagem_triggered_normal_move_requested")
    assert isinstance(movement.payload, dict)
    assert isinstance(descriptor := movement.payload["descriptor"], dict)
    assert isinstance(trigger := descriptor["trigger_timing"], dict)
    assert trigger["source_event_id"] == completion.event_id
    assert isinstance(roll := event["distance_roll"], dict)
    assert isinstance(distance := roll["value"], int)
    assert descriptor["max_distance_inches"] == distance + 3
    submission = choose(restored, f"triggered:{blades_id}", result_id="spectacle-select-blades")
    move = MovementProposalRequest.from_decision_request_payload(submission.payload)
    assert move.movement_phase_action is not None
    resumed = request(
        restored.submit_parameterized_payload(
            request_id=submission.request_id,
            result_id="spectacle-move-witness",
            payload=validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=move.request_id,
                    proposal_kind=move.proposal_kind,
                    unit_instance_id=blades_id,
                    movement_phase_action=move.movement_phase_action,
                    witness=straight_line_witness_for_unit(
                        restored.lifecycle, unit_instance_id=blades_id, dy=1
                    ),
                ).to_payload()
            ),
        ),
        "select_movement_unit",
    )
    assert resumed.actor_id == "owner"
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    assert state.command_point_total("opponent") == 0
    assert state.battlefield_state is not None
    blades_placement = state.battlefield_state.unit_placement_by_id(blades_id)
    assert {model.pose.position.y for model in blades_placement.model_placements} == {15}
