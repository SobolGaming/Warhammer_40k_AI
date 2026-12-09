"""Resolve an installed bearer effect that fixes a specific Shooting Surge distance."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    PersistingEffectPayload,
)
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_unit_effects import rules_unit_persisting_effects
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

if TYPE_CHECKING:
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.triggered_movement import TriggeredMovementDescriptor

PASSIVE_SHOOTING_SURGE_DISTANCE_EFFECT_KIND = "fixed_shooting_surge_distance"
PASSIVE_DISTANCE_EFFECT_KEY = "shooting_surge_passive_distance_effect_id"


@dataclass(frozen=True, slots=True)
class PassiveShootingSurgeDistance:
    effect_id: str
    source_model_id: str
    inches: int


def passive_distance_for_surge(
    *, state: GameState, unit_id: str, player_id: str, source_rule_id: str
) -> PassiveShootingSurgeDistance | None:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if unit.owner_player_id != player_id:
        raise GameLifecycleError("Shooting Surge passive distance target owner drifted.")
    available = {model.model_instance_id for model in unit.alive_models()}
    matching = tuple(
        distance
        for _, effect in rules_unit_persisting_effects(state, unit.unit_instance_id)
        if effect.owner_player_id == player_id
        and (distance := _distance_from_effect(effect, source_rule_id=source_rule_id)) is not None
        and distance.source_model_id in available
    )
    if len(matching) > 1:
        raise GameLifecycleError("Shooting Surge has multiple passive fixed distances.")
    return None if not matching else matching[0]


def validate_passive_shooting_surge_distance(
    *,
    state: GameState,
    decisions: DecisionController,
    movement: dict[str, JsonValue],
    event_index: int,
    descriptor: TriggeredMovementDescriptor,
    eligible: list[JsonValue],
    player_id: str,
    event_id: str,
) -> None:
    from warhammer40k_core.engine.fight_model_authority_history import (
        battle_rules_unit_model_ids_before_event,
    )
    from warhammer40k_core.engine.primary_mission_boundary_physical_authority import (
        physical_model_authority_before_event,
    )
    from warhammer40k_core.engine.surge_authority import validate_surge_trigger_occurrence

    if (
        len(eligible) != 1
        or not isinstance(unit := eligible[0], dict)
        or not isinstance(unit_id := unit.get("unit_instance_id"), str)
        or not isinstance(effect_id := movement.get(PASSIVE_DISTANCE_EFFECT_KEY), str)
        or movement.get("surge_distance_roll") is not None
        or movement.get("max_distance_bonus_inches") != 0
        or movement.get("trigger_event_id") != event_id
        or movement.get("reacting_player_id") != player_id
        or not isinstance(grants := movement.get("grants"), list)
        or len(grants) != 1
        or not isinstance(grant := grants[0], dict)
        or grant.get("unit_instance_id") != unit_id
        or grant.get("source_id") != descriptor.source_rule_id
    ):
        raise GameLifecycleError("Passive Shooting Surge request differs from its grant.")
    events = decisions.event_log.records
    history = events[:event_index]
    battle_round, active_player_id = movement.get("battle_round"), movement.get("active_player_id")
    if (
        type(battle_round) is not int
        or not isinstance(active_player_id, str)
        or not any(
            event.event_id == event_id and event.event_type == "attack_sequence_completed"
            for event in history
        )
    ):
        raise GameLifecycleError("Passive Shooting Surge lost its completed attack.")
    validate_surge_trigger_occurrence(
        events=history,
        descriptor=descriptor,
        battle_round=battle_round,
        turn_player_id=active_player_id,
    )
    installed = tuple(
        (entry, PersistingEffect.from_payload(cast(PersistingEffectPayload, raw_effect)))
        for event in history
        if event.event_type == "enhancement_effects_applied"
        and isinstance(event.payload, dict)
        and event.payload.get("game_id") == state.game_id
        and isinstance(installations := event.payload.get("effects"), list)
        for entry in installations
        if isinstance(entry, dict)
        and isinstance(raw_effect := entry.get("persisting_effect"), dict)
        and raw_effect.get("effect_id") == effect_id
    )
    if len(installed) != 1:
        raise GameLifecycleError("Passive Shooting Surge lost its Enhancement installation.")
    ((installation, effect),) = installed
    army = state.army_definition_for_player(player_id)
    if (
        army is None
        or not isinstance(enhancement_id := installation.get("enhancement_id"), str)
        or installation.get("source_id") != effect.source_rule_id
        or effect.owner_player_id != player_id
        or effect.expiration != EffectExpiration.end_of_battle()
        or effect.target_unit_instance_ids != (installation.get("target_unit_instance_id"),)
    ):
        raise GameLifecycleError("Passive Shooting Surge Enhancement installation drifted.")
    distance = _distance_from_effect(effect, source_rule_id=descriptor.source_rule_id)
    if distance is None or descriptor.max_distance_inches != distance.inches:
        raise GameLifecycleError("Passive Shooting Surge cap differs from its installed effect.")
    source_ids = battle_rules_unit_model_ids_before_event(
        state=state,
        event_records=events,
        unit_instance_id=unit_id,
        event_index=event_index,
    )
    if (
        distance.source_model_id
        not in assigned_enhancement_bearer_model_ids(army, enhancement_id=enhancement_id)
        or distance.source_model_id not in source_ids
        or not any(
            row.model_instance_id == distance.source_model_id and row.presence == "battlefield"
            for row in physical_model_authority_before_event(
                state=state,
                event_records=events,
                decision_records=decisions.records,
                event_index=event_index,
            )
        )
    ):
        raise GameLifecycleError("Passive Shooting Surge requires its living bearer in the unit.")


def _distance_from_effect(
    effect: PersistingEffect, *, source_rule_id: str
) -> PassiveShootingSurgeDistance | None:
    payload = effect.effect_payload
    if not isinstance(payload, dict) or (
        payload.get("effect_kind") != PASSIVE_SHOOTING_SURGE_DISTANCE_EFFECT_KIND
        or payload.get("surge_source_rule_id") != source_rule_id
    ):
        return None
    model_id, inches = payload.get("source_model_instance_id"), payload.get("distance_inches")
    if not isinstance(model_id, str) or not model_id or type(inches) is not int or inches <= 0:
        raise GameLifecycleError("Passive Shooting Surge distance effect is malformed.")
    return PassiveShootingSurgeDistance(effect.effect_id, model_id, inches)
