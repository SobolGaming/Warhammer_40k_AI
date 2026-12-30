"""Restore the complete formation and verify the deployed physical footprint."""

from dataclasses import replace

from tests.deployment_submission_helpers import deployment_placement_payload_for_request
from tests.factions.chaos_daemons.december_game import december_config
from tests.factions.chaos_daemons.december_psychic import epitome_daemonettes_config
from tests.factions.chaos_daemons.enrapturess import enrapturess_config, resume
from tests.phase15c_fight_order_helpers import unit_placement_at
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind, UnitPlacement
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.list_validation import AttachmentDeclaration, UnitMusterSelection
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalRequest,
    PlacementProposalPayload,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose

ANCHORS = {
    "scribes": (2.7, 57),
    "leader": (8, 57),
    "tree": (13.4, 58),
    "rotigus": (19, 57),
    "harp": (2.7, 57),
    "mirror": (19, 57),
    "blue": (28, 56),
    "belakor": (40.8, 2.4),
}


def pose(index: int, _player: str, model: str) -> Pose:
    x, y = ANCHORS[model.split(":")[1]]
    return Pose.at(x + 1.35 * (index % 5), y + 1.35 * (index // 5))


def test_joint_deep_strike() -> None:
    c = enrapturess_config(attached=False, solo=True, seed="01")
    assert c.army_catalog is not None
    a, b = c.army_muster_requests
    assert a.warlord_selection is not None
    units = tuple(
        UnitMusterSelection(
            unit_selection_id=key,
            datasheet_id=mid.split(":")[0],
            model_profile_selections=(ModelProfileSelection(mid, n),),
        )
        for key, mid, n in [
            ("scribes", "000001119:the-blue-scribes", 1),
            ("blue", "000002583:blue-horrors", 10),
            ("tree", "000001470:feculent-gnarlmaw", 1),
            ("leader", "000004100:tormentbringer", 1),
            ("mirror", "000001647:contorted-epitome", 1),
        ]
    )
    original = december_config().army_muster_requests[0]
    (big,) = (u for u in original.unit_selections if u.unit_selection_id == "rotigus")
    guard = epitome_daemonettes_config(attached=True).army_muster_requests[0].unit_selections[1]
    units = (*units, *a.unit_selections, big, guard)
    a0 = replace(
        a,
        attachment_declarations=(AttachmentDeclaration("mirror", "daemonettes"),),
        unit_selections=units,
        warlord_selection=replace(
            a.warlord_selection,
            unit_selection_id="scribes",
            model_profile_id="000001119:the-blue-scribes",
        ),
        unit_points=(),
        points_source_package_id=None,
    )
    amounts = calculate_mfm_army_points(
        catalog=c.army_catalog, request=a0
    ).roster_unit_point_values()
    a = replace(a0, points_source_package_id=a.points_source_package_id, unit_points=amounts)
    assert a.roster_legality_required
    assert b.roster_legality_required

    session = LocalGameSession()
    session.start(replace(c, army_muster_requests=(a, b)))
    prefix = "army-alpha:"
    root = "attached-unit:" + prefix + "daemonettes"
    arrivals = (prefix + "scribes", root, prefix + "blue")
    declared: list[str] = []
    placed: list[str] = []
    denied: list[str] = []
    for i in range(100):
        q = begin(session)
        state = session.lifecycle.state
        assert state is not None
        ids = [o.option_id for o in q.options]
        kind = q.decision_type
        rid = f"arrival-{i}"
        if kind == "select_reserve_declaration" and q.actor_id == "player-a":
            assert all(
                "declare_deep_strike:" + prefix + x not in ids
                for x in ("mirror", "daemonettes", "tree")
            )
            if len(declared) < 3:
                uid = arrivals[len(declared)]
                option = "declare_deep_strike:" + uid
                assert option in ids
                declared.append(uid)
            else:
                option = "complete_reserve_declarations"
        elif kind == "select_deployment_unit":
            option = ids[0]
        elif kind in ("submit_deployment_placement", "submit_stratagem_target_proposal"):
            payload = (
                deployment_placement_payload_for_request(
                    session.lifecycle, request=q, pose_factory=pose
                )
                if kind == "submit_deployment_placement"
                else stratagem_decline_payload()
            )
            status = session.submit_parameterized_payload(
                request_id=q.request_id, result_id=rid, payload=payload
            )
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
            continue
        elif kind == "select_movement_unit":
            choices = [key for key in ids if key not in arrivals]
            option = choices[0] if choices else next(uid for uid in arrivals if uid in ids)
        elif kind == "select_movement_action":
            option = (
                "ingress" if "ingress" in ids and state.battle_round >= 2 else "remain_stationary"
            )
        elif kind == "submit_placement_proposal":
            ctx = MovementProposalRequest.from_decision_request_payload(q.payload)
            uid = ctx.unit_instance_id
            assert state.battle_round == 2
            assert uid == arrivals[len(placed)]
            assert ctx.placement_kinds == (BattlefieldPlacementKind.DEEP_STRIKE,)
            army = state.army_definition_for_player("player-a")
            assert army is not None
            wrong = uid not in denied

            def unit(
                key: str, x: float, y: float, dx: float, dy: float, army: ArmyDefinition = army
            ) -> UnitPlacement:
                m = army.unit_by_id(prefix + key)
                poses = tuple(
                    Pose.at(x + dx * (idx % 5), y + dy * (idx // 5))
                    for idx, _ in enumerate(m.own_models)
                )
                return unit_placement_at(
                    m, army_id=army.army_id, player_id=army.player_id, poses=poses
                )

            if uid == root:
                group = RulesUnitPlacement(
                    root,
                    (
                        unit("mirror", 31 if wrong else 12, 2.4, 0, 0),
                        unit(
                            "daemonettes", 28.8 if wrong else 14.2, 1.6, -1.4 if wrong else 1.4, 1.4
                        ),
                    ),
                )
                proposal = PlacementProposalPayload(
                    q.request_id,
                    ctx.proposal_kind,
                    uid,
                    BattlefieldPlacementKind.DEEP_STRIKE,
                    attempted_rules_unit_placement=group,
                )
            else:
                one = (
                    unit("blue", 30.9 if wrong else 29, 1.6, -1.3, 1.3)
                    if uid == prefix + "blue"
                    else unit("scribes", 30.2 if wrong else 4, 2.4, 0, 0)
                )
                proposal = PlacementProposalPayload(
                    q.request_id,
                    ctx.proposal_kind,
                    uid,
                    BattlefieldPlacementKind.DEEP_STRIKE,
                    attempted_placement=one,
                )
            before = state.battlefield_state
            result = session.submit_parameterized_payload(
                request_id=q.request_id,
                result_id=rid,
                payload=validate_json_value(proposal.to_payload()),
            )
            if wrong:
                assert result.status_kind is LifecycleStatusKind.INVALID
                assert state.battlefield_state == before
                errors = payload_object(result.payload)["violations"]
                assert isinstance(errors, list)
                assert {payload_text(payload_object(e)["violation_code"]) for e in errors} == {
                    "reserve_enemy_distance"
                }
                denied.append(uid)
            else:
                assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
                placed.append(uid)
                assert events(session, "reinforcement_unit_arrived")[-1]["unit_instance_id"] == uid
                if len(placed) == 3:
                    break
            continue
        elif kind in ("resolve_sequencing_order", "select_faction_rule_battle_round_option"):
            option = min(ids)
        else:
            option = {
                "select_secondary_missions": "fixed:assassination:bring_it_down",
                "select_reserve_declaration": "complete_reserve_declarations",
                "select_prebattle_action": "complete_prebattle_actions",
                "select_shooting_unit": "complete_shooting_phase",
                "select_charging_unit": "complete_charge_phase",
                "use_stratagem": "decline_stratagem_window",
            }[kind]
        choose(session, option, result_id=rid)
    assert placed == denied == declared == list(arrivals)
    restored = resume(session)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="deep-strike")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 79
    print("exact", replay.reproduced_decision_count, replay.final_event_log_hash, flush=True)
