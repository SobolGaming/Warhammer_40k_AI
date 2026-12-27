"""Keep non-spilling attack casualties in place through their retention decision."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_state import AttackSequence
    from warhammer40k_core.engine.damage_allocation import MortalWoundApplicationProgress
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.dice import DiceRollManager
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.model_destruction_cause_authority import (
        ModelDestructionCauseAuthority,
    )
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )
    from warhammer40k_core.engine.phase import LifecycleStatus
    from warhammer40k_core.engine.retained_destruction_state import RetainedModelDestruction


def packet(evidence: MortalWoundDestructionEvidence | None, context: JsonValue, rule: str) -> bool:
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.weapon_abilities import DEVASTATING_WOUNDS_RULE_ID

    return (
        evidence is not None
        and evidence.destruction_source_kind is DestructionSourceKind.ATTACK
        and rule == DEVASTATING_WOUNDS_RULE_ID
        and evidence.source_step == "devastating_wounds"
        and isinstance(context, dict)
        and context.get("source_kind") == "devastating_wounds"
        and context.get("source_permission") is None
        and isinstance(context.get("sequence_id"), str)
    )


def should_retain(state: GameState, progress: MortalWoundApplicationProgress, model: str) -> bool:
    if progress.spill_over or not packet(
        progress.destruction_evidence, progress.source_context, progress.source_rule_id
    ):
        return False
    from warhammer40k_core.engine.retained_attack_grants import (
        destruction_reaction_sources_for_model,
    )
    from warhammer40k_core.engine.retained_attack_permissions import RETAINED_ATTACK_REACTION_KINDS

    return any(
        s.reaction_kind in RETAINED_ATTACK_REACTION_KINDS
        for s in destruction_reaction_sources_for_model(state=state, model_instance_id=model)
    )


def retained_progress(progress: MortalWoundApplicationProgress) -> bool:
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event

    if progress.destruction_evidence is None:
        return True
    return (
        not progress.spill_over
        and progress.remaining_mortal_wounds == 0
        and len(progress.logical_death_events) == 1
        and packet(progress.destruction_evidence, progress.source_context, progress.source_rule_id)
        and model_logical_death_record_from_event(
            progress.logical_death_events[0]
        ).placement_retained
    )


def reserve(state: GameState, progress: MortalWoundApplicationProgress) -> None:
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldRemovalKind,
        ModelRemovalRecord,
    )
    from warhammer40k_core.engine.model_destruction_cause_producers import (
        record_mortal_wound_model_destruction_cause,
    )

    evidence = progress.destruction_evidence
    (placement,) = progress.destroyed_model_placements
    if evidence is None or not should_retain(state, progress, placement.model_instance_id):
        raise GameLifecycleError("Retained mortal has no attack source.")
    record_mortal_wound_model_destruction_cause(
        state=state,
        application_id=progress.application_id,
        source_rule_id=progress.source_rule_id,
        source_context=progress.source_context,
        application_payload=cast(JsonValue, progress.to_application().to_payload()),
        evidence=evidence,
        model_instance_id=placement.model_instance_id,
        physical_unit_instance_id=placement.unit_instance_id,
        rules_unit_instance_id=progress.target_unit_instance_id,
        logical_death_event=progress.logical_death_events[0],
        destroyed_model_placement=placement,
        removal_record=ModelRemovalRecord(
            model_instance_id=placement.model_instance_id,
            removal_kind=BattlefieldRemovalKind.DESTROYED,
            source_phase=evidence.parent_battle_phase.value,
            source_step=evidence.source_step,
            source_rule_id=progress.source_rule_id,
            source_event_id=progress.application_id,
        ),
        pending=True,
    )


def pending(
    state: GameState, sequence: AttackSequence
) -> tuple[ModelDestructionCauseAuthority, ...]:
    from warhammer40k_core.engine.model_destruction_cause_authority import ModelDestructionCauseKind

    return tuple(
        c
        for c in state.model_destruction_cause_authorities
        if not c.source_authority_finalized
        and c.cause_kind is ModelDestructionCauseKind.MORTAL_WOUND
        and isinstance(ctx := c.producer_context.get("source_context"), dict)
        and ctx.get("sequence_id") == sequence.sequence_id
    )


def finish(
    state: GameState, decisions: DecisionController, cause: ModelDestructionCauseAuthority
) -> None:
    from warhammer40k_core.engine.destruction_removal import remove_destroyed_model_from_battlefield
    from warhammer40k_core.engine.model_destruction_cause_authority import (
        finalize_model_destruction_cause,
    )
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_application,
        parse_mortal_wound_destruction_evidence,
    )
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        record_finalized_mortal_wound_application_destructions,
    )
    from warhammer40k_core.engine.weapon_abilities import DEVASTATING_WOUNDS_RULE_ID

    context = cause.producer_context
    placement = model_logical_death_record_from_event(
        cause.logical_death_event
    ).destroyed_model_placement
    remove_destroyed_model_from_battlefield(state=state, model_instance_id=cause.model_instance_id)
    finalize_model_destruction_cause(
        state, cause_id=cause.cause_id, producer_context=context, source_event_records=()
    )
    record_finalized_mortal_wound_application_destructions(
        state=state,
        decisions=decisions,
        application_id=cause.producer_id,
        source_rule_id=DEVASTATING_WOUNDS_RULE_ID,
        source_context=context["source_context"],
        application=parse_mortal_wound_application(context["application"]),
        evidence=parse_mortal_wound_destruction_evidence(context["destruction_evidence"]),
        destroyed_model_placements=(placement,),
        logical_death_events=(cause.logical_death_event,),
    )


def resolve(
    state: GameState,
    decisions: DecisionController,
    manager: DiceRollManager,
    sequence: AttackSequence,
) -> LifecycleStatus | None:
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_destruction_evidence,
    )
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event
    from warhammer40k_core.engine.retained_attack_grants import (
        destruction_reaction_sources_for_model,
    )
    from warhammer40k_core.engine.retained_destruction_selection import (
        offer_fight_on_death_retention,
    )
    from warhammer40k_core.engine.retained_destruction_state import (
        DestructionOwnerKind,
        RetainedDestructionStage,
        retained_destruction_for_model,
    )

    for cause in pending(state, sequence):
        mid = cause.model_instance_id
        placement = model_logical_death_record_from_event(
            cause.logical_death_event
        ).destroyed_model_placement
        evidence = parse_mortal_wound_destruction_evidence(
            cause.producer_context["destruction_evidence"]
        )
        status = offer_fight_on_death_retention(
            state=state,
            decisions=decisions,
            manager=manager,
            owner_kind=DestructionOwnerKind.ATTACK_MORTAL,
            owner_context=owner(cause, sequence.attacks_resolved_event_id),
            model_instance_id=mid,
            placement=placement,
            sources=destruction_reaction_sources_for_model(state=state, model_instance_id=mid),
            provenance=evidence.destruction_attribution.destruction_provenance,
        )
        if status is not None:
            return status
        record = retained_destruction_for_model(state=state, model_instance_id=mid)
        if record is None:
            raise GameLifecycleError("Deferred mortal lost its registered reaction.")
        if record.stage is not RetainedDestructionStage.WAITING:
            finish(state, decisions, cause)
    return None


def owner(cause: ModelDestructionCauseAuthority, boundary: str | None) -> dict[str, JsonValue]:
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_destruction_evidence,
    )

    ctx = cause.producer_context
    ev = parse_mortal_wound_destruction_evidence(ctx["destruction_evidence"])
    source = ctx["source_context"]
    if not isinstance(source, dict) or not boundary:
        raise GameLifecycleError("Retained packet requires its attack boundary.")
    return {
        "attacks_resolved_event_id": boundary,
        "sequence_id": source["sequence_id"],
        "source_phase": ev.action_phase.value,
        "attacker_player_id": ev.destroying_player_id,
        "attacking_unit_instance_id": ev.source_rules_unit_instance_id,
        "destruction_evidence": ctx["destruction_evidence"],
    }


def validate_packet(
    state: GameState,
    cause: ModelDestructionCauseAuthority,
    records: tuple[EventRecord, ...],
    record: RetainedModelDestruction | None = None,
) -> None:
    from warhammer40k_core.engine.battlefield_state import (
        BattlefieldRemovalKind,
        ModelRemovalRecord,
    )
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_application,
        parse_mortal_wound_destruction_evidence,
    )
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        mortal_wound_application_authority_inventory,
    )
    from warhammer40k_core.engine.weapon_abilities import DEVASTATING_WOUNDS_RULE_ID

    ctx = cause.producer_context
    auth = mortal_wound_application_authority_inventory(
        event_records=records, game_id=state.game_id
    ).get(cause.producer_id)
    source = ctx.get("source_context")
    if auth is None or not isinstance(source, dict):
        raise GameLifecycleError("Deferred packet lacks its opening authority.")
    start, a = auth
    ev = parse_mortal_wound_destruction_evidence(ctx.get("destruction_evidence"))
    application = parse_mortal_wound_application(ctx.get("application"))
    death = model_logical_death_record_from_event(cause.logical_death_event)
    attack_id = ev.destruction_attribution.destruction_provenance.attack_context_id
    seq = source.get("sequence_id")
    target = cause.rules_unit_instance_id
    if (
        not packet(ev, source, a.source_rule_id)
        or a.spill_over
        or application.spill_over
        or a.destruction_evidence != ev
        or canonical_json(source) != canonical_json(a.source_context)
        or a.target_unit_instance_id != target
        or source.get("target_unit_instance_id") != target
        or source.get("attacking_unit_instance_id") != ev.source_rules_unit_instance_id
        or source.get("attack_context_ids") != [attack_id]
        or a.mortal_wounds != application.mortal_wounds
        or application.target_unit_instance_id != target
        or ctx.get("source_rule_id") != DEVASTATING_WOUNDS_RULE_ID
        or a.application_id != f"{seq}:devastating-wounds:{attack_id}:mortal-wounds"
        or cause.parent_cause_ids
        or not death.placement_retained
        or death.destroyed_model_placement.player_id != a.defender_player_id
        or [d.model_instance_id for d in application.applications if d.destroyed]
        != [cause.model_instance_id]
        or ctx.get("removal_record")
        != ModelRemovalRecord(
            model_instance_id=cause.model_instance_id,
            removal_kind=BattlefieldRemovalKind.DESTROYED,
            source_phase=ev.parent_battle_phase.value,
            source_step=ev.source_step,
            source_rule_id=a.source_rule_id,
            source_event_id=cause.producer_id,
        ).to_payload()
    ):
        raise GameLifecycleError("Deferred mortal-wound source authority drift.")
    expected: dict[str, JsonValue] = {
        "sequence_id": seq,
        "attacking_unit_instance_id": ev.source_rules_unit_instance_id,
        "target_unit_instance_id": target,
        "attack_context_ids": [attack_id],
        "mortal_wounds": a.mortal_wounds,
        "mortal_wound_application": ctx["application"],
        "source_rule_id": a.source_rule_id,
    }
    applied = [
        i
        for i, e in enumerate(records)
        if e.event_type == "devastating_wounds_mortal_wounds_applied"
        and isinstance(e.payload, dict)
        and e.payload.get("sequence_id") == seq
        and e.payload.get("attack_context_ids") == [attack_id]
    ]
    if (
        len(applied) != 1
        or canonical_json(records[applied[0]].payload) != canonical_json(expected)
        or cause.logical_death_event not in records[records.index(start) + 1 : applied[0]]
    ):
        raise GameLifecycleError("Deferred mortal-wound application packet drift.")
    if record is not None:
        boundaries = [
            (i, e)
            for i, e in enumerate(records)
            if e.event_type == "attack_sequence_attacks_resolved"
            and isinstance(e.payload, dict)
            and e.payload.get("sequence_id") == seq
        ]
        if len(boundaries) != 1 or boundaries[0][0] <= applied[0]:
            raise GameLifecycleError("Deferred mortal-wound attack boundary drift.")
        from warhammer40k_core.engine.attack_sequence_destruction_boundary import (
            CORE_DESTROYED_TIMING_RULE_ID,
        )

        direct_count = sum(
            e.event_type == "attack_model_destruction_deferred"
            and isinstance(e.payload, dict)
            and e.payload.get("sequence_id") == seq
            and e.payload.get("timing_rule_id") == CORE_DESTROYED_TIMING_RULE_ID
            for e in records[: boundaries[0][0]]
        )
        boundary = boundaries[0][1]
        wanted = owner(cause, boundary.event_id)
        if (
            canonical_json(wanted) != canonical_json(record.owner_context)
            or record.placement != death.destroyed_model_placement
            or not isinstance(boundary.payload, dict)
            or boundary.payload.get("timing_rule_id") != CORE_DESTROYED_TIMING_RULE_ID
            or type(boundary.payload.get("pending_destruction_count")) is not int
            or boundary.payload["pending_destruction_count"] != direct_count
            or boundary.payload.get("attacker_player_id") != ev.destroying_player_id
            or boundary.payload.get("attacking_unit_instance_id")
            != ev.source_rules_unit_instance_id
            or any(
                e.event_type == "attack_sequence_completed"
                and isinstance(e.payload, dict)
                and e.payload.get("sequence_id") == seq
                for e in records[applied[0] :]
            )
        ):
            raise GameLifecycleError("Deferred mortal-wound retention owner drift.")


def validated_deaths(progress: MortalWoundApplicationProgress) -> tuple[EventRecord, ...]:
    from warhammer40k_core.engine.mortal_wound_logical_death import (
        validate_mortal_wound_logical_death_progress,
    )

    if progress.target_lineage is not None and progress.target_lineage.is_unplaced:
        if progress.destruction_evidence is not None:
            raise GameLifecycleError(
                "Unplaced mortal-wound progress cannot use battlefield destruction evidence."
            )
        if progress.destroyed_model_placements or progress.logical_death_events:
            raise GameLifecycleError(
                "Unplaced mortal-wound progress cannot contain placed-model death evidence."
            )
        return ()
    return validate_mortal_wound_logical_death_progress(
        binding=progress.logical_death_cause_binding,
        logical_death_events=progress.logical_death_events,
        destroyed_damage_application_payloads=tuple(
            cast(JsonValue, d.to_payload()) for d in progress.applications if d.destroyed
        ),
        placement_retained=retained_progress(progress),
    )


def require_retained_source(
    cause: ModelDestructionCauseAuthority,
) -> MortalWoundDestructionEvidence:
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_destruction_evidence,
    )
    from warhammer40k_core.engine.weapon_abilities import DEVASTATING_WOUNDS_RULE_ID

    ctx = cause.producer_context
    evidence = parse_mortal_wound_destruction_evidence(ctx.get("destruction_evidence"))
    if ctx.get("source_rule_id") != DEVASTATING_WOUNDS_RULE_ID or not packet(
        evidence, ctx.get("source_context"), DEVASTATING_WOUNDS_RULE_ID
    ):
        raise GameLifecycleError("Finalized mortal-wound logical death cannot retain placement.")
    return evidence


def pending_phase(cause: ModelDestructionCauseAuthority) -> JsonValue:
    from warhammer40k_core.engine.model_destruction_cause_authority import ModelDestructionCauseKind

    if cause.cause_kind is ModelDestructionCauseKind.MORTAL_WOUND:
        return require_retained_source(cause).parent_battle_phase.value
    return cause.producer_context.get("source_phase")


def validate_if_retained(
    state: GameState, cause: ModelDestructionCauseAuthority, records: tuple[EventRecord, ...]
) -> bool:
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event

    if model_logical_death_record_from_event(cause.logical_death_event).placement_retained:
        validate_packet(state, cause, records)
        return not cause.source_authority_finalized
    if not cause.source_authority_finalized:
        raise GameLifecycleError("Mortal-wound destruction cause authority drift.")
    return False


def attack_origin(
    state: GameState,
    cause: ModelDestructionCauseAuthority,
    before_boundary: tuple[EventRecord, ...],
    sequence_id: str,
) -> dict[str, JsonValue] | None:
    """Bind an earlier casualty only to its own root attack, never collateral."""
    from warhammer40k_core.engine.model_destruction_cause_authority import ModelDestructionCauseKind

    if cause.parent_cause_ids:
        return None
    context = cause.producer_context
    if cause.cause_kind is ModelDestructionCauseKind.ATTACK_DAMAGE:
        return context if context.get("sequence_id") == sequence_id else None
    source = context.get("source_context")
    if (
        cause.cause_kind is not ModelDestructionCauseKind.MORTAL_WOUND
        or not isinstance(source, dict)
        or source.get("sequence_id") != sequence_id
    ):
        return None
    from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
    from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
        parse_mortal_wound_destruction_evidence,
    )

    ev = parse_mortal_wound_destruction_evidence(context.get("destruction_evidence"))
    if ev.destruction_source_kind is not DestructionSourceKind.ATTACK:
        return None
    validate_packet(state, cause, before_boundary)
    return {
        "sequence_id": sequence_id,
        "attacker_player_id": ev.destroying_player_id,
        "attacking_unit_instance_id": ev.source_rules_unit_instance_id,
        "source_phase": ev.action_phase.value,
    }
