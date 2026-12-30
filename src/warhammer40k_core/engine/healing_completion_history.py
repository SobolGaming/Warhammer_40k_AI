"""Bind completed healing to the ordered steps after provider-specific checks."""

from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.healing import (
    SELECT_HEALING_MODEL_DECISION_TYPE,
    HealingEffect,
    HealingEffectPayload,
    HealingModelSelection,
    HealingStepKind,
    healing_effect_from_request,
)
from warhammer40k_core.engine.healing_revival import healing_effect_from_revival_request
from warhammer40k_core.engine.mutation_decision_authority import validate_mutation_decision_closure
from warhammer40k_core.engine.phase import GameLifecycleError


def validate_completed_healing(
    events: tuple[EventRecord, ...], records: tuple[DecisionRecord, ...]
) -> None:
    pending: dict[str, list[tuple[int, dict[str, JsonValue]]]] = {}
    selections = {
        r.record_id: r
        for r in records
        if r.request.decision_type == SELECT_HEALING_MODEL_DECISION_TYPE
    }
    selected: dict[str, DecisionRecord] = {}
    for index, event in enumerate(events):
        if (
            selections
            and event.event_type == "decision_recorded"
            and isinstance(event.payload, dict)
        ):
            record_id = event.payload.get("record_id")
            if isinstance(record_id, str) and record_id in selections:
                choice = selections[record_id]
                issued = healing_effect_from_request(request=choice.request)
                selected[issued.effect_id] = choice
        if event.event_type == "healing_resolved":
            _validate_healing_completion(event.payload, pending, events, records)
        elif event.event_type == "healing_step_resolved":
            row = event.payload
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("effect_id"), str)
                or not isinstance(row.get("step"), dict)
            ):
                raise GameLifecycleError("Healing step requires an effect and typed step.")
            identity = cast(str, row["effect_id"])
            prior = selected.pop(identity, None)
            step = cast(dict[str, JsonValue], row["step"])
            if step.get("step_kind") != HealingStepKind.REVIVE_MODEL.value:
                links = (step.get("request_id"), step.get("result_id"))
                if prior is None:
                    if links != (None, None) or step.get("step_kind") not in {
                        HealingStepKind.HEAL_WOUND.value,
                        HealingStepKind.NO_EFFECT.value,
                    }:
                        raise GameLifecycleError("Healing step lacks a current selection.")
                elif links != (prior.request.request_id, prior.result.result_id):
                    raise GameLifecycleError("Healing wound lost its selection.")
            pending.setdefault(identity, []).append((index, row))
    for rows in pending.values():
        last = rows[-1][1]
        if (
            len(rows) == last.get("amount")
            or cast(dict[str, JsonValue], last["step"]).get("step_kind")
            == HealingStepKind.FINISH.value
        ):
            raise GameLifecycleError("Healing completion missing after terminal step.")


def _validate_healing_completion(
    payload: JsonValue,
    pending: dict[str, list[tuple[int, dict[str, JsonValue]]]],
    events: tuple[EventRecord, ...],
    records: tuple[DecisionRecord, ...],
) -> None:
    if (
        not isinstance(payload, dict)
        or set(payload) != {"completed", "effect"}
        or payload["completed"] is not True
        or not isinstance(payload["effect"], dict)
    ):
        raise GameLifecycleError("Healing completion requires a completed effect.")
    raw = payload["effect"]
    try:
        effect = HealingEffect.from_payload(cast(HealingEffectPayload, raw))
    except (TypeError, KeyError) as exc:
        raise GameLifecycleError("Malformed completed healing effect.") from exc
    if not effect.is_complete() or canonical_json(effect.to_payload()) != canonical_json(raw):
        raise GameLifecycleError("Healing completion is incomplete or noncanonical.")
    rows = pending.pop(effect.effect_id, [])
    if len(rows) != len(effect.resolved_steps):
        raise GameLifecycleError("Healing completion step count drifted.")
    for offset, ((index, row), step) in enumerate(zip(rows, effect.resolved_steps, strict=True)):
        if any(
            key not in row or canonical_json(row[key]) != canonical_json(raw[key])
            for key in (
                "effect_id",
                "target_unit_instance_id",
                "amount",
                "source_rule_id",
                "source_context",
            )
        ) or canonical_json(row["step"]) != canonical_json(step.to_payload()):
            raise GameLifecycleError("Healing completion differs from the recorded step.")
        if step.request_id is None and step.result_id is None:
            continue
        if step.request_id is None or step.result_id is None:
            raise GameLifecycleError("Healing completion lacks paired decision identities.")
        record = validate_mutation_decision_closure(
            event_records=events,
            decision_records=records,
            mutation_index=index,
            request_id=step.request_id,
            result_id=step.result_id,
        )
        if step.step_kind is HealingStepKind.REVIVE_MODEL:
            issued = healing_effect_from_revival_request(request=record.request)
        else:
            issued = healing_effect_from_request(request=record.request)
            choice = HealingModelSelection.from_result(request=record.request, result=record.result)
            expected_kind = (
                step.step_kind
                if step.step_kind in {HealingStepKind.FINISH, HealingStepKind.HEAL_WOUND}
                else HealingStepKind.REVIVE_MODEL
            )
            if (
                step.step_kind is HealingStepKind.NO_EFFECT
                or choice.selection_kind is not expected_kind
            ):
                raise GameLifecycleError("Healing step kind differs from the recorded selection.")
            if choice.selected_model_id != step.model_instance_id:
                raise GameLifecycleError("Healing recipient differs from the recorded selection.")
        prefix = replace(effect, resolved_steps=effect.resolved_steps[:offset])
        if canonical_json(prefix.to_payload()) != canonical_json(issued.to_payload()):
            raise GameLifecycleError("Healing completion differs from its issued prefix.")
