"""An interrupted Daemonic Manifestation spends its D3 only once."""

from copy import deepcopy
from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december_formation import formation_model_scene, formation_session
from tests.factions.chaos_daemons.december_game import events
from tests.factions.chaos_daemons.enrapturess import enrapturess_config, resume
from tests.factions.chaos_daemons.hellflayers import attached_hellflayers_config, leave_one_wound
from tests.support.cavalcade_detachment_fixtures import runtime_content_bundle
from tests.support.section02_consumers import payload_object, payload_text
from tests.support.section11_fixtures import begin, choose
from tests.support.section12_fixtures import submit_move
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_shock_hooks import BattleShockCompletedOutcomeAuthorityContext
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.damage_allocation import model_by_id
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import army_rule
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.return_placement_legality import validate_model_placement_endpoints
from warhammer40k_core.engine.unit_coherency import assert_battlefield_rules_units_in_coherency
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("choice", [False, True], ids=["automatic", "choice"])
def test_manifestation_only_heals_one_attached_model_after_resuming(choice: bool) -> None:
    cfg = attached_hellflayers_config(1)
    assert cfg.army_catalog is not None
    ours, theirs = cfg.army_muster_requests
    dancers = enrapturess_config(attached=False, seed="01").army_muster_requests[0]
    (guard,) = (u for u in dancers.unit_selections if u.unit_selection_id == "claws")
    chosen = replace(
        theirs,
        unit_selections=(*theirs.unit_selections, guard),
        unit_points=(),
        points_source_package_id=None,
    )
    theirs = replace(
        chosen,
        unit_points=calculate_mfm_army_points(
            catalog=cfg.army_catalog, request=chosen
        ).roster_unit_point_values(),
        points_source_package_id=theirs.points_source_package_id,
    )
    cfg = replace(cfg, army_muster_requests=(ours, theirs))
    assert all(x.roster_legality_required for x in cfg.army_muster_requests)
    x, y = 3.4, 43
    poses = {
        "harp": (Pose.at(5, 55),),
        "other": (Pose.at(10, 55),),
        "belakor": (Pose.at(22, 5.25),),
        "guard": (Pose.at(x, y),),
        "leader": (Pose.at(x, y - 4.5),),
        "claws": tuple(
            Pose.at(x + i, y + (2.6 + 1.30 * j)) for i in (-0.65, 0.65) for j in range(5)
        ),
    }
    life, u = formation_model_scene(
        config=cfg, poses=poses, battle_phase=BattlePhase.FIGHT, turn_player_id="player-b"
    )
    state = life.state
    assert state is not None
    scenario = battlefield_scenario_for_state(state=state)
    board = scenario.battlefield_state
    desc = state.ruleset_descriptor_for_runtime_policy()
    validate_model_placement_endpoints(
        scenario=scenario,
        ruleset_descriptor=desc,
        placements=tuple(board.model_placement_by_id(mid) for mid in board.placed_model_ids()),
        placement_label="Shadow",
    )
    assert_battlefield_rules_units_in_coherency(scenario=scenario, ruleset_descriptor=desc)
    target = "attached-unit:" + u["guard"].unit_instance_id
    (bearer,) = u["leader"].own_model_ids()
    (victim,) = u["guard"].own_model_ids()
    if choice:
        leave_one_wound(life, target, victim, initial=7, key="fixture:prior:" + victim)
    leave_one_wound(life, target, bearer, initial=12, key="fixture:prior:" + bearer)
    for player in ("player-a", "player-b"):
        assert army_rule.unit_within_shadow_of_chaos(
            state=state, player_id=player, unit_instance_id=target
        ) == (player == "player-a")
    session = formation_session(life)
    req = begin(session)
    (shock,) = events(life, "battle_shock_test_resolved")
    result = payload_object(payload_object(shock.payload)["battle_shock_result"])
    assert result["passed"] is True
    marker = "chaos_daemons_daemonic_manifestation_healing_resolved"
    (event,) = events(life, marker)
    payload = payload_object(event.payload)
    assert payload["battle_shock_result_id"] == result["result_id"]
    assert payload_object(payload["d3_result"])["value"] == 1
    checkpoint = deepcopy(life.to_payload())
    (report,) = (e for e in checkpoint["decisions"]["event_log"] if e["event_type"] == marker)
    payload_object(report["payload"])["player_id"] = "player-b"
    with pytest.raises(GameLifecycleError, match="Daemonic Manifestation healing report"):
        GameLifecycle.from_payload(checkpoint)
    if not choice:
        restored = resume(session)
        state_after = restored.lifecycle.state
        assert state_after is not None
        assert model_by_id(state=state_after, model_instance_id=bearer).current_wounds == 2
        assert req.decision_type == "submit_movement_proposal"
        assert submit_move(restored).status_kind is not LifecycleStatusKind.INVALID
        replay = ReplayRunner.from_payload(
            resume(restored).replay_artifact(artifact_id="auto")
        ).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == 1
        return
    assert req.decision_type == "select_healing_model"
    assert req.actor_id == "player-a"
    assert len(req.options) == 2
    candidates = {
        payload_text(payload_object(o.payload)["model_instance_id"]): o.option_id
        for o in req.options
    }
    assert set(candidates) == {victim, bearer}
    for selected in (victim, bearer):
        branch = resume(session)
        following = choose(branch, candidates[selected], result_id="select-recipient")
        assert events(branch.lifecycle, marker) == (event,)
        assert len(events(branch.lifecycle, "healing_resolved")) == 1
        assert following.decision_type == "submit_movement_proposal"
        checkpoint = deepcopy(branch.lifecycle.to_payload())
        history = checkpoint["decisions"]["event_log"]
        (completion,) = (e for e in history if e["event_type"] == "healing_resolved")
        effect = payload_object(payload_object(completion["payload"])["effect"])
        steps = effect["resolved_steps"]
        assert isinstance(steps, list)
        assert len(steps) == 1
        other = bearer if selected == victim else victim
        payload_object(steps[0])["model_instance_id"] = other
        with pytest.raises(GameLifecycleError, match="Daemonic Manifestation healing completion"):
            GameLifecycle.from_payload(checkpoint)
        # Even a mutually consistent step and completion cannot replace the player's choice.
        (step,) = (e for e in history if e["event_type"] == "healing_step_resolved")
        payload_object(payload_object(step["payload"])["step"])["model_instance_id"] = other
        with pytest.raises(GameLifecycleError, match="Primary mission physical history"):
            GameLifecycle.from_payload(checkpoint)
        # Physical history rejects this before the loaded faction validator runs.
        live_state = branch.lifecycle.state
        assert live_state is not None
        context = BattleShockCompletedOutcomeAuthorityContext(
            state=live_state, decisions=DecisionController.from_payload(checkpoint["decisions"])
        )
        hooks = runtime_content_bundle(branch.lifecycle).battle_shock_hook_registry
        with pytest.raises(GameLifecycleError, match="Daemonic Manifestation healing recipient"):
            hooks.validate_completed_outcome_authority(context)
        restored = resume(branch)
        after = restored.lifecycle.state
        assert after is not None
        for mid in (victim, bearer):
            model = model_by_id(state=after, model_instance_id=mid)
            assert model.current_wounds == (2 if mid == selected else 1)
        replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id=selected)).run()
        assert replay.reproduced_exactly
        assert replay.reproduced_decision_count == 1
