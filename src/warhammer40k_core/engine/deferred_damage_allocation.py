"""Resolve a forced live allocation before converting Damage to non-spilling mortals."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import msgspec

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.dice import (
    DiceRollSpec,
    RandomCharacteristicRoll,
    RandomCharacteristicTiming,
)
from warhammer40k_core.core.modified_dice import (
    ModifiedRollResult,
    ModifiedRollResultPayload,
    UnmodifiedRollResult,
)
from warhammer40k_core.core.modifiers import (
    Modifier,
    ModifierOperation,
    ModifierPayload,
    ModifierTerm,
    RollModifierOperation,
)
from warhammer40k_core.core.weapon_profiles import DamageProfile
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.attack_damage_modifier_selection import (
    allocated_damage_characteristic_operations,
    damage_characteristic_operations,
    damage_value_from_operations,
    generic_allocated_damage_characteristic_operations,
    select_attack_damage_modifiers,
)
from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
from warhammer40k_core.engine.dice_roll_history import latest_roll_state
from warhammer40k_core.engine.event_log import (
    EventRecord,
    JsonValue,
    canonical_json,
    validate_json_value,
)
from warhammer40k_core.engine.modifier_evaluation import (
    ModifierEvaluationSubject,
    selected_modifiers_for_occurrence,
)
from warhammer40k_core.engine.mortal_wound_target_lineage import MortalWoundTargetLineage
from warhammer40k_core.engine.phase import GameLifecycleError, LifecycleStatus
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.weapon_abilities import DEVASTATING_WOUNDS_RULE_ID

if TYPE_CHECKING:
    from warhammer40k_core.engine.attack_sequence_state import AttackSequence
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.decision_record import DecisionRecord
    from warhammer40k_core.engine.deferred_mortal_wounds import DeferredMortalWounds
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        MortalWoundApplicationAuthority,
    )
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


@dataclass(frozen=True, slots=True)
class Settlement:
    amount: int
    pending: LifecycleStatus | None = None
    evidence: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])


def _object(value: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise GameLifecycleError("Deferred Damage requires an object.")
    return value


def _int(value: JsonValue) -> int:
    if type(value) is not int:
        raise GameLifecycleError("Deferred Damage requires an integer.")
    return value


def _origin(
    sequence: AttackSequence,
    entry: DeferredMortalWounds,
    events: tuple[EventRecord, ...],
    records: tuple[DecisionRecord, ...],
) -> tuple[int, int, int]:
    """Validate the original occurrence, independent of the later live priority tier."""
    key = entry.attack_context_id
    critical = None
    index = None
    ordinal = None
    committed = False
    for event in events:
        p = event.payload
        if (
            not isinstance(p, dict)
            or p.get("sequence_id") != sequence.sequence_id
            or p.get("attack_context_id") != key
        ):
            continue
        if event.event_type == "attack_sequence_step":
            if p.get("step") == "critical_wound":
                if critical is not None or index is not None:
                    raise GameLifecycleError("Duplicate deferred critical wound.")
                critical = _object(p.get("payload"))
                if critical.get("successful") is not True or critical.get("critical") is not True:
                    raise GameLifecycleError("Deferred critical wound did not succeed.")
            elif p.get("step") == "damage":
                row = _object(p.get("payload"))
                if (
                    critical is None
                    or index is not None
                    or canonical_json(row.get("deferred_mortal_wounds"))
                    != canonical_json(entry.to_payload())
                ):
                    raise GameLifecycleError("Deferred Damage queued source or budget drift.")
                index = _int(p.get("pool_index"))
                ordinal = _int(p.get("attack_index"))
        if event.event_type == "devastating_wounds_deferred":
            if (
                index is None
                or committed
                or entry.source_rule_id != DEVASTATING_WOUNDS_RULE_ID
                or p.get("source_rule_id") != entry.source_rule_id
                or p.get("target_unit_instance_id") != entry.target_unit_instance_id
                or _int(p.get("mortal_wounds")) != entry.mortal_wounds
            ):
                raise GameLifecycleError("Deferred Damage receipt drift.")
            committed = True
    if (
        not committed
        or critical is None
        or index is None
        or not 0 <= index < len(sequence.attack_pools)
    ):
        raise GameLifecycleError("Missing deferred Damage occurrence.")
    if ordinal is None or ordinal < 0:
        raise GameLifecycleError("Deferred Damage has no attack ordinal.")
    identity = f"{sequence.sequence_id}:pool-{index + 1:03d}:attack-{ordinal + 1:03d}"
    if key != identity and not key.startswith(identity + ":generated-hit-"):
        raise GameLifecycleError("Deferred Damage occurrence drift.")
    _physical_source(sequence, entry, records, index, ordinal)
    _validate_precision(
        records, sequence.sequence_id, index, sequence.attacker_player_id, entry.priority_model_ids
    )
    return index, _int(critical.get("strength")), _int(critical.get("toughness"))


def _validate_precision(
    records: tuple[DecisionRecord, ...],
    sequence_id: str,
    index: int,
    actor_id: str,
    priority: tuple[str, ...],
) -> None:
    selected: tuple[str, ...] = ()
    for rec in records:
        if rec.request.decision_type != "select_precision_allocation":
            continue
        context = _object(_object(rec.request.payload).get("attack_context"))
        if context.get("sequence_id") != sequence_id or context.get("pool_index") != index:
            continue
        rec.result.validate_for_request(rec.request)
        models = _object(rec.result.payload).get("selected_model_ids")
        if (
            rec.request.actor_id != actor_id
            or not isinstance(models, list)
            or any(type(m) is not str for m in models)
        ):
            raise GameLifecycleError("Deferred Damage Precision owner or model drift.")
        selected = tuple(sorted(m for m in models if isinstance(m, str)))
    if selected != priority:
        raise GameLifecycleError("Deferred Damage Precision priority drift.")


def _physical_source(
    sequence: AttackSequence,
    entry: DeferredMortalWounds,
    records: tuple[DecisionRecord, ...],
    index: int,
    ordinal: int,
) -> None:
    from warhammer40k_core.engine.attack_sequence_selection import (
        selected_attack_weapon_group_from_result,
    )

    physical = index
    seen = False
    for record in records:
        if record.request.decision_type != "select_attack_weapon_group":
            continue
        if _object(record.result.payload).get("sequence_id") != sequence.sequence_id:
            continue
        group = selected_attack_weapon_group_from_result(record.result)
        if group.primary_pool_index != index:
            continue
        record.result.validate_for_request(record.request)
        if seen or record.request.actor_id != sequence.attacker_player_id:
            raise GameLifecycleError("Ambiguous deferred Damage group.")
        seen = True
        for item in group.contributions:
            if not 0 <= item.pool_index < len(sequence.attack_pools):
                raise GameLifecycleError("Deferred Damage group is outside the attack ledger.")
            pool = sequence.attack_pools[item.pool_index]
            if (
                pool.weapon_instance_id != item.weapon_instance_id
                or pool.attacker_model_instance_id != item.attacker_model_instance_id
                or (not group.counts_pending and pool.attacks != item.attacks)
            ):
                raise GameLifecycleError("Deferred Damage contribution drift.")
            if ordinal < pool.attacks:
                physical = item.pool_index
                break
            ordinal -= pool.attacks
        else:
            raise GameLifecycleError("Deferred Damage physical roll is not in its group.")
    pool = sequence.attack_pools[physical]
    if (
        ordinal >= pool.attacks
        or pool.target_unit_instance_id != entry.target_unit_instance_id
        or pool.attacker_model_instance_id != entry.source_model_instance_id
        or pool.weapon_profile_id != entry.source_weapon_profile.profile_id
    ):
        raise GameLifecycleError("Deferred Damage physical source drift.")


def validate_deferred_queue(
    state: GameState, decisions: DecisionController, registry: RuntimeModifierRegistry
) -> None:
    """An outstanding item must exist exactly until its own application starts."""
    grants = {
        (b.modifier_id, b.source_id): b.fixed_divisor
        for b in registry.allocated_attack_damage_modifier_bindings
        if b.operation is RollModifierOperation.DIVIDE
    }
    if not grants:
        return
    pending: dict[tuple[str, str], int] = {}
    steps: dict[tuple[str, str], dict[str, JsonValue]] = {}
    for event in decisions.event_log.records:
        p = event.payload
        if not isinstance(p, dict):
            continue
        if event.event_type == "attack_sequence_step" and p.get("step") == "damage":
            step = p.get("payload")
            if not isinstance(step, dict) or not isinstance(
                step.get("deferred_mortal_wounds"), dict
            ):
                continue
            recorded_entry = _object(step.get("deferred_mortal_wounds"))
            if recorded_entry.get("source_rule_id") != DEVASTATING_WOUNDS_RULE_ID:
                continue
            sequence, attack = p.get("sequence_id"), p.get("attack_context_id")
            if (
                not isinstance(sequence, str)
                or not isinstance(attack, str)
                or (sequence, attack) in steps
            ):
                raise GameLifecycleError("Ambiguous deferred Damage step.")
            steps[sequence, attack] = p
        elif event.event_type == "devastating_wounds_deferred":
            sequence, attack = p.get("sequence_id"), p.get("attack_context_id")
            if not isinstance(sequence, str) or not isinstance(attack, str):
                raise GameLifecycleError("Missing deferred Damage identity.")
            if (sequence, attack) in pending:
                raise GameLifecycleError("Repeated deferred Damage occurrence.")
            pending[sequence, attack] = _int(p.get("mortal_wounds"))
        elif event.event_type == "mortal_wound_application_started":
            ctx = p.get("source_context")
            if not isinstance(ctx, dict) or ctx.get("source_kind") != "devastating_wounds":
                continue
            sequence = ctx.get("sequence_id")
            ids = ctx.get("attack_context_ids")
            if (
                not isinstance(sequence, str)
                or not isinstance(ids, list)
                or len(ids) != 1
                or not isinstance(ids[0], str)
            ):
                raise GameLifecycleError("Invalid deferred Damage application identity.")
            original = pending.pop((sequence, ids[0]), None)
            if original is None:
                raise GameLifecycleError("Unmatched deferred Damage application.")
            step = steps.pop((sequence, ids[0]), None)
            if "allocated_damage" not in ctx:
                if original != _int(p.get("mortal_wounds")):
                    raise GameLifecycleError("Missing allocated Damage evidence.")
                continue
            if step is None:
                raise GameLifecycleError("Missing allocated Damage attack step.")
            _validate_divisor_source(state, decisions, p, ctx, ids[0], grants, step)
    for host in (
        state.shooting_phase_state,
        state.fight_phase_state,
        state.out_of_phase_shooting_state,
    ):
        if host is None or host.attack_sequence is None:
            continue
        active = host.attack_sequence
        expected = tuple(key for seq, key in pending if seq == active.sequence_id)
        entries = tuple(e for e in active.deferred_mortal_wounds if e.source_permission is None)
        if tuple(e.attack_context_id for e in entries) != expected:
            raise GameLifecycleError("Outstanding deferred Damage queue drift.")
        for entry in entries:
            _original_damage(state, decisions, active, entry)
            del pending[active.sequence_id, entry.attack_context_id]
    if pending:
        raise GameLifecycleError("Deferred Damage is missing its active sequence.")


def _validate_divisor_source(
    state: GameState,
    decisions: DecisionController,
    packet: dict[str, JsonValue],
    source: dict[str, JsonValue],
    attack_id: str,
    grants: dict[tuple[str, str], int | None],
    step: dict[str, JsonValue],
) -> None:
    from warhammer40k_core.engine.model_ownership_history import historical_physical_unit_id
    from warhammer40k_core.engine.mortal_wound_application_authority import (
        MortalWoundApplicationAuthority,
    )

    root = MortalWoundApplicationAuthority.from_payload(packet)
    owner = root.defender_player_id
    evidence = root.destruction_evidence
    if evidence is None:
        raise GameLifecycleError("Allocated Damage lacks its original attack.")
    origin = evidence.destruction_attribution
    provenance = origin.destruction_provenance
    weapon = provenance.source_weapon_profile
    if (
        weapon is None
        or provenance.attack_context_id != attack_id
        or origin.attacking_unit_instance_id is None
        or origin.attacking_model_instance_id is None
    ):
        raise GameLifecycleError("Allocated Damage attack occurrence drift.")

    entry = _object(_object(step.get("payload")).get("deferred_mortal_wounds"))
    sequence_id = source.get("sequence_id")
    if (
        not isinstance(sequence_id, str)
        or entry.get("priority_model_ids") != list(root.priority_model_ids)
        or entry.get("attack_context_id") != attack_id
        or entry.get("target_unit_instance_id") != root.target_unit_instance_id
        or entry.get("source_model_instance_id") != origin.attacking_model_instance_id
        or canonical_json(entry.get("source_weapon_profile")) != canonical_json(weapon.to_payload())
    ):
        raise GameLifecycleError("Allocated Damage original weapon or priority drift.")
    _validate_precision(
        decisions.records,
        sequence_id,
        _int(step.get("pool_index")),
        evidence.destroying_player_id,
        root.priority_model_ids,
    )
    proof = _object(source.get("allocated_damage"))
    model = proof.get("model_id")
    if not isinstance(model, str):
        raise GameLifecycleError("Missing allocated Damage owner.")
    unit_id = historical_physical_unit_id(state=state, model_instance_id=model)
    army = state.army_definition_for_player(owner)
    if army is None or not any(u.unit_instance_id == unit_id for u in army.units):
        raise GameLifecycleError("Allocated Damage physical owner drift.")
    unit = army.unit_by_id(unit_id)
    sources = {(a.ability_id, a.source_id) for a in unit.datasheet_abilities}
    operations = _operations(proof)
    raw = _source_value(decisions, evidence.destroying_player_id, attack_id, weapon.damage_profile)
    if raw != _int(proof.get("source_value")):
        raise GameLifecycleError("Allocated Damage differs from the original attack roll.")
    base_count = _int(proof.get("base_count"))
    subject = ModifierEvaluationSubject(
        origin.attacking_unit_instance_id,
        ModifierIgnoreKind.DAMAGE_CHARACTERISTIC,
        origin.attacking_model_instance_id,
        weapon.profile_id,
    )
    # Range-qualified Melta is a separate contribution to the original characteristic.
    from warhammer40k_core.core.weapon_profiles import WeaponKeyword
    from warhammer40k_core.engine.weapon_abilities import MELTA_RULE_ID

    base = operations[:base_count]
    characteristic = weapon.damage_profile.modifiers
    if base and base[-1].modifier_id == MELTA_RULE_ID:
        if WeaponKeyword.MELTA not in weapon.keywords:
            raise GameLifecycleError("Unexpected Melta in deferred Damage.")
        characteristic = damage_characteristic_operations(
            weapon.damage_profile, melta_bonus=base[-1].operand
        )
    if base != selected_modifiers_for_occurrence(
        decision_records=decisions.records,
        occurrence_id=f"{attack_id}:damage-characteristic",
        subject=subject,
        modifiers=characteristic,
    ):
        raise GameLifecycleError("Allocated Damage original operations differ from weapon.")
    seen: set[tuple[str, str]] = set()
    for op in operations[base_count:]:
        if op.operation is not ModifierOperation.DIVIDE:
            continue
        if op.source_id is None:
            raise GameLifecycleError("Missing allocated Damage source.")
        key = op.modifier_id, op.source_id
        if key not in grants or key not in sources or key in seen:
            raise GameLifecycleError("Allocated Damage source differs from bearer grant.")
        divisor = grants[key]
        if divisor is not None and op != ModifierTerm(ModifierOperation.DIVIDE, divisor).bind(
            modifier_id=key[0], source_id=key[1], characteristic=Characteristic.DAMAGE
        ):
            raise GameLifecycleError("Allocated Damage differs from registered divisor.")
        seen.add(key)
    if not seen:
        from warhammer40k_core.engine.modifier_evaluation import selection_history

        if (
            selection_history(
                decision_records=decisions.records,
                occurrence_id=f"{attack_id}:allocated-damage-characteristic",
                subject=subject,
            )
            is None
        ):
            raise GameLifecycleError("Missing allocated Damage division or ignore choice.")


def _source_value(
    decisions: DecisionController, player_id: str, attack_id: str, profile: DamageProfile
) -> int:
    if profile.fixed_damage is not None:
        return (
            profile.fixed_damage
            if profile.source_fixed_value is None
            else profile.source_fixed_value
        )
    expression = profile.dice_expression
    if expression is None:
        raise GameLifecycleError("Deferred Damage has no expression.")
    scope = attack_id + ":damage"
    matches = [
        e.payload
        for e in decisions.event_log.records
        if e.event_type == "random_characteristic_rolled"
        and isinstance(e.payload, dict)
        and e.payload.get("scope_id") == scope
    ]
    if len(matches) != 1:
        raise GameLifecycleError("Deferred Damage original roll is not unique.")
    p = matches[0]
    roll_id = _object(_object(p.get("roll_state")).get("original_result")).get("roll_id")
    if not isinstance(roll_id, str):
        raise GameLifecycleError("Deferred Damage original roll is missing.")
    physical = latest_roll_state(decisions=decisions, roll_id=roll_id)
    if physical.original_result.spec != DiceRollSpec(
        expression=expression,
        actor_id=player_id,
        reason="Phase 13C random Damage roll",
        roll_type=f"random_characteristic.damage.per_attack.{scope}",
    ):
        raise GameLifecycleError("Deferred Damage roll scope drift.")
    roll = RandomCharacteristicRoll(
        Characteristic.DAMAGE,
        RandomCharacteristicTiming.PER_ATTACK,
        scope,
        physical,
        physical.current_total,
    )
    try:
        modified = ModifiedRollResult.from_payload(
            msgspec.convert(p.get("modified_roll"), type=ModifiedRollResultPayload)
        )
    except (msgspec.ValidationError, ValueError) as exc:
        raise GameLifecycleError("Deferred Damage modified roll drift.") from exc
    if (
        modified.unmodified != UnmodifiedRollResult.from_state(physical)
        or modified.intrinsic_offset != expression.modifier
        or canonical_json(p)
        != canonical_json({**roll.to_payload(), "modified_roll": modified.to_payload()})
    ):
        raise GameLifecycleError("Deferred Damage physical roll drift.")
    return modified.final_value


def _original_damage(
    state: GameState,
    decisions: DecisionController,
    sequence: AttackSequence,
    entry: DeferredMortalWounds,
) -> tuple[int, tuple[Modifier, ...], int, int]:
    from warhammer40k_core.engine.attack_sequence_hit_wound import _melta_damage_modifier

    target = rules_unit_view_by_id(state=state, unit_instance_id=entry.target_unit_instance_id)
    index, strength, toughness = _origin(
        sequence, entry, decisions.event_log.records, decisions.records
    )
    pool = sequence.attack_pools[index]
    raw = _source_value(
        decisions,
        sequence.attacker_player_id,
        entry.attack_context_id,
        entry.source_weapon_profile.damage_profile,
    )
    bonus = _melta_damage_modifier(
        pool, target_keywords=target.keywords, name_keywords=target.datasheet_name_keywords
    )
    operations = selected_modifiers_for_occurrence(
        decision_records=decisions.records,
        occurrence_id=f"{entry.attack_context_id}:damage-characteristic",
        subject=ModifierEvaluationSubject(
            sequence.attacking_unit_instance_id,
            ModifierIgnoreKind.DAMAGE_CHARACTERISTIC,
            pool.attacker_model_instance_id,
            pool.weapon_profile_id,
        ),
        modifiers=damage_characteristic_operations(
            entry.source_weapon_profile.damage_profile, melta_bonus=bonus
        ),
    )
    if damage_value_from_operations(raw, operations) != entry.mortal_wounds:
        raise GameLifecycleError("Deferred Damage differs from original characteristic.")
    return raw, operations, strength, toughness


def settle_damage(
    *,
    state: GameState,
    decisions: DecisionController,
    registry: RuntimeModifierRegistry,
    sequence: AttackSequence,
    entry: DeferredMortalWounds,
) -> Settlement:
    """Only force a recipient when the ordinary live allocation rules force it."""
    from warhammer40k_core.engine.mortal_wound_model_allocation import (
        mortal_wound_priority_selection,
    )

    unchanged = Settlement(entry.mortal_wounds)
    if entry.source_permission is not None or not any(
        b.operation is RollModifierOperation.DIVIDE
        for b in registry.allocated_attack_damage_modifier_bindings
    ):
        return unchanged
    target = rules_unit_view_by_id(state=state, unit_instance_id=entry.target_unit_instance_id)
    lineage = MortalWoundTargetLineage.freeze(
        state=state,
        target_unit_instance_id=entry.target_unit_instance_id,
        owner_player_id=target.owner_player_id,
    )
    alive, _ = lineage.alive_models_for_policy(state=state)
    if not alive:
        return unchanged
    ids, _ = mortal_wound_priority_selection(
        state=state,
        target_unit_instance_id=entry.target_unit_instance_id,
        priority_model_ids=entry.priority_model_ids,
        target_lineage=lineage,
    )
    for model in ids:
        context = AllocatedAttackDamageModifierContext(
            state=state,
            source_phase=sequence.source_phase,
            attacking_unit_instance_id=sequence.attacking_unit_instance_id,
            attacker_model_instance_id=entry.source_model_instance_id,
            target_unit_instance_id=entry.target_unit_instance_id,
            allocated_model_instance_id=model,
            weapon_profile=entry.source_weapon_profile,
            current_value=entry.mortal_wounds,
        )
        allocated = registry.allocated_attack_damage_modifiers(context)
        if not any(m.operation is RollModifierOperation.DIVIDE for m in allocated):
            continue
        if len(ids) != 1:
            raise GameLifecycleError(
                "Deferred Damage needs a recipient before a non-uniform budget."
            )
        raw, operations, strength, toughness = _original_damage(state, decisions, sequence, entry)
        selected = select_attack_damage_modifiers(
            state=state,
            decisions=decisions,
            registry=registry,
            modifiers=(
                *allocated_damage_characteristic_operations(allocated),
                *generic_allocated_damage_characteristic_operations(
                    context, attack_strength=strength, target_toughness=toughness
                ),
            ),
            kind=ModifierIgnoreKind.DAMAGE_CHARACTERISTIC,
            stage="allocated-damage-characteristic",
            attack_context_id=entry.attack_context_id,
            attacking_unit_instance_id=sequence.attacking_unit_instance_id,
            attacker_model_instance_id=entry.source_model_instance_id,
            attacker_player_id=sequence.attacker_player_id,
            target_unit_instance_id=entry.target_unit_instance_id,
            weapon_profile=entry.source_weapon_profile,
            attack_strength=strength,
            target_toughness=toughness,
            source_phase=sequence.source_phase,
            allocated_model_instance_id=model,
        )
        if selected.pending_status is not None:
            return Settlement(entry.mortal_wounds, selected.pending_status)
        stack = (*operations, *selected.modifiers)
        amount = damage_value_from_operations(raw, stack)
        return Settlement(
            amount,
            evidence={
                "allocated_damage": validate_json_value(
                    {
                        "model_id": model,
                        "source_value": raw,
                        "original_amount": entry.mortal_wounds,
                        "base_count": len(operations),
                        "operations": [o.to_payload() for o in stack],
                    }
                )
            },
        )
    return unchanged


def _operations(proof: dict[str, JsonValue]) -> tuple[Modifier, ...]:
    try:
        terms = msgspec.convert(proof.get("operations"), type=list[ModifierPayload])
        return tuple(Modifier.from_payload(t) for t in terms)
    except (msgspec.ValidationError, ValueError) as exc:
        raise GameLifecycleError("Deferred Damage operations malformed.") from exc


def validate_recipient(source: dict[str, JsonValue], amount: int, model: str) -> None:
    proof = _object(source.get("allocated_damage"))
    operations = _operations(proof)
    base_count = _int(proof.get("base_count"))
    raw = _int(proof.get("source_value"))
    if (
        base_count < 0
        or base_count > len(operations)
        or damage_value_from_operations(raw, operations[:base_count])
        != _int(proof.get("original_amount"))
        or source.get("source_kind") != "devastating_wounds"
        or proof.get("model_id") != model
        or damage_value_from_operations(_int(proof.get("source_value")), operations) != amount
    ):
        raise GameLifecycleError("Deferred Damage settled recipient or budget drift.")


def validate_settled(
    state: GameState,
    authority: MortalWoundApplicationAuthority,
    events: tuple[EventRecord, ...],
    start: int,
) -> None:
    """Check a settled attack against its original deferral and physical allocations."""
    source = _object(authority.source_context)
    proof = _object(source.get("allocated_damage"))
    model = proof.get("model_id")
    ids = source.get("attack_context_ids")
    if (
        not isinstance(model, str)
        or not isinstance(ids, list)
        or len(ids) != 1
        or not isinstance(ids[0], str)
        or authority.spill_over
        or authority.source_rule_id != DEVASTATING_WOUNDS_RULE_ID
        or source.get("source_permission") is not None
        or source.get("target_unit_instance_id") != authority.target_unit_instance_id
    ):
        raise GameLifecycleError("Invalid deferred Damage application.")
    authority.target_lineage.assert_contains_model(state=state, model_instance_id=model)
    validate_recipient(source, authority.mortal_wounds, model)
    found = False
    allocated = False
    for index, event in enumerate(events):
        p = event.payload
        if not isinstance(p, dict):
            continue
        if (
            event.event_type == "devastating_wounds_deferred"
            and p.get("attack_context_id") == ids[0]
        ):
            if (
                found
                or index >= start
                or p.get("sequence_id") != source.get("sequence_id")
                or p.get("target_unit_instance_id") != authority.target_unit_instance_id
                or p.get("source_rule_id") != authority.source_rule_id
                or _int(p.get("mortal_wounds")) != proof.get("original_amount")
            ):
                raise GameLifecycleError("Settled deferred Damage origin drift.")
            found = True
        if (
            event.event_type == "mortal_wound_model_allocated"
            and p.get("application_id") == authority.application_id
        ):
            if (
                index <= start
                or p.get("selected_model_id") != model
                or p.get("legal_model_ids") != [model]
            ):
                raise GameLifecycleError("Settled deferred Damage allocation drift.")
            allocated = True
    if not found:
        raise GameLifecycleError("Missing settled Damage origin.")
    if not allocated:
        from warhammer40k_core.engine.mortal_wound_model_allocation import (
            mortal_wound_priority_selection,
        )

        eligible, _ = mortal_wound_priority_selection(
            state=state,
            target_unit_instance_id=authority.target_unit_instance_id,
            priority_model_ids=authority.priority_model_ids,
            target_lineage=authority.target_lineage,
        )
        if eligible != (model,):
            raise GameLifecycleError("Settled deferred Damage live priority drift.")
