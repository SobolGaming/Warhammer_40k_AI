from __future__ import annotations

from collections.abc import Callable

from warhammer40k_core.core.keyword_membership import keyword_inventory_contains
from warhammer40k_core.engine.ability_presence import (
    AbilityPresence,
    AbilitySpatialRelationship,
    ability_presence,
    ability_spatial_relationship,
    ability_spatial_relationship_from_presence,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_target_resolution import (
    canonical_keyword,
    unit_has_required_keywords,
)
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    rules_unit_view_by_id,
    rules_unit_views_for_state,
)
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.volume import Model as GeometryModel
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleParameterValue,
    RuleTargetKind,
    parameter_payload,
)

AURA_ALLEGIANCE_ANY = "any"
AURA_ALLEGIANCE_ENEMY = "enemy"
AURA_ALLEGIANCE_FRIENDLY = "friendly"
AURA_ANCHOR_MODEL = "model"
AURA_ANCHOR_UNIT = "unit"


def aura_affected_unit_ids(
    *,
    clause: RuleClause,
    state: GameState,
    source_unit_instance_id: str,
    source_model_instance_id: str | None,
    target_unit_instance_id: str | None = None,
) -> tuple[str, ...]:
    """Resolve aura recipients, with an explicit recipient for a contextual unit target."""
    if type(clause) is not RuleClause:
        raise GameLifecycleError("Aura evaluation requires RuleClause.")
    if type(state) is not GameState:
        raise GameLifecycleError("Aura evaluation requires GameState.")
    if state.battlefield_state is None:
        raise GameLifecycleError("Aura evaluation requires battlefield_state.")
    source_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source_unit_instance_id,
    )
    target_rules_units = (
        rules_unit_views_for_state(state=state)
        if target_unit_instance_id is None
        else (rules_unit_view_by_id(state=state, unit_instance_id=target_unit_instance_id),)
    )
    return _aura_affected_unit_ids(
        clause=clause,
        source_rules_unit=source_rules_unit,
        source_model_instance_id=source_model_instance_id,
        target_rules_units=target_rules_units,
        bound_target=target_unit_instance_id is not None,
        presence=lambda unit: ability_presence(state=state, rules_unit=unit),
        spatial_relationship=lambda source, target, bearer: ability_spatial_relationship(
            state=state,
            source=source,
            target=target,
            source_model_instance_id=bearer,
        ),
        geometries=lambda unit: _present_rules_unit_geometries(state=state, rules_unit=unit),
    )


def aura_affected_unit_ids_from_facts(
    *,
    clause: RuleClause,
    source_rules_unit: RulesUnitView,
    source_model_instance_id: str | None,
    target_rules_units: tuple[RulesUnitView, ...],
    bound_target: bool,
    presence: Callable[[RulesUnitView], AbilityPresence],
    geometries: Callable[[RulesUnitView], tuple[GeometryModel, ...]],
) -> tuple[str, ...]:
    """Resolve historical Aura recipients from reconstructed battlefield facts."""

    def spatial_relationship(
        source: RulesUnitView, target: RulesUnitView, bearer: str | None
    ) -> AbilitySpatialRelationship:
        if bearer is not None:
            source.component_unit_for_model(bearer)
        return ability_spatial_relationship_from_presence(
            source_presence=presence(source),
            target_presence=presence(target),
            source_model_instance_id=bearer,
        )

    return _aura_affected_unit_ids(
        clause=clause,
        source_rules_unit=source_rules_unit,
        source_model_instance_id=source_model_instance_id,
        target_rules_units=target_rules_units,
        bound_target=bound_target,
        presence=presence,
        spatial_relationship=spatial_relationship,
        geometries=geometries,
    )


def _aura_affected_unit_ids(
    *,
    clause: RuleClause,
    source_rules_unit: RulesUnitView,
    source_model_instance_id: str | None,
    target_rules_units: tuple[RulesUnitView, ...],
    bound_target: bool,
    presence: Callable[[RulesUnitView], AbilityPresence],
    spatial_relationship: Callable[
        [RulesUnitView, RulesUnitView, str | None], AbilitySpatialRelationship
    ],
    geometries: Callable[[RulesUnitView], tuple[GeometryModel, ...]],
) -> tuple[str, ...]:
    distance_parameters = _aura_distance_parameters(clause)
    anchor_kind = _aura_anchor_kind(distance_parameters)
    source_geometries = _aura_source_geometries(
        source_geometries=geometries(source_rules_unit),
        source_model_instance_id=source_model_instance_id,
        anchor_kind=anchor_kind,
        source_presence=lambda: presence(source_rules_unit),
    )
    distance_inches = _aura_distance_inches(distance_parameters)
    target = clause.target
    if target is None or (
        target.kind is not RuleTargetKind.AURA_UNITS
        and (target.kind is not RuleTargetKind.FRIENDLY_UNIT or not bound_target)
    ):
        raise GameLifecycleError(
            "Aura clause requires an aura_units or bound friendly_unit target."
        )
    target_parameters = parameter_payload(target.parameters)
    allegiance = _aura_allegiance(target_parameters)
    required_keywords = _required_keywords(clause.conditions)
    if target.kind is RuleTargetKind.FRIENDLY_UNIT:
        _validate_contextual_friendly_aura(
            clause=clause,
            target_parameters=target_parameters,
            distance_parameters=distance_parameters,
            distance_inches=distance_inches,
            required_keywords=required_keywords,
        )
    excluded_keywords = _excluded_keywords(clause.conditions)
    include_source_unit = _aura_includes_source_unit(target_parameters)
    bearer = source_model_instance_id if anchor_kind == AURA_ANCHOR_MODEL else None
    affected: list[str] = []
    for target_rules_unit in target_rules_units:
        if (
            target_rules_unit.unit_instance_id == source_rules_unit.unit_instance_id
            and not include_source_unit
        ):
            continue
        if (
            allegiance == AURA_ALLEGIANCE_FRIENDLY
            and target_rules_unit.owner_player_id != source_rules_unit.owner_player_id
        ):
            continue
        if (
            allegiance == AURA_ALLEGIANCE_ENEMY
            and target_rules_unit.owner_player_id == source_rules_unit.owner_player_id
        ):
            continue
        if required_keywords and not unit_has_required_keywords(
            unit_keywords=target_rules_unit.keywords,
            name_keywords=target_rules_unit.datasheet_name_keywords,
            faction_keywords=target_rules_unit.faction_keywords,
            required_keywords=required_keywords,
        ):
            continue
        if _rules_unit_has_excluded_keyword(
            rules_unit=target_rules_unit,
            excluded_keywords=excluded_keywords,
        ):
            continue
        relationship = spatial_relationship(source_rules_unit, target_rules_unit, bearer)
        if relationship is AbilitySpatialRelationship.OWN_ABILITY:
            affected.append(target_rules_unit.unit_instance_id)
            continue
        if relationship is not AbilitySpatialRelationship.BATTLEFIELD:
            continue
        target_geometries = geometries(target_rules_unit)
        if target_geometries and _unit_within_aura(
            source_geometries=source_geometries,
            target_geometries=target_geometries,
            distance_inches=distance_inches,
        ):
            affected.append(target_rules_unit.unit_instance_id)
    return tuple(sorted(affected))


def _validate_contextual_friendly_aura(
    *,
    clause: RuleClause,
    target_parameters: dict[str, RuleParameterValue],
    distance_parameters: dict[str, RuleParameterValue],
    distance_inches: float,
    required_keywords: tuple[str, ...],
) -> None:
    if target_parameters.get("allegiance") != AURA_ALLEGIANCE_FRIENDLY:
        raise GameLifecycleError("Contextual aura requires friendly allegiance.")
    if (
        clause.trigger is not None
        or clause.duration is not None
        or any(
            condition.kind
            not in {RuleConditionKind.KEYWORD_GATE, RuleConditionKind.DISTANCE_PREDICATE}
            for condition in clause.conditions
        )
    ):
        raise GameLifecycleError("Contextual aura contains an unsupported window or condition.")
    if (
        distance_parameters.keys()
        != {
            "distance_inches",
            "negated",
            "object_kind",
            "object_reference",
            "predicate",
            "qualifier",
            "range_kind",
        }
        or distance_parameters["object_reference"] != "this"
        or distance_parameters["object_kind"] not in {"model", "unit"}
        or distance_parameters["predicate"] != "within"
        or distance_parameters.get("range_kind") != "numeric_range"
        or distance_parameters.get("negated") is not False
        or distance_parameters.get("qualifier") is not None
        or distance_inches <= 0
    ):
        raise GameLifecycleError("Contextual aura requires a positive, unqualified within range.")
    sequence = target_parameters.get("required_keyword_sequence")
    keyword_gates = (
        parameter_payload(condition.parameters)
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.KEYWORD_GATE
    )
    if (
        target_parameters.keys() != {"allegiance", "required_keyword_sequence"}
        or type(sequence) is not tuple
        or not sequence
        or set(sequence) != set(required_keywords)
        or any(
            parameters.keys() != {"required_keyword"}
            or not isinstance(keyword := parameters["required_keyword"], str)
            or not keyword.strip()
            for parameters in keyword_gates
        )
    ):
        raise GameLifecycleError("Contextual aura requires matching target and condition keywords.")


def _aura_source_geometries(
    *,
    source_geometries: tuple[GeometryModel, ...],
    source_model_instance_id: str | None,
    anchor_kind: str,
    source_presence: Callable[[], AbilityPresence],
) -> tuple[GeometryModel, ...]:
    if anchor_kind == AURA_ANCHOR_UNIT:
        return source_geometries
    if anchor_kind != AURA_ANCHOR_MODEL:
        raise GameLifecycleError("Aura anchor kind is unsupported.")
    if source_model_instance_id is None:
        raise GameLifecycleError("Aura this_model anchor requires source_model_instance_id.")
    presence = source_presence()
    if source_model_instance_id not in presence.active_model_ids:
        raise GameLifecycleError("Aura source model must have active ability presence.")
    # Attack-scoped sources keep their attached unit's ability after ordinary
    # removal, without supplying a model position for another unit's aura range.
    if source_model_instance_id not in presence.battlefield_model_ids:
        return ()
    if not source_geometries:
        return ()
    matching_geometries = tuple(
        geometry for geometry in source_geometries if geometry.model_id == source_model_instance_id
    )
    if len(matching_geometries) != 1:
        raise GameLifecycleError("Aura source model must have exactly one battlefield placement.")
    return matching_geometries


def _present_rules_unit_geometries(
    *,
    state: GameState,
    rules_unit: RulesUnitView,
) -> tuple[GeometryModel, ...]:
    return present_geometry_models_for_rules_unit(
        state=state, unit_instance_id=rules_unit.unit_instance_id
    )


def _unit_within_aura(
    *,
    source_geometries: tuple[GeometryModel, ...],
    target_geometries: tuple[GeometryModel, ...],
    distance_inches: float,
) -> bool:
    return any(
        DistanceMeasurementContext.from_models(
            source_geometry, target_geometry
        ).closest_distance_inches()
        <= distance_inches
        for source_geometry in source_geometries
        for target_geometry in target_geometries
    )


def _aura_distance_parameters(clause: RuleClause) -> dict[str, RuleParameterValue]:
    distance_conditions = tuple(
        condition
        for condition in clause.conditions
        if condition.kind is RuleConditionKind.DISTANCE_PREDICATE
    )
    if len(distance_conditions) != 1:
        raise GameLifecycleError("Aura clause requires exactly one distance predicate.")
    return parameter_payload(distance_conditions[0].parameters)


def _aura_distance_inches(parameters: dict[str, RuleParameterValue]) -> float:
    distance = parameters.get("distance_inches")
    if isinstance(distance, int | float) and type(distance) is not bool:
        return float(distance)
    raise GameLifecycleError("Aura clause requires a structured distance predicate.")


def _aura_anchor_kind(parameters: dict[str, RuleParameterValue]) -> str:
    object_reference = parameters.get("object_reference")
    if type(object_reference) is not str or not object_reference.strip():
        raise GameLifecycleError("Aura distance predicate requires object_reference.")
    if object_reference == "this_model":
        return AURA_ANCHOR_MODEL
    if object_reference in {"this_unit", "unit"}:
        return AURA_ANCHOR_UNIT
    if object_reference == "this":
        object_kind = parameters.get("object_kind")
        if object_kind == "model":
            return AURA_ANCHOR_MODEL
        if object_kind == "unit":
            return AURA_ANCHOR_UNIT
        raise GameLifecycleError("Aura 'this' reference requires model or unit object_kind.")
    raise GameLifecycleError("Aura distance predicate object_reference is unsupported.")


def _aura_allegiance(parameters: dict[str, RuleParameterValue]) -> str:
    allegiance = parameters.get("allegiance")
    if type(allegiance) is not str:
        raise GameLifecycleError("Aura target requires structured allegiance.")
    if allegiance not in {
        AURA_ALLEGIANCE_ANY,
        AURA_ALLEGIANCE_ENEMY,
        AURA_ALLEGIANCE_FRIENDLY,
    }:
        raise GameLifecycleError("Aura target allegiance is unsupported.")
    return allegiance


def _aura_includes_source_unit(parameters: dict[str, RuleParameterValue]) -> bool:
    value = parameters.get("include_source_unit", True)
    if type(value) is not bool:
        raise GameLifecycleError("Aura include_source_unit must be a boolean.")
    return value


def _required_keywords(conditions: tuple[RuleCondition, ...]) -> tuple[str, ...]:
    return _condition_keywords(
        conditions,
        parameter_keys=(
            "required_keyword",
            "required_keyword_sequence",
            "required_faction_keyword_sequence",
        ),
    )


def _excluded_keywords(conditions: tuple[RuleCondition, ...]) -> tuple[str, ...]:
    return _condition_keywords(
        conditions,
        parameter_keys=(
            "excluded_keyword",
            "excluded_keyword_sequence",
            "excluded_keywords",
            "excluded_keyword_any",
        ),
    )


def _condition_keywords(
    conditions: tuple[RuleCondition, ...],
    *,
    parameter_keys: tuple[str, ...],
) -> tuple[str, ...]:
    keywords: set[str] = set()
    for condition in conditions:
        if condition.kind is not RuleConditionKind.KEYWORD_GATE:
            continue
        parameters = parameter_payload(condition.parameters)
        for key in parameter_keys:
            value = parameters.get(key)
            if value is None:
                continue
            if type(value) is str:
                keywords.add(value)
                continue
            if not isinstance(value, tuple) or not value:
                raise GameLifecycleError(f"Aura keyword gate {key} must be a keyword sequence.")
            if any(type(keyword) is not str or not keyword.strip() for keyword in value):
                raise GameLifecycleError(f"Aura keyword gate {key} contains an invalid keyword.")
            keywords.update(value)
    return tuple(sorted(keywords))


def _rules_unit_has_excluded_keyword(
    *,
    rules_unit: RulesUnitView,
    excluded_keywords: tuple[str, ...],
) -> bool:
    return any(
        keyword_inventory_contains(
            keywords=(*rules_unit.keywords, *rules_unit.faction_keywords),
            keyword=keyword,
            name_keywords=rules_unit.datasheet_name_keywords,
            ordinary_keywords=rules_unit.faction_keywords,
            normalizer=canonical_keyword,
        )
        for keyword in excluded_keywords
    )
