"""19.04 keeps attached-unit ability sources through their destroying attacks.

This semantic lifetime grants no physical presence or right to act. Special
Fight/Shoot-on-death retention remains owned by retained_destruction_state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_request import DecisionRequest
    from warhammer40k_core.engine.event_log import EventRecord
    from warhammer40k_core.engine.fight_model_authority_history import ModelAuthorityTimeline
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
        MortalWoundDestructionEvidence,
    )

ATTACK_ABILITY_SOURCE_RULE_ID = "rule:19:19.04:1"
ATTACK_ABILITY_SOURCE_KIND = "attack_scoped_attached_ability_source"
ATTACK_ABILITY_SOURCE_RETAINED_EVENT = "attack_ability_source_retained"
ATTACK_ABILITY_SOURCE_EXPIRED_EVENT = "attack_ability_sources_expired"
_identifier = IdentifierValidator(GameLifecycleError)


def retain_attack_mortal_ability_source(
    *,
    state: GameState,
    decisions: DecisionController,
    evidence: MortalWoundDestructionEvidence | None,
    source_context: JsonValue,
    model_instance_id: str,
) -> None:
    if evidence is None or evidence.destruction_source_kind is not DestructionSourceKind.ATTACK:
        return
    view = rules_unit_view_by_id(
        state=state, unit_instance_id=state.unit_instance_id_for_model(model_instance_id)
    )
    if not view.is_attached_rules_unit:
        return
    if not isinstance(source_context, dict):
        raise GameLifecycleError("Attack mortal ability source requires sequence context.")
    sequence_id = _identifier("Attack mortal sequence_id", source_context.get("sequence_id"))
    retain_attack_ability_source(
        state=state,
        decisions=decisions,
        sequence_id=sequence_id,
        model_instance_id=model_instance_id,
    )


def retain_attack_ability_source(
    *,
    state: GameState,
    decisions: DecisionController,
    sequence_id: str,
    model_instance_id: str,
) -> None:
    sequence_id = _identifier("Attack ability source sequence_id", sequence_id)
    model_instance_id = _identifier("Attack ability source model_instance_id", model_instance_id)
    unit_id = state.unit_instance_id_for_model(model_instance_id)
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if not view.is_attached_rules_unit:
        return
    model = next(model for model in view.own_models if model.model_instance_id == model_instance_id)
    if model.is_alive:
        raise GameLifecycleError("Attack ability source retention requires a destroyed model.")
    phase = state.current_battle_phase
    player_id = state.active_player_id
    if phase is None or player_id is None:
        raise GameLifecycleError("Attack ability source retention requires an active phase.")
    effect = _attack_source(
        sequence_id=sequence_id,
        model_instance_id=model_instance_id,
        unit_id=unit_id,
        group_id=view.unit_instance_id,
        owner_id=view.owner_player_id,
        battle_round=state.battle_round,
        phase=phase,
        player_id=player_id,
    )
    prior = [stored for stored in state.persisting_effects if stored.effect_id == effect.effect_id]
    if prior:
        if prior != [effect]:
            raise GameLifecycleError("Attack ability source retention drift.")
        return
    state.record_persisting_effect(effect)
    decisions.event_log.append(ATTACK_ABILITY_SOURCE_RETAINED_EVENT, effect.to_payload())


def expire_attack_ability_sources(
    *, state: GameState, decisions: DecisionController, sequence_id: str
) -> None:
    sequence_id = _identifier("Attack ability source sequence_id", sequence_id)
    expired = [
        effect
        for effect in state.persisting_effects
        if (payload := _source_payload(effect)) is not None
        and payload["sequence_id"] == sequence_id
    ]
    if not expired:
        return
    expired_ids = {effect.effect_id for effect in expired}
    state.remove_persisting_effects_by_id(tuple(sorted(expired_ids)))
    decisions.event_log.append(
        ATTACK_ABILITY_SOURCE_EXPIRED_EVENT,
        {
            "sequence_id": sequence_id,
            "source_rule_id": ATTACK_ABILITY_SOURCE_RULE_ID,
            "effect_ids": sorted(expired_ids),
        },
    )


def attack_ability_source_model_ids(
    *, state: GameState, rules_unit_instance_id: str
) -> tuple[str, ...]:
    view = rules_unit_view_by_id(state=state, unit_instance_id=rules_unit_instance_id)
    candidates = [
        effect
        for effect in state.persisting_effects
        if isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == ATTACK_ABILITY_SOURCE_KIND
    ]
    if not candidates:
        return ()
    from warhammer40k_core.engine.aura_applications import persisting_effects_for_lineage
    from warhammer40k_core.engine.unit_split_views import split_effect_predecessor_ids

    model_ids: set[str] = set()
    for effect in persisting_effects_for_lineage(
        candidates,
        split_effect_predecessor_ids(
            armies=tuple(state.army_definitions), unit_instance_id=view.unit_instance_id
        ),
    ):
        payload = _source_payload(effect)
        if payload is None:
            continue
        model_id = _identifier(
            "Attack ability source model_instance_id", payload["model_instance_id"]
        )
        if (
            effect.target_unit_instance_ids != (view.unit_instance_id,)
            or state.unit_instance_id_for_model(model_id) != payload["physical_unit_instance_id"]
            or not view.is_attached_rules_unit
            or model_id not in {model.model_instance_id for model in view.own_models}
            or effect.started_battle_round != state.battle_round
            or effect.started_phase is not state.current_battle_phase
            or effect.expiration.player_id != state.active_player_id
        ):
            raise GameLifecycleError("Attack ability source lineage or lifetime drift.")
        # A legal revival restores ordinary presence, without duplicate authority.
        if any(
            model.model_instance_id == model_id and not model.is_alive for model in view.own_models
        ):
            model_ids.add(model_id)
    return tuple(sorted(model_ids))


def _source_payload(effect: PersistingEffect) -> dict[str, JsonValue] | None:
    payload = effect.effect_payload
    if not isinstance(payload, dict) or payload.get("effect_kind") != ATTACK_ABILITY_SOURCE_KIND:
        return None
    if effect.source_rule_id != ATTACK_ABILITY_SOURCE_RULE_ID or set(payload) != {
        "effect_kind",
        "sequence_id",
        "model_instance_id",
        "physical_unit_instance_id",
    }:
        raise GameLifecycleError("Attack ability source fields drift.")
    for key in ("sequence_id", "model_instance_id", "physical_unit_instance_id"):
        _identifier("Attack ability source " + key, payload[key])
    return payload


def _attack_source(
    *,
    sequence_id: str,
    model_instance_id: str,
    unit_id: str,
    group_id: str,
    owner_id: str,
    battle_round: int,
    phase: BattlePhase,
    player_id: str,
) -> PersistingEffect:
    return PersistingEffect(
        effect_id=f"attack-ability-source:{sequence_id}:{model_instance_id}",
        source_rule_id=ATTACK_ABILITY_SOURCE_RULE_ID,
        owner_player_id=owner_id,
        target_unit_instance_ids=(group_id,),
        started_battle_round=battle_round,
        started_phase=phase,
        # The attack executor removes it first; phase end is only the outer limit.
        expiration=EffectExpiration.end_phase(
            battle_round=battle_round, phase=phase, player_id=player_id
        ),
        effect_payload={
            "effect_kind": ATTACK_ABILITY_SOURCE_KIND,
            "sequence_id": sequence_id,
            "model_instance_id": model_instance_id,
            "physical_unit_instance_id": unit_id,
        },
    )


def retained_for_same_attack(
    *,
    state: GameState,
    timeline: ModelAuthorityTimeline,
    records: tuple[EventRecord, ...],
    opening_index: int,
    victim_index: int,
    victim_id: str,
    bearer_id: str,
    bearer_unit_id: str,
    group_id: str,
    attack: dict[str, JsonValue],
    battle_round: int,
    turn_player_id: str | None,
    phase: str | None,
) -> bool:
    """Reconstruct the source at the victim's death, not at the later retention prompt."""
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event

    sequence = _identifier("Death attack sequence", attack.get("sequence_id"))
    boundary = _identifier("Death attack boundary", attack.get("attacks_resolved_event_id"))
    positions = {event.event_id: i for i, event in enumerate(records[:opening_index])}
    if boundary not in positions or positions[boundary] <= victim_index + 1:
        raise GameLifecycleError("Retained source attack boundary drift.")
    end = positions[boundary]
    resolved = records[end]
    if (
        resolved.event_type != "attack_sequence_attacks_resolved"
        or not isinstance(resolved.payload, dict)
        or any(
            resolved.payload.get(key) != attack[key]
            for key in ("sequence_id", "attacker_player_id", "attacking_unit_instance_id")
        )
    ):
        raise GameLifecycleError("Retained source attack identity drift.")
    victims = [
        c
        for c in state.model_destruction_cause_authorities
        if c.logical_death_event.event_id == records[victim_index].event_id
    ]
    if len(victims) != 1:
        raise GameLifecycleError("Missing retained recipient death authority.")
    victim = victims[0]
    from warhammer40k_core.engine.retained_attack_mortals import attack_origin

    if victim.parent_cause_ids or attack_origin(state, victim, records[:end], sequence) is None:
        return False
    if victim.model_instance_id != victim_id or victim.rules_unit_instance_id != group_id:
        raise GameLifecycleError("Retained recipient ownership drift.")
    # A sequence label alone cannot bridge a completed attack or a later resurrection.
    deaths = [
        c
        for c in state.model_destruction_cause_authorities
        if c.model_instance_id == bearer_id
        and c.logical_death_event.event_id in positions
        and positions[c.logical_death_event.event_id] < victim_index
    ]
    if not deaths:
        return False
    bearer = max(deaths, key=lambda c: positions[c.logical_death_event.event_id])
    start = positions[bearer.logical_death_event.event_id] - 1
    if bearer.parent_cause_ids or any(
        e.event_type == "attack_sequence_attacks_resolved"
        and isinstance(e.payload, dict)
        and e.payload.get("sequence_id") == sequence
        for e in records[start + 2 : victim_index]
    ):
        return False
    if attack_origin(state, bearer, records[:end], sequence) is None:
        return False
    if (
        start < 0
        or bearer.physical_unit_instance_id != bearer_unit_id
        or bearer.rules_unit_instance_id != group_id
        or not timeline.has_placed_living_model_before_event(
            model_instance_id=bearer_id, event_index=start + 1
        )
        or phase is None
        or turn_player_id is None
        or phase not in {p.value for p in BattlePhase}
        or turn_player_id not in state.player_ids
    ):
        raise GameLifecycleError("Retained bearer ownership or placement drift.")
    owner = model_logical_death_record_from_event(bearer.logical_death_event)
    recipient = model_logical_death_record_from_event(victim.logical_death_event)
    if owner.destroyed_model_placement.player_id != recipient.destroyed_model_placement.player_id:
        raise GameLifecycleError("Retained bearer and recipient owners disagree.")
    for death, i in ((bearer, start + 1), (victim, victim_index)):
        origin = attack_origin(state, death, records[:end], sequence)
        if (
            origin is None
            or records[i] != death.logical_death_event
            or any(
                origin.get(key) != attack[key]
                for key in (
                    "sequence_id",
                    "attacker_player_id",
                    "attacking_unit_instance_id",
                    "source_phase",
                )
            )
        ):
            raise GameLifecycleError("Retained source direct attack cause drift.")
        expected = _attack_source(
            sequence_id=sequence,
            model_instance_id=death.model_instance_id,
            unit_id=death.physical_unit_instance_id,
            group_id=group_id,
            owner_id=owner.destroyed_model_placement.player_id,
            battle_round=battle_round,
            phase=BattlePhase(phase),
            player_id=turn_player_id,
        )
        if records[i - 1].event_type != ATTACK_ABILITY_SOURCE_RETAINED_EVENT or canonical_json(
            records[i - 1].payload
        ) != canonical_json(expected.to_payload()):
            raise GameLifecycleError("Retained attack source at logical death drift.")
    # Expiration precedes resolution even when attacks on this group span several pools.
    expired = records[end - 1]
    tracked: set[str] = set()
    for i in range(start - 1, -1, -1):
        prior = records[i]
        if (
            prior.event_type
            in {
                "attack_sequence_attacks_resolved",
                ATTACK_ABILITY_SOURCE_EXPIRED_EVENT,
            }
            and isinstance(prior.payload, dict)
            and prior.payload.get("sequence_id") == sequence
        ):
            lower = i + 1
            break
    else:
        lower = 0
    for event in records[lower : end - 1]:
        if not isinstance(event.payload, dict):
            continue
        if (
            event.event_type == ATTACK_ABILITY_SOURCE_EXPIRED_EVENT
            and event.payload.get("sequence_id") == sequence
        ):
            raise GameLifecycleError("Retained attack source expired early.")
        if event.event_type != ATTACK_ABILITY_SOURCE_RETAINED_EVENT:
            continue
        data = event.payload.get("effect_payload")
        if not isinstance(data, dict) or data.get("sequence_id") != sequence:
            continue
        model_id = _identifier("Attack source model", data.get("model_instance_id"))
        identity = f"attack-ability-source:{sequence}:{model_id}"
        if identity in tracked or event.payload.get("effect_id") != identity:
            raise GameLifecycleError("Retained attack source identity drift.")
        tracked.add(identity)
    if expired.event_type != ATTACK_ABILITY_SOURCE_EXPIRED_EVENT or canonical_json(
        expired.payload
    ) != canonical_json(
        {
            "sequence_id": sequence,
            "source_rule_id": ATTACK_ABILITY_SOURCE_RULE_ID,
            "effect_ids": sorted(tracked),
        }
    ):
        raise GameLifecycleError("Retained attack source expiration drift.")
    return True


def validate_attack_source_inventory(
    *, pending_request: DecisionRequest | None, state: GameState, records: tuple[EventRecord, ...]
) -> None:
    """Only unexpired receipts from the unfinished attack authorize current sources."""
    from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
    from warhammer40k_core.engine.model_logical_death import model_logical_death_record_from_event

    opened: dict[str, dict[str, int]] = {}
    for position, event in enumerate(records):
        if event.event_type not in {
            ATTACK_ABILITY_SOURCE_RETAINED_EVENT,
            ATTACK_ABILITY_SOURCE_EXPIRED_EVENT,
            "attack_sequence_attacks_resolved",
            "attack_sequence_completed",
        }:
            continue
        row = event.payload
        if not isinstance(row, dict):
            raise GameLifecycleError("Attack ability source receipt drift.")
        if event.event_type == ATTACK_ABILITY_SOURCE_RETAINED_EVENT:
            detail = row.get("effect_payload")
            if (
                not isinstance(detail, dict)
                or detail.get("effect_kind") != ATTACK_ABILITY_SOURCE_KIND
                or row.get("source_rule_id") != ATTACK_ABILITY_SOURCE_RULE_ID
            ):
                raise GameLifecycleError("Attack ability source receipt drift.")
            sequence = _identifier("Attack source sequence", detail.get("sequence_id"))
            identity = _identifier("Attack ability source effect", row.get("effect_id"))
            entries = opened.setdefault(sequence, {})
            if identity in entries:
                raise GameLifecycleError("Duplicate attack ability source receipt.")
            entries[identity] = position
        elif event.event_type == ATTACK_ABILITY_SOURCE_EXPIRED_EVENT:
            sequence = _identifier("Attack source sequence", row.get("sequence_id"))
            closed = opened.pop(sequence, None)
            if not closed or row != {
                "sequence_id": sequence,
                "source_rule_id": ATTACK_ABILITY_SOURCE_RULE_ID,
                "effect_ids": sorted(closed),
            }:
                raise GameLifecycleError("Retained attack source expiration drift.")
        elif opened and row.get("sequence_id") in tuple(opened):
            raise GameLifecycleError("Attack ability source survived resolution.")
    live = [effect for effect in state.persisting_effects if _source_payload(effect) is not None]
    active = active_attack_sequence_for_state(state)
    if active is not None and active.attacks_resolved_event_id is None:
        from warhammer40k_core.engine.model_destruction_cause_authority import (
            ModelDestructionCauseKind,
        )
        from warhammer40k_core.engine.model_destruction_cause_payload_validation import (
            parse_mortal_wound_destruction_evidence,
        )

        # A destroyed model can leave play immediately without a queued destruction.
        # Its logical death is still independently bound to the attack sequence.
        by_event = {
            c.logical_death_event.event_id: c
            for c in state.model_destruction_cause_authorities
            if not c.parent_cause_ids
        }
        required: set[int] = set()
        pending = _pending_mortal_source_deaths(pending_request, records, active.sequence_id)
        for position in range(len(records) - 1, -1, -1):
            row_event = records[position]
            if (
                row_event.event_type
                in {"attack_sequence_attacks_resolved", "attack_sequence_completed"}
                and isinstance(row_event.payload, dict)
                and row_event.payload.get("sequence_id") == active.sequence_id
            ):
                break
            cause = by_event.get(row_event.event_id)
            if cause is None:
                if row_event.event_id in pending:
                    mortality = model_logical_death_record_from_event(row_event)
                    if rules_unit_view_by_id(
                        state=state, unit_instance_id=mortality.physical_unit_instance_id
                    ).is_attached_rules_unit:
                        required.add(position - 1)
                continue
            context = cause.producer_context
            if cause.cause_kind is ModelDestructionCauseKind.MORTAL_WOUND:
                origin = context.get("source_context")
                if not isinstance(origin, dict) or origin.get("sequence_id") != active.sequence_id:
                    continue
                evidence = parse_mortal_wound_destruction_evidence(
                    context.get("destruction_evidence")
                )
                if evidence.destruction_source_kind is not DestructionSourceKind.ATTACK:
                    continue
            elif (
                cause.cause_kind is not ModelDestructionCauseKind.ATTACK_DAMAGE
                or context.get("sequence_id") != active.sequence_id
            ):
                continue
            if rules_unit_view_by_id(
                state=state, unit_instance_id=cause.physical_unit_instance_id
            ).is_attached_rules_unit:
                required.add(position - 1)
        if required != set(opened.get(active.sequence_id, {}).values()):
            raise GameLifecycleError("Attack ability source inventory drift.")
    if not live and not opened:
        return
    if (
        active is None
        or active.attacks_resolved_event_id is not None
        or set(opened) != {active.sequence_id}
        or len(live) != len(opened[active.sequence_id])
        or len({e.effect_id for e in live}) != len(live)
    ):
        raise GameLifecycleError("Attack ability source inventory drift.")
    phase = state.current_battle_phase
    player = state.active_player_id
    if phase is None or player is None:
        raise GameLifecycleError("Attack ability source requires active phase.")
    for effect in live:
        start = opened[active.sequence_id].get(effect.effect_id)
        detail = _source_payload(effect)
        if (
            detail is None
            or start is None
            or start + 1 >= len(records)
            or canonical_json(records[start].payload) != canonical_json(effect.to_payload())
        ):
            raise GameLifecycleError("Attack ability source inventory drift.")
        mid = _identifier("Attack source model", detail["model_instance_id"])
        uid = state.unit_instance_id_for_model(mid)
        view = rules_unit_view_by_id(state=state, unit_instance_id=uid)
        expected = _attack_source(
            sequence_id=active.sequence_id,
            model_instance_id=mid,
            unit_id=uid,
            group_id=view.unit_instance_id,
            owner_id=view.owner_player_id,
            battle_round=state.battle_round,
            phase=phase,
            player_id=player,
        )
        death = model_logical_death_record_from_event(records[start + 1])
        if (
            not view.is_attached_rules_unit
            or expected != effect
            or death.model_instance_id != mid
            or death.physical_unit_instance_id != uid
            or death.rules_unit_instance_id != view.unit_instance_id
        ):
            raise GameLifecycleError("Attack ability source inventory drift.")


def _pending_mortal_source_deaths(
    request: DecisionRequest | None, records: tuple[EventRecord, ...], sequence_id: str
) -> set[str]:
    """A paused mortal packet can own logical deaths before final cause registration."""
    from warhammer40k_core.engine.mortal_wound_model_allocation import pending_mortal_wound_progress

    if request is None:
        return set()
    progress = pending_mortal_wound_progress(request, event_records=records)
    if progress is None:
        return set()
    if (
        progress.destruction_evidence is None
        or progress.destruction_evidence.destruction_source_kind is not DestructionSourceKind.ATTACK
        or not isinstance(progress.source_context, dict)
        or progress.source_context.get("sequence_id") != sequence_id
    ):
        return set()
    return {e.event_id for e in progress.logical_death_events}
