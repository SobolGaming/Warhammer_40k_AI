"""Resume the accepted Fall Back witness after its shared hazard damage packet."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battlefield_state import UnitPlacement
from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplication,
    MortalWoundApplicationPayload,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult, DecisionResultPayload
from warhammer40k_core.engine.desperate_escape_mortal_wounds import (
    CONTINUED,
    RETRY_PACKET_KEY,
    completed_escape_hazard_chain,
    pending_escape_movement,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalPayloadPayload,
    MovementProposalRequest,
)
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.phases.movement_model import (
    SELECT_MOVEMENT_ACTION_DECISION_TYPE,
    DesperateEscapeRequirement,
    DesperateEscapeRoll,
    FallBackActionResultPayload,
    FallBackModeKind,
    MovementPhaseActionKind,
)
from warhammer40k_core.engine.phases.movement_state import FallBackActionResult
from warhammer40k_core.engine.rules_unit_placement import RulesUnitPlacement
from warhammer40k_core.geometry.pathing import PathWitness

if TYPE_CHECKING:
    from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.phases.movement_handler import MovementPhaseHandler
    from warhammer40k_core.engine.reaction_queue import ReactionQueue
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


def resume_escape_movement(
    *,
    state: GameState,
    decisions: DecisionController,
    handler: MovementPhaseHandler,
    reaction_queue: ReactionQueue | None,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.phases.movement_fall_back_embark import _apply_fall_back_result
    from warhammer40k_core.engine.phases.movement_geometry import _ability_index_for_player
    from warhammer40k_core.engine.phases.movement_validation import _ruleset_descriptor_for_handler

    source = pending_escape_movement(state=state, decisions=decisions)
    if source is None:
        raise GameLifecycleError("Desperate Escape has no completed hazard packet to resume.")
    resolution = FallBackActionResult.from_payload(
        cast(FallBackActionResultPayload, _object(source, "fall_back_result")),
        certified_paths=True,
    )
    action = DecisionResult.from_payload(
        cast(DecisionResultPayload, _object(source, "action_result"))
    )
    if action.actor_id is None:
        raise GameLifecycleError("Desperate Escape continuation requires its actor.")
    actor_id = action.actor_id
    application = MortalWoundApplication.from_payload(
        cast(MortalWoundApplicationPayload, _object(source, "mortal_application"))
    )
    if application.target_unit_instance_id != resolution.unit_instance_id:
        raise GameLifecycleError("Desperate Escape hazard packet target drift.")
    destroyed_ids = tuple(d.model_instance_id for d in application.applications if d.destroyed)
    resolution = replace(
        resolution,
        movement_payload={
            **resolution.movement_payload,
            "desperate_escape_mortal_application_id": source["application_id"],
        },
    )
    action = replace(
        action,
        payload={
            "movement_phase_action": "fall_back",
            "unit_instance_id": resolution.unit_instance_id,
            "witness": validate_json_value(resolution.witness.to_payload()),
            **resolution.movement_payload,
        },
    )
    decisions.event_log.append(
        CONTINUED,
        {
            "application_id": source["application_id"],
            "movement_proposal_request_id": source["movement_proposal_request_id"],
        },
    )
    return _apply_fall_back_result(
        state=state,
        decisions=decisions,
        result=action,
        destruction_source_result_id=None,
        unit_placement=witnessed_escape_start(resolution),
        fall_back_result=resolution,
        destroyed_model_ids=destroyed_ids,
        mortal_wound_application=application,
        movement_proposal_request_id=cast(str, source["movement_proposal_request_id"]),
        ruleset_descriptor=_ruleset_descriptor_for_handler(handler),
        fall_back_hooks=handler.fall_back_hooks,
        battle_shock_hooks=handler.battle_shock_hooks,
        ability_index=_ability_index_for_player(
            handler.ability_indexes_by_player_id, player_id=actor_id
        ),
        runtime_modifier_registry=handler.runtime_modifier_registry,
        reaction_queue=reaction_queue,
        stratagem_index=handler.stratagem_index,
    )


def _object(source: dict[str, JsonValue], key: str) -> dict[str, JsonValue]:
    value = source.get(key)
    if not isinstance(value, dict):
        raise GameLifecycleError(f"Desperate Escape continuation requires {key}.")
    return value


def request_escape_survivor_retry(
    *,
    state: GameState,
    decisions: DecisionController,
    movement_proposal_request_id: str,
    application: MortalWoundApplication,
    packet_id: JsonValue,
    result: DecisionResult,
) -> DecisionRequest:
    from warhammer40k_core.engine.phases.movement_action_decisions import (
        _request_movement_proposal_retry,
    )

    if not isinstance(packet_id, str):
        raise GameLifecycleError("Hazard survivor retry requires its completed packet ID.")
    from warhammer40k_core.engine.desperate_escape_mortal_wounds import RESOLVED

    matching = [
        e
        for e in decisions.event_log.records
        if e.event_type == RESOLVED
        and isinstance(e.payload, dict)
        and e.payload.get("application_id") == packet_id
        and e.payload.get("mortal_application") == application.to_payload()
    ]
    if len(matching) != 1:
        raise GameLifecycleError(
            "Hazard survivor retry packet differs from its completion receipt."
        )
    record = _accepted_proposal(decisions, movement_proposal_request_id)
    proposal = MovementProposalRequest.from_decision_request_payload(record.request.payload)
    proposal = replace(proposal, context={**(proposal.context or {}), RETRY_PACKET_KEY: packet_id})
    return _request_movement_proposal_retry(
        state=state,
        decisions=decisions,
        proposal_request=proposal,
        rejected_result=result,
    )


@dataclass(frozen=True, slots=True)
class CompletedEscapeRetry:
    packet_id: str
    application: MortalWoundApplication | None
    saved_rolls: tuple[DesperateEscapeRoll, ...]
    start_engaged_enemy_unit_ids: tuple[str, ...] | None

    def untested_requirements(
        self, resolution: FallBackActionResult
    ) -> tuple[DesperateEscapeRequirement, ...]:
        tested_ids = {roll.requirement.model_instance_id for roll in self.saved_rolls}
        return tuple(
            requirement
            for requirement in resolution.desperate_escape_requirements
            if requirement.model_instance_id not in tested_ids
        )

    def with_new_rolls(
        self, resolution: FallBackActionResult, new_rolls: tuple[DesperateEscapeRoll, ...]
    ) -> FallBackActionResult:
        rolls_by_model = {
            roll.requirement.model_instance_id: roll for roll in (*self.saved_rolls, *new_rolls)
        }
        return FallBackActionResult.with_desperate_escape_rolls(
            resolution=resolution,
            desperate_escape_rolls=tuple(
                replace(rolls_by_model[requirement.model_instance_id], requirement=requirement)
                for requirement in resolution.desperate_escape_requirements
            ),
        )


def completed_escape_retry(
    *,
    state: GameState,
    decisions: DecisionController,
    proposal: MovementProposalRequest,
    fall_back_mode: FallBackModeKind,
) -> CompletedEscapeRetry | None:
    forced = forced_survivor_retry(
        event_records=decisions.event_log.records,
        decision_records=decisions.records,
        proposal=proposal,
    )
    packet_id = (proposal.context or {}).get(RETRY_PACKET_KEY)
    if packet_id is None:
        return None
    if not isinstance(packet_id, str):
        raise GameLifecycleError("Hazard survivor retry requires its completed packet ID.")
    if forced is not None:
        if fall_back_mode is not FallBackModeKind.DESPERATE_ESCAPE:
            raise GameLifecycleError("Forced survivor retry mode drifted.")
        return CompletedEscapeRetry(
            packet_id,
            None,
            forced.desperate_escape_rolls,
            recorded_fall_back_start_engagement(forced),
        )
    chain = completed_escape_hazard_chain(
        application_id=packet_id,
        event_records=decisions.event_log.records,
        requests={record.request.request_id: record.request for record in decisions.records},
    )
    source = chain[0]
    action = DecisionResult.from_payload(
        cast(DecisionResultPayload, _object(source, "action_result"))
    )
    application = MortalWoundApplication.from_payload(
        cast(MortalWoundApplicationPayload, _object(source, "mortal_application"))
    )
    movement = state.movement_phase_state
    if (
        movement is None
        or movement.active_selection is None
        or movement.active_selection.unit_instance_id != source.get("unit_instance_id")
        or proposal.unit_instance_id != source.get("unit_instance_id")
        or proposal.actor_id != action.actor_id
        or proposal.source_decision_request_id != action.request_id
        or proposal.source_decision_result_id != action.result_id
        or application.target_unit_instance_id != proposal.unit_instance_id
    ):
        raise GameLifecycleError("Hazard survivor retry source or selection drift.")
    rolls: dict[str, DesperateEscapeRoll] = {}
    start_engaged_enemy_unit_ids = None
    for completed in reversed(chain):
        original = FallBackActionResult.from_payload(
            cast(FallBackActionResultPayload, _object(completed, "fall_back_result")),
            certified_paths=True,
        )
        if original.movement_payload.get("fall_back_mode") != fall_back_mode.value:
            raise GameLifecycleError("Hazard survivor retry mode drifted.")
        engagement = recorded_fall_back_start_engagement(original)
        if completed is chain[-1]:
            start_engaged_enemy_unit_ids = engagement
        elif engagement != start_engaged_enemy_unit_ids:
            raise GameLifecycleError("Hazard survivor retry start engagement drifted.")
        for recorded_roll in original.desperate_escape_rolls:
            requirement = recorded_roll.requirement
            prior = rolls.setdefault(requirement.model_instance_id, recorded_roll)
            if replace(prior, requirement=requirement) != recorded_roll:
                raise GameLifecycleError("Hazard survivor retry roll receipt drifted.")
    # A retry can change a requirement's crossing details. Keep each physical die
    # and the action's original engagement through casualties and restoration.
    return CompletedEscapeRetry(
        packet_id, application, tuple(rolls.values()), start_engaged_enemy_unit_ids
    )


def recorded_fall_back_start_engagement(
    resolution: FallBackActionResult,
) -> tuple[str, ...] | None:
    key = "start_engaged_enemy_unit_instance_ids"
    payload = resolution.movement_payload
    if key not in payload:
        return None
    enemies = payload[key]
    if not isinstance(enemies, list) or not all(
        isinstance(enemy, str) and enemy for enemy in enemies
    ):
        raise GameLifecycleError("Fall Back has invalid start engagement evidence.")
    enemy_ids = tuple(cast(list[str], enemies))
    if enemy_ids != tuple(sorted(set(enemy_ids))):
        raise GameLifecycleError("Fall Back start engagement evidence must be sorted and unique.")
    return enemy_ids


def witnessed_escape_start(resolution: FallBackActionResult) -> UnitPlacement | RulesUnitPlacement:
    """Recover the physical start of each accepted path, including its later casualties."""
    attempted = resolution.attempted_placement
    components = (
        (attempted,)
        if isinstance(attempted, UnitPlacement)
        else attempted.component_unit_placements
    )
    starts = tuple(
        component.with_model_placements(
            tuple(
                p.with_pose(resolution.witness.poses_for_model(p.model_instance_id)[0])
                for p in component.model_placements
            )
        )
        for component in components
    )
    return (
        starts[0]
        if isinstance(attempted, UnitPlacement)
        else RulesUnitPlacement(
            rules_unit_instance_id=attempted.rules_unit_instance_id,
            component_unit_placements=starts,
        )
    )


def forced_escape_outcome_casualties(
    *,
    event_records: tuple[EventRecord, ...],
    proposal_request_id: str,
    unit_instance_id: str,
    witness: PathWitness,
) -> tuple[str, ...]:
    """Find witnessed models killed by this proposal's forced Battle-shock outcome."""
    from warhammer40k_core.engine.model_logical_death import (
        MODEL_LOGICAL_DEATH_RECORDED_EVENT,
        model_logical_death_record_from_event,
    )
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        MORTAL_WOUND_APPLICATION_STARTED_EVENT,
        completion_events_for_authority,
        mortal_wound_application_authority_from_event,
    )

    tests = [
        (index, event.payload)
        for index, event in enumerate(event_records)
        if event.event_type == "forced_desperate_escape_battle_shock_resolved"
        and isinstance(event.payload, dict)
        and event.payload.get("movement_proposal_request_id") == proposal_request_id
    ]
    if not tests:
        return ()
    if len(tests) != 1 or tests[0][1].get("unit_instance_id") != unit_instance_id:
        raise GameLifecycleError("Forced Fall Back casualty test occurrence drifted.")
    test_index, test_payload = tests[0]
    result = _object(test_payload, "battle_shock_result")
    if result.get("passed") is not False:
        return ()

    outcome_events = event_records[test_index + 1 :]
    casualty_ids: list[str] = []
    witness_ids = set(witness.model_ids())
    for index, event in enumerate(outcome_events):
        if event.event_type != MORTAL_WOUND_APPLICATION_STARTED_EVENT:
            continue
        if not isinstance(event.payload, dict):
            raise GameLifecycleError("Forced Fall Back outcome packet is invalid.")
        source = event.payload.get("source_context")
        if not isinstance(source, dict) or source.get("battle_shock_result") != result:
            continue
        authority = mortal_wound_application_authority_from_event(event)
        if authority.target_unit_instance_id != unit_instance_id:
            continue
        completions = completion_events_for_authority(
            authority=authority, event_records=outcome_events[index + 1 :]
        )
        if len(completions) != 1 or not isinstance(completions[0].payload, dict):
            raise GameLifecycleError("Forced Fall Back outcome lacks a completed damage packet.")
        application = MortalWoundApplication.from_payload(
            cast(MortalWoundApplicationPayload, _object(completions[0].payload, "application"))
        )
        terminal_index = outcome_events.index(completions[0], index + 1)
        deaths = tuple(
            model_logical_death_record_from_event(record)
            for record in outcome_events[index + 1 : terminal_index]
            if record.event_type == MODEL_LOGICAL_DEATH_RECORDED_EVENT
            and isinstance(record.payload, dict)
            and record.payload.get("producer_id") == authority.application_id
        )
        destroyed_ids = {
            damage.model_instance_id for damage in application.applications if damage.destroyed
        }
        if destroyed_ids != {death.model_instance_id for death in deaths} or any(
            death.rules_unit_instance_id != unit_instance_id
            or death.model_instance_id not in witness_ids
            or death.destroyed_model_placement.pose
            != witness.poses_for_model(death.model_instance_id)[0]
            for death in deaths
        ):
            raise GameLifecycleError("Forced Fall Back outcome casualty witness drifted.")
        casualty_ids.extend(sorted(destroyed_ids))
    if len(set(casualty_ids)) != len(casualty_ids):
        raise GameLifecycleError("Forced Fall Back outcome casualty is duplicated.")
    return tuple(sorted(casualty_ids))


def _accepted_proposal(decisions: DecisionController, request_id: str) -> DecisionRecord:
    records = [r for r in decisions.records if r.request.request_id == request_id]
    if len(records) != 1:
        raise GameLifecycleError("Fall Back survivor lost its accepted proposal.")
    return records[0]


def retained_escape_path_blocked(
    *,
    state: GameState,
    decisions: DecisionController,
    movement_proposal_request_id: str,
    ruleset_descriptor: RulesetDescriptor,
    resolution: FallBackActionResult,
    casualty_ids: set[str],
    ability_index: AbilityCatalogIndex,
    runtime_modifier_registry: RuntimeModifierRegistry,
) -> bool:
    """Revalidate full survivor paths when an earlier mover now occupies its start."""
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.phases.movement_action_decisions import (
        _forced_desperate_escape_source_rule_ids_from_context,
    )
    from warhammer40k_core.engine.phases.movement_resolution_flow import resolve_fall_back_witness
    from warhammer40k_core.engine.phases.movement_rules_units import (
        rules_unit_placement_for_movement,
    )
    from warhammer40k_core.engine.phases.movement_validation import (
        _movement_mode_from_proposal_submission,
    )

    record = _accepted_proposal(decisions, movement_proposal_request_id)
    request = MovementProposalRequest.from_decision_request_payload(record.request.payload)
    submission = MovementProposalPayload.from_payload(
        cast(MovementProposalPayloadPayload, record.result.payload)
    )
    scenario = battlefield_scenario_for_state(state=state)
    unit, placement = rules_unit_placement_for_movement(
        state=state, scenario=scenario, unit_instance_id=resolution.unit_instance_id
    )
    paths = tuple(p for p in resolution.witness.model_paths if p[0] not in casualty_ids)
    check = resolve_fall_back_witness(
        state=state,
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        rules_unit=unit,
        rules_unit_placement=placement,
        witness=PathWitness.for_paths(paths),
        proposal_request=request,
        movement_mode=_movement_mode_from_proposal_submission(
            submission=submission, action=MovementPhaseActionKind.FALL_BACK
        ),
        fall_back_mode=FallBackModeKind.DESPERATE_ESCAPE,
        start_engaged_enemy_unit_ids=recorded_fall_back_start_engagement(resolution),
        forced_desperate_escape_source_rule_ids=_forced_desperate_escape_source_rule_ids_from_context(
            request.context or {}
        ),
        runtime_modifier_registry=runtime_modifier_registry,
        ability_index=ability_index,
    )
    return not check.is_valid


def reject_forced_survivor_path(
    *,
    state: GameState,
    decisions: DecisionController,
    movement_proposal_request_id: str,
    resolution: FallBackActionResult,
    violation_code: str,
    message: str,
) -> LifecycleStatus:
    """No hazard damage occurred. Bind the retry to the actual forced test."""
    from warhammer40k_core.engine.phases.movement_resolution_flow import (
        _reject_invalid_movement_resolution,
    )

    record = _accepted_proposal(decisions, movement_proposal_request_id)
    request = MovementProposalRequest.from_decision_request_payload(record.request.payload)
    tests = [
        e.payload
        for e in decisions.event_log.records
        if e.event_type == "forced_desperate_escape_battle_shock_resolved"
        and isinstance(e.payload, dict)
        and e.payload.get("movement_proposal_request_id") == movement_proposal_request_id
    ]
    if len(tests) != 1 or resolution.failed_desperate_escape_rolls:
        raise GameLifecycleError("Fall Back survivor retry requires its unique forced test.")
    test_id = _object(tests[0], "battle_shock_result")["result_id"]
    return _reject_invalid_movement_resolution(
        state=state,
        decisions=decisions,
        result=record.result,
        unit_instance_id=resolution.unit_instance_id,
        action=MovementPhaseActionKind.FALL_BACK,
        movement_payload=resolution.movement_payload,
        rollback_record=None,
        violation_code=violation_code,
        message=message,
        proposal_request=replace(
            request, context={**(request.context or {}), RETRY_PACKET_KEY: test_id}
        ),
    )


def forced_survivor_retry(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    proposal: MovementProposalRequest,
) -> FallBackActionResult | None:
    """Distinguish a forced casualty with no hazard damage from a hazard packet."""
    if proposal.movement_phase_action != "fall_back":
        return None
    # A retry, its mirror and its link can all name the wrong action. Use the
    # recorded selection that opened this proposal sequence, before its result.
    action_id = None
    for record in decision_records:
        if record.request.request_id == proposal.request_id:
            break
        if record.request.decision_type == SELECT_MOVEMENT_ACTION_DECISION_TYPE:
            action_id = record.request.request_id
    matches = [
        (i, e.payload)
        for i, e in enumerate(event_records)
        if e.event_type == "forced_desperate_escape_battle_shock_resolved"
        and isinstance(e.payload, dict)
        and _object(e.payload, "action_result").get("request_id") == action_id
        and e.payload.get("movement_proposal_request_id") != proposal.request_id
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise GameLifecycleError("Forced survivor test identity is ambiguous.")
    index, source = matches[0]
    action = _object(source, "action_result")
    original_id = source.get("movement_proposal_request_id")
    original = FallBackActionResult.from_payload(
        cast(FallBackActionResultPayload, _object(source, "fall_back_result")),
        certified_paths=True,
    )
    if original.failed_desperate_escape_rolls:
        # These retries are bound to a mortal wound application by the hazard chain.
        return None
    test_id = _object(source, "battle_shock_result").get("result_id")
    originals = [
        MovementProposalRequest.from_decision_request_payload(e.payload["payload"])
        for e in event_records[:index]
        if e.event_type == "decision_requested"
        and isinstance(e.payload, dict)
        and e.payload.get("request_id") == original_id
    ]
    if (
        len(originals) != 1
        or not isinstance(test_id, str)
        or proposal.context != {**(originals[0].context or {}), RETRY_PACKET_KEY: test_id}
    ):
        raise GameLifecycleError("Forced survivor retry packet attribution drifted.")
    rejected = [
        i
        for i, e in enumerate(event_records)
        if e.event_type == "movement_proposal_invalid"
        and isinstance(e.payload, dict)
        and e.payload.get("request_id") == original_id
        and e.payload.get("violation_code")
        in ("unit_coherency_broken", "retained_model_blocks_path")
    ]
    if (
        len(rejected) != 1
        or rejected[0] <= index
        or not isinstance(original_id, str)
        or action.get("request_id") != proposal.source_decision_request_id
        or action.get("result_id") != proposal.source_decision_result_id
        or action.get("actor_id") != proposal.actor_id
        or original.unit_instance_id != proposal.unit_instance_id
        or not forced_escape_outcome_casualties(
            event_records=event_records[: rejected[0]],
            proposal_request_id=original_id,
            unit_instance_id=proposal.unit_instance_id,
            witness=original.witness,
        )
    ):
        raise GameLifecycleError("Forced survivor retry differs from its casualty source.")
    _verify_forced_retry_links(event_records, decision_records, rejected[0], originals[0], proposal)
    return original


def _verify_forced_retry_links(
    events: tuple[EventRecord, ...],
    decisions: tuple[DecisionRecord, ...],
    first_rejection: int,
    original: MovementProposalRequest,
    current: MovementProposalRequest,
) -> None:
    """Follow the rejected original and any later rejected replacement witnesses."""
    from warhammer40k_core.engine.mutation_decision_authority import validate_record_event_closure

    predecessor = original.request_id
    for index in range(first_rejection, len(events)):
        rejection = events[index]
        if (
            rejection.event_type != "movement_proposal_invalid"
            or not isinstance(rejection.payload, dict)
            or rejection.payload.get("request_id") != predecessor
        ):
            continue
        records = [r for r in decisions if r.request.request_id == predecessor]
        if len(records) != 1 or records[0].result.result_id != rejection.payload.get("result_id"):
            raise GameLifecycleError("Forced survivor retry rejected decision drifted.")
        validate_record_event_closure(event_records=events, mutation_index=index, record=records[0])
        # _request_movement_proposal_retry emits the new decision and then
        # its source link immediately after recording the rejection.
        pair = events[index + 1 : index + 3]
        if (
            len(pair) != 2
            or pair[0].event_type != "decision_requested"
            or pair[1].event_type != "movement_proposal_requested"
            or not isinstance(pair[0].payload, dict)
            or not isinstance(pair[1].payload, dict)
        ):
            raise GameLifecycleError("Forced survivor retry issuance drifted.")
        request = MovementProposalRequest.from_decision_request_payload(
            _object(pair[0].payload, "payload")
        )
        link = pair[1].payload
        if (
            request
            != replace(
                original,
                request_id=request.request_id,
                spatial_context_hash=request.spatial_context_hash,
                context=current.context,
            )
            or pair[0].payload != request.to_decision_request().to_payload()
            or link.get("request_id") != request.request_id
            or link.get("previous_proposal_request_id") != predecessor
            or link.get("rejected_result_id") != rejection.payload.get("result_id")
            or link.get("source_decision_request_id") != original.source_decision_request_id
            or link.get("source_decision_result_id") != original.source_decision_result_id
        ):
            raise GameLifecycleError("Forced survivor retry source link drifted.")
        if request == current:
            return
        predecessor = request.request_id
    raise GameLifecycleError("Forced survivor retry lacks its rejection chain.")
