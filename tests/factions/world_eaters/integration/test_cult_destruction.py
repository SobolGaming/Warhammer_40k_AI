"""Cult of Blood destruction decisions during an enemy Angron activation."""

from dataclasses import replace
from typing import cast

import pytest
from tests.charge_distance_helpers import select_targets
from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.world_eaters.berzerkers_battle_smoke import ContinuationChoices
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    SETUP,
    assert_exact_replay,
    config_for_cult,
)
from tests.movement_submission_helpers import (
    straight_line_witness_for_unit,
    submit_default_movement_proposal_if_pending,
)
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section04_fixtures import declare_shooting, weapon_rows

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    ModelPlacement,
    UnitPlacement,
)
from warhammer40k_core.engine.command_battle_shock_candidates import (
    CommandBattleShockCandidate,
    CommandBattleShockCandidatePayload,
)
from warhammer40k_core.engine.command_battle_shock_runtime_authority import (
    validate_historical_command_candidate_inventory,
)
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.world_eaters.detachments.cult_of_blood import (  # noqa: E501
    rule,
)
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    PlacementProposalPayload,
    ProposalKind,
)
from warhammer40k_core.engine.objective_control_record_authority import (
    ObjectiveControlRecordAuthority,
    objective_control_boundary_event_index_or_none,
)
from warhammer40k_core.engine.objective_control_replacement_history import (
    boundary_roster,
    replacement_orders,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatusKind,
)
from warhammer40k_core.engine.phases.charge import ChargeMoveProposal
from warhammer40k_core.engine.phases.movement import MovementPhaseActionKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
    PrimaryMissionBoundaryCheckpoint,
    PrimaryMissionBoundaryModelState,
)
from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
    PhysicalModelAuthority,
    physical_model_authority_before_event,
)
from warhammer40k_core.engine.primary_reserve_entry_lifecycle_integrity import (
    validate_primary_reserve_entry_lifecycle_integrity,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.reserves import ReserveKind, ReserveStatus
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12 as prices,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

JAKHALS = "cult-a:jakhals"
IDOL = "cult-a:angron"
KILLER = "cult-b:angron"


def _config(target: str) -> GameConfig:
    cfg = config_for_cult()
    assert cfg.army_catalog is not None
    base = player_army_list_from_json_bytes(prices.roster_bytes("berzerkers"))
    requests: list[ArmyMusterRequest] = []
    leader_id = "angron" if target == IDOL else "kharn-the-betrayer"
    for side, ids in (("a", (leader_id, "jakhals")), ("b", ("angron",))):
        units = tuple(u for u in base.units if u.selection.unit_selection_id in ids)
        (leader,) = (u for u in units if u.selection.unit_selection_id == ids[0])
        army = replace(
            base,
            army_list_id=f"cult-fight-{side}",
            units=units,
            declared_total_points=sum(u.declared_points for u in units),
            attachment_declarations=(),
            dedicated_transport_manifests=(),
            detachment_selection=replace(
                base.detachment_selection, detachment_ids=(cult.DETACHMENT,)
            ),
            force_disposition_id="priority-assets",
            warlord_selection=WarlordSelection(
                leader.selection.model_profile_selections[0].model_profile_id,
                1,
                ids[0],
                "cult-warlord",
            ),
            provenance=replace(base.provenance, source_format="reviewed-december-test-subset"),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=cfg.army_catalog,
                army_list=army,
                points_source_package=prices.source_package(),
                army_id=f"cult-{side}",
                player_id=f"player-{side}",
            )
        )
    layout = "priority-assets-vs-priority-assets-layout-3"
    return replace(
        cfg,
        army_muster_requests=tuple(requests),
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=current_tournament_mission_pack(),
            mission_pool_entry_id=f"mission-{layout}",
            terrain_layout_id=layout,
            attacker_player_id="player-a",
            attacker_force_disposition_id="priority-assets",
            defender_player_id="player-b",
            defender_force_disposition_id="priority-assets",
        ),
    )


def _melee_payload(request: DecisionRequest, target: str, *, strike: bool = False) -> JsonValue:
    m = MeleeDeclarationProposalRequest.from_decision_request(request)
    assert m.unit_instance_id == KILLER
    profile = "strike" if target == IDOL or strike else "sweep"
    (weapon,) = (
        w
        for w in m.available_weapons
        if isinstance(w, dict)
        and w["weapon_profile_id"] == f"000002621:samniarius-and-spinegrinder:{profile}"
    )
    return validate_json_value(
        {
            "proposal_request_id": m.request_id,
            "proposal_kind": m.proposal_kind,
            "player_id": m.actor_id,
            "battle_round": m.battle_round,
            "unit_instance_id": m.unit_instance_id,
            "source_decision_request_id": m.source_decision_request_id,
            "source_decision_result_id": m.source_decision_result_id,
            "declarations": [
                {
                    "attacker_model_instance_id": weapon["model_instance_id"],
                    "weapon_instance_id": weapon["weapon_instance_id"],
                    "wargear_id": weapon["wargear_id"],
                    "weapon_profile_id": weapon["weapon_profile_id"],
                    "target_allocations": [{"target_unit_instance_id": target}],
                }
            ],
        }
    )


def _combat_window(
    session: LocalGameSession, target: str, *, follow: bool = False
) -> DecisionRequest:
    def deployment(i: int, player: str, model: str) -> Pose:
        if player == "player-b":
            return Pose.at(38.05, 58)
        if target == IDOL:
            if ":jakhals:" in model:
                if follow:
                    return Pose.at(8.7 - 1.45 * (i % 5), 58 - 1.4 * (i // 5))
                return Pose.at(1.25 + 1.5 * (i % 2), 1.4 + 1.5 * (i // 2))
            return Pose.at(12, 58)
        if ":jakhals:" in model:
            return Pose.at(13.1 - 1.45 * (i % 5), 58 - 1.4 * (i // 5))
        return Pose.at(2, 2)

    counter = follow and target == JAKHALS
    cfg = _config(target)
    if follow:
        from warhammer40k_core.engine.army_points import calculate_mfm_army_points

        for req, points in zip(
            cfg.army_muster_requests, (180 if counter else 415, 350), strict=True
        ):
            assert req.roster_legality_required
            bill = calculate_mfm_army_points(catalog=cfg.army_catalog, request=req)
            assert bill.total_points == points
            assert bill.matches_roster_points(req)
    session.start(cfg)
    state = session.lifecycle.state
    assert state is not None
    choices = ContinuationChoices()
    mover = ""
    declared = False
    for i in range(120):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        assert state.battle_round <= 1
        if not counter:
            assert not state.stratagem_use_records
        payload: JsonValue = None
        option = ""
        if family == "submit_deployment_placement":
            payload = deployment_placement_payload_for_request(
                session.lifecycle, request=request, pose_factory=deployment
            )
        elif family == "submit_stratagem_target_proposal":
            payload = choices.generate_payload(request=request)
        elif family in ("resolve_sequencing_order", "select_deployment_unit"):
            option = ids[0]
        elif state.stage is not GameLifecycleStage.BATTLE:
            option = SETUP[family]
        elif isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
            option = f"{rule.HOOK}:decline"
        elif family == "select_movement_unit":
            option = IDOL if follow and IDOL in ids else ids[0]
            mover = option
        elif family == "select_movement_action":
            option = (
                "normal_move"
                if mover in (KILLER, target) or (follow and mover == JAKHALS)
                else "remain_stationary"
            )
        elif (
            family == "submit_movement_proposal"
            and state.current_battle_phase == BattlePhase.MOVEMENT
        ):
            move = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert move.unit_instance_id == mover
            path = straight_line_witness_for_unit(
                session.lifecycle,
                unit_instance_id=mover,
                dx=7.0 if mover == target else 5.75 if mover == JAKHALS else -12.9,
            )
            payload = validate_json_value(
                MovementProposalPayload(
                    proposal_request_id=move.request_id,
                    proposal_kind=move.proposal_kind,
                    unit_instance_id=mover,
                    movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE.value,
                    witness=path,
                    movement_mode=MovementMode.NORMAL.value,
                    fall_back_mode=None,
                ).to_payload()
            )
        elif family == "select_charging_unit":
            option = KILLER if KILLER in ids else "complete_charge_phase"
        elif family == "select_charge_targets":
            request = select_targets(session, request, (target,), result_id="cult-target")
            assert state.battlefield_state is not None
            (model,) = state.battlefield_state.unit_placement_by_id(KILLER).model_placements
            # Add a rounding allowance to base contact with Angron or the Dishonoured.
            contact = Pose.at((19 + 100 / 25.4 if target == IDOL else 20.1 + 70 / 25.4) + 1e-12, 58)
            payload = validate_json_value(
                ChargeMoveProposal(
                    proposal_request_id=request.request_id,
                    proposal_kind=ProposalKind.CHARGE_MOVE,
                    unit_instance_id=KILLER,
                    movement_phase_action="charge_move",
                    movement_mode=MovementMode.CHARGE,
                    charge_target_unit_instance_ids=(target,),
                    witness=PathWitness.for_paths(
                        ((model.model_instance_id, (model.pose, contact)),)
                    ),
                ).to_payload()
            )
        elif family == "use_stratagem":
            if any(c.stratagem_id in key for c in (cult.DRAWN, cult.VENGEANCE) for key in ids):
                assert declared
                return request
            option = "decline_stratagem_window"
            if counter and any(cult.FAIL.stratagem_id in key for key in ids):
                _reject_cult_choice(
                    session, request, f"use-stratagem:{cult.FAIL.stratagem_id}:target:{KILLER}"
                )
                option = f"use-stratagem:{cult.FAIL.stratagem_id}:target:{JAKHALS}"
        elif counter and family == "select_damage_allocation_model":
            # Keep the front rank engaged so survivors can fight back.
            option = ids[-1]
        elif counter and family == "select_dice_reroll" and request.actor_id == "player-a":
            assert declared
            return request
        elif family == "submit_melee_declaration" and request.actor_id == "player-b":
            payload = _melee_payload(request, target, strike=counter)
            declared = True
        elif family == "select_dice_reroll" and request.actor_id == "player-b" and target == IDOL:
            option = ids[-1]
        elif state.current_battle_phase == BattlePhase.FIGHT:
            submit_fixture_request(session, request)
            continue
        else:
            option = choices.choose_option(request=request)
        if payload is not None:
            status = session.submit_parameterized_payload(
                request_id=request.request_id, result_id=f"cult:{i}", payload=payload
            )
        else:
            status = session.submit_option(
                request_id=request.request_id, result_id=f"cult:{i}", option_id=option
            )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    pytest.fail("Angron did not trigger the destruction decision.")


@pytest.mark.parametrize(
    ("target", "card"), [(JAKHALS, cult.DRAWN), (IDOL, cult.VENGEANCE)], ids=["drawn", "vengeance"]
)
def test_paid_destruction_window(target: str, card: Card) -> None:
    session = LocalGameSession()
    request = _combat_window(session, target)
    state = session.lifecycle.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.FIGHT
    assert request.actor_id == "player-a"
    option = f"use-stratagem:{card.stratagem_id}:target:{target}"
    assert {o.option_id for o in request.options} == {"decline_stratagem_window", option}
    army = state.army_definitions[0]
    destroyed = army.source_unit_by_id(target)
    assert not destroyed.alive_own_models()
    before = state.command_point_total("player-a")
    checkpoint = session.to_persistence_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        session.submit_option(
            request_id=request.request_id,
            result_id="invalid",
            option_id=option.replace(target, KILLER),
        )
    assert session.to_persistence_payload() == checkpoint
    decline = session.submit_option(
        request_id=request.request_id, result_id="decline", option_id="decline_stratagem_window"
    )
    assert decline.status_kind is not LifecycleStatusKind.INVALID
    unpaid = session.lifecycle.state
    assert unpaid is not None
    assert unpaid.command_point_total("player-a") == before
    assert not unpaid.stratagem_use_records
    assert len(unpaid.army_definitions[0].units) == len(army.units)
    assert all(e.source_rule_id != card.source_id for e in unpaid.persisting_effects)
    session = LocalGameSession.from_persistence_payload(checkpoint)
    assert session.to_persistence_payload() == checkpoint
    state = session.lifecycle.state
    assert state is not None
    status = session.submit_option(request_id=request.request_id, result_id="pay", option_id=option)
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    assert state.command_point_total("player-a") == before - card.command_point_cost
    (use,) = state.stratagem_use_records
    assert use.source_id == card.source_id
    assert use.effects_resolved
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == (target,)
    for player in ("player-a", "player-b"):
        (record,) = session.view(viewer_player_id=player)["public_stratagem_use_records"]
        assert isinstance(record, dict)
        assert record["stratagem_id"] == card.stratagem_id
        assert record["command_point_cost"] == card.command_point_cost
    if target == JAKHALS:
        (new,) = (u for u in state.army_definitions[0].units if u not in army.units)
        assert new.unit_instance_id != target
        assert len(new.alive_own_models()) == 10
        assert "JAKHALS" in new.keywords
        assert set(new.own_model_ids()).isdisjoint(destroyed.own_model_ids())
        reserve = state.reserve_state_for_unit(new.unit_instance_id)
        assert reserve is not None
        assert reserve.reserve_kind is ReserveKind.STRATEGIC_RESERVES
        assert reserve.status is ReserveStatus.IN_RESERVES
        paid = session.to_persistence_payload()
        resumed = LocalGameSession.from_persistence_payload(paid)
        assert resumed.to_persistence_payload() == paid
        prior_count = len(state.objective_control_records)
        final_move = pending_request(resumed)
        assert final_move.decision_type == "submit_movement_proposal"
        submit_fixture_request(resumed, final_move)
        _assert_replacement_history(resumed, new.unit_instance_id, prior_count)
        assert_exact_replay(resumed)
        _arrive(resumed, new.unit_instance_id)
        _assert_arrival_history(resumed, new.unit_instance_id)
        assert_exact_replay(resumed)
    else:
        (effect,) = (e for e in state.persisting_effects if e.source_rule_id == card.source_id)
        assert isinstance(effect.effect_payload, dict)
        assert effect.effect_payload["killer_unit_instance_id"] == KILLER
        assert effect.effect_payload["killer_components"] == [KILLER]
        assert_exact_replay(session)


def _forged_inventory(
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    models: tuple[PrimaryMissionBoundaryModelState, ...],
) -> PrimaryMissionBoundaryCheckpoint:
    # Recompute hashes so rejection must come from independent roster authority.
    return PrimaryMissionBoundaryCheckpoint.create(
        boundary_kind=checkpoint.boundary_kind,
        game_id=checkpoint.game_id,
        player_id=checkpoint.player_id,
        active_player_id=checkpoint.active_player_id,
        battle_round=checkpoint.battle_round,
        phase=checkpoint.phase,
        battlefield_id=checkpoint.battlefield_id,
        model_states=models,
        attached_unit_formation_jsons=checkpoint.attached_unit_formation_jsons,
        battle_shocked_unit_instance_ids=checkpoint.battle_shocked_unit_instance_ids,
        advanced_unit_state_jsons=checkpoint.advanced_unit_state_jsons,
        fell_back_unit_state_jsons=checkpoint.fell_back_unit_state_jsons,
        shot_unit_instance_ids=checkpoint.shot_unit_instance_ids,
        objective_control_modifier_sources=checkpoint.objective_control_modifier_sources,
        active_primary_marker_jsons=checkpoint.active_primary_marker_jsons,
        active_secondary_mission_card_jsons=checkpoint.active_secondary_mission_card_jsons,
        completed_mission_action_state_jsons=checkpoint.completed_mission_action_state_jsons,
        primary_unit_destruction_state_jsons=checkpoint.primary_unit_destruction_state_jsons,
        starting_strength_record_jsons=checkpoint.starting_strength_record_jsons,
        active_secondary_mission_ids=checkpoint.active_secondary_mission_ids,
        mission_action_prior_use_jsons=checkpoint.mission_action_prior_use_jsons,
        objective_control_modifier_scope_id=checkpoint.objective_control_modifier_scope_id,
    )


def _assert_replacement_history(session: LocalGameSession, unit_id: str, prior_count: int) -> None:
    state = session.lifecycle.state
    assert state is not None
    authorities = state.objective_control_record_authorities
    assert len(authorities) > prior_count
    for index, authority in enumerate(authorities):
        checkpoint = authority.boundary_checkpoint
        added = tuple(
            row for row in checkpoint.model_states if row.component_unit_instance_id == unit_id
        )
        assert len(added) == (0 if index < prior_count else 10)
    old = authorities[prior_count - 1].boundary_checkpoint
    new = authorities[prior_count].boundary_checkpoint
    assert old.phase == "charge"
    assert new.phase == "fight"
    later_models = tuple(
        row for row in new.model_states if row.component_unit_instance_id == unit_id
    )
    assert {row.presence for row in later_models} == {"reserves"}
    original = old.model_states[0]
    other = "player-b" if original.owner_player_id == "player-a" else "player-a"
    for position, models, diagnostic in (
        (prior_count - 1, old.model_states[1:], "model inventory"),
        (prior_count - 1, (*old.model_states, *later_models), "model inventory"),
        (
            prior_count - 1,
            (replace(original, model_instance_id="unknown"), *old.model_states[1:]),
            "model inventory",
        ),
        (
            prior_count - 1,
            (replace(original, owner_player_id=other), *old.model_states[1:]),
            "model identity",
        ),
        (
            prior_count,
            tuple(row for row in new.model_states if row.component_unit_instance_id != unit_id),
            "model inventory",
        ),
    ):
        entry = authorities[position]
        forged = ObjectiveControlRecordAuthority.create(
            record=state.objective_control_records[position],
            boundary_checkpoint=_forged_inventory(entry.boundary_checkpoint, models),
            retained_sticky_objective_control_states=entry.retained_sticky_objective_control_states,
        )
        payload = state.to_payload()
        payload["objective_control_record_authorities"][position] = forged.to_payload()
        with pytest.raises(GameLifecycleError, match=diagnostic):
            GameState.from_payload(payload)
    controller = session.lifecycle.decision_controller
    events = tuple(controller.event_log.records)
    decisions = tuple(controller.records)
    orders = replacement_orders(state, events, decisions)
    event_index = orders[unit_id]
    assert len(orders) == 1
    early, late = (state.objective_control_records[i] for i in (prior_count - 1, prior_count))
    before = objective_control_boundary_event_index_or_none(event_records=events, record=early)
    after = objective_control_boundary_event_index_or_none(event_records=events, record=late)
    assert before is not None
    assert after is not None
    assert before < event_index < after
    handler = events[event_index]
    assert isinstance(handler.payload, dict)
    rejected = replace(handler, payload={**handler.payload, "status": "rejected"})
    with pytest.raises(GameLifecycleError, match="one applied handler event"):
        replacement_orders(
            state, (*events[:event_index], rejected, *events[event_index + 1 :]), decisions
        )
    with pytest.raises(GameLifecycleError, match="event cutoff"):
        boundary_roster(
            state=state, record=early, checkpoint=old, orders=orders, boundary_index=after
        )
    with pytest.raises(GameLifecycleError, match="event cutoff"):
        boundary_roster(
            state=state, record=late, checkpoint=new, orders=orders, boundary_index=event_index
        )
    assert state.to_payload() == GameState.from_payload(state.to_payload()).to_payload()


def _arrive(session: LocalGameSession, unit_id: str) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert state.battle_round == 2
    army = state.army_definitions[0]
    unit = army.source_unit_by_id(unit_id)
    choices = ContinuationChoices()
    for i in range(16):
        request = pending_request(session)
        family = request.decision_type
        ids = [o.option_id for o in request.options]
        if family == "submit_placement_proposal":
            move = MovementProposalRequest.from_decision_request_payload(request.payload)
            assert move.unit_instance_id == unit_id
            placement = UnitPlacement(
                army_id=army.army_id,
                player_id=army.player_id,
                unit_instance_id=unit_id,
                model_placements=tuple(
                    ModelPlacement(
                        army_id=army.army_id,
                        player_id=army.player_id,
                        unit_instance_id=unit_id,
                        model_instance_id=m.model_instance_id,
                        pose=Pose.at(1.35 + 1.5 * (n % 2), 10 + 1.5 * (n // 2)),
                    )
                    for n, m in enumerate(unit.own_models)
                ),
            )
            proposal = PlacementProposalPayload(
                proposal_request_id=move.request_id,
                proposal_kind=move.proposal_kind,
                unit_instance_id=unit_id,
                placement_kind=BattlefieldPlacementKind.STRATEGIC_RESERVES,
                attempted_placement=placement,
                large_model_exceptions=(),
            )
            status = session.submit_parameterized_payload(
                request_id=request.request_id,
                result_id=f"arrival:{i}",
                payload=validate_json_value(proposal.to_payload()),
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
            reserve = state.reserve_state_for_unit(unit_id)
            assert reserve is not None
            assert reserve.status is ReserveStatus.ARRIVED
            assert state.battlefield_state is not None
            assert state.battlefield_state.unit_placement_by_id(unit_id) == placement
            return
        if isinstance(request.payload, dict) and request.payload.get("hook_id") == rule.HOOK:
            option = f"{rule.HOOK}:decline"
        elif family == "resolve_sequencing_order":
            option = ids[0]
        elif family == "select_movement_unit":
            option = unit_id
        elif family == "select_movement_action":
            option = MovementPhaseActionKind.INGRESS.value
        else:
            option = choices.choose_option(request=request)
        status = session.submit_option(
            request_id=request.request_id, result_id=f"arrival:{i}", option_id=option
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    pytest.fail("No replacement Ingress decision.")


def _assert_arrival_history(session: LocalGameSession, unit_id: str) -> None:
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    controller = session.lifecycle.decision_controller
    events = tuple(controller.event_log.records)
    decisions = tuple(controller.records)
    created = replacement_orders(state, events, decisions)[unit_id]
    (arrived,) = (i for i, e in enumerate(events) if e.event_type == "reinforcement_unit_arrived")
    first, second = (
        i
        for i, e in enumerate(events)
        if e.event_type == "battle_shock_step_snapshot_created"
        and isinstance(e.payload, dict)
        and e.payload["active_player_id"] == "player-a"
    )
    assert first < created < second < arrived
    army = state.army_definitions[0]
    unit = army.source_unit_by_id(unit_id)
    poses = {
        m.model_instance_id: m.pose
        for m in state.battlefield_state.unit_placement_by_id(unit_id).model_placements
    }
    assert set(poses) == set(unit.own_model_ids())
    original = {
        m.model_instance_id
        for a in state.army_definitions
        for u in a.units
        if u.unit_instance_id != unit_id
        for m in u.own_models
    }

    def physical(
        index: int, history: tuple[EventRecord, ...] = events
    ) -> dict[str, PhysicalModelAuthority]:
        return {
            row.model_instance_id: row
            for row in physical_model_authority_before_event(
                state=state, event_records=history, decision_records=decisions, event_index=index
            )
        }

    early = physical(first)
    assert set(early) == original
    assert all(
        early[mid].presence == "battlefield"
        for mid in army.source_unit_by_id(JAKHALS).own_model_ids()
    )
    assert set(physical(created)) == original
    for index in (created + 1, second, arrived, arrived + 1):
        rows = physical(index)
        assert set(rows) == original | set(poses)
        assert all(
            rows[mid].presence == "destroyed"
            for mid in army.source_unit_by_id(JAKHALS).own_model_ids()
        )
        for model in unit.own_models:
            mid = model.model_instance_id
            assert rows[mid] == PhysicalModelAuthority(
                model_instance_id=mid,
                presence="reserves" if index <= arrived else "battlefield",
                pose=None if index <= arrived else poses[mid],
                wounds_remaining=model.initial_wounds,
            )

    def candidates(index: int) -> tuple[CommandBattleShockCandidate, ...]:
        payload = events[index].payload
        assert isinstance(payload, dict)
        inventory = payload["battle_shock_candidate_inventory"]
        assert isinstance(inventory, list)
        return tuple(
            CommandBattleShockCandidate.from_payload(cast(CommandBattleShockCandidatePayload, row))
            for row in inventory
        )

    prior = candidates(first)
    current = candidates(second)
    assert {c.unit_instance_id for c in prior} == {JAKHALS, "cult-a:kharn-the-betrayer"}
    assert {c.unit_instance_id for c in current} == {unit_id, "cult-a:kharn-the-betrayer"}
    with pytest.raises(
        GameLifecycleError, match="candidate inventory lacks exact historical authority"
    ):
        validate_historical_command_candidate_inventory(
            state=state,
            event_records=events,
            decision_records=decisions,
            snapshot_index=first,
            battle_round=1,
            active_player_id="player-a",
            phase_start_battle_shocked_unit_ids=(),
            candidates=current,
        )
    handler = events[created]
    assert isinstance(handler.payload, dict)
    rejected = replace(handler, payload={**handler.payload, "status": "rejected"})
    with pytest.raises(GameLifecycleError, match="one applied handler event"):
        physical(first, (*events[:created], rejected, *events[created + 1 :]))
    arrival = events[arrived]
    assert isinstance(arrival.payload, dict)
    orphaned = replace(arrival, payload={**arrival.payload, "result_id": "other"})
    with pytest.raises(GameLifecycleError, match="one accepted placement decision"):
        validate_primary_reserve_entry_lifecycle_integrity(
            state=state,
            event_records=(*events[:arrived], orphaned, *events[arrived + 1 :]),
            decision_records=decisions,
            stratagem_indexes_by_player_id=None,
        )
    missing = replace(arrival, payload={**arrival.payload, "transition_batch": None})
    with pytest.raises(GameLifecycleError, match="drifted from restored state"):
        physical(first, (*events[:arrived], missing, *events[arrived + 1 :]))


def _check_cult_hit(request: DecisionRequest, card: Card, mandatory: bool) -> str:
    data = payload_object(request.payload)
    permission = payload_object(data["permission"])
    context = payload_object(data["attack_context"])
    assert request.actor_id == "player-a"
    assert permission["source_id"] == card.source_id
    assert permission["owning_player_id"] == request.actor_id
    assert permission["timing_window"] == data["roll_type"] == "attack_sequence.hit"
    assert context["unit_instance_id"] == JAKHALS
    if card == cult.VENGEANCE:
        assert payload_object(context["source_payload"])["killer_unit_instance_id"] == KILLER
        assert context["weapon_profile_id"] == "000002628:autopistol:standard"
        assert context["phase"] == "shooting"
    else:
        assert context["phase"] == "fight"
    assert permission.get("mandatory", False) is mandatory
    assert [o.option_id for o in request.options] == (
        ["reroll:0"] if mandatory else ["decline", "reroll:0"]
    )
    if mandatory:
        assert data["current_values"] == [1]
    return payload_text(data["roll_id"])


def _reject_cult_choice(game: LocalGameSession, request: DecisionRequest, option: str) -> None:
    before = game.lifecycle.to_payload()
    with pytest.raises(DecisionError, match="finite action space"):
        game.submit_option(
            request_id=request.request_id, result_id="wrong-cult-choice", option_id=option
        )
    assert game.lifecycle.to_payload() == before


def _replay_cult_route(game: LocalGameSession, label: str) -> None:
    saved = payload_object(game.to_persistence_payload())
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    replay = ReplayRunner.from_payload(game.replay_artifact(artifact_id=label)).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.final_event_log_hash == saved["event_log_hash"]
    print(label, replay.reproduced_decision_count, replay.final_event_log_hash, flush=True)


def test_jakhals_shoot_the_killer_in_the_next_round() -> None:
    (page,) = prices.cult_audit().observations
    assert page.capture_sha256 == "00f628d03eb7581ab045cbfff94123bc6b1522ef833ec54e5933fb0201c522e3"
    rule_text = page.operative_text.split("BLOODY VENGEANCE")[1].split("DRAWN TO THE SLAUGHTER")[0]
    assert "Until the end of the battle" in rule_text
    assert "the enemy unit that just destroyed your unit, you can re-roll the Hit roll" in rule_text
    game = LocalGameSession()
    request = _combat_window(game, IDOL, follow=True)
    assert request.actor_id == "player-a"
    assert request.decision_type == "use_stratagem"
    _reject_cult_choice(
        game, request, f"use-stratagem:{cult.VENGEANCE.stratagem_id}:target:{JAKHALS}"
    )
    status = game.submit_option(
        request_id=request.request_id,
        result_id="avenge-0",
        option_id=f"use-stratagem:{cult.VENGEANCE.stratagem_id}:target:{IDOL}",
    )
    assert status.status_kind != LifecycleStatusKind.INVALID
    choices = ContinuationChoices()
    for i in range(1, 35):
        status = game.advance_until_decision_or_terminal()
        r = status.decision_request
        assert r is not None
        f = r.decision_type
        state = game.lifecycle.state
        assert state is not None
        (use,) = state.stratagem_use_records
        assert use.command_point_cost == 1
        assert use.command_point_transaction_id
        assert use.targeted_unit_instance_ids == (IDOL,)
        (effect,) = (
            e for e in state.persisting_effects if e.source_rule_id == cult.VENGEANCE.source_id
        )
        assert effect.expiration == EffectExpiration.end_of_battle()
        rid = f"avenge-{i}"
        if f == "select_dice_reroll":
            assert state.battle_round == 2
            _avenge_choices(game, r)
            return
        if f == "submit_movement_proposal" and state.current_battle_phase == BattlePhase.MOVEMENT:
            result = submit_default_movement_proposal_if_pending(
                game.lifecycle, status, result_id=rid, dx=3.5, dy=0.0
            )
            assert result.status_kind != LifecycleStatusKind.INVALID
            continue
        if f == "submit_shooting_declaration":
            rows = weapon_rows(r)
            assert rows
            assert all(row["weapon_profile_id"] == "000002628:autopistol:standard" for row in rows)
            declare_shooting(game, r, rows, [KILLER] * len(rows))
            continue
        if f == "use_stratagem":
            option = "decline_stratagem_window"
        elif f == "resolve_sequencing_order":
            option = r.options[0].option_id
        elif isinstance(r.payload, dict) and r.payload.get("hook_id") == rule.HOOK:
            option = f"{rule.HOOK}:decline"
        elif f == "select_movement_action":
            option = "normal_move"
        elif f == "select_shooting_unit":
            option = JAKHALS
        elif f == "select_shooting_type":
            option = "normal"
        elif f.startswith("submit_") or state.current_battle_phase == BattlePhase.FIGHT:
            submit_fixture_request(game, r)
            continue
        else:
            option = choices.choose_option(request=r)
        result = game.submit_option(request_id=r.request_id, result_id=rid, option_id=option)
        assert result.status_kind != LifecycleStatusKind.INVALID
    pytest.fail("No Bloody Vengeance Hit choice after destruction.")


def _avenge_choices(game: LocalGameSession, request: DecisionRequest) -> None:
    first = _check_cult_hit(request, cult.VENGEANCE, False)
    assert payload_object(request.payload)["current_values"] == [6]
    _reject_cult_choice(game, request, "reroll:1")
    from copy import deepcopy

    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.replay import ReplayArtifact

    start = game.lifecycle.to_payload()
    fork = LocalGameSession(GameLifecycle.from_payload(deepcopy(start)))
    assert pending_request(fork) == request
    fork.submit_option(request_id=request.request_id, result_id="keep-hit", option_id="decline")
    assert any(
        e.event_type == "dice_reroll_declined" and payload_object(e.payload)["roll_id"] == first
        for e in fork.lifecycle.decision_controller.event_log.records
    )
    artifact = ReplayArtifact.capture(
        artifact_id="keep-hit", initial_lifecycle_payload=start, final_lifecycle=fork.lifecycle
    )
    replay = ReplayRunner.from_payload(artifact.to_payload()).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == 1
    print("keep-hit", replay.reproduced_decision_count, replay.final_event_log_hash, flush=True)
    game.submit_option(request_id=request.request_id, result_id="replace-hit", option_id="reroll:0")
    records = game.lifecycle.decision_controller.event_log.records
    resolved = payload_object(
        next(e.payload for e in reversed(records) if e.event_type == "dice_reroll_resolved")
    )
    assert payload_object(resolved["original_result"])["roll_id"] == first
    rerolls = resolved["rerolls"]
    assert isinstance(rerolls, list)
    (replacement,) = rerolls
    assert payload_object(replacement)["decision_id"] == "replace-hit"
    _replay_cult_route(game, "vengeance")


def test_survivors_without_a_friendly_idol_must_reroll_ones() -> None:
    (page,) = prices.cult_audit().observations
    assert page.capture_sha256 == "00f628d03eb7581ab045cbfff94123bc6b1522ef833ec54e5933fb0201c522e3"
    text = page.operative_text.split("FAIL NOT THE BLOOD GOD")[1].split("BRAZEN IDOL")[0]
    assert "Until the end of the phase" in text
    assert "re-roll a Hit roll of 1" in text
    game = LocalGameSession()
    request = _combat_window(game, JAKHALS, follow=True)
    assert request.decision_type == "select_dice_reroll"
    state = game.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == (JAKHALS,)
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == cult.FAIL.source_id)
    assert effect.expiration == EffectExpiration.end_phase(
        battle_round=1, phase=BattlePhase.FIGHT, player_id="player-b"
    )
    _check_cult_hit(request, cult.FAIL, True)
    _reject_cult_choice(game, request, "decline")
    decision = game.submit_option(
        request_id=request.request_id, result_id="required-hit", option_id="reroll:0"
    )
    assert decision.status_kind != LifecycleStatusKind.INVALID
    for index in range(30):
        r = pending_request(game)
        if state.battle_round == 2:
            break
        if r.decision_type == "use_stratagem":
            assert any(o.option_id == "decline_stratagem_window" for o in r.options)
            game.submit_option(
                request_id=r.request_id,
                result_id=f"pass-{index}",
                option_id="decline_stratagem_window",
            )
            continue
        if r.decision_type == "select_dice_reroll":
            _check_cult_hit(r, cult.FAIL, True)
            game.submit_option(
                request_id=r.request_id, result_id=f"repeat-{index}", option_id="reroll:0"
            )
            continue
        assert r.decision_type == "submit_movement_proposal"
        submit_fixture_request(game, r)
    assert state.battle_round == 2
    assert not any(e.source_rule_id == cult.FAIL.source_id for e in state.persisting_effects)
    _replay_cult_route(game, "fail")
