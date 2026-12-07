from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind, RulesetDescriptor
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
    AbilitySourceKind,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.ability_presence import (
    AbilitySpatialRelationship,
    ability_presence,
    ability_spatial_relationship,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battlefield_presence import (
    battlefield_scenario_for_state,
)
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldScenario,
)
from warhammer40k_core.engine.catalog_post_shoot_selected_target_support import (
    clause_has_immediate_selected_target_effect,
    effect_is_immediate_selected_target_battle_shock,
    post_shoot_selected_target_effect_attack_role,
    post_shoot_selected_target_effect_clause_is_supported,
    post_shoot_selected_target_effect_clauses_after,
    post_shoot_selected_target_pair_is_supported,
    post_shoot_selection_clause_binds_source_model,
)
from warhammer40k_core.engine.catalog_post_shoot_selected_target_support import (
    post_fight_selected_target_effect_clauses_after as _post_fight_clauses_after,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_record_current_wargear_bearer_model_ids,
    catalog_rule_unit_scoped_generic_records,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    clause_is_post_fight_hit_target_selection as clause_is_post_fight_hit_target_selection,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    clause_is_post_shoot_hit_target_selection as clause_is_post_shoot_hit_target_selection,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    post_shoot_target_once_per_turn as post_shoot_target_once_per_turn,
)
from warhammer40k_core.engine.catalog_rule_selected_target_classification import (
    post_shoot_target_selection_is_optional as post_shoot_target_selection_is_optional,
)
from warhammer40k_core.engine.catalog_selected_target_pair_support import (
    clause_is_fight_start_selected_target_selection,
    clause_is_movement_end_selected_target_selection,
    clause_is_shooting_start_selected_target_selection,
    fight_start_selected_target_effect_clauses_after,
    movement_end_selected_target_effect_clauses_after,
    selected_target_effect_attack_role,
    selected_target_effect_clause_is_supported,
    selected_target_effect_uses_unit_context,
    selected_target_effect_weapon_scope,
    selected_target_pair_requires_source_model,
    selected_target_selection_clause_binds_source_model,
    selected_target_selection_condition_is_supported,
    shooting_start_selected_target_effect_clauses_after,
)
from warhammer40k_core.engine.effects import EffectExpiration
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.physical_engagement import (
    physical_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_unit_geometry import (
    present_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    current_rules_unit_views_for_identity,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import (
    shooting_terrain_areas_for_state,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.unit_keyword_queries import unit_datasheet_name_keywords
from warhammer40k_core.geometry.volume import Model
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleParameterValue,
    RuleTargetKind,
    parameter_payload,
    parameters_from_pairs,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.rule_duration_execution import RuleDurationExecutionContext


def post_fight_selected_target_effect_clauses_after(
    clauses: tuple[RuleClause, ...],
    selection_index: int,
) -> tuple[RuleClause, ...]:
    return _post_fight_clauses_after(clauses, selection_index)


__all__ = (
    "clause_has_immediate_selected_target_effect",
    "effect_is_immediate_selected_target_battle_shock",
    "post_shoot_selected_target_effect_attack_role",
    "post_shoot_selected_target_effect_clause_is_supported",
    "post_shoot_selected_target_effect_clauses_after",
    "post_shoot_selected_target_pair_is_supported",
    "post_shoot_selection_clause_binds_source_model",
    "post_shoot_target_selection_is_optional",
    "selected_target_effect_attack_role",
    "selected_target_effect_clause_is_supported",
    "selected_target_effect_weapon_scope",
    "shooting_start_effect_clauses_after",
)

_validate_identifier = IdentifierValidator(GameLifecycleError)


def clause_is_fight_start_selection(clause: RuleClause) -> bool:
    return clause_is_fight_start_selected_target_selection(clause)


def clause_is_shooting_start_selection(clause: RuleClause) -> bool:
    return clause_is_shooting_start_selected_target_selection(clause)


def clause_is_movement_end_selection(clause: RuleClause) -> bool:
    return clause_is_movement_end_selected_target_selection(clause)


def selected_effect_clauses_after(
    clauses: tuple[RuleClause, ...],
    selection_index: int,
    *,
    include_immediate_effects: bool = False,
) -> tuple[RuleClause, ...]:
    if not include_immediate_effects:
        return fight_start_selected_target_effect_clauses_after(clauses, selection_index)
    selected: list[RuleClause] = []
    for clause in clauses[selection_index + 1 :]:
        if clause.template_id == "phase17c:selected-target-constraint":
            break
        if selected_target_effect_clause_is_supported(clause):
            selected.append(clause)
    return tuple(selected)


def shooting_start_effect_clauses_after(
    clauses: tuple[RuleClause, ...],
    selection_index: int,
) -> tuple[RuleClause, ...]:
    return shooting_start_selected_target_effect_clauses_after(clauses, selection_index)


def movement_end_effect_clauses_after(
    clauses: tuple[RuleClause, ...],
    selection_index: int,
) -> tuple[RuleClause, ...]:
    return movement_end_selected_target_effect_clauses_after(clauses, selection_index)


def eligible_selection_target_unit_ids(
    *,
    state: GameState,
    source_player_id: str,
    source_unit_instance_id: str,
    source_model_instance_id: str | None,
    selection_clause: RuleClause,
    explicit_target_unit_ids: tuple[str, ...] | None,
) -> tuple[str, ...]:
    if state.battlefield_state is None:
        return ()
    source_player = _validate_identifier("source_player_id", source_player_id)
    source_unit_id = _validate_identifier("source_unit_instance_id", source_unit_instance_id)
    scenario = battlefield_scenario_for_state(state=state)
    source_rules_unit = rules_unit_view_by_id(state=state, unit_instance_id=source_unit_id)
    if source_rules_unit.owner_player_id != source_player:
        raise GameLifecycleError("Catalog selected-target source owner drift.")
    source_presence = ability_presence(state=state, rules_unit=source_rules_unit)
    if not source_presence.active_model_ids:
        return ()
    if source_model_instance_id is not None and (
        source_model_instance_id not in source_presence.active_model_ids
    ):
        return ()
    ruleset_descriptor = state.runtime_ruleset_descriptor()
    explicit_ids = (
        None
        if explicit_target_unit_ids is None
        else canonical_rules_unit_ids(
            state=state,
            unit_instance_ids=validate_identifier_tuple(
                "explicit_target_unit_ids",
                explicit_target_unit_ids,
            ),
        )
    )
    selection_target = selection_clause.target
    if selection_target is None:
        raise GameLifecycleError("Catalog selected-target selection requires a target.")
    if not _runtime_selection_conditions_are_supported(selection_clause):
        raise GameLifecycleError("Catalog selected-target selection condition is unsupported.")
    target_allegiance = parameter_payload(selection_target.parameters).get("allegiance")
    if target_allegiance not in {"enemy", "friendly"}:
        raise GameLifecycleError("Catalog selected-target allegiance is unsupported.")
    target_rules_units = {
        view.unit_instance_id: view
        for view in rules_unit_views_for_state(state=state)
        if (view.owner_player_id == source_player) == (target_allegiance == "friendly")
    }
    target_ids: list[str] = []
    for target_rules_unit_id in sorted(target_rules_units):
        if explicit_ids is not None and target_rules_unit_id not in explicit_ids:
            continue
        target_rules_unit = target_rules_units[target_rules_unit_id]
        if not ability_presence(state=state, rules_unit=target_rules_unit).active_model_ids:
            continue
        if target_rules_unit.owner_player_id == source_player and target_allegiance != "friendly":
            raise GameLifecycleError("Catalog selected-target allegiance drift.")
        if target_rules_unit.owner_player_id != source_player and target_allegiance != "enemy":
            raise GameLifecycleError("Catalog selected-target allegiance drift.")
        if not selection_target_keywords_apply(
            clause=selection_clause,
            unit_keywords=target_rules_unit.keywords,
            name_keywords=target_rules_unit.datasheet_name_keywords,
            faction_keywords=target_rules_unit.faction_keywords,
        ):
            continue
        if selection_target_conditions_apply(
            state=state,
            scenario=scenario,
            ruleset_descriptor=ruleset_descriptor,
            source_rules_unit=source_rules_unit,
            source_model_instance_id=source_model_instance_id,
            target_rules_unit=target_rules_unit,
            selection_clause=selection_clause,
        ):
            target_ids.append(target_rules_unit.unit_instance_id)
    return tuple(target_ids)


def selection_target_conditions_apply(
    *,
    state: GameState,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit: RulesUnitView,
    source_model_instance_id: str | None,
    target_rules_unit: RulesUnitView,
    selection_clause: RuleClause,
) -> bool:
    if not _runtime_selection_conditions_are_supported(selection_clause):
        raise GameLifecycleError("Catalog selected-target selection condition is unsupported.")
    if not selection_distance_conditions_apply(
        state=state,
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        source_rules_unit=source_rules_unit,
        source_model_instance_id=source_model_instance_id,
        target_rules_unit=target_rules_unit,
        selection_clause=selection_clause,
    ):
        return False
    return selection_visibility_conditions_apply(
        state=state,
        scenario=scenario,
        ruleset_descriptor=ruleset_descriptor,
        source_rules_unit=source_rules_unit,
        source_model_instance_id=source_model_instance_id,
        target_rules_unit=target_rules_unit,
        selection_clause=selection_clause,
    )


def _runtime_selection_conditions_are_supported(clause: RuleClause) -> bool:
    return all(
        selected_target_selection_condition_is_supported(condition)
        for condition in clause.conditions
    ) or clause_is_fight_start_selection(clause)


def selection_distance_conditions_apply(
    *,
    state: GameState,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit: RulesUnitView,
    source_model_instance_id: str | None,
    target_rules_unit: RulesUnitView,
    selection_clause: RuleClause,
) -> bool:
    distance_conditions = tuple(
        condition
        for condition in selection_clause.conditions
        if condition.kind is RuleConditionKind.DISTANCE_PREDICATE
    )
    if not distance_conditions:
        return True
    for condition in distance_conditions:
        parameters = parameter_payload(condition.parameters)
        if parameters.get("negated") is True:
            raise GameLifecycleError("Catalog selected-target negated distance is unsupported.")
        if parameters.get("predicate") != "within_engagement_range" and (
            parameters.get("range_kind") != "numeric_range"
        ):
            raise GameLifecycleError("Catalog selected-target distance predicate is unsupported.")
        object_kind = parameters.get("object_kind")
        if object_kind == "model":
            if source_model_instance_id is None:
                raise GameLifecycleError(
                    "Model-scoped selected-target distance requires a source model."
                )
            condition_source_model_id = source_model_instance_id
        elif object_kind == "unit":
            condition_source_model_id = None
        else:
            raise GameLifecycleError("Catalog selected-target distance object kind is unsupported.")
        relationship = ability_spatial_relationship(
            state=state,
            source=source_rules_unit,
            target=target_rules_unit,
            source_model_instance_id=condition_source_model_id,
        )
        if relationship is AbilitySpatialRelationship.OWN_ABILITY:
            continue
        if relationship is not AbilitySpatialRelationship.BATTLEFIELD:
            return False
        uses_physical_engagement_geometry = parameters.get("range_kind") == "engagement_range"
        target_models = (
            physical_geometry_models_for_rules_unit(
                scenario=scenario,
                unit_instance_id=target_rules_unit.unit_instance_id,
            )
            if uses_physical_engagement_geometry
            else present_geometry_models_for_rules_unit(
                state=state,
                unit_instance_id=target_rules_unit.unit_instance_id,
            )
        )
        source_models = (
            physical_geometry_models_for_rules_unit(
                scenario=scenario,
                unit_instance_id=source_rules_unit.unit_instance_id,
            )
            if uses_physical_engagement_geometry and condition_source_model_id is None
            else present_geometry_models_for_rules_unit(
                state=state,
                unit_instance_id=source_rules_unit.unit_instance_id,
            )
        )
        if condition_source_model_id is not None:
            source_models = tuple(
                model for model in source_models if model.model_id == condition_source_model_id
            )
        if not any_models_satisfy_distance(
            source_models=source_models,
            target_models=target_models,
            parameters=parameters,
            ruleset_descriptor=ruleset_descriptor,
        ):
            return False
    return True


def selection_visibility_conditions_apply(
    *,
    state: GameState,
    scenario: BattlefieldScenario,
    ruleset_descriptor: RulesetDescriptor,
    source_rules_unit: RulesUnitView,
    source_model_instance_id: str | None,
    target_rules_unit: RulesUnitView,
    selection_clause: RuleClause,
) -> bool:
    visibility_conditions = tuple(
        condition
        for condition in selection_clause.conditions
        if condition.kind is RuleConditionKind.VISIBILITY_PREDICATE
    )
    if not visibility_conditions:
        return True
    if state.battlefield_state is None:
        raise GameLifecycleError("Catalog selected-target visibility requires battlefield_state.")
    for condition in visibility_conditions:
        parameters = parameter_payload(condition.parameters)
        if parameters.get("predicate") != "visible_to":
            raise GameLifecycleError("Catalog selected-target visibility predicate is unsupported.")
        if parameters.get("target_reference") != "selected_unit":
            raise GameLifecycleError("Catalog selected-target visibility target is unsupported.")
        observer = parameters.get("observer")
        if observer == "this_model":
            observer_model_id = source_model_instance_id
            if observer_model_id is None:
                raise GameLifecycleError(
                    "Catalog selected-target this-model visibility requires source model."
                )
        elif observer == "this_unit":
            observer_model_id = None
        else:
            raise GameLifecycleError("Catalog selected-target visibility observer is unsupported.")
        relationship = ability_spatial_relationship(
            state=state,
            source=source_rules_unit,
            target=target_rules_unit,
            source_model_instance_id=observer_model_id,
        )
        if relationship is AbilitySpatialRelationship.OWN_ABILITY:
            continue
        if relationship is not AbilitySpatialRelationship.BATTLEFIELD:
            return False
        observing_components = (
            (source_rules_unit.component_unit_for_model(observer_model_id),)
            if observer_model_id is not None
            else tuple(component.unit for component in source_rules_unit.rules_present_components)
        )
        if not any(
            unit_has_line_of_sight_to_target(
                state=state,
                scenario=scenario,
                ruleset_descriptor=ruleset_descriptor,
                observing_unit=observing_unit,
                target_unit_id=target_rules_unit.unit_instance_id,
                observer_model_instance_id=observer_model_id,
                terrain_features=state.battlefield_state.terrain_features,
                terrain_areas=shooting_terrain_areas_for_state(state),
                placed_alive_models_only=False,
            )
            for observing_unit in observing_components
        ):
            return False
    return True


def any_models_satisfy_distance(
    *,
    source_models: tuple[Model, ...],
    target_models: tuple[Model, ...],
    parameters: Mapping[str, RuleParameterValue],
    ruleset_descriptor: RulesetDescriptor,
) -> bool:
    if parameters.get("range_kind") == "engagement_range":
        policy = ruleset_descriptor.engagement_policy
        return any(
            source_model.is_within_engagement_range(
                target_model,
                horizontal_inches=policy.horizontal_inches,
                vertical_inches=policy.vertical_inches,
            )
            for source_model in source_models
            for target_model in target_models
        )
    distance_inches = parameters.get("distance_inches")
    if not isinstance(distance_inches, (int, float)) or type(distance_inches) is bool:
        raise GameLifecycleError("Catalog selected-target numeric range is malformed.")
    maximum_distance_inches = float(distance_inches)
    return any(
        source_model.range_to(target_model) <= maximum_distance_inches
        for source_model in source_models
        for target_model in target_models
    )


def canonical_rules_unit_ids(
    *,
    state: GameState,
    unit_instance_ids: tuple[str, ...],
) -> frozenset[str]:
    if state.battlefield_state is None:
        raise GameLifecycleError(
            "Catalog selected-target canonical identity requires battlefield_state."
        )
    canonical_ids: set[str] = set()
    for unit_instance_id in unit_instance_ids:
        rules_units = current_rules_unit_views_for_identity(
            state=state,
            unit_instance_id=unit_instance_id,
        )
        canonical_ids.update(
            rules_unit.unit_instance_id
            for rules_unit in rules_units
            if ability_presence(state=state, rules_unit=rules_unit).active_model_ids
        )
    return frozenset(canonical_ids)


def effect_target_unit_ids(
    *,
    state: GameState,
    source_player_id: str,
    source_unit: UnitInstance,
    selected_target_unit_instance_id: str,
    clause: RuleClause,
) -> tuple[str, ...]:
    if clause.target is None:
        return ()
    source_rules_unit_id = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source_unit.unit_instance_id,
    ).unit_instance_id
    if clause.target.kind in {RuleTargetKind.THIS_MODEL, RuleTargetKind.THIS_UNIT}:
        return (source_rules_unit_id,)
    if clause.target.kind in {
        RuleTargetKind.ENEMY_UNIT,
        RuleTargetKind.SELECTED_TARGET,
        RuleTargetKind.SELECTED_UNIT,
    }:
        return (
            rules_unit_view_by_id(
                state=state,
                unit_instance_id=selected_target_unit_instance_id,
            ).unit_instance_id,
        )
    if clause.target.kind is not RuleTargetKind.FRIENDLY_UNIT:
        return ()
    from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords

    required_keywords = required_keywords_for_clause(clause)
    return tuple(
        unit.unit_instance_id
        for unit in rules_unit_views_for_state(state=state)
        if unit.owner_player_id == source_player_id
        and (
            not required_keywords
            or unit_has_required_keywords(
                unit_keywords=unit.keywords,
                name_keywords=unit.datasheet_name_keywords,
                faction_keywords=unit.faction_keywords,
                required_keywords=required_keywords,
            )
        )
    )


def selection_target_keywords_apply(
    *,
    clause: RuleClause,
    unit_keywords: tuple[str, ...],
    name_keywords: tuple[str, ...],
    faction_keywords: tuple[str, ...],
) -> bool:
    from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords

    required = required_keywords_for_clause(clause)
    excluded = (
        None
        if clause.target is None
        else parameter_payload(clause.target.parameters).get("excluded_keywords")
    )
    if excluded is not None and (
        type(excluded) is not tuple or any(type(keyword) is not str for keyword in excluded)
    ):
        raise GameLifecycleError("Selected-target keyword exclusions are malformed.")
    if not unit_has_required_keywords(
        unit_keywords=unit_keywords,
        name_keywords=name_keywords,
        faction_keywords=faction_keywords,
        required_keywords=required,
    ):
        return False
    return not any(
        unit_has_required_keywords(
            unit_keywords=unit_keywords,
            name_keywords=name_keywords,
            faction_keywords=faction_keywords,
            required_keywords=(keyword,),
        )
        for keyword in excluded or ()
    )


def required_keywords_for_clause(clause: RuleClause) -> tuple[str, ...]:
    keywords: list[str] = []
    if clause.target is not None:
        target_parameters = parameter_payload(clause.target.parameters)
        target_keyword = target_parameters.get("required_keyword")
        if type(target_keyword) is str:
            keywords.append(target_keyword)
        target_sequence = target_parameters.get("required_keyword_sequence")
        if type(target_sequence) is tuple:
            keywords.extend(target_sequence)
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.KEYWORD_GATE:
            continue
        condition_parameters = parameter_payload(condition.parameters)
        keyword = condition_parameters.get("required_keyword")
        if type(keyword) is str:
            keywords.append(keyword)
    return tuple(sorted(set(keywords)))


def selected_target_status_gate_allows(
    *,
    state: GameState,
    clause: RuleClause,
    selected_target_unit_instance_id: str,
) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT:
            continue
        parameters = parameter_payload(condition.parameters)
        if parameters.get("relationship") != "target_unit_has_status":
            continue
        status = parameters.get("status")
        if status != "battle_shocked":
            raise GameLifecycleError("Catalog selected-target status is unsupported.")
        return selected_target_unit_instance_id in state.battle_shocked_unit_ids
    return True


def selection_subject(clause: RuleClause) -> str | None:
    if clause.trigger is None:
        return None
    subject = parameter_payload(clause.trigger.parameters).get("subject")
    return subject if type(subject) is str else None


def clause_requires_prior_mortal_wounds(clause: RuleClause) -> bool:
    return any(
        condition.kind is RuleConditionKind.TARGET_CONSTRAINT
        and parameter_payload(condition.parameters).get("relationship")
        == "prior_effect_inflicted_mortal_wounds"
        for condition in clause.conditions
    )


def recorded_effects_include_inflicted_mortal_wounds(
    effects: list[dict[str, JsonValue]],
) -> bool:
    for effect in effects:
        mortal_wounds = effect.get("mortal_wounds")
        if type(mortal_wounds) is int and mortal_wounds > 0:
            return True
    return False


def effect_with_selected_target(
    effect: RuleEffectSpec,
    *,
    selected_target_unit_instance_id: str,
    clause: RuleClause | None = None,
    normalized_attack_role: str | None = None,
    normalized_weapon_scope: str | None = None,
) -> RuleEffectSpec:
    if clause is not None:
        if type(clause) is not RuleClause or effect not in clause.effects:
            raise GameLifecycleError("Catalog selected-target effect clause is invalid.")
        if not selected_target_effect_clause_is_supported(clause):
            raise GameLifecycleError("Catalog selected-target effect clause is unsupported.")
        if normalized_attack_role is not None or normalized_weapon_scope is not None:
            raise GameLifecycleError(
                "Catalog selected-target effect normalization is already clause-derived."
            )
        uses_unit_context = selected_target_effect_uses_unit_context(
            clause=clause,
            effect=effect,
        )
        if (
            not uses_unit_context
            and not clause_has_immediate_selected_target_effect(clause)
            and effect.kind is not RuleEffectKind.GRANT_ABILITY
        ):
            normalized_attack_role = selected_target_effect_attack_role(
                clause=clause,
                effect=effect,
            )
            normalized_weapon_scope = selected_target_effect_weapon_scope(
                clause=clause,
                effect=effect,
            )
    if normalized_attack_role is not None and normalized_attack_role not in {
        "attacker",
        "target",
    }:
        raise GameLifecycleError("Catalog selected-target normalized attack role is unsupported.")
    if normalized_weapon_scope is not None and normalized_weapon_scope not in {
        "all",
        "melee",
        "ranged",
    }:
        raise GameLifecycleError("Catalog selected-target normalized weapon scope is unsupported.")
    existing_attack_role = parameter_payload(effect.parameters).get("attack_role")
    if (
        normalized_attack_role is not None
        and existing_attack_role is not None
        and existing_attack_role != normalized_attack_role
    ):
        raise GameLifecycleError("Catalog selected-target attack role conflicts with its clause.")
    existing_weapon_scope = parameter_payload(effect.parameters).get("weapon_scope")
    if (
        normalized_weapon_scope is not None
        and existing_weapon_scope is not None
        and existing_weapon_scope != normalized_weapon_scope
    ):
        raise GameLifecycleError("Catalog selected-target weapon scope conflicts with its clause.")
    pairs: list[tuple[str, RuleParameterValue]] = [
        (parameter.key, parameter.value)
        for parameter in effect.parameters
        if parameter.key != "selected_target_unit_instance_id"
        and not (normalized_attack_role is not None and parameter.key == "attack_role")
        and not (normalized_weapon_scope is not None and parameter.key == "weapon_scope")
    ]
    if normalized_attack_role is not None:
        pairs.append(("attack_role", normalized_attack_role))
    if normalized_weapon_scope is not None:
        pairs.append(("weapon_scope", normalized_weapon_scope))
    pairs.append(("selected_target_unit_instance_id", selected_target_unit_instance_id))
    return replace(effect, parameters=parameters_from_pairs(tuple(pairs)))


def selection_source_model_ids(
    *,
    selection_clause: RuleClause,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str | None, ...]:
    if selected_target_selection_clause_binds_source_model(selection_clause):
        return current_model_instance_ids
    return (None,)


def selection_source_model_ids_for_record(
    record: AbilityCatalogRecord,
    unit: UnitInstance,
    selection_clause: RuleClause,
    effect_clauses: tuple[RuleClause, ...],
    current_model_instance_ids: tuple[str, ...],
) -> tuple[str | None, ...]:
    if not selected_target_pair_requires_source_model(
        selection_clause=selection_clause,
        effect_clauses=effect_clauses,
    ):
        return (None,)
    source_model_ids = current_model_instance_ids
    if record.source_kind is AbilitySourceKind.ENHANCEMENT:
        from warhammer40k_core.engine.catalog_source_model_presence import (
            bound_enhancement_bearer_model_ids,
        )

        return bound_enhancement_bearer_model_ids(record, source_model_ids)
    if record.source_kind is not AbilitySourceKind.WARGEAR:
        return source_model_ids
    bearer_ids = frozenset(
        catalog_rule_record_current_wargear_bearer_model_ids(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        )
    )
    return tuple(model_id for model_id in source_model_ids if model_id in bearer_ids)


def selection_weapon_names(selection_clause: RuleClause) -> tuple[str, ...]:
    if selection_clause.trigger is None:
        return ()
    parameters = parameter_payload(selection_clause.trigger.parameters)
    single_name = parameters.get("weapon_name")
    raw_names = parameters.get("weapon_names")
    if single_name is not None and raw_names is not None:
        raise GameLifecycleError("Catalog selected-target weapon selector is ambiguous.")
    if single_name is not None:
        if type(single_name) is not str or not single_name.strip():
            raise GameLifecycleError("Catalog selected-target weapon_name is invalid.")
        return (single_name,)
    if raw_names is None:
        return ()
    if type(raw_names) is not tuple or not raw_names:
        raise GameLifecycleError("Catalog selected-target weapon_names are invalid.")
    if any(type(name) is not str or not name.strip() for name in raw_names):
        raise GameLifecycleError("Catalog selected-target weapon_names are invalid.")
    return tuple(sorted(raw_names))


def has_fight_start_selected_target_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        record_has_supported_fight_start_selected_target_effect(record)
        for index in ability_indexes_by_player_id.values()
        for record in records_for_timing(index, TimingTriggerKind.START_PHASE)
    )


def has_fight_start_selected_target_runtime_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> bool:
    for army in armies:
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog selected-target runtime missing ability index.")
        for unit in army.units:
            current_model_ids = tuple(
                sorted(model.model_instance_id for model in unit.own_models if model.is_alive)
            )
            for record in fight_start_unit_records(
                ability_index=index,
                unit=unit,
                current_model_instance_ids=current_model_ids,
                army=army,
            ):
                clauses = catalog_selected_target_clauses_from_record(record)
                runtime_clause_id = runtime_clause_id_from_record(record)
                for selection_index, selection_clause in enumerate(clauses):
                    effect_clauses = fight_start_selected_target_effect_clauses_after(
                        clauses,
                        selection_index,
                    )
                    if (
                        (
                            runtime_clause_id is None
                            or runtime_clause_id == selection_clause.clause_id
                        )
                        and clause_is_fight_start_selection(selection_clause)
                        and effect_clauses
                        and selection_source_model_ids_for_record(
                            record,
                            unit,
                            selection_clause,
                            effect_clauses,
                            current_model_ids,
                        )
                    ):
                        return True
    return False


def has_post_shoot_hit_target_effect_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> bool:
    return any(
        record_has_supported_post_shoot_selected_target_effect(record)
        for index in ability_indexes_by_player_id.values()
        for record in records_for_timing(
            index,
            TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
        )
    )


def has_post_shoot_hit_target_effect_runtime_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> bool:
    for army in armies:
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog selected-target runtime missing ability index.")
        for unit in army.units:
            # Bundle registration follows the roster. The attack-completion handler
            # authenticates active or rule-retained models at the shooting boundary.
            roster_model_ids = tuple(sorted(unit.own_model_ids()))
            for record in unit_scoped_generic_records_for_timing(
                ability_index=index,
                unit=unit,
                current_model_instance_ids=roster_model_ids,
                trigger_kind=TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_HAS_SHOT,
            ):
                clauses = catalog_selected_target_clauses_from_record(record)
                runtime_clause_id = runtime_clause_id_from_record(record)
                for selection_index, selection_clause in enumerate(clauses):
                    effect_clauses = post_shoot_selected_target_effect_clauses_after(
                        clauses,
                        selection_index,
                    )
                    if (
                        (
                            runtime_clause_id is None
                            or runtime_clause_id == selection_clause.clause_id
                        )
                        and clause_is_post_shoot_hit_target_selection(selection_clause)
                        and effect_clauses
                        and selection_source_model_ids_for_record(
                            record,
                            unit,
                            selection_clause,
                            effect_clauses,
                            roster_model_ids,
                        )
                    ):
                        return True
    return False


def has_post_fight_hit_target_effect_runtime_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> bool:
    for army in armies:
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog selected-target runtime missing ability index.")
        for unit in army.units:
            current_model_ids = tuple(
                sorted(model.model_instance_id for model in unit.own_models if model.is_alive)
            )
            for record in unit_scoped_generic_records_for_timing(
                ability_index=index,
                unit=unit,
                current_model_instance_ids=current_model_ids,
                trigger_kind=TimingTriggerKind.ANY_PHASE,
            ):
                clauses = catalog_selected_target_clauses_from_record(record)
                runtime_clause_id = runtime_clause_id_from_record(record)
                for selection_index, selection_clause in enumerate(clauses):
                    effect_clauses = post_fight_selected_target_effect_clauses_after(
                        clauses,
                        selection_index,
                    )
                    if (
                        (
                            runtime_clause_id is None
                            or runtime_clause_id == selection_clause.clause_id
                        )
                        and clause_is_post_fight_hit_target_selection(selection_clause)
                        and effect_clauses
                        and selection_source_model_ids_for_record(
                            record,
                            unit,
                            selection_clause,
                            effect_clauses,
                            current_model_ids,
                        )
                    ):
                        return True
    return False


def has_shooting_start_selected_target_runtime_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> bool:
    for army in armies:
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog selected-target runtime missing ability index.")
        for unit in army.units:
            current_model_ids = tuple(
                sorted(model.model_instance_id for model in unit.own_models if model.is_alive)
            )
            for record in unit_scoped_generic_records_for_timing(
                ability_index=index,
                unit=unit,
                current_model_instance_ids=current_model_ids,
                trigger_kind=TimingTriggerKind.START_PHASE,
            ):
                clauses = catalog_selected_target_clauses_from_record(record)
                runtime_clause_id = runtime_clause_id_from_record(record)
                for selection_index, selection_clause in enumerate(clauses):
                    effect_clauses = shooting_start_selected_target_effect_clauses_after(
                        clauses,
                        selection_index,
                    )
                    if (
                        (
                            runtime_clause_id is None
                            or runtime_clause_id == selection_clause.clause_id
                        )
                        and clause_is_shooting_start_selection(selection_clause)
                        and effect_clauses
                        and selection_source_model_ids_for_record(
                            record,
                            unit,
                            selection_clause,
                            effect_clauses,
                            current_model_ids,
                        )
                    ):
                        return True
    return False


def has_movement_end_selected_target_runtime_records(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> bool:
    for army in armies:
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog selected-target runtime missing ability index.")
        for unit in army.units:
            current_model_ids = tuple(
                sorted(model.model_instance_id for model in unit.own_models if model.is_alive)
            )
            for record in unit_scoped_generic_records_for_timing(
                ability_index=index,
                unit=unit,
                current_model_instance_ids=current_model_ids,
                trigger_kind=TimingTriggerKind.END_PHASE,
            ):
                clauses = catalog_selected_target_clauses_from_record(record)
                runtime_clause_id = runtime_clause_id_from_record(record)
                for selection_index, selection_clause in enumerate(clauses):
                    effect_clauses = movement_end_selected_target_effect_clauses_after(
                        clauses,
                        selection_index,
                    )
                    if (
                        (
                            runtime_clause_id is None
                            or runtime_clause_id == selection_clause.clause_id
                        )
                        and clause_is_movement_end_selection(selection_clause)
                        and effect_clauses
                        and selection_source_model_ids_for_record(
                            record,
                            unit,
                            selection_clause,
                            effect_clauses,
                            current_model_ids,
                        )
                    ):
                        return True
    return False


def record_has_supported_fight_start_selected_target_effect(
    record: AbilityCatalogRecord,
) -> bool:
    clauses = catalog_selected_target_clauses_from_record(record)
    runtime_clause_id = runtime_clause_id_from_record(record)
    return any(
        (runtime_clause_id is None or runtime_clause_id == clause.clause_id)
        and clause_is_fight_start_selection(clause)
        and bool(fight_start_selected_target_effect_clauses_after(clauses, index))
        for index, clause in enumerate(clauses)
    )


def record_has_supported_post_shoot_selected_target_effect(
    record: AbilityCatalogRecord,
) -> bool:
    clauses = catalog_selected_target_clauses_from_record(record)
    runtime_clause_id = runtime_clause_id_from_record(record)
    return any(
        (runtime_clause_id is None or runtime_clause_id == clause.clause_id)
        and clause_is_post_shoot_hit_target_selection(clause)
        and bool(post_shoot_selected_target_effect_clauses_after(clauses, index))
        for index, clause in enumerate(clauses)
    )


def record_has_supported_post_fight_selected_target_effect(
    record: AbilityCatalogRecord,
) -> bool:
    clauses = catalog_selected_target_clauses_from_record(record)
    runtime_clause_id = runtime_clause_id_from_record(record)
    return any(
        (runtime_clause_id is None or runtime_clause_id == clause.clause_id)
        and clause_is_post_fight_hit_target_selection(clause)
        and bool(post_fight_selected_target_effect_clauses_after(clauses, index))
        for index, clause in enumerate(clauses)
    )


def fight_start_unit_records(
    *,
    ability_index: AbilityCatalogIndex,
    army: ArmyDefinition,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[AbilityCatalogRecord, ...]:
    return (
        *unit_scoped_generic_records_for_timing(
            ability_index=ability_index,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
            trigger_kind=TimingTriggerKind.START_PHASE,
        ),
        *(
            record
            for record in ability_index.records_for(TimingTriggerKind.START_PHASE)
            if fight_start_detachment_source_applies(record=record, army=army, unit=unit)
        ),
    )


def fight_start_detachment_source_applies(
    *, record: AbilityCatalogRecord, army: ArmyDefinition, unit: UnitInstance
) -> bool:
    if (
        record.source_kind is not AbilitySourceKind.DETACHMENT
        or not ability_record_is_active_generic_rule_ir(record)
        or record.definition.timing.phase is not BattlePhase.FIGHT
        or record.detachment_id not in army.detachment_selection.detachment_ids
    ):
        return False
    payload = payload_object(record.definition.replay_payload)
    if "fight_start_source_required_keywords" not in payload:
        return False
    from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords

    required = payload_string_tuple(payload, key="fight_start_source_required_keywords")
    if not required:
        raise GameLifecycleError("Fight-start detachment requires source keyword evidence.")
    return unit_has_required_keywords(
        unit_keywords=unit.keywords,
        name_keywords=unit_datasheet_name_keywords(unit),
        faction_keywords=unit.faction_keywords,
        required_keywords=required,
    )


def unit_scoped_generic_records_for_timing(
    *,
    ability_index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
    trigger_kind: TimingTriggerKind,
) -> tuple[AbilityCatalogRecord, ...]:
    records_by_id: dict[str, AbilityCatalogRecord] = {}
    for timing_kind in (trigger_kind, TimingTriggerKind.ANY_PHASE):
        for record in catalog_rule_unit_scoped_generic_records(
            ability_index=ability_index,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
            trigger_kind=timing_kind,
        ):
            records_by_id.setdefault(record.record_id, record)
    return tuple(sorted(records_by_id.values(), key=lambda record: record.record_id))


def records_for_timing(
    ability_index: AbilityCatalogIndex,
    trigger_kind: TimingTriggerKind,
) -> tuple[AbilityCatalogRecord, ...]:
    records_by_id: dict[str, AbilityCatalogRecord] = {}
    for timing_kind in (trigger_kind, TimingTriggerKind.ANY_PHASE):
        for record in ability_index.records_for(timing_kind):
            if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
                continue
            records_by_id.setdefault(record.record_id, record)
    return tuple(sorted(records_by_id.values(), key=lambda record: record.record_id))


def catalog_selected_target_clauses_from_record(
    record: AbilityCatalogRecord,
) -> tuple[RuleClause, ...]:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog selected-target requires AbilityCatalogRecord.")
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload

    return rule_ir_from_execution_payload(record.definition.replay_payload).clauses


def runtime_clause_id_from_record(record: AbilityCatalogRecord) -> str | None:
    if type(record) is not AbilityCatalogRecord:
        raise GameLifecycleError("Catalog selected-target requires AbilityCatalogRecord.")
    from warhammer40k_core.engine.rule_execution import runtime_clause_id_from_execution_payload

    return runtime_clause_id_from_execution_payload(record.definition.replay_payload)


def army_for_player(
    armies: tuple[ArmyDefinition, ...],
    *,
    player_id: str,
) -> ArmyDefinition:
    requested_id = _validate_identifier("player_id", player_id)
    for army in armies:
        if army.player_id == requested_id:
            return army
    raise GameLifecycleError("Catalog selected-target army is missing.")


def validate_armies(value: object) -> tuple[ArmyDefinition, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Catalog selected-target armies must be a tuple.")
    armies = cast(tuple[object, ...], value)
    validated: list[ArmyDefinition] = []
    for army in armies:
        if type(army) is not ArmyDefinition:
            raise GameLifecycleError("Catalog selected-target armies must contain definitions.")
        validated.append(army)
    return tuple(sorted(validated, key=lambda item: item.player_id))


def validate_ability_indexes(
    value: object,
) -> Mapping[str, AbilityCatalogIndex]:
    if not isinstance(value, Mapping):
        raise GameLifecycleError("Catalog selected-target ability indexes must be a mapping.")
    validated: dict[str, AbilityCatalogIndex] = {}
    value_mapping = cast(Mapping[object, object], value)
    for raw_player_id, raw_index in value_mapping.items():
        player_id = _validate_identifier("player_id", raw_player_id)
        if type(raw_index) is not AbilityCatalogIndex:
            raise GameLifecycleError(
                "Catalog selected-target ability indexes must contain indexes."
            )
        validated[player_id] = raw_index
    return MappingProxyType(validated)


def validate_unit(value: object) -> UnitInstance:
    if type(value) is not UnitInstance:
        raise GameLifecycleError("Catalog selected-target requires UnitInstance.")
    return value


def payload_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise GameLifecycleError("Catalog selected-target payload must be an object.")
    return cast(dict[str, object], value)


def payload_string(payload: Mapping[str, object], *, key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Catalog selected-target payload {key} must be a string.")
    return _validate_identifier(key, value)


def payload_int(payload: Mapping[str, object], *, key: str) -> int:
    value = payload.get(key)
    if type(value) is not int:
        raise GameLifecycleError(f"Catalog selected-target payload {key} must be an int.")
    return value


def payload_string_tuple(payload: Mapping[str, object], *, key: str) -> tuple[str, ...]:
    value = payload.get(key)
    if not isinstance(value, list):
        raise GameLifecycleError(f"Catalog selected-target payload {key} must be a list.")
    values: list[str] = []
    for item in cast(list[object], value):
        if type(item) is not str:
            raise GameLifecycleError(f"Catalog selected-target payload {key} must be strings.")
        values.append(_validate_identifier(key, item))
    return tuple(sorted(values))


def payload_effect_records(payload: Mapping[str, object]) -> tuple[dict[str, object], ...]:
    value = payload.get("generic_rule_effect_records")
    if not isinstance(value, list):
        raise GameLifecycleError("Catalog selected-target effect records must be a list.")
    records: list[dict[str, object]] = []
    for item in cast(list[object], value):
        if not isinstance(item, dict):
            raise GameLifecycleError("Catalog selected-target effect record must be an object.")
        records.append(cast(dict[str, object], item))
    return tuple(records)


def selected_payload(payload: Mapping[str, object]) -> dict[str, object]:
    selected = payload.get("selected_catalog_target_effect")
    if not isinstance(selected, dict):
        raise GameLifecycleError("Catalog selected-target selected payload must be an object.")
    return cast(dict[str, object], selected)


def validate_effect_record_tuple(value: object) -> tuple[dict[str, JsonValue], ...]:
    if type(value) is not tuple:
        raise GameLifecycleError("Catalog selected-target effect records must be a tuple.")
    records: list[dict[str, JsonValue]] = []
    for item in cast(tuple[object, ...], value):
        if not isinstance(item, dict):
            raise GameLifecycleError("Catalog selected-target effect record must be an object.")
        record = cast(dict[str, object], item)
        records.append(cast(dict[str, JsonValue], validate_json_value(record)))
    return tuple(records)


def validate_identifier_tuple(field_name: str, values: object) -> tuple[str, ...]:
    if type(values) is not tuple:
        raise GameLifecycleError(f"{field_name} must be a tuple.")
    return tuple(
        sorted(_validate_identifier(field_name, item) for item in cast(tuple[object, ...], values))
    )


def unit_statuses(state: GameState, unit_instance_id: str) -> list[str]:
    if unit_instance_id in state.battle_shocked_unit_ids:
        return ["battle_shocked"]
    return []


def active_player_id(state: GameState) -> str:
    if state.active_player_id is None:
        raise GameLifecycleError("Catalog selected-target requires active_player_id.")
    return _validate_identifier("active_player_id", state.active_player_id)


def battle_phase_kind(phase: BattlePhase) -> BattlePhaseKind:
    if phase is BattlePhase.MOVEMENT:
        return BattlePhaseKind.MOVEMENT
    if phase is BattlePhase.FIGHT:
        return BattlePhaseKind.FIGHT
    if phase is BattlePhase.SHOOTING:
        return BattlePhaseKind.SHOOTING
    raise GameLifecycleError("Catalog selected-target phase is unsupported.")


def selected_target_effect_expiration(
    *,
    state: GameState,
    phase: BattlePhase,
    clause: RuleClause,
    context: RuleDurationExecutionContext,
) -> EffectExpiration:
    duration = clause.duration
    if duration is None:
        return EffectExpiration.end_phase(
            battle_round=state.battle_round,
            phase=battle_phase_kind(phase),
            player_id=active_player_id(state),
        )
    if duration.kind is RuleDurationKind.PERMANENT:
        return EffectExpiration.end_of_battle()
    if duration.kind is not RuleDurationKind.UNTIL_TIMING_ENDPOINT:
        raise GameLifecycleError("Catalog selected-target effect duration is unsupported.")
    duration_parameters = parameter_payload(duration.parameters)
    endpoint = duration_parameters.get("endpoint")
    if duration_parameters.get("relative") == "next":
        from warhammer40k_core.engine.rule_duration_execution import expiration_for_duration

        expiration = expiration_for_duration(duration=duration, context=context)
        if expiration is None:
            raise GameLifecycleError(
                "Catalog selected-target relative duration requires an expiration."
            )
        return expiration
    if (
        endpoint == "turn"
        and duration_parameters.get("boundary") == "start"
        and duration_parameters.get("owner") == "source_player"
        and duration_parameters.get("battle_round_offset") == 1
    ):
        return EffectExpiration.start_turn(
            battle_round=state.battle_round + 1,
            player_id=active_player_id(state),
        )
    if (
        endpoint == "phase"
        and duration_parameters.get("boundary") == "start"
        and duration_parameters.get("owner") == "source_player"
        and duration_parameters.get("battle_round_offset") == 1
        and duration_parameters.get("phase") == BattlePhase.COMMAND.value
    ):
        return EffectExpiration.start_phase(
            battle_round=state.battle_round + 1,
            phase=BattlePhaseKind.COMMAND,
            player_id=active_player_id(state),
        )
    if endpoint == "phase":
        return EffectExpiration.end_phase(
            battle_round=state.battle_round,
            phase=battle_phase_kind(phase),
            player_id=active_player_id(state),
        )
    if endpoint == "turn":
        return EffectExpiration.end_turn(
            battle_round=state.battle_round,
            player_id=active_player_id(state),
        )
    if endpoint == "battle_round":
        return EffectExpiration.end_battle_round(battle_round=state.battle_round)
    if endpoint == "battle":
        return EffectExpiration.end_of_battle()
    raise GameLifecycleError("Catalog selected-target timing endpoint is unsupported.")


def timing_window_id(phase: BattlePhase) -> str:
    if phase is BattlePhase.MOVEMENT:
        return "movement_phase_end"
    if phase is BattlePhase.FIGHT:
        return "fight_phase_start"
    if phase is BattlePhase.SHOOTING:
        return "attack_sequence_completed"
    raise GameLifecycleError("Catalog selected-target phase is unsupported.")
