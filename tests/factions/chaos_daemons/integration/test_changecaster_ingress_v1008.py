"""A Changecaster leading Blue Horrors can arrive only with its own Bodyguard."""

from dataclasses import replace

import pytest

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.enrapturess import (
    assert_replay,
    daemon_unit,
    muster_daemon_duel,
    resume,
)
from tests.phase15c_fight_order_helpers import unit_placement_at
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.list_validation import AttachmentDeclaration
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.reserves import ReserveStatus
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike, unit_has_infiltrators
from warhammer40k_core.geometry.pose import Pose

LEADER = "army-alpha:leader"
OTHER = "army-alpha:other"
GUARD = "army-alpha:blue"
GROUP = "attached-unit:" + GUARD
ENEMY = "army-beta:belakor"
DECLINE = "decline_stratagem_window"


def _round_two() -> LocalGameSession:
    caster = ("000001462:changecaster", 1)
    cfg = muster_daemon_duel(
        "01",
        (
            daemon_unit("other", 60, caster),
            daemon_unit("leader", 60, caster),
            daemon_unit("blue", 115, ("000002583:blue-horrors", 10)),
        ),
        (),
    )
    ours, theirs = cfg.army_muster_requests
    ours = replace(ours, attachment_declarations=(AttachmentDeclaration("leader", "blue"),))
    s = LocalGameSession()
    s.start(replace(cfg, army_muster_requests=(ours, theirs)))
    opts = {
        "select_secondary_missions": "fixed:assassination:bring_it_down",
        "select_reserve_declaration": "complete_reserve_declarations",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
        "use_stratagem": DECLINE,
        "select_movement_action": "remain_stationary",
    }
    declared = False
    for i in range(48):
        r = begin(s)
        state = s.lifecycle.state
        assert state
        ids = [o.option_id for o in r.options]
        k = r.decision_type
        rid = f"setup-{i}"
        if k == "select_reserve_declaration" and r.actor_id == "player-a":
            group = "declare_deep_strike:" + GROUP
            assert (group in ids) is not declared
            assert "declare_deep_strike:" + OTHER in ids
            assert all("declare_deep_strike:" + u not in ids for u in (GUARD, LEADER))
            option = opts[k] if declared else group
            declared = True
        elif k == "select_deployment_unit":
            option = "deploy:" + (OTHER if r.actor_id == "player-a" else ENEMY)
            assert ids == [option]
        elif k in ("submit_deployment_placement", "submit_stratagem_target_proposal"):
            data = (
                deployment_placement_payload_for_request(
                    s.lifecycle,
                    request=r,
                    pose_factory=lambda _i, p, _m: (
                        Pose.at(40.8, 2.4) if p == "player-b" else Pose.at(3, 57)
                    ),
                )
                if k == "submit_deployment_placement"
                else stratagem_decline_payload()
            )
            result = s.submit_parameterized_payload(
                request_id=r.request_id, result_id=rid, payload=data
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
            continue
        elif k == "select_movement_unit":
            option = next(u for u in (OTHER, ENEMY, GROUP) if u in ids)
            if option == GROUP and state.battle_round == 2:
                assert declared
                assert ids == [GROUP]
                return resume(s)
        elif k in ("select_faction_rule_battle_round_option", "resolve_sequencing_order"):
            option = min(ids)
        else:
            option = opts[k]
        choose(s, option, result_id=rid)
    pytest.fail("Missing second-round reserve selection")


def test_changecaster_deep_strike_preserves_the_physical_leader() -> None:
    s = _round_two()
    st = s.lifecycle.state
    assert st
    assert st.battlefield_state
    assert all(a.roster_legality_report.is_legal for a in st.army_definitions)
    army = st.army_definition_for_player("player-a")
    assert army
    leader, guard, other = (army.source_unit_by_id(u) for u in (LEADER, GUARD, OTHER))
    assert leader.datasheet_id == other.datasheet_id == "000001462"
    assert unit_has_deep_strike(leader)
    assert unit_has_deep_strike(guard)
    assert unit_has_infiltrators(guard)
    assert not unit_has_infiltrators(leader)
    members = sorted((*leader.own_model_ids(), *guard.own_model_ids()))
    assert len(members) == 11
    start = st.battlefield_state
    bystander = start.unit_placement_by_id(OTHER)
    (enemy,) = start.unit_placement_by_id(ENEMY).model_placements
    rear = unit_placement_at(
        guard,
        army_id=army.army_id,
        player_id=army.player_id,
        poses=tuple(Pose.at(28.7 - 1.3 * i, y) for y in (1.75, 3.05) for i in range(5)),
    )
    for i, x in enumerate((30.3, 30.1)):
        assert sorted(st.unarrived_reserve_model_ids()) == members
        choose(s, GROUP, result_id=f"move-{i}")
        choose(s, "ingress", result_id=f"arrive-{i}")
        req = choose(s, DECLINE, result_id=f"decline-{i}")
        assert req.decision_type == "submit_placement_proposal"
        assert req.actor_id == "player-a"
        ctx = MovementProposalRequest.from_decision_request_payload(req.payload)
        assert ctx.unit_instance_id == GROUP
        assert ctx.context
        assert ctx.context["model_instance_ids"] == members
        assert ctx.placement_kinds == (BattlefieldPlacementKind.DEEP_STRIKE,)
        front = unit_placement_at(
            leader, army_id=army.army_id, player_id=army.player_id, poses=(Pose.at(x, 2.4),)
        )
        placement = RulesUnitPlacement(GROUP, (front, rear))
        proposal = PlacementProposalPayload(
            req.request_id,
            ctx.proposal_kind,
            GROUP,
            BattlefieldPlacementKind.DEEP_STRIKE,
            attempted_rules_unit_placement=placement,
        )
        if i == 0:
            duplicate = unit_placement_at(
                other, army_id=army.army_id, player_id=army.player_id, poses=(Pose.at(x, 2.4),)
            )
            swapped = replace(
                proposal,
                attempted_rules_unit_placement=RulesUnitPlacement(GROUP, (duplicate, rear)),
            )
            before = s.lifecycle.to_payload()
            invalid = s.submit_parameterized_payload(
                request_id=req.request_id,
                result_id="swap",
                payload=validate_json_value(swapped.to_payload()),
            )
            assert invalid.status_kind is LifecycleStatusKind.INVALID
            validation = payload_object(payload_object(invalid.payload)["proposal_validation"])
            faults = validation["violations"]
            assert isinstance(faults, list)
            assert [payload_object(v)["violation_code"] for v in faults] == [
                "proposal_component_unit_drift"
            ]
            assert s.lifecycle.to_payload() == before
            s = resume(s)
            st = s.lifecycle.state
            assert st
        result = s.submit_parameterized_payload(
            request_id=req.request_id,
            result_id=f"place-{i}",
            payload=validate_json_value(proposal.to_payload()),
        )
        if i == 0:
            assert result.status_kind is LifecycleStatusKind.INVALID
            rows = payload_object(result.payload)["violations"]
            assert isinstance(rows, list)
            (fault,) = rows
            row = payload_object(fault)
            assert row["violation_code"] == "reserve_enemy_distance"
            assert row["model_instance_id"] == leader.own_model_ids()[0]
            assert row["blocker_id"] == enemy.model_instance_id
            assert st.battlefield_state == start
            assert not events(s, "reinforcement_unit_arrived")
        else:
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.payload
            (arrival,) = events(s, "reinforcement_unit_arrived")
            assert arrival["request_id"] == req.request_id
            assert arrival["unit_instance_id"] == GROUP
            assert arrival["rules_unit_placement"] == placement.to_payload()
    s = resume(s)
    state = s.lifecycle.state
    assert state
    assert state.battlefield_state
    assert state.battlefield_state.unit_placement_by_id(OTHER) == bystander
    assert not state.unarrived_reserve_model_ids()
    reserved = state.reserve_state_for_unit(GROUP)
    assert reserved
    assert reserved.status is ReserveStatus.ARRIVED
    assert reserved.arrived_battle_round == 2
    assert reserved.arrived_phase == BattlePhase.MOVEMENT.value
    view = rules_unit_view_by_id(state=state, unit_instance_id=LEADER)
    assert view.unit_instance_id == GROUP
    assert sorted(m.model_instance_id for m in view.alive_models()) == members
    assert_replay(s)
