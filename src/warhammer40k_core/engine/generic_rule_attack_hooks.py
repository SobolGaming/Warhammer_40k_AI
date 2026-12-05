from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.attributes import (
    Characteristic,
    characteristic_from_token,
)
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.modifiers import Modifier, ModifierOperation, ModifierTerm, RollModifier
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.core.weapon_profiles import (
    WeaponProfile,
)
from warhammer40k_core.engine.effects import GENERIC_RULE_EFFECT_KIND, PersistingEffect
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    generic_rule_conditions_from_payload,
    generic_rule_conditions_require_source_model_instance_id,
    generic_rule_parameters_from_effect_payload,
    generic_rule_source_model_applies,
    generic_rule_source_model_instance_id_from_payload,
    generic_rule_target_allegiance_applies,
    generic_rule_target_allegiance_values,
    generic_rule_target_constraint_values,
    generic_rule_target_constraints_apply,
    generic_rule_target_proximity_keyword_gate_applies,
    generic_rule_triggering_attacker_applies,
)
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_index_from_payload,
)
from warhammer40k_core.engine.generic_rule_effect_targets import (
    AttackRole,
    GenericAttackEffect,
    attack_role_parameter,
    generic_effect_role_applies,
    generic_unit_effect_applies,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import (
    rule_ir_modified_weapon_profile,
    rule_ir_weapon_ability_granted_profile,
    rule_ir_weapon_selector_applies,
)
from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords
from warhammer40k_core.engine.rules_unit_effects import (
    RulesUnitEffectApplication,
    rules_unit_effect_applications,
)
from warhammer40k_core.engine.runtime_modifiers import (
    AdvanceRollModifierContext,
    ChargeRollModifierContext,
    DamageRollModifierContext,
    HitRollMinimumUnmodifiedSuccessContext,
    HitRollModifierContext,
    MovementBudgetModifierContext,
    SaveOptionModifierContext,
    UnitCharacteristicModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.saves import SaveOption
from warhammer40k_core.rules.rule_ir import (
    APPLY_ON_ATTACK_ALLOCATION_PARAMETER,
    RuleEffectKind,
    RuleTargetKind,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.geometry.volume import Model as GeometryModel


@dataclass(frozen=True, slots=True)
class GenericRuleRerollPermissionContext:
    permission: RerollPermission
    source_payload: dict[str, JsonValue]

    def __post_init__(self) -> None:
        if type(self.permission) is not RerollPermission:
            raise GameLifecycleError("Generic RuleIR reroll context requires permission.")
        source_payload = validate_json_value(self.source_payload)
        if not isinstance(source_payload, dict):
            raise GameLifecycleError("Generic RuleIR reroll source payload must be an object.")
        object.__setattr__(self, "source_payload", source_payload)


def generic_rule_hit_roll_modifier(context: HitRollModifierContext) -> int:
    return sum(modifier.operand for modifier in generic_hit_roll_modifiers(context))


def generic_rule_wound_roll_modifier(context: WoundRollModifierContext) -> int:
    from warhammer40k_core.engine.generic_attack_roll_modifiers import generic_wound_roll_modifiers

    return sum(modifier.operand for modifier in generic_wound_roll_modifiers(context))


def generic_rule_damage_roll_modifier(context: DamageRollModifierContext) -> int:
    from warhammer40k_core.engine.generic_attack_roll_modifiers import generic_damage_roll_modifiers

    return sum(modifier.operand for modifier in generic_damage_roll_modifiers(context))


def generic_rule_minimum_unmodified_hit_success(
    context: HitRollMinimumUnmodifiedSuccessContext,
) -> int:
    from warhammer40k_core.engine.hit_thresholds import resolve_hit_thresholds

    return resolve_hit_thresholds(context).minimum_success


def generic_rule_modified_save_options(
    context: SaveOptionModifierContext,
) -> tuple[SaveOption, ...]:
    from warhammer40k_core.engine.generic_attack_save_modifiers import (
        generic_rule_modified_save_options as modify,
    )

    return modify(context)


def generic_rule_modified_weapon_profile(context: WeaponProfileModifierContext) -> WeaponProfile:
    if type(context) is not WeaponProfileModifierContext:
        raise GameLifecycleError("Generic weapon hooks require WeaponProfileModifierContext.")
    profile = context.weapon_profile
    for effect in _matching_generic_attack_effects(
        state=context.state,
        attacking_unit_instance_id=context.attacking_unit_instance_id,
        attacker_model_instance_id=context.attacker_model_instance_id,
        target_unit_instance_id=context.target_unit_instance_id,
        source_phase=context.source_phase,
        weapon_profile=profile,
        effect_kind=RuleEffectKind.GRANT_WEAPON_ABILITY,
        legacy_attacker_role_allowed=lambda _candidate: True,
        legacy_target_role_allowed=lambda _candidate: False,
    ):
        if not _weapon_scope_matches_profile(effect.parameters, profile):
            continue
        profile = _profile_with_weapon_ability_grant(profile=profile, effect=effect)
    for effect in _matching_generic_attack_effects(
        state=context.state,
        attacking_unit_instance_id=context.attacking_unit_instance_id,
        attacker_model_instance_id=context.attacker_model_instance_id,
        target_unit_instance_id=context.target_unit_instance_id,
        source_phase=context.source_phase,
        weapon_profile=profile,
        effect_kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
        legacy_attacker_role_allowed=lambda _candidate: True,
        legacy_target_role_allowed=lambda _candidate: False,
    ):
        if effect.parameters.get(APPLY_ON_ATTACK_ALLOCATION_PARAMETER) is True:
            continue
        if _characteristic_parameter(effect.parameters) not in {
            Characteristic.WEAPON_SKILL,
            Characteristic.BALLISTIC_SKILL,
            Characteristic.STRENGTH,
            Characteristic.ATTACKS,
            Characteristic.ARMOR_PENETRATION,
            Characteristic.DAMAGE,
            Characteristic.RANGE,
        }:
            continue
        profile = _profile_with_characteristic_modifier(profile=profile, effect=effect)
    return profile


def generic_rule_reroll_permission_context_for_unit(
    *,
    state: object,
    player_id: str,
    unit_instance_id: str,
    model_instance_id: str | None = None,
    roll_type: str,
    timing_window: str,
    target_unit_instance_id: str | None,
) -> GenericRuleRerollPermissionContext | None:
    contexts = generic_rule_reroll_permission_contexts_for_unit(
        state=state,
        player_id=player_id,
        unit_instance_id=unit_instance_id,
        model_instance_id=model_instance_id,
        roll_type=roll_type,
        timing_window=timing_window,
        target_unit_instance_id=target_unit_instance_id,
    )
    if not contexts:
        return None
    from warhammer40k_core.engine.source_backed_rerolls import (
        SourceBackedRerollPermissionContext,
        select_source_backed_reroll_permission_context,
    )

    selected = select_source_backed_reroll_permission_context(
        tuple(
            SourceBackedRerollPermissionContext(
                permission=context.permission,
                source_payload=context.source_payload,
            )
            for context in contexts
        )
    )
    if selected is None:
        return None
    return GenericRuleRerollPermissionContext(
        permission=selected.permission,
        source_payload=selected.source_payload,
    )


def generic_rule_reroll_permission_contexts_for_unit(
    *,
    state: object,
    player_id: str,
    unit_instance_id: str,
    model_instance_id: str | None = None,
    roll_type: str,
    timing_window: str,
    target_unit_instance_id: str | None,
) -> tuple[GenericRuleRerollPermissionContext, ...]:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR reroll lookup requires GameState.")
    requested_player_id = _validate_identifier("player_id", player_id)
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    requested_model_id = (
        None
        if model_instance_id is None
        else _validate_identifier("model_instance_id", model_instance_id)
    )
    requested_roll_type = _validate_identifier("roll_type", roll_type)
    requested_timing_window = _validate_identifier("timing_window", timing_window)
    requested_target_id = (
        None
        if target_unit_instance_id is None
        else _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    )
    candidates: list[GenericRuleRerollPermissionContext] = []
    target_ids = (requested_target_id,) if requested_target_id is not None else ()
    for effect in _matching_generic_attack_effects(
        state=state,
        attacking_unit_instance_id=requested_unit_id,
        attacker_model_instance_id=requested_model_id,
        target_unit_instance_id=requested_target_id,
        source_phase=None,
        effect_kind=RuleEffectKind.REROLL_PERMISSION,
        legacy_attacker_role_allowed=lambda _candidate: True,
        legacy_target_role_allowed=lambda _candidate: False,
        target_unit_lookup_ids=target_ids,
    ):
        if (
            effect.persisting_effect.owner_player_id != requested_player_id
            or "aura_distance_inches" in effect.parameters
        ):
            continue
        if not _roll_type_matches(effect.parameters, expected=requested_roll_type):
            continue
        expected_window = _timing_window_for_roll_type(effect.parameters, requested_roll_type)
        if expected_window != requested_timing_window:
            continue
        permission = RerollPermission(
            source_id=generic_rule_modifier_source_id(effect),
            timing_window=requested_timing_window,
            owning_player_id=requested_player_id,
            eligible_roll_type=requested_roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        )
        candidates.append(
            GenericRuleRerollPermissionContext(
                permission=permission,
                source_payload=_generic_source_payload(effect, requested_target_id),
            )
        )
    if requested_roll_type == "charge_roll" and requested_timing_window == "after_charge_roll":
        candidates.extend(
            _generic_charge_reroll_aura_contexts(
                state=state, player_id=requested_player_id, unit_id=requested_unit_id
            )
        )
    return tuple(candidates)


def _generic_charge_reroll_aura_contexts(
    *, state: GameState, player_id: str, unit_id: str
) -> tuple[GenericRuleRerollPermissionContext, ...]:
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.physical_engagement import physical_geometry_models_for_rules_unit
    from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id

    if (
        state.current_battle_phase is not BattlePhase.CHARGE
        or state.effective_active_player_id() != player_id
    ):
        return ()
    auras = tuple(
        effect
        for persisted in state.persisting_effects
        if persisted.owner_player_id == player_id
        and persisted.started_battle_round == state.battle_round
        and persisted.started_phase is BattlePhase.CHARGE
        and (
            effect := _generic_attack_effect_or_none(
                persisting_effect=persisted,
                role="attacker",
                expected_effect_kind=RuleEffectKind.REROLL_PERMISSION,
            )
        )
        is not None
        and "aura_distance_inches" in effect.parameters
        and _roll_type_matches(effect.parameters, expected="charge_roll")
        and _timing_window_for_roll_type(effect.parameters, "charge_roll") == "after_charge_roll"
    )
    if not auras:
        return ()
    target = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if target.owner_player_id != player_id:
        return ()
    scenario = battlefield_scenario_for_state(state=state)

    def live_geometry(view: RulesUnitView) -> tuple[GeometryModel, ...]:
        living = {model.model_instance_id for model in view.alive_models()}
        return tuple(
            model
            for model in physical_geometry_models_for_rules_unit(
                scenario=scenario, unit_instance_id=view.unit_instance_id
            )
            if model.model_id in living
        )

    target_geometry = live_geometry(target)
    candidates: list[GenericRuleRerollPermissionContext] = []
    for effect in auras:
        distance = effect.parameters["aura_distance_inches"]
        faction = _required_string_parameter(effect.parameters, key="required_faction_keyword")
        if not isinstance(distance, (int, float)) or isinstance(distance, bool) or distance <= 0:
            raise GameLifecycleError("Charge re-roll aura requires a positive distance.")
        if faction not in target.faction_keywords:
            continue
        if len(effect.persisting_effect.target_unit_instance_ids) != 1:
            raise GameLifecycleError("Charge re-roll aura requires one source rules unit.")
        (source_id,) = effect.persisting_effect.target_unit_instance_ids
        source = rules_unit_view_by_id(state=state, unit_instance_id=source_id)
        if source.owner_player_id != player_id:
            raise GameLifecycleError("Charge re-roll aura source owner drift.")
        if not any(
            origin.is_within_range(model, distance)
            for origin in live_geometry(source)
            for model in target_geometry
        ):
            continue
        candidates.append(
            GenericRuleRerollPermissionContext(
                permission=RerollPermission(
                    source_id=generic_rule_modifier_source_id(effect),
                    timing_window="after_charge_roll",
                    owning_player_id=player_id,
                    eligible_roll_type="charge_roll",
                    component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                ),
                source_payload=_generic_source_payload(effect, None),
            )
        )
    return tuple(candidates)


def generic_rule_modified_unit_characteristic(
    context: UnitCharacteristicModifierContext,
) -> int:
    from warhammer40k_core.engine.runtime_characteristic_modifiers import (
        resolve_runtime_characteristic,
    )

    return resolve_runtime_characteristic(context=context).final


def generic_rule_characteristic_operations(
    *,
    state: object,
    unit_instance_id: str,
    characteristic: Characteristic,
    model_instance_id: str | None = None,
) -> tuple[Modifier, ...]:
    if type(characteristic) is not Characteristic:
        raise GameLifecycleError("Generic characteristic operations require Characteristic.")
    return generic_characteristic_operations_from_effects(
        effects=generic_rule_matching_unit_effects(
            state=state,
            unit_instance_id=unit_instance_id,
            effect_kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
        ),
        characteristic=characteristic,
        model_instance_id=model_instance_id,
    )


def generic_characteristic_operations_from_effects(
    *,
    effects: tuple[GenericAttackEffect, ...],
    characteristic: Characteristic,
    model_instance_id: str | None = None,
) -> tuple[Modifier, ...]:
    return tuple(
        ModifierTerm(
            ModifierOperation.ADD, _required_int_parameter(effect.parameters, key="delta")
        ).bind(
            modifier_id=effect.persisting_effect.effect_id,
            source_id=generic_rule_modifier_source_id(effect),
            characteristic=characteristic,
        )
        for effect in effects
        if _characteristic_parameter(effect.parameters) is characteristic
        and _characteristic_effect_model_applies(effect, model_instance_id)
    )


def _characteristic_effect_model_applies(
    effect: GenericAttackEffect, model_instance_id: str | None
) -> bool:
    if effect.target_kind is not RuleTargetKind.THIS_MODEL:
        return True
    if effect.source_model_instance_id is None:
        raise GameLifecycleError("This-model characteristic modifier requires its source model.")
    return effect.source_model_instance_id == model_instance_id


def generic_rule_unit_characteristic_modifiers(
    *,
    state: object,
    unit_instance_id: str,
    characteristic: Characteristic,
) -> tuple[tuple[str, int], ...]:
    if type(characteristic) is not Characteristic:
        raise GameLifecycleError(
            "Generic unit characteristic modifier queries require Characteristic."
        )
    modifiers: list[tuple[str, int]] = []
    for effect in generic_rule_matching_unit_effects(
        state=state,
        unit_instance_id=unit_instance_id,
        effect_kind=RuleEffectKind.MODIFY_CHARACTERISTIC,
    ):
        if _characteristic_parameter(effect.parameters) is not characteristic:
            continue
        modifiers.append(
            (
                effect.persisting_effect.effect_id,
                _required_int_parameter(effect.parameters, key="delta"),
            )
        )
    return tuple(modifiers)


def generic_rule_modified_movement_inches(
    context: MovementBudgetModifierContext,
) -> float:
    from warhammer40k_core.engine.movement_budget_modifiers import (
        generic_rule_movement_modifier_trace,
    )

    current, _applications = generic_rule_movement_modifier_trace(context)
    return current


def generic_rule_movement_roll_modifiers(
    context: AdvanceRollModifierContext | ChargeRollModifierContext,
) -> tuple[RollModifier, ...]:
    if type(context) not in {AdvanceRollModifierContext, ChargeRollModifierContext}:
        raise GameLifecycleError("Generic movement roll hooks require a typed context.")
    roll_type = "advance" if isinstance(context, AdvanceRollModifierContext) else "charge"
    from warhammer40k_core.engine.stratagems_generic_rule_ir_runtime import (
        charge_roll_modifiers_from_generic_rule_ir,
    )

    current = list(context.current_roll_modifiers)
    for effect in generic_rule_matching_unit_effects(
        state=context.state,
        unit_instance_id=context.unit_instance_id,
        effect_kind=RuleEffectKind.MODIFY_DICE_ROLL,
    ):
        if not _roll_type_matches(effect.parameters, expected=roll_type):
            continue
        current.append(
            RollModifier(
                modifier_id=effect.persisting_effect.effect_id,
                source_id=generic_rule_modifier_source_id(effect),
                operand=_required_int_parameter(effect.parameters, key="delta"),
            )
        )
    if isinstance(context, AdvanceRollModifierContext):
        return tuple(sorted(current, key=lambda modifier: modifier.modifier_id))
    return charge_roll_modifiers_from_generic_rule_ir(
        state=context.state,
        unit_instance_id=context.unit_instance_id,
        current_roll_modifiers=tuple(sorted(current, key=lambda modifier: modifier.modifier_id)),
    )


def generic_rule_matching_unit_effects(
    *,
    state: object,
    unit_instance_id: str,
    effect_kind: RuleEffectKind,
) -> tuple[GenericAttackEffect, ...]:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR unit hooks require GameState.")
    return generic_matching_unit_effect_applications(
        applications=rules_unit_effect_applications(
            state, _validate_identifier("unit_instance_id", unit_instance_id)
        ),
        effect_kind=effect_kind,
    )


def generic_matching_unit_effect_applications(
    *,
    applications: tuple[RulesUnitEffectApplication, ...],
    effect_kind: RuleEffectKind,
    role: AttackRole = "attacker",
    application_filter: Callable[[GenericAttackEffect, str], bool] | None = None,
) -> tuple[GenericAttackEffect, ...]:
    """Share applicability, source-slot conflict checks and deduplication across time."""
    matches_by_effect_slot: dict[tuple[str, str], GenericAttackEffect] = {}
    for application in applications:
        generic_effect = _generic_attack_effect_or_none(
            persisting_effect=application.effect,
            effective_target_unit_instance_ids=(application.unit_instance_id,),
            role=role,
            expected_effect_kind=effect_kind,
        )
        if generic_effect is None:
            continue
        applies = (
            generic_unit_effect_applies(
                effect=generic_effect, unit_instance_id=application.unit_instance_id
            )
            if application_filter is None
            else application_filter(generic_effect, application.unit_instance_id)
        )
        if not applies:
            continue
        # Distinct models can activate the same source clause. Deduplicating
        # before retaining that identity would discard another model's own
        # operation before the characteristic owner filters its inventory.
        source_model_id = ""
        if generic_effect.target_kind is RuleTargetKind.THIS_MODEL:
            if generic_effect.source_model_instance_id is None:
                raise GameLifecycleError("This-model unit modifier requires its source model.")
            source_model_id = generic_effect.source_model_instance_id
        effect_slot = (
            f"{generic_rule_modifier_source_id(generic_effect)}:{generic_effect.effect_index}",
            source_model_id,
        )
        existing = matches_by_effect_slot.get(effect_slot)
        if existing is not None and (
            existing.rule_id,
            existing.rule_ir_hash,
            existing.target_kind,
            existing.parameters,
            existing.conditions,
        ) != (
            generic_effect.rule_id,
            generic_effect.rule_ir_hash,
            generic_effect.target_kind,
            generic_effect.parameters,
            generic_effect.conditions,
        ):
            raise GameLifecycleError("Generic unit modifier source has conflicting semantics.")
        candidate_precedence = (
            generic_effect.persisting_effect.started_battle_round,
            generic_effect.persisting_effect.effect_id,
        )
        existing_precedence = (
            (-1, "")
            if existing is None
            else (
                existing.persisting_effect.started_battle_round,
                existing.persisting_effect.effect_id,
            )
        )
        if candidate_precedence > existing_precedence:
            matches_by_effect_slot[effect_slot] = generic_effect
    return tuple(matches_by_effect_slot[key] for key in sorted(matches_by_effect_slot))


def _matching_generic_attack_effects(
    *,
    state: object,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None = None,
    target_unit_instance_id: str | None,
    source_phase: object,
    effect_kind: RuleEffectKind,
    legacy_attacker_role_allowed: Callable[[GenericAttackEffect], bool],
    legacy_target_role_allowed: Callable[[GenericAttackEffect], bool],
    target_unit_lookup_ids: tuple[str | None, ...] | None = None,
    weapon_profile: WeaponProfile | None = None,
    attack_strength: int | None = None,
    target_toughness: int | None = None,
    gathering_templates: bool = False,
) -> tuple[GenericAttackEffect, ...]:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR attack hooks require GameState.")
    physical_attacker_id = _validate_identifier(
        "attacking_unit_instance_id",
        attacking_unit_instance_id,
    )
    attacker_model_id = (
        None
        if attacker_model_instance_id is None
        else _validate_identifier("attacker_model_instance_id", attacker_model_instance_id)
    )
    physical_target_id = (
        None
        if target_unit_instance_id is None
        else _validate_identifier("target_unit_instance_id", target_unit_instance_id)
    )
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    attacker_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=physical_attacker_id,
    )
    attacker_id = attacker_rules_unit.unit_instance_id
    if attacker_model_id is not None:
        owning_component_id = attacker_rules_unit.component_unit_id_for_model(attacker_model_id)
        if physical_attacker_id not in {attacker_id, owning_component_id}:
            raise GameLifecycleError(
                "Generic RuleIR attacker model does not belong to the supplied component unit."
            )
    target_rules_unit = (
        None
        if physical_target_id is None
        else rules_unit_view_by_id(
            state=state,
            unit_instance_id=physical_target_id,
        )
    )
    target_id = None if target_rules_unit is None else target_rules_unit.unit_instance_id
    target_lookup_ids = (
        (physical_target_id,) if target_unit_lookup_ids is None else target_unit_lookup_ids
    )
    # These immutable views were authenticated above. Reuse them within this query
    # rather than resolving the same identities for each role and effect inventory.
    views_by_id = {physical_attacker_id: attacker_rules_unit, attacker_id: attacker_rules_unit}
    if target_rules_unit is not None and physical_target_id is not None:
        views_by_id[physical_target_id] = target_rules_unit
        views_by_id[target_rules_unit.unit_instance_id] = target_rules_unit
    role_units = [("attacker", attacker_rules_unit)]
    for raw_target_id in target_lookup_ids:
        if raw_target_id is None:
            continue
        lookup_id = _validate_identifier("target_unit_instance_id", raw_target_id)
        if lookup_id not in views_by_id:
            views_by_id[lookup_id] = rules_unit_view_by_id(state=state, unit_instance_id=lookup_id)
        role_units.append(("target", views_by_id[lookup_id]))
    from warhammer40k_core.engine.rules_unit_effects import (
        rules_unit_effect_applications_from_inventory,
    )

    matches: list[GenericAttackEffect] = []
    seen: set[tuple[str, AttackRole]] = set()
    for role_token, rules_unit in role_units:
        role = cast(AttackRole, role_token)
        for application in rules_unit_effect_applications_from_inventory(
            armies=tuple(state.army_definitions),
            effects=tuple(state.persisting_effects),
            rules_unit=rules_unit,
        ):
            generic_effect = _generic_attack_effect_or_none(
                persisting_effect=application.effect,
                effective_target_unit_instance_ids=(application.unit_instance_id,),
                role=role,
                expected_effect_kind=effect_kind,
            )
            if generic_effect is None:
                continue
            from warhammer40k_core.engine.catalog_model_scope import (
                scoped_roll_model_ids_for_effect,
            )

            model_keyword = generic_effect.parameters.get("required_model_keyword")
            if model_keyword is not None and type(model_keyword) is not str:
                raise GameLifecycleError("Generic attack physical-model keyword must be a string.")
            if model_keyword is not None and (
                attacker_model_id is None
                or attacker_model_id
                not in scoped_roll_model_ids_for_effect(
                    source_rules_unit=attacker_rules_unit,
                    current_roll_model_instance_ids=(attacker_model_id,),
                    effect_parameters={"required_model_keyword": model_keyword},
                )
            ):
                continue
            if not generic_effect_role_applies(
                effect=generic_effect,
                role=role,
                attacking_unit_instance_id=(
                    application.unit_instance_id if role == "attacker" else attacker_id
                ),
                target_unit_instance_id=(
                    application.unit_instance_id if role == "target" else target_id
                ),
                legacy_attacker_role_allowed=legacy_attacker_role_allowed,
                legacy_target_role_allowed=legacy_target_role_allowed,
            ):
                continue
            context_query = (
                generic_effect_gathering_context_applies
                if gathering_templates
                else generic_effect_context_applies
            )
            if not context_query(
                state=state,
                effect=generic_effect,
                attacking_unit_instance_id=attacker_id,
                attacker_model_instance_id=attacker_model_id,
                target_unit_instance_id=target_id,
                source_phase=source_phase,
                weapon_profile=weapon_profile,
                attack_strength=attack_strength,
                target_toughness=target_toughness,
            ):
                continue
            key = (generic_effect.persisting_effect.effect_id, role)
            if key in seen:
                continue
            seen.add(key)
            matches.append(generic_effect)
    return tuple(sorted(matches, key=lambda effect: generic_rule_modifier_source_id(effect)))


def _generic_attack_effect_or_none(
    *,
    persisting_effect: PersistingEffect,
    role: AttackRole,
    expected_effect_kind: RuleEffectKind,
    effective_target_unit_instance_ids: tuple[str, ...] | None = None,
) -> GenericAttackEffect | None:
    payload = persisting_effect.effect_payload
    if not isinstance(payload, dict):
        return None
    if payload.get("effect_kind") != GENERIC_RULE_EFFECT_KIND:
        return None
    effect_payload = payload.get("effect")
    if not isinstance(effect_payload, dict):
        raise GameLifecycleError("Generic RuleIR effect payload must include effect object.")
    effect_kind = _effect_kind_from_payload(effect_payload)
    if effect_kind is not expected_effect_kind:
        return None
    return GenericAttackEffect(
        persisting_effect=persisting_effect,
        effective_target_unit_instance_ids=(
            persisting_effect.target_unit_instance_ids
            if effective_target_unit_instance_ids is None
            else effective_target_unit_instance_ids
        ),
        role=role,
        source_id=_required_identifier_payload(payload, "source_id"),
        rule_id=_required_identifier_payload(payload, "rule_id"),
        rule_ir_hash=_required_identifier_payload(payload, "rule_ir_hash"),
        clause_id=_required_identifier_payload(payload, "clause_id"),
        effect_index=generic_rule_effect_index_from_payload(payload),
        target_kind=_target_kind_from_payload(payload),
        effect_kind=effect_kind,
        parameters=generic_rule_parameters_from_effect_payload(effect_payload),
        conditions=generic_rule_conditions_from_payload(payload),
        source_model_instance_id=generic_rule_source_model_instance_id_from_payload(payload),
    )


def generic_effect_context_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None,
    target_unit_instance_id: str | None,
    source_phase: object,
    weapon_profile: WeaponProfile | None,
    attack_strength: int | None,
    target_toughness: int | None,
    subject_model_instance_id: str | None = None,
) -> bool:
    return _generic_effect_context_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
        source_phase=source_phase,
        weapon_profile=weapon_profile,
        attack_strength=attack_strength,
        target_toughness=target_toughness,
        subject_model_instance_id=subject_model_instance_id,
        defer_numeric_constraints=False,
    )


def generic_effect_gathering_context_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None,
    target_unit_instance_id: str | None,
    source_phase: object,
    weapon_profile: WeaponProfile | None,
    attack_strength: int | None,
    target_toughness: int | None,
    subject_model_instance_id: str | None = None,
) -> bool:
    """Match nonnumeric gates; the original effect retains its residual predicate."""
    return _generic_effect_context_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
        source_phase=source_phase,
        weapon_profile=weapon_profile,
        attack_strength=attack_strength,
        target_toughness=target_toughness,
        subject_model_instance_id=subject_model_instance_id,
        defer_numeric_constraints=True,
    )


def _generic_effect_context_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None,
    target_unit_instance_id: str | None,
    source_phase: object,
    weapon_profile: WeaponProfile | None,
    attack_strength: int | None,
    target_toughness: int | None,
    subject_model_instance_id: str | None,
    defer_numeric_constraints: bool,
) -> bool:
    if not generic_rule_triggering_attacker_applies(
        parameters=effect.parameters,
        effect_payload=effect.persisting_effect.effect_payload,
        attacking_unit_instance_id=attacking_unit_instance_id,
    ):
        return False
    if not generic_rule_source_model_applies(
        target_kind=effect.target_kind,
        source_model_instance_id=effect.source_model_instance_id,
        attacker_model_instance_id=(
            attacker_model_instance_id
            if subject_model_instance_id is None
            else subject_model_instance_id
        ),
        requires_source_model_instance_id=generic_rule_conditions_require_source_model_instance_id(
            effect.conditions
        ),
    ):
        return False
    # THIS_MODEL identifies the effect's beneficiary. An explicit attack
    # relationship separately identifies who makes the attack; a defensive
    # beneficiary must not be silently substituted for that attacker.
    if (
        subject_model_instance_id is not None
        and generic_rule_conditions_require_source_model_instance_id(effect.conditions)
        and effect.source_model_instance_id != attacker_model_instance_id
    ):
        return False
    if not _generic_effect_living_source_model_applies(
        state=state, effect=effect, unit_id=attacking_unit_instance_id
    ):
        return False
    if not _generic_effect_fight_activation_applies(state=state, effect=effect):
        return False
    if not _generic_effect_source_phase_applies(effect=effect, source_phase=source_phase):
        return False
    if not _generic_effect_required_ability_gate_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
    ):
        return False
    if not _generic_effect_charge_move_gate_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
    ):
        return False
    if not _generic_effect_target_keyword_gate_applies(
        state=state,
        effect=effect,
        target_unit_instance_id=target_unit_instance_id,
    ):
        return False
    if not _generic_effect_selected_target_gate_applies(
        state=state,
        effect=effect,
        target_unit_instance_id=target_unit_instance_id,
    ):
        return False
    if not _generic_effect_required_keyword_sequence_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
        target_unit_instance_id=target_unit_instance_id,
    ):
        return False
    if not generic_rule_target_proximity_keyword_gate_applies(
        state=state,
        parameters=effect.parameters,
        attacking_unit_instance_id=attacking_unit_instance_id,
        target_unit_instance_id=target_unit_instance_id,
    ):
        return False
    if not generic_rule_target_allegiance_applies(
        state=state,
        allegiances=generic_rule_target_allegiance_values(
            parameters=effect.parameters,
            conditions=effect.conditions,
        ),
        attacking_unit_instance_id=attacking_unit_instance_id,
        target_unit_instance_id=target_unit_instance_id,
    ):
        return False
    if not _generic_effect_weapon_scope_applies(effect=effect, weapon_profile=weapon_profile):
        return False
    if not _generic_effect_waaagh_gate_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
    ):
        return False
    return _generic_effect_target_constraint_applies(
        state=state,
        effect=effect,
        attacking_unit_instance_id=attacking_unit_instance_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
        attack_strength=attack_strength,
        target_toughness=target_toughness,
        defer_numeric_constraints=defer_numeric_constraints,
    )


def _generic_effect_fight_activation_applies(*, state: object, effect: GenericAttackEffect) -> bool:
    payload = effect.persisting_effect.effect_payload
    if not isinstance(payload, dict) or "fight_activation" not in payload:
        return True
    from warhammer40k_core.engine.game_state import GameState

    selection = payload["fight_activation"]
    if (
        not isinstance(selection, dict)
        or set(selection) != {"request_id", "result_id"}
        or any(type(value) is not str or not value for value in selection.values())
        or type(state) is not GameState
    ):
        raise GameLifecycleError("Attack effect requires a valid Fight activation identity.")
    fight = state.fight_phase_state
    activation = None if fight is None else fight.active_activation
    return (
        activation is not None
        and activation.request_id == selection["request_id"]
        and activation.result_id == selection["result_id"]
    )


def _generic_effect_source_phase_applies(
    *,
    effect: GenericAttackEffect,
    source_phase: object,
) -> bool:
    required_phase = effect.parameters.get("source_phase")
    if required_phase is None:
        return True
    if type(required_phase) is not str:
        raise GameLifecycleError("Generic RuleIR source_phase must be a string.")
    phase_value = _source_phase_value_or_none(source_phase)
    if phase_value is None:
        return False
    return phase_value == required_phase


def _generic_effect_selected_target_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    target_unit_instance_id: str | None,
) -> bool:
    selected_target_id = effect.parameters.get("selected_target_unit_instance_id")
    if selected_target_id is None:
        return True
    if type(selected_target_id) is not str:
        raise GameLifecycleError(
            "Generic RuleIR selected_target_unit_instance_id must be a string."
        )
    if (
        effect.target_kind is RuleTargetKind.SELECTED_UNIT
        and attack_role_parameter(effect.parameters) == "attacker"
    ):
        return True
    if target_unit_instance_id is None:
        return False
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR selected-target gate requires GameState.")
    selected_rules_unit_id = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier(
            "selected_target_unit_instance_id",
            selected_target_id,
        ),
    ).unit_instance_id
    current_target_rules_unit_id = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier(
            "target_unit_instance_id",
            target_unit_instance_id,
        ),
    ).unit_instance_id
    return current_target_rules_unit_id == selected_rules_unit_id


def _generic_effect_waaagh_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
) -> bool:
    required = effect.parameters.get("requires_waaagh_active_for_unit")
    if required is None or required is False:
        return True
    if required is not True:
        raise GameLifecycleError("Generic RuleIR requires_waaagh_active_for_unit must be boolean.")
    from warhammer40k_core.engine.faction_content.warhammer_40000_11th.orks.army_rule import (
        waaagh_is_active_for_unit,
    )
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR Waaagh gate requires GameState.")
    return waaagh_is_active_for_unit(state, unit_instance_id=attacking_unit_instance_id)


def _generic_effect_required_ability_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
) -> bool:
    required_ability = effect.parameters.get("ability_required")
    if required_ability is None:
        return True
    if type(required_ability) is not str:
        raise GameLifecycleError("Generic RuleIR ability_required must be a string.")
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR ability_required gate requires GameState.")
    from warhammer40k_core.engine.fight_activation_abilities import (
        FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND,
    )

    applications = rules_unit_effect_applications(state, attacking_unit_instance_id)
    for application in applications:
        generic_effect = _generic_attack_effect_or_none(
            persisting_effect=application.effect,
            effective_target_unit_instance_ids=(application.unit_instance_id,),
            role="attacker",
            expected_effect_kind=RuleEffectKind.GRANT_ABILITY,
        )
        if generic_effect is None:
            continue
        if _required_string_parameter(generic_effect.parameters, key="ability") != required_ability:
            continue
        if generic_effect.parameters.get("activation_timing") != "unit_selected_to_fight":
            return True
        if state.current_battle_phase is BattlePhase.FIGHT and any(
            entry.effect.source_rule_id == generic_effect.source_id
            and isinstance(payload := entry.effect.effect_payload, dict)
            and payload.get("effect_kind") == FIGHT_ACTIVATION_MELEE_RESTRICTIONS_EFFECT_KIND
            and payload.get("ability_id") == required_ability
            for entry in applications
        ):
            return True
    return False


def _generic_effect_charge_move_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
) -> bool:
    required = effect.parameters.get("requires_charge_move_this_turn")
    if required is None or required is False:
        return True
    if required is not True:
        raise GameLifecycleError("Generic RuleIR requires_charge_move_this_turn must be boolean.")
    from warhammer40k_core.engine.fight_order import CHARGE_FIGHTS_FIRST_EFFECT_KIND
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR charge-move gate requires GameState.")
    for persisting_effect in state.persisting_effects_for_unit(attacking_unit_instance_id):
        payload = persisting_effect.effect_payload
        if not isinstance(payload, dict):
            continue
        if payload.get("effect_kind") == CHARGE_FIGHTS_FIRST_EFFECT_KIND:
            return True
    return False


def _generic_effect_target_keyword_gate_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    target_unit_instance_id: str | None,
) -> bool:
    required_keyword = effect.parameters.get("target_required_keyword")
    if required_keyword is None:
        return True
    if type(required_keyword) is not str:
        raise GameLifecycleError("Generic RuleIR target_required_keyword must be a string.")
    if target_unit_instance_id is None:
        return False
    return _unit_has_keyword(
        state=state,
        unit_instance_id=target_unit_instance_id,
        keyword=required_keyword,
    )


def _generic_effect_required_keyword_sequence_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    target_unit_instance_id: str | None,
) -> bool:
    required_keywords = _keyword_sequence_parameter(
        effect.parameters.get("required_keyword_sequence")
    )
    required_keyword = effect.parameters.get("required_keyword")
    if required_keyword is not None:
        if type(required_keyword) is not str:
            raise GameLifecycleError("Generic RuleIR required_keyword must be a string.")
        required_keywords = (*required_keywords, required_keyword)
    if not required_keywords:
        return True
    if effect.role == "attacker":
        unit_id = attacking_unit_instance_id
    else:
        if target_unit_instance_id is None:
            return False
        unit_id = target_unit_instance_id
    return all(
        _unit_has_keyword(state=state, unit_instance_id=unit_id, keyword=keyword)
        for keyword in required_keywords
    )


def _generic_effect_living_source_model_applies(
    *, state: object, effect: GenericAttackEffect, unit_id: str
) -> bool:
    required = effect.parameters.get("requires_living_source_model")
    if required is None:
        return True
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if required is not True or effect.source_model_instance_id is None:
        raise GameLifecycleError("Generic RuleIR living source model identity is required.")
    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR living source model requires GameState.")
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    return any(
        model.model_instance_id == effect.source_model_instance_id
        for model in rules_unit.alive_models()
    )


def _generic_effect_weapon_scope_applies(
    *,
    effect: GenericAttackEffect,
    weapon_profile: WeaponProfile | None,
) -> bool:
    if not any(key in effect.parameters for key in ("weapon_scope", "weapon_name", "weapon_names")):
        return True
    if weapon_profile is None:
        return False
    return rule_ir_weapon_selector_applies(
        parameters=effect.parameters,
        profile=weapon_profile,
    )


def _generic_effect_target_constraint_applies(
    *,
    state: object,
    effect: GenericAttackEffect,
    attacking_unit_instance_id: str,
    attacker_model_instance_id: str | None,
    target_unit_instance_id: str | None,
    attack_strength: int | None,
    target_toughness: int | None,
    defer_numeric_constraints: bool = False,
) -> bool:
    return generic_rule_target_constraints_apply(
        state=state,
        constraints=tuple(
            constraint
            for constraint in generic_rule_target_constraint_values(
                parameters=effect.parameters,
                conditions=effect.conditions,
            )
            if not (
                defer_numeric_constraints
                and constraint == "attack_strength_greater_than_target_toughness"
            )
        ),
        attacking_unit_instance_id=attacking_unit_instance_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=target_unit_instance_id,
        attack_strength=attack_strength,
        target_toughness=target_toughness,
    )


def _source_phase_value_or_none(source_phase: object) -> str | None:
    if source_phase is None:
        return None
    if type(source_phase) is BattlePhase:
        value = source_phase.value
    elif type(source_phase) is str:
        value = source_phase
    else:
        raise GameLifecycleError("Generic RuleIR source phase must be a phase token.")
    return _validate_identifier("source_phase", value)


def _roll_type_matches(parameters: dict[str, JsonValue], *, expected: str) -> bool:
    roll_type = _required_string_parameter(parameters, key="roll_type")
    requested = _roll_type_suffix(expected)
    return _roll_type_suffix(roll_type) == requested


def _roll_type_suffix(roll_type: str) -> str:
    token = _validate_identifier("roll_type", roll_type)
    return token.rsplit(".", maxsplit=1)[-1]


def _timing_window_for_roll_type(
    parameters: dict[str, JsonValue],
    requested_roll_type: str,
) -> str:
    timing_window = parameters.get("timing_window")
    if timing_window is not None:
        if type(timing_window) is not str:
            raise GameLifecycleError("Generic RuleIR timing_window must be a string.")
        return _validate_identifier("timing_window", timing_window)
    roll_suffix = _roll_type_suffix(_required_string_parameter(parameters, key="roll_type"))
    requested_suffix = _roll_type_suffix(requested_roll_type)
    if roll_suffix != requested_suffix:
        raise GameLifecycleError("Generic RuleIR reroll roll_type drift.")
    return requested_roll_type


def _profile_with_weapon_ability_grant(
    *,
    profile: WeaponProfile,
    effect: GenericAttackEffect,
) -> WeaponProfile:
    return rule_ir_weapon_ability_granted_profile(
        parameters=effect.parameters,
        profile=profile,
        source_instance_id=f"{effect.persisting_effect.effect_id}:{effect.effect_index}",
        source_id=generic_rule_modifier_source_id(effect),
    )


def _profile_with_characteristic_modifier(
    *,
    profile: WeaponProfile,
    effect: GenericAttackEffect,
) -> WeaponProfile:
    return rule_ir_modified_weapon_profile(
        parameters=effect.parameters,
        profile=profile,
        source_id=generic_rule_modifier_source_id(effect),
        modifier_id=f"{effect.persisting_effect.effect_id}:skill:{effect.effect_index}",
    )


def _weapon_scope_matches_profile(
    parameters: dict[str, JsonValue],
    profile: WeaponProfile,
) -> bool:
    return rule_ir_weapon_selector_applies(parameters=parameters, profile=profile)


def _characteristic_parameter(parameters: dict[str, JsonValue]) -> Characteristic:
    value = _required_string_parameter(parameters, key="characteristic")
    try:
        return characteristic_from_token(value)
    except ValueError as exc:
        raise GameLifecycleError("Generic characteristic modifier is unsupported.") from exc


def _effect_kind_from_payload(effect_payload: dict[str, JsonValue]) -> RuleEffectKind:
    value = effect_payload.get("kind")
    if type(value) is not str:
        raise GameLifecycleError("Generic RuleIR effect kind must be a string.")
    try:
        return RuleEffectKind(value)
    except ValueError as exc:
        raise GameLifecycleError("Generic RuleIR effect kind is unsupported.") from exc


def _target_kind_from_payload(payload: dict[str, JsonValue]) -> RuleTargetKind | None:
    target_payload = payload.get("target")
    if target_payload is None:
        return None
    if not isinstance(target_payload, dict):
        raise GameLifecycleError("Generic RuleIR target payload must be an object.")
    value = target_payload.get("kind")
    if type(value) is not str:
        raise GameLifecycleError("Generic RuleIR target kind must be a string.")
    try:
        return RuleTargetKind(value)
    except ValueError as exc:
        raise GameLifecycleError("Generic RuleIR target kind is unsupported.") from exc


def _required_string_parameter(parameters: dict[str, JsonValue], *, key: str) -> str:
    value = parameters.get(key)
    if type(value) is not str or not value.strip():
        raise GameLifecycleError(f"Generic RuleIR parameter {key} must be a string.")
    return value


def _required_int_parameter(parameters: dict[str, JsonValue], *, key: str) -> int:
    value = parameters.get(key)
    if type(value) is not int:
        raise GameLifecycleError(f"Generic RuleIR parameter {key} must be an int.")
    return value


def _required_identifier_payload(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Generic RuleIR payload {key} must be a string.")
    return _validate_identifier(key, value)


def generic_rule_modifier_source_id(effect: GenericAttackEffect) -> str:
    return _validate_identifier(
        "generic modifier source_id",
        f"{effect.source_id}:{effect.clause_id}:{effect.effect_kind.value}",
    )


def _generic_source_payload(
    effect: GenericAttackEffect,
    target_unit_instance_id: str | None,
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {
        "effect_kind": GENERIC_RULE_EFFECT_KIND,
        "rule_id": effect.rule_id,
        "source_id": effect.source_id,
        "rule_ir_hash": effect.rule_ir_hash,
        "clause_id": effect.clause_id,
        "effect_index": effect.effect_index,
        "effect_id": effect.persisting_effect.effect_id,
        "target_role": effect.role,
        "target_kind": None if effect.target_kind is None else effect.target_kind.value,
    }
    if target_unit_instance_id is not None:
        payload["target_unit_instance_id"] = target_unit_instance_id
    conditional_hit_reroll = _conditional_hit_reroll_payload(effect)
    if conditional_hit_reroll is not None:
        payload["conditional_hit_reroll"] = conditional_hit_reroll
    conditional_wound_reroll = _conditional_wound_reroll_payload(effect)
    if conditional_wound_reroll is not None:
        payload["conditional_wound_reroll"] = conditional_wound_reroll
    conditional_save_reroll = _conditional_save_reroll_payload(effect)
    if conditional_save_reroll is not None:
        payload["conditional_save_reroll"] = conditional_save_reroll
    return payload


def _conditional_hit_reroll_payload(
    effect: GenericAttackEffect,
) -> dict[str, JsonValue] | None:
    if effect.effect_kind is not RuleEffectKind.REROLL_PERMISSION:
        return None
    if not _roll_type_matches(effect.parameters, expected="hit"):
        return None
    reroll_value = effect.parameters.get("reroll_unmodified_value")
    if reroll_value is None:
        return None
    if type(reroll_value) is not int:
        raise GameLifecycleError("Generic RuleIR hit reroll_unmodified_value must be an int.")
    if reroll_value < 1 or reroll_value > 6:
        raise GameLifecycleError("Generic RuleIR hit reroll_unmodified_value must be 1-6.")
    return {"reroll_unmodified_values": [reroll_value]}


def _conditional_wound_reroll_payload(
    effect: GenericAttackEffect,
) -> dict[str, JsonValue] | None:
    reroll_values: list[JsonValue] = []
    reroll_value = effect.parameters.get("reroll_unmodified_value")
    if reroll_value is not None:
        if type(reroll_value) is not int:
            raise GameLifecycleError("Generic RuleIR reroll_unmodified_value must be an int.")
        reroll_values.append(reroll_value)
    full_reroll = effect.parameters.get("full_reroll_if_target_within_objective_range")
    if full_reroll is None:
        full_reroll = False
    if type(full_reroll) is not bool:
        raise GameLifecycleError(
            "Generic RuleIR full_reroll_if_target_within_objective_range must be boolean."
        )
    full_battle_shock_reroll = effect.parameters.get("full_reroll_if_target_battle_shocked")
    if full_battle_shock_reroll is None:
        full_battle_shock_reroll = False
    if type(full_battle_shock_reroll) is not bool:
        raise GameLifecycleError(
            "Generic RuleIR full_reroll_if_target_battle_shocked must be boolean."
        )
    required_keyword = effect.parameters.get("full_reroll_required_attacker_keyword")
    if required_keyword is not None and type(required_keyword) is not str:
        raise GameLifecycleError(
            "Generic RuleIR full_reroll_required_attacker_keyword must be a string."
        )
    if (
        not reroll_values
        and full_reroll is False
        and full_battle_shock_reroll is False
        and required_keyword is None
    ):
        return None
    payload: dict[str, JsonValue] = {
        "reroll_unmodified_values": reroll_values,
    }
    if full_reroll:
        payload["full_reroll_if_target_within_objective_range"] = True
    if full_battle_shock_reroll:
        payload["full_reroll_if_target_battle_shocked"] = True
    if required_keyword is not None:
        payload["full_reroll_required_attacker_keyword"] = required_keyword
    return payload


def _conditional_save_reroll_payload(
    effect: GenericAttackEffect,
) -> dict[str, JsonValue] | None:
    if effect.effect_kind is not RuleEffectKind.REROLL_PERMISSION:
        return None
    roll_type = _required_string_parameter(effect.parameters, key="roll_type")
    if not roll_type.startswith("attack_sequence.save."):
        return None
    reroll_value = effect.parameters.get("reroll_unmodified_value")
    if reroll_value is None:
        return None
    if type(reroll_value) is not int:
        raise GameLifecycleError("Generic RuleIR save reroll_unmodified_value must be an int.")
    if reroll_value < 1 or reroll_value > 6:
        raise GameLifecycleError("Generic RuleIR save reroll_unmodified_value must be 1-6.")
    return {"reroll_unmodified_values": [reroll_value]}


def _unit_has_keyword(*, state: object, unit_instance_id: str, keyword: str) -> bool:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    if type(state) is not GameState:
        raise GameLifecycleError("Generic RuleIR keyword gate requires GameState.")
    rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=_validate_identifier("unit_instance_id", unit_instance_id),
    )
    return unit_has_required_keywords(
        unit_keywords=rules_unit.keywords,
        name_keywords=rules_unit.datasheet_name_keywords,
        faction_keywords=rules_unit.faction_keywords,
        required_keywords=(_validate_identifier("keyword", keyword),),
    )


def _keyword_sequence_parameter(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise GameLifecycleError("Generic RuleIR required_keyword_sequence must be a list.")
    keywords: list[str] = []
    for item in cast(list[object], value):
        if type(item) is not str:
            raise GameLifecycleError(
                "Generic RuleIR required_keyword_sequence must contain strings."
            )
        keywords.append(_validate_identifier("required_keyword_sequence", item))
    if not keywords:
        raise GameLifecycleError("Generic RuleIR required_keyword_sequence must not be empty.")
    return tuple(keywords)


_validate_identifier = IdentifierValidator(GameLifecycleError)


def generic_hit_roll_modifiers(context: HitRollModifierContext) -> tuple[RollModifier, ...]:
    from warhammer40k_core.engine.runtime_modifiers import HitRollModifierContext
    from warhammer40k_core.rules.rule_ir import RuleEffectKind

    if type(context) is not HitRollModifierContext:
        raise GameLifecycleError("Generic hit roll hooks require HitRollModifierContext.")
    return tuple(
        RollModifier(
            modifier_id=f"{effect.persisting_effect.effect_id}:hit:{effect.effect_index}",
            source_id=effect.source_id,
            operand=_required_int_parameter(effect.parameters, key="delta"),
        )
        for effect in _matching_generic_attack_effects(
            state=context.state,
            attacking_unit_instance_id=context.attacking_unit_instance_id,
            attacker_model_instance_id=context.attacker_model_instance_id,
            target_unit_instance_id=context.target_unit_instance_id,
            source_phase=context.source_phase,
            weapon_profile=context.weapon_profile,
            effect_kind=RuleEffectKind.MODIFY_DICE_ROLL,
            legacy_attacker_role_allowed=lambda effect: (
                _required_int_parameter(effect.parameters, key="delta") >= 0
            ),
            legacy_target_role_allowed=lambda effect: (
                _required_int_parameter(effect.parameters, key="delta") <= 0
            ),
        )
        if _roll_type_matches(effect.parameters, expected="hit")
    )


# Declare the existing shared owner while preserving the prior public namespace.
__all__ = (
    "GENERIC_RULE_EFFECT_KIND",
    "AdvanceRollModifierContext",
    "AttackRole",
    "BattlePhase",
    "Callable",
    "Characteristic",
    "ChargeRollModifierContext",
    "DamageRollModifierContext",
    "GameLifecycleError",
    "GenericAttackEffect",
    "GenericRuleRerollPermissionContext",
    "HitRollMinimumUnmodifiedSuccessContext",
    "HitRollModifierContext",
    "IdentifierValidator",
    "JsonValue",
    "Modifier",
    "ModifierOperation",
    "ModifierTerm",
    "MovementBudgetModifierContext",
    "PersistingEffect",
    "RerollComponentSelectionPolicy",
    "RerollPermission",
    "RollModifier",
    "RuleEffectKind",
    "RuleTargetKind",
    "RulesUnitEffectApplication",
    "SaveOption",
    "SaveOptionModifierContext",
    "UnitCharacteristicModifierContext",
    "WeaponProfile",
    "WeaponProfileModifierContext",
    "WoundRollModifierContext",
    "_matching_generic_attack_effects",
    "_roll_type_matches",
    "annotations",
    "attack_role_parameter",
    "cast",
    "characteristic_from_token",
    "dataclass",
    "generic_characteristic_operations_from_effects",
    "generic_effect_context_applies",
    "generic_effect_gathering_context_applies",
    "generic_effect_role_applies",
    "generic_hit_roll_modifiers",
    "generic_matching_unit_effect_applications",
    "generic_rule_characteristic_operations",
    "generic_rule_conditions_from_payload",
    "generic_rule_conditions_require_source_model_instance_id",
    "generic_rule_damage_roll_modifier",
    "generic_rule_effect_index_from_payload",
    "generic_rule_hit_roll_modifier",
    "generic_rule_matching_unit_effects",
    "generic_rule_minimum_unmodified_hit_success",
    "generic_rule_modified_movement_inches",
    "generic_rule_modified_save_options",
    "generic_rule_modified_unit_characteristic",
    "generic_rule_modified_weapon_profile",
    "generic_rule_modifier_source_id",
    "generic_rule_movement_roll_modifiers",
    "generic_rule_parameters_from_effect_payload",
    "generic_rule_reroll_permission_context_for_unit",
    "generic_rule_reroll_permission_contexts_for_unit",
    "generic_rule_source_model_applies",
    "generic_rule_source_model_instance_id_from_payload",
    "generic_rule_target_allegiance_applies",
    "generic_rule_target_allegiance_values",
    "generic_rule_target_constraint_values",
    "generic_rule_target_constraints_apply",
    "generic_rule_target_proximity_keyword_gate_applies",
    "generic_rule_triggering_attacker_applies",
    "generic_rule_unit_characteristic_modifiers",
    "generic_rule_wound_roll_modifier",
    "generic_unit_effect_applies",
    "rule_ir_modified_weapon_profile",
    "rule_ir_weapon_ability_granted_profile",
    "rule_ir_weapon_selector_applies",
    "rules_unit_effect_applications",
    "unit_has_required_keywords",
    "validate_json_value",
)
