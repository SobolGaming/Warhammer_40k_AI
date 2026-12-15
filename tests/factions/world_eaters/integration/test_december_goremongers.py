"""Retained Goremongers Blood Harpoon and Loping Speed movement reactions."""

from dataclasses import replace

import pytest
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
    cult_deployment_pose,
)
from tests.factions.world_eaters.unit.berzerkers_v995_roster_source_scenarios import (
    place_rule_test_unit,
)
from tests.factions.world_eaters.world_eaters_helpers import _runtime_content_bundle
from tests.movement_submission_helpers import straight_line_witness_for_unit
from tests.psychic_modifier_helpers import pending_request

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.catalog_movement_end_reactive_normal_move_support import (
    CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.movement_end_surge_hooks import MovementEndSurgeContext
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.triggered_movement import (
    DECLINE_TRIGGERED_MOVEMENT_OPTION_ID,
    SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE,
)
from warhammer40k_core.engine.wargear_selections import WargearBearerAssignment, WargearSelection
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices


def test_harpoon_bearer_and_loping_speed_registration() -> None:
    cfg = config_for_cult()
    assert cfg.army_catalog is not None
    (card,) = (
        o
        for o in prices.source_audit().observations
        if o.source_id == "faction-app:world-eaters:datasheet:goremongers"
    )
    assert card.app_version == "1008"
    assert "chainblade can be replaced with 1 blood harpoon." in card.operative_text
    sheet = cfg.army_catalog.datasheet_by_id("000004076")
    (ability,) = (a for a in sheet.abilities if a.ability_id == "000004076:loping-speed")
    assert ability.source_id == "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p8:loping-speed"
    assert f"Loping Speed\n\n{ability.effect_description}\n" in card.operative_text.replace(
        "”", '"'
    )
    first, second = cfg.army_muster_requests
    harpoon = "000004076:blood-harpoon"
    blade = "000004076:chainblade"
    swap = WargearSelection(
        "000004076:goremonger-blood-harpoon:option-2",
        "000004076:goremongers",
        (harpoon,),
        bearer_assignments=(WargearBearerAssignment(harpoon, 1, 1),),
    )
    selections = tuple(
        replace(u, wargear_selections=(swap,)) if u.datasheet_id == "000004076" else u
        for u in first.unit_selections
    )
    session = LocalGameSession()
    session.start(
        replace(cfg, army_muster_requests=(replace(first, unit_selections=selections), second))
    )
    request = pending_request(session)
    assert request.decision_type == "select_secondary_missions"
    status = session.submit_option(
        request_id=request.request_id, result_id="muster", option_id=SETUP[request.decision_type]
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    state = session.lifecycle.state
    assert state is not None
    for army, count in zip(state.army_definitions, (1, 0), strict=True):
        (cost,) = (row.points for row in army.unit_points if row.unit_selection_id == "goremongers")
        assert cost == 70
        models = army.unit_by_id(f"{army.army_id}:goremongers").own_models
        assert len(models) == 8
        assert sum(m.wargear_ids.count(harpoon) for m in models) == count
        assert sum(m.wargear_ids.count(blade) for m in models) == 8 - count
        assert all((harpoon in m.wargear_ids) != (blade in m.wargear_ids) for m in models)
    hooks = _runtime_content_bundle(
        session.lifecycle
    ).movement_end_surge_hook_registry.all_bindings()
    assert any(h.hook_id == CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID for h in hooks)


def _opening() -> LocalGameSession:
    session = LocalGameSession()
    session.start(config_for_cult())
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    for i in range(55):
        req = pending_request(session)
        family = req.decision_type

        if req.is_parameterized_submission_request():
            payload = (
                deployment_placement_payload_for_request(
                    session.lifecycle,
                    request=req,
                    pose_factory=lambda i, p, m: cult_deployment_pose(i, p, m, forward=True),
                )
                if family == "submit_deployment_placement"
                else choices.generate_payload(request=req)
            )
            status = session.submit_parameterized_payload(
                request_id=req.request_id, result_id=f"speed:{i}", payload=payload
            )
        else:
            if family == "select_movement_unit":
                assert req.actor_id == "player-a"
                option = "cult-a:goremongers"
            elif family == "select_movement_action":
                option = "normal_move"
            elif family == "select_deployment_unit" or family == "resolve_sequencing_order":
                option = req.options[0].option_id
            elif state.stage is not GameLifecycleStage.BATTLE:
                option = SETUP[family]
            elif family == "select_faction_rule_command_phase_start_option":
                (option,) = (o.option_id for o in req.options if o.option_id.endswith(":decline"))
            elif family == "use_stratagem":
                option = "decline_stratagem_window"
            else:
                option = choices.choose_option(request=req)
            status = session.submit_option(
                request_id=req.request_id, result_id=f"speed:{i}", option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        if family == "select_movement_action":
            return session
    pytest.fail("No normal move")


def _move(session: LocalGameSession, dy: float) -> None:
    req = pending_request(session)
    move = MovementProposalRequest.from_decision_request_payload(req.payload)

    assert move.context
    assert move.movement_phase_action
    mode = move.context.get("movement_mode")
    assert mode is None or isinstance(mode, str)
    path = straight_line_witness_for_unit(
        session.lifecycle, unit_instance_id=move.unit_instance_id, dy=dy
    )
    status = session.submit_parameterized_payload(
        request_id=req.request_id,
        result_id=f"path:{move.unit_instance_id}",
        payload=validate_json_value(
            MovementProposalPayload(
                proposal_request_id=move.request_id,
                proposal_kind=move.proposal_kind,
                unit_instance_id=move.unit_instance_id,
                movement_phase_action=move.movement_phase_action,
                witness=path,
                movement_mode=mode,
                fall_back_mode=None,
            ).to_payload()
        ),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload


def _distance(session: LocalGameSession) -> float:
    state = session.lifecycle.state
    assert state
    a, b = (
        present_geometry_models_for_rules_unit(
            state=state, unit_instance_id=f"cult-{side}:goremongers"
        )
        for side in "ab"
    )
    return min(
        DistanceMeasurementContext.from_models(m, n).closest_distance_inches() for m in a for n in b
    )


_SOURCE = "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p8:loping-speed"
_REACTOR = "cult-b:goremongers"


def _controls(session: LocalGameSession) -> None:
    state = session.lifecycle.state
    assert state is not None
    (hook,) = (
        h
        for h in _runtime_content_bundle(
            session.lifecycle
        ).movement_end_surge_hook_registry.all_bindings()
        if h.hook_id == CATALOG_IR_MOVEMENT_END_REACTIVE_NORMAL_MOVE_CONSUMER_ID
    )
    enemy = "cult-a:angron"
    context = MovementEndSurgeContext(
        state=state,
        ruleset_descriptor=session.lifecycle.config.ruleset_descriptor,
        triggering_unit_instance_id=enemy,
        triggering_player_id="player-a",
        reacting_player_id="player-b",
        trigger_event_id="controlled-end",
        movement_phase_action="normal_move",
        trigger_event_payload={"unit_instance_id": enemy},
    )
    # Align the 100 mm and 32 mm bases to measure exactly eight inches in binary64.
    for gap in (8.001, 0.5, 8.0):
        place_rule_test_unit(state, unit_id=enemy, positions=((2.76 + gap + 66 / 25.4, 24.5),))
        grants = hook.handler(context)
        if gap != 8:
            assert not grants
            continue
        (grant,) = grants
        assert grant.unit_instance_id == _REACTOR
        assert isinstance(grant.replay_payload, dict)
        assert grant.replay_payload["trigger_distance_inches"] == 8.0
    state.active_player_id = "player-b"
    assert not hook.handler(context)
    state.active_player_id = "player-a"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    assert not hook.handler(context)


def test_loping_speed_at_enemy_move_end() -> None:
    session = _opening()
    _controls(session.fork())
    assert _distance(session) > 8
    # Nearest representable endpoint inside the boundary for two 32 mm bases.
    _move(session, (24.5 + 8 + 32 / 25.4) - 35.5)
    assert 8 - 1e-12 < _distance(session) <= 8
    req = pending_request(session)
    assert req.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
    assert req.actor_id == "player-b"
    assert isinstance(req.payload, dict)
    descriptor = req.payload["descriptor"]
    assert isinstance(descriptor, dict)
    assert descriptor["source_rule_id"] == _SOURCE
    assert descriptor["movement_mode"] == "normal"
    assert descriptor["optional"] is True
    timing = descriptor["trigger_timing"]
    assert isinstance(timing, dict)
    assert timing["phase"] == "movement"
    assert timing["source_step"] == "after_enemy_unit_ends_move"
    (event,) = (
        e
        for e in session.lifecycle.decision_controller.event_log.records
        if e.event_id == timing["source_event_id"]
    )
    assert event.event_type == "movement_activation_completed"
    eligible = req.payload["eligible_units"]
    assert isinstance(eligible, list)
    assert len(eligible) == 1
    unit = eligible[0]
    assert isinstance(unit, dict)
    assert unit["unit_instance_id"] == _REACTOR
    receipt = unit["replay_payload"]
    assert isinstance(receipt, dict)
    assert receipt["triggering_unit_instance_id"] == "cult-a:goremongers"
    spec = receipt["distance_spec"]
    assert isinstance(spec, dict)
    assert spec["dice_expression"] == {
        "quantity": 1,
        "sides": 6,
        "modifier": 0,
    }
    records = session.lifecycle.decision_controller.event_log.records
    (rolled,) = (
        row.payload
        for row in records[records.index(event) + 1 :]
        if row.event_type == "dice_rolled"
    )
    assert isinstance(rolled, dict)
    distance = rolled["total"]
    assert isinstance(distance, int)
    assert 1 <= distance <= 6
    assert rolled["values"] == [distance]
    assert descriptor["max_distance_inches"] == distance
    declined = LocalGameSession.from_persistence_payload(session.to_persistence_payload())
    assert pending_request(declined) == req
    status = declined.submit_option(
        request_id=req.request_id, result_id="pass", option_id=DECLINE_TRIGGERED_MOVEMENT_OPTION_ID
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert _distance(declined) == _distance(session)
    assert declined.lifecycle.state is not None
    assert not any(
        m.unit_instance_id == _REACTOR for m in declined.lifecycle.state.normal_move_states
    )
    session.submit_option(
        request_id=req.request_id, result_id="accept", option_id=f"triggered:{_REACTOR}"
    )
    _move(session, -distance)
    assert abs(_distance(session) - (8 + distance)) < 1e-12
    state = session.lifecycle.state
    assert state is not None
    (move,) = (m for m in state.normal_move_states if m.unit_instance_id == _REACTOR)
    assert move.source_rule_id == _SOURCE
    assert move.phase == BattlePhase.MOVEMENT
    assert (move.player_id, move.turn_player_id) == ("player-b", "player-a")
    assert_exact_replay(session)
