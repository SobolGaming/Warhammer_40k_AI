"""Retain rule-effect casualties until shared destruction reactions finish."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.damage_allocation import (
    MortalWoundApplicationProgress,
    MortalWoundRoutingResult,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.dice import DiceRollManager
from warhammer40k_core.engine.event_log import (
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.model_destruction_cause_authority import ModelDestructionCauseKind
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
    MortalWoundDestructionEvidencePayload,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundApplicationCompletionContext,
    MortalWoundFeelNoPainContinuationHookRegistry,
)
from warhammer40k_core.engine.mortal_wound_logical_death import (
    MortalWoundLogicalDeathCauseBinding,
    fixed_mortal_wound_logical_death_recorder,
)
from warhammer40k_core.engine.mortal_wound_model_allocation import (
    MortalWoundApplicationProgressPayload,
    continue_mortal_wound_application,
    mortal_wound_progress_from_payload,
    mortal_wound_progress_to_payload,
    mortal_wound_resolution_progress,
    resolve_mortal_wound_decision,
)
from warhammer40k_core.engine.mortal_wound_target_lineage import MortalWoundTargetLineage
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.retained_destruction_state import (
    RetainedDestructionStage,
    RetainedModelDestruction,
    destruction_cause_ancestor_ids,
    retained_destruction_for_model,
    retained_destructions,
)
from warhammer40k_core.engine.unplaced_rule_mortal_wound_casualty import (
    UNPLACED_RULE_CASUALTY_EVENT,
    finalize_unplaced_rule_mortal_wound_casualty,
    unplaced_rule_mortal_wound_casualty_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        MortalWoundApplicationAuthority,
    )

EVIDENCE_KEY = "rule_mortal_wound_destruction_evidence"
STARTED = "rule_mortal_wound_destructions_started"
MODEL_COMPLETED = "rule_mortal_wound_model_destruction_completed"
COMPLETED = "rule_mortal_wound_destructions_completed"


def prepare_rule_mortal_wound_progress(
    progress: MortalWoundApplicationProgress,
) -> MortalWoundApplicationProgress:
    if progress.destruction_evidence is None or not isinstance(progress.source_context, dict):
        raise GameLifecycleError("Rule mortal wounds require destruction evidence and context.")
    if EVIDENCE_KEY in progress.source_context:
        raise GameLifecycleError("Rule mortal wound destruction routing was configured twice.")
    return replace(
        progress,
        destruction_evidence=None,
        logical_death_cause_binding=_binding(progress),
        source_context={
            **progress.source_context,
            EVIDENCE_KEY: validate_json_value(progress.destruction_evidence.to_payload()),
        },
    )


def validate_rule_mortal_wound_progress(
    progress: MortalWoundApplicationProgress,
) -> MortalWoundDestructionEvidence:
    if (
        progress.destruction_evidence is not None
        or progress.logical_death_cause_binding != _binding(progress)
    ):
        raise GameLifecycleError("Rule mortal wound destruction binding drifted.")
    evidence = _evidence(progress)
    if progress.target_lineage is not None and progress.target_lineage.is_unplaced_rule:
        if progress.spill_over or len(progress.priority_model_ids) != 1:
            raise GameLifecycleError(
                "Unplaced rule wounds require one named model with no spillover."
            )
        if evidence.destruction_attribution.source_rules_unit_instance_id is not None:
            raise GameLifecycleError("Unplaced rule wounds require a player-owned source.")
    return evidence


def _binding(progress: MortalWoundApplicationProgress) -> MortalWoundLogicalDeathCauseBinding:
    return MortalWoundLogicalDeathCauseBinding.fixed(
        cause_kind=ModelDestructionCauseKind.RULE_EFFECT, producer_id=progress.application_id
    )


def _evidence(progress: MortalWoundApplicationProgress) -> MortalWoundDestructionEvidence:
    if not isinstance(progress.source_context, dict):
        raise GameLifecycleError("Rule mortal wound destruction requires context.")
    payload = progress.source_context.get(EVIDENCE_KEY)
    if not isinstance(payload, dict):
        raise GameLifecycleError("Rule mortal wound destruction evidence is missing.")
    return MortalWoundDestructionEvidence.from_payload(
        cast(MortalWoundDestructionEvidencePayload, payload)
    )


def continue_rule_mortal_wound_application(
    *,
    state: GameState,
    decisions: DecisionController,
    request_id: str,
    progress: MortalWoundApplicationProgress,
    dice_manager: DiceRollManager,
    unplaced_target: MortalWoundTargetLineage | None = None,
) -> MortalWoundRoutingResult:
    progress = prepare_rule_mortal_wound_progress(progress)
    if unplaced_target is not None:
        if not unplaced_target.is_unplaced_rule or progress.target_lineage is not None:
            raise GameLifecycleError("Rule mortal wounds require one unplaced target authority.")
        progress = replace(progress, target_lineage=unplaced_target)
        validate_rule_mortal_wound_progress(progress)
        living, _ = unplaced_target.alive_models_for_policy(state=state)
        if not any(model.model_instance_id in progress.priority_model_ids for model in living):
            raise GameLifecycleError("Unplaced rule damage requires the named living model.")
    routed = continue_mortal_wound_application(
        state=state,
        decisions=decisions,
        request_id=request_id,
        progress=progress,
        dice_manager=dice_manager,
        remove_destroyed_models=False,
        logical_death_recorder=fixed_mortal_wound_logical_death_recorder(
            state=state, event_log=decisions.event_log, binding=_binding(progress)
        ),
    )
    return _finish_routing(state=state, decisions=decisions, routed=routed)


def resolve_rule_mortal_wound_decision(
    *,
    state: GameState,
    decisions: DecisionController,
    request: DecisionRequest,
    result: DecisionResult,
    next_request_id: str,
    dice_manager: DiceRollManager,
) -> MortalWoundRoutingResult:
    progress = mortal_wound_resolution_progress(request)
    validate_rule_mortal_wound_progress(progress)
    routed = resolve_mortal_wound_decision(
        state=state,
        decisions=decisions,
        request=request,
        result=result,
        next_request_id=next_request_id,
        dice_manager=dice_manager,
        remove_destroyed_models=False,
        logical_death_recorder=fixed_mortal_wound_logical_death_recorder(
            state=state, event_log=decisions.event_log, binding=_binding(progress)
        ),
    )
    return _finish_routing(state=state, decisions=decisions, routed=routed)


def queue_rule_mortal_wound_request(
    decisions: DecisionController, request: DecisionRequest
) -> None:
    if not decisions.queue.pending_requests:
        decisions.request_decision(request)
    elif decisions.queue.pending_requests != (request,):
        raise GameLifecycleError("Rule mortal wound routing has a different pending request.")


def _finish_routing(
    *, state: GameState, decisions: DecisionController, routed: MortalWoundRoutingResult
) -> MortalWoundRoutingResult:
    if routed.request is not None:
        return routed
    progress = routed.progress
    if routed.application != progress.to_application():
        raise GameLifecycleError("Rule mortal wound completed application drifted.")
    decisions.event_log.append(
        STARTED,
        {
            "progress": validate_json_value(mortal_wound_progress_to_payload(progress)),
            "application": validate_json_value(progress.to_application().to_payload()),
        },
    )
    status = _resume_destructions(state=state, decisions=decisions, progress=progress)
    if status is None:
        return routed
    if status.decision_request is None:
        raise GameLifecycleError("Rule mortal wound destruction must suspend on a request.")
    return MortalWoundRoutingResult(progress=progress, request=status.decision_request)


def _resume_destructions(
    *, state: GameState, decisions: DecisionController, progress: MortalWoundApplicationProgress
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.rule_model_destruction_applied_damage import (
        continue_applied_mortal_wound_destruction_with_rule_reactions,
    )

    evidence = validate_rule_mortal_wound_progress(progress)
    for damage in progress.applications:
        if not damage.destroyed:
            continue
        if (
            retained_destruction_for_model(state=state, model_instance_id=damage.model_instance_id)
            is not None
        ):
            continue
        completed = [
            event
            for event in decisions.event_log.records
            if event.event_type in (MODEL_COMPLETED, UNPLACED_RULE_CASUALTY_EVENT)
            and isinstance(event.payload, dict)
            and event.payload.get("application_id") == progress.application_id
            and event.payload.get("model_instance_id") == damage.model_instance_id
        ]
        if len(completed) > 1:
            raise GameLifecycleError("Rule mortal wound casualty completed twice.")
        if completed:
            continue
        if progress.target_lineage is not None and progress.target_lineage.is_unplaced_rule:
            finalize_unplaced_rule_mortal_wound_casualty(
                state=state,
                decisions=decisions,
                progress=progress,
                evidence=evidence,
                damage=damage,
            )
            continue
        outcome = continue_applied_mortal_wound_destruction_with_rule_reactions(
            state=state,
            decisions=decisions,
            damage_application=damage,
            rules_unit_instance_id=progress.target_unit_instance_id,
            source_rule_id=progress.source_rule_id,
            source_result_id=progress.application_id,
            completion_event_type=MODEL_COMPLETED,
            completion_event_payload={
                "application_id": progress.application_id,
                "model_instance_id": damage.model_instance_id,
            },
            destruction_evidence=evidence,
        )
        if outcome.status is not None:
            return outcome.status
    decisions.event_log.append(COMPLETED, {"application_id": progress.application_id})
    return None


def pending_rule_mortal_wound_destructions(
    events: tuple[EventRecord, ...],
) -> tuple[MortalWoundApplicationProgress, ...]:
    pending: dict[str, MortalWoundApplicationProgress] = {}
    seen: set[str] = set()
    model_completions: set[tuple[str, str]] = set()
    retained_completions: set[tuple[str, str]] = set()
    retained_logical_events: set[str] = set()
    for event in events:
        if event.event_type in (MODEL_COMPLETED, UNPLACED_RULE_CASUALTY_EVENT):
            payload = event.payload
            if not isinstance(payload, dict):
                raise GameLifecycleError("Rule mortal wound casualty completion is malformed.")
            application_id = payload.get("application_id")
            model_id = payload.get("model_instance_id")
            if not isinstance(application_id, str) or not isinstance(model_id, str):
                raise GameLifecycleError("Rule mortal wound casualty completion IDs are malformed.")
            if (
                application_id not in pending
                and (application_id, model_id) not in retained_completions
            ) or (application_id, model_id) in model_completions:
                raise GameLifecycleError("Rule mortal wound casualty completion order drifted.")
            progress = pending.get(application_id)
            lineage = progress.target_lineage if progress is not None else None
            if event.event_type == UNPLACED_RULE_CASUALTY_EVENT:
                if progress is None or lineage is None or not lineage.is_unplaced_rule:
                    raise GameLifecycleError("Unplaced rule casualty has no awaiting packet.")
                casualties = tuple(
                    damage
                    for damage in progress.applications
                    if damage.destroyed and damage.model_instance_id == model_id
                )
                if len(casualties) != 1:
                    raise GameLifecycleError("Unplaced rule casualty has no completed application.")
                expected = unplaced_rule_mortal_wound_casualty_payload(
                    progress=progress, evidence=_evidence(progress), damage=casualties[0]
                )
                if set(payload) != {
                    *expected,
                    "game_id",
                    "battle_round",
                    "active_player_id",
                } or any(payload[key] != value for key, value in expected.items()):
                    raise GameLifecycleError("Unplaced rule casualty replay evidence drifted.")
            elif lineage is not None and lineage.is_unplaced_rule:
                raise GameLifecycleError("Unplaced rule damage requires its own casualty event.")
            model_completions.add((application_id, model_id))
        elif event.event_type == "fight_on_death_retention_opened":
            from warhammer40k_core.engine.retained_destruction_state import RetainedModelDestruction

            if not isinstance(event.payload, dict):
                raise GameLifecycleError("Rule mortal wound retained destruction is malformed.")
            retained = RetainedModelDestruction.from_payload(event.payload.get("destruction"))
            retained_logical_events.add(retained.logical_death_event_id)
        if event.event_type == STARTED:
            progress = progress_from_destruction_start(event)
            if progress.remaining_mortal_wounds or progress.application_id in seen:
                raise GameLifecycleError(
                    "Rule mortal wound destruction start is incomplete or duplicated."
                )
            pending[progress.application_id] = progress
            seen.add(progress.application_id)
        elif event.event_type == COMPLETED:
            if not isinstance(event.payload, dict) or set(event.payload) != {"application_id"}:
                raise GameLifecycleError("Rule mortal wound destruction completion is malformed.")
            application_id = event.payload["application_id"]
            if not isinstance(application_id, str) or application_id not in pending:
                raise GameLifecycleError("Rule mortal wound destruction completion has no start.")
            progress = pending[application_id]
            if (
                progress.target_lineage is not None
                and progress.target_lineage.is_unplaced_rule
                and any(
                    (application_id, damage.model_instance_id) not in model_completions
                    for damage in progress.applications
                    if damage.destroyed
                )
            ):
                raise GameLifecycleError("Unplaced rule damage completed before its casualty.")
            from warhammer40k_core.engine.model_logical_death import (
                model_logical_death_record_from_event,
            )

            for logical_event in progress.logical_death_events:
                record = model_logical_death_record_from_event(logical_event)
                if (application_id, record.model_instance_id) not in model_completions:
                    if logical_event.event_id not in retained_logical_events:
                        raise GameLifecycleError(
                            "Rule mortal wound destruction completed before its casualties."
                        )
                    # Retention now owns this casualty. Its completion receipt
                    # may follow the packet's handoff, once its reaction finishes.
                    retained_completions.add((application_id, record.model_instance_id))
            del pending[application_id]
    return tuple(reversed(pending.values()))


def progress_from_destruction_start(event: EventRecord) -> MortalWoundApplicationProgress:
    if event.event_type != STARTED:
        raise GameLifecycleError("Rule mortal wound destruction event kind drifted.")
    if not isinstance(event.payload, dict) or set(event.payload) != {
        "progress",
        "application",
    }:
        raise GameLifecycleError("Rule mortal wound destruction start is malformed.")
    raw = event.payload["progress"]
    if not isinstance(raw, dict):
        raise GameLifecycleError("Rule mortal wound destruction progress is malformed.")
    progress = mortal_wound_progress_from_payload(cast(MortalWoundApplicationProgressPayload, raw))
    validate_rule_mortal_wound_progress(progress)
    if event.payload["application"] != progress.to_application().to_payload():
        raise GameLifecycleError("Rule mortal wound completed application drifted.")
    return progress


def rule_mortal_wound_completion_events(
    authority: MortalWoundApplicationAuthority, events: tuple[EventRecord, ...]
) -> tuple[EventRecord, ...]:
    matches: list[EventRecord] = []
    for event in events:
        if event.event_type != STARTED or not isinstance(event.payload, dict):
            continue
        raw = event.payload.get("progress")
        if not isinstance(raw, dict) or raw.get("application_id") != authority.application_id:
            continue
        progress = mortal_wound_progress_from_payload(
            cast(MortalWoundApplicationProgressPayload, raw)
        )
        validate_rule_mortal_wound_progress(progress)
        if (
            progress.source_rule_id != authority.source_rule_id
            or progress.source_context != authority.source_context
            or progress.target_unit_instance_id != authority.target_unit_instance_id
            or progress.defender_player_id != authority.defender_player_id
            or progress.mortal_wounds != authority.mortal_wounds
            or progress.spill_over != authority.spill_over
            or progress.priority_model_ids != authority.priority_model_ids
            or progress.target_lineage != authority.target_lineage
            or progress.remaining_mortal_wounds
            or event.payload.get("application") != progress.to_application().to_payload()
        ):
            raise GameLifecycleError("Rule mortal wound completion authority drifted.")
        matches.append(event)
    return tuple(matches)


def advance_rule_mortal_wound_destructions(
    *,
    state: GameState,
    decisions: DecisionController,
    registry_provider: Callable[[], MortalWoundFeelNoPainContinuationHookRegistry],
) -> LifecycleStatus | None:
    if decisions.queue.pending_requests:
        return None
    pending = pending_rule_mortal_wound_destructions(decisions.event_log.records)
    if not pending:
        return None
    progress = pending[0]
    status = _resume_destructions(state=state, decisions=decisions, progress=progress)
    if status is not None:
        return status
    return registry_provider().complete_application(
        MortalWoundApplicationCompletionContext(
            state=state,
            decisions=decisions,
            progress=progress,
            application=progress.to_application(),
        )
    )


def _packet_causes(state: GameState, progress: MortalWoundApplicationProgress) -> set[str]:
    packet_deaths = {event.event_id for event in progress.logical_death_events}
    return {
        cause.cause_id
        for cause in state.model_destruction_cause_authorities
        if cause.cause_kind is ModelDestructionCauseKind.RULE_EFFECT
        and cause.producer_context.get("source_result_id") == progress.application_id
        and cause.producer_context.get("source_rule_id") == progress.source_rule_id
        and cause.logical_death_event.event_id in packet_deaths
    }


def _rule_damage_root(request: DecisionRequest) -> dict[str, JsonValue] | None:
    from warhammer40k_core.engine.rule_deadly_demise_continuation import (
        RULE_MODEL_DESTRUCTION_COLLATERAL_COMPLETION_KIND,
        RuleDeadlyDemiseSecondaryContinuation,
    )
    from warhammer40k_core.engine.rule_deadly_demise_mortal_wound_routing import (
        is_rule_model_destruction_mortal_wound_request,
        rule_deadly_demise_source_context,
    )
    from warhammer40k_core.engine.rule_model_destruction import (
        is_rule_model_destruction_reaction_request,
    )

    if is_rule_model_destruction_mortal_wound_request(request):
        root = rule_deadly_demise_source_context(request).get("root_context")
    elif is_rule_model_destruction_reaction_request(request) and isinstance(request.payload, dict):
        root = request.payload.get("destruction_context")
    else:
        return None
    if not isinstance(root, dict):
        raise GameLifecycleError("Rule destruction lacks its damage context.")
    while root.get("completion_kind") == RULE_MODEL_DESTRUCTION_COLLATERAL_COMPLETION_KIND:
        continuation = root.get("completion_continuation")
        if not isinstance(continuation, dict):
            raise GameLifecycleError("Rule collateral damage lacks its continuation.")
        root = RuleDeadlyDemiseSecondaryContinuation.from_payload(continuation).root_context
    return root


def pending_rule_damage_for_request(
    *, state: GameState, events: tuple[EventRecord, ...], request: DecisionRequest
) -> MortalWoundApplicationProgress | None:
    """Follow an interrupted rule's casualty or collateral cause to its original packet."""
    from warhammer40k_core.engine.retained_destruction_selection import (
        is_retention_request,
        retention_request,
    )

    if not is_retention_request(request):
        root = _rule_damage_root(request)
        if root is None:
            return None
        matches = tuple(
            p
            for p in pending_rule_mortal_wound_destructions(events)
            if p.application_id == root.get("source_result_id")
            and p.source_rule_id == root.get("source_rule_id")
        )
        if len(matches) > 1:
            raise GameLifecycleError("Rule destruction has ambiguous damage authority.")
        return matches[0] if matches else None
    offers = tuple(
        record
        for record in retained_destructions(state=state)
        if record.stage is RetainedDestructionStage.OFFERED
        and record.request_id == request.request_id
    )
    if len(offers) != 1 or canonical_json(
        retention_request(offers[0]).to_payload()
    ) != canonical_json(request.to_payload()):
        raise GameLifecycleError("Retained destruction offer authority drifted.")
    record = offers[0]
    causes = destruction_cause_ancestor_ids(state=state, cause_id=record.cause_id) | {
        record.cause_id
    }
    matches = tuple(
        packet
        for packet in pending_rule_mortal_wound_destructions(events)
        if _packet_causes(state, packet).intersection(causes)
    )
    if len(matches) > 1:
        raise GameLifecycleError("Retained destruction has ambiguous damage authority.")
    return matches[0] if matches else None


def first_rule_damage_request(
    events: tuple[EventRecord, ...], progress: MortalWoundApplicationProgress
) -> tuple[int, str]:
    """A single packet may open several successive destruction decisions."""
    starts = tuple(
        index
        for index, event in enumerate(events)
        if event.event_type == STARTED
        and progress_from_destruction_start(event).application_id == progress.application_id
    )
    if len(starts) != 1:
        raise GameLifecycleError("Interrupted rule damage start drifted.")
    for index in range(starts[0] + 1, len(events)):
        event = events[index]
        if event.event_type == "decision_requested" and isinstance(event.payload, dict):
            request_id = event.payload.get("request_id")
            if type(request_id) is str:
                return index, request_id
            break
    raise GameLifecycleError("Interrupted rule damage lacks its first destruction request.")


def pending_rule_mortal_wound_logical_deaths(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    pending_decision_requests: tuple[DecisionRequest, ...],
    authenticated_retained_destructions: tuple[RetainedModelDestruction, ...],
) -> tuple[EventRecord, ...]:
    from warhammer40k_core.engine.damage_allocation import model_by_id
    from warhammer40k_core.engine.model_logical_death import (
        DamageApplicationLogicalDeathTransition,
        model_logical_death_record_from_event,
    )
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        mortal_wound_application_authority_inventory,
        validate_pending_mortal_wound_application_authority,
    )

    pending = pending_rule_mortal_wound_destructions(event_records)
    claimed = {
        authority.logical_death_event.event_id
        for authority in state.model_destruction_cause_authorities
    }
    inventory = mortal_wound_application_authority_inventory(
        event_records=event_records, game_id=state.game_id
    )
    result: list[EventRecord] = []
    for progress in pending:
        # Retained requests identify a retention record, not their damage packet.
        # Restore has authenticated its history and the cause ledger, including
        # parent links. Collateral retention can descend from a packet casualty.
        packet_causes = _packet_causes(state, progress)
        retained_owner = bool(packet_causes) and any(
            (record.stage is RetainedDestructionStage.OFFERED or record.is_retained)
            and (
                record.cause_id in packet_causes
                or packet_causes.intersection(
                    destruction_cause_ancestor_ids(state=state, cause_id=record.cause_id)
                )
            )
            for record in authenticated_retained_destructions
        )
        if not retained_owner and not any(
            _has_source_result_reference(request.payload, progress.application_id)
            for request in pending_decision_requests
        ):
            raise GameLifecycleError(
                "Rule mortal wound destruction lacks its pending continuation."
            )
        start = next(
            event
            for event in event_records
            if event.event_type == STARTED
            and progress_from_destruction_start(event).application_id == progress.application_id
        )
        validate_pending_mortal_wound_application_authority(
            state=state,
            event_records=event_records,
            progress=progress,
            request_event=start,
            inventory=inventory,
        )
        for event in progress.logical_death_events:
            if event.event_id in claimed:
                continue
            record = model_logical_death_record_from_event(event)
            damage = [
                entry
                for entry in progress.applications
                if entry.destroyed and entry.model_instance_id == record.model_instance_id
            ]
            battlefield = state.battlefield_state
            if (
                len(damage) != 1
                or not isinstance(record.transition, DamageApplicationLogicalDeathTransition)
                or record.transition.damage_application != damage[0].to_payload()
                or not record.placement_retained
                or model_by_id(state=state, model_instance_id=record.model_instance_id).is_alive
                or battlefield is None
                or battlefield.model_placement_or_none(record.model_instance_id)
                != record.destroyed_model_placement
                or record.rules_unit_instance_id != progress.target_unit_instance_id
                or progress.target_lineage is None
                or record.physical_unit_instance_id
                not in progress.target_lineage.component_unit_instance_ids
            ):
                raise GameLifecycleError("Pending rule mortal wound casualty authority drifted.")
            result.append(event)
    return tuple(result)


def _has_source_result_reference(value: JsonValue, application_id: str) -> bool:
    if isinstance(value, dict):
        return value.get("source_result_id") == application_id or any(
            _has_source_result_reference(child, application_id) for child in value.values()
        )
    if isinstance(value, list):
        return any(_has_source_result_reference(child, application_id) for child in value)
    return False
