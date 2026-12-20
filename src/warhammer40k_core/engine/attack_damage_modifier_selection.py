"""Source-preserving Damage selections shared by normal and mortal attacks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import (
    Modifier,
    ModifierOperation,
    ModifierTerm,
    RollModifier,
    RollModifierOperation,
)
from warhammer40k_core.core.profile_modifier_trace import CharacteristicModifierTrace
from warhammer40k_core.core.weapon_profiles import DamageProfile, WeaponProfile
from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
from warhammer40k_core.engine.damage_allocation import SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE
from warhammer40k_core.engine.effects import GENERIC_RULE_EFFECT_KIND
from warhammer40k_core.engine.event_log import JsonValue, canonical_json
from warhammer40k_core.engine.modifier_evaluation import (
    ModifierEvaluationResult,
    ModifierEvaluationSubject,
    select_modifiers,
)
from warhammer40k_core.engine.modifier_permission_context import ModifierPermissionAttackContext
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import rule_ir_weapon_selector_applies
from warhammer40k_core.engine.weapon_abilities import MELTA_RULE_ID
from warhammer40k_core.rules.rule_ir import APPLY_ON_ATTACK_ALLOCATION_PARAMETER, RuleEffectKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
        AllocatedAttackDamageModifierContext,
    )
    from warhammer40k_core.engine.decision_controller import DecisionController
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.generic_rule_effect_targets import GenericAttackEffect
    from warhammer40k_core.engine.runtime_modifiers import RuntimeModifierRegistry


def damage_characteristic_operations(
    profile: DamageProfile, *, melta_bonus: int
) -> tuple[Modifier, ...]:
    if type(melta_bonus) is not int or melta_bonus < 0:
        raise GameLifecycleError("Melta damage bonus must be a non-negative integer.")
    if melta_bonus == 0:
        return profile.modifiers
    return (
        *profile.modifiers,
        ModifierTerm(ModifierOperation.ADD, melta_bonus).bind(
            modifier_id=MELTA_RULE_ID,
            source_id=MELTA_RULE_ID,
            characteristic=Characteristic.DAMAGE,
        ),
    )


def select_attack_damage_modifiers[T: Modifier | RollModifier](
    *,
    state: GameState,
    decisions: DecisionController,
    registry: RuntimeModifierRegistry,
    modifiers: tuple[T, ...],
    kind: ModifierIgnoreKind,
    stage: str,
    attack_context_id: str,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str,
    attacker_player_id: str,
    target_unit_instance_id: str,
    weapon_profile: WeaponProfile,
    attack_strength: int | None,
    target_toughness: int | None,
    source_phase: BattlePhase,
    allocated_model_instance_id: str | None,
) -> ModifierEvaluationResult[T]:
    return select_modifiers(
        state=state,
        decisions=decisions,
        ability_index=registry.modifier_permission_index(attacker_player_id),
        occurrence_id=f"{attack_context_id}:{stage}",
        subject=ModifierEvaluationSubject(
            attacking_unit_instance_id,
            kind,
            attacker_model_instance_id,
            weapon_profile.profile_id,
        ),
        modifiers=modifiers,
        attack_context=ModifierPermissionAttackContext(
            attacking_unit_instance_id=attacking_unit_instance_id,
            attacker_model_instance_id=attacker_model_instance_id,
            target_unit_instance_id=target_unit_instance_id,
            subject_role="attacker",
            source_phase=source_phase,
            weapon_profile=weapon_profile,
            attack_strength=attack_strength,
            target_toughness=target_toughness,
        ),
        source_context={
            "continuation": "attack",
            "evaluation_stage": stage,
            "attack_context_id": attack_context_id,
            "source_phase": source_phase.value,
            "target_unit_instance_id": target_unit_instance_id,
            "allocated_model_instance_id": allocated_model_instance_id,
        },
    )


def damage_value_from_operations(source: int, modifiers: tuple[Modifier, ...]) -> int:
    return CharacteristicModifierTrace(Characteristic.DAMAGE, source, modifiers).resolve().final


def generic_allocated_damage_characteristic_operations(
    context: AllocatedAttackDamageModifierContext,
    *,
    attack_strength: int | None,
    target_toughness: int | None,
) -> tuple[Modifier, ...]:
    """Resolve effects acquired after declaration with the current allocated attack."""
    if not any(
        isinstance(payload := effect.effect_payload, dict)
        and payload.get("effect_kind") == GENERIC_RULE_EFFECT_KIND
        and isinstance(spec := payload.get("effect"), dict)
        and spec.get("kind") == RuleEffectKind.MODIFY_CHARACTERISTIC.value
        and isinstance(parameters := spec.get("parameters"), list)
        and {"key": APPLY_ON_ATTACK_ALLOCATION_PARAMETER, "value": True} in parameters
        for effect in context.state.persisting_effects
    ):
        return ()

    from warhammer40k_core.engine.generic_rule_attack_gates import (
        generic_effect_attacker_model_keywords_apply,
    )
    from warhammer40k_core.engine.generic_rule_attack_hooks import (
        _matching_generic_attack_effects,
        generic_characteristic_operations_from_effects,
    )

    allocated_effects: list[GenericAttackEffect] = []
    for effect in _matching_generic_attack_effects(
        state=context.state,
        attacking_unit_instance_id=context.attacking_unit_instance_id,
        attacker_model_instance_id=context.attacker_model_instance_id,
        target_unit_instance_id=context.target_unit_instance_id,
        source_phase=context.source_phase,
        weapon_profile=context.weapon_profile,
        attack_strength=attack_strength,
        target_toughness=target_toughness,
        effect_kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
        legacy_attacker_role_allowed=lambda _candidate: True,
        legacy_target_role_allowed=lambda _candidate: False,
    ):
        if effect.parameters.get(APPLY_ON_ATTACK_ALLOCATION_PARAMETER) is not True:
            continue
        if (
            effect.role != "target"
            or effect.parameters.get("characteristic") != Characteristic.DAMAGE.value
        ):
            raise GameLifecycleError("Attack allocation requires a target-side Damage modifier.")
        if not generic_effect_attacker_model_keywords_apply(
            state=context.state,
            effect=effect,
            attacking_unit_instance_id=context.attacking_unit_instance_id,
            attacker_model_instance_id=context.attacker_model_instance_id,
        ):
            continue
        if rule_ir_weapon_selector_applies(
            parameters=effect.parameters, profile=context.weapon_profile
        ):
            allocated_effects.append(effect)
    return generic_characteristic_operations_from_effects(
        effects=tuple(allocated_effects),
        characteristic=Characteristic.DAMAGE,
        model_instance_id=context.allocated_model_instance_id,
    )


def allocated_damage_characteristic_operations(
    modifiers: tuple[RollModifier, ...],
) -> tuple[Modifier, ...]:
    operations: list[Modifier] = []
    for modifier in modifiers:
        if modifier.source_id is None:
            raise GameLifecycleError("Allocated Damage operation requires its source.")
        if modifier.operation not in (RollModifierOperation.ADD, RollModifierOperation.DIVIDE):
            raise GameLifecycleError("Unsupported allocated Damage operation.")
        operations.append(
            ModifierTerm(ModifierOperation(modifier.operation.value), modifier.operand).bind(
                modifier_id=modifier.modifier_id,
                source_id=modifier.source_id,
                characteristic=Characteristic.DAMAGE,
            )
        )
    return tuple(operations)


def retained_damage_allocation_model(
    *,
    decisions: DecisionController,
    attack_context_id: str,
    save_die: JsonValue,
) -> str | None:
    """Resume the accepted model selection when a later modifier choice paused it."""
    matches: list[str] = []
    for record in decisions.records:
        if record.request.decision_type != SELECT_DAMAGE_ALLOCATION_MODEL_DECISION_TYPE:
            continue
        row = record.request.payload
        if not isinstance(row, dict) or not isinstance(row.get("attack_context"), dict):
            raise GameLifecycleError("Recorded damage allocation context is malformed.")
        context = row["attack_context"]
        assert isinstance(context, dict)
        if context.get("attack_context_id") != attack_context_id:
            continue
        if canonical_json(row["save_die"]) != canonical_json(save_die):
            raise GameLifecycleError("Recorded damage allocation save die drifted.")
        matches.append(record.result.selected_option_id)
    if len(matches) > 1:
        raise GameLifecycleError("Damage allocation model was selected more than once.")
    return None if not matches else matches[0]
