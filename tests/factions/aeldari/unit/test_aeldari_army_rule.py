from __future__ import annotations

from tests.factions.aeldari.army_rule_helpers import (
    _AELDARI_FIGHT_DATASHEET_ID,
    _AELDARI_FIGHT_SQUAD_DATASHEET_ID,
    _AELDARI_UNIT_ID,
    _AELDARI_UNIT_SELECTION_ID,
    _ENEMY_UNIT_ID,
    _ENEMY_UNIT_SELECTION_ID,
    DECLINE_MOVEMENT_ACTION_GRANT_OPTION_ID,
    FIGHT_ACTIVATION_DECISION_TYPE,
    FIGHT_ACTIVATION_MOVEMENT_DISTANCE_EFFECT_KIND,
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    SELECT_MOVEMENT_ACTION_GRANT_DECISION_TYPE,
    SUBMIT_MELEE_DECLARATION_DECISION_TYPE,
    BattlePhase,
    BattlePhaseKind,
    ChargeDeclarationContext,
    DamageKind,
    DecisionError,
    DecisionResult,
    EffectExpirationKind,
    FightTypeKind,
    JsonValue,
    LocalGameSession,
    MeleeDeclarationProposalRequest,
    MovementEndSurgeContext,
    MovementEndSurgeGrant,
    MovementMode,
    MovementPhaseActionKind,
    Pose,
    ProposalKind,
    _advance_to_movement_unit_selection,
    _aeldari_config,
    _decision_request,
    _decline_stratagem_window_if_present,
    _displacement_batch_for_unit,
    _drain_fight_movement_requests,
    _persisting_effects_for_unit_by_kind,
    _place_unit_poses,
    _prepared_aeldari_state_at_phase,
    _rehydrate_lifecycle_with_empty_decisions,
    _runtime_content_bundle,
    _select_aeldari_vehicle_for_movement,
    _single_persisting_effect_for_unit_by_kind,
    _state,
    _unit_line_poses,
    _wahapedia_aeldari_battle_focus_row,
    apply_damage_to_model,
    army_rule,
    cast,
    fight_activation_option_id,
    fight_lifecycle,
    fight_movement_maximum_distance_inches,
    json,
    pytest,
    retain_destroyed_model_for_fixture,
    straight_line_witness_for_unit,
    submit_movement_proposal,
    unit_by_id,
)


def test_aeldari_battle_focus_agile_manoeuvres_text_is_source_backed_from_json() -> None:
    row = _wahapedia_aeldari_battle_focus_row()
    fields = cast(dict[str, JsonValue], row["fields"])
    description = cast(str, fields["description"])

    assert row["source_row_id"] == "000009894:AE"
    assert "AGILE MANOEUVRES\nSWIFT AS THE WIND" in description
    assert "FLITTING SHADOWS\nTRIGGER: When an eligible unit from your army" in description
    assert (
        "STAR ENGINES\n"
        "TRIGGER: When an eligible VEHICLE unit from your army is selected to make an "
        "Advance move.\n"
        "EFFECT: Until the end of the turn, Ranged weapons equipped by this unit have "
        "the [ASSAULT] ability."
    ) in description
    assert "SUDDEN STRIKE\nTRIGGER: When an eligible unit from your army is selected to fight." in (
        description
    )
    assert "OPPORTUNITY SEIZED\nTRIGGER: When an enemy unit ends a Fall Back move." in description
    assert "FADE BACK\nTRIGGER: In your opponent" in description
    assert "Shooting phase, just after an enemy unit has shot." in description


def test_december_star_engines_boosts_one_witnessed_normal_move_and_replays() -> None:
    from warhammer40k_core.core.dice import (
        RandomCharacteristicRoll,
        RandomCharacteristicRollPayload,
    )
    from warhammer40k_core.engine.replay import ReplayRunner, ReplayRunStatus

    session = LocalGameSession()
    lifecycle, status = _advance_to_movement_unit_selection(_aeldari_config(), session=session)
    action = _select_aeldari_vehicle_for_movement(lifecycle, status)
    choice = _decision_request(
        session.submit_option(
            request_id=action.request_id,
            option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
            result_id="star-engines:normal",
        )
    )
    assert choice.decision_type == SELECT_MOVEMENT_ACTION_GRANT_DECISION_TYPE
    session = session.fork()
    proposal = _decision_request(
        session.submit_option(
            request_id=choice.request_id,
            option_id=army_rule.STAR_ENGINES_HOOK_ID,
            result_id="star-engines:use",
        )
    )
    assert proposal.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    lifecycle = session.lifecycle
    state = _state(lifecycle)
    effect = _single_persisting_effect_for_unit_by_kind(
        state,
        _AELDARI_UNIT_ID,
        army_rule.AGILE_MANOEUVRE_EFFECT_KIND,
    )
    payload = cast(dict[str, JsonValue], effect.effect_payload)
    assert effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
    assert payload["maneuver"] == army_rule.STAR_ENGINES_MANEUVER
    roll = RandomCharacteristicRoll.from_payload(
        cast(RandomCharacteristicRollPayload, payload["movement_bonus_roll"])
    )
    assert roll.roll_state.original_result.spec.expression.canonical() == "D6+1"
    bonus = payload["movement_characteristic_bonus_inches"]
    assert type(bonus) is int
    assert 2 <= bonus <= 7
    assert roll.value == bonus
    assert "movement_bonus_inches" not in payload
    assert (
        len(
            _persisting_effects_for_unit_by_kind(
                state, _AELDARI_UNIT_ID, army_rule.BATTLE_FOCUS_TOKEN_SPENT_EFFECT_KIND
            )
        )
        == 1
    )

    too_far = submit_movement_proposal(
        lifecycle,
        request=proposal,
        result_id="star-engines:too-far",
        unit_instance_id=_AELDARI_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle, unit_instance_id=_AELDARI_UNIT_ID, dx=10.25 + bonus
        ),
    )
    assert isinstance(too_far.payload, dict)
    assert too_far.payload["violation_code"] == "movement_distance_exceeded"
    session = session.fork()
    lifecycle = session.lifecycle
    state = _state(lifecycle)
    retry = lifecycle.pending_decision_request()
    assert retry is not None
    assert retry.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    assert retry.request_id == too_far.payload["next_request_id"]
    assert retry.request_id != proposal.request_id
    assert state.battlefield_state is not None
    (before,) = state.battlefield_state.unit_placement_by_id(_AELDARI_UNIT_ID).model_placements
    move = submit_movement_proposal(
        lifecycle,
        request=retry,
        result_id="star-engines:within-budget",
        unit_instance_id=_AELDARI_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle, unit_instance_id=_AELDARI_UNIT_ID, dx=10.0 + bonus
        ),
    )
    _decline_stratagem_window_if_present(lifecycle, move, result_id="star-engines:finish-move")
    assert state.battlefield_state is not None
    (after,) = state.battlefield_state.unit_placement_by_id(_AELDARI_UNIT_ID).model_placements
    assert after.pose.position.x - before.pose.position.x == 10.0 + bonus
    assert (
        len(
            [
                event
                for event in lifecycle.decision_controller.event_log.records
                if event.event_type == "random_characteristic_rolled"
                and isinstance(event.payload, dict)
                and event.payload["scope_id"] == roll.scope_id
            ]
        )
        == 1
    )
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id="star-engines:normal-move")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED


@pytest.mark.parametrize("use_normal_move", [False, True])
def test_december_star_engines_decline_and_advance_do_not_spend_focus(
    use_normal_move: bool,
) -> None:
    lifecycle, status = _advance_to_movement_unit_selection(_aeldari_config())
    action = _select_aeldari_vehicle_for_movement(lifecycle, status)
    move_kind = (
        MovementPhaseActionKind.NORMAL_MOVE if use_normal_move else MovementPhaseActionKind.ADVANCE
    )
    choice = _decision_request(
        lifecycle.submit_decision(
            DecisionResult.for_request(
                result_id="star-engines:select-move",
                request=action,
                selected_option_id=move_kind.value,
            )
        )
    )
    assert choice.decision_type == SELECT_MOVEMENT_ACTION_GRANT_DECISION_TYPE
    assert (army_rule.STAR_ENGINES_HOOK_ID in {option.option_id for option in choice.options}) == (
        use_normal_move
    )
    if not use_normal_move:
        with pytest.raises(DecisionError):
            lifecycle.submit_decision(
                DecisionResult(
                    result_id="star-engines:invalid-advance",
                    request_id=choice.request_id,
                    decision_type=choice.decision_type,
                    actor_id=choice.actor_id,
                    selected_option_id=army_rule.STAR_ENGINES_HOOK_ID,
                    payload={},
                )
            )
        assert lifecycle.pending_decision_request() == choice
    lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="star-engines:decline",
            request=choice,
            selected_option_id=DECLINE_MOVEMENT_ACTION_GRANT_OPTION_ID,
        )
    )
    assert not _persisting_effects_for_unit_by_kind(
        _state(lifecycle), _AELDARI_UNIT_ID, army_rule.BATTLE_FOCUS_TOKEN_SPENT_EFFECT_KIND
    )


@pytest.mark.parametrize("use_grant", [False, True])
def test_movement_grant_batch_restores_and_replays_through_the_session(use_grant: bool) -> None:
    from warhammer40k_core.adapters.event_stream import EventStreamCursor
    from warhammer40k_core.engine.replay import ReplayRunner, ReplayRunStatus
    from warhammer40k_core.engine.timing_batch_runtime import timing_batch_from_event

    session = LocalGameSession()
    lifecycle, status = _advance_to_movement_unit_selection(_aeldari_config(), session=session)
    action = _select_aeldari_vehicle_for_movement(lifecycle, status)
    status = session.submit_option(
        request_id=action.request_id,
        option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        result_id="grant-batch:normal",
    )
    request = _decision_request(status)
    assert request.decision_type == SELECT_MOVEMENT_ACTION_GRANT_DECISION_TYPE
    assert isinstance(request.payload, dict)
    assert request.payload["source_decision_result_id"] == "grant-batch:normal"
    participant_id = request.payload["timing_participant_id"]
    for player_id in ("player-a", "player-b"):
        assert session.view(viewer_player_id=player_id)["pending_decision"] is not None
        assert "timing_batch_transition" not in json.dumps(
            session.events_since(EventStreamCursor(), viewer_player_id=player_id)
        )
    session = session.fork()
    assert session.lifecycle.pending_decision_request() == request
    status = session.submit_option(
        request_id=request.request_id,
        option_id=army_rule.STAR_ENGINES_HOOK_ID
        if use_grant
        else DECLINE_MOVEMENT_ACTION_GRANT_OPTION_ID,
        result_id="grant-batch:answer",
    )
    assert _decision_request(status).decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    decisions = session.lifecycle.decision_controller
    assert (
        sum(
            event.event_type == "movement_action_grant_decision_resolved"
            and isinstance(event.payload, dict)
            and event.payload.get("timing_participant_id") == participant_id
            for event in decisions.event_log.records
        )
        == 1
    )
    batch = next(
        timing_batch_from_event(event)
        for event in reversed(decisions.event_log.records)
        if event.event_type == "timing_batch_transition"
    )
    assert batch.current_batch_complete
    assert participant_id in batch.completed_participant_ids
    replay = ReplayRunner.from_payload(
        session.replay_artifact(artifact_id=f"grant-batch:{use_grant}")
    ).run()
    assert replay.status is ReplayRunStatus.REPRODUCED


def test_aeldari_swift_as_the_wind_adds_two_inches_to_normal_move() -> None:
    config = _aeldari_config()
    lifecycle, movement_status = _advance_to_movement_unit_selection(config)
    action_request = _select_aeldari_vehicle_for_movement(lifecycle, movement_status)

    grant_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-swift-normal-action",
            request=action_request,
            selected_option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        )
    )
    grant_request = _decision_request(grant_status)
    assert grant_request.decision_type == SELECT_MOVEMENT_ACTION_GRANT_DECISION_TYPE
    assert {option.option_id for option in grant_request.options} == {
        DECLINE_MOVEMENT_ACTION_GRANT_OPTION_ID,
        army_rule.SWIFT_AS_THE_WIND_HOOK_ID,
        army_rule.FLITTING_SHADOWS_HOOK_ID,
        army_rule.STAR_ENGINES_HOOK_ID,
    }

    proposal_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-swift-selected",
            request=grant_request,
            selected_option_id=army_rule.SWIFT_AS_THE_WIND_HOOK_ID,
        )
    )
    proposal_request = _decision_request(proposal_status)
    assert proposal_request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE

    move_status = submit_movement_proposal(
        lifecycle,
        request=proposal_request,
        result_id="phase17g-aeldari-swift-move-proposal",
        unit_instance_id=_AELDARI_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=_AELDARI_UNIT_ID,
            dx=12.0,
        ),
    )
    _decline_stratagem_window_if_present(
        lifecycle,
        move_status,
        result_id="phase17g-aeldari-decline-after-swift",
    )

    state = _state(lifecycle)
    agile_effect = _single_persisting_effect_for_unit_by_kind(
        state,
        _AELDARI_UNIT_ID,
        army_rule.AGILE_MANOEUVRE_EFFECT_KIND,
    )
    payload = cast(dict[str, JsonValue], agile_effect.effect_payload)
    assert agile_effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
    assert payload["maneuver"] == army_rule.SWIFT_AS_THE_WIND_MANEUVER
    assert payload["movement_bonus_inches"] == 2


def test_aeldari_flitting_shadows_movement_blocks_fire_overwatch_until_end_of_turn() -> None:
    config = _aeldari_config()
    lifecycle, movement_status = _advance_to_movement_unit_selection(config)
    action_request = _select_aeldari_vehicle_for_movement(lifecycle, movement_status)

    grant_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-flitting-normal-action",
            request=action_request,
            selected_option_id=MovementPhaseActionKind.NORMAL_MOVE.value,
        )
    )
    grant_request = _decision_request(grant_status)
    proposal_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-flitting-selected",
            request=grant_request,
            selected_option_id=army_rule.FLITTING_SHADOWS_HOOK_ID,
        )
    )
    proposal_request = _decision_request(proposal_status)
    move_status = submit_movement_proposal(
        lifecycle,
        request=proposal_request,
        result_id="phase17g-aeldari-flitting-move-proposal",
        unit_instance_id=_AELDARI_UNIT_ID,
        movement_phase_action=MovementPhaseActionKind.NORMAL_MOVE,
        movement_mode=MovementMode.NORMAL,
        witness=straight_line_witness_for_unit(
            lifecycle,
            unit_instance_id=_AELDARI_UNIT_ID,
            dx=6.0,
        ),
    )
    _decline_stratagem_window_if_present(
        lifecycle,
        move_status,
        result_id="phase17g-aeldari-decline-after-flitting",
    )

    effect = _single_persisting_effect_for_unit_by_kind(
        _state(lifecycle),
        _AELDARI_UNIT_ID,
        army_rule.AGILE_MANOEUVRE_EFFECT_KIND,
    )
    payload = cast(dict[str, JsonValue], effect.effect_payload)
    assert effect.expiration.expiration_kind is EffectExpirationKind.END_TURN
    assert payload["maneuver"] == army_rule.FLITTING_SHADOWS_MANEUVER
    assert payload["fire_overwatch_forbidden"] is True


def test_aeldari_flitting_shadows_charge_declaration_grant_blocks_overwatch() -> None:
    charge_state = _prepared_aeldari_state_at_phase(BattlePhase.CHARGE)
    context = ChargeDeclarationContext(
        state=charge_state,
        player_id="player-a",
        battle_round=charge_state.battle_round,
        unit_instance_id=_AELDARI_UNIT_ID,
        selection_request_id="phase17g-aeldari-charge-select-request",
        selection_result_id="phase17g-aeldari-charge-select-result",
    )

    grant = army_rule.flitting_shadows_charge_declaration_grant(context)

    assert grant is not None
    assert grant.hook_id == army_rule.FLITTING_SHADOWS_HOOK_ID
    assert grant.unit_effect_expiration == "end_turn"
    payload = cast(dict[str, JsonValue], grant.unit_effect_payload)
    assert payload["maneuver"] == army_rule.FLITTING_SHADOWS_MANEUVER
    assert payload["fire_overwatch_forbidden"] is True


def test_sudden_strike_is_not_registered_at_fight_activation() -> None:
    assert army_rule.SUDDEN_STRIKE_HOOK_ID not in {
        binding.hook_id
        for binding in army_rule.runtime_contribution().fight_activation_ability_hook_bindings
    }


def test_uncharged_aeldari_fight_activation_cannot_buy_sudden_strike() -> None:
    config = _aeldari_config(
        aeldari_datasheet_id=_AELDARI_FIGHT_DATASHEET_ID,
        aeldari_model_profile_id="core-character-leader",
    )
    lifecycle, _units = fight_lifecycle(
        alpha_unit_ids=(_AELDARI_UNIT_SELECTION_ID,),
        enemy_unit_ids=(_ENEMY_UNIT_SELECTION_ID,),
        origins={
            _AELDARI_UNIT_SELECTION_ID: Pose.at(10.0, 20.0),
            _ENEMY_UNIT_SELECTION_ID: Pose.at(12.15, 20.0, facing_degrees=180.0),
        },
        game_id=config.game_id,
        config=config,
    )
    lifecycle = _rehydrate_lifecycle_with_empty_decisions(lifecycle)
    state = _state(lifecycle)
    bundle = _runtime_content_bundle(lifecycle)
    summary = bundle.to_summary_payload()

    assert army_rule.SUDDEN_STRIKE_HOOK_ID not in summary["fight_activation_ability_hook_ids"]

    activation_request = _decision_request(
        _drain_fight_movement_requests(
            lifecycle,
            lifecycle.advance_until_decision_or_terminal(),
        )
    )
    assert activation_request.decision_type == FIGHT_ACTIVATION_DECISION_TYPE

    ability_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-sudden-strike-activation",
            request=activation_request,
            selected_option_id=fight_activation_option_id(
                unit_instance_id=_AELDARI_UNIT_ID,
                fight_type=FightTypeKind.NORMAL,
            ),
        )
    )
    melee_request = _decision_request(ability_status)
    assert melee_request.decision_type == SUBMIT_MELEE_DECLARATION_DECISION_TYPE
    assert (
        _persisting_effects_for_unit_by_kind(
            state, _AELDARI_UNIT_ID, FIGHT_ACTIVATION_MOVEMENT_DISTANCE_EFFECT_KIND
        )
        == ()
    )
    for kind in (ProposalKind.PILE_IN, ProposalKind.CONSOLIDATE):
        assert (
            fight_movement_maximum_distance_inches(
                state=state, unit_instance_id=_AELDARI_UNIT_ID, proposal_kind=kind
            )
            == 3.0
        )


def test_retained_only_aeldari_keeps_pending_attacks_without_late_sudden_strike() -> None:
    config = _aeldari_config(
        aeldari_datasheet_id=_AELDARI_FIGHT_DATASHEET_ID,
        aeldari_model_profile_id="core-character-leader",
    )
    lifecycle, _units = fight_lifecycle(
        alpha_unit_ids=(_AELDARI_UNIT_SELECTION_ID,),
        enemy_unit_ids=(_ENEMY_UNIT_SELECTION_ID,),
        origins={
            _AELDARI_UNIT_SELECTION_ID: Pose.at(10.0, 20.0),
            _ENEMY_UNIT_SELECTION_ID: Pose.at(12.15, 20.0, facing_degrees=180.0),
        },
        game_id=config.game_id,
        config=config,
    )
    lifecycle = _rehydrate_lifecycle_with_empty_decisions(lifecycle)
    state = _state(lifecycle)
    fighter = unit_by_id(state=state, unit_instance_id=_AELDARI_UNIT_ID)
    model = fighter.own_models[0]
    battlefield = state.battlefield_state
    assert battlefield is not None
    retained_placement = battlefield.model_placement_by_id(model.model_instance_id)
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=fighter.unit_instance_id,
        model_instance_id=model.model_instance_id,
        damage=model.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    retain_destroyed_model_for_fixture(
        decisions=lifecycle.decision_controller,
        state=state,
        placement=retained_placement,
        effect_id="phase17g:aeldari:sudden-strike:retained-only",
        source_rule_id="phase17g:test:fight-on-death",
        source_phase=BattlePhaseKind.FIGHT,
    )

    activation_request = _decision_request(
        _drain_fight_movement_requests(
            lifecycle,
            lifecycle.advance_until_decision_or_terminal(),
        )
    )
    assert activation_request.decision_type == FIGHT_ACTIVATION_DECISION_TYPE
    melee_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-retained-only-activation",
            request=activation_request,
            selected_option_id=fight_activation_option_id(
                unit_instance_id=_AELDARI_UNIT_ID,
                fight_type=FightTypeKind.NORMAL,
            ),
        )
    )
    melee_status = _decline_stratagem_window_if_present(
        lifecycle,
        melee_status,
        result_id="phase17g-aeldari-retained-only-decline-stratagem",
    )
    melee_request = _decision_request(melee_status)

    assert melee_request.decision_type == SUBMIT_MELEE_DECLARATION_DECISION_TYPE
    proposal_request = MeleeDeclarationProposalRequest.from_decision_request(melee_request)
    assert {
        cast(str, cast(dict[str, JsonValue], row)["model_instance_id"])
        for row in proposal_request.available_weapons
    } == {model.model_instance_id}
    assert not any(
        event.event_type == "fight_activation_ability_requested"
        for event in lifecycle.decision_controller.event_log.records
    )


def test_mixed_aeldari_retained_model_keeps_attacks_without_late_sudden_strike() -> None:
    config = _aeldari_config(
        aeldari_datasheet_id=_AELDARI_FIGHT_SQUAD_DATASHEET_ID,
        aeldari_model_profile_id="core-intercessor-like",
        aeldari_model_count=5,
    )
    lifecycle, _units = fight_lifecycle(
        alpha_unit_ids=(_AELDARI_UNIT_SELECTION_ID,),
        enemy_unit_ids=(_ENEMY_UNIT_SELECTION_ID,),
        origins={
            _AELDARI_UNIT_SELECTION_ID: Pose.at(10.0, 20.0),
            _ENEMY_UNIT_SELECTION_ID: Pose.at(12.15, 20.0, facing_degrees=180.0),
        },
        game_id=config.game_id,
        config=config,
    )
    lifecycle = _rehydrate_lifecycle_with_empty_decisions(lifecycle)
    state = _state(lifecycle)
    _place_unit_poses(
        state,
        unit_instance_id=_AELDARI_UNIT_ID,
        poses=_unit_line_poses(x=10.0, y=20.0),
    )
    _place_unit_poses(
        state,
        unit_instance_id=_ENEMY_UNIT_ID,
        poses=_unit_line_poses(x=12.15, y=20.0),
    )
    fighter = unit_by_id(state=state, unit_instance_id=_AELDARI_UNIT_ID)
    destroyed_model = fighter.own_models[-1]
    battlefield = state.battlefield_state
    assert battlefield is not None
    retained_placement = battlefield.model_placement_by_id(destroyed_model.model_instance_id)
    apply_damage_to_model(
        state=state,
        target_unit_instance_id=fighter.unit_instance_id,
        model_instance_id=destroyed_model.model_instance_id,
        damage=destroyed_model.current_wounds,
        damage_kind=DamageKind.NORMAL,
    )
    retain_destroyed_model_for_fixture(
        decisions=lifecycle.decision_controller,
        state=state,
        placement=retained_placement,
        effect_id="phase17g:aeldari:sudden-strike:mixed",
        source_rule_id="phase17g:test:fight-on-death",
        source_phase=BattlePhaseKind.FIGHT,
    )

    activation_request = _decision_request(
        _drain_fight_movement_requests(
            lifecycle,
            lifecycle.advance_until_decision_or_terminal(),
        )
    )
    ability_status = lifecycle.submit_decision(
        DecisionResult.for_request(
            result_id="phase17g-aeldari-mixed-activation",
            request=activation_request,
            selected_option_id=fight_activation_option_id(
                unit_instance_id=_AELDARI_UNIT_ID,
                fight_type=FightTypeKind.NORMAL,
            ),
        )
    )

    melee_request = _decision_request(ability_status)
    assert melee_request.decision_type == SUBMIT_MELEE_DECLARATION_DECISION_TYPE
    proposal = MeleeDeclarationProposalRequest.from_decision_request(melee_request)
    assert destroyed_model.model_instance_id in {
        cast(str, cast(dict[str, JsonValue], row)["model_instance_id"])
        for row in proposal.available_weapons
    }


def test_opportunity_seized_requires_living_unit_but_measures_retained_physical_base() -> None:
    def grants_for_state(*, destroy_all: bool) -> tuple[MovementEndSurgeGrant, ...]:
        config = _aeldari_config(aspect_shrine_token_count=1)
        lifecycle, _movement_status = _advance_to_movement_unit_selection(config)
        state = _state(lifecycle)
        friendly_poses = (
            Pose.at(20.0, 20.0),
            Pose.at(40.0, 20.0),
            Pose.at(40.0, 22.0),
            Pose.at(40.0, 24.0),
            Pose.at(40.0, 26.0),
        )
        _place_unit_poses(
            state,
            unit_instance_id=_AELDARI_UNIT_ID,
            poses=friendly_poses,
        )
        enemy_start_poses = _unit_line_poses(x=22.0, y=20.0)
        enemy_end_poses = _unit_line_poses(x=34.0, y=20.0)
        _place_unit_poses(state, unit_instance_id=_ENEMY_UNIT_ID, poses=enemy_end_poses)
        transition_batch = _displacement_batch_for_unit(
            state=state,
            unit_instance_id=_ENEMY_UNIT_ID,
            start_poses=enemy_start_poses,
            end_poses=enemy_end_poses,
        )
        friendly_unit = unit_by_id(state=state, unit_instance_id=_AELDARI_UNIT_ID)
        battlefield = state.battlefield_state
        assert battlefield is not None
        retained_model = friendly_unit.own_models[0]
        retained_placement = battlefield.model_placement_by_id(retained_model.model_instance_id)
        models_to_destroy = friendly_unit.own_models if destroy_all else (retained_model,)
        for model in models_to_destroy:
            apply_damage_to_model(
                state=state,
                target_unit_instance_id=friendly_unit.unit_instance_id,
                model_instance_id=model.model_instance_id,
                damage=model.current_wounds,
                damage_kind=DamageKind.NORMAL,
            )
        retain_destroyed_model_for_fixture(
            decisions=lifecycle.decision_controller,
            state=state,
            placement=retained_placement,
            effect_id=(
                "phase17g:aeldari:opportunity-seized:retained-only"
                if destroy_all
                else "phase17g:aeldari:opportunity-seized:mixed"
            ),
            source_rule_id="phase17g:test:fight-on-death",
            source_phase=BattlePhaseKind.MOVEMENT,
        )
        return army_rule.opportunity_seized_surge_grants(
            MovementEndSurgeContext(
                state=state,
                ruleset_descriptor=config.ruleset_descriptor,
                triggering_unit_instance_id=_ENEMY_UNIT_ID,
                triggering_player_id="player-b",
                reacting_player_id="player-a",
                trigger_event_id=(
                    "phase17g-aeldari-retained-only-fall-back"
                    if destroy_all
                    else "phase17g-aeldari-mixed-fall-back"
                ),
                movement_phase_action=MovementPhaseActionKind.FALL_BACK.value,
                trigger_event_payload={
                    "transition_batch": cast(JsonValue, transition_batch.to_payload())
                },
            )
        )

    assert grants_for_state(destroy_all=True) == ()
    mixed_grants = grants_for_state(destroy_all=False)
    assert len(mixed_grants) == 1
    assert mixed_grants[0].unit_instance_id == _AELDARI_UNIT_ID
