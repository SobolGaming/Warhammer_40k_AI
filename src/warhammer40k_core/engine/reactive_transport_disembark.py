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
from warhammer40k_core.engine.transports import (
    DisembarkModeKind,
    TransportCargoState,
    TransportMovementStatus,
)
from warhammer40k_core.engine.unit_move_completed_hooks import is_active_player_movement
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.game_state import GameState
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
        or context.movement_action not in source.MEET_ANY_CHALLENGE_TRIGGER_ACTIONS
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
        if not any(
            ability.source_id == source.MEET_ANY_CHALLENGE_SOURCE_ID
            for component in transport.components
            for ability in component.unit.datasheet_abilities
        ):
            continue
        identity = _authority_payload(cargo.transport_unit_instance_id, context.trigger_event_id)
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
            <= source.MEET_ANY_CHALLENGE_RANGE_INCHES
            for origin in origins
            for target in targets
        ):
            continue
        candidates.append(
            TimingRuleCandidate(
                participant=SequencingParticipant(
                    participant_id=f"reactive-disembark:{canonical_payload_sha256(identity)}",
                    player_id=cargo.player_id,
                    source_rule_id=source.MEET_ANY_CHALLENGE_SOURCE_ID,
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


def _authority_payload(transport_id: str, trigger_event_id: str) -> dict[str, JsonValue]:
    return {
        "transport_unit_instance_id": transport_id,
        "trigger_event_id": trigger_event_id,
        "source_rule_id": source.MEET_ANY_CHALLENGE_SOURCE_ID,
    }


def _open(
    state: GameState,
    decisions: DecisionController,
    cargo: TransportCargoState,
    trigger_event_id: str,
) -> LifecycleStatus:
    decisions.event_log.append(
        _OPENED, _authority_payload(cargo.transport_unit_instance_id, trigger_event_id)
    )
    status = _offer(state, decisions, cargo, trigger_event_id)
    if status is None:
        raise GameLifecycleError("Reactive disembark opened without eligible cargo.")
    return status


def _offer(
    state: GameState,
    decisions: DecisionController,
    cargo: TransportCargoState,
    trigger_event_id: str,
) -> LifecycleStatus | None:
    units = {
        view.unit_instance_id: view
        for component_id in cargo.embarked_unit_instance_ids
        if (
            view := rules_unit_view_by_id(state=state, unit_instance_id=component_id)
        ).alive_models()
        and {component.unit.unit_instance_id for component in view.living_components}.issubset(
            cargo.embarked_unit_instance_ids
        )
    }
    if not units:
        return None
    request = DecisionRequest(
        request_id=state.next_decision_request_id(),
        decision_type=SELECT_REACTIVE_DISEMBARK,
        actor_id=cargo.player_id,
        payload=_authority_payload(cargo.transport_unit_instance_id, trigger_event_id),
        options=(
            DecisionOption(DECLINE_REACTIVE_DISEMBARK, "Keep the passengers embarked"),
            *(
                DecisionOption(unit_id, view.components[0].unit.name)
                for unit_id, view in sorted(units.items())
            ),
        ),
    )
    decisions.request_decision(request)
    return _waiting(request)


def _waiting(request: DecisionRequest) -> LifecycleStatus:
    return LifecycleStatus.waiting_for_decision(
        stage=GameLifecycleStage.BATTLE,
        decision_request=request,
        payload={"phase": BattlePhase.MOVEMENT.value, "phase_body_status": _AUTHORITY},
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
) -> tuple[TransportCargoState, str]:
    if (
        not isinstance(payload, dict)
        or type(transport_id := payload.get("transport_unit_instance_id")) is not str
        or type(trigger_event_id := payload.get("trigger_event_id")) is not str
        or payload != _authority_payload(transport_id, trigger_event_id)
        or not any(
            event.event_type == _OPENED and event.payload == payload
            for event in decisions.event_log.records
        )
        or state.current_battle_phase is not BattlePhase.MOVEMENT
        or request.actor_id == state.active_player_id
    ):
        raise GameLifecycleError(
            "Reactive disembark requires its recorded opponent Movement window."
        )
    cargo = state.transport_cargo_state_for_transport(transport_id)
    if cargo is None or cargo.player_id != request.actor_id:
        raise GameLifecycleError("Reactive disembark transport owner or cargo drift.")
    return cargo, trigger_event_id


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
    cargo, _ = _authorized_cargo(state, decisions, request, (offer.context or {}).get(_AUTHORITY))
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
        or proposal.disembark_mode not in _DISEMBARK_MODES
        or proposal.transport_movement_status is not TransportMovementStatus.NOT_MOVED
        or proposal.restriction_overrides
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
    )
    if selection.disembark_mode is DisembarkModeKind.COMBAT_DISEMBARK:
        if dice_manager is None:
            placement, _ = validate_rules_unit_combat_disembark(
                scenario=scenario,
                ruleset_descriptor=ruleset,
                cargo_state=cargo,
                selection=selection,
                rules_unit=unit,
                transport_placement=transport,
                objective_markers=markers,
            )
            return placement, None
        combat = resolve_rules_unit_combat_disembark(
            scenario=scenario,
            ruleset_descriptor=ruleset,
            cargo_state=cargo,
            selection=selection,
            rules_unit=unit,
            transport_placement=transport,
            objective_markers=markers,
            dice_manager=dice_manager,
        )
        return combat.placement, combat
    return (
        resolve_rules_unit_disembark(
            scenario=scenario,
            ruleset_descriptor=ruleset,
            cargo_state=cargo,
            selection=selection,
            rules_unit=unit,
            transport_placement=transport,
            turn_player_id=cargo.player_id,
            objective_markers=markers,
        ),
        None,
    )


def apply_reactive_disembark_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
) -> LifecycleStatus | None:
    if request.decision_type == SELECT_REACTIVE_DISEMBARK:
        cargo, trigger_id = _authorized_cargo(state, decisions, request, request.payload)
        selection = result.selected_option_id
        if selection == DECLINE_REACTIVE_DISEMBARK:
            return None
        unit = rules_unit_view_by_id(state=state, unit_instance_id=selection)
        offer = MovementProposalRequest(
            request_id=state.next_decision_request_id(),
            decision_type=PLACEMENT_PROPOSAL_DECISION_TYPE,
            actor_id=cargo.player_id,
            game_id=state.game_id,
            battle_round=state.battle_round,
            phase=BattlePhase.MOVEMENT.value,
            unit_instance_id=unit.unit_instance_id,
            proposal_kind=ProposalKind.DISEMBARK,
            source_decision_request_id=request.request_id,
            source_decision_result_id=result.result_id,
            spatial_context_hash=state.physical_proposal_context_hash(),
            placement_kinds=(BattlefieldPlacementKind.DISEMBARK,),
            context={
                _AUTHORITY: _authority_payload(cargo.transport_unit_instance_id, trigger_id),
                "transport_unit_instance_id": cargo.transport_unit_instance_id,
                "component_unit_instance_ids": validate_json_value(
                    [component.unit.unit_instance_id for component in unit.living_components]
                ),
                "model_instance_ids": validate_json_value(
                    sorted(model.model_instance_id for model in unit.alive_models())
                ),
                "disembark_mode": DisembarkModeKind.TACTICAL_DISEMBARK.value,
                "allowed_disembark_modes": [mode.value for mode in _DISEMBARK_MODES],
                "transport_movement_status": TransportMovementStatus.NOT_MOVED.value,
                "restriction_overrides": [],
            },
        )
        proposal = offer.to_decision_request()
        decisions.request_decision(proposal)
        return _waiting(proposal)

    dice_manager = DiceRollManager(state.private_rng_seed, event_log=decisions.event_log)
    resolution, combat = _resolve_placement(
        state, decisions, request, result, dice_manager=dice_manager
    )
    offer = MovementProposalRequest.from_decision_request_payload(request.payload)
    authority = cast(dict[str, JsonValue], (offer.context or {})[_AUTHORITY])
    trigger_id = cast(str, authority["trigger_event_id"])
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
            return _waiting(pending)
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
        resolution.disembarked_unit_state, turn_player_id=owner, can_move_further=False
    )
    state.replace_battlefield_state(
        apply_rules_unit_disembark_to_battlefield(battlefield_state=board, disembark=resolution)
    )
    state.replace_transport_cargo_state(resolution.updated_cargo_state)
    state.record_disembarked_unit_state(disembarked)
    from warhammer40k_core.engine.move_completion_triggers import record_move_completion_event

    record_move_completion_event(
        state=state,
        decisions=decisions,
        event_type="unit_disembarked",
        payload={
            "game_id": state.game_id,
            "battle_round": state.battle_round,
            "active_player_id": owner,
            "phase": BattlePhase.MOVEMENT.value,
            "unit_instance_id": offer.unit_instance_id,
            "transport_unit_instance_id": resolution.selection.transport_unit_instance_id,
            "disembark_mode": resolution.selection.disembark_mode.value,
            "transport_movement_status": resolution.selection.transport_movement_status.value,
            "restriction_overrides": [],
            "start_engaged_enemy_unit_instance_ids": [],
            "post_engaged_enemy_unit_instance_ids": [],
            "request_id": result.request_id,
            "result_id": result.result_id,
            "phase_body_status": "unit_disembarked",
            "source_rule_id": source.MEET_ANY_CHALLENGE_SOURCE_ID,
            "trigger_event_id": trigger_id,
            "updated_cargo_state": validate_json_value(resolution.updated_cargo_state.to_payload()),
            "disembarked_unit_state": validate_json_value(disembarked.to_payload()),
            "transition_batch": validate_json_value(resolution.transition_batch.to_payload()),
        },
    )
    return _offer(state, decisions, resolution.updated_cargo_state, trigger_id)


def continue_reactive_disembark(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    authority: JsonValue,
) -> LifecycleStatus | None:
    cargo, trigger_id = _authorized_cargo(state, decisions, request, authority)
    return _offer(state, decisions, cargo, trigger_id)
