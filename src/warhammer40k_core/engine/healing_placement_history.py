"""Verify the recorded healing placement against its physical transition."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.healing import HealingStep


def validate_healing_revival_placement_result(
    *,
    record: DecisionRecord,
    step: HealingStep,
) -> None:
    from warhammer40k_core.engine.movement_proposals import (
        PlacementProposalPayload,
        PlacementProposalPayloadPayload,
    )

    if step.transition_batch is None or len(step.transition_batch.placements) != 1:
        raise GameLifecycleError("Healing restoration requires one placement mutation.")
    try:
        submission = PlacementProposalPayload.from_payload(
            cast(PlacementProposalPayloadPayload, record.result.payload)
        )
        unit_placement = submission.require_unit_placement()
    except (KeyError, TypeError) as exc:
        raise GameLifecycleError("Healing restoration placement decision is invalid.") from exc
    if submission.proposal_request_id != record.request.request_id:
        raise GameLifecycleError("Healing restoration proposal request identity drift.")
    if len(unit_placement.model_placements) != 1:
        raise GameLifecycleError("Healing restoration must place exactly one model.")
    placed_model = unit_placement.model_placements[0]
    transition = step.transition_batch.placements[0]
    if (
        placed_model.model_instance_id != step.model_instance_id
        or transition.model_instance_id != step.model_instance_id
        or transition.pose != placed_model.pose
    ):
        raise GameLifecycleError("Healing restoration placement mutation drift.")


def validate_selection_links(
    *, placement: dict[str, JsonValue], prior: Iterable[DecisionRecord]
) -> None:
    from warhammer40k_core.engine.healing import SELECT_HEALING_MODEL_DECISION_TYPE

    keys = ("source_selection_request_id", "source_selection_result_id")
    if not all(k in placement for k in keys):
        raise GameLifecycleError("Healing restoration lacks selection fields.")
    if any(placement[k] is not None for k in keys):
        return
    for record in prior:
        if record.request.decision_type != SELECT_HEALING_MODEL_DECISION_TYPE:
            continue
        selection = record.request.payload
        if (
            isinstance(selection, dict)
            and selection.get("effect") == placement["effect"]
            and selection.get("step_index") == placement["step_index"]
        ):
            raise GameLifecycleError("Healing restoration lost its selection.")
