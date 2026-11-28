"""Resolve the source-bound alternative to a round's Blessings of Khorne."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload
from warhammer40k_core.engine.battle_round_hooks import (
    SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE,
    BattleRoundStartResultContext,
)
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.decision_request import DecisionOption
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import EventLog, EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.common import payload_object, payload_string
from warhammer40k_core.engine.healing import healing_army_definitions_with_model_wounds
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.primary_historical_events import reserve_entry_evidence_payload
from warhammer40k_core.engine.primary_reserve_entry_provider import (
    RESERVE_RESTORATION_EVENT_TYPE,
    PrimaryReserveEntryLifecycleOccurrence,
)
from warhammer40k_core.engine.reserve_arrival_requirements import reposition_destruction_policy
from warhammer40k_core.engine.reserves import ReserveKind, ReserveOrigin, ReserveState
from warhammer40k_core.engine.unit_abilities import unit_has_deep_strike
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

from . import army_rule

if TYPE_CHECKING:
    from warhammer40k_core.engine.army_mustering import ArmyDefinition
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.unit_factory import UnitInstance


OPTION_ID = "world_eaters:blessings:reborn_in_blood"
_PAYLOAD_FIELD = "reborn_in_blood"
_ROLL_TYPE = "world_eaters_blessings_of_khorne"


def selection_option(
    *,
    state: GameState,
    army: ArmyDefinition,
    dice_values: tuple[int, ...],
    no_blessing: DecisionOption,
) -> DecisionOption | None:
    """Add a mutually exclusive option for each eligible player's roll."""
    spent = _spent_dice(dice_values)
    unit = destroyed_source_unit(state=state, army=army)
    if spent is None or unit is None:
        return None
    model = unit.own_models[0]
    payload = payload_object(no_blessing.payload)
    return DecisionOption(
        option_id=OPTION_ID,
        label="Reborn in Blood",
        payload=validate_json_value(
            {
                **payload,
                _PAYLOAD_FIELD: {
                    "source_rule_id": source.REBORN_IN_BLOOD_SOURCE_ID,
                    "unit_instance_id": unit.unit_instance_id,
                    "model_instance_id": model.model_instance_id,
                    "spent_dice_indices": list(spent),
                },
            }
        ),
    )


def destroyed_source_unit(*, state: GameState, army: ArmyDefinition) -> UnitInstance | None:
    battlefield = state.battlefield_state
    if battlefield is None:
        return None
    for unit in army.units:
        if not _has_return_source(unit):
            continue
        model = unit.own_models[0]
        if (
            not model.is_alive
            and model.model_instance_id in battlefield.removed_model_ids
            and _latest_death_event_id(state, model.model_instance_id) is not None
        ):
            return unit
    return None


def apply_selection(context: BattleRoundStartResultContext, *, army: ArmyDefinition) -> None:
    """Restore the same model out of play until its required Deep Strike arrival."""
    state, request, result = context.state, context.request, context.result
    request_payload = payload_object(request.payload)
    roll = _roll_from_request(request_payload, player_id=army.player_id)
    observed = latest_roll_state(decisions=context.decisions, roll_id=roll.original_result.roll_id)
    if roll != observed:
        raise GameLifecycleError("Reborn in Blood roll has drifted from native dice.")
    no_blessing = request.option_by_id("world_eaters:blessings:none")
    available = selection_option(
        state=state,
        army=army,
        dice_values=tuple(roll.current_values),
        no_blessing=no_blessing,
    )
    if available is None or result.payload != available.payload:
        raise GameLifecycleError("Reborn in Blood selection has drifted from its source.")
    selection = _selection_payload(result.payload)
    unit_id, model_id = _target_ids(selection)
    death_event_id = _latest_death_event_id(state, model_id)
    if death_event_id is None or state.battlefield_state is None:
        raise GameLifecycleError("Reborn in Blood requires an authenticated battlefield death.")
    reserve = _reserve_for(
        state, player_id=army.player_id, unit_id=unit_id, round_number=state.battle_round
    )
    previous_reserve = state.reserve_state_for_unit(unit_id)
    if previous_reserve is not None and previous_reserve.is_unarrived:
        raise GameLifecycleError("Reborn in Blood cannot duplicate an unarrived reserve.")

    returned_battlefield = state.battlefield_state.with_returned_unplaced_model(model_id)
    returned_armies = healing_army_definitions_with_model_wounds(
        armies=tuple(state.army_definitions),
        model_instance_id=model_id,
        wounds_remaining=source.REBORN_IN_BLOOD_WOUNDS,
    )
    state.replace_army_definitions(list(returned_armies))
    if previous_reserve is None:
        state.record_reserve_state(reserve)
    else:
        state.replace_reserve_state(reserve)
    state.replace_battlefield_state(returned_battlefield)
    context.decisions.event_log.append(
        RESERVE_RESTORATION_EVENT_TYPE,
        _event_payload(
            state,
            player_id=army.player_id,
            request_id=request.request_id,
            result_id=result.result_id,
            selection=selection,
            death_event_id=death_event_id,
            reserve=reserve,
            roll=roll,
        ),
    )


def validated_primary_reserve_entry_occurrences(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    event_index_by_id: dict[str, int],
) -> tuple[PrimaryReserveEntryLifecycleOccurrence, ...]:
    """Bind each return to the recorded round decision, death and roll."""
    returns = tuple(
        event
        for event in event_records
        if event.event_type == RESERVE_RESTORATION_EVENT_TYPE
        and isinstance(event.payload, dict)
        and event.payload.get("source_rule_id") == source.REBORN_IN_BLOOD_SOURCE_ID
    )
    if not returns:
        if any(record.result.selected_option_id == OPTION_ID for record in decision_records):
            raise GameLifecycleError("Reborn in Blood decision has no return event.")
        return ()
    decisions = {
        record.result.result_id: record
        for record in decision_records
        if record.result.selected_option_id == OPTION_ID
    }
    consumed: set[str] = set()
    death_ids: set[str] = set()
    occurrences: list[PrimaryReserveEntryLifecycleOccurrence] = []
    for event in returns:
        payload = payload_object(event.payload)
        result_id = payload_string(payload, key="result_id")
        death_id = payload_string(payload, key="destruction_event_id")
        decision = decisions.get(result_id)
        if decision is None or result_id in consumed or death_id in death_ids:
            raise GameLifecycleError("Reborn in Blood reuses or lacks return authority.")
        consumed.add(result_id)
        death_ids.add(death_id)
        reserve, model_id = _authenticate_restoration_event(
            state=state,
            event=event,
            decision=decision,
            prior_events=event_records[: event_index_by_id[event.event_id]],
        )
        occurrences.append(
            PrimaryReserveEntryLifecycleOccurrence(
                event_order=event_index_by_id[event.event_id],
                historical_unit_instance_id=reserve.unit_instance_id,
                reserve_entry_state=reserve_entry_evidence_payload(reserve),
                restored_model_ids=(model_id,),
            )
        )
    if consumed != decisions.keys():
        raise GameLifecycleError("Reborn in Blood return decisions and events do not match.")
    return tuple(occurrences)


def _authenticate_restoration_event(
    *,
    state: GameState,
    event: EventRecord,
    decision: DecisionRecord,
    prior_events: tuple[EventRecord, ...],
) -> tuple[ReserveState, str]:
    player_id = decision.result.actor_id
    request_payload = payload_object(decision.request.payload)
    if (
        player_id is None
        or decision.request.decision_type != SELECT_FACTION_RULE_BATTLE_ROUND_OPTION_DECISION_TYPE
        or request_payload.get("hook_id") != army_rule.HOOK_ID
        or request_payload.get("game_id") != state.game_id
        or request_payload.get("phase") != BattlePhase.COMMAND.value
        or decision.result.selected_option_id != OPTION_ID
        or not any(
            e.event_type == "decision_recorded" and e.payload == decision.to_payload()
            for e in prior_events
            if e.event_type == "decision_recorded"
        )
    ):
        raise GameLifecycleError("Reborn in Blood decision authority is invalid.")
    decision.result.validate_for_request(decision.request)
    round_number = request_payload.get("battle_round")
    if type(round_number) is not int or not 1 <= round_number <= state.battle_round:
        raise GameLifecycleError("Reborn in Blood round authority is invalid.")
    result_payload = payload_object(decision.result.payload)
    no_blessing = payload_object(
        decision.request.option_by_id("world_eaters:blessings:none").payload
    )
    if (
        result_payload.get("selected_blessing_ids") != []
        or {k: v for k, v in result_payload.items() if k != _PAYLOAD_FIELD} != no_blessing
    ):
        raise GameLifecycleError("Reborn in Blood cannot be combined with Blessings.")
    selection = _selection_payload(decision.result.payload)
    unit_id, model_id = _target_ids(selection)
    army = next(
        (army for army in army_rule.world_eaters_armies(state) if army.player_id == player_id), None
    )
    if army is None or not any(
        unit.unit_instance_id == unit_id
        and _has_return_source(unit)
        and unit.own_models[0].model_instance_id == model_id
        for unit in army.units
    ):
        raise GameLifecycleError("Reborn in Blood target source is invalid.")
    roll = _roll_from_request(request_payload, player_id=player_id)
    spent = _spent_dice(tuple(roll.current_values))
    if spent is None or selection.get("spent_dice_indices") != list(spent):
        raise GameLifecycleError("Reborn in Blood requires three sixes from the accepted roll.")
    if not any(
        e.payload == roll.original_result.to_payload()
        for e in prior_events
        if e.event_type == "dice_rolled"
    ):
        raise GameLifecycleError("Reborn in Blood lacks its original dice event.")
    # Authenticate the current values, including future source-authorized rerolls,
    # independently from the carried request.
    controller = DecisionController(
        event_log=EventLog.from_payload([e.to_payload() for e in prior_events])
    )
    if latest_roll_state(decisions=controller, roll_id=roll.original_result.roll_id) != roll:
        raise GameLifecycleError("Reborn in Blood has invalid resolved dice.")
    prior = {e.event_id for e in prior_events}
    death_id = _latest_death_event_id(state, model_id, eligible_event_ids=prior)
    if death_id is None:
        raise GameLifecycleError("Reborn in Blood lacks a preceding model destruction.")
    reserve = _reserve_for(state, player_id=player_id, unit_id=unit_id, round_number=round_number)
    expected = _event_payload(
        state,
        player_id=player_id,
        request_id=decision.request.request_id,
        result_id=decision.result.result_id,
        selection=selection,
        death_event_id=death_id,
        reserve=reserve,
        roll=roll,
    )
    if event.payload != expected:
        raise GameLifecycleError("Reborn in Blood return event drifted from its authorities.")
    return reserve, model_id


def _has_return_source(unit: UnitInstance) -> bool:
    return (
        len(unit.own_models) == 1
        and unit_has_deep_strike(unit)
        and any(
            ability.source_id == source.REBORN_IN_BLOOD_SOURCE_ID
            and ability.ability_id == source.REBORN_IN_BLOOD_ABILITY_ID
            for ability in unit.datasheet_abilities
        )
    )


def _spent_dice(values: tuple[int, ...]) -> tuple[int, ...] | None:
    available = list(enumerate(values))
    indices: list[int] = []
    for face in source.REBORN_IN_BLOOD_DICE:
        match = next(((index, value) for index, value in available if value == face), None)
        if match is None:
            return None
        available.remove(match)
        indices.append(match[0])
    return tuple(indices)


def _latest_death_event_id(
    state: GameState,
    model_id: str,
    *,
    eligible_event_ids: set[str] | None = None,
) -> str | None:
    for cause in reversed(state.model_destruction_cause_authorities):
        death = cause.model_destroyed_event
        if (
            cause.model_instance_id == model_id
            and death is not None
            and (eligible_event_ids is None or death.event_id in eligible_event_ids)
        ):
            return death.event_id
    return None


def _reserve_for(
    state: GameState, *, player_id: str, unit_id: str, round_number: int
) -> ReserveState:
    return ReserveState.entered_during_battle(
        player_id=player_id,
        unit_instance_id=unit_id,
        reserve_kind=ReserveKind.DEEP_STRIKE,
        battle_round=round_number,
        phase=BattlePhase.COMMAND,
        reserve_origin=ReserveOrigin.DURING_BATTLE_ABILITY,
        source_rule_ids=(source.REBORN_IN_BLOOD_SOURCE_ID,),
        required_arrival_battle_round=round_number,
        required_arrival_phase=BattlePhase.MOVEMENT,
        required_arrival_source_rule_id=source.REBORN_IN_BLOOD_SOURCE_ID,
        required_arrival_placement_kind=BattlefieldPlacementKind.DEEP_STRIKE,
        destruction_deadline_policy=reposition_destruction_policy(
            mission_setup=state.mission_setup,
            destruction_deadline_policy=None,
        ),
    )


def _roll_from_request(payload: dict[str, JsonValue], *, player_id: str) -> DiceRollState:
    raw = payload.get("roll_state")
    if not isinstance(raw, dict):
        raise GameLifecycleError("Reborn in Blood requires the native Blessings roll.")
    roll = DiceRollState.from_payload(cast(DiceRollStatePayload, raw))
    spec = roll.original_result.spec
    if spec.actor_id != player_id or spec.roll_type != _ROLL_TYPE or spec.expression.sides != 6:
        raise GameLifecycleError("Reborn in Blood roll source is invalid.")
    if payload.get("dice_values") != list(roll.current_values):
        raise GameLifecycleError("Reborn in Blood requires the current Blessings dice.")
    return roll


def _selection_payload(payload: JsonValue) -> dict[str, JsonValue]:
    selection = payload_object(payload_object(payload).get(_PAYLOAD_FIELD))
    if selection.get("source_rule_id") != source.REBORN_IN_BLOOD_SOURCE_ID:
        raise GameLifecycleError("Reborn in Blood source authority is missing.")
    return selection


def _target_ids(selection: dict[str, JsonValue]) -> tuple[str, str]:
    return (
        payload_string(selection, key="unit_instance_id"),
        payload_string(selection, key="model_instance_id"),
    )


def _event_payload(
    state: GameState,
    *,
    player_id: str,
    request_id: str,
    result_id: str,
    selection: dict[str, JsonValue],
    death_event_id: str,
    reserve: ReserveState,
    roll: DiceRollState,
) -> dict[str, JsonValue]:
    return {
        **selection,
        "game_id": state.game_id,
        "player_id": player_id,
        "request_id": request_id,
        "result_id": result_id,
        "destruction_event_id": death_event_id,
        "roll_id": roll.original_result.roll_id,
        "wounds_remaining": source.REBORN_IN_BLOOD_WOUNDS,
        "rules_update_source_id": source.REBORN_IN_BLOOD_FAQ_SOURCE_ID,
        "reserve_entry_state": reserve_entry_evidence_payload(reserve),
    }
