"""Scripted native Anvanth decisions for the official Reconnaissance mirror."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from math import cos, pi, sin
from time import monotonic

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.aeldari.anvanth_v995 import component_detachment_definitions
from tests.movement_submission_helpers import submit_default_movement_proposal_if_pending
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.faction_batch01 import Scene, anchor, events, locate, request, scene, selection
from tests.support.section03_fixtures import grid
from tests.support.section04_fixtures import (
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.charge_eligibility import charge_forbidden_by_effects
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.deployment import DeploymentPlacementRequest
from warhammer40k_core.engine.effects import (
    EffectExpirationBoundary,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleStage,
    LifecycleStatus,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.ranged_rule_effects import (
    detection_range_bonus_inches_for_effects,
)
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.shooting_targets import (
    ShootingTargetViolationCode,
    shooting_target_candidate_for_model,
)
from warhammer40k_core.engine.unit_rule_effects import embark_transport_forbidden_by_effects
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose

# All anchors are Player A coordinates in the 44 x 60 inch official terrain layout.
# Each row gives central x, initial y, base spacing, and formation columns.
_DEPLOYMENT = {
    "night-spinner": (4.0, 55.0, 1.6, 1),
    "war-walkers": (10.0, 55.0, 2.8, 2),
    "wraithlord": (21.0, 55.0, 1.6, 1),
    "shroud-runners-2": (27.0, 55.0, 2.5, 3),
    "corsair-voidreavers-2": (16.0, 55.0, 1.6, 3),
    "fire-dragons": (38.0, 55.0, 1.6, 3),
    "rangers-1": (33.0, 55.0, 1.6, 3),
    "rangers-2": (4.0, 49.0, 1.6, 3),
    "shroud-runners-1": (4.0, 45.0, 2.5, 3),
    "solitaire": (21.0, 49.0, 1.6, 1),
    "swooping-hawks": (32.0, 49.0, 1.6, 3),
    "wraithblades": (40.0, 50.0, 2.2, 3),
    "corsair-voidreavers-1": (4.0, 41.0, 1.6, 3),
    "warp-spiders-1": (17.0, 44.0, 1.6, 3),
    "warp-spiders-2": (11.0, 58.5, 1.6, 6),
}

_OPTION_BY_DECISION = {
    "select_secondary_missions": "fixed:assassination:bring_it_down",
    "select_reserve_declaration": "complete_reserve_declarations",
    "select_prebattle_action": "complete_prebattle_actions",
    "select_movement_action_grant": "decline_movement_action_grant",
    "select_triggered_movement": "decline_triggered_movement",
    "select_shooting_unit": "complete_shooting_phase",
    "select_charging_unit": "complete_charge_phase",
    "use_stratagem": "decline_stratagem_window",
}


def play_anvanth_mirror(
    session: LocalGameSession,
    *,
    through_round: int,
    max_seconds: float,
    checkpoint: Callable[[LocalGameSession], None] | None = None,
) -> None:
    """Run from setup or a saved decision boundary to a round boundary or terminal result."""
    deadline = monotonic() + max_seconds
    current_boundary: tuple[GameLifecycleStage, int | None, int, str | None] | None = None
    for _ in range(1_200):
        assert monotonic() < deadline, "Anvanth mirror exceeded its wall-time limit."
        status = session.advance_until_decision_or_terminal()
        state = session.lifecycle.state
        assert state is not None
        boundary = (state.stage, state.setup_step_index, state.battle_round, state.active_player_id)
        if checkpoint is not None and boundary != current_boundary:
            checkpoint(session)
        current_boundary = boundary
        if status.status_kind is LifecycleStatusKind.TERMINAL:
            assert state.battle_round == through_round, status.to_payload()
            return
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.to_payload()
        if state.stage is GameLifecycleStage.BATTLE and state.battle_round > through_round:
            return
        request = status.decision_request
        assert request is not None
        status = _submit_decision(session, status, request)
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, (request.decision_type, request.request_id, status.to_payload())
    raise AssertionError("Anvanth mirror exceeded its decision limit.")


def _submit_decision(
    session: LocalGameSession, status: LifecycleStatus, request: DecisionRequest
) -> LifecycleStatus:
    result_id = f"anvanth-mirror:{request.request_id}"
    if request.decision_type == "submit_deployment_placement":
        deployment = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        # The attached rules unit is identified by its bodyguard selection.
        selection_id = deployment.unit_instance_id.rsplit(":", 1)[-1]
        x, y, spacing, columns = _DEPLOYMENT[selection_id]

        def pose(index: int, player_id: str, _model_id: str) -> Pose:
            model_x = x + spacing * (index % columns - (columns - 1) / 2)
            model_y = y + spacing * (index // columns)
            if player_id == "player-a":
                return Pose.at(model_x, model_y)
            return Pose.at(44 - model_x, 60 - model_y, facing_degrees=180)

        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload=deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=pose
            ),
        )
    if request.decision_type == "submit_movement_proposal":
        return submit_default_movement_proposal_if_pending(
            session.lifecycle,
            status,
            result_id=result_id,
            dx=0.0,
            dy=-0.25 if request.actor_id == "player-a" else 0.25,
        )
    if request.decision_type == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            result_id=result_id,
            payload={"submission_kind": "decline_stratagem_window"},
        )
    if request.decision_type in {"select_deployment_unit", "select_movement_unit"}:
        option_id = request.options[0].option_id
    elif request.decision_type == "select_movement_action":
        assert isinstance(request.payload, dict)
        unit_id = request.payload["unit_instance_id"]
        assert isinstance(unit_id, str)
        option_id = "normal_move" if unit_id.endswith(":night-spinner") else "remain_stationary"
    elif request.decision_type == "select_faction_rule_setup_option":
        assert isinstance(request.payload, dict)
        assert request.payload.get("submission_kind") == "catalog_start_battle_keyword_choice"
        unit_id = request.payload.get("source_unit_instance_id")
        assert isinstance(unit_id, str), request.to_payload()
        assert unit_id.endswith(":wraithlord"), request.to_payload()
        (option_id,) = (
            option.option_id
            for option in request.options
            if isinstance(option.payload, dict)
            and option.payload.get("selected_keyword") == "INFANTRY"
        )
    elif request.decision_type == "select_faction_rule_turn_end_option":
        (option_id,) = (
            option.option_id for option in request.options if option.option_id.endswith(":decline")
        )
    else:
        option_id = _OPTION_BY_DECISION[request.decision_type]
    assert option_id in {option.option_id for option in request.options}, request.to_payload()
    return session.submit_option(
        request_id=request.request_id, option_id=option_id, result_id=result_id
    )


def submit_pathstone_opening_decision(
    session: LocalGameSession, request: DecisionRequest, result_id: str
) -> LifecycleStatus:
    if request.decision_type == "submit_stratagem_target_proposal":
        return session.submit_parameterized_payload(
            request_id=request.request_id,
            payload={"submission_kind": "decline_stratagem_window"},
            result_id=result_id,
        )
    if request.decision_type == "submit_deployment_placement":
        deployment = DeploymentPlacementRequest.from_decision_request_payload(request.payload)
        attached = len(deployment.component_unit_instance_ids) > 1

        def pose(index: int, player_id: str, _model_id: str) -> Pose:
            x = 16 + (index % 3 - 1) * 1.6 if attached else 4
            y = 55 + index // 3 * 1.6
            return (
                Pose.at(x, y)
                if player_id == "player-a"
                else Pose.at(44 - x, 60 - y, facing_degrees=180)
            )

        return session.submit_parameterized_payload(
            request_id=request.request_id,
            payload=deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=pose
            ),
            result_id=result_id,
        )
    choice_by_request = {
        "select_secondary_missions": "fixed:assassination:bring_it_down",
        "select_reserve_declaration": "complete_reserve_declarations",
        "select_prebattle_action": "complete_prebattle_actions",
        "select_movement_action": "remain_stationary",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
        "use_stratagem": "decline_stratagem_window",
    }
    if request.decision_type in {"select_deployment_unit", "select_movement_unit"}:
        option_id = request.options[0].option_id
    else:
        option_id = choice_by_request[request.decision_type]
    assert option_id in {option.option_id for option in request.options}
    return session.submit_option(
        request_id=request.request_id, option_id=option_id, result_id=result_id
    )


def commit_pathstone_deep_strike(session: LocalGameSession, placement: RulesUnitPlacement) -> None:
    """Advance ordinary movement decisions until the attached Corsairs return."""
    unit_id = placement.rules_unit_instance_id
    for number in range(16):
        current = session.advance_until_decision_or_terminal().decision_request
        assert current is not None
        result_id = f"pathstone:return:{number}"
        if current.decision_type == "select_movement_unit" and any(
            option.option_id == unit_id for option in current.options
        ):
            status = session.submit_option(
                request_id=current.request_id, option_id=unit_id, result_id=result_id
            )
            action = status.decision_request
            assert action is not None
            assert action.decision_type == "select_movement_action"
            status = session.submit_option(
                request_id=action.request_id, option_id="ingress", result_id=f"{result_id}:ingress"
            )
            proposal = status.decision_request
            assert proposal is not None, status.to_payload()
            assert proposal.decision_type == "submit_placement_proposal"
            proposal_spec = MovementProposalRequest.from_decision_request_payload(proposal.payload)
            assert proposal_spec.unit_instance_id == unit_id
            assert BattlefieldPlacementKind.DEEP_STRIKE in proposal_spec.placement_kinds
            submitted = PlacementProposalPayload(
                proposal_request_id=proposal.request_id,
                proposal_kind=proposal_spec.proposal_kind,
                unit_instance_id=unit_id,
                placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
                attempted_rules_unit_placement=placement,
            )
            status = session.submit_parameterized_payload(
                request_id=proposal.request_id,
                payload=validate_json_value(submitted.to_payload()),
                result_id=f"{result_id}:arrive",
            )
            assert status.status_kind not in {
                LifecycleStatusKind.INVALID,
                LifecycleStatusKind.UNSUPPORTED,
            }, status.to_payload()
            return
        status = submit_pathstone_opening_decision(session, current, result_id)
        assert status.status_kind not in {
            LifecycleStatusKind.INVALID,
            LifecycleStatusKind.UNSUPPORTED,
        }, status.to_payload()
    raise AssertionError("The Pathstone formation did not reach its native arrival window.")


def corsair_shooting_casualty_window(*, friendly_shot: bool) -> tuple[Scene, str, DecisionRequest]:
    """Resolve actual native attacks before the Corsair post-shot Stratagem decision."""
    definitions = component_detachment_definitions("corsair-coterie")
    corsairs = selection(
        definitions, "000002531", "corsairs", equipment=("blaster",) if friendly_shot else ()
    )
    if friendly_shot:
        foe = selection(definitions, "000004194", "victim")
    else:
        foe = selection(definitions, "000002533", "victim")
    battle = scene(
        definitions,
        (corsairs, selection(definitions, "000004194", "kharseth")),
        (foe, selection(definitions, "000002759", "other")),
        phase=BattlePhase.SHOOTING,
        active="owner" if friendly_shot else "opponent",
        attachments=(AttachmentDeclaration("kharseth", "corsairs"),),
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        seed="corsair-native-reaction",
        rng_seed_label=None if friendly_shot else "corsair-vengeful-casualty",
    )
    state = battle.state
    if friendly_shot:
        # Start with a wounded enemy so the native kill requires few dice pools.
        foe_army = state.army_definition_for_player("opponent")
        assert foe_army is not None
        victim = foe_army.unit_by_id("foe:victim")
        (model,) = victim.own_models
        wounded = replace(victim, own_models=(replace(model, wounds_remaining=1),))
        state.replace_army_definitions(
            [
                replace(
                    army, units=tuple(wounded if unit == victim else unit for unit in army.units)
                )
                if army == foe_army
                else army
                for army in state.army_definitions
            ]
        )
        battle.units["foe:victim"] = wounded
        locate(battle, "own:corsairs", grid(battle.units["own:corsairs"], 8, 10))
        locate(battle, "own:kharseth", (Pose.at(6.5, 10),))
    else:
        # Put the survivors within reach of engagement along separate radial paths.
        angles = tuple((i - 2.5) * pi / 5 for i in range(6))
        ring = tuple(Pose.at(18 + 4 * cos(a), 11 + 4 * sin(a)) for a in angles)
        locate(battle, "own:corsairs", ring[:5])
        locate(battle, "own:kharseth", ring[5:])
    locate(
        battle,
        "foe:victim",
        (Pose.at(18, 11),)
        if friendly_shot
        else (Pose.at(18, 11), Pose.at(14, 11), Pose.at(10, 11)),
    )
    locate(battle, "foe:other", (Pose.at(29, 23),))
    state.gain_command_points(
        player_id="owner",
        amount=1,
        source_id="corsair-cp",
        source_kind=CommandPointSourceKind.OTHER,
    )
    anchor(battle)
    formation = rules_unit_view_by_id(state=state, unit_instance_id="own:corsairs")
    assert formation.is_attached_rules_unit
    session = battle.session
    opening = request(session.advance_until_decision_or_terminal())
    if opening.decision_type == "use_stratagem":
        request(
            session.submit_option(
                request_id=opening.request_id,
                option_id="decline_stratagem_window",
                result_id="corsair:decline-opening",
            ),
            "select_shooting_unit",
        )
    canonical_id = formation.unit_instance_id
    shot = shooting_request(session, canonical_id if friendly_shot else "foe:victim")
    weapon_ids = (
        {"000002531:blaster", "000004194:dread-of-the-deep-void"}
        if friendly_shot
        else {"000002533:scatter-laser"}
    )
    rows = [row for row in weapon_rows(shot) if row["wargear_id"] in weapon_ids]
    assert rows
    if not friendly_shot:
        rows = rows[:2]
    target_id = "foe:victim" if friendly_shot else canonical_id
    before = len(rules_unit_view_by_id(state=state, unit_instance_id=target_id).alive_models())
    declare_shooting(session, shot, rows, (target_id,) * len(rows))
    finish_attacks(session)
    after = len(rules_unit_view_by_id(state=state, unit_instance_id=target_id).alive_models())
    if friendly_shot:
        assert after == 0
    else:
        assert 0 < after < before, (before, after)
    window = session.lifecycle.pending_decision_request()
    assert window is not None
    assert window.decision_type == "use_stratagem"
    return battle, canonical_id, window


def commit_corsair_post_shot_movement(
    session: LocalGameSession, status: LifecycleStatus, unit_id: str, *, surge: bool
) -> None:
    movement = request(status, "select_triggered_movement")
    cap = assert_post_shot_distance(session, bonus=1)
    option_id = f"surge:{unit_id}:target:foe:victim" if surge else f"triggered:{unit_id}"
    assert {option.option_id for option in movement.options} == {
        "decline_triggered_movement",
        option_id,
    }
    proposal = request(
        session.submit_option(
            request_id=movement.request_id, option_id=option_id, result_id="corsair:move-choice"
        ),
        "submit_movement_proposal",
    )
    spec = MovementProposalRequest.from_decision_request_payload(proposal.payload)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    group = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    placement = RulesUnitPlacement.from_battlefield(
        view=group, battlefield_state=state.battlefield_state
    )
    moving_models = {model.model_instance_id for model in group.alive_models()}
    assert spec.context is not None
    descriptor = spec.context["descriptor"]
    assert isinstance(descriptor, dict)
    assert descriptor["max_distance_inches"] == cap
    translated = tuple(
        (
            model.model_instance_id,
            (
                model.pose,
                Pose.at(
                    18 + (model.pose.position.x - 18) * 0.5, 11 + (model.pose.position.y - 11) * 0.5
                )
                if surge
                else Pose.at(model.pose.position.x - 0.25, model.pose.position.y),
            ),
        )
        for component in placement.component_unit_placements
        for model in component.model_placements
        if model.model_instance_id in moving_models
    )
    paths = translated if surge else leading_first_translation_paths(translated, dx=-0.25)
    action = spec.movement_phase_action
    assert action is not None
    mode = spec.context.get("movement_mode")
    assert mode is None or isinstance(mode, str)
    payload = MovementProposalPayload(
        proposal.request_id,
        spec.proposal_kind,
        unit_id,
        action,
        PathWitness.for_paths(paths),
        movement_mode=mode,
    )
    result = session.submit_parameterized_payload(
        request_id=proposal.request_id,
        payload=validate_json_value(payload.to_payload()),
        result_id="corsair:commit-translation",
    )
    error = result.payload.get("violation_code") if isinstance(result.payload, dict) else None
    assert result.status_kind is not LifecycleStatusKind.INVALID, (result.message, error)
    assert state.battlefield_state is not None
    moved = RulesUnitPlacement.from_battlefield(
        view=group, battlefield_state=state.battlefield_state
    )
    assert {
        model.model_instance_id: model.pose
        for component in moved.component_unit_placements
        for model in component.model_placements
        if model.model_instance_id in moving_models
    } == {model_id: poses[-1] for model_id, poses in translated}
    (event,) = events(session, "triggered_movement_resolved")
    assert event["unit_instance_id"] == unit_id


def assert_later_veil_shot(
    session: LocalGameSession, shooter: str, target: str, unhit: str
) -> None:
    """Check later Hidden targeting with the live Stratagem grant and identical geometry."""
    state = session.lifecycle.state
    assert state is not None
    effects = state.persisting_effects_for_unit(target)
    bonus = detection_range_bonus_inches_for_effects(effects, shot_source_unit_ids=(shooter,))
    assert bonus == 6
    assert (
        detection_range_bonus_inches_for_effects(
            state.persisting_effects_for_unit(unhit), shot_source_unit_ids=(shooter,)
        )
        == 0
    )
    attacker_army = state.army_definition_for_player("owner")
    assert attacker_army is not None
    attacker = attacker_army.unit_by_id("own:spare")
    (attacker_model,) = attacker.own_models
    target_unit = rules_unit_view_by_id(state=state, unit_instance_id=target)
    (hidden_model,) = target_unit.alive_models()
    launcher = next(
        row
        for row in session.lifecycle.config.army_catalog.wargear
        if row.wargear_id == "000002759:reaper-launcher"
    )
    profile = launcher.weapon_profiles[0]
    scenario = battlefield_scenario_for_state(state=state)
    for applied_bonus in (0, bonus):
        candidate = shooting_target_candidate_for_model(
            scenario=scenario,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            attacker_unit=attacker,
            attacker_model_instance_id=attacker_model.model_instance_id,
            weapon_profile=profile,
            target_unit_id=target,
            hidden_target_model_ids=(hidden_model.model_instance_id,),
            target_detection_range_bonus_inches=applied_bonus,
        )
        if applied_bonus:
            assert candidate.is_legal
        else:
            assert candidate.violation_code is ShootingTargetViolationCode.OUTSIDE_DETECTION_RANGE


def assert_outcast_expiration(
    state: GameState, choice: str, shooter_id: str, target_id: str
) -> None:
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.phase_end(
            battle_round=1, phase=BattlePhase.SHOOTING, player_id="owner"
        )
    )
    if choice == "casting-back-the-veil":
        assert (
            detection_range_bonus_inches_for_effects(
                state.persisting_effects_for_unit(target_id), shot_source_unit_ids=(shooter_id,)
            )
            == 0
        )
        return
    assert charge_forbidden_by_effects(state=state, unit_instance_id=shooter_id)
    assert embark_transport_forbidden_by_effects(
        state.persisting_effects_for_unit(shooter_id), owner_player_id="owner"
    )
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary.turn_end(battle_round=1, player_id="owner")
    )
    assert not charge_forbidden_by_effects(state=state, unit_instance_id=shooter_id)
    assert not embark_transport_forbidden_by_effects(
        state.persisting_effects_for_unit(shooter_id), owner_player_id="owner"
    )


def assert_outcast_hit_target_rejections(
    session: LocalGameSession,
    window: DecisionRequest,
    option_id: str,
    target: RulesUnitView,
    unhit_id: str,
) -> None:
    target_suffix = f":effect:hit_enemy_unit:{target.unit_instance_id}"
    assert option_id.endswith(target_suffix)
    prefix = option_id.removesuffix(target_suffix)
    invalid_ids = (
        unhit_id,
        *(target.component_unit_instance_ids if target.is_attached_rules_unit else ()),
    )
    pending = session.to_persistence_payload()
    for invalid_id in invalid_ids:
        with pytest.raises(DecisionError, match="not in the finite action space"):
            session.submit_option(
                request_id=window.request_id,
                option_id=f"{prefix}:effect:hit_enemy_unit:{invalid_id}",
                result_id=f"outcast-invalid-target:{invalid_id}",
            )
        assert session.to_persistence_payload() == pending


def assert_eldritch_suppression_result(
    session: LocalGameSession,
    target_id: str,
    initial_models: int,
    *,
    expect_casualty: bool,
    expect_leader_casualty: bool,
) -> None:
    state = session.lifecycle.state
    assert state is not None
    (row,) = events(session, "battle_shock_test_resolved")
    result = row["battle_shock_result"]
    assert isinstance(result, dict)
    target = result["request"]
    assert isinstance(target, dict)
    assert target["unit_instance_id"] == target_id
    modified = result["modified_roll"]
    assert isinstance(modified, dict)
    modifiers = modified["modifiers"]
    assert isinstance(modifiers, list)
    formation = rules_unit_view_by_id(state=state, unit_instance_id=target_id)
    took_casualty = initial_models > len(formation.alive_models())
    if expect_leader_casualty:
        assert formation.is_attached_rules_unit
        assert formation.component_unit_instance_ids == ("foe:body", "foe:kharseth")
        assert initial_models == 6
        assert len(formation.alive_models()) == 4
        leader = rules_unit_view_by_id(state=state, unit_instance_id="foe:kharseth")
        assert leader.unit_instance_id == target_id
        assert all(
            formation.component_unit_id_for_model(model.model_instance_id) == "foe:body"
            for model in formation.alive_models()
        )
    assert took_casualty is expect_casualty
    assert [
        m["operand"]
        for m in modifiers
        if isinstance(m, dict) and str(m.get("modifier_id", "")).endswith("eldritch-suppression:-1")
    ] == ([-1] if took_casualty else [])


def assert_post_shot_distance(session: LocalGameSession, *, bonus: int) -> int:
    (evidence,) = events(session, "generic_stratagem_triggered_normal_move_requested")
    roll = evidence["distance_roll"]
    assert isinstance(roll, dict)
    total = roll["current_total"]
    assert isinstance(total, int)
    assert 1 <= total <= 6
    assert evidence["max_distance_inches"] == total + bonus
    return total + bonus
