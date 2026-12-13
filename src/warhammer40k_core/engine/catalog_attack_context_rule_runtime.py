from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponProfile
from warhammer40k_core.engine.abilities import AbilityCatalogRecord, AbilitySourceKind
from warhammer40k_core.engine.ability_presence import (
    AbilitySpatialRelationship,
    ability_spatial_relationship,
    active_ability_model_ids_for_unit,
)
from warhammer40k_core.engine.attack_gathering_wound_rules import WoundGatheringContext
from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_record_current_wargear_bearer_model_ids,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_ir_weapon_modifiers import (
    rule_ir_weapon_ability_granted_profile,
    rule_ir_weapon_selector_applies,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierContext,
    WeaponProfileModifierContext,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.shooting_selection_range import (
    target_within_shooting_selection_range,
)
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleIR,
    RuleTargetKind,
    parameter_payload,
)


@dataclass(frozen=True, slots=True)
class CatalogDatasheetClauseSource:
    player_id: str
    record: AbilityCatalogRecord
    unit: UnitInstance
    clause: RuleClause
    rule_ir: RuleIR

    @property
    def binding_id(self) -> str:
        return f"catalog-ir:datasheet:{self.unit.unit_instance_id}:{self.clause.clause_id}"


def charge_end_weapon_ability_handler(
    source: CatalogDatasheetClauseSource,
    keyword_gate: Callable[[CatalogDatasheetClauseSource], bool],
) -> Callable[[WeaponProfileModifierContext], WeaponProfile]:
    def handler(context: WeaponProfileModifierContext) -> WeaponProfile:
        unit_id = context.attacking_unit_instance_id
        state = context.state
        profile = context.weapon_profile
        if not source_applies_to_rules_unit(
            source=source, context_unit_id=unit_id, state=state
        ) or not rules_unit_charged_this_turn(state=state, unit_instance_id=unit_id):
            return profile
        parameters = parameter_payload(source.clause.effects[0].parameters)
        if (
            source.clause.target is not None
            and source.clause.target.kind is RuleTargetKind.THIS_MODEL
        ):
            ids = parameters["weapon_profile_ids"]
            if not isinstance(ids, tuple) or profile.profile_id not in ids:
                return profile
            if context.attacker_model_instance_id not in current_effect_target_model_ids(
                state=state, source=source
            ):
                return profile
        elif (
            not source_currently_leading_rules_unit(
                source=source, context_unit_id=unit_id, state=state
            )
            or not keyword_gate(source)
            or not rule_ir_weapon_selector_applies(parameters=parameters, profile=profile)
        ):
            return profile
        return rule_ir_weapon_ability_granted_profile(
            parameters=parameters,
            profile=profile,
            source_id=source.rule_ir.source_id,
            source_instance_id=f"{source.unit.unit_instance_id}:{source.clause.clause_id}",
        )

    return handler


def half_range_weapon_ability_handler(
    source: CatalogDatasheetClauseSource,
) -> Callable[[WeaponProfileModifierContext], WeaponProfile]:
    def handler(context: WeaponProfileModifierContext) -> WeaponProfile:
        if not source_applies_to_rules_unit(
            source=source,
            context_unit_id=context.attacking_unit_instance_id,
            state=context.state,
        ):
            return context.weapon_profile
        if context.attacker_model_instance_id not in current_effect_target_model_ids(
            state=context.state,
            source=source,
        ):
            return context.weapon_profile
        range_profile = context.weapon_profile.range_profile
        if range_profile.kind is not RangeProfileKind.DISTANCE:
            return context.weapon_profile
        distance_inches = range_profile.distance_inches
        if type(distance_inches) is not int or distance_inches <= 0:
            raise GameLifecycleError(
                "Catalog half-range weapon ability requires positive ranged distance."
            )
        if not rules_units_within(
            context.state,
            context.attacking_unit_instance_id,
            context.target_unit_instance_id,
            distance_inches / 2.0,
            attacker_model_instance_id=context.attacker_model_instance_id,
        ):
            return context.weapon_profile
        parameters = parameter_payload(source.clause.effects[0].parameters)
        if not rule_ir_weapon_selector_applies(
            parameters=parameters,
            profile=context.weapon_profile,
        ):
            return context.weapon_profile
        return rule_ir_weapon_ability_granted_profile(
            parameters=parameters,
            profile=context.weapon_profile,
            source_id=source.rule_ir.source_id,
            source_instance_id=f"{source.unit.unit_instance_id}:{source.clause.clause_id}",
        )

    return handler


def defensive_strength_toughness_wound_handler(
    source: CatalogDatasheetClauseSource,
) -> Callable[[WoundRollModifierContext], int]:
    def handler(context: WoundRollModifierContext) -> int:
        if not _defensive_wound_source_applies(source, context):
            return 0
        if context.strength <= context.toughness:
            return 0
        delta = parameter_payload(source.clause.effects[0].parameters).get("delta")
        if type(delta) is not int:
            raise GameLifecycleError("Catalog defensive wound delta must be integer.")
        return delta

    return handler


def defensive_strength_toughness_gathering_handler(
    source: CatalogDatasheetClauseSource,
) -> Callable[[WoundGatheringContext], int]:
    def handler(context: WoundGatheringContext) -> int:
        if not _defensive_wound_source_applies(source, context):
            return 0
        delta = parameter_payload(source.clause.effects[0].parameters).get("delta")
        if type(delta) is not int:
            raise GameLifecycleError("Catalog defensive wound delta must be integer.")
        return delta

    return handler


def _defensive_wound_source_applies(
    source: CatalogDatasheetClauseSource, context: WoundRollModifierContext | WoundGatheringContext
) -> bool:
    if not source_applies_to_rules_unit(
        source=source, context_unit_id=context.target_unit_instance_id, state=context.state
    ):
        return False
    source_model_ids = current_source_model_ids(state=context.state, source=source)
    if not source_model_ids:
        return False
    if len(source_model_ids) != 1:
        raise GameLifecycleError(
            "Catalog THIS_MODEL defensive wound modifier requires one current source model."
        )
    return context.weapon_profile.range_profile.kind is RangeProfileKind.DISTANCE


def passive_self_defensive_hit_handler(
    source: CatalogDatasheetClauseSource,
) -> Callable[[HitRollModifierContext], int]:
    def handler(context: HitRollModifierContext) -> int:
        if context.weapon_profile.range_profile.kind is not RangeProfileKind.MELEE:
            return 0
        if not source_applies_to_rules_unit(
            source=source,
            context_unit_id=context.target_unit_instance_id,
            state=context.state,
        ):
            return 0
        delta = parameter_payload(source.clause.effects[0].parameters).get("delta")
        if type(delta) is not int:
            raise GameLifecycleError("Catalog defensive hit delta must be integer.")
        return delta

    return handler


def source_applies_to_rules_unit(
    *,
    source: CatalogDatasheetClauseSource,
    context_unit_id: str,
    state: object,
) -> bool:
    if type(state) is not GameState:
        raise GameLifecycleError("Catalog datasheet runtime requires GameState.")
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=context_unit_id)
    return source.unit.unit_instance_id in rules_unit.component_unit_instance_ids and bool(
        current_source_model_ids(state=state, source=source)
    )


def current_source_model_ids(
    *,
    state: object,
    source: CatalogDatasheetClauseSource,
) -> tuple[str, ...]:
    if type(state) is not GameState:
        raise GameLifecycleError("Catalog datasheet source query requires GameState.")
    current_model_ids = active_ability_model_ids_for_unit(
        state=state,
        unit=source.unit,
    )
    if source.record.source_kind is not AbilitySourceKind.WARGEAR:
        return current_model_ids
    return catalog_rule_record_current_wargear_bearer_model_ids(
        record=source.record,
        unit=source.unit,
        current_model_instance_ids=current_model_ids,
    )


def current_effect_target_model_ids(
    *,
    state: object,
    source: CatalogDatasheetClauseSource,
) -> tuple[str, ...]:
    if type(state) is not GameState:
        raise GameLifecycleError("Catalog datasheet effect target query requires GameState.")
    rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source.unit.unit_instance_id,
    )
    # Source lifetime and effect recipients have different membership rules.
    # An ordinarily destroyed conferring bearer may keep the grant active, but
    # only living or specially physically retained models can receive it.
    recipient_ids = {
        model.model_instance_id
        for model in rules_unit.own_models
        if model.is_alive or model.model_instance_id in rules_unit.retained_model_ids
    }
    source_model_ids = current_source_model_ids(state=state, source=source)
    target = source.clause.target
    if target is None or target.kind not in {RuleTargetKind.THIS_MODEL, RuleTargetKind.THIS_UNIT}:
        raise GameLifecycleError("Catalog datasheet model effect requires a self target.")
    if target.kind is RuleTargetKind.THIS_MODEL:
        return tuple(model_id for model_id in source_model_ids if model_id in recipient_ids)
    return tuple(
        sorted(
            model_instance_id
            for component in rules_unit.components
            for model_instance_id in active_ability_model_ids_for_unit(
                state=state,
                unit=component.unit,
            )
            if model_instance_id in recipient_ids
        )
    )


def rules_units_within(
    state: GameState,
    first_unit_id: str,
    second_unit_id: str,
    distance: float,
    *,
    attacker_model_instance_id: str | None = None,
) -> bool:
    if type(state) is not GameState or state.battlefield_state is None:
        raise GameLifecycleError("Catalog datasheet range query requires battlefield state.")
    relationship = ability_spatial_relationship(
        state=state,
        source=rules_unit_view_by_id(state=state, unit_instance_id=first_unit_id),
        target=rules_unit_view_by_id(state=state, unit_instance_id=second_unit_id),
        source_model_instance_id=attacker_model_instance_id,
    )
    if relationship is AbilitySpatialRelationship.OWN_ABILITY:
        return True
    if relationship is not AbilitySpatialRelationship.BATTLEFIELD:
        return False
    attacking_unit_id = first_unit_id
    if attacker_model_instance_id is not None:
        attacking_unit_id = rules_unit_view_by_id(
            state=state,
            unit_instance_id=first_unit_id,
        ).component_unit_id_for_model(attacker_model_instance_id)
    return target_within_shooting_selection_range(
        scenario=battlefield_scenario_for_state(state=state),
        attacking_unit_instance_id=attacking_unit_id,
        attacker_model_instance_id=attacker_model_instance_id,
        target_unit_instance_id=second_unit_id,
        max_range_inches=distance,
        placed_alive_attacker_models_only=False,
        placed_alive_target_models_only=False,
    )


def source_currently_leading_rules_unit(
    *, source: CatalogDatasheetClauseSource, context_unit_id: str, state: object
) -> bool:
    from warhammer40k_core.engine.game_state import GameState

    if type(state) is not GameState:
        raise GameLifecycleError("Catalog datasheet leading query requires GameState.")
    rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=context_unit_id)
    if not rules_unit.is_attached_rules_unit:
        return False
    return any(
        component.unit.unit_instance_id == source.unit.unit_instance_id
        and component.role in {"leader", "support"}
        for component in rules_unit.components
    )


def rules_unit_charged_this_turn(*, state: object, unit_instance_id: str) -> bool:
    from warhammer40k_core.engine.fight_order import CHARGE_FIGHTS_FIRST_EFFECT_KIND
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rules_unit_effects import rules_unit_persisting_effects

    if type(state) is not GameState:
        raise GameLifecycleError("Catalog datasheet charge query requires GameState.")
    for _, effect in rules_unit_persisting_effects(state, unit_instance_id):
        payload = effect.effect_payload
        if not isinstance(payload, dict):
            continue
        if payload.get("effect_kind") == CHARGE_FIGHTS_FIRST_EFFECT_KIND:
            return True
    return False
