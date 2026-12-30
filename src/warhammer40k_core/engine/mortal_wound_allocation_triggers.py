"""Shared Select Model boundary and source-permission prevention execution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.damage_allocation import (
    FeelNoPainSource,
    MortalWoundApplication,
    feel_no_pain_roll_spec,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.mortal_wound_allocation_permissions import (
    MORTAL_WOUND_ALLOCATION_RULE_APPLIED_EVENT_TYPE,
    mortal_wound_allocation_preventions,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.dice import DiceRollManager
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        MortalWoundAllocationOccurrence,
        MortalWoundAllocationPriority,
    )


def record_mortal_wound_allocation_occurrence(
    *,
    state: GameState,
    decisions: DecisionController,
    application_id: str,
    wound_index: int,
    target_unit_instance_id: str,
    legal_model_ids: tuple[str, ...],
    priority_tier: MortalWoundAllocationPriority,
    selected_model_id: str,
    dice_manager: DiceRollManager | None,
    parent_request_id: str | None = None,
    parent_result_id: str | None = None,
    destruction_evidence: MortalWoundDestructionEvidence | None = None,
    source_context: JsonValue = None,
) -> tuple[MortalWoundAllocationOccurrence, tuple[FeelNoPainSource, ...], bool]:
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE,
        MortalWoundAllocationOccurrence,
        MortalWoundSelectionDisposition,
        mortal_wound_feel_no_pain_decline_allowed,
        mortal_wound_feel_no_pain_sources,
    )

    bindings = mortal_wound_allocation_preventions(state=state, model_instance_id=selected_model_id)
    sources = mortal_wound_feel_no_pain_sources(
        state=state,
        model_instance_id=selected_model_id,
        destruction_evidence=destruction_evidence,
        source_context=source_context,
    )
    decline_allowed = mortal_wound_feel_no_pain_decline_allowed(
        state=state, model_instance_id=selected_model_id
    )
    if len(sources) == 1 and not decline_allowed and dice_manager is None:
        raise GameLifecycleError("Mortal wound Feel No Pain resolution requires dice manager.")
    occurrence = MortalWoundAllocationOccurrence(
        occurrence_id=f"{application_id}:allocation:{wound_index:06d}",
        application_id=application_id,
        wound_index=wound_index,
        target_unit_instance_id=target_unit_instance_id,
        priority_tier=priority_tier,
        legal_model_ids=legal_model_ids,
        selected_model_id=selected_model_id,
        selection_disposition=(
            MortalWoundSelectionDisposition.SOLE_LEGAL_MODEL
            if parent_request_id is None
            else MortalWoundSelectionDisposition.PLAYER_DECISION
        ),
        parent_request_id=parent_request_id,
        parent_result_id=parent_result_id,
        feel_no_pain_sources=sources,
        feel_no_pain_decline_allowed=decline_allowed,
    )
    if any(
        event.event_type == MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE
        and isinstance(event.payload, dict)
        and event.payload.get("occurrence_id") == occurrence.occurrence_id
        for event in decisions.event_log.records
    ):
        raise GameLifecycleError("Mortal-wound allocation occurrence already exists.")
    decisions.event_log.append(MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE, occurrence.to_payload())
    executed_sources: list[FeelNoPainSource] = []
    for binding in bindings:
        decisions.event_log.append(
            MORTAL_WOUND_ALLOCATION_RULE_APPLIED_EVENT_TYPE,
            {
                "allocation_occurrence_id": occurrence.occurrence_id,
                "trigger_kind": TimingTriggerKind.MORTAL_WOUND_ALLOCATED.value,
                "permission_effect_id": binding.permission.effect_id,
                "source_rule_id": binding.permission.source_rule_id,
                "permission": binding.permission.to_payload(),
                "selected_model_id": selected_model_id,
                "feel_no_pain_source": binding.source.to_payload(),
            },
        )
        executed_sources.append(binding.source)
    base_sources = mortal_wound_feel_no_pain_sources(
        state=state,
        model_instance_id=selected_model_id,
        destruction_evidence=destruction_evidence,
        source_context=source_context,
        include_allocation_permissions=False,
    )
    resolved_sources = tuple(sorted((*base_sources, *executed_sources), key=lambda s: s.source_id))
    if resolved_sources != sources:
        raise GameLifecycleError("Mortal-wound allocation prevention execution drift.")
    return occurrence, resolved_sources, decline_allowed


def validate_mortal_wound_prevention_sources(
    *,
    application_id: str,
    defender_player_id: str,
    application: MortalWoundApplication,
    records: tuple[EventRecord, ...],
) -> None:
    """Use the grants recorded at allocation, before any subsequent loss of a bearer."""
    from warhammer40k_core.core.dice import DiceRollState
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        MORTAL_WOUND_APPLICATION_STARTED_EVENT,
    )
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE,
        MortalWoundAllocationOccurrence,
    )

    # The start is unique in the validated application inventory. Keep every
    # allocation as an interval boundary, including unprotected direct wounds.
    starts: list[int] = []
    positions: list[int] = []
    for i, event in enumerate(records):
        if (
            not isinstance(event.payload, dict)
            or event.payload.get("application_id") != application_id
        ):
            continue
        if event.event_type == MORTAL_WOUND_APPLICATION_STARTED_EVENT:
            starts.append(i)
        elif event.event_type == MORTAL_WOUND_MODEL_ALLOCATED_EVENT_TYPE:
            positions.append(i)
    if len(starts) != 1 or (positions and positions[0] <= starts[0]):
        raise GameLifecycleError("Mortal-wound prevention start drift.")
    allocations = tuple(
        MortalWoundAllocationOccurrence.from_payload(records[i].payload) for i in positions
    )
    lost = application.remaining_mortal_wounds_lost
    if len(allocations) != application.mortal_wounds - lost:
        raise GameLifecycleError("Mortal-wound prevention allocation count drift.")
    resolutions = application.feel_no_pain_resolutions
    if sum(item.ignored_wounds for item in resolutions) != application.ignored_mortal_wounds:
        raise GameLifecycleError("Mortal-wound prevention ignored total drift.")
    # Direct packets omit unprotected wounds. Routed packets record explicit declines.
    compact = len(resolutions) != len(allocations)
    if compact and (
        sum(bool(row.feel_no_pain_sources) for row in allocations) != len(resolutions)
        or any(
            row.parent_request_id is not None
            or len(row.feel_no_pain_sources) > 1
            or (row.feel_no_pain_sources and row.feel_no_pain_decline_allowed)
            for row in allocations
        )
    ):
        raise GameLifecycleError("Mortal-wound prevention choice inventory drift.")
    positions.append(len(records))
    outcomes = iter(resolutions)
    damaged: list[str] = []
    for index, row in enumerate(allocations):
        if (
            row.wound_index != index + 1
            or row.target_unit_instance_id != application.target_unit_instance_id
        ):
            raise GameLifecycleError("Mortal-wound allocation order drift.")
        if compact and not row.feel_no_pain_sources:
            damaged.append(row.selected_model_id)
            continue
        result = next(outcomes)
        if result.requested_wounds != 1:
            raise GameLifecycleError("Mortal-wound prevention count drift.")
        if not result.ignored_wounds:
            damaged.append(row.selected_model_id)
        if result.source is None:
            if row.feel_no_pain_sources and not row.feel_no_pain_decline_allowed:
                raise GameLifecycleError("Mandatory mortal-wound prevention was declined.")
            continue
        if result.source not in row.feel_no_pain_sources:
            raise GameLifecycleError("Mortal-wound prevention source drift.")
        (roll,) = result.rolls
        expected = feel_no_pain_roll_spec(
            source=result.source,
            player_id=defender_player_id,
            model_instance_id=row.selected_model_id,
            wound_index=1,
        )
        original = roll.roll_state.original_result
        if original.spec != expected or roll.roll_state != DiceRollState.from_result(original):
            raise GameLifecycleError("Mortal-wound prevention roll owner drift.")
        # Consecutive saves can have the same actor, source and outcome. Bind
        # each die to the interval for its wound, allowing decisions in between.
        matches = [
            event
            for event in records[positions[index] + 1 : positions[index + 1]]
            if event.event_type == "dice_rolled"
            and isinstance(event.payload, dict)
            and event.payload.get("roll_id") == original.roll_id
        ]
        if len(matches) != 1 or canonical_json(matches[0].payload) != canonical_json(
            original.to_payload()
        ):
            raise GameLifecycleError("Mortal-wound prevention roll history drift.")
    if damaged != [item.model_instance_id for item in application.applications]:
        raise GameLifecycleError("Mortal-wound prevention damage recipient drift.")
    if (
        lost
        and allocations
        and (
            not application.applications
            or not application.applications[-1].destroyed
            or application.applications[-1].model_instance_id != allocations[-1].selected_model_id
        )
    ):
        raise GameLifecycleError("Mortal-wound prevention premature loss.")
