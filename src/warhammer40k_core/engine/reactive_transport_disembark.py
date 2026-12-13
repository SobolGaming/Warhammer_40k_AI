"""Source-bound placement reaction for transports that permit enemy-turn disembark."""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.descriptor_hash import canonical_payload_sha256
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldScenario,
    geometry_model_for_placement,
)
from warhammer40k_core.engine.decision_request import DecisionOption, DecisionRequest
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.movement_proposals import (
    PLACEMENT_PROPOSAL_DECISION_TYPE,
    MovementProposalRequest,
    PlacementProposalPayload,
    PlacementProposalPayloadPayload,
    ProposalKind,
)
from warhammer40k_core.engine.paid_transport_disembark import (
    paid_disembark_profile,
    request_paid_disembark_surge,
)
from warhammer40k_core.engine.phase import (
    BattlePhase,
    GameLifecycleError,
    GameLifecycleStage,
    LifecycleStatus,
)
from warhammer40k_core.engine.phases.movement_rules_unit_disembark import (
    REACTIVE_DISEMBARK_AUTHORITY_KEY as _AUTHORITY,
)
from warhammer40k_core.engine.phases.movement_rules_unit_disembark import (
    RulesUnitCombatDisembarkResolution,
    RulesUnitDisembarkResolution,
    RulesUnitDisembarkSelection,
    apply_rules_unit_combat_disembark_to_state,
    apply_rules_unit_disembark_to_battlefield,
    resolve_rules_unit_combat_disembark,
    resolve_rules_unit_disembark,
    validate_rules_unit_combat_disembark,
)
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.sequencing import SequencingParticipant, SequencingRequirement
from warhammer40k_core.engine.timing_rule_candidates import TimingRuleCandidate
from warhammer40k_core.engine.transport_cargo_membership import transport_cargo_for_phase
from warhammer40k_core.engine.transport_disembark_state import (
    TransportRestrictionOverride,
    TransportRestrictionOverrideKind,
)
from warhammer40k_core.engine.transport_reaction_policy import TransportReaction, transport_reaction
from warhammer40k_core.engine.transports import (
    DisembarkModeKind,
    TransportCargoState,
    TransportMovementStatus,
)
from warhammer40k_core.engine.unit_move_completed_hooks import is_active_player_movement
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagems import StratagemEligibilityContext, StratagemUseRecord
    from warhammer40k_core.engine.unit_move_completed_hooks import UnitMoveCompletedContext
    from warhammer40k_core.geometry.volume import Model


SELECT_REACTIVE_DISEMBARK_DECISION_TYPE = "select_reactive_transport_disembark"
SELECT_REACTIVE_DISEMBARK = SELECT_REACTIVE_DISEMBARK_DECISION_TYPE
DECLINE_REACTIVE_DISEMBARK = "decline_reactive_transport_disembark"
_OPENED = "reactive_transport_disembark_opened"
_DISEMBARK_MODES = (DisembarkModeKind.TACTICAL_DISEMBARK, DisembarkModeKind.COMBAT_DISEMBARK)


def reactive_disembark_candidates(
    context: UnitMoveCompletedContext,
) -> tuple[TimingRuleCandidate, ...]:
    state, decisions = context.state, context.decisions
    if (
        decisions is None
        or context.completed_phase is not BattlePhase.MOVEMENT
        or not is_active_player_movement(state, context.triggering_player_id)
    ):
        return ()
    enemy = rules_unit_view_by_id(state=state, unit_instance_id=context.triggering_unit_instance_id)
    candidates: list[TimingRuleCandidate] = []
    for cargo in tuple(state.transport_cargo_states):
        if cargo.player_id == context.triggering_player_id or not cargo.embarked_unit_instance_ids:
            continue
        transport = rules_unit_view_by_id(
            state=state, unit_instance_id=cargo.transport_unit_instance_id
        )
        policy = transport_reaction(transport)
        if policy is None or context.movement_action not in policy.actions:
            continue
        identity = _authority_payload(
            state, cargo.transport_unit_instance_id, context.trigger_event_id
        )
        if any(
            event.event_type == _OPENED and event.payload == identity
            for event in decisions.event_log.records
        ):
            continue
        origins = _placed_models(state, transport)
        if not origins:
            continue
        targets = _placed_models(state, enemy)
        if not any(
            DistanceMeasurementContext.from_models(origin, target).closest_distance_inches()
            <= policy.distance_inches
            for origin in origins
            for target in targets
        ):
            continue
        candidates.append(
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=f"reactive-disembark:{canonical_payload_sha256(identity)}",
                    player_id=cargo.player_id,
                    source_rule_id=policy.source_id,
                    requirement=SequencingRequirement.OPTIONAL,
                    payload=identity,
                ),
                activate=partial(_open, state, decisions, cargo, context.trigger_event_id),
            )
        )
    return tuple(candidates)


def _placed_models(state: GameState, unit: RulesUnitView) -> tuple[Model, ...]:
    board = state.battlefield_state
    if board is None:
        return ()
    return tuple(
        geometry_model_for_placement(model=model, placement=placement)
        for model in unit.alive_models()
        if (placement := board.model_placement_or_none(model.model_instance_id)) is not None
    )


def _required_reaction(state: GameState, transport_id: str) -> TransportReaction:
    policy = transport_reaction(rules_unit_view_by_id(state=state, unit_instance_id=transport_id))
    if policy is None:
        raise GameLifecycleError("Missing admitted transport reaction.")
    return policy


def _placement_policy(
    state: GameState, cargo: TransportCargoState, paid_use: StratagemUseRecord | None
) -> tuple[tuple[DisembarkModeKind, ...], tuple[TransportRestrictionOverride, ...]]:
    if paid_use is not None:
        profile = paid_disembark_profile(paid_use.effect_payload)
        if profile is None:
            raise GameLifecycleError("Missing paid Disembark authority.")
        return (
            _DISEMBARK_MODES
            if profile.surge_bonus_inches is not None
            else (DisembarkModeKind.TACTICAL_DISEMBARK,),
            profile.placement_overrides(paid_use.source_id),
        )
    policy = _required_reaction(state, cargo.transport_unit_instance_id)
    if policy.modes == (DisembarkModeKind.RAPID_DISEMBARK,):
        return policy.modes, (
            TransportRestrictionOverride(
                override_kind=TransportRestrictionOverrideKind.ALLOW_REACTIVE_RAPID,
                source_rule_id=policy.source_id,
            ),
        )
    return policy.modes, ()


def _authority_payload(
    state: GameState,
    transport_id: str,
    trigger_event_id: str,
    paid_use: StratagemUseRecord | None = None,
) -> dict[str, JsonValue]:
    if paid_use is not None:
        return {
            "transport_unit_instance_id": transport_id,
            "trigger_event_id": trigger_event_id,
            "source_rule_id": paid_use.source_id,
            "stratagem_use_id": paid_use.use_id,
            "phase": paid_use.phase.value,
        }
    return {
        "transport_unit_instance_id": transport_id,
        "trigger_event_id": trigger_event_id,
        "source_rule_id": _required_reaction(state, transport_id).source_id,
    }


def _open(
    state: GameState,
    decisions: DecisionController,
    cargo: TransportCargoState,
    trigger_event_id: str,
    paid_use: StratagemUseRecord | None = None,
) -> LifecycleStatus:
    decisions.event_log.append(
        _OPENED,
        _authority_payload(state, cargo.transport_unit_instance_id, trigger_event_id, paid_use),
    )
    status = _offer(state, decisions, cargo, trigger_event_id, paid_use)
    if status is None:
        raise GameLifecycleError("Reactive disembark opened without eligible cargo.")
    return status


def eligible_reactive_cargo(
    state: GameState,
    cargo: TransportCargoState,
    keyword: str | None = None,
    *,
    require_phase_start: bool = False,
) -> dict[str, RulesUnitView]:
    from warhammer40k_core.engine.stratagems_generic_metadata import unit_has_keyword
    from warhammer40k_core.engine.transport_cargo_membership import (
        rules_unit_retains_phase_start_cargo,
    )

    return {
        view.unit_instance_id: view
        for component_id in cargo.embarked_unit_instance_ids
        if (
            view := rules_unit_view_by_id(state=state, unit_instance_id=component_id)
        ).alive_models()
        and {component.unit.unit_instance_id for component in view.living_components}.issubset(
            cargo.embarked_unit_instance_ids
        )
        and (keyword is None or unit_has_keyword(view, keyword))
        and (
            not require_phase_start
            or rules_unit_retains_phase_start_cargo(cargo=cargo, rules_unit=view)
        )
    }


def _paid_cargo(
    state: GameState, cargo: TransportCargoState, use: StratagemUseRecord | None
) -> TransportCargoState:
    if use is None:
        return transport_cargo_for_phase(
            state=state,
            cargo=cargo,
            phase=BattlePhase.MOVEMENT,
            active_player_id=state.active_player_id,
            battle_round=state.battle_round,
        )
    return transport_cargo_for_phase(
        state=state,
        cargo=cargo,
        phase=use.phase,
        active_player_id=use.active_player_id,
        battle_round=use.battle_round,
    )


def _paid_phase_resolution(
    placement: RulesUnitDisembarkResolution,
    cargo: TransportCargoState,
    paid_use: StratagemUseRecord | None,
) -> RulesUnitDisembarkResolution:
    updated = placement.updated_cargo_state
    transition = placement.transition_batch
    if paid_use is None or paid_use.phase is not BattlePhase.SHOOTING:
        return placement
    if updated is None or transition is None:
        return placement
    return replace(
        placement,
        updated_cargo_state=replace(
            cargo, embarked_unit_instance_ids=updated.embarked_unit_instance_ids
        ),
        transition_batch=replace(
            transition,
            placements=tuple(
                replace(row, source_phase=paid_use.phase.value, source_step="source_disembark")
                for row in transition.placements
            ),
        ),
    )


def request_paid_transport_disembark(
    *,
    state: GameState,
    decisions: DecisionController,
    context: StratagemEligibilityContext,
    use: StratagemUseRecord,
) -> None:
    transport_id = use.target_binding.target_unit_instance_id
    cargo = (
        None if transport_id is None else state.transport_cargo_state_for_transport(transport_id)
    )
    if cargo is None or cargo.player_id != use.player_id:
        raise GameLifecycleError("Paid Disembark requires the selected Transport cargo.")
    _open(state, decisions, cargo, _paid_trigger_event_id(context, use), use)


def _paid_trigger_event_id(context: StratagemEligibilityContext, use: StratagemUseRecord) -> str:
    if use.phase is BattlePhase.MOVEMENT and use.active_player_id == use.player_id:
        return use.use_id
    payload = context.trigger_payload
    if (
        use.phase is BattlePhase.SHOOTING
        and use.active_player_id != use.player_id
        and isinstance(payload, dict)
        and type(completion_id := payload.get("attack_sequence_completed_event_id")) is str
    ):
        return completion_id
    raise GameLifecycleError("Paid Disembark lacks its source timing occurrence.")


def _offer(
    state: GameState,
    decisions: DecisionController,
    cargo: TransportCargoState,
    trigger_event_id: str,
    paid_use: StratagemUseRecord | None = None,
) -> LifecycleStatus | None:
    profile = None if paid_use is None else paid_disembark_profile(paid_use.effect_payload)
    eligible_cargo = _paid_cargo(state, cargo, paid_use)
    units = eligible_reactive_cargo(
        state,
        eligible_cargo,
        None if profile is None else profile.cargo_keyword,
        require_phase_start=paid_use is not None,
    )
    if not units:
        return None
    request = DecisionRequest(
        request_id=state.next_decision_request_id(),
        decision_type=SELECT_REACTIVE_DISEMBARK,
        actor_id=cargo.player_id,
        payload=_authority_payload(
            state, cargo.transport_unit_instance_id, trigger_event_id, paid_use
        ),
        options=(
            DecisionOption(DECLINE_REACTIVE_DISEMBARK, "Keep the passengers embarked"),
            *(
                DecisionOption(unit_id, view.components[0].unit.name)
                for unit_id, view in sorted(units.items())
            ),
        ),
    )
    decisions.request_decision(request)
    return _waiting(request, BattlePhase.MOVEMENT if paid_use is None else paid_use.phase)


def _waiting(
    request: DecisionRequest, phase: BattlePhase = BattlePhase.MOVEMENT
) -> LifecycleStatus:
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload={"phase": phase.value, "phase_body_status": _AUTHORITY},
    )


def is_reactive_disembark_request(request: DecisionRequest) -> bool:
    if request.decision_type == SELECT_REACTIVE_DISEMBARK:
        return True
    if request.decision_type != PLACEMENT_PROPOSAL_DECISION_TYPE or not isinstance(
        request.payload, dict
    ):
        return False
    proposal = request.payload.get("proposal_request")
    return (
        isinstance(proposal, dict)
        and isinstance(context := proposal.get("context"), dict)
        and _AUTHORITY in context
    )


def _authorized_cargo(
    state: GameState, decisions: DecisionController, request: DecisionRequest, payload: JsonValue
) -> tuple[TransportCargoState, str, StratagemUseRecord | None]:
    from warhammer40k_core.engine.stratagem_use_history_authority import (
        FiniteStratagemUseHistoryAuthority,
        validate_stratagem_use_history,
    )

    if (
        not isinstance(payload, dict)
        or type(transport_id := payload.get("transport_unit_instance_id")) is not str
        or type(trigger_event_id := payload.get("trigger_event_id")) is not str
    ):
        raise GameLifecycleError("Reactive disembark requires a recorded permission.")
    openings = tuple(
        index
        for index, event in enumerate(decisions.event_log.records)
        if event.event_type == _OPENED and event.payload == payload
    )
    if len(openings) != 1:
        raise GameLifecycleError("Reactive disembark requires one recorded opening.")
    cargo = state.transport_cargo_state_for_transport(transport_id)
    if cargo is None or cargo.player_id != request.actor_id:
        raise GameLifecycleError("Reactive disembark transport owner or cargo drift.")
    if "stratagem_use_id" not in payload:
        if (
            payload != _authority_payload(state, transport_id, trigger_event_id)
            or state.current_battle_phase is not BattlePhase.MOVEMENT
            or request.actor_id == state.active_player_id
        ):
            raise GameLifecycleError("Reactive disembark requires opponent Movement authority.")
        return cargo, trigger_event_id, None
    matches = tuple(
        use for use in state.stratagem_use_records if use.use_id == payload["stratagem_use_id"]
    )
    if len(matches) != 1:
        raise GameLifecycleError("Paid Disembark lacks its unique Stratagem use.")
    (use,) = matches
    if (
        payload != _authority_payload(state, transport_id, trigger_event_id, use)
        or use.target_binding.target_unit_instance_id != transport_id
        or use.player_id != request.actor_id
        or use.active_player_id != state.active_player_id
        or use.battle_round != state.battle_round
        or use.phase is not state.current_battle_phase
        or not use.effects_resolved
        or paid_disembark_profile(use.effect_payload) is None
    ):
        raise GameLifecycleError("Paid Disembark permission escaped its source.")
    history = validate_stratagem_use_history(
        state=state,
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        use_record=use,
        mutation_index=openings[0],
    )
    if not isinstance(history, FiniteStratagemUseHistoryAuthority) or (
        _paid_trigger_event_id(history.context, use) != trigger_event_id
    ):
        raise GameLifecycleError("Paid Disembark lost its native timing context.")
    return cargo, trigger_event_id, use


def validate_pending_reactive_disembark(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> None:
    """A replay can start at either pending request, before any tail is verified."""
    authority = request.payload
    if request.decision_type != SELECT_REACTIVE_DISEMBARK:
        offer = MovementProposalRequest.from_decision_request_payload(request.payload)
        authority = (offer.context or {}).get(_AUTHORITY)
    _authorized_cargo(state, decisions, request, authority)


def validate_reactive_disembark_placement(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    if request.decision_type == SELECT_REACTIVE_DISEMBARK:
        return None
    try:
        resolution, _ = _resolve_placement(state, decisions, request, result)
    except (TypeError, ValueError, KeyError) as exc:
        return LifecycleStatus.invalid(stage=GameLifecycleStage.BATTLE, message=str(exc))
    if not resolution.is_valid:
        return LifecycleStatus.invalid(
            stage=GameLifecycleStage.BATTLE,
            message="Reactive disembark placement is illegal.",
            payload=resolution.to_payload(),
        )
    return None


def _resolve_placement(
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
    *,
    dice_manager: DiceRollManager | None = None,
) -> tuple[RulesUnitDisembarkResolution, RulesUnitCombatDisembarkResolution | None]:
    offer = MovementProposalRequest.from_decision_request_payload(request.payload)
    cargo, _, paid_use = _authorized_cargo(
        state, decisions, request, (offer.context or {}).get(_AUTHORITY)
    )
    modes, overrides = _placement_policy(state, cargo, paid_use)
    if not offer.spatial_context_validation(
        current_spatial_context_hash=state.physical_proposal_context_hash()
    ).is_valid:
        raise GameLifecycleError("Reactive disembark placement context changed.")
    if not isinstance(result.payload, dict):
        raise GameLifecycleError("Reactive disembark placement requires a proposal payload.")
    proposal = PlacementProposalPayload.from_payload(
        cast(PlacementProposalPayloadPayload, result.payload)
    )
    if (
        not proposal.validation_result_for_request(offer).is_valid
        or proposal.transport_unit_instance_id != cargo.transport_unit_instance_id
        or proposal.disembark_mode not in modes
        or proposal.transport_movement_status is not TransportMovementStatus.NOT_MOVED
        or proposal.restriction_overrides != overrides
    ):
        raise GameLifecycleError("Reactive disembark requires an allowed placement mode.")
    assert proposal.disembark_mode is not None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=offer.unit_instance_id)
    board = state.battlefield_state
    if board is None:
        raise GameLifecycleError("Reactive disembark requires placed transport.")
    scenario = BattlefieldScenario(armies=tuple(state.army_definitions), battlefield_state=board)
    ruleset = state.runtime_ruleset_descriptor()
    transport = board.unit_placement_by_id(cargo.transport_unit_instance_id)
    markers = (
        ()
        if state.mission_setup is None
        else tuple(marker.to_objective_marker() for marker in state.mission_setup.objective_markers)
    )
    selection = RulesUnitDisembarkSelection(
        player_id=cargo.player_id,
        battle_round=state.battle_round,
        unit_instance_id=offer.unit_instance_id,
        transport_unit_instance_id=cargo.transport_unit_instance_id,
        attempted_placement=proposal.resolved_rules_unit_placement(),
        disembark_mode=proposal.disembark_mode,
        transport_movement_status=TransportMovementStatus.NOT_MOVED,
        restriction_overrides=overrides,
    )
    phase_cargo = _paid_cargo(state, cargo, paid_use)
    if selection.disembark_mode is DisembarkModeKind.COMBAT_DISEMBARK:
        if dice_manager is None:
            placement, _ = validate_rules_unit_combat_disembark(
                scenario=scenario,
                ruleset_descriptor=ruleset,
                cargo_state=phase_cargo,
                selection=selection,
                rules_unit=unit,
                transport_placement=transport,
                objective_markers=markers,
            )
            return placement, None
        combat = resolve_rules_unit_combat_disembark(
            scenario=scenario,
            ruleset_descriptor=ruleset,
            cargo_state=phase_cargo,
            selection=selection,
            rules_unit=unit,
            transport_placement=transport,
            objective_markers=markers,
            dice_manager=dice_manager,
        )
        combat = replace(
            combat, placement=_paid_phase_resolution(combat.placement, cargo, paid_use)
        )
        return combat.placement, combat
    placement = resolve_rules_unit_disembark(
        scenario=scenario,
        ruleset_descriptor=ruleset,
        cargo_state=phase_cargo,
        selection=selection,
        rules_unit=unit,
        transport_placement=transport,
        turn_player_id=cargo.player_id,
        objective_markers=markers,
    )
    return _paid_phase_resolution(placement, cargo, paid_use), None


def apply_reactive_disembark_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    if request.decision_type == SELECT_REACTIVE_DISEMBARK:
        cargo, trigger_id, paid_use = _authorized_cargo(state, decisions, request, request.payload)
        profile = None if paid_use is None else paid_disembark_profile(paid_use.effect_payload)
        phase = BattlePhase.MOVEMENT if paid_use is None else paid_use.phase
        selection = result.selected_option_id
        if selection == DECLINE_REACTIVE_DISEMBARK:
            return None
        eligible_cargo = _paid_cargo(state, cargo, paid_use)
        units = eligible_reactive_cargo(
            state,
            eligible_cargo,
            None if profile is None else profile.cargo_keyword,
            require_phase_start=paid_use is not None,
        )
        unit = units.get(selection)
        if unit is None:
            raise GameLifecycleError("Reactive Disembark passenger is no longer eligible.")
        modes, overrides = _placement_policy(state, cargo, paid_use)
        offer = MovementProposalRequest(
            request_id=state.next_decision_request_id(),
            decision_type=PLACEMENT_PROPOSAL_DECISION_TYPE,
            actor_id=cargo.player_id,
            game_id=state.game_id,
            battle_round=state.battle_round,
            phase=phase.value,
            unit_instance_id=unit.unit_instance_id,
            proposal_kind=ProposalKind.DISEMBARK,
            source_decision_request_id=request.request_id,
            source_decision_result_id=result.result_id,
            spatial_context_hash=state.physical_proposal_context_hash(),
            placement_kinds=(BattlefieldPlacementKind.DISEMBARK,),
            context={
                _AUTHORITY: _authority_payload(
                    state, cargo.transport_unit_instance_id, trigger_id, paid_use
                ),
                "transport_unit_instance_id": cargo.transport_unit_instance_id,
                "component_unit_instance_ids": validate_json_value(
                    [component.unit.unit_instance_id for component in unit.living_components]
                ),
                "model_instance_ids": validate_json_value(
                    sorted(model.model_instance_id for model in unit.alive_models())
                ),
                "disembark_mode": modes[0].value,
                "allowed_disembark_modes": [mode.value for mode in modes],
                "transport_movement_status": TransportMovementStatus.NOT_MOVED.value,
                "restriction_overrides": [
                    validate_json_value(override.to_payload()) for override in overrides
                ],
            },
        )
        proposal = offer.to_decision_request()
        decisions.request_decision(proposal)
        return _waiting(proposal, phase)

    dice_manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    resolution, combat = _resolve_placement(
        state, decisions, request, result, dice_manager=dice_manager
    )
    offer = MovementProposalRequest.from_decision_request_payload(request.payload)
    authority = cast(dict[str, JsonValue], (offer.context or {})[_AUTHORITY])
    _, trigger_id, paid_use = _authorized_cargo(state, decisions, request, authority)
    phase = BattlePhase.MOVEMENT if paid_use is None else paid_use.phase
    if combat is not None:
        pending = apply_rules_unit_combat_disembark_to_state(
            state=state,
            decisions=decisions,
            combat_disembark=combat,
            result=result,
            dice_manager=dice_manager,
            reaction_authority=authority,
        )
        if pending is not None:
            return _waiting(pending, phase)
        return continue_reactive_disembark(
            state=state, decisions=decisions, request=request, authority=authority
        )

    board = state.battlefield_state
    owner = state.active_player_id
    if (
        not resolution.is_valid
        or resolution.disembarked_unit_state is None
        or resolution.updated_cargo_state is None
        or resolution.transition_batch is None
        or board is None
        or owner is None
    ):
        raise GameLifecycleError(
            "Reactive disembark requires its validated placement and live turn."
        )
    disembarked = replace(
        resolution.disembarked_unit_state,
        turn_player_id=owner,
        can_move_further=paid_use is not None
        and owner == resolution.selection.player_id
        and resolution.disembarked_unit_state.can_move_further,
    )
    state.replace_battlefield_state(
        apply_rules_unit_disembark_to_battlefield(battlefield_state=board, disembark=resolution)
    )
    state.replace_transport_cargo_state(resolution.updated_cargo_state)
    state.record_disembarked_unit_state(disembarked)
    from warhammer40k_core.engine.move_completion_triggers import record_move_completion_event
    from warhammer40k_core.engine.physical_engagement import (
        current_physically_engaged_enemy_rules_unit_ids,
    )

    event = record_move_completion_event(
        state=state,
        decisions=decisions,
        event_type="unit_disembarked",
        payload={
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": owner,
            "phase": phase.value,
            "unit_instance_id": offer.unit_instance_id,
            "transport_unit_instance_id": resolution.selection.transport_unit_instance_id,
            "disembark_mode": resolution.selection.disembark_mode.value,
            "transport_movement_status": resolution.selection.transport_movement_status.value,
            "restriction_overrides": [
                validate_json_value(override.to_payload())
                for override in resolution.selection.restriction_overrides
            ],
            "start_engaged_enemy_unit_instance_ids": [],
            "post_engaged_enemy_unit_instance_ids": (
                []
                if paid_use is None
                else list(
                    current_physically_engaged_enemy_rules_unit_ids(
                        state=state, unit_instance_id=offer.unit_instance_id
                    )
                )
            ),
            "request_id": result.request_id,
            "result_id": result.result_id,
            "phase_body_status": "unit_disembarked",
            "source_rule_id": authority["source_rule_id"],
            "trigger_event_id": trigger_id,
            **({} if paid_use is None else {"stratagem_use_id": paid_use.use_id}),
            "updated_cargo_state": validate_json_value(resolution.updated_cargo_state.to_payload()),
            "disembarked_unit_state": validate_json_value(disembarked.to_payload()),
            "transition_batch": validate_json_value(resolution.transition_batch.to_payload()),
        },
    )
    if paid_use is None:
        return _offer(state, decisions, resolution.updated_cargo_state, trigger_id)
    profile = paid_disembark_profile(paid_use.effect_payload)
    if profile is not None and profile.surge_bonus_inches is not None:
        request_paid_disembark_surge(
            state=state,
            decisions=decisions,
            use=paid_use,
            unit_id=offer.unit_instance_id,
            disembark_event_id=event.event_id,
            bonus_inches=profile.surge_bonus_inches,
        )
        pending_surge = decisions.queue.pending_requests
        if pending_surge:
            return _waiting(pending_surge[0], phase)
    return None


def continue_reactive_disembark(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    authority: JsonValue,
) -> LifecycleStatus | None:
    cargo, trigger_id, paid_use = _authorized_cargo(state, decisions, request, authority)
    # Paid Combat is one passenger. The normal Combat hazard completes the
    # Battle-shocked state before any source continuation can be considered.
    if paid_use is not None:
        return None
    return _offer(state, decisions, cargo, trigger_id)
