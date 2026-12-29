from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from warhammer40k_core.engine.battle_shock_state_history import (
    battle_shock_state_authority_before_event,
)
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, canonical_json
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.primary_mission_boundary_checkpoint_evidence import (
    PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT,
    PrimaryMissionBoundaryCheckpoint,
)
from warhammer40k_core.engine.primary_mission_event_decision_authority import (
    validate_primary_mission_movement_event_decision_authority,
    validate_primary_mission_shooting_event_decision_authority,
)
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool, RangedAttackPoolPayload

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


def validate_primary_mission_boundary_unit_history_authority(
    *,
    cleanup_pending: bool = False,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    checkpoint_index: int,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> None:
    prior_events = event_records[:checkpoint_index]
    advanced_ids, fell_back_ids = _movement_history_ids(
        verify_expired=turn_actions_expired(
            state=state, checkpoint=checkpoint, cleanup_pending=cleanup_pending
        ),
        event_records=prior_events,
        decision_records=decision_records,
        checkpoint=checkpoint,
    )
    if _is_post_cleanup_scoring_checkpoint(
        state=state,
        event_records=event_records,
        checkpoint_index=checkpoint_index,
        checkpoint=checkpoint,
    ):
        # Accepted movement remains authenticated above. Turn-end scoring commits
        # follow cleanup, unlike the earlier control and turn-end rule snapshots.
        advanced_ids.clear()
        fell_back_ids.clear()
    checkpoint_advanced_ids = _unit_ids_from_state_jsons(checkpoint.advanced_unit_state_jsons)
    checkpoint_fell_back_ids = _unit_ids_from_state_jsons(checkpoint.fell_back_unit_state_jsons)
    if advanced_ids != checkpoint_advanced_ids:
        raise GameLifecycleError("Primary mission boundary Advance state lacks exact authority.")
    if fell_back_ids != checkpoint_fell_back_ids:
        raise GameLifecycleError("Primary mission boundary Fall Back state lacks exact authority.")
    _validate_battle_shock_authority(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        checkpoint_index=checkpoint_index,
        checkpoint=checkpoint,
    )
    declared_shot_ids = _shooting_declaration_ids(
        event_records=prior_events,
        decision_records=decision_records,
        checkpoint=checkpoint,
    )
    if declared_shot_ids != set(checkpoint.shot_unit_instance_ids):
        raise GameLifecycleError("Primary mission boundary shooting state lacks exact authority.")


def turn_actions_expired(
    *, cleanup_pending: bool = False, state: GameState, checkpoint: PrimaryMissionBoundaryCheckpoint
) -> bool:
    phase = state.current_battle_phase
    return (
        phase is not None
        and state.battle_round == checkpoint.battle_round
        and state.active_player_id == checkpoint.active_player_id == checkpoint.player_id
        and (
            cleanup_pending
            or any(
                cleanup.completes_boundary
                and cleanup.battle_round == checkpoint.battle_round
                and cleanup.active_player_id == checkpoint.active_player_id
                and cleanup.phase == phase.value
                for cleanup in state.end_turn_cleanup_states
            )
        )
    )


def _validate_expired_action(
    *,
    payload: dict[str, JsonValue],
    checkpoint: PrimaryMissionBoundaryCheckpoint,
    action: str,
    unit_id: str,
    decisions: tuple[DecisionRecord, ...],
    events: tuple[EventRecord, ...],
) -> None:
    rows = (
        checkpoint.advanced_unit_state_jsons
        if action == "advance"
        else checkpoint.fell_back_unit_state_jsons
    )
    if not rows:
        # The caller still checks exact unit sets, including post-cleanup commits.
        return
    grants = payload.get(action + "_eligibility_grants")
    if not isinstance(grants, list) or any(
        not isinstance(g, dict)
        or type(g.get("can_shoot")) is not bool
        or type(g.get("can_declare_charge")) is not bool
        for g in grants
    ):
        raise GameLifecycleError("Primary mission movement eligibility history is invalid.")
    expected: dict[str, object] = {
        "player_id": checkpoint.player_id,
        "battle_round": checkpoint.battle_round,
        "unit_instance_id": unit_id,
        "cleanup_point": "end_of_turn",
        "can_shoot": any(g["can_shoot"] for g in grants if isinstance(g, dict)),
        "can_declare_charge": any(g["can_declare_charge"] for g in grants if isinstance(g, dict)),
    }
    if action == "advance":
        proposals = [
            d.request
            for d in decisions
            if d.request.request_id == payload.get("proposal_request_id")
        ]
        if len(proposals) != 1:
            raise GameLifecycleError("Primary mission accepted Advance proposal drifted.")
        context = MovementProposalRequest.from_decision_request_payload(
            proposals[0].payload
        ).context
        if (
            context is None
            or "advance_roll" not in context
            or canonical_json(context["advance_roll"])
            != canonical_json(payload.get("advance_roll"))
        ):
            raise GameLifecycleError("Primary mission accepted Advance roll drifted.")
        # The final roll is settled once, before any post-roll Stratagem
        # or retry of the movement proposal. Use the accepted proposal as
        # the independent source for both serialized copies.
        rolls = [
            event.payload
            for event in events
            if event.event_type == "advance_roll_resolved"
            and isinstance(event.payload, dict)
            and event.payload.get("battle_round") == checkpoint.battle_round
            and event.payload.get("active_player_id") == checkpoint.player_id
            and event.payload.get("unit_instance_id") == unit_id
        ]
        resolved = {
            "game_id": checkpoint.game_id,
            "battle_round": checkpoint.battle_round,
            "active_player_id": checkpoint.player_id,
            "phase": BattlePhase.MOVEMENT.value,
            "unit_instance_id": unit_id,
            "advance_roll": context["advance_roll"],
        }
        if len(rolls) != 1 or canonical_json(rolls[0]) != canonical_json(resolved):
            raise GameLifecycleError("Primary mission resolved Advance roll drifted.")
        expected["movement_dice_record"] = {
            "player_id": checkpoint.player_id,
            "battle_round": checkpoint.battle_round,
            "unit_instance_id": unit_id,
            "movement_phase_action": action,
            "advance_roll": context["advance_roll"],
        }
    else:
        expected["desperate_escape_rolls"] = payload.get("desperate_escape_rolls")
    if canonical_json(expected) not in rows:
        raise GameLifecycleError("Primary mission boundary retained unit history drifted.")


def _movement_history_ids(
    *,
    verify_expired: bool,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> tuple[set[str], set[str]]:
    advanced: set[str] = set()
    fell_back: set[str] = set()
    for event_index, event in enumerate(event_records):
        if event.event_type != "movement_activation_completed":
            continue
        payload = _event_payload(event, context="movement activation")
        movement = validate_primary_mission_movement_event_decision_authority(
            event_records=event_records,
            decision_records=decision_records,
            mutation_index=event_index,
            payload=payload,
        )
        if not _same_game(payload=payload, checkpoint=checkpoint):
            continue
        if payload.get("battle_round") != checkpoint.battle_round:
            continue
        if payload.get("active_player_id") != checkpoint.player_id:
            continue
        if payload.get("phase") != BattlePhase.MOVEMENT.value:
            raise GameLifecycleError("Primary mission movement history phase drifted.")
        unit_id = _payload_string(payload, key="unit_instance_id", context="movement activation")
        action = _payload_string(
            payload, key="movement_phase_action", context="movement activation"
        )
        if action == "advance":
            advanced.add(unit_id)
        elif action == "fall_back" and movement is not None and movement.witness is not None:
            # Lethal Desperate Escape completes the activation with no surviving movement.
            fell_back.add(unit_id)
        else:
            continue
        if verify_expired:
            _validate_expired_action(
                payload=payload,
                checkpoint=checkpoint,
                action=action,
                unit_id=unit_id,
                decisions=decision_records,
                events=event_records[:event_index],
            )
    return advanced, fell_back


def _is_post_cleanup_scoring_checkpoint(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    checkpoint_index: int,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> bool:
    from warhammer40k_core.engine.objective_control import ObjectiveControlTiming
    from warhammer40k_core.engine.primary_scoring_commit_checkpoint import (
        PRIMARY_SCORING_COMMIT_BOUNDARY_KIND,
        PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT,
    )

    # The turn-end control record is captured before movement expires. A
    # separate mission completion checkpoint can be issued after cleanup.
    # Its reference and position between control and completion are checked
    # by the action validator before this shared history check.
    if checkpoint.boundary_kind == "turn_end":
        event = event_records[checkpoint_index]
        if event.event_type != PRIMARY_MISSION_BOUNDARY_CHECKPOINT_EVENT:
            return False
        if canonical_json(event.payload) != canonical_json(checkpoint.to_payload()):
            raise GameLifecycleError("Primary mission completion checkpoint drifted.")
    else:
        if checkpoint.boundary_kind != PRIMARY_SCORING_COMMIT_BOUNDARY_KIND:
            return False
        event = event_records[checkpoint_index]
        payload = _event_payload(event, context="scoring commit")
        if (
            event.event_type != PRIMARY_SCORING_COMMIT_CHECKPOINT_EVENT
            or payload.get("checkpoint") != checkpoint.to_payload()
        ):
            raise GameLifecycleError("Primary mission scoring commit checkpoint authority drifted.")
        records = tuple(
            record
            for record in state.objective_control_records
            if record.record_id == payload.get("objective_control_record_id")
        )
        if len(records) != 1:
            raise GameLifecycleError("Primary mission scoring commit control authority drifted.")
        if records[0].timing is not ObjectiveControlTiming.TURN_END:
            return False
    cleanups = tuple(
        cleanup
        for cleanup in state.end_turn_cleanup_states
        if cleanup.completes_boundary
        and cleanup.battle_round == checkpoint.battle_round
        and cleanup.active_player_id == checkpoint.active_player_id
        and cleanup.phase == checkpoint.phase
    )
    if len(cleanups) > 1:
        raise GameLifecycleError("Primary mission scoring commit turn cleanup authority drifted.")
    # Supported state-backed scoring may commit before native cleanup.
    # Action-bearing historical checkpoints remain pre-cleanup even when the
    # retained current state later contains that turn's completed cleanup.
    return bool(cleanups) and not (
        checkpoint.advanced_unit_state_jsons or checkpoint.fell_back_unit_state_jsons
    )


def _validate_battle_shock_authority(
    *,
    state: GameState,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    checkpoint_index: int,
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> None:
    authority = battle_shock_state_authority_before_event(
        state=state,
        event_records=event_records,
        decision_records=decision_records,
        event_index=checkpoint_index,
    )
    if authority.battle_shocked_unit_ids != tuple(checkpoint.battle_shocked_unit_instance_ids):
        raise GameLifecycleError("Primary mission Battle-shock state lacks result authority.")


def _shooting_declaration_ids(
    *,
    event_records: tuple[EventRecord, ...],
    decision_records: tuple[DecisionRecord, ...],
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> set[str]:
    if checkpoint.phase != BattlePhase.SHOOTING.value:
        return set()
    declared: set[str] = set()
    for event_index, event in enumerate(event_records):
        if event.event_type != "shooting_declaration_accepted":
            continue
        payload = _event_payload(event, context="shooting declaration")
        validate_primary_mission_shooting_event_decision_authority(
            event_records=event_records,
            decision_records=decision_records,
            mutation_index=event_index,
            payload=payload,
        )
        if not _same_game(payload=payload, checkpoint=checkpoint):
            continue
        if payload.get("battle_round") != checkpoint.battle_round:
            continue
        if payload.get("active_player_id") != checkpoint.player_id:
            continue
        if payload.get("phase") != BattlePhase.SHOOTING.value:
            raise GameLifecycleError("Primary mission shooting history phase drifted.")
        unit_id = _payload_string(payload, key="unit_instance_id", context="shooting declaration")
        pools = payload.get("attack_pools")
        if not isinstance(pools, list):
            raise GameLifecycleError("Primary mission shooting attack-pool inventory is invalid.")
        for pool in pools:
            if not isinstance(pool, dict):
                raise GameLifecycleError("Primary mission shooting attack pool is invalid.")
            RangedAttackPool.from_payload(cast(RangedAttackPoolPayload, pool))
        ineligible = payload.get("ineligible_unit_instance_ids")
        if not isinstance(ineligible, list) or any(type(value) is not str for value in ineligible):
            raise GameLifecycleError("Primary mission shooting causal inventory is invalid.")
        # Firing Deck restricts passengers; they did not themselves shoot.
        # Accepted selection without attacks does not mark the unit as having shot.
        if pools:
            declared.add(unit_id)
    return declared


def _same_game(
    *,
    payload: dict[str, JsonValue],
    checkpoint: PrimaryMissionBoundaryCheckpoint,
) -> bool:
    game_id = payload.get("game_id")
    if type(game_id) is not str:
        raise GameLifecycleError("Primary mission causal-history game identity is invalid.")
    if game_id != checkpoint.game_id:
        raise GameLifecycleError("Primary mission causal-history game identity drifted.")
    return True


def _event_payload(event: EventRecord, *, context: str) -> dict[str, JsonValue]:
    if not isinstance(event.payload, dict):
        raise GameLifecycleError(f"Primary mission {context} event payload is invalid.")
    return event.payload


def _payload_string(
    payload: dict[str, JsonValue],
    *,
    key: str,
    context: str,
) -> str:
    value = payload.get(key)
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(f"Primary mission {context} {key} is invalid.")
    return value


def _unit_ids_from_state_jsons(values: tuple[str, ...]) -> set[str]:
    unit_ids: set[str] = set()
    for value in values:
        try:
            decoded: object = json.loads(value)
        except json.JSONDecodeError as exc:
            raise GameLifecycleError("Primary mission movement-state JSON is invalid.") from exc
        if not isinstance(decoded, dict):
            raise GameLifecycleError("Primary mission movement-state payload is invalid.")
        raw = cast(dict[object, object], decoded)
        unit_id = raw.get("unit_instance_id")
        if type(unit_id) is not str:
            raise GameLifecycleError("Primary mission movement-state unit identity is invalid.")
        unit_ids.add(unit_id)
    return unit_ids


__all__ = (
    "turn_actions_expired",
    "validate_primary_mission_boundary_unit_history_authority",
)
