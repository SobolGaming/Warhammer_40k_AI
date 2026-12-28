"""Desperate Escape across a Gnarlmaw and with a retained attached casualty."""

from dataclasses import replace
from typing import cast

import pytest

from tests.factions.chaos_daemons.december_formation import formation_scene
from tests.factions.chaos_daemons.slimux import slimux_config
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.support.section02_consumers import payload_object
from tests.support.section11_fixtures import begin, choose, events
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.desperate_escape_mortal_wounds import RESOLVED, STARTED
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.movement_proposals import MovementProposalPayload, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.phases.movement import DesperateEscapeRoll, DesperateEscapeRollPayload
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose

START = Pose.at(29, 55)
CLEAR = Pose.at(25, 55)
THROUGH = Pose.at(41, 55)
ESCAPE = "desperate_escape_roll_resolved"


def _config(mixed: bool) -> GameConfig:
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.player_army_list import player_army_list_from_json_bytes
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

    c = replace(
        slimux_config(attached=False, gnarlmaw=True, opposed_casters=True),
        private_rng_seed=("05" if mixed else "03") * 32,
    )
    a, b = c.army_muster_requests
    [bt] = [
        u.selection
        for u in player_army_list_from_json_bytes(
            prices.roster_bytes("cavalcade-shadow-bloodthirster")
        ).units
        if u.selection.unit_selection_id == "bloodthirster"
    ]
    req = replace(
        b,
        unit_selections=tuple(
            replace(bt, unit_selection_id="enemy") if u.unit_selection_id == "enemy" else u
            for u in b.unit_selections
        ),
        points_source_package_id=None,
        unit_points=(),
    )
    points = calculate_mfm_army_points(catalog=c.army_catalog, request=req)
    return replace(
        c,
        army_muster_requests=(
            a,
            replace(
                req,
                points_source_package_id=b.points_source_package_id,
                unit_points=points.roster_unit_point_values(),
            ),
        ),
    )


def _fallback(mixed: bool) -> tuple[LocalGameSession, str, str, str]:
    from warhammer40k_core.engine.damage_allocation import (
        MortalWoundApplicationProgress,
        continue_mortal_wound_application,
    )
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.stratagems import (
        DECLINE_STRATAGEM_WINDOW_OPTION_ID,
        stratagem_decline_payload,
    )

    life, units = formation_scene(
        config=_config(mixed),
        origins={
            "horticulous-slimux": Pose.at(5, 55),
            "beasts-of-nurgle": Pose.at(29, 51) if mixed else Pose.at(9, 55),
            "feculent-gnarlmaw": Pose.at(34, 55),
            "changecaster": Pose.at(18, 55),
            "enemy": START,
            "belakor": Pose.at(25, 49),
        },
        battle_phase=BattlePhase.COMMAND,
        turn_player_id="player-b",
    )
    state = life.state
    assert state is not None
    assert state.current_battle_phase is BattlePhase.COMMAND
    target = units["enemy"]
    uid = target.unit_instance_id
    (mid,) = target.own_model_ids()
    fort = units["feculent-gnarlmaw"]
    (fid,) = fort.own_model_ids()
    assert any(
        a.source_id == "40k-app:v1008:chaos-daemons:feculent-gnarlmaw:000001470:fortification"
        for a in fort.datasheet_abilities
    )
    assert "FLY" in target.keywords
    assert "MONSTER" in target.own_models[0].keywords
    engaged = {fort.unit_instance_id}
    if mixed:
        engaged.add(units["beasts-of-nurgle"].unit_instance_id)
    assert (
        set(current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=uid))
        == engaged
    )
    # Anchor prior damage only. The Command test and movement are real decisions.
    damage = target.own_models[0].current_wounds - 6
    result = continue_mortal_wound_application(
        state=state,
        decisions=life.decision_controller,
        request_id="fixture:wounds",
        progress=MortalWoundApplicationProgress.start(
            application_id="fixture:previous",
            source_rule_id="fixture:prior",
            source_context={"source_kind": "fixture_preexisting_casualties"},
            destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
                state=state,
                destroying_player_id="player-a",
                source_rules_unit_instance_id=None,
                source_model_instance_id=None,
                destruction_source_kind=DestructionSourceKind.ABILITY,
                action_phase=state.current_battle_phase,
                source_step="fixture_preexisting_casualties",
            ),
            target_unit_instance_id=uid,
            defender_player_id="player-b",
            mortal_wounds=damage,
            spill_over=True,
        ),
    )
    assert result.request is None
    assert result.application is not None
    s = session_from_casualty_checkpoint(life)
    request = begin(s)
    assert request.decision_type == "submit_stratagem_target_proposal"
    decline = s.submit_parameterized_payload(
        request_id=request.request_id, result_id="command:0", payload=stratagem_decline_payload()
    )
    assert decline.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    for i in range(1, 4):
        assert begin(s).decision_type == "use_stratagem"
        choose(s, DECLINE_STRATAGEM_WINDOW_OPTION_ID, result_id=f"command:{i}")
    (event,) = events(s, "battle_shock_test_resolved")
    shock = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, event["battle_shock_result"])
    )
    assert shock.request.unit_instance_id == uid
    assert not shock.passed
    assert shock.roll_state.original_result.values == ((1, 1) if mixed else (2, 3))
    assert uid in state.battle_shocked_unit_ids
    assert begin(s).decision_type == "select_movement_unit"
    action = choose(s, uid, result_id="select")
    assert action.decision_type == "select_movement_action"
    assert "fall_back:ordered_retreat" not in {opt.option_id for opt in action.options}
    choose(s, "fall_back:desperate_escape", result_id="escape")
    return s, uid, mid, fid


def _submit(
    s: LocalGameSession, uid: str, path: PathWitness, result_id: str, *, actor: str = "player-b"
) -> LifecycleStatus:
    req = begin(s)
    assert req.decision_type == "submit_movement_proposal"
    assert req.actor_id == actor
    proposal = MovementProposalPayload(
        proposal_request_id=req.request_id,
        proposal_kind=ProposalKind.FALL_BACK,
        unit_instance_id=uid,
        movement_phase_action="fall_back",
        movement_mode="fall_back",
        fall_back_mode="desperate_escape",
        witness=path,
    )
    return s.submit_parameterized_payload(
        request_id=req.request_id,
        result_id=result_id,
        payload=cast(JsonValue, proposal.to_payload()),
    )


def _position(s: LocalGameSession, uid: str, mid: str) -> tuple[Pose, int]:
    state = s.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    model = rules_unit_view_by_id(state=state, unit_instance_id=uid).model_by_id(mid)
    return state.battlefield_state.model_placement_by_id(mid).pose, model.current_wounds


@pytest.mark.parametrize("mixed", [False, True], ids=["fortification-only", "with-beast"])
def test_gnarlmaw_escape_requires_the_actual_crossing(mixed: bool) -> None:
    s, uid, mid, fid = _fallback(mixed)
    (terror,) = events(s, "chaos_daemons_daemonic_terror_mortal_wounds_applied")
    assert terror["target_unit_instance_id"] == uid
    damage = payload_object(terror["d3_result"])["value"]
    assert isinstance(damage, int)
    assert damage == 2
    wounds = 6 - damage
    req = begin(s)
    assert _position(s, uid, mid) == (START, wounds)
    original = s.to_persistence_payload()
    # A straight crossing ending inside engagement is rejected before any hazard.
    before = events(s, "dice_rolled")
    bad = _submit(s, uid, PathWitness.for_paths(((mid, (START, Pose.at(40, 55))),)), "path")
    assert bad.status_kind is LifecycleStatusKind.INVALID
    failure = payload_object(bad.payload)
    assert failure["violation_code"] == "enemy_engagement_range_end_forbidden"
    retry = begin(s)
    assert failure["next_request_id"] == retry.request_id != req.request_id
    assert events(s, "dice_rolled") == before
    assert not events(s, "desperate_escape_roll_requested")
    assert not events(s, "movement_activation_completed")
    assert not events(s, STARTED)
    assert _position(s, uid, mid) == (START, wounds)
    rejected = s.to_persistence_payload()
    # Both paths to CLEAR have the same endpoints. Only the detour enters the hull.
    paths: tuple[tuple[tuple[Pose, ...], int | None, bool], ...] = (
        (((START, THROUGH), 6, True),)
        if mixed
        else (
            ((START, CLEAR), None, True),
            ((START, Pose.at(31, 55), CLEAR), 5, True),
            ((START, THROUGH), 4, True),
            # A legal first submission exercises failed escape without a prior rejection.
            ((START, THROUGH), 1, False),
        )
    )
    for poses, expected, after_rejection in paths:
        checkpoint = rejected if after_rejection else original
        request = retry if after_rejection else req
        live = LocalGameSession.from_persistence_payload(checkpoint)
        assert live.to_persistence_payload() == checkpoint
        assert begin(live).request_id == request.request_id
        path = PathWitness.for_paths(((mid, poses),))
        status = _submit(live, uid, path, "retry" if after_rejection else "path")
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status
        (completed,) = events(live, "movement_activation_completed")
        assert completed["unit_instance_id"] == uid
        assert completed["witness"] == path.to_payload()
        rolls = events(live, ESCAPE)
        exempt = expected is None
        assert completed.get("fortification_desperate_escape_exempt_model_ids", []) == (
            [mid] if exempt else []
        )
        assert len(events(live, "desperate_escape_roll_requested")) == len(rolls) == int(not exempt)
        failed = False
        if rolls:
            (row,) = rolls
            roll = DesperateEscapeRoll.from_payload(
                cast(DesperateEscapeRollPayload, row["desperate_escape_roll"])
            )
            assert roll.requirement.model_instance_id == mid
            # FLY normally ignores overflight. The Fortification-only exception
            # explicitly needs a clear path to waive the Battle-shock hazard.
            assert roll.requirement.enemy_model_ids == (() if mixed else (fid,))
            reasons = {"battle_shocked", "selected_mode"}
            if not mixed:
                reasons.add("enemy_model_overflight")
            assert set(roll.requirement.reasons) == reasons
            assert roll.value == expected
            assert roll.roll_state.original_result.values == (expected,)
            assert roll.requirement.unit_instance_id == uid
            assert roll.requirement.player_id == "player-b"
            assert completed["desperate_escape_rolls"] == [row["desperate_escape_roll"]]
            failed = roll.value <= 2
            if not after_rejection:
                assert roll.value == 1
                assert failed
        assert len(events(live, STARTED)) == len(events(live, RESOLVED)) == int(failed)
        if failed:
            (receipt,) = events(live, RESOLVED)
            assert receipt["movement_proposal_request_id"] == request.request_id
            assert receipt["application_id"] == completed["desperate_escape_mortal_application_id"]
            allocation = payload_object(receipt["mortal_application"])
            assert allocation["target_unit_instance_id"] == uid
            assert allocation["mortal_wounds"] == 3
        assert _position(live, uid, mid) == (poses[-1], wounds - (3 if failed else 0))
        saved = payload_object(live.to_persistence_payload())
        replay = ReplayRunner.from_payload(live.replay_artifact(artifact_id="fortification")).run()
        assert replay.reproduced_exactly, replay.diagnostics
        assert replay.final_event_log_hash == saved["event_log_hash"]


def test_desperate_escape_retains_destroyed_hellflayer_at_the_start_of_its_path() -> None:
    from copy import deepcopy

    from tests.factions.chaos_daemons.december_formation import formation_session
    from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
    from tests.factions.chaos_daemons.hellflayers import lash_config, leave_one_wound
    from tests.sequential_translation_helpers import leading_first_translation_paths
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.decision_request import DecisionError
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    origins = {
        "leader": Pose.at(15.5, 57.5),
        "guard": Pose.at(21, 57.5),
        "harp": Pose.at(25.1, 57.5),
    }
    life, units = formation_scene(
        config=lash_config(),
        origins=origins,
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    group = "attached-unit:" + units["guard"].unit_instance_id
    (guard,) = units["guard"].own_model_ids()
    (leader,) = units["leader"].own_model_ids()
    leave_one_wound(life, group, guard, initial=7, key="fixture:prior-damage")
    s = formation_session(life)
    assert begin(s).decision_type == "select_movement_unit"
    action = choose(s, group, result_id="activate")
    assert action.decision_type == "select_movement_action"
    assert "fall_back:desperate_escape" in {opt.option_id for opt in action.options}
    choose(s, "fall_back:desperate_escape", result_id="escape")
    paths = (
        (leader, (origins["leader"], Pose.at(12.5, 57.5))),
        (guard, (origins["guard"], Pose.at(18, 57.5))),
    )
    witness = PathWitness.for_paths(leading_first_translation_paths(paths, dx=-3.0))
    status = _submit(s, group, witness, "retreat", actor="player-a")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
    pending = begin(s)
    assert pending.decision_type == "select_destruction_reaction"
    assert pending.actor_id == "player-a"
    # The leader fails, but the unit must allocate to the already wounded bodyguard.
    assert [
        (row["model_instance_id"], payload_object(row["desperate_escape_roll"])["value"])
        for row in events(s, ESCAPE)
    ] == [(guard, 6), (leader, 2)]
    (started,) = events(s, STARTED)
    (allocation,) = [
        row
        for row in events(s, "mortal_wound_model_allocated")
        if row["application_id"] == started["application_id"]
    ]
    assert allocation["legal_model_ids"] == [guard]
    assert allocation["selected_model_id"] == guard
    (trigger,) = events(s, "fight_on_death_retention_trigger_resolved")
    source = payload_object(trigger["source"])
    assert trigger["model_instance_id"] == guard
    assert trigger["target_unit_instance_id"] == group
    assert payload_object(trigger["destruction_provenance"])["attack_kind"] == "none"
    assert source["source_rule_id"] == (
        "40k-app:v1008:chaos-daemons:tormentbringer:000004100:hysterical-frenzy"
    )
    assert payload_object(source["payload"])["bearer_model_instance_id"] == leader
    accept = source["source_id"]
    assert isinstance(accept, str)
    decline = DECLINE_DESTRUCTION_REACTION_OPTION_ID
    assert {o.option_id for o in pending.options} == {accept, decline}
    assert not events(s, "fall_back_move_applied")
    saved = s.to_persistence_payload()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        s.submit_option(request_id=pending.request_id, result_id="wrong", option_id=leader)
    assert s.to_persistence_payload() == saved
    for choice in (accept, decline):
        branch = resume(s)
        choose(branch, choice, result_id="answer")
        (applied,) = events(branch, "fall_back_move_applied")
        assert payload_object(applied["fall_back_result"])["witness"] == witness.to_payload()
        (completed,) = events(branch, "movement_activation_completed")
        assert completed["destroyed_model_ids"] == [guard]
        assert completed["witness"] == PathWitness.for_paths((paths[0],)).to_payload()
        movements = completed["model_movements"]
        assert isinstance(movements, list)
        (mover,) = movements
        assert payload_object(mover)["model_instance_id"] == leader
        assert _position(branch, units["leader"].unit_instance_id, leader)[0] == paths[0][1][-1]
        (death,) = events(branch, "model_destroyed")
        assert death["model_instance_id"] == guard
        assert (
            payload_object(death["destroyed_model_placement"])["pose"]
            == origins["guard"].to_payload()
        )
        log = [event.event_type for event in branch.lifecycle.decision_controller.event_log.records]
        assert (log.index("model_destroyed") > log.index("movement_activation_completed")) == (
            choice == accept
        )
        final = events(branch, "fight_on_death_destruction_completed")
        if choice == accept:
            (closed,) = final
            assert closed["model_instance_id"] == guard
            assert closed["reason"] == "phase_end"
            changed = deepcopy(branch.lifecycle.to_payload())
            (record,) = [
                e
                for e in changed["decisions"]["event_log"]
                if e["event_type"] == "movement_activation_completed"
            ]
            payload_object(record["payload"])["witness"] = cast(JsonValue, witness.to_payload())
            with pytest.raises(GameLifecycleError, match="movement proposal semantics drifted"):
                GameLifecycle.from_payload(changed)
        else:
            assert not final
        assert_replay(branch)


def _forced_retreat_config(seed: str) -> GameConfig:
    from tests.factions.chaos_daemons.hellflayers import lash_config
    from warhammer40k_core.engine.army_points import calculate_mfm_army_points
    from warhammer40k_core.engine.player_army_list import player_army_list_from_json_bytes
    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

    base = replace(lash_config(guard_count=2), private_rng_seed=seed * 32)
    own, foe = base.army_muster_requests
    (letters,) = (
        unit.selection
        for unit in player_army_list_from_json_bytes(prices.roster_bytes("monster-mash")).units
        if unit.selection.datasheet_id == "000001114"
    )
    request = replace(
        foe,
        unit_selections=(*foe.unit_selections, letters),
        unit_points=(),
        points_source_package_id=None,
    )
    points = calculate_mfm_army_points(catalog=base.army_catalog, request=request)
    opponent = replace(
        request,
        unit_points=points.roster_unit_point_values(),
        points_source_package_id=foe.points_source_package_id,
    )
    return replace(base, army_muster_requests=(own, opponent))


def _check_forced_retry(session: LocalGameSession, result_id: str) -> None:
    from copy import deepcopy

    from warhammer40k_core.engine.desperate_escape_mortal_wounds import RETRY_PACKET_KEY
    from warhammer40k_core.engine.lifecycle import GameLifecycle
    from warhammer40k_core.engine.phase import GameLifecycleError

    for field in (
        "missing",
        "changed",
        "previous_proposal_request_id",
        "rejected_result_id",
        "source",
        "paired-result",
    ):
        changed = deepcopy(session.lifecycle.to_payload())
        (request,) = changed["decisions"]["queue"]["pending_requests"]
        (mirror,) = [
            payload_object(e["payload"])
            for e in changed["decisions"]["event_log"]
            if e["event_type"] == "decision_requested"
            and payload_object(e["payload"])["request_id"] == request["request_id"]
        ]
        (link,) = [
            payload_object(e["payload"])
            for e in changed["decisions"]["event_log"]
            if e["event_type"] == "movement_proposal_requested"
            and payload_object(e["payload"])["request_id"] == request["request_id"]
        ]
        for payload in (request["payload"], mirror["payload"]):
            proposal = payload_object(payload_object(payload)["proposal_request"])
            ctx = payload_object(proposal["context"])
            assert ctx[RETRY_PACKET_KEY] == result_id
            if field == "changed":
                ctx[RETRY_PACKET_KEY] = result_id + ":other"
            elif field == "missing":
                del ctx[RETRY_PACKET_KEY]
            elif field == "source":
                proposal["source_decision_request_id"] = next(
                    r.request.request_id
                    for r in session.lifecycle.decision_controller.records
                    if r.result.result_id == "activate"
                )
                proposal["source_decision_result_id"] = "activate"
                link["source_decision_request_id"] = proposal["source_decision_request_id"]
                link["source_decision_result_id"] = "activate"
            elif field == "paired-result":
                (rejected,) = [
                    payload_object(e["payload"])
                    for e in changed["decisions"]["event_log"]
                    if e["event_type"] == "movement_proposal_invalid"
                ]
                rejected["result_id"] = "other"
                link["rejected_result_id"] = "other"
            else:
                link[field] = "other"
        with pytest.raises(GameLifecycleError, match="Forced survivor retry"):
            GameLifecycle.from_payload(changed)


@pytest.mark.parametrize(
    ("seed", "cause", "rolls", "forced_total", "blocked"),
    [
        ("04", "pre-move", (5, 6, 2), 5, False),
        ("03", "hazard", (2, 2, 1), 11, False),
        ("02", "post-move", (3, 4, 3), 8, False),
        ("04", "pre-move", (6, 5, 5), 5, True),
    ],
    ids=("forced-shock", "hazard", "post-move-shock", "retry-forced"),
)
def test_forced_escape_only_moves_models_alive_at_displacement(
    seed: str, cause: str, rolls: tuple[int, ...], forced_total: int, blocked: bool
) -> None:
    from tests.factions.chaos_daemons.december_formation import (
        formation_model_scene,
        formation_session,
    )
    from tests.factions.chaos_daemons.enrapturess import assert_replay, resume
    from tests.factions.chaos_daemons.hellflayers import leave_one_wound
    from tests.sequential_translation_helpers import leading_first_translation_paths
    from warhammer40k_core.engine.damage_allocation import DECLINE_DESTRUCTION_REACTION_OPTION_ID
    from warhammer40k_core.engine.decision_request import DecisionError
    from warhammer40k_core.engine.movement_proposals import MovementProposalRequest

    leader_x, guard_x = (25, 20) if blocked else (20, 25)
    poses: dict[str, tuple[Pose, ...]] = {
        "leader": (Pose.at(leader_x, 5.25),),
        "guard": (Pose.at(guard_x, 5.25), Pose.at(22.5, 9.5)),
        "harp": (Pose.at(10, 55),),
        "bloodletters": tuple(Pose.at(28.4 + 1.5 * i, y) for y in (5.25, 6.75) for i in range(5)),
    }
    life, units = formation_model_scene(
        config=_forced_retreat_config(seed),
        poses=poses,
        battle_phase=BattlePhase.MOVEMENT,
        turn_player_id="player-a",
    )
    group = "attached-unit:" + units["guard"].unit_instance_id
    guard, spare = units["guard"].own_model_ids()
    (leader,) = units["leader"].own_model_ids()
    leave_one_wound(life, group, guard, initial=7, key="fixture:prior-damage")
    s = formation_session(life)
    assert begin(s).decision_type == "select_movement_unit"
    action = choose(s, group, result_id="activate")
    assert "fall_back:ordered_retreat" in {o.option_id for o in action.options}
    proposal = choose(s, "fall_back:ordered_retreat", result_id="retreat")
    context = MovementProposalRequest.from_decision_request_payload(proposal.payload).context
    assert context is not None
    assert context["declared_fall_back_mode"] == "ordered_retreat"
    assert context["fall_back_mode"] == "desperate_escape"
    (source,) = cast(list[dict[str, JsonValue]], context["forced_desperate_escape_sources"])
    assert source["ability_id"] == "000001114:bane-of-cowards"
    assert source["forcing_unit_instance_id"] == units["bloodletters"].unit_instance_id
    assert source["fall_back_unit_instance_id"] == group
    paths = (
        (leader, (poses["leader"][0], Pose.at(leader_x - 3, 5.25))),
        (guard, (poses["guard"][0], Pose.at(guard_x - 3, 5.25))),
        (spare, (poses["guard"][1], Pose.at(19.5, 9.5))),
    )
    witness = PathWitness.for_paths(leading_first_translation_paths(paths, dx=-3.0))
    status = _submit(s, group, witness, "retreat-witness", actor="player-a")
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, status.payload
    pending = begin(s)
    assert (pending.decision_type, pending.actor_id) == ("select_destruction_reaction", "player-a")
    (forced,) = events(s, "forced_desperate_escape_battle_shock_resolved")
    shock = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, forced["battle_shock_result"])
    )
    assert shock.request.unit_instance_id == group
    assert shock.roll_state.current_total == forced_total
    assert shock.passed is (cause != "pre-move")
    assert (
        tuple(payload_object(r["desperate_escape_roll"])["value"] for r in events(s, ESCAPE))
        == rolls
    )
    post = cause == "post-move"
    assert bool(events(s, "fall_back_move_applied")) is post
    assert not events(s, "movement_activation_completed")
    (trigger,) = events(s, "fight_on_death_retention_trigger_resolved")
    assert trigger["target_unit_instance_id"] == group
    assert trigger["model_instance_id"] == guard
    reaction = payload_object(trigger["source"])
    assert payload_object(reaction["payload"])["bearer_model_instance_id"] == leader
    accept = reaction["source_id"]
    assert isinstance(accept, str)
    decline = DECLINE_DESTRUCTION_REACTION_OPTION_ID
    assert {o.option_id for o in pending.options} == {accept, decline}
    saved = s.to_persistence_payload()
    with pytest.raises(DecisionError, match="not in the finite action space"):
        s.submit_option(request_id=pending.request_id, result_id="wrong", option_id=spare)
    assert s.to_persistence_payload() == saved
    for choice in (accept, decline):
        branch = resume(s)
        expected = tuple(path for path in witness.model_paths if post or path[0] != guard)
        retry = blocked and choice == accept
        if retry:
            result = branch.submit_option(
                request_id=pending.request_id, result_id="answer", option_id=choice
            )
            assert result.status_kind is LifecycleStatusKind.INVALID
            assert payload_object(result.payload)["violation_code"] == "retained_model_blocks_path"
            assert not events(branch, "fall_back_move_applied")
            assert begin(branch).decision_type == "submit_movement_proposal"
            state = branch.lifecycle.state
            assert state is not None
            assert state.battlefield_state is not None
            for mid, original_path in paths:
                assert state.battlefield_state.model_placement_by_id(mid).pose == original_path[0]
            _check_forced_retry(branch, shock.result_id)
            branch = resume(branch)
            expected = (
                (spare, (poses["guard"][1], Pose.at(18.5, 9.5))),
                (leader, (poses["leader"][0], Pose.at(23.5, 9.5))),
            )
            result = _submit(
                branch, group, PathWitness.for_paths(expected), "survivor-path", actor="player-a"
            )
            assert result.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, result.payload
        else:
            choose(branch, choice, result_id="answer")
        assert events(branch, ESCAPE) == events(s, ESCAPE)
        assert events(branch, "forced_desperate_escape_battle_shock_resolved") == [forced]
        assert events(branch, "fight_on_death_retention_trigger_resolved") == [trigger]
        if cause == "pre-move":
            assert len(events(branch, "chaos_daemons_daemonic_terror_mortal_wounds_applied")) == 1

        (completed,) = events(branch, "movement_activation_completed")
        assert completed["unit_instance_id"] == group
        assert completed.get("prior_battle_shock_casualty_ids", []) == (
            [guard] if cause == "pre-move" and not retry else []
        )
        assert completed["destroyed_model_ids"] == ([guard] if cause == "hazard" else [])
        assert completed["witness"] == PathWitness.for_paths(expected).to_payload()
        moves = cast(list[dict[str, JsonValue]], completed["model_movements"])
        assert sorted(str(m["model_instance_id"]) for m in moves) == sorted(
            mid for mid, _ in expected
        )
        for mid, path in expected:
            if mid != guard:
                assert _position(branch, group, mid)[0] == path[-1]
        (death,) = events(branch, "model_destroyed")
        assert death["model_instance_id"] == guard
        assert (
            payload_object(death["destroyed_model_placement"])["pose"]
            == paths[1][1][int(post)].to_payload()
        )
        assert len(events(branch, "desperate_escape_battle_shock_resolved")) == int(
            cause != "pre-move"
        )
        assert len(events(branch, "fight_on_death_destruction_completed")) == int(choice == accept)
        assert_replay(branch)
