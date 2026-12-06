from __future__ import annotations

from tests.factions.aeldari import army_rule_helpers
from tests.factions.aeldari.army_rule_helpers import (
    _AELDARI_ASPECT_DATASHEET_ID,
    _AELDARI_ASPECT_MODEL_PROFILE_ID,
    _AELDARI_DETACHMENT_ID,
    _AELDARI_UNIT_ID,
    _AELDARI_UNIT_SELECTION_ID,
    _ASPECT_SHRINE_TOKEN_OPTION_ID,
    _ASPECT_SHRINE_TOKEN_WARGEAR_ID,
    _ENEMY_UNIT_ID,
    _OTHER_AELDARI_DETACHMENT_ID,
    ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
    DICE_RESULT_OVERRIDE_DECISION_TYPE,
    DICE_RESULT_OVERRIDE_EVENT_TYPE,
    UNIT_RESOURCE_SPENT_EVENT_TYPE,
    ArmyMusteringError,
    ArmyMusterRequest,
    BattlePhase,
    DecisionController,
    DecisionResult,
    DiceExpression,
    DiceRollManager,
    DiceRollSpec,
    GameLifecycle,
    GameLifecycleError,
    GameLifecyclePayload,
    GameState,
    JsonValue,
    LifecycleStatusKind,
    ListValidationError,
    LocalGameSession,
    UnitResourceStatus,
    WargearSelection,
    _advance_to_movement_unit_selection,
    _aeldari_catalog,
    _aeldari_config,
    _army_muster_request,
    _aspect_shrine_lifecycle_override_request,
    _decision_request,
    _decline_stratagem_window_if_present,
    _event_payload,
    _state,
    apply_dice_result_override_decision,
    army_rule,
    cast,
    json,
    muster_army,
    pytest,
    replace,
    request_dice_result_override_if_available,
    spend_unit_resource,
    unit_resource_starting_total,
    unit_resource_total,
)
from tests.support.section04_fixtures import choose, pending
from tests.twin_linked_helpers import submit_next
from warhammer40k_core.engine.attack_sequence import AttackSequence
from warhammer40k_core.engine.attack_sequence_completion_hooks import (
    attack_sequence_completed_event_id,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_request import DecisionError, DecisionRequest
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    _records_for_profile,  # pyright: ignore[reportPrivateUsage]
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import LifecycleStatus
from warhammer40k_core.engine.phases import shooting_handler
from warhammer40k_core.engine.phases.shooting_handler import ShootingPhaseHandler
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner, ReplayRunStatus
from warhammer40k_core.engine.stratagems import (
    JUST_SHOT_UNIT_CONTEXT_KEY,
    StratagemCatalogIndex,
    StratagemEligibilityContext,
    StratagemTargetBinding,
    StratagemTargetKind,
    request_stratagem_use_from_index,
    stratagem_use_options_from_index,
    stratagem_window_context_from_request,
)
from warhammer40k_core.engine.stratagems_shot_target import just_shot_target_context_error
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_execution_2026_27,
    faction_stratagem_activation_2026_27,
)


def test_aspect_shrine_tokens_seed_project_and_round_trip() -> None:
    config = _aeldari_config(aspect_shrine_token_count=2)
    lifecycle, _status = _advance_to_movement_unit_selection(config)
    state = _state(lifecycle)

    assert (
        unit_resource_starting_total(
            state=state,
            unit_instance_id=_AELDARI_UNIT_ID,
            resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        )
        == 2
    )
    assert (
        unit_resource_total(
            state=state,
            unit_instance_id=_AELDARI_UNIT_ID,
            resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        )
        == 2
    )
    assert GameState.from_payload(state.to_payload()).unit_resource_ledgers == (
        state.unit_resource_ledgers
    )
    view = LocalGameSession(lifecycle=lifecycle).view(viewer_player_id="player-a")
    assert view["unit_display_by_id"][_AELDARI_UNIT_ID]["resources"] == [
        {
            "resource_kind": ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
            "starting_amount": 2,
            "remaining_amount": 2,
        }
    ]


@pytest.mark.parametrize(("model_count", "token_count"), [(4, 1), (5, 2), (10, 3)])
def test_aspect_shrine_token_wargear_selection_rejects_excessive_count(
    model_count: int,
    token_count: int,
) -> None:
    catalog = _aeldari_catalog(include_aspect_shrine_token=True)
    request = _army_muster_request(
        catalog=catalog,
        army_id="army-alpha",
        player_id="player-a",
        faction_id=army_rule.AELDARI_FACTION_ID,
        detachment_id=_AELDARI_DETACHMENT_ID,
        unit_selection_id=_AELDARI_UNIT_SELECTION_ID,
        datasheet_id=_AELDARI_ASPECT_DATASHEET_ID,
        model_profile_id=_AELDARI_ASPECT_MODEL_PROFILE_ID,
        model_count=model_count,
        wargear_selections=(
            WargearSelection(
                option_id=_ASPECT_SHRINE_TOKEN_OPTION_ID,
                model_profile_id=_AELDARI_ASPECT_MODEL_PROFILE_ID,
                wargear_ids=(_ASPECT_SHRINE_TOKEN_WARGEAR_ID,),
                selection_count=token_count,
            ),
        ),
    )

    with pytest.raises(ArmyMusteringError, match="unit selection is invalid"):
        muster_army(catalog=catalog, request=request)


def test_aspect_shrine_token_allocations_are_per_unit_and_detachment_independent() -> None:
    catalog = _aeldari_catalog(include_aspect_shrine_token=True)
    request = _army_muster_request(
        catalog=catalog,
        army_id="army-alpha",
        player_id="player-a",
        faction_id=army_rule.AELDARI_FACTION_ID,
        detachment_id=_OTHER_AELDARI_DETACHMENT_ID,
        unit_selection_id="aspect-unit-1",
        datasheet_id=_AELDARI_ASPECT_DATASHEET_ID,
        model_profile_id=_AELDARI_ASPECT_MODEL_PROFILE_ID,
        model_count=10,
        wargear_selections=(
            WargearSelection(
                option_id=_ASPECT_SHRINE_TOKEN_OPTION_ID,
                model_profile_id=_AELDARI_ASPECT_MODEL_PROFILE_ID,
                wargear_ids=(_ASPECT_SHRINE_TOKEN_WARGEAR_ID,),
                selection_count=2,
            ),
        ),
    )
    first_selection = request.unit_selections[0]
    request = replace(
        request,
        unit_selections=(
            first_selection,
            replace(first_selection, unit_selection_id="aspect-unit-2"),
        ),
    )

    army = muster_army(catalog=catalog, request=request)

    assert {
        unit.unit_instance_id: tuple(
            (allocation.resource_kind, allocation.amount) for allocation in unit.starting_resources
        )
        for unit in army.units
    } == {
        "army-alpha:aspect-unit-1": ((ASPECT_SHRINE_TOKEN_RESOURCE_KIND, 2),),
        "army-alpha:aspect-unit-2": ((ASPECT_SHRINE_TOKEN_RESOURCE_KIND, 2),),
    }


def test_unit_muster_payload_rejects_caller_supplied_starting_resources() -> None:
    request = _army_muster_request(
        catalog=_aeldari_catalog(include_aspect_shrine_token=True),
        army_id="army-alpha",
        player_id="player-a",
        faction_id=army_rule.AELDARI_FACTION_ID,
        detachment_id=_AELDARI_DETACHMENT_ID,
        unit_selection_id=_AELDARI_UNIT_SELECTION_ID,
        datasheet_id=_AELDARI_ASPECT_DATASHEET_ID,
        model_profile_id=_AELDARI_ASPECT_MODEL_PROFILE_ID,
        model_count=5,
    )
    payload = request.to_payload()
    selection_payload = cast(dict[str, object], payload["unit_selections"][0])
    selection_payload["starting_resources"] = [
        {"resource_kind": ASPECT_SHRINE_TOKEN_RESOURCE_KIND, "amount": 1000}
    ]

    with pytest.raises(ListValidationError, match="engine-derived from wargear choices"):
        ArmyMusterRequest.from_payload(payload)


def test_aspect_shrine_token_rehydration_rejects_resource_allocation_tampering() -> None:
    lifecycle, _status = _advance_to_movement_unit_selection(
        _aeldari_config(aspect_shrine_token_count=1)
    )
    unit_payload = cast(
        GameLifecyclePayload,
        json.loads(json.dumps(lifecycle.to_payload())),
    )
    alpha_army = unit_payload["state"]["army_definitions"][0]
    alpha_unit = next(
        unit for unit in alpha_army["units"] if unit["unit_instance_id"] == _AELDARI_UNIT_ID
    )
    alpha_unit["starting_resources"][0]["amount"] = 1000

    with pytest.raises(GameLifecycleError, match="army definitions do not match config"):
        GameLifecycle.from_payload(unit_payload)

    ledger_payload = cast(
        GameLifecyclePayload,
        json.loads(json.dumps(lifecycle.to_payload())),
    )
    ledger = ledger_payload["state"]["unit_resource_ledgers"][0]
    ledger["starting_resources"][ASPECT_SHRINE_TOKEN_RESOURCE_KIND] = 1000
    ledger["resources"][ASPECT_SHRINE_TOKEN_RESOURCE_KIND] = 1000
    ledger["transactions"][0]["amount"] = 1000

    with pytest.raises(GameLifecycleError, match="source-backed roster choices"):
        GameLifecycle.from_payload(ledger_payload)


def test_aspect_shrine_token_engine_decision_spends_and_records_override() -> None:
    config = _aeldari_config(aspect_shrine_token_count=2)
    lifecycle, _status = _advance_to_movement_unit_selection(config)
    state = _state(lifecycle)
    source_unit = next(
        unit
        for army in state.army_definitions
        for unit in army.units
        if unit.unit_instance_id == _AELDARI_UNIT_ID
    )
    attacker_model = source_unit.own_models[0]
    wargear = next(
        item
        for item in config.army_catalog.wargear
        if item.wargear_id in attacker_model.wargear_ids
    )
    profile = wargear.weapon_profiles[0]
    decisions = DecisionController()
    manager = DiceRollManager("aspect-shrine-token-test", event_log=decisions.event_log)
    roll_state = manager.roll(
        DiceRollSpec(
            expression=DiceExpression(quantity=1, sides=6),
            reason=f"{profile.profile_id} for Aspect Shrine Token test",
            roll_type="attack_sequence.hit",
            actor_id="player-a",
        )
    )
    request = request_dice_result_override_if_available(
        state=state,
        decisions=decisions,
        roll_state=roll_state,
        roll_type="hit",
        roll_successful=False,
        roll_critical=False,
        source_phase=BattlePhase.SHOOTING.value,
        sequence_id="aspect-token-sequence",
        attack_context_id="aspect-token-attack",
        pool_index=0,
        attack_index=0,
        attacking_unit_instance_id=_AELDARI_UNIT_ID,
        attacker_model_instance_id=attacker_model.model_instance_id,
        target_unit_instance_id=_ENEMY_UNIT_ID,
        weapon_profile_id=profile.profile_id,
        weapon_profile=profile,
        target_keywords=("INFANTRY",),
    )
    assert request is not None
    decisions.request_decision(request)
    result = DecisionResult.for_request(
        result_id="aspect-token-result",
        request=request,
        selected_option_id="use",
    )
    decisions.submit_result(result)
    apply_dice_result_override_decision(
        state=state,
        decisions=decisions,
        request=request,
        result=result,
    )

    assert (
        unit_resource_total(
            state=state,
            unit_instance_id=_AELDARI_UNIT_ID,
            resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        )
        == 1
    )
    assert {event.event_type for event in decisions.event_log.records} >= {
        UNIT_RESOURCE_SPENT_EVENT_TYPE,
        DICE_RESULT_OVERRIDE_EVENT_TYPE,
    }


@pytest.mark.parametrize("replacement_value", [1, 6, 7])
def test_aspect_shrine_token_facade_use_resumes_assigned_hit(replacement_value: int) -> None:
    lifecycle, request = _aspect_shrine_lifecycle_override_request(
        replacement_value=replacement_value
    )

    status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="aspect-token-facade-use",
            request=request,
            selected_option_id="use",
        )
    )

    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert (
        unit_resource_total(
            state=_state(lifecycle),
            unit_instance_id=_AELDARI_UNIT_ID,
            resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        )
        == 0
    )
    override_payload = _event_payload(lifecycle, DICE_RESULT_OVERRIDE_EVENT_TYPE)
    updated_state = cast(dict[str, JsonValue], override_payload["updated_roll_state"])
    assert updated_state["current_values"] == [replacement_value]
    assert updated_state["current_total"] == replacement_value


@pytest.mark.parametrize("reroll", [False, True])
def test_twin_linked_precedes_wound_assignment_without_reopening_the_die(reroll: bool) -> None:
    lifecycle, request = _aspect_shrine_lifecycle_override_request(
        replacement_value=7, twin_linked=True
    )
    initial = lifecycle.to_payload()
    session = LocalGameSession(lifecycle)
    assert isinstance(request.payload, dict)
    roll_id = request.payload["roll_id"]
    status = session.submit_option(
        request_id=request.request_id,
        result_id="order96:before-assignment",
        option_id="reroll:0" if reroll else "decline",
    )
    status = _decline_stratagem_window_if_present(
        lifecycle, status, result_id="order96:decline-command-before-assignment"
    )
    assignment = _decision_request(status)
    assert assignment.decision_type == DICE_RESULT_OVERRIDE_DECISION_TYPE
    session = LocalGameSession(GameLifecycle.from_payload(lifecycle.to_payload()))
    status = session.submit_option(
        request_id=assignment.request_id, result_id="order96:assign-wound", option_id="use"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    payload = _event_payload(session.lifecycle, DICE_RESULT_OVERRIDE_EVENT_TYPE)
    updated = cast(dict[str, JsonValue], payload["updated_roll_state"])
    assert cast(dict[str, JsonValue], updated["original_result"])["roll_id"] == roll_id
    assert updated["current_values"] == [7]
    assert len(cast(list[JsonValue], updated["rerolls"])) == int(reroll)
    choices = [
        row
        for row in session.lifecycle.decision_controller.records
        if row.request.decision_type == "select_dice_reroll"
        and isinstance(row.request.payload, dict)
        and row.request.payload["roll_id"] == roll_id
    ]
    assert len(choices) == 1
    pending = session.lifecycle.pending_decision_request()
    assert pending is None or not (
        pending.decision_type == "select_dice_reroll"
        and isinstance(pending.payload, dict)
        and pending.payload["roll_id"] == roll_id
    )
    replay = ReplayRunner.from_payload(
        ReplayArtifact.capture(
            artifact_id="order96-assignment",
            initial_lifecycle_payload=initial,
            final_lifecycle=session.lifecycle,
        ).to_payload()
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED, replay


def test_aspect_shrine_token_facade_rejects_resource_drift_without_popping_request() -> None:
    lifecycle, request = _aspect_shrine_lifecycle_override_request()
    state = _state(lifecycle)
    spend = spend_unit_resource(
        state=state,
        player_id="player-a",
        unit_instance_id=_AELDARI_UNIT_ID,
        resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        amount=1,
        source_rule_id="source:aeldari:aspect-shrine-token",
        decision_request_id="aspect-token-concurrent-request",
        decision_result_id="aspect-token-concurrent-result",
    )
    assert spend.status is UnitResourceStatus.APPLIED

    status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="aspect-token-stale-use",
            request=request,
            selected_option_id="use",
        )
    )

    assert status.status_kind is LifecycleStatusKind.INVALID
    invalid_payload = cast(dict[str, JsonValue], status.payload)
    assert invalid_payload["field"] == "current_count"
    assert lifecycle.decision_controller.queue.peek_next() == request
    assert (
        unit_resource_total(
            state=state,
            unit_instance_id=_AELDARI_UNIT_ID,
            resource_kind=ASPECT_SHRINE_TOKEN_RESOURCE_KIND,
        )
        == 0
    )


@pytest.mark.parametrize(
    ("shot_unit_id", "reason"),
    [
        (None, "missing_just_shot_unit_context"),
        ("army-beta:other", "unit_not_just_shot"),
        (_ENEMY_UNIT_ID, None),
    ],
)
def test_shared_just_shot_identity_is_independent_of_turn(
    shot_unit_id: str | None, reason: str | None
) -> None:
    context = StratagemEligibilityContext(
        game_id="just-shot-target-context",
        player_id="player-b",
        active_player_id="player-a",
        battle_round=1,
        phase=BattlePhase.SHOOTING,
        trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        trigger_payload={} if shot_unit_id is None else {JUST_SHOT_UNIT_CONTEXT_KEY: shot_unit_id},
    )
    binding = StratagemTargetBinding(
        target_kind=StratagemTargetKind.FRIENDLY_UNIT,
        target_player_id="player-b",
        target_unit_instance_id=_ENEMY_UNIT_ID,
    )
    assert just_shot_target_context_error(context=context, target_binding=binding) == reason


@pytest.mark.parametrize(
    ("stratagem_id", "trigger", "target_policy"),
    [
        ("000009900005", TimingTriggerKind.START_PHASE, "not_selected_to_shoot_unit"),
        ("000009900006", TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT, "just_shot_unit"),
    ],
)
def test_warhost_incomplete_stratagem_profiles_are_binding_only(
    stratagem_id: str, trigger: TimingTriggerKind, target_policy: str
) -> None:
    row_id = f"stratagem:aeldari:warhost:{stratagem_id}"
    profile = next(
        row
        for row in faction_stratagem_activation_2026_27.stratagem_activation_profiles()
        if row.source_row_id == row_id
    )
    assert profile.trigger_kind == trigger.value
    assert profile.phase_tokens == ("shooting",)
    assert profile.target_policy_id == target_policy
    if trigger is TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT:
        assert profile.required_keywords == ("INFANTRY",)
        assert profile.required_faction_keywords == ("ASURYANI",)
        assert profile.excluded_keywords == ("AIRCRAFT", "ASURMEN", "WRAITH CONSTRUCT")
    else:
        assert profile.when_descriptor == "Your Shooting phase."
        assert "Asuryani unit" in profile.target_descriptor
        assert "has not been selected to shoot" in profile.target_descriptor
    rule = RuleIR.from_payload(cast(RuleIRPayload, profile.rule_ir_payload()))
    assert not any(clause.effects for clause in rule.clauses)

    execution = next(
        record
        for record in faction_execution_2026_27.execution_records()
        if record.coverage_descriptor_id == f"phase17e:{row_id}"
    )
    assert execution.execution_status is (
        faction_execution_2026_27.Phase17FExecutionStatus.BLOCKED_STRUCTURED_SEMANTICS_REQUIRED
    )
    assert not any(
        record.definition.source_id == profile.source_id
        for record in source_backed_detachment_stratagem_activation_records()
    )


def test_warhost_incomplete_stratagems_are_never_offered_or_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _aeldari_config(aspect_shrine_token_count=1)
    aeldari, enemy = config.army_muster_requests
    first = aeldari.unit_selections[0]
    second = replace(first, unit_selection_id="second-shooter", wargear_selections=())
    vehicle = replace(
        army_rule_helpers._aeldari_config().army_muster_requests[0].unit_selections[0],
        unit_selection_id="vehicle",
    )
    config = replace(
        config,
        army_muster_requests=(replace(aeldari, unit_selections=(first, second, vehicle)), enemy),
    )
    first_id = _AELDARI_UNIT_ID
    second_id = "army-alpha:second-shooter"
    vehicle_id = "army-alpha:vehicle"
    blocked = ("use-stratagem:000009900005:target:", "use-stratagem:000009900006:target:")
    original_pose = army_rule_helpers._aeldari_shooting_reachable_deployment_pose

    def position(index: int, player_id: str, model_instance_id: str) -> Pose:
        unit_id = model_instance_id.rsplit(":", 2)[0]
        if unit_id == second_id:
            return Pose.at(15.5 - (index % 2) * 2.0, 24.0 + (index // 2) * 2.0, 0.0)
        if unit_id == vehicle_id:
            return Pose.at(12.0, 11.0, 0.0)
        return original_pose(index, player_id, model_instance_id)

    monkeypatch.setattr(army_rule_helpers, "_aeldari_shooting_reachable_deployment_pose", position)

    lifecycle, _ = _advance_to_movement_unit_selection(config)
    session = LocalGameSession(lifecycle)
    for _ in range(20):
        if _state(lifecycle).current_battle_phase is BattlePhase.SHOOTING:
            break
        movement = pending(session)
        ids = {option.option_id for option in movement.options}
        if "remain_stationary" in ids:
            choose(session, movement, "remain_stationary")
        elif "complete_movement_phase" in ids:
            choose(session, movement, "complete_movement_phase")
        else:
            submit_next(session, movement)
    assert _state(lifecycle).current_battle_phase is BattlePhase.SHOOTING
    opening = pending(session)
    assert opening.decision_type == "select_shooting_unit"
    assert first_id in {option.option_id for option in opening.options}
    assert not any(option.option_id.startswith(blocked) for option in opening.options)
    initial = lifecycle.to_payload()
    lifecycle = GameLifecycle.from_payload(initial)
    session = LocalGameSession(lifecycle)
    assert pending(session) == opening
    before = _state(lifecycle).command_point_ledger_for_player("player-a")
    assert before.command_points >= 1
    wrong_turn = GameState.from_payload(_state(lifecycle).to_payload())
    wrong_turn.active_player_id = "player-b"
    active_index = StratagemCatalogIndex.from_records(
        source_backed_detachment_stratagem_activation_records()
    )
    for state in (_state(lifecycle), wrong_turn):
        for trigger in (
            TimingTriggerKind.START_PHASE,
            TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        ):
            context = StratagemEligibilityContext.from_state(
                state=state,
                player_id="player-a",
                trigger_kind=trigger,
                trigger_payload={JUST_SHOT_UNIT_CONTEXT_KEY: first_id},
            )
            options = stratagem_use_options_from_index(
                state=state, index=active_index, context=context
            )
            assert not any(option.option_id.startswith(blocked) for option in options)
        assert state.command_point_ledger_for_player("player-a") == before
        assert not state.stratagem_use_records

    for prefix in blocked:
        with pytest.raises(DecisionError, match="finite action space"):
            lifecycle.submit_decision(
                DecisionResult(
                    request_id=opening.request_id,
                    result_id=f"warhost:reject:{prefix}{first_id}",
                    decision_type=opening.decision_type,
                    actor_id=opening.actor_id,
                    selected_option_id=f"{prefix}{first_id}",
                    payload=None,
                )
            )
        assert pending(session) == opening
        assert _state(lifecycle).command_point_ledger_for_player("player-a") == before
        assert not _state(lifecycle).stratagem_use_records

    for completed_count, shooter in enumerate((first_id, second_id, vehicle_id), start=1):
        selection = pending(session)
        assert selection.decision_type == "select_shooting_unit"
        choose(session, selection, shooter)
        if completed_count == 1:
            replay = ReplayRunner.from_payload(
                ReplayArtifact.capture(
                    artifact_id="warhost-shooting-opening",
                    initial_lifecycle_payload=initial,
                    final_lifecycle=lifecycle,
                ).to_payload()
            ).run()
            assert replay.status is ReplayRunStatus.REPRODUCED, replay
        shooting_type = pending(session)
        if shooting_type.decision_type == "use_stratagem":
            assert not any(o.option_id.startswith(blocked) for o in shooting_type.options)
            submit_next(session, shooting_type)
            shooting_type = pending(session)
        assert shooting_type.decision_type == "select_shooting_type"
        choose(session, shooting_type, "normal")
        declaration = pending(session)
        proposal = army_rule_helpers.proposal_from_request(
            request=declaration, target_unit_id=_ENEMY_UNIT_ID
        )
        status = session.submit_parameterized_payload(
            request_id=declaration.request_id,
            result_id=f"{declaration.request_id}:warhost-shooting",
            payload=validate_json_value(proposal.to_payload()),
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status

        for _ in range(40):
            request = pending(session)
            assert not any(o.option_id.startswith(blocked) for o in request.options)
            if (
                request.decision_type == "select_shooting_unit"
                or _state(lifecycle).current_battle_phase is not BattlePhase.SHOOTING
            ):
                break
            if request.decision_type == DICE_RESULT_OVERRIDE_DECISION_TYPE:
                choose(session, request, "decline")
            else:
                submit_next(session, request)
        else:
            pytest.fail(f"Native Shooting completion was not reached for {shooter}.")

        assert (
            sum(
                event.event_type == "attack_sequence_completed"
                for event in lifecycle.decision_controller.event_log.records
            )
            == completed_count
        )
        state = _state(lifecycle)
        after = state.command_point_ledger_for_player("player-a")
        assert after.transactions[: len(before.transactions)] == before.transactions
        later_transactions = after.transactions[len(before.transactions) :]
        assert all(
            transaction.source_kind is CommandPointSourceKind.COMMAND_PHASE_START
            and transaction.amount == 1
            for transaction in later_transactions
        ), later_transactions
        assert after.command_points == before.command_points + len(later_transactions)
        assert not state.stratagem_use_records


@pytest.mark.parametrize("phase_issued", [False, True], ids=["standalone", "phase-issued"])
def test_restored_historical_warhost_option_requires_live_catalog(
    monkeypatch: pytest.MonkeyPatch, phase_issued: bool
) -> None:
    lifecycle, _ = _aspect_shrine_lifecycle_override_request(replacement_value=7, twin_linked=True)
    session = LocalGameSession(lifecycle)
    stratagem_id = "000009900006"
    old_profile = next(
        profile
        for profile in faction_stratagem_activation_2026_27.stratagem_activation_profiles()
        if profile.source_row_id == f"stratagem:aeldari:warhost:{stratagem_id}"
    )
    historical_index = StratagemCatalogIndex.from_records(_records_for_profile(old_profile))

    def request_at_completed_shot(
        *,
        handler: ShootingPhaseHandler,
        state: GameState,
        decisions: DecisionController,
        completed_sequence: AttackSequence,
    ) -> LifecycleStatus:
        event_id = attack_sequence_completed_event_id(
            decisions=decisions,
            attack_sequence=completed_sequence,
        )
        context = StratagemEligibilityContext.from_state(
            state=state,
            player_id=completed_sequence.attacker_player_id,
            trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
            timing_window_id=f"historical-standalone:{event_id}",
            trigger_payload={
                JUST_SHOT_UNIT_CONTEXT_KEY: completed_sequence.attacking_unit_instance_id,
                "attack_sequence_id": completed_sequence.sequence_id,
                "attack_sequence_completed_event_id": event_id,
            },
        )
        return request_stratagem_use_from_index(
            state=state,
            decisions=decisions,
            index=historical_index,
            context=context,
            stratagem_cost_modifier_registry=handler.stratagem_cost_modifier_registry,
        )

    with monkeypatch.context() as historical:
        if phase_issued:
            handler = lifecycle._shooting_phase_handler  # pyright: ignore[reportPrivateUsage]
            historical.setattr(
                lifecycle,
                "_shooting_phase_handler",
                replace(handler, stratagem_index=historical_index),
            )
        else:
            historical.setattr(
                shooting_handler,
                "_resolve_completed_shooting_attack_sequence_continuation",
                request_at_completed_shot,
            )
        option_id = f"use-stratagem:{stratagem_id}:target:{_AELDARI_UNIT_ID}"
        old_request = _pending_historical_shooting_option(session, option_id)

    assert isinstance(old_request.payload, dict)
    assert ("timing_participant_id" in old_request.payload) is phase_issued
    context = stratagem_window_context_from_request(old_request)
    assert context.player_id == old_request.actor_id == "player-a"
    assert isinstance(context.trigger_payload, dict)
    assert context.trigger_payload[JUST_SHOT_UNIT_CONTEXT_KEY] == _AELDARI_UNIT_ID
    assert any(
        event.event_type == "attack_sequence_completed"
        and event.event_id == context.trigger_payload["attack_sequence_completed_event_id"]
        for event in lifecycle.decision_controller.event_log.records
    )
    snapshot = lifecycle.to_payload()
    restored = GameLifecycle.from_payload(snapshot)
    assert restored.pending_decision_request() == old_request
    before = restored.to_payload()
    assert _state(restored).command_point_total("player-a") >= 1
    result = DecisionResult.for_request(
        request=old_request,
        result_id="warhost:historical-activation",
        selected_option_id=option_id,
    )

    status = restored.submit_decision(result)

    assert status.status_kind is LifecycleStatusKind.INVALID
    assert status.payload == {"invalid_reason": "stratagem_timing_authority_drift"}
    assert restored.to_payload() == before


def _pending_historical_shooting_option(
    session: LocalGameSession, option_id: str
) -> DecisionRequest:
    for _ in range(40):
        request = pending(session)
        if any(option.option_id == option_id for option in request.options):
            return request
        assert _state(session.lifecycle).current_battle_phase is BattlePhase.SHOOTING
        if request.decision_type == DICE_RESULT_OVERRIDE_DECISION_TYPE:
            choose(session, request, "decline")
        else:
            submit_next(session, request)
    raise AssertionError("The historical Shooting completion request was not issued.")
