"""Blue Scribes ingress and the next Movement boundary with provisional catalog geometry."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_game import december_config_with_cavalry, events
from tests.factions.chaos_daemons.enrapturess import resume
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    PlayerArmyListUnit,
    army_muster_request_from_player_army_list,
    player_army_list_from_json_bytes,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

SCRIBES = "alpha:scribes"
FLAMERS = "beta:flamers"
ALLY = "alpha:belakor"
ROLLED = "movement_area_damage_rolled"
DONE = "movement_area_damage_resolved"
OUTSIDE = "beta:enemy"
RULE = "40k-app:v1008:chaos-daemons:the-blue-scribes:000001119:sorcerous-barrages"


def _config() -> GameConfig:
    cfg, cav = december_config_with_cavalry()
    assert cfg.army_catalog is not None
    mash = player_army_list_from_json_bytes(prices.roster_bytes("monster-mash"))
    scribes = PlayerArmyListUnit(
        declared_points=75,
        selection=UnitMusterSelection(
            unit_selection_id="scribes",
            datasheet_id="000001119",
            model_profile_selections=(ModelProfileSelection("000001119:the-blue-scribes", 1),),
        ),
    )
    stock = {u.selection.unit_selection_id: u for u in mash.units}
    enemy = {u.selection.unit_selection_id: u for u in cav.units}
    own = (stock["belakor"], scribes)
    rival = replace(
        enemy["belakor"], selection=replace(enemy["belakor"].selection, unit_selection_id="enemy")
    )
    other = (rival, stock["flamers"])
    requests: list[ArmyMusterRequest] = []
    for roster, key, player, units in (
        (mash, "alpha", "player-a", own),
        (cav, "beta", "player-b", other),
    ):
        assert roster.warlord_selection
        army = replace(
            roster,
            army_list_id="scribes-" + key,
            provenance=replace(
                roster.provenance, source_format="test-variant-of-december-" + roster.army_list_id
            ),
            detachment_selection=replace(roster.detachment_selection, enhancement_ids=()),
            units=units,
            attachment_declarations=(),
            enhancement_assignments=(),
            declared_total_points=sum(u.declared_points for u in units),
            warlord_selection=replace(
                roster.warlord_selection, unit_selection_id=units[0].selection.unit_selection_id
            ),
        )
        requests.append(
            army_muster_request_from_player_army_list(
                catalog=cfg.army_catalog, army_list=army, army_id=key, player_id=player
            )
        )
    # Ingress and movement bind geometry to the roll history. Keep the 6 then 5
    # that forces allocation across two physical Flamers after the first casualty.
    return replace(cfg, army_muster_requests=tuple(requests), private_rng_seed="16" * 32)


def _ranges(s: LocalGameSession, *, near: bool) -> None:
    from warhammer40k_core.geometry.base import CircularBase
    from warhammer40k_core.geometry.physical_visibility import physical_model_visibility_prisms

    state = s.lifecycle.state
    assert state
    (source,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=SCRIBES)
    assert source.rules_distance_subjects() == (source,)
    assert isinstance(source.base, CircularBase)
    assert source.base.radius == 30 / 25.4
    body, core, outer = physical_model_visibility_prisms(source)
    assert float(core.lower - body.lower) == 30 / 25.4
    assert float(core.upper - body.lower) == 42 / 25.4
    assert outer.lower == core.lower
    assert outer.upper == body.upper
    assert float(body.upper - body.lower) == 72 / 25.4
    for uid in (OUTSIDE, FLAMERS):
        models = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=uid)
        distances = sorted(source.range_to(m) for m in models)
        if not near or uid == OUTSIDE:
            assert min(distances) > 8
        else:
            assert len(distances) == 3
            assert 5 < distances[0] < 6 < distances[1]


def _allocate(s: LocalGameSession, step: int) -> None:
    from warhammer40k_core.engine.boundary_sequencing import boundary_context
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    life = s.lifecycle
    state = life.state
    assert state
    assert state.current_battle_phase is BattlePhase.MOVEMENT
    assert state.battle_round == 3
    assert state.active_player_id == "player-a"
    window = boundary_context(state, TimingTriggerKind.END_PHASE).timing_window
    (caster,) = rules_unit_view_by_id(state=state, unit_instance_id=SCRIBES).own_models
    (roll,) = events(life, ROLLED)
    data = payload_object(roll.payload)
    assert data["source_rule_id"] == RULE
    assert data["source_rules_unit_instance_id"] == SCRIBES
    assert data["source_model_instance_id"] == caster.model_instance_id
    assert data["targets"] == [FLAMERS]
    assert data["target_unit_instance_id"] == FLAMERS
    assert payload_object(data["ability_damage_source"])["classification"] == "psychic_attack"
    assert (data["d6"], data["mortal_wounds"]) == (6, 5)
    assert not events(life, DONE)
    _ranges(s, near=True)
    first = begin(s)
    models = rules_unit_view_by_id(state=state, unit_instance_id=FLAMERS).own_models
    ids = {m.model_instance_id for m in models}
    assert len(ids) == 3
    assert {m.current_wounds for m in models} == {3}
    assert first.actor_id == "player-b"
    assert {o.option_id for o in first.options} == ids
    # Preserve the spatial casualty order even when the stock models change slots.
    (source,) = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=SCRIBES)
    targets = placed_alive_geometry_models_for_rules_unit(state=state, unit_instance_id=FLAMERS)
    nearest, middle, farthest = sorted(targets, key=source.range_to)
    assert source.range_to(nearest) < 6 < source.range_to(middle) < source.range_to(farthest)
    assert nearest.model_id == f"{FLAMERS}:000001125:pyrocaster:001"
    assert middle.model_id == f"{FLAMERS}:000001125:flamers:002"
    dead = nearest.model_id
    old = DecisionResult.for_request(
        request=first, result_id="old-allocation", selected_option_id=dead
    )
    second = choose(s, dead, result_id=f"ingress-{step}")
    assert second.decision_type == "select_mortal_wound_model"
    assert second.request_id != first.request_id
    assert second.actor_id == "player-b"
    assert {o.option_id for o in second.options} == ids - {dead}
    assert not events(life, DONE)
    restored = resume(s)
    snapshot = restored.lifecycle.to_payload()
    assert restored.lifecycle.submit_decision(old).status_kind is LifecycleStatusKind.INVALID
    assert restored.lifecycle.to_payload() == snapshot
    wounded = middle.model_id
    for fork in (s, restored):
        pending = fork.lifecycle.state
        assert pending
        (caster_now,) = placed_alive_geometry_models_for_rules_unit(
            state=pending, unit_instance_id=SCRIBES
        )
        survivors = placed_alive_geometry_models_for_rules_unit(
            state=pending, unit_instance_id=FLAMERS
        )
        assert len(survivors) == 2
        assert {m.model_id for m in survivors} == ids - {dead}
        assert all(caster_now.range_to(m) > 6 for m in survivors)
        post = choose(fork, wounded, result_id=f"ingress-{step + 1}")
        assert post.decision_type == "submit_stratagem_target_proposal"
        decline = fork.submit_parameterized_payload(
            request_id=post.request_id,
            result_id=f"ingress-{step + 2}",
            payload=stratagem_decline_payload(),
        )
        assert decline.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert begin(fork).decision_type == "use_stratagem"
        shoot = choose(fork, "decline_stratagem_window", result_id=f"ingress-{step + 3}")
        assert shoot.decision_type == "select_shooting_unit"
        after = fork.lifecycle.state
        assert after
        assert after.current_battle_phase is BattlePhase.SHOOTING
        target = rules_unit_view_by_id(state=after, unit_instance_id=FLAMERS)
        assert {m.model_instance_id: m.current_wounds for m in target.own_models} == dict.fromkeys(
            ids, 3
        ) | {dead: 0, wounded: 1}
        assert events(fork.lifecycle, ROLLED) == (roll,)
        (done,) = events(fork.lifecycle, DONE)
        receipt = payload_object(done.payload)
        assert receipt["occurrence_id"] == data["occurrence_id"]
        assert payload_object(receipt["application"])["mortal_wounds"] == 5
        history = fork.lifecycle.decision_controller.event_log.records
        opened, closed = [
            e
            for e in history
            if e.event_type in ("timing_window_opened", "timing_window_resolved")
            and payload_object(e.payload)["timing_window"] == window.to_payload()
        ]
        assert opened.event_id < roll.event_id < done.event_id < closed.event_id
        dice = [
            payload_object(e.payload)
            for e in history
            if e.event_type == "dice_rolled" and opened.event_id < e.event_id < closed.event_id
        ]
        assert [row["roll_id"] for row in dice] == [data["roll_id"], data["damage_roll_id"]]
        assert [row["values"] for row in dice] == [[6], [5]]
    assert s.lifecycle.to_payload() == restored.lifecycle.to_payload()
    assert s.decision_record_count() == restored.decision_record_count()
    replay = ReplayRunner.from_payload(
        restored.replay_artifact(artifact_id="scribes-ingress")
    ).run()
    assert replay.reproduced_exactly, replay.diagnostics
    assert replay.reproduced_decision_count == restored.decision_record_count()
    assert (
        replay.final_event_log_hash
        == payload_object(restored.to_persistence_payload())["event_log_hash"]
    )


def test_scribes_ingress_then_barrages() -> None:
    from tests.deployment_submission_helpers import deployment_placement_payload_for_request
    from tests.phase15c_fight_order_helpers import unit_placement_at
    from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
    from warhammer40k_core.engine.event_log import validate_json_value
    from warhammer40k_core.engine.movement_proposals import (
        MovementProposalRequest,
        PlacementProposalPayload,
    )
    from warhammer40k_core.engine.reserves import ReserveStatus
    from warhammer40k_core.engine.stratagems import stratagem_decline_payload

    s = LocalGameSession()
    s.start(_config())
    declare = "declare_deep_strike:" + SCRIBES
    declared = waited = rejected = arrived_outside_range = moved_in_range = False
    choices = {
        "select_secondary_missions": "fixed:assassination:bring_it_down",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
        "use_stratagem": "decline_stratagem_window",
    }
    for i in range(80):
        req = begin(s)
        kind = req.decision_type
        ids = [o.option_id for o in req.options]
        step = f"ingress-{i}"
        st = s.lifecycle.state
        assert st
        if kind == "select_mortal_wound_model":
            assert arrived_outside_range
            assert moved_in_range
            _allocate(s, i)
            return
        assert not events(s.lifecycle, ROLLED)
        if kind == "select_shooting_unit" and st.battle_round == 2 and req.actor_id == "player-a":
            assert rejected
            _ranges(s, near=False)
            arrived_outside_range = True
        if kind == "select_reserve_declaration":
            if not declared and req.actor_id == "player-a":
                assert declare in ids
                option = declare
                declared = True
            else:
                assert declare not in ids
                option = "complete_reserve_declarations"
        elif kind == "select_deployment_unit":
            option = next(
                "deploy:" + uid for uid in (OUTSIDE, ALLY, FLAMERS) if "deploy:" + uid in ids
            )
        elif kind in ("submit_deployment_placement", "submit_stratagem_target_proposal"):
            data = (
                deployment_placement_payload_for_request(
                    s.lifecycle,
                    request=req,
                    pose_factory=lambda _i, p, _m: (
                        Pose.at(32 + 1.6 * (2 - _i), 2.4)
                        if _m.startswith(FLAMERS + ":")
                        else Pose.at(2.7, 57)
                        if p == "player-a"
                        else Pose.at(40.8, 2.4)
                    ),
                )
                if kind == "submit_deployment_placement"
                else stratagem_decline_payload()
            )
            result = s.submit_parameterized_payload(
                request_id=req.request_id, result_id=step, payload=data
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            continue
        elif kind in ("resolve_sequencing_order", "select_faction_rule_battle_round_option"):
            option = min(ids)
        elif kind == "select_movement_unit":
            option = next(u for u in (SCRIBES, ALLY, OUTSIDE, FLAMERS) if u in ids)
        elif kind == "select_movement_action":
            option = "remain_stationary"
            if payload_object(req.payload)["unit_instance_id"] == SCRIBES:
                assert req.actor_id == "player-a"
                if st.battle_round == 1:
                    waited = True
                elif st.battle_round == 3:
                    option = "normal_move"
                else:
                    assert st.battle_round == 2
                    assert waited
                    option = "ingress"
        elif kind == "submit_placement_proposal":
            assert declared
            assert waited
            assert st.battle_round == 2
            assert req.actor_id == "player-a"
            context = MovementProposalRequest.from_decision_request_payload(req.payload)
            assert context.unit_instance_id == SCRIBES
            arrival = BattlefieldPlacementKind.DEEP_STRIKE
            assert arrival in context.placement_kinds
            army = st.army_definition_for_player("player-a")
            assert army
            assert army.roster_legality_report.is_legal
            scribes = army.source_unit_by_id(SCRIBES)
            (model,) = scribes.own_models
            assert model.model_profile_id == "000001119:the-blue-scribes"
            assert tuple(st.unarrived_reserve_model_ids()) == (model.model_instance_id,)
            reserve = st.reserve_state_for_unit(SCRIBES)
            assert reserve
            assert reserve.status is ReserveStatus.IN_RESERVES
            assert reserve.source_rule_ids == ("deep_strike",)
            assert reserve.destruction_deadline_policy.battle_round == 3
            position = Pose.at(21 if rejected else 25, 2.4)
            placed = unit_placement_at(
                scribes, army_id=army.army_id, player_id=army.player_id, poses=(position,)
            )
            proposal = PlacementProposalPayload(
                req.request_id, context.proposal_kind, SCRIBES, arrival, attempted_placement=placed
            )
            before = st.battlefield_state
            status = s.submit_parameterized_payload(
                request_id=req.request_id,
                result_id=step,
                payload=validate_json_value(proposal.to_payload()),
            )
            field = st.battlefield_state
            assert field
            if not rejected:
                assert status.status_kind is LifecycleStatusKind.INVALID, status.message
                errors = payload_object(status.payload)["violations"]
                assert isinstance(errors, list)
                assert len(errors) == 2
                enemy = st.army_definition_for_player("player-b")
                assert enemy
                assert enemy.roster_legality_report.is_legal
                blockers = {
                    m.model_instance_id
                    for m in field.unit_placement_by_id(FLAMERS).model_placements
                    if m.pose.position.x < 35
                }
                assert {payload_text(payload_object(v)["blocker_id"]) for v in errors} == blockers
                for v in errors:
                    assert payload_object(v)["violation_code"] == "reserve_enemy_distance"
                    assert payload_object(v)["model_instance_id"] == model.model_instance_id
                assert st.reserve_state_for_unit(SCRIBES) == reserve
                assert field == before
                assert field.model_placement_or_none(model.model_instance_id) is None
                assert not events(s.lifecycle, "reinforcement_unit_arrived")
                assert begin(s).decision_type == "select_movement_unit"
                rejected = True
                continue
            assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.message
            arrived = st.reserve_state_for_unit(SCRIBES)
            assert arrived
            assert arrived.status is ReserveStatus.ARRIVED
            assert arrived.arrived_battle_round == 2
            assert arrived.arrived_phase == BattlePhase.MOVEMENT.value
            assert not st.unarrived_reserve_model_ids()
            assert field.unit_placement_by_id(SCRIBES) == placed
            (event,) = events(s.lifecycle, "reinforcement_unit_arrived")
            policy = payload_object(payload_object(event.payload)["ingress_placement_restrictions"])
            assert policy["enemy_distance_inches"] == 8
            assert policy["distance_grant_source_ids"] == []
            _ranges(s, near=False)
            assert st.phase_movement_history[-1].is_ingress
            assert SCRIBES not in {o.option_id for o in begin(s).options}
            continue
        elif kind == "submit_movement_proposal":
            from tests.factions.chaos_daemons.movement import move_formation

            assert st.battle_round == 3
            result = move_formation(s, req, 4)
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result
            assert begin(s).decision_type == "select_movement_unit"
            _ranges(s, near=True)
            moved_in_range = True
            assert not events(s.lifecycle, ROLLED)
            continue
        else:
            option = choices[kind]
        choose(s, option, result_id=step)
    pytest.fail("Missing Barrages allocation after ingress")
