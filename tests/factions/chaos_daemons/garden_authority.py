"""Authority checks on the exact end-Movement Slimux checkpoint."""

from __future__ import annotations

import json

import pytest

from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import army_rule
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError


def check_garden_history(
    restored: GameLifecycle, other: str, inside: bool, area_id: str, alternative: str
) -> None:
    assert restored.state is not None
    from warhammer40k_core.engine.battle_shock import BattleShockTestReason
    from warhammer40k_core.engine.battle_shock_historical_authority import (
        historical_battle_shock_authority_context,
    )
    from warhammer40k_core.engine.battle_shock_test_service import (
        BattleShockTestRuntime,
        materialize_battle_shock_test_request,
    )

    bundle = runtime_content_bundle(restored)
    decisions = restored.decision_controller
    history = decisions.event_log.records
    query = materialize_battle_shock_test_request(
        runtime=BattleShockTestRuntime.from_runtime_content_bundle(bundle),
        state=restored.state,
        decisions=decisions,
        request_id="garden-query",
        target_unit_instance_id=other,
        reason=BattleShockTestReason.FORCED_BY_ARMY_RULE,
        active_player_id="player-a",
        phase=BattlePhase.SHOOTING,
        phase_start_battle_shocked_unit_ids=(),
    )
    context = historical_battle_shock_authority_context(
        state=restored.state,
        event_records=history,
        decision_records=decisions.records,
        boundary_event_index=len(history) - 1,
        request=query,
        active_player_id="player-a",
        phase=BattlePhase.SHOOTING,
        phase_start_battle_shocked_unit_ids=(),
        historical_effect_sources=bundle,
    )
    _, army = context.unit_and_army(other)
    assert (
        army_rule.historical_daemonic_manifestation_applies(
            context=context, daemon_army=army, target=context.rules_unit(other)
        )
        is inside
    )

    if not inside:
        return
    saved = restored.to_payload()
    effects = saved["state"]["persisting_effects"]
    (area_grant,) = [
        row for row in effects if row["source_rule_id"].endswith(":seed-the-garden-of-nurgle")
    ]
    effects.remove(area_grant)
    with pytest.raises(GameLifecycleError, match="Shadow terrain"):
        GameLifecycle.from_payload(saved)

    # Keep the timing participants, event, and effect mutually consistent,
    # but name another real area that Slimux never reached.
    changed = restored.to_payload()
    for event in changed["decisions"]["event_log"]:
        if event["event_type"] in ("timing_batch_transition", "arrival_terrain_area_established"):
            event["payload"] = json.loads(
                json.dumps(event["payload"]).replace(area_id, alternative)
            )
    changed["state"]["persisting_effects"] = json.loads(
        json.dumps(changed["state"]["persisting_effects"]).replace(area_id, alternative)
    )
    with pytest.raises(GameLifecycleError, match="Shadow terrain source position"):
        GameLifecycle.from_payload(changed)

    # The batch still exists in order, but the grant preceded its window.
    early = restored.to_payload()
    records = early["decisions"]["event_log"]
    grant_index = next(
        i
        for i, event in enumerate(records)
        if event["event_type"] == "arrival_terrain_area_established"
    )
    opening = max(
        i
        for i, event in enumerate(records[:grant_index])
        if event["event_type"] == "timing_window_opened"
    )
    ids = [event["event_id"] for event in records]
    records.insert(grant_index + 1, records.pop(opening))
    for event, event_id in zip(records, ids, strict=True):
        event["event_id"] = event_id
    with pytest.raises(GameLifecycleError, match="Shadow terrain window"):
        GameLifecycle.from_payload(early)


def check_warp_rifts(config: GameConfig, *, clear: bool) -> None:
    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.factions.chaos_daemons.december_game import exact_restore
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase15c_fight_order_helpers import unit_placement_at
    from tests.support.section11_fixtures import begin, choose
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldPlacementKind,
        BattlefieldScenario,
    )
    from warhammer40k_core.engine.reserve_arrival_hooks import ReserveArrivalDistanceContext
    from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.geometry.pose import Pose

    roster = config.army_muster_requests[0]
    reserve_id = roster.army_id + ":beasts-of-nurgle"
    life, units = formation_model_scene(
        config=config,
        poses={
            "horticulous-slimux": (Pose.at(14.5, 20) if clear else Pose.at(34, 17.7),),
            "belakor": (Pose.at(40.5, 55),),
        },
        reserve_id=reserve_id,
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    # The constructed battlefield postdates formation. Have the engine capture
    # failed-setup reconstruction at this same pre-Movement replay checkpoint.
    checkpoint = life.to_payload()
    checkpoint.pop("modifier_evaluation_history_origin")
    life = GameLifecycle.from_payload(checkpoint)
    session = session_from_casualty_checkpoint(life)
    assert begin(session).decision_type == "select_movement_unit"
    choose(session, units["horticulous-slimux"].unit_instance_id, result_id="garden-pick")
    request = choose(session, "remain_stationary", result_id="garden-stay")
    assert request.decision_type == "select_movement_unit"
    choose(session, reserve_id, result_id="garden-reserve")
    request = choose(session, "remain_stationary", result_id="garden-finish")
    restored = exact_restore(life)
    state = restored.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.SHOOTING, request
    mission = state.mission_setup
    board = state.battlefield_state
    assert mission is not None
    assert board is not None
    army = state.army_definition_for_player("player-a")
    assert army is not None
    (unit,) = [u for u in army.units if u.unit_instance_id == reserve_id]
    reserve = state.reserve_state_for_unit(reserve_id)
    assert reserve
    scenario = BattlefieldScenario(armies=tuple(state.army_definitions), battlefield_state=board)
    registry = runtime_content_bundle(restored).reserve_arrival_distance_hook_registry
    kind = BattlefieldPlacementKind.DEEP_STRIKE

    from warhammer40k_core.engine.reserves import DEFAULT_RESERVE_ENEMY_DISTANCE_INCHES

    drop, y, edge = (7.8, 22.7, 13.0) if clear else (33.0, 22.0, 34.5)

    def attempt(x: float) -> ReserveArrivalDistanceContext:
        placement = unit_placement_at(
            unit, army_id=army.army_id, player_id=army.player_id, poses=(Pose.at(x, y),)
        )
        return ReserveArrivalDistanceContext(
            state=state,
            scenario=scenario,
            ruleset_descriptor=config.ruleset_descriptor,
            reserve_state=reserve,
            rules_unit=rules_unit_view_by_id(state=state, unit_instance_id=reserve_id),
            attempted_rules_unit_placement=RulesUnitPlacement.single(placement),
            placement_kind=kind,
            battle_round=state.battle_round,
            battlefield_width_inches=board.battlefield_width_inches,
            battlefield_depth_inches=board.battlefield_depth_inches,
            terrain_features=board.terrain_features,
            objective_markers=tuple(m.to_objective_marker() for m in mission.objective_markers),
            enemy_deployment_zones=mission.enemy_deployment_zones_for_player("player-a"),
            base_enemy_horizontal_distance_inches=DEFAULT_RESERVE_ENEMY_DISTANCE_INCHES,
        )

    assert not registry.grants_for(attempt(edge))
    (grant,) = registry.grants_for(attempt(drop))
    assert grant.enemy_horizontal_distance_inches == 6
    from msgspec.structs import replace

    from warhammer40k_core.engine.ingress_placement_restrictions import (
        IngressPlacementRestrictions,
        restrictions_for_arrival,
        validate_inherited_placement,
    )
    from warhammer40k_core.engine.replay import ReplayRunner

    policy = restrictions_for_arrival(
        placement_kind=kind,
        battle_round=state.battle_round,
        strategic_rule=None,
        deep_strike_enemy_distance=6,
        source_restrictions=(),
        distance_grants=(grant,),
    )
    recovered = IngressPlacementRestrictions.from_payload(policy.to_payload())
    assert recovered == policy
    condition = recovered.placement_conditions[0]
    (area_id,) = condition.logical_terrain_area_ids
    assert area_id.endswith("terrain-area-16" if clear else "contact-icon-06")
    with pytest.raises(GameLifecycleError, match="sorted and unique"):
        replace(condition, logical_terrain_area_ids=(area_id, area_id))

    for x, covered in ((drop, True), (edge, False), (38, False)):
        models = attempt(x).attempted_rules_unit_placement.geometry_models(scenario)
        invalid = validate_inherited_placement(
            restrictions=recovered,
            scenario=scenario,
            models=models,
            player_id=army.player_id,
            enemy_deployment_zones=mission.enemy_deployment_zones_for_player(army.player_id),
            deployment_zones=mission.deployment_zones,
            mission_setup=mission,
        )
        assert invalid == (() if covered else unit.own_model_ids())
    with pytest.raises(GameLifecycleError, match="matching mission"):
        condition.allows(
            models=models, scenario=scenario, deployment_zones=mission.deployment_zones
        )
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalRequest,
        PlacementProposalPayload,
    )
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    # Decline Denizens so only Warp Rifts grants the reduced distance.
    decline = "decline_stratagem_window"
    for index, option in enumerate(
        (
            "complete_shooting_phase",
            decline,
            decline,
            decline,
            units["belakor"].unit_instance_id,
            "remain_stationary",
        )
    ):
        request = choose(session, option, result_id=f"w-{index}")
    assert request.decision_type == "submit_stratagem_target_proposal"
    outcome = session.submit_parameterized_payload(
        request_id=request.request_id, result_id="w-6", payload=stratagem_decline_payload()
    )
    assert outcome.decision_request is not None
    request = choose(session, "complete_shooting_phase", result_id="w-7")
    for index, family in enumerate(
        ("resolve_sequencing_order", "select_faction_rule_battle_round_option"), 8
    ):
        assert request.decision_type == family
        request = choose(session, request.options[0].option_id, result_id=f"w-{index}")
    for index, option in enumerate((reserve_id, "ingress", decline), 10):
        request = choose(session, option, result_id=f"w-{index}")
    assert request.decision_type == "submit_placement_proposal"
    assert life.state is not None
    assert life.state.battle_round == 2
    proposal = MovementProposalRequest.from_decision_request_payload(request.payload)
    assert proposal.unit_instance_id == reserve_id
    payload = PlacementProposalPayload(
        proposal_request_id=request.request_id,
        proposal_kind=proposal.proposal_kind,
        unit_instance_id=reserve_id,
        placement_kind=kind,
        attempted_placement=unit_placement_at(
            unit, army_id=army.army_id, player_id=army.player_id, poses=(Pose.at(drop, y),)
        ),
    )
    before = life.state.battlefield_state
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id="garden-drop",
        payload=validate_json_value(payload.to_payload()),
    )
    arrivals = [
        row.payload
        for row in life.decision_controller.event_log.records
        if row.event_type == "reinforcement_unit_arrived"
    ]
    if clear:
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
        (arrival,) = arrivals
        assert isinstance(arrival, dict)
        assert arrival["ingress_placement_restrictions"] == policy.to_payload()
    else:
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert isinstance(status.payload, dict)
        violations = status.payload["violations"]
        assert isinstance(violations, list)
        assert isinstance(violations[0], dict)
        assert violations[0]["violation_code"] == "terrain_endpoint_illegal"
        assert not arrivals
        assert life.state.battlefield_state == before
        assert life.state.reserve_state_for_unit(reserve_id)
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="warp-garden")).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == 18
    if clear:
        from warhammer40k_core.engine.event_log import EventRecord
        from warhammer40k_core.engine.ingress_placement_history import (
            ARRIVAL_TERRAIN_GRANT_EVENT,
            follows_terrain_grant,
        )

        history = life.decision_controller.event_log.records
        (grant_event,) = [e for e in history if e.event_type == ARRIVAL_TERRAIN_GRANT_EVENT]
        (issued,) = [
            e
            for e in history
            if e.event_type == "decision_requested" and e.payload == request.to_payload()
        ]
        assert not follows_terrain_grant(request, army.player_id, (issued, grant_event))
        assert not follows_terrain_grant(request, "player-b", history)
        earlier = EventRecord("previous", "decision_requested", {"request_id": request.request_id})
        assert follows_terrain_grant(request, army.player_id, (earlier, *history))
        with pytest.raises(GameLifecycleError, match="unique terrain request boundary"):
            follows_terrain_grant(request, army.player_id, (issued, *history))
        missing = life.to_payload()
        missing.pop("ingress_placement_history_origin")
        with pytest.raises(GameLifecycleError, match="lacks its pre-ingress authority"):
            GameLifecycle.from_payload(missing)
        for change in (
            "remove_area",
            "remove_authority",
            "extra_permission",
            "replace_source",
            "add_denizens",
            "add_region",
        ):
            altered = json.loads(json.dumps(life.to_payload()))
            (event,) = [
                e
                for e in altered["decisions"]["event_log"]
                if e["event_type"] == "reinforcement_unit_arrived"
            ]
            restriction = event["payload"]["ingress_placement_restrictions"]
            conditions = restriction["placement_conditions"]
            if change == "add_region":
                conditions[0]["includes_no_mans_land"] = True
            elif change in ("extra_permission", "replace_source", "add_denizens"):
                if change == "replace_source":
                    restriction["distance_grant_source_ids"] = ["bogus"]
                    conditions.clear()
                elif change == "add_denizens":
                    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
                        faction_daemonic_incursion_ir_support_2026_27 as rules,
                    )

                    restriction["distance_grant_source_ids"].append(
                        rules.DENIZENS_OF_THE_WARP_SOURCE_RULE_ID
                    )
                    restriction["distance_grant_source_ids"].sort()
                conditions.append(
                    {
                        "deployment_zone_ids": [],
                        "includes_no_mans_land": False,
                        "anchors": [],
                        "anchor_distance_inches": None,
                    }
                )
            else:
                del conditions[0]["logical_terrain_area_ids"]
                if change == "remove_authority":
                    restriction["distance_grant_source_ids"] = []
            with pytest.raises(
                GameLifecycleError,
                match=r"Ingress placement|Arrival terrain|distance grant",
            ):
                GameLifecycle.from_payload(altered)


def check_garden_departure(
    session: LocalGameSession,
    request: DecisionRequest,
    source: str,
    beast: str,
    opponent: str,
    area_id: str,
) -> None:
    from math import isclose

    from tests.factions.chaos_daemons.december_formation import FORMATION_DECISIONS
    from tests.factions.chaos_daemons.december_game import events, exact_restore
    from tests.support.section11_fixtures import choose, witness
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import (
        terrain_shadow,
    )
    from warhammer40k_core.engine.mission_terrain import (
        mission_logical_terrain_area_by_id,
        model_intersects_logical_terrain_area,
    )
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalPayload,
        MovementProposalRequest,
    )
    from warhammer40k_core.engine.phase import LifecycleStatusKind
    from warhammer40k_core.engine.replay import ReplayRunner
    from warhammer40k_core.engine.rules_unit_geometry import (
        placed_alive_geometry_models_for_rules_unit,
    )
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    life = session.lifecycle
    (grant,) = events(life, "arrival_terrain_area_established")
    # Carry the same game forward. Neither side attacks, B stays put.
    for index in range(24):
        state = life.state
        assert state is not None
        family = request.decision_type
        actor = request.actor_id
        rid = f"garden-transition-{index}"
        if family == "select_movement_unit":
            if actor == "player-a":
                break
            assert actor == "player-b"
            option = opponent
        elif family == "select_movement_action":
            assert actor == "player-b"
            option = "remain_stationary"
        elif family == "select_shooting_unit":
            option = "complete_shooting_phase"
        elif family == "submit_stratagem_target_proposal":
            outcome = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=rid, payload=stratagem_decline_payload()
            )
            assert outcome.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            assert outcome.decision_request is not None
            request = outcome.decision_request
            continue
        elif family in ("resolve_sequencing_order", "select_faction_rule_battle_round_option"):
            option = request.options[0].option_id
        else:
            assert family == "use_stratagem", request
            option = "decline_stratagem_window"
        assert option in {row.option_id for row in request.options}
        request = choose(session, option, result_id=rid)
    else:
        pytest.fail("No second Movement phase for the seeded army")
    state = life.state
    assert state is not None
    assert state.battle_round == 2
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    assert state.active_player_id == "player-a"
    action = choose(session, source, result_id="garden-leave")
    assert action.decision_type == "select_movement_action"
    proposal = choose(session, "normal_move", result_id="garden-walk")
    assert proposal.decision_type == "submit_movement_proposal"
    context = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    assert context.unit_instance_id == source
    assert context.movement_phase_action is not None
    assert context.context is not None
    mode = context.context["movement_mode"]
    assert isinstance(mode, str)
    move = MovementProposalPayload(
        proposal.request_id,
        context.proposal_kind,
        source,
        context.movement_phase_action,
        witness(state, source, 0.0, -1.3),
        movement_mode=mode,
    )
    result = session.submit_parameterized_payload(
        request_id=proposal.request_id,
        result_id="garden-path",
        payload=validate_json_value(move.to_payload()),
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    assert result.decision_request is not None
    assert result.decision_request.decision_type == "select_movement_unit"
    assert (
        choose(session, beast, result_id="garden-beast").decision_type == "select_movement_action"
    )
    pending = choose(session, "remain_stationary", result_id="garden-hold")
    # Round two can have paid windows at the end of Movement.
    for index in range(6):
        assert life.state is not None
        if life.state.current_battle_phase is BattlePhase.SHOOTING:
            break
        assert life.state.current_battle_phase is BattlePhase.MOVEMENT, pending
        assert exact_restore(life).pending_decision_request() == pending
        rid = f"garden-phase-end-{index}"
        if pending.decision_type == "submit_stratagem_target_proposal":
            status = session.submit_parameterized_payload(
                request_id=pending.request_id, result_id=rid, payload=stratagem_decline_payload()
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
            assert status.decision_request is not None
            pending = status.decision_request
        else:
            assert pending.decision_type == "use_stratagem", pending
            pending = choose(session, "decline_stratagem_window", result_id=rid)
    assert life.state is not None
    assert life.state.current_battle_phase is BattlePhase.SHOOTING, pending
    for current in (life, exact_restore(life)):
        check = current.state
        assert check is not None
        assert check.current_battle_phase is BattlePhase.SHOOTING
        assert check.battle_round == 2
        assert check.active_player_id == "player-a"
        assert check.mission_setup is not None
        assert events(current, grant.event_type) == (grant,)
        assert any(effect.to_payload() == grant.payload for effect in check.persisting_effects)
        assert terrain_shadow.granted_area_ids(check, "player-a") == (area_id,)
        assert terrain_shadow.granted_area_ids(check, "player-b") == ()
        assert check.battlefield_state is not None
        placement = check.battlefield_state.unit_placement_by_id(source)
        (position,) = placement.model_placements
        assert isclose(position.pose.position.x, 34.0, rel_tol=0, abs_tol=1e-9)
        assert isclose(position.pose.position.y, 16.4, rel_tol=0, abs_tol=1e-9)
        area = mission_logical_terrain_area_by_id(
            check.mission_setup, logical_terrain_area_id=area_id
        )
        for recipient, present in ((source, False), (beast, True)):
            (model,) = placed_alive_geometry_models_for_rules_unit(
                state=check, unit_instance_id=recipient
            )
            assert model_intersects_logical_terrain_area(model, area=area) is present
            assert terrain_shadow.reaches(check, "player-a", recipient) is present
        assert army_rule.unit_within_shadow_of_chaos(
            state=check, player_id="player-a", unit_instance_id=beast
        )
    replay = ReplayRunner.from_payload(session.replay_artifact(artifact_id="garden-left")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == session.decision_record_count() - FORMATION_DECISIONS
