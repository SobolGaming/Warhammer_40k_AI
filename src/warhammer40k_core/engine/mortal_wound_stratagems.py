"""Stratagem windows owned by a pending mortal-wound application."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_result import DecisionResult
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        MortalWoundAllocationPriority,
        MortalWoundModelDecision,
    )
    from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
    from warhammer40k_core.engine.stratagems_model import StratagemCatalogIndex


PROGRESS_KEY = "mortal_wound_progress"
TARGET_IDS_KEY = "mortal_wound_target_unit_ids"
ALLOCATION_KEY = "mortal_wound_stratagem_allocation"
_STRATAGEM_TRIGGERS = (
    TimingTriggerKind.MORTAL_WOUND_ALLOCATED,
    TimingTriggerKind.UNIT_SUFFERS_MORTAL_WOUND,
)


@dataclass(frozen=True, slots=True)
class MortalWoundStratagemAllocation:
    model_id: str
    model_request_id: str | None

    def to_payload(self) -> dict[str, JsonValue]:
        return {"model_id": self.model_id, "model_request_id": self.model_request_id}

    @classmethod
    def from_request(cls, request: DecisionRequest) -> MortalWoundStratagemAllocation | None:
        payload = request.payload
        if not isinstance(payload, dict) or ALLOCATION_KEY not in payload:
            return None
        data = payload[ALLOCATION_KEY]
        if not isinstance(data, dict) or set(data) != {"model_id", "model_request_id"}:
            raise GameLifecycleError("Mortal-wound Stratagem allocation fields drifted.")
        model_id, parent_id = data["model_id"], data["model_request_id"]
        if (
            type(model_id) is not str
            or not model_id
            or (parent_id is not None and (type(parent_id) is not str or not parent_id))
        ):
            raise GameLifecycleError("Mortal-wound Stratagem allocation has invalid identities.")
        return cls(model_id, parent_id)


@dataclass(frozen=True, slots=True)
class MortalWoundStratagemRuntime:
    indexes: Mapping[str, StratagemCatalogIndex]
    costs: StratagemCostModifierRegistry

    def request(
        self,
        *,
        state: GameState,
        request_id: str,
        progress: MortalWoundApplicationProgress,
        allocation: MortalWoundStratagemAllocation | None = None,
    ) -> DecisionRequest | None:
        from warhammer40k_core.engine.mortal_wound_model_allocation import (
            mortal_wound_progress_to_payload,
        )
        from warhammer40k_core.engine.stratagems import (
            StratagemEligibilityContext,
            create_stratagem_use_decision_request,
            stratagem_decline_option,
            stratagem_use_options_from_index,
        )

        index = self.indexes.get(progress.defender_player_id)
        trigger = (
            TimingTriggerKind.UNIT_SUFFERS_MORTAL_WOUND
            if allocation is None
            else TimingTriggerKind.MORTAL_WOUND_ALLOCATED
        )
        if index is None or state.current_battle_phase is None or not index.records_for(trigger):
            return None
        window_id = f"{progress.application_id}:suffers-mortal-wounds"
        trigger_payload: dict[str, JsonValue] = {TARGET_IDS_KEY: [progress.target_unit_instance_id]}
        if allocation is not None:
            wound_index = progress.mortal_wounds - progress.remaining_mortal_wounds + 1
            window_id = f"{progress.application_id}:allocation:{wound_index:06d}"
            trigger_payload[ALLOCATION_KEY] = allocation.to_payload()
        context = StratagemEligibilityContext.from_state(
            state=state,
            player_id=progress.defender_player_id,
            trigger_kind=trigger,
            timing_window_id=window_id,
            trigger_payload=trigger_payload,
        )
        options = stratagem_use_options_from_index(
            state=state,
            index=index,
            context=context,
            stratagem_cost_modifier_registry=self.costs,
        )
        if not options:
            return None
        payload_extra = {
            PROGRESS_KEY: validate_json_value(mortal_wound_progress_to_payload(progress))
        }
        if allocation is not None:
            payload_extra[ALLOCATION_KEY] = trigger_payload[ALLOCATION_KEY]
        return create_stratagem_use_decision_request(
            state=state,
            context=context,
            options=(*options, stratagem_decline_option()),
            request_id=request_id,
            payload_extra=payload_extra,
        )


def is_mortal_wound_stratagem_request(request: object) -> bool:
    from warhammer40k_core.engine.stratagems_model import STRATAGEM_DECISION_TYPE

    return (
        type(request) is DecisionRequest
        and request.decision_type == STRATAGEM_DECISION_TYPE
        and isinstance(request.payload, dict)
        and (
            PROGRESS_KEY in request.payload
            or (
                isinstance(context := request.payload.get("stratagem_context"), dict)
                and context.get("trigger_kind") in _STRATAGEM_TRIGGERS
            )
        )
    )


def is_mortal_wound_stratagem_result(
    *, decisions: DecisionController, result: DecisionResult
) -> bool:
    from warhammer40k_core.engine.stratagems_model import STRATAGEM_DECISION_TYPE

    return result.decision_type == STRATAGEM_DECISION_TYPE and is_mortal_wound_stratagem_request(
        decisions.record_for_result(result).request
    )


def validate_mortal_wound_stratagem_request(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> None:
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        mortal_wound_application_authority_inventory,
        validate_pending_mortal_wound_application_authority,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        mortal_wound_resolution_progress,
    )

    runtime = decisions.mortal_wound_stratagem_runtime
    progress = mortal_wound_resolution_progress(request)
    events = decisions.event_log.records
    request_events = tuple(
        event
        for event in events
        if event.event_type == "decision_requested" and event.payload == request.to_payload()
    )
    allocation = MortalWoundStratagemAllocation.from_request(request)
    if (
        runtime is None
        or len(request_events) != 1
        or (allocation is None and progress.remaining_mortal_wounds != progress.mortal_wounds)
        or runtime.request(
            state=state, request_id=request.request_id, progress=progress, allocation=allocation
        )
        != request
    ):
        raise GameLifecycleError("Mortal wound Stratagem window authority drift.")
    if allocation is not None:
        authenticated_mortal_wound_stratagem_allocation(
            state=state,
            decisions=decisions,
            progress=progress,
            allocation=allocation,
            before_event=request_events[0],
        )
    validate_pending_mortal_wound_application_authority(
        state=state,
        event_records=events,
        progress=progress,
        request_event=request_events[0],
        inventory=mortal_wound_application_authority_inventory(
            event_records=events, game_id=state.game_id
        ),
    )


def mortal_wound_stratagem_cost_parent_request(
    *, request: DecisionRequest, event_records: tuple[EventRecord, ...]
) -> DecisionRequest | None:
    from typing import cast

    from warhammer40k_core.engine.decision_record import DecisionRecord, DecisionRecordPayload
    from warhammer40k_core.engine.stratagem_cost_choice_hooks import (
        SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE,
        stratagem_cost_choice_source_result,
    )

    if request.decision_type != SELECT_STRATAGEM_COST_MODIFIER_OPTION_DECISION_TYPE:
        return None
    source_result = stratagem_cost_choice_source_result(request)
    source_payload = source_result.payload
    if (
        not isinstance(source_payload, dict)
        or not isinstance(context := source_payload.get("context"), dict)
        or context.get("trigger_kind") not in _STRATAGEM_TRIGGERS
    ):
        return None
    matches = tuple(
        DecisionRecord.from_payload(cast(DecisionRecordPayload, event.payload))
        for event in event_records
        if event.event_type == "decision_recorded"
        and isinstance(event.payload, dict)
        and event.payload.get("result") == source_result.to_payload()
    )
    if len(matches) != 1 or not is_mortal_wound_stratagem_request(matches[0].request):
        raise GameLifecycleError("Mortal-wound Stratagem cost choice lost its parent.")
    return matches[0].request


def mortal_wound_stratagem_window_was_resolved(
    *,
    decisions: DecisionController,
    progress: MortalWoundApplicationProgress,
    allocation: MortalWoundStratagemAllocation | None = None,
) -> bool:
    return any(
        is_mortal_wound_stratagem_request(record.request)
        and isinstance(record.request.payload, dict)
        and isinstance(packet := record.request.payload.get(PROGRESS_KEY), dict)
        and packet.get("application_id") == progress.application_id
        and MortalWoundStratagemAllocation.from_request(record.request) == allocation
        and (
            allocation is None
            or packet.get("remaining_mortal_wounds") == progress.remaining_mortal_wounds
        )
        for record in decisions.records
    )


def authenticated_mortal_wound_stratagem_allocation(
    *,
    state: GameState,
    decisions: DecisionController,
    progress: MortalWoundApplicationProgress,
    allocation: MortalWoundStratagemAllocation,
    before_event: EventRecord,
) -> tuple[tuple[str, ...], MortalWoundAllocationPriority, MortalWoundModelDecision | None]:
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        MortalWoundModelDecision,
        mortal_wound_priority_selection,
    )

    model_ids, tier = mortal_wound_priority_selection(
        state=state,
        target_unit_instance_id=progress.target_unit_instance_id,
        priority_model_ids=progress.priority_model_ids,
        target_lineage=progress.target_lineage,
    )
    if allocation.model_request_id is None and model_ids == (allocation.model_id,):
        return model_ids, tier, None
    matches = tuple(
        record
        for record in decisions.records
        if record.request.request_id == allocation.model_request_id
    )
    events = decisions.event_log.records
    if len(matches) != 1 or not any(
        event.event_type == "decision_recorded" and event.payload == matches[0].to_payload()
        for event in events[: events.index(before_event)]
    ):
        raise GameLifecycleError("Mortal wound Stratagem allocation lacks its model choice.")
    (record,) = matches
    choice = MortalWoundModelDecision.from_result(request=record.request, result=record.result)
    if (
        choice.progress != progress
        or choice.selected_model_id != allocation.model_id
        or choice.player_id != progress.defender_player_id
        or choice.legal_model_ids != model_ids
        or choice.priority_tier is not tier
    ):
        raise GameLifecycleError("Mortal wound Stratagem model choice drifted.")
    return model_ids, tier, choice
