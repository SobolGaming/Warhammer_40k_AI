"""Physical pre-hit count evidence for deferred selected-target attack histories."""

from __future__ import annotations

from typing import cast

from warhammer40k_core.engine.attack_sequence import AttackSequence, AttackSequenceStep
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.event_log import EventRecord, JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError


def require_single_gathered_count(
    *,
    sequence: AttackSequence,
    declared: dict[str, JsonValue],
    declaration: DecisionRecord,
    decision_records: tuple[DecisionRecord, ...],
    events: tuple[EventRecord, ...],
    declaration_index: int,
    completion_index: int,
) -> None:
    """Re-derive one ordinary deferred count from the physical pre-hit journal."""
    from dataclasses import replace

    from warhammer40k_core.engine.event_log import canonical_json
    from warhammer40k_core.engine.random_profile_attack_groups import validate_profile_attack_group
    from warhammer40k_core.engine.ranged_attack_count_gathering import RANGED_ATTACK_COUNTS_GATHERED
    from warhammer40k_core.engine.weapon_declaration import (
        RangedAttackPool,
        RangedAttackPoolPayload,
        WeaponDeclaration,
    )

    raw = declared.get("attack_pools")
    if not isinstance(raw, list) or len(raw) != 1 or not isinstance(raw[0], dict):
        raise GameLifecycleError("Selected-target deferred count requires one declared pool.")
    pool = RangedAttackPool.from_payload(cast(RangedAttackPoolPayload, raw[0]))
    if (
        canonical_json(raw) != canonical_json(validate_json_value([pool.to_payload()]))
        or pool.attacks != 0
        or pool.pending_attack_count_bonus is None
        or pool.firing_deck_source_unit_instance_id is not None
        or pool.firing_deck_source_model_instance_id is not None
    ):
        raise GameLifecycleError("Selected-target deferred pool origin drifted.")
    submitted = declaration.result.payload
    weapon = WeaponDeclaration(
        weapon_instance_id=pool.weapon_instance_id,
        attacker_model_instance_id=pool.attacker_model_instance_id,
        wargear_id=pool.wargear_id,
        weapon_profile_id=pool.weapon_profile_id,
        target_unit_instance_id=pool.target_unit_instance_id,
        shooting_type=pool.shooting_type,
        selected_weapon_ability_ids=pool.selected_weapon_ability_ids,
    )
    if (
        declaration.request.decision_type != "submit_shooting_declaration"
        or not isinstance(submitted, dict)
        or submitted.get("proposal_request_id") != declaration.request.request_id
        or submitted.get("player_id") != sequence.attacker_player_id
        or submitted.get("unit_instance_id") != sequence.attacking_unit_instance_id
        or submitted.get("firing_deck_selection") is not None
        or submitted.get("declarations") != [weapon.to_payload()]
    ):
        raise GameLifecycleError("Selected-target deferred weapon submission drifted.")

    sid = sequence.sequence_id
    count_index: int | None = None
    first_hit: int | None = None
    hits = 0
    # Gathering emits the original roll and its characteristic record in succession.
    # A Command Re-roll may intervene before the count is settled.
    ordered_rolls: set[str] = set()
    for index in range(declaration_index + 1, len(events)):
        event = events[index]
        body = event.payload
        if not isinstance(body, dict):
            continue
        if event.event_type == "random_characteristic_rolled" and count_index is None:
            prior = events[index - 1]
            roll = body.get("roll_state")
            if (
                prior.event_type == "dice_rolled"
                and isinstance(prior.payload, dict)
                and isinstance(roll, dict)
                and roll.get("original_result") == prior.payload
                and isinstance(roll_id := prior.payload.get("roll_id"), str)
            ):
                ordered_rolls.add(roll_id)
        if event.event_type == "target_replacement_resolved":
            context = body.get("context")
            if isinstance(context, dict) and context.get("action_id") == sid:
                raise GameLifecycleError("Selected-target deferred retarget is unsupported.")
        if body.get("sequence_id") != sid:
            continue
        if event.event_type == RANGED_ATTACK_COUNTS_GATHERED:
            rows = body.get("counts")
            if (
                count_index is not None
                or not isinstance(rows, list)
                or len(rows) != 1
                or not isinstance(rows[0], dict)
                or not isinstance(count_roll_id := rows[0].get("roll_id"), str)
                or count_roll_id not in ordered_rolls
                or rows[0].get("attacks") != sequence.attack_pools[0].attacks
            ):
                raise GameLifecycleError("Selected-target gathered count drifted.")
            count_index = index
        if (
            event.event_type == "attack_sequence_step"
            and body.get("step") == AttackSequenceStep.HIT.value
        ):
            if (
                index >= completion_index
                or type(body.get("pool_index")) is not int
                or body.get("pool_index") != 0
                or type(body.get("attack_index")) is not int
                or body.get("attack_index") != hits
            ):
                raise GameLifecycleError("Selected-target deferred hit order drifted.")
            if first_hit is None:
                first_hit = index
            hits += 1
    if (
        count_index is None
        or first_hit is None
        or not declaration_index < count_index < first_hit < completion_index
        or replace(pool, attacks=hits, pending_attack_count_bonus=None) != sequence.attack_pools[0]
    ):
        raise GameLifecycleError("Selected-target count history drifted.")
    groups = tuple(
        record
        for record in decision_records
        if record.request.decision_type == "select_attack_weapon_group"
        and isinstance(record.request.payload, dict)
        and record.request.payload.get("sequence_id") == sid
    )
    if (
        len(groups) != 1
        or groups[0].request.actor_id != sequence.attacker_player_id
        or groups[0].result.actor_id != sequence.attacker_player_id
    ):
        raise GameLifecycleError("Selected-target count group owner drifted.")
    # This verifies the selected group and applies count evidence from recorded dice only.
    validate_profile_attack_group(
        sequence_id=sid,
        pool_index=0,
        attack_index=0,
        target_unit_instance_id=pool.target_unit_instance_id,
        events=events[:first_hit],
        decisions=decision_records,
    )
