"""December Secured cards through roster muster, phase boundaries and viewer decisions."""

from dataclasses import replace

import pytest

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.support.cavalcade_detachment_fixtures import grant_cp
from tests.support.faction_batch01 import Scene, casualty_checkpoint, translate
from tests.support.section04_fixtures import choose
from tests.support.section09_fixtures import events
from tests.support.section12_fixtures import begin, submit_move
from tests.support.selected_target_defence import A, B, Defence, defence_session
from tests.support.sticky_stock import config, poses, stock_control
from warhammer40k_core.adapters.access_control import ViewerContext
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.sticky_v1008 import (
    contributions_for_catalog,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems import stratagem_decline_payload
from warhammer40k_core.engine.stratagems_requests import stratagem_window_context_from_request
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_objective_control import latest_completed_objective_control
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.sticky_v1008 import (
    StickyProfile,
    profiles,
)

TARGET = "army-alpha:target"
DECLINE = "decline_stratagem_window"
REGISTER = "generic_stratagem_sticky_objective_control_registered"
CARDS = profiles()
(ORKS,) = (p for p in CARDS if p.start)
(TRANSPORT,) = (p for p in CARDS if p.cargo)


def test_routes() -> None:
    catalog, _, prices = stock_control()
    checked: set[tuple[str, str]] = set()
    for p in CARDS:
        det = next(d for d in catalog.detachments if d.detachment_id == p.detachment)
        owner = next(f for f in catalog.factions if f.faction_id == p.owner)
        price = next(
            d for d in prices.faction_by_id(p.owner).detachments if d.detachment_id == p.detachment
        )
        assert det.detachment_point_cost == price.detachment_point_cost
        for view in p.views:
            child = replace(det, faction_id=view, detachment_id=f"{view}:{p.detachment}")
            routed = replace(
                catalog,
                detachments=(child,),
                factions=(
                    replace(owner, faction_id=view),
                    *(o for o in catalog.factions if o.faction_id != view),
                ),
            )
            assert not contributions_for_catalog(routed, ())
            (binding,) = contributions_for_catalog(routed, (child.detachment_id,))
            records = binding.stratagem_records
            assert {r.definition.timing.trigger_kind for r in records} == (
                {TimingTriggerKind.START_PHASE, TimingTriggerKind.END_PHASE}
                if p.start
                else {TimingTriggerKind.END_PHASE}
            )
            for r in records:
                assert r.detachment_id == child.detachment_id
                assert r.definition.source_id == p.card.source_id
                assert r.definition.stratagem_id == p.card.stratagem_id
                assert r.definition.command_point_cost == 1
            checked.add((view, p.card.source_id))
        drift = replace(det, source_ids=("unrelated",))
        with pytest.raises(GameLifecycleError, match="source binding drifted"):
            contributions_for_catalog(replace(catalog, detachments=(drift,)), (det.detachment_id,))
    assert len(checked) == 31


def game_for(
    p: StickyProfile,
    *,
    turn: str = A,
    extra_cp: int = 0,
    battleline: bool = True,
    target_poses: tuple[Pose, ...] | None = None,
) -> LocalGameSession:
    cfg = config(p.detachment, battleline=battleline)
    assert all(a.roster_legality_required for a in cfg.army_muster_requests)
    positions = poses(p.detachment, battleline=battleline)
    if target_poses is not None:
        positions["target"] = target_poses
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        config=cfg,
        alpha_unit_ids=tuple(k for k in positions if k != "enemy"),
        enemy_unit_ids=("enemy",),
        origins={k: v[0] for k, v in positions.items()},
        poses_by_unit_key=positions,
        battle_phase=BattlePhase.COMMAND,
        turn_player_id=turn,
        prepare_muster=True,
        record_deployment=True,
    )
    assert life.state is not None
    if extra_cp:
        grant_cp(life.state, player_id=A, amount=extra_cp)
    game = LocalGameSession(life)
    for _ in range(5):
        req = begin(game)
        if req.decision_type != "select_faction_rule_command_phase_start_option":
            break
        if turn == A and p.start:
            option = next(o for o in req.options if o.option_id.endswith(":decline"))
        else:
            option = req.options[0]
        choose(game, req, option.option_id)
    return game


def stationary(game: LocalGameSession) -> DecisionRequest:
    for _ in range(20):
        req = begin(game)
        if req.decision_type == "select_movement_unit":
            choose(game, req, req.options[0].option_id)
        elif req.decision_type == "select_movement_action":
            choose(game, req, "remain_stationary")
        elif req.decision_type == "submit_movement_proposal":
            assert submit_move(game).status_kind is not LifecycleStatusKind.INVALID
        else:
            return req
    raise AssertionError("Movement did not finish")


def restore(game: LocalGameSession) -> LocalGameSession:
    payload = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(payload)
    assert restored.to_persistence_payload() == payload
    return restored


def replay(game: LocalGameSession) -> None:
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id="secured"))
        .run()
        .reproduced_exactly
    )


def respond(
    game: LocalGameSession,
    p: StickyProfile,
    req: DecisionRequest,
    trigger: TimingTriggerKind,
    *,
    paid: bool,
) -> LocalGameSession:
    assert req.decision_type == "use_stratagem", req.decision_type
    context = stratagem_window_context_from_request(req)
    assert context.trigger_kind is trigger
    assert context.active_player_id == context.player_id == req.actor_id == A
    assert context.phase is BattlePhase.MOVEMENT
    game = restore(game)
    assert begin(game) == req
    (option,) = (o for o in req.options if o.option_id != DECLINE)
    assert f"use-stratagem:{p.card.stratagem_id}:target:{TARGET}" in option.option_id
    state = game.lifecycle.state
    assert state is not None
    before = state.command_point_total(A)
    viewer = ViewerContext.for_player(A)
    issued = game.view_for_context(viewer=viewer)["pending_decision"]
    assert issued is not None
    (choice,) = (o for o in issued["options"] if (o["option_id"] != DECLINE) == paid)
    result = game.submit_viewer_option(
        viewer=viewer,
        request_id=issued["request_id"],
        result_id=f"{req.request_id}:secured",
        option_id=choice["option_id"],
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    assert state.command_point_total(A) == before - int(paid)
    assert len(events(game, REGISTER)) == len(events(game, "command_points_spent")) == int(paid)
    if paid:
        (sticky,) = state.sticky_objective_control_states
        assert sticky.source_rule_id == p.card.source_id
        assert sticky.originating_unit_instance_id == TARGET
        assert sticky.player_id == A
        assert sticky.objective_id in option.option_id
        (use,) = state.stratagem_use_records
        assert use.stratagem_id == p.card.stratagem_id
        assert use.use_id == sticky.source_event_id
    else:
        assert not state.sticky_objective_control_states
    return restore(game)


@pytest.mark.parametrize("p", CARDS, ids=[p.detachment for p in CARDS])
@pytest.mark.parametrize("paid", [True, False])
def test_native(p: StickyProfile, paid: bool) -> None:
    game = game_for(p)
    req = begin(game)
    if p.start:
        game = respond(game, p, req, TimingTriggerKind.START_PHASE, paid=False)
    else:
        assert req.decision_type == "select_movement_unit", req.decision_type
    game = respond(game, p, stationary(game), TimingTriggerKind.END_PHASE, paid=paid)
    replay(game)


@pytest.mark.parametrize("p", CARDS, ids=[p.detachment for p in CARDS])
def test_opponent_movement(p: StickyProfile) -> None:
    game = game_for(p, turn=B)
    finish_without_offer(game)
    assert not events(game, REGISTER)


def test_start_spend_precludes_second_use_at_end() -> None:
    game = game_for(ORKS, extra_cp=1)
    game = respond(game, ORKS, begin(game), TimingTriggerKind.START_PHASE, paid=True)
    finish_without_offer(game)
    assert len(events(game, REGISTER)) == 1
    replay(restore(game))


def test_embarked_unit_must_be_battleline() -> None:
    game = game_for(TRANSPORT, battleline=False)
    finish_without_offer(game)
    assert not events(game, REGISTER)


def finish_without_offer(game: LocalGameSession) -> None:
    state = game.lifecycle.state
    assert state is not None
    req = stationary(game)
    for _ in range(4):
        if state.current_battle_phase is not BattlePhase.MOVEMENT:
            return
        assert req.decision_type == "submit_stratagem_target_proposal"
        decline_proposal(game, req)
        req = begin(game)
    raise AssertionError("Movement end did not finish")


def decline_proposal(game: LocalGameSession, req: DecisionRequest) -> None:
    result = game.submit_parameterized_payload(
        request_id=req.request_id,
        result_id=f"{req.request_id}:skip",
        payload=stratagem_decline_payload(),
    )
    assert result.status_kind is not LifecycleStatusKind.INVALID


def next_movement(game: LocalGameSession) -> DecisionRequest:
    skip = {
        "use_stratagem": DECLINE,
        "start_mission_action": "continue_to_shooting",
        "select_shooting_unit": "complete_shooting_phase",
        "select_charging_unit": "complete_charge_phase",
    }
    for _ in range(12):
        req = begin(game)
        if req.decision_type == "select_faction_rule_command_phase_start_option":
            option = "orks:waaagh:decline" if req.actor_id == A else req.options[0].option_id
            choose(game, req, option)
            return begin(game)
        if req.decision_type == "submit_stratagem_target_proposal":
            decline_proposal(game, req)
        else:
            choose(game, req, skip[req.decision_type])
    raise AssertionError("Next Movement phase did not open")


def test_secured_loss_tie_and_reacquisition_requires_new_payment() -> None:
    game = game_for(ORKS)
    game = respond(game, ORKS, begin(game), TimingTriggerKind.START_PHASE, paid=True)
    state = game.lifecycle.state
    assert state is not None
    (first,) = state.sticky_objective_control_states
    scene = Scene(
        game, state, {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    )
    # Leave the marker, lose it, return to a tie, then regain it after the enemy leaves.
    req = begin(game)
    for unit, dx, owner, retained in (
        (TARGET, -5, A, True),
        ("army-beta:enemy", -5, B, False),
        (TARGET, 5, None, False),
        ("army-beta:enemy", 5, A, False),
    ):
        assert req.decision_type == "select_movement_unit"
        assert translate(scene, unit, dx).status_kind is not LifecycleStatusKind.INVALID
        assert stationary(game).decision_type == "submit_stratagem_target_proposal"
        record = latest_completed_objective_control(state)
        assert record is not None
        assert record.phase == BattlePhase.MOVEMENT.value
        result = next(o for o in record.results if o.objective_id == first.objective_id)
        assert result.controlled_by_player_id == owner
        assert result.retained_control_source_id == (first.source_rule_id if retained else None)
        assert bool(state.sticky_objective_control_states) == retained
        req = next_movement(game)
    assert state.battle_round == 3
    assert req.decision_type == "use_stratagem"
    assert stratagem_window_context_from_request(req).trigger_kind is TimingTriggerKind.START_PHASE
    (offer,) = (o for o in req.options if ORKS.card.stratagem_id in o.option_id)
    before = state.command_point_total(A)
    choose(game, req, offer.option_id)
    assert state.command_point_total(A) == before - 1
    (second,) = state.sticky_objective_control_states
    assert second.objective_id == first.objective_id
    assert second.source_event_id != first.source_event_id
    assert len(events(game, REGISTER)) == 2
    replay(restore(game))


def component(
    p: StickyProfile, keyword: str, *, cp: int = 1, beside_ally: bool = False
) -> LocalGameSession:
    spec = Defence(
        "secured",
        p.owner,
        p.faction[0] if p.faction else "TEST",
        p.parent,
        p.detachment,
        p.card.stratagem_id,
        keyword,
        p.faction,
        p.rule().ir_hash(),
    )
    return defence_session(
        spec,
        BattlePhase.MOVEMENT,
        active=A,
        profile=p,
        initial_cp=cp,
        movement_origins={
            "enemy": Pose.at(10, 10),
            "target": Pose.at(93, 95),
            "idle": Pose.at(97, 95) if beside_ally else Pose.at(19, 21),
        },
    )


@pytest.mark.parametrize("p", CARDS, ids=[p.detachment for p in CARDS])
def test_ineligible_unit_controlling_marker(p: StickyProfile) -> None:
    game = component(p, "MONSTER" if p.excluded else "INFANTRY")
    finish_without_offer(game)
    state = game.lifecycle.state
    assert state is not None
    assert state.command_point_total(A) == 1
    record = latest_completed_objective_control(state)
    assert record is not None
    assert record.results[0].controlled_by_player_id == A


@pytest.mark.parametrize(
    ("p", "keyword"),
    [(p, k) for p in CARDS for k in p.any_of],
    ids=lambda x: x.detachment if isinstance(x, StickyProfile) else x,
)
def test_alternative_keyword_in_range(p: StickyProfile, keyword: str) -> None:
    req = stationary(component(p, keyword))
    assert req.decision_type == "use_stratagem"
    (offer,) = (o for o in req.options if o.option_id != DECLINE)
    assert f"{p.card.stratagem_id}:target:{TARGET}" in offer.option_id


def test_no_cp_no_offer() -> None:
    game = component(ORKS, "BOYZ", cp=0)
    finish_without_offer(game)
    assert not events(game, REGISTER)


def test_stale_wrong_player_and_unissued_selections_preserve_pending_request() -> None:
    game = game_for(ORKS)
    req = begin(game)
    issued = game.view_for_context(viewer=ViewerContext.for_player(A))["pending_decision"]
    assert issued is not None
    before = game.to_persistence_payload()
    for player, request_id, option, exc in (
        (B, req.request_id, DECLINE, GameLifecycleError),
        (A, "stale", DECLINE, GameLifecycleError),
        (A, issued["request_id"], "unissued", DecisionError),
    ):
        with pytest.raises(exc):
            game.submit_viewer_option(
                viewer=ViewerContext.for_player(player),
                request_id=request_id,
                option_id=option,
                result_id="invalid",
            )
        assert begin(game) == req
        assert game.to_persistence_payload() == before


def prepare_control(game: LocalGameSession, *, sole_positive_model: str | None) -> None:
    from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
    from warhammer40k_core.engine.boundary_rule_flow import prepare_phase_end_boundary
    from warhammer40k_core.engine.runtime_modifiers import (
        ObjectiveControlModifierBinding,
        ObjectiveControlModifierContext,
        RuntimeModifierRegistry,
    )

    def suppress_target(context: ObjectiveControlModifierContext) -> tuple[ModifierTerm, ...]:
        if context.unit_instance_id != TARGET or context.model_instance_id == sole_positive_model:
            return ()
        return (ModifierTerm(ModifierOperation.SET, 0),)

    life = game.lifecycle
    state = life.state
    assert state is not None
    registry = RuntimeModifierRegistry.from_bindings(
        objective_control_modifier_bindings=(
            ObjectiveControlModifierBinding("zero", "fixture:zero", suppress_target),
        )
    )
    assert (
        prepare_phase_end_boundary(
            state=state, decisions=life.decision_controller, runtime_modifier_registry=registry
        )
        is None
    )


def test_marker_control_by_ally_does_not_override_resolved_zero_oc() -> None:
    from warhammer40k_core.engine.stratagems_generic_metadata import (
        controlled_objective_effect_selection_ids_for_binding,
    )
    from warhammer40k_core.engine.stratagems_model import (
        StratagemEligibilityContext,
        StratagemTargetBinding,
        StratagemTargetKind,
    )

    game = component(ORKS, "BOYZ", beside_ally=True)
    prepare_control(game, sole_positive_model=None)
    state = game.lifecycle.state
    assert state is not None
    record = latest_completed_objective_control(state)
    assert record is not None
    (marker,) = record.results
    assert marker.controlled_by_player_id == A
    (contribution,) = contributions_for_catalog(stock_control()[0], (ORKS.detachment,))
    for row in contribution.stratagem_records:
        for unit, expected in ((TARGET, ()), ("army-alpha:idle", (marker.objective_id,))):
            assert (
                controlled_objective_effect_selection_ids_for_binding(
                    state=state,
                    definition=row.definition,
                    context=StratagemEligibilityContext.from_state(
                        state=state, player_id=A, trigger_kind=row.definition.timing.trigger_kind
                    ),
                    target_binding=StratagemTargetBinding(
                        StratagemTargetKind.FRIENDLY_UNIT,
                        target_player_id=A,
                        target_unit_instance_id=unit,
                    ),
                )
                == expected
            )


def test_casualty_after_control_determination_loses_unit_eligibility() -> None:
    from warhammer40k_core.engine.unit_objective_control import controlled_objective_ids_in_range

    game = game_for(
        ORKS,
        target_poses=(Pose.at(22.7, 38), Pose.at(21.35, 38), *poses(ORKS.detachment)["target"][2:]),
    )
    choose(game, begin(game), DECLINE)
    state = game.lifecycle.state
    assert state is not None
    scene = Scene(
        game, state, {u.unit_instance_id: u for a in state.army_definitions for u in a.units}
    )
    leader = scene.units[TARGET].own_models[0].model_instance_id
    prepare_control(game, sole_positive_model=leader)

    def markers(*, require_control: bool) -> tuple[str, ...]:
        return tuple(
            controlled_objective_ids_in_range(
                state=scene.state,
                unit_instance_id=TARGET,
                controlling_player_id=A,
                require_unit_control=require_control,
            )
        )

    (marker,) = markers(require_control=True)
    casualty_checkpoint(scene, (leader,))
    assert markers(require_control=False) == (marker,)
    assert not markers(require_control=True)
