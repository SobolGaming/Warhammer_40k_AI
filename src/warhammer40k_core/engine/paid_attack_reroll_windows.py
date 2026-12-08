"""Resource-paid reroll offers at the ordinary attack roll boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import (
    DiceRollState,
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.lifecycle_state_queries import active_attack_sequence_for_state
from warhammer40k_core.engine.paid_rerolls import PaidReroll, build_paid_reroll_request
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

_POLICY_KIND = "paid_attack_reroll_policy"
_REQUEST_PREFIX = "paid-attack-reroll:"
_OPENED_EVENT = "paid_attack_reroll_opened"


def register_paid_attack_reroll_policy(
    *,
    state: GameState,
    owner_player_id: str,
    source_rule_id: str,
    resource_kind: str,
    owner_attack_rolls: tuple[str, ...],
    opponent_attack_rolls: tuple[str, ...],
    owner_keyword: str,
    owner_faction_keyword: str,
) -> PersistingEffect:
    army = state.army_definition_for_player(owner_player_id)
    if army is None:
        raise GameLifecycleError("A paid attack reroll policy requires its mustered army.")
    effect = PersistingEffect(
        effect_id=f"{source_rule_id}:{owner_player_id}:paid-attack-rerolls",
        source_rule_id=source_rule_id,
        owner_player_id=owner_player_id,
        target_unit_instance_ids=tuple(unit.unit_instance_id for unit in army.units),
        started_battle_round=1,
        expiration=EffectExpiration.end_of_battle(),
        effect_payload={
            "effect_kind": _POLICY_KIND,
            "resource_kind": resource_kind,
            "owner_attack_rolls": list(owner_attack_rolls),
            "opponent_attack_rolls": list(opponent_attack_rolls),
            "owner_keyword": owner_keyword,
            "owner_faction_keyword": owner_faction_keyword,
        },
    )
    state.record_persisting_effect(effect)
    return effect


def is_paid_attack_reroll_request(request: DecisionRequest) -> bool:
    return request.request_id.startswith(_REQUEST_PREFIX)


def request_paid_attack_reroll_if_available(
    *,
    state: GameState,
    decisions: DecisionController,
    roll: DiceRollState,
    affected_unit_instance_id: str,
    phase: BattlePhase,
) -> LifecycleStatus | None:
    spec = roll.original_result.spec
    if spec.reroll_forbidden_rule_ids or _roll_class(spec.roll_type) is None:
        return None
    offer = _derive_offer(state, roll, affected_unit_instance_id, phase)
    if offer is None or any(
        record.request.request_id == offer.request_id for record in decisions.records
    ):
        return None
    request = build_paid_reroll_request(state=state, decisions=decisions, offer=offer)
    if request is None:
        return None
    sequence = active_attack_sequence_for_state(state)
    if sequence is None:
        raise GameLifecycleError("Paid attack reroll lost its active sequence.")
    decisions.request_decision(request)
    decisions.event_log.append(
        _OPENED_EVENT,
        {
            "request_id": request.request_id,
            "sequence_id": sequence.sequence_id,
            "roll_id": roll.original_result.roll_id,
            "affected_unit_instance_id": affected_unit_instance_id,
            "phase": phase.value,
            "source_rule_id": offer.permission.source_id,
        },
    )
    return LifecycleStatus.waiting_for_decision(
        stage=state.stage,
        decision_request=request,
        payload={
            "phase": phase.value,
            "phase_body_status": "paid_attack_reroll_pending",
            "roll_id": roll.original_result.roll_id,
        },
    )


def paid_attack_reroll_authority(
    *, state: GameState, decisions: DecisionController, request: DecisionRequest
) -> PaidReroll:
    sources = tuple(
        event.payload
        for event in decisions.event_log.records
        if event.event_type == _OPENED_EVENT
        and isinstance(event.payload, dict)
        and event.payload.get("request_id") == request.request_id
    )
    sequence = active_attack_sequence_for_state(state)
    if len(sources) != 1 or sequence is None:
        raise GameLifecycleError("Paid attack reroll has no uniquely issued attack context.")
    context = sources[0]
    roll_id = context.get("roll_id")
    unit_id = context.get("affected_unit_instance_id")
    if (
        not isinstance(roll_id, str)
        or not isinstance(unit_id, str)
        or context.get("phase") != sequence.source_phase.value
        or context.get("sequence_id") != sequence.sequence_id
    ):
        raise GameLifecycleError("Paid attack reroll active attack context drifted.")
    roll = latest_roll_state(decisions=decisions, roll_id=roll_id)
    offer = _derive_offer(state, roll, unit_id, sequence.source_phase)
    if (
        offer is None
        or request.request_id != offer.request_id
        or context.get("source_rule_id") != offer.permission.source_id
    ):
        raise GameLifecycleError("Paid attack reroll source is no longer eligible.")
    return offer


def _derive_offer(
    state: GameState, roll: DiceRollState, unit_id: str, phase: BattlePhase
) -> PaidReroll | None:
    spec = roll.original_result.spec
    actor = spec.actor_id
    roll_class = _roll_class(spec.roll_type)
    if (
        actor is None
        or roll_class is None
        or spec.reroll_forbidden_rule_ids
        or roll.rerolls
        or roll.result_override is not None
    ):
        return None
    if not _policies(state):
        return None
    sequence = active_attack_sequence_for_state(state)
    if sequence is None or sequence.source_phase is not phase:
        return None
    if roll_class == "save":
        if actor == sequence.attacker_player_id or unit_id not in {
            pool.target_unit_instance_id for pool in sequence.attack_pools
        }:
            return None
    elif actor != sequence.attacker_player_id or unit_id != sequence.attacking_unit_instance_id:
        return None
    policy = paid_reroll_policy_for_unit(
        state=state, actor=actor, unit_id=unit_id, roll_class=roll_class
    )
    if policy is None:
        return None
    source_id, resource = policy
    return PaidReroll(
        permission=RerollPermission(
            source_id=source_id,
            timing_window=f"{_REQUEST_PREFIX}{sequence.sequence_id}:{phase.value}:{unit_id}",
            owning_player_id=actor,
            eligible_roll_type=spec.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        roll_id=roll.original_result.roll_id,
        resource_kind=resource,
        charge_per_component=False,
    )


def paid_reroll_policy_for_unit(
    *, state: GameState, actor: str, unit_id: str, roll_class: str
) -> tuple[str, str] | None:
    policies = _policies(state)
    if not policies:
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if unit.owner_player_id != actor:
        return None
    own_policy = tuple(row for row in policies if row[0].owner_player_id == actor)
    possible = own_policy or policies
    for effect, payload in possible:
        own = effect.owner_player_id == actor
        allowed = payload.get("owner_attack_rolls" if own else "opponent_attack_rolls")
        resource = payload.get("resource_kind")
        if not isinstance(allowed, list) or not isinstance(resource, str):
            raise GameLifecycleError(
                "Paid attack reroll policy has invalid roll or resource identity."
            )
        if roll_class not in allowed or (
            own
            and (
                payload.get("owner_keyword") not in unit.keywords
                or payload.get("owner_faction_keyword") not in unit.faction_keywords
            )
        ):
            continue
        return effect.source_rule_id, resource
    return None


def _policies(state: GameState) -> tuple[tuple[PersistingEffect, dict[str, JsonValue]], ...]:
    return tuple(
        (effect, payload)
        for effect in state.persisting_effects
        if isinstance(payload := effect.effect_payload, dict)
        and payload.get("effect_kind") == _POLICY_KIND
    )


def _roll_class(roll_type: str) -> str | None:
    if roll_type.startswith("attack_sequence.save."):
        return "save"
    if roll_type.startswith("random_characteristic.damage.per_attack."):
        return "damage"
    return {"attack_sequence.hit": "hit", "attack_sequence.wound": "wound"}.get(roll_type)
