from __future__ import annotations

from dataclasses import replace

import pytest

from tests.factions.emperors_children.mercurial_coterie_v995 import (
    COTERIE,
    MERCURIAL,
    mercurial_coterie_config,
)
from tests.shared.category_migration.ws14_generic_ir_lifecycle_shared_lifecycle import (
    _grant_cp,
    _replace_unit_poses,
)
from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.advance_hooks import AdvanceMoveContext
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_round_flow import BattleRoundFlow
from warhammer40k_core.engine.battle_round_hooks import (
    SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE,
    BattleRoundStartRequestContext,
)
from warhammer40k_core.engine.battle_shock import BattleShockedUnitState
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import (
    PARAMETERIZED_DECISION_OPTION_ID,
    DecisionError,
)
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentBundle
from warhammer40k_core.engine.faction_content.events import (
    RuntimeContentEvent,
    RuntimeContentEventContext,
)
from warhammer40k_core.engine.faction_content.runtime import build_runtime_content_bundle_for_armies
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    mortal_pain,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.emperors_children.detachments.coterie_of_the_conceited import (  # noqa: E501
    rule as coterie_rule,
)
from warhammer40k_core.engine.game_state import GameConfig, GameState
from warhammer40k_core.engine.interaction_metadata import interaction_descriptor_for_request
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.phases.movement_state import MovementPhaseState
from warhammer40k_core.engine.phases.shooting_handler import ShootingPhaseHandler
from warhammer40k_core.engine.placement import create_deterministic_battlefield_scenario
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import UnitCharacteristicModifierContext
from warhammer40k_core.engine.shooting_phase_start_hooks import ShootingPhaseStartRequestContext
from warhammer40k_core.engine.stratagems import (
    StratagemEligibilityContext,
    apply_stratagem_decision,
    create_stratagem_use_decision_request,
    is_stratagem_window_decline_result,
    stratagem_decline_option,
    stratagem_use_options_from_index,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.mark.parametrize(
    ("index", "detachment", "disposition", "dp"),
    [(0, MERCURIAL, "reconnaissance", 2), (1, COTERIE, "priority-assets", 3)],
)
def test_strike_force_passes_october_mfm_muster(
    index: int, detachment: str, disposition: str, dp: int
) -> None:
    config = mercurial_coterie_config()
    catalog = config.army_catalog
    assert catalog is not None
    request = config.army_muster_requests[index]
    army = muster_army(catalog=catalog, request=request, model_geometries=config.model_geometries)
    assert army.detachment_selection.detachment_ids == (detachment,)
    assert army.force_disposition_id == disposition
    assert (
        next(
            row.detachment_point_cost
            for row in catalog.detachments
            if row.detachment_id == detachment
        )
        == dp
    )
    assert (
        calculate_mfm_army_points(
            catalog=catalog, request=request, source_package=mfm_2026_10.source_package()
        ).total_points
        == 2000
    )
    assert army.warlord_selection is not None
    assert army.warlord_selection.unit_selection_id == "fulgrim"
    assert sum(unit.datasheet_id == "000004088" for unit in army.units) == 2


@pytest.mark.parametrize(
    ("detachment", "stratagem", "phase", "window", "cost"),
    [
        (MERCURIAL, "000009999002", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999003",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            2,
        ),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.START_PHASE, 1),
        (MERCURIAL, "000009999004", BattlePhase.MOVEMENT, TimingTriggerKind.DURING_PHASE, 1),
        (
            MERCURIAL,
            "000009999006",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (COTERIE, "000010015005", BattlePhase.FIGHT, TimingTriggerKind.DURING_PHASE, 1),
        (
            COTERIE,
            "000010015007",
            BattlePhase.SHOOTING,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
        (
            COTERIE,
            "000010015007",
            BattlePhase.FIGHT,
            TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET,
            1,
        ),
    ],
)
def test_active_stratagem_variants_load_at_the_printed_timing(
    detachment: str,
    stratagem: str,
    phase: BattlePhase,
    window: TimingTriggerKind,
    cost: int,
    wave2_runtime: tuple[GameState, RuntimeContentBundle],
) -> None:
    state, runtime = wave2_runtime
    (army,) = (
        army
        for army in state.army_definitions
        if detachment in army.detachment_selection.detachment_ids
    )
    (record,) = (
        record
        for record in runtime.stratagem_indexes_by_player_id[army.player_id].records_for(window)
        if record.definition.stratagem_id == stratagem and record.definition.timing.phase is phase
    )
    assert record.definition.command_point_cost == cost
    assert record.definition.target_spec.required_faction_keywords == ("EMPEROR'S CHILDREN",)


@pytest.fixture(scope="module")
def wave2_runtime() -> tuple[GameState, RuntimeContentBundle]:
    config = mercurial_coterie_config()
    state = GameState.from_config(config)
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    for army in armies:
        state.record_army_definition(army)
    return state, build_runtime_content_bundle_for_armies(config=config, armies=armies)


@pytest.mark.parametrize(
    ("noise_unit", "operand"), [("noise-marines-1", -1), ("noise-marines-2", 0)]
)
def test_dark_glory_leadership_stays_with_the_assigned_leader(
    noise_unit: str, operand: int, wave2_runtime: tuple[GameState, RuntimeContentBundle]
) -> None:
    state, runtime = wave2_runtime
    army = state.army_definition_for_player("player-b")
    assert army is not None
    group = next(
        group
        for group in army.attached_units
        if group.bodyguard_unit_instance_id == f"{army.army_id}:{noise_unit}"
    )
    modifiers = runtime.runtime_modifier_registry.unit_characteristic_operations(
        UnitCharacteristicModifierContext(
            state=state,
            unit_instance_id=group.attached_unit_instance_id,
            characteristic=Characteristic.LEADERSHIP,
            base_value=6,
            current_value=6,
        )
    )
    assert sum(int(modifier.operand) for modifier in modifiers) == operand


@pytest.mark.parametrize("battle_shocked", [False, True])
def test_mortal_pain_uses_bearer_geometry_and_resumes_the_native_selection(
    battle_shocked: bool,
) -> None:
    config = mercurial_coterie_config(
        coterie_assignments=(("lord-kakophonist-1", "pledge-of-mortal-pain"),)
    )
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config,
        phase=BattlePhase.SHOOTING,
        player_id="player-b",
        private_rng_seed=("c7" if battle_shocked else "01") * 32,
    )
    target_id = "wave2-a:maulerfiend"
    _replace_unit_poses(
        state, unit_instance_id="wave2-b:lord-kakophonist-1", poses=(Pose.at(28, 21),)
    )
    _replace_unit_poses(state, unit_instance_id=target_id, poses=(Pose.at(21, 21),))
    _replace_unit_poses(state, unit_instance_id="wave2-a:fulgrim", poses=(Pose.at(45, 21),))
    (model_before,) = state.army_definitions[0].unit_by_id(target_id).own_models
    if battle_shocked:
        state.replace_battle_shock_state(
            (
                [target_id],
                [
                    BattleShockedUnitState(
                        player_id="player-a",
                        unit_instance_id=target_id,
                        model_instance_ids=(model_before.model_instance_id,),
                        source_result_id="mortal-pain-fixture-failed-shock",
                        battle_round_started=1,
                    )
                ],
            )
        )

    handler = ShootingPhaseHandler(
        ruleset_descriptor=descriptor,
        army_catalog=config.army_catalog,
        ability_indexes_by_player_id=runtime.ability_indexes_by_player_id,
        shooting_phase_start_hooks=runtime.shooting_phase_start_hook_registry,
        runtime_modifier_registry=runtime.runtime_modifier_registry,
    )
    decisions = DecisionController()
    status = handler.begin_phase(state=state, decisions=decisions)
    request = status.decision_request
    assert request is not None
    assert isinstance(request.payload, dict)
    assert request.payload["hook_id"] == mortal_pain.HOOK_ID
    valid = DecisionResult.for_request(
        result_id="mortal-pain-test-result",
        request=request,
        selected_option_id=f"target:{target_id}",
    )
    for invalid_option in ("target:wave2-a:fulgrim", "decline"):
        invalid = replace(valid, selected_option_id=invalid_option)
        assert (
            handler.invalid_shooting_phase_start_faction_rule_status(
                state=state, request=request, result=invalid, decisions=decisions
            )
            is not None
        )

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        assert (
            handler.invalid_shooting_phase_start_faction_rule_status(
                state=game, request=request, result=valid, decisions=controller
            )
            is None
        )
        controller.submit_result(valid)
        assert handler.apply_decision(state=game, result=valid, decisions=controller) is None
        assert (
            handler.shooting_phase_start_hooks.next_request_for(
                ShootingPhaseStartRequestContext(
                    state=game,
                    decisions=controller,
                    ruleset_descriptor=descriptor,
                    army_catalog=config.army_catalog,
                    shooting_target_restriction_hooks=handler.shooting_target_restriction_hooks,
                    runtime_modifier_registry=runtime.runtime_modifier_registry,
                )
            )
            is None
        )
        (event,) = (
            record
            for record in controller.event_log.records
            if record.event_type == mortal_pain.TEST_EVENT
        )
        assert isinstance(event.payload, dict)
        roll = event.payload["roll"]
        assert isinstance(roll, dict)
        unmodified = roll["unmodified"]
        assert isinstance(unmodified, dict)
        assert isinstance(unmodified["value"], int)
        assert roll["final_value"] == unmodified["value"] - (2 if battle_shocked else 0)
        (model_after,) = game.army_definitions[0].unit_by_id(target_id).own_models
        assert event.payload["passed"] is not battle_shocked, event.payload
        expected_damage = 3 if battle_shocked else 0
        assert model_after.current_wounds == model_before.current_wounds - expected_damage
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("accept", [False, True])
def test_honour_the_prince_sets_only_the_selected_units_advance(accept: bool) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.MOVEMENT, player_id="player-a"
    )
    state.movement_phase_state = MovementPhaseState(battle_round=1, active_player_id="player-a")
    _grant_cp(state, player_id="player-a", amount=1)
    decisions = DecisionController()
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id="player-a",
        trigger_kind=TimingTriggerKind.DURING_PHASE,
        timing_window_id="honour-the-prince-fixture",
    )
    options = stratagem_use_options_from_index(
        state=state,
        index=runtime.stratagem_indexes_by_player_id["player-a"],
        context=context,
        stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
    )
    target = "wave2-a:flawless-blades-2"
    (use,) = tuple(
        option
        for option in options
        if option.label.casefold().startswith("honour the prince") and target in option.option_id
    )
    decline = stratagem_decline_option()
    request = create_stratagem_use_decision_request(
        state=state, context=context, options=(*options, decline)
    )
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id="honour-the-prince-result",
        request=request,
        selected_option_id=use.option_id if accept else decline.option_id,
    )
    with pytest.raises(DecisionError):
        decisions.submit_result(replace(result, selected_option_id="invalid-enemy-target"))

    restored_state = GameState.from_payload(state.to_payload())
    restored_decisions = DecisionController.from_payload(decisions.to_payload())
    for game, controller in ((state, decisions), (restored_state, restored_decisions)):
        controller.submit_result(result)
        if accept:
            record = apply_stratagem_decision(
                state=game,
                result=result,
                decisions=controller,
                ruleset_descriptor=descriptor,
                army_catalog=config.army_catalog,
                runtime_content_bundle=runtime,
                stratagem_cost_modifier_registry=runtime.stratagem_cost_modifier_registry,
            )
            assert record.targeted_unit_instance_ids == (target,)
            assert record.effects_resolved
        else:
            assert is_stratagem_window_decline_result(result)
            assert not game.stratagem_use_records
        assert game.command_point_total("player-a") == (0 if accept else 1)
        advance = AdvanceMoveContext(
            state=game,
            player_id="player-a",
            battle_round=1,
            unit_instance_id=target,
            movement_phase_action="advance",
            movement_request_id="fixture-advance-request",
            movement_result_id="fixture-advance-result",
        )
        grants = runtime.advance_move_hook_registry.grants_for(advance)
        actual = tuple(grant.fixed_advance_inches for grant in grants if grant.automatic)
        assert actual == ((6,) if accept else ())
        for ineligible in (
            replace(advance, movement_phase_action="normal_move"),
            replace(advance, unit_instance_id="wave2-a:flawless-blades-3"),
        ):
            assert all(
                grant.fixed_advance_inches is None
                for grant in runtime.advance_move_hook_registry.grants_for(ineligible)
            )
    assert state.to_payload() == restored_state.to_payload()
    assert decisions.to_payload() == restored_decisions.to_payload()


@pytest.mark.parametrize("quantity", [0, 20])
def test_coterie_round_pledge_validates_and_settles_after_restore(quantity: int) -> None:
    config = mercurial_coterie_config()
    assert config.army_catalog is not None
    state, runtime, descriptor = _phase_fixture(
        config, phase=BattlePhase.COMMAND, player_id="player-a"
    )
    hooks = runtime.battle_round_start_hook_registry
    decisions = DecisionController()
    request = hooks.next_request_for(BattleRoundStartRequestContext(state, decisions))
    assert request is not None
    assert request.actor_id == "player-b"
    assert request.decision_type == SUBMIT_FACTION_RULE_BATTLE_ROUND_QUANTITY_DECISION_TYPE
    assert interaction_descriptor_for_request(request)["required_inputs"] == ["quantity"]
    decisions.request_decision(request)
    flow = BattleRoundFlow(phase_handlers={}, battle_round_start_hooks=hooks)
    result = DecisionResult(
        request_id=request.request_id,
        result_id="coterie-quantity",
        decision_type=request.decision_type,
        actor_id=request.actor_id,
        selected_option_id=PARAMETERIZED_DECISION_OPTION_ID,
        payload={"submission_kind": request.decision_type, "quantity": quantity},
    )
    expected_state = state.to_payload()
    expected_decisions = decisions.to_payload()
    lifecycle = GameLifecycle(
        state=state,
        decision_controller=decisions,
        _battle_round_flow=flow,
    )
    for bad in ("2", True, -1):
        status = lifecycle.submit_decision(
            replace(result, payload={"submission_kind": request.decision_type, "quantity": bad})
        )
        assert status.status_kind is LifecycleStatusKind.INVALID
        assert state.to_payload() == expected_state
        assert decisions.to_payload() == expected_decisions

    states = (state, GameState.from_payload(expected_state))
    controllers = (decisions, DecisionController.from_payload(expected_decisions))
    target_id = "wave2-b:fulgrim"
    for game, controller in zip(states, controllers, strict=True):
        assert flow.quantity_request_is_current(state=game, decisions=controller, request=request)
        controller.submit_result(result)
        flow.apply_decision(state=game, result=result, decisions=controller)
        assert hooks.next_request_for(BattleRoundStartRequestContext(game, controller)) is None
        game.active_player_id = "player-b"
        game.battle_phase_index = game.battle_phase_sequence.index(BattlePhase.FIGHT)
        view = rules_unit_view_by_id(state=game, unit_instance_id=target_id)
        before = view.own_models[0].current_wounds
        context = RuntimeContentEventContext(
            event=RuntimeContentEvent(
                event_id="coterie-end-round",
                game_id=game.game_id,
                player_id="player-b",
                battle_round=1,
                trigger_kind=TimingTriggerKind.END_BATTLE_ROUND,
                phase=BattlePhase.FIGHT,
                active_player_id="player-b",
            ),
            state=game,
            decisions=controller,
            ruleset_descriptor=descriptor,
            army_catalog=config.army_catalog,
            runtime_modifier_registry=runtime.runtime_modifier_registry,
        )
        (candidate,) = runtime.event_index.candidates_for(context)
        assert candidate.activate() is None
        assert runtime.event_index.candidates_for(context) == ()
        assert coterie_rule.pact_points(game, "player-b") == 0
        after = (
            rules_unit_view_by_id(state=game, unit_instance_id=target_id)
            .own_models[0]
            .current_wounds
        )
        if quantity:
            assert 1 <= before - after <= 3
        else:
            assert before == after
        (settlement,) = game.faction_rule_states_for_player(
            player_id="player-b", state_kind=coterie_rule.SETTLEMENT_STATE_KIND
        )
        assert isinstance(settlement.payload, dict)
        assert settlement.payload["quantity"] == quantity
        assert settlement.payload["passed"] is (quantity == 0)
    assert states[0].to_payload() == states[1].to_payload()
    assert controllers[0].to_payload() == controllers[1].to_payload()


def _phase_fixture(
    config: GameConfig,
    *,
    phase: BattlePhase,
    player_id: str,
    private_rng_seed: str = "12" * 32,
) -> tuple[GameState, RuntimeContentBundle, RulesetDescriptor]:
    assert config.army_catalog is not None
    armies = tuple(
        muster_army(
            catalog=config.army_catalog, request=request, model_geometries=config.model_geometries
        )
        for request in config.army_muster_requests
    )
    runtime = build_runtime_content_bundle_for_armies(config=config, armies=armies)
    descriptor = RulesetDescriptor.warhammer_40000_eleventh()
    state = GameState.from_config(
        replace(
            config,
            mission_setup=None,
            ruleset_descriptor=descriptor,
            private_rng_seed=private_rng_seed,
        )
    )
    for army in armies:
        state.record_army_definition(army)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = player_id
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.battlefield_state = create_deterministic_battlefield_scenario(
        battlefield_id="queue8-phase-test", armies=armies
    ).battlefield_state
    return state, runtime, descriptor
