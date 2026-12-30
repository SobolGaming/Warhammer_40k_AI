"""Pre-cleanup movement history survives the pending scoring decision."""

from dataclasses import replace

from tests.factions.chaos_daemons.december_formation import formation_scene, formation_session
from tests.factions.chaos_daemons.enrapturess import resume
from tests.factions.chaos_daemons.hellflayers import assert_lash_turn_end, lash_config
from tests.factions.chaos_daemons.movement import move_formation
from tests.support.section02_consumers import payload_object
from tests.support.section04_fixtures import weapon_rows
from tests.support.section10_fixtures import accepted_pools, submit
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.pose import Pose


def _session(*, retreat: bool) -> tuple[LocalGameSession, dict[str, UnitInstance]]:
    config = lash_config()
    a, b = config.army_muster_requests
    (leader,) = tuple(u for u in a.unit_selections if u.unit_selection_id == "leader")
    (price,) = tuple(t for t in a.unit_points if t.unit_selection_id == "leader")
    assert price.points == 135
    a = replace(a, unit_selections=(leader,), unit_points=(price,), attachment_declarations=())
    foe = "harp"
    poses = {"leader": Pose.at(25, 55), foe: Pose.at(35, 55)}
    if retreat:
        a = replace(
            a,
            unit_selections=(leader, replace(leader, unit_selection_id="second")),
            unit_points=(price, replace(price, unit_selection_id="second")),
        )
        poses["second"] = Pose.at(38.75, 55)
    config = replace(config, army_muster_requests=(a, b))
    assert all(r.roster_legality_required for r in config.army_muster_requests)
    life, units = formation_scene(
        config=config,
        origins=poses,
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    s = formation_session(life)
    return s, units


def test_advance_cleanup_restore() -> None:
    s, units = _session(retreat=False)
    foe = "harp"
    uid = units["leader"].unit_instance_id
    tid = units[foe].unit_instance_id
    (bearer,) = units["leader"].own_model_ids()
    assert begin(s).decision_type == "select_movement_unit"
    choose(s, uid, result_id="move")
    advance = choose(s, "advance", result_id="advance")
    moved = move_formation(s, advance, 1)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    assert len(events(s, "advance_roll_resolved")) == 1
    assert begin(s).decision_type == "select_shooting_unit"
    mode = choose(s, uid, result_id="shoot")
    assert [o.option_id for o in mode.options] == ["assault"]
    req = choose(s, "assault", result_id="mode")
    (weapon,) = weapon_rows(req)
    assert weapon["model_instance_id"] == bearer
    assert weapon["weapon_profile_id"] == "000004100:lashes-of-torment:1"
    s = resume(s)
    before = s.to_persistence_payload()
    invalid = submit(s, [weapon], [tid], "normal", result_id="wrong-mode")
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert s.to_persistence_payload() == before
    fired = submit(s, [weapon], [tid], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    (pool,) = accepted_pools(s)
    assert pool["shooting_type"] == "assault"
    assert pool["attacker_model_instance_id"] == bearer
    steps = events(s, "attack_sequence_step")
    wounds = [payload_object(t["payload"]) for t in steps if t["step"] == "wound"]
    assert wounds
    for w in wounds:
        assert w["weapon_profile_id"] == weapon["weapon_profile_id"]
        assert w["critical_threshold"] == 3
        assert w["critical_is_threshold"] is True

    _history_rejections(s)
    assert_lash_turn_end(s, uid)
    restored = resume(s)
    (primary,) = (
        o.option_id
        for o in begin(restored).options
        if o.option_id.startswith("next:primary-scoring:")
    )
    choose(restored, primary, result_id="next-turn")
    restored = resume(restored)
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="cleanup")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 9


def test_fall_back_cleanup_restore() -> None:
    from copy import deepcopy
    from typing import cast

    import pytest

    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.movement_proposals import MovementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.geometry.pathing import PathWitness

    s, units = _session(retreat=True)
    uid = units["second"].unit_instance_id

    (bearer,) = units["second"].own_model_ids()
    assert begin(s).decision_type == "select_movement_unit"
    action = choose(s, uid, result_id="activate")
    assert "fall_back:ordered_retreat" in [o.option_id for o in action.options]
    req = choose(s, "fall_back:ordered_retreat", result_id="away")
    path = PathWitness.for_paths(((bearer, (Pose.at(38.75, 55), Pose.at(40.75, 55))),))
    proposal = MovementProposalPayload(
        proposal_request_id=req.request_id,
        proposal_kind=ProposalKind.FALL_BACK,
        unit_instance_id=uid,
        movement_phase_action="fall_back",
        movement_mode="fall_back",
        fall_back_mode="ordered_retreat",
        witness=path,
    )
    result = s.submit_parameterized_payload(
        request_id=req.request_id,
        result_id="retreat",
        payload=cast(JsonValue, proposal.to_payload()),
    )
    assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.message
    s = resume(s)
    leader = units["leader"].unit_instance_id
    assert begin(s).decision_type == "select_movement_unit"
    choose(s, leader, result_id="move")
    advance = choose(s, "advance", result_id="advance")
    moved = move_formation(s, advance, 1)
    assert moved.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, moved.message
    shooters = begin(s)
    assert shooters.decision_type == "select_shooting_unit"
    assert uid not in {o.option_id for o in shooters.options}
    choose(s, leader, result_id="shoot")
    req = choose(s, "assault", result_id="mode")
    (weapon,) = weapon_rows(req)
    fired = submit(s, [weapon], [units["harp"].unit_instance_id], "assault")
    assert fired.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, fired.message
    assert begin(s).decision_type == "resolve_sequencing_order", begin(s).decision_type
    s = resume(s)
    state = s.lifecycle.state
    assert state is not None
    assert not state.fell_back_unit_states
    assert any(
        row.boundary_checkpoint.fell_back_unit_state_jsons
        for row in state.objective_control_record_authorities
    )
    changed = deepcopy(s.lifecycle.to_payload())
    original = s.to_persistence_payload()
    (activation,) = (
        payload_object(e["payload"])
        for e in changed["decisions"]["event_log"]
        if e["event_type"] == "movement_activation_completed"
        and payload_object(e["payload"])["movement_phase_action"] == "fall_back"
    )
    assert activation["desperate_escape_rolls"] == []
    activation["desperate_escape_rolls"] = [False]
    with pytest.raises(GameLifecycleError):
        GameLifecycle.from_payload(changed)
    assert s.to_persistence_payload() == original
    replay = ReplayRunner.from_payload(s.replay_artifact(artifact_id="retreat")).run()
    assert replay.reproduced_exactly
    assert replay.reproduced_decision_count == 11


def _history_rejections(s: LocalGameSession) -> None:
    from copy import copy, deepcopy

    import pytest

    from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.objective_control_record_authority import (
        validate_objective_control_record_authority_lifecycle_integrity,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError

    state = s.lifecycle.state
    assert state is not None
    sample = copy(state)
    first = sample.objective_control_record_authorities[0]
    assert first.boundary_checkpoint.advanced_unit_state_jsons
    sample.objective_control_record_authorities = [first]
    sample.objective_control_records = [
        r
        for r in state.objective_control_records
        if r.record_id == first.objective_control_record_id
    ]
    with pytest.raises(GameLifecycleError, match="boundary event"):
        validate_objective_control_record_authority_lifecycle_integrity(
            state=sample,
            event_records=(),
            decision_records=(),
            runtime_modifier_registry=runtime_content_bundle(s.lifecycle).runtime_modifier_registry,
        )

    for kind in ("advance_roll_resolved", "movement_activation_completed"):
        saved = deepcopy(s.lifecycle.to_payload())
        (event,) = (e for e in saved["decisions"]["event_log"] if e["event_type"] == kind)
        roll = payload_object(payload_object(event["payload"])["advance_roll"])
        payload_object(roll["modified_roll"])["final_value"] = -1
        with pytest.raises(GameLifecycleError, match="Advance roll drifted"):
            GameLifecycle.from_payload(saved)


def test_pending_coherency_after_movement() -> None:
    from copy import deepcopy
    from typing import cast

    import pytest

    from tests.factions.chaos_daemons.december_formation import formation_model_scene
    from tests.factions.chaos_daemons.enrapturess import enrapturess_config
    from tests.order130_helpers import session_from_casualty_checkpoint
    from tests.phase11c_command_phase_helpers import destroy_models_with_recorded_mortal_wounds
    from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.event_log import JsonValue
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.movement_proposals import MovementProposalPayload, ProposalKind
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.geometry.pathing import PathWitness

    config = lash_config()
    a, b = config.army_muster_requests
    other = enrapturess_config(attached=False, seed="01").army_muster_requests[0]
    (guard,) = (u for u in other.unit_selections if u.unit_selection_id == "claws")
    (leader,) = (u for u in a.unit_selections if u.unit_selection_id == "leader")
    paid: list[ArmyMusterRequest] = []
    for army, selections in (
        (a, (leader, replace(leader, unit_selection_id="second"))),
        (b, (*b.unit_selections, guard)),
    ):
        draft = replace(
            army,
            unit_selections=selections,
            attachment_declarations=(),
            unit_points=(),
            points_source_package_id=None,
        )
        points = calculate_mfm_army_points(catalog=config.army_catalog, request=draft)
        paid.append(
            replace(
                draft,
                unit_points=points.roster_unit_point_values(),
                points_source_package_id=army.points_source_package_id,
            )
        )
    config = replace(config, army_muster_requests=tuple(paid))
    life, units = formation_model_scene(
        config=config,
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
        poses={
            "leader": (Pose.at(25, 55),),
            "harp": (Pose.at(35, 55),),
            "second": (Pose.at(38.75, 55),),
            "claws": tuple(Pose.at(25 + i * 1.9, y) for y in (4, 5.4) for i in range(5)),
        },
    )
    ids = units["claws"].own_model_ids()
    assert life.state is not None
    destroy_models_with_recorded_mortal_wounds(
        state=life.state,
        decisions=life.decision_controller,
        unit_instance_id=units["claws"].unit_instance_id,
        model_instance_ids=(ids[2], ids[7]),
        application_id="coherency-probe",
        destroying_player_id="player-a",
    )
    s = session_from_casualty_checkpoint(GameLifecycle.from_payload(life.to_payload()))
    assert begin(s).decision_type == "select_movement_unit"
    uid = units["second"].unit_instance_id
    choose(s, uid, result_id="retreat-move")
    req = choose(s, "fall_back:ordered_retreat", result_id="away")
    path = PathWitness.for_paths(
        ((units["second"].own_model_ids()[0], (Pose.at(38.75, 55), Pose.at(40.75, 55))),)
    )
    proposal = MovementProposalPayload(
        proposal_request_id=req.request_id,
        proposal_kind=ProposalKind.FALL_BACK,
        unit_instance_id=uid,
        movement_phase_action="fall_back",
        movement_mode="fall_back",
        fall_back_mode="ordered_retreat",
        witness=path,
    )
    assert (
        s.submit_parameterized_payload(
            request_id=req.request_id,
            result_id="retreat",
            payload=cast(JsonValue, proposal.to_payload()),
        ).status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    uid = units["leader"].unit_instance_id
    choose(s, uid, result_id="move")
    assert (
        move_formation(s, choose(s, "advance", result_id="advance"), 1).status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    choose(s, uid, result_id="shoot")
    (weapon,) = weapon_rows(choose(s, "assault", result_id="mode"))
    s = resume(s)
    assert (
        submit(s, [weapon], [units["harp"].unit_instance_id], "assault").status_kind
        is LifecycleStatusKind.WAITING_FOR_DECISION
    )
    for index in range(2):
        wait = s.lifecycle.pending_decision_request()
        assert wait is not None
        assert wait.decision_type == "select_coherency_casualty"
        assert wait.actor_id == "player-b"
        state = s.lifecycle.state
        assert state is not None
        assert len(state.end_turn_cleanup_states) == index
        assert not state.advanced_unit_states
        assert not state.fell_back_unit_states
        saved = s.lifecycle.to_payload()
        assert GameLifecycle.from_payload(saved).to_payload() == saved
        altered = deepcopy(saved)
        issued = altered["decisions"]["event_log"][-1]
        assert issued["event_type"] == "decision_requested"
        payload_object(issued["payload"])["actor_id"] = "player-a"
        with pytest.raises(GameLifecycleError, match="Pending coherency cleanup issuance drifted"):
            GameLifecycle.from_payload(altered)
        broken = deepcopy(saved)
        (roll,) = (
            e
            for e in broken["decisions"]["event_log"]
            if e["event_type"] == "advance_roll_resolved"
        )
        payload_object(
            payload_object(payload_object(roll["payload"])["advance_roll"])["modified_roll"]
        )["final_value"] = -1
        with pytest.raises(GameLifecycleError, match="Advance roll drifted"):
            GameLifecycle.from_payload(broken)
        s = resume(s)
        if not index:
            choose(s, wait.options[0].option_id, result_id="cut")
    assert (
        ReplayRunner.from_payload(s.replay_artifact(artifact_id="casualties"))
        .run()
        .reproduced_exactly
    )
