from __future__ import annotations

from typing import cast

from warhammer40k_core.engine.destruction_provenance import (
    DestructionSourceKind,
    ModelDestructionAttribution,
)
from warhammer40k_core.engine.event_log import EventRecord, JsonValue
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MORTAL_WOUND_MODEL_DESTRUCTIONS_FINALIZED_EVENT,
    MortalWoundDestructionEvidence,
    MortalWoundDestructionEvidencePayload,
    MortalWoundDestructionFinalizationKind,
    mortal_wound_destruction_finalization_kind_from_event,
)
from warhammer40k_core.engine.phase import GameLifecycleError


def validate_materialization_destruction_history(events: tuple[EventRecord, ...]) -> dict[str, int]:
    """Bind casualties to completed packets and index Hazardous aggregate positions."""
    by_id = {event.event_id: (index, event) for index, event in enumerate(events)}
    if len(by_id) != len(events):
        raise GameLifecycleError("Catalog materialization event identities are duplicated.")
    completions: dict[str, tuple[int, dict[str, JsonValue], DestructionSourceKind]] = {}
    for index, event in enumerate(events):
        if event.event_type != MORTAL_WOUND_MODEL_DESTRUCTIONS_FINALIZED_EVENT:
            continue
        payload = _object(event.payload)
        context = _object(payload.get("source_context"))
        kind = mortal_wound_destruction_finalization_kind_from_event(event)
        evidence = MortalWoundDestructionEvidence.from_payload(
            cast(
                MortalWoundDestructionEvidencePayload, _object(payload.get("destruction_evidence"))
            )
        )
        application_id = _identifier(payload.get("application_id"))
        if application_id in completions:
            raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        model_ids = _identifiers(payload.get("destroyed_model_instance_ids"))
        event_ids = _identifiers(payload.get("model_destroyed_event_ids"))
        if len(model_ids) != len(event_ids):
            raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        for model_id, event_id in zip(model_ids, event_ids, strict=True):
            if event_id not in by_id:
                raise GameLifecycleError("Catalog materialization destruction evidence drift.")
            source_index, source = by_id[event_id]
            casualty = _object(source.payload)
            producer_matches = (
                casualty.get("mortal_wound_application_id") == application_id
                and casualty.get("source_rule_id") == payload.get("source_rule_id")
                and casualty.get("source_context") == context
                if kind is MortalWoundDestructionFinalizationKind.APPLICATION_PACKET
                else context.get("model_destroyed_event_id") == event_id and len(event_ids) == 1
            )
            if (
                source_index >= index
                or source.event_type != "model_destroyed"
                or casualty.get("model_instance_id") != model_id
                or not producer_matches
                or casualty.get("sequence_id") != context.get("sequence_id")
                or ModelDestructionAttribution.from_model_destroyed_payload(casualty)
                != evidence.destruction_attribution
            ):
                raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        completions[application_id] = (index, payload, evidence.destruction_source_kind)
    aggregated: dict[str, int] = {}
    for index, event in enumerate(events):
        if event.event_type != "hazardous_mortal_wounds_applied":
            continue
        payload = _object(event.payload)
        application = payload.get("mortal_wound_application")
        if not isinstance(application, dict):
            raise GameLifecycleError("Catalog materialization Hazardous evidence is malformed.")
        applications = application.get("applications")
        if not isinstance(applications, list):
            raise GameLifecycleError("Catalog materialization Hazardous evidence is malformed.")
        for damage in applications:
            if not isinstance(damage, dict):
                raise GameLifecycleError("Catalog materialization Hazardous evidence is malformed.")
            if damage.get("destroyed") is True and type(damage.get("model_instance_id")) is not str:
                raise GameLifecycleError(
                    "Catalog materialization model_instance_id must be a string."
                )
        sequence_id = _identifier(payload.get("sequence_id"))
        packet = completions.get(f"{sequence_id}:hazardous:mortal-wounds")
        if packet is None:
            raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        finalized, completion, source_kind = packet
        if (
            finalized >= index
            or source_kind is not DestructionSourceKind.HAZARDOUS
            or completion.get("application") != application
        ):
            raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        context = _object(completion.get("source_context"))
        if any(
            payload.get(field) != context.get(field)
            for field in (
                "sequence_id",
                "attacking_unit_instance_id",
                "source_phase",
                "hazardous_weapon_instance_ids",
                "hazardous_weapon_profile_ids",
                "failed_hazardous_weapon_instance_ids",
                "hazardous_roll_state",
                "mortal_wounds_per_failed_roll",
                "mortal_wounds",
            )
        ):
            raise GameLifecycleError("Catalog materialization destruction evidence drift.")
        event_ids = _identifiers(completion.get("model_destroyed_event_ids"))
        if aggregated.keys() & set(event_ids):
            raise GameLifecycleError("Catalog materialization duplicate Hazardous casualties.")
        aggregated.update(dict.fromkeys(event_ids, index))
    return aggregated


def _object(value: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError("Catalog materialization mortal-wound evidence is malformed.")
    return value


def _identifier(value: JsonValue) -> str:
    if type(value) is not str or not value:
        raise GameLifecycleError("Catalog materialization destruction evidence drift.")
    return value


def _identifiers(value: JsonValue) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise GameLifecycleError("Catalog materialization destruction evidence drift.")
    identifiers = tuple(_identifier(item) for item in value)
    if len(set(identifiers)) != len(identifiers):
        raise GameLifecycleError("Catalog materialization destruction evidence drift.")
    return identifiers


def catalog_attack_casualties(
    records: tuple[EventRecord, ...],
    completion_index: int,
    sequence: str,
    *,
    cutoff: int,
    aggregated: dict[str, int],
) -> dict[int, dict[str, JsonValue]]:
    """Attack damage precedes completion. Hazardous is resolved in its aftermath."""
    # Require uniqueness across the entire log. Only aggregates already
    # recorded at this boundary can authorize the pending roll or handoff.
    result: dict[int, dict[str, JsonValue]] = {}
    for index, event in enumerate(records[:cutoff]):
        if event.event_type != "model_destroyed":
            continue
        casualty = _object(event.payload)
        if casualty.get("sequence_id") != sequence:
            continue
        kind = ModelDestructionAttribution.from_model_destroyed_payload(
            casualty
        ).destruction_provenance.destruction_source_kind
        if kind is DestructionSourceKind.HAZARDOUS:
            if (
                index <= completion_index
                or event.event_id not in aggregated
                or aggregated[event.event_id] >= cutoff
            ):
                raise GameLifecycleError("Catalog materialization Hazardous completion drift.")
        elif kind is not DestructionSourceKind.ATTACK:
            continue
        elif index >= completion_index:
            raise GameLifecycleError("Catalog materialization attack completion drift.")
        result[index] = casualty
    return result


def casualty_timing_matches(
    records: tuple[EventRecord, ...], index: int, payload: dict[str, JsonValue]
) -> bool:
    """The damage writer owns the action clock. The destruction trigger owns the parent clock."""
    from warhammer40k_core.engine.rule_trigger_state import (
        RuleTrigger,
        RuleTriggerKind,
        RuleTriggerPayload,
    )

    death = records[index]
    data = _object(death.payload)
    if index + 1 >= len(records) or records[index + 1].event_type != "rule_trigger_observed":
        return False
    observed = _object(records[index + 1].payload)
    trigger = RuleTrigger.from_payload(cast(RuleTriggerPayload, observed))
    context = trigger.context
    # Ordinary damage records the attack phase while finalized mortal wounds
    # record the enclosing battle phase, including during out-of-phase attacks.
    mortal = "mortal_wound_application_id" in data
    return (
        trigger.kind is RuleTriggerKind.MODEL_DESTRUCTION
        and isinstance(context, dict)
        and context.get("trigger_event_id") == death.event_id
        and context.get("turn_player_id") == _identifier(data.get("active_player_id"))
        and context.get("game_id") == data.get("game_id") == payload["game_id"]
        and type(context.get("battle_round")) is int
        and type(data.get("battle_round")) is int
        and context["battle_round"] == data["battle_round"] == payload["battle_round"]
        and context.get("phase") == payload["parent_battle_phase"]
        and data.get("damage_kind") == ("mortal" if mortal else "normal")
        and data.get("phase") == payload["parent_battle_phase" if mortal else "action_phase"]
    )


def validate_materialization_roll_casualty(
    *,
    records: tuple[EventRecord, ...],
    roll_index: int,
    completion_index: int,
    attack_sequence_id: str,
    destroyed_model_id: str,
    eligible_sources: tuple[DestructionSourceKind, ...],
    payload: dict[str, JsonValue],
) -> None:
    """Authenticate the same casualty before pending placement and during replay."""
    from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence

    earlier = records[:roll_index]
    attacks = completed_attack_sequence(event_records=earlier, sequence_id=attack_sequence_id)
    casualties = catalog_attack_casualties(
        records,
        completion_index,
        attack_sequence_id,
        cutoff=roll_index,
        aggregated=validate_materialization_destruction_history(records),
    )
    matches_by_id = [
        i for i, data in casualties.items() if data.get("model_instance_id") == destroyed_model_id
    ]
    if len(matches_by_id) != 1:
        raise GameLifecycleError("Catalog materialization destruction evidence drift.")
    (death_index,) = matches_by_id
    attribution = ModelDestructionAttribution.from_model_destroyed_payload(casualties[death_index])
    if attribution.destruction_provenance.destruction_source_kind not in eligible_sources:
        raise GameLifecycleError("Catalog materialization destruction evidence drift.")
    if payload["action_phase"] != attacks.source_phase.value or not casualty_timing_matches(
        earlier, death_index, payload
    ):
        raise GameLifecycleError("Catalog materialization roll timing drift.")
