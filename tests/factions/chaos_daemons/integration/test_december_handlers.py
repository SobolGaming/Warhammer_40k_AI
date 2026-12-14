"""Runtime handlers for December cards with unsupported parser annotations."""

from dataclasses import replace

import pytest

from tests.factions.chaos_daemons.december import december_definitions
from tests.fight_completion_helpers import submit_completion_request
from tests.support.faction_batch01 import anchor, events, locate, scene, selection, translate
from tests.support.section11_fixtures import begin, choose
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.effects import EffectExpirationBoundary, EffectExpirationKind
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons import datasheets
from warhammer40k_core.engine.fight_unit_selected_hooks import FightUnitSelectedContext
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.runtime_modifiers import HitRollModifierContext
from warhammer40k_core.engine.sticky_objective_control import (
    sticky_objective_control_state_is_expired,
)
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.geometry.pose import Pose

DETACHMENT = {"chaos-daemons": "daemonic-incursion"}


@pytest.mark.parametrize("accept", [False, True])
def test_bloodthirster_carnage(accept: bool) -> None:
    d = december_definitions()
    s = scene(
        d,
        (selection(d, "000002582", "blood"),),
        (selection(d, "000001117", "target"), selection(d, "000001148", "distant")),
        phase=BattlePhase.FIGHT,
        active="opponent",
        seed="carnage",
        detachment_id_by_faction=DETACHMENT,
    )
    locate(s, "own:blood", (Pose.at(10, 10),))
    locate(s, "foe:target", (Pose.at(14.5, 10),))
    locate(s, "foe:distant", (Pose.at(40, 20),))
    anchor(s)
    session = s.session
    for _ in range(75):
        request = begin(session)
        if request.decision_type == "select_faction_rule_fight_phase_end_option":
            break
        assert s.state.current_battle_phase == BattlePhase.FIGHT, request.decision_type
        submit_completion_request(session)
    else:
        raise AssertionError("Missing end of Fight choice")
    assert request.actor_id == "owner"
    assert isinstance(request.payload, dict)
    assert request.payload["eligible_enemy_unit_instance_ids"] == ["foe:target"]
    assert len(request.options) == 2
    saved = session.to_persistence_payload()
    session = LocalGameSession.from_persistence_payload(saved)
    assert session.to_persistence_payload() == saved
    session.submit_option(
        request_id=request.request_id,
        result_id="carnage",
        option_id=request.options[int(accept)].option_id,
    )
    if accept:
        (row,) = events(session, datasheets.RELENTLESS_CARNAGE_RESOLVED_EVENT)
        dice = row["d6_result"]
        assert isinstance(dice, dict)
        rolls = dice["current_values"]
        assert isinstance(rolls, list)
        assert len(rolls) == 8
        assert row["mortal_wounds"] == sum(type(v) is int and v >= 4 for v in rolls)
    else:
        assert len(events(session, datasheets.RELENTLESS_CARNAGE_DECLINED_EVENT)) == 1
        assert not events(session, datasheets.RELENTLESS_CARNAGE_RESOLVED_EVENT)
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="carnage"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize(
    ("active", "contested"), [("owner", False), ("owner", True), ("opponent", False)]
)
def test_plaguebearer_control(active: str, contested: bool) -> None:
    """App v1008 checks strictly greater control at phase end, including Movement."""
    d = december_definitions()
    s = scene(
        d,
        (selection(d, "000001132", "pb"), selection(d, "000002582", "spare")),
        (selection(d, "000001117", "caster"),),
        phase=BattlePhase.COMMAND,
        active=active,
        seed="infected",
        detachment_id_by_faction=DETACHMENT,
    )
    assert s.state.mission_setup is not None
    marker = min(s.state.mission_setup.objective_markers, key=lambda m: m.x_inches)
    x, y = marker.x_inches, marker.y_inches
    locate(
        s, "own:pb", tuple(Pose.at(x - 2.5 + 1.4 * (i % 2), y + 1.4 * (i // 2)) for i in range(10))
    )
    locate(s, "foe:caster", (Pose.at(x + (4 if contested else 12), y),))
    locate(s, "own:spare", (Pose.at(45, 35),))
    anchor(s)
    session = s.session
    for i in range(10):
        request = begin(session)
        if request.decision_type == "select_movement_unit":
            break
        assert request.decision_type == "use_stratagem", request.decision_type
        choose(session, "decline_stratagem_window", result_id=f"decline:{i}")
    else:
        raise AssertionError("Command phase did not complete")
    sticky = s.state.sticky_objective_control_states
    if active == "owner":
        (control,) = sticky
        assert control.source_rule_id == "000001132:infected-outbreak"
        assert control.objective_id == marker.objective_marker_id
        # Leave the objective via a real move. Before Movement ends, neither
        # a tie nor greater physical control should remove Infected Outbreak.
        next_unit = translate(s, "own:pb", -4.0).decision_request
        assert next_unit is not None
        assert next_unit.decision_type == "select_movement_unit", next_unit.decision_type
        phase_before_last_move = s.state.current_battle_phase
        assert phase_before_last_move is BattlePhase.MOVEMENT
        assert s.state.sticky_objective_control_states == [control]
        choose(session, "own:spare", result_id="outbreak:spare")
        reaction = choose(session, "remain_stationary", result_id="outbreak:stationary")
        assert reaction.decision_type == "submit_stratagem_target_proposal", reaction.decision_type
        status = session.submit_parameterized_payload(
            request_id=reaction.request_id,
            payload=stratagem_decline_payload(),
            result_id="outbreak:decline",
        )
        assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
        assert s.state.current_battle_phase is BattlePhase.SHOOTING
        end = next(
            r
            for r in s.state.objective_control_records
            if r.phase == BattlePhase.MOVEMENT.value
            and r.timing is ObjectiveControlTiming.PHASE_END
        )
        objective = end.result_by_objective_id(control.objective_id)
        scores = {score.player_id: score.score for score in objective.scores}
        assert scores.get("owner", 0) == 0
        assert (scores.get("opponent", 0) > 0) is contested
        assert objective.controlled_by_player_id == ("opponent" if contested else "owner")
        assert s.state.sticky_objective_control_states == ([] if contested else [control])
        for timing in (
            ObjectiveControlTiming.PHASE_START,
            ObjectiveControlTiming.TURN_START,
            ObjectiveControlTiming.TURN_END,
        ):
            assert not sticky_objective_control_state_is_expired(
                state=control,
                record=replace(end, timing=timing),
                player_ids=tuple(s.state.player_ids),
            )
    else:
        assert not sticky
    saved = session.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(session.replay_artifact(artifact_id="outbreak"))
        .run()
        .reproduced_exactly
    )


@pytest.mark.parametrize("engaged", [False, True])
def test_nurglings_snapshot(engaged: bool) -> None:
    d = december_definitions()
    s = scene(
        d,
        (selection(d, "000001133", "swarm"),),
        (selection(d, "000001117", "caster"),),
        phase=BattlePhase.FIGHT,
        active="opponent",
        seed="mischief",
        detachment_id_by_faction=DETACHMENT,
    )

    def swarm(near: bool) -> None:
        locate(s, "own:swarm", tuple(Pose.at(10 if near else 30, 10 + 2 * i) for i in range(3)))

    swarm(engaged)
    locate(s, "foe:caster", (Pose.at(13.5, 10),))
    anchor(s)
    state = s.state
    bundle = s.session.lifecycle._require_runtime_content_bundle()  # pyright: ignore[reportPrivateUsage]
    profiles = {
        w.wargear_id: w.weapon_profiles[0]
        for w in d.package.army_catalog.wargear
        if w.weapon_profiles
    }
    hit = HitRollModifierContext(
        state,
        "foe:caster",
        s.units["foe:caster"].own_models[0].model_instance_id,
        "own:swarm",
        profiles["000001117:staff-of-tomorrow"],
        BattlePhase.FIGHT,
    )
    modifier = bundle.runtime_modifier_registry.hit_roll_modifier
    assert modifier(hit) == 0
    grants = bundle.fight_unit_selected_hook_registry.grants_for(
        FightUnitSelectedContext(
            state, "opponent", 1, "foe:caster", "ordinary", "remaining_combats", "select", "fight"
        )
    )
    assert len(grants) == int(engaged)
    for grant in grants:
        state.record_persisting_effect(grant.persisting_effect)
    swarm(not engaged)
    assert modifier(hit) == -int(engaged)
    assert modifier(replace(hit, weapon_profile=profiles["000001117:infernal-gateway"])) == 0
    assert modifier(replace(hit, state=GameState.from_payload(state.to_payload()))) == -int(engaged)
    state.expire_persisting_effects_at_boundary(
        EffectExpirationBoundary(EffectExpirationKind.END_PHASE, 1, BattlePhase.FIGHT, "opponent")
    )
    assert modifier(hit) == 0
