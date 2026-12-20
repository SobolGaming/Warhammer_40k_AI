from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.attributes import (
    Characteristic,
    CharacteristicValue,
    CharacteristicValueKind,
)
from warhammer40k_core.core.modifiers import (
    Modifier,
    ModifierStack,
    resolve_characteristic_value,
    resolve_distance_deltas,
)
from warhammer40k_core.core.random_profile_values import (
    ProfileCharacteristicValue,
    RandomProfileValue,
    resolved_profile_characteristic,
)
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.unit_factory import ModelInstance
from warhammer40k_core.rules.rule_ir import RuleEffectKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.runtime_modifiers import MovementBudgetModifierBinding


@dataclass(frozen=True, slots=True)
class MovementBudgetModifierContext:
    state: GameState
    unit_instance_id: str
    model_instance_id: str
    movement: ProfileCharacteristicValue

    def __post_init__(self) -> None:
        from warhammer40k_core.engine.game_state import GameState

        if type(self.state) is not GameState:
            raise GameLifecycleError("Movement budget modifier state must be GameState.")
        object.__setattr__(
            self,
            "unit_instance_id",
            _validate_identifier("unit_instance_id", self.unit_instance_id),
        )
        object.__setattr__(
            self,
            "model_instance_id",
            _validate_identifier("model_instance_id", self.model_instance_id),
        )
        if (
            type(self.movement) not in {CharacteristicValue, RandomProfileValue}
            or self.movement.characteristic is not Characteristic.MOVEMENT
        ):
            raise GameLifecycleError("Movement modifiers require a typed Movement characteristic.")


def model_movement_characteristic(model: ModelInstance) -> ProfileCharacteristicValue:
    if type(model) is not ModelInstance:
        raise GameLifecycleError("Movement model must be a ModelInstance.")
    for value in model.characteristics:
        if value.characteristic is Characteristic.MOVEMENT:
            return value
    raise GameLifecycleError("Normal Move requires a Movement characteristic.")


@dataclass(frozen=True, slots=True)
class MovementBudgetModifierApplication:
    modifier_id: str
    source_id: str | None
    before_inches: float
    after_inches: float

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "modifier_id",
            _validate_identifier("movement modifier application modifier_id", self.modifier_id),
        )
        object.__setattr__(
            self,
            "source_id",
            _validate_optional_identifier(
                "movement modifier application source_id",
                self.source_id,
            ),
        )
        object.__setattr__(
            self,
            "before_inches",
            _validate_finite_float("before_inches", self.before_inches),
        )
        object.__setattr__(
            self,
            "after_inches",
            _validate_finite_float("after_inches", self.after_inches),
        )


def movement_budget_modifier_trace(
    *,
    context: MovementBudgetModifierContext,
    bindings: tuple[MovementBudgetModifierBinding, ...],
) -> tuple[float, tuple[MovementBudgetModifierApplication, ...]]:
    if type(context) is not MovementBudgetModifierContext:
        raise GameLifecycleError("Movement budget modifiers require a context.")
    from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
    from warhammer40k_core.engine.movement_modifier_evaluation import (
        movement_evaluation_ignored_ids,
    )

    operations = movement_characteristic_operations(context, bindings=bindings)
    ignored_ids = frozenset(
        movement_evaluation_ignored_ids(
            state=context.state,
            unit_instance_id=context.unit_instance_id,
            model_instance_id=context.model_instance_id,
            kind=ModifierIgnoreKind.MOVEMENT_CHARACTERISTIC,
            modifiers=operations,
        )
    )
    return _resolve_movement(context, operations=operations, ignored_ids=ignored_ids)


def generic_rule_movement_modifier_trace(
    context: MovementBudgetModifierContext,
    *,
    ignored_modifier_ids: frozenset[str] = frozenset(),
) -> tuple[float, tuple[MovementBudgetModifierApplication, ...]]:
    if type(context) is not MovementBudgetModifierContext:
        raise GameLifecycleError("Generic movement hooks require MovementBudgetModifierContext.")
    if type(ignored_modifier_ids) is not frozenset or any(
        type(modifier_id) is not str or not modifier_id for modifier_id in ignored_modifier_ids
    ):
        raise GameLifecycleError("Generic movement ignored modifier IDs must be a frozenset.")
    return _resolve_movement(
        context,
        operations=movement_characteristic_operations(context, bindings=()),
        ignored_ids=ignored_modifier_ids,
    )


def movement_characteristic_operations(
    context: MovementBudgetModifierContext,
    *,
    bindings: tuple[MovementBudgetModifierBinding, ...],
) -> tuple[Modifier, ...]:
    """The unfiltered source inventory; move-distance deltas are not M modifiers."""
    from warhammer40k_core.engine.generic_rule_attack_hooks import (
        generic_rule_characteristic_operations,
    )
    from warhammer40k_core.engine.runtime_characteristic_modifiers import bind_characteristic_terms

    profile = resolved_profile_characteristic(context.movement)
    operations = list(
        context.movement.modifiers
        if isinstance(context.movement, RandomProfileValue)
        else profile.modifier_trace.modifiers
        if profile.modifier_trace is not None
        else ()
    )
    for binding in bindings:
        operations.extend(
            bind_characteristic_terms(
                modifier_id=binding.modifier_id,
                source_id=binding.source_id,
                characteristic=Characteristic.MOVEMENT,
                terms=binding.handler(context),
            )
        )
    operations.extend(
        generic_rule_characteristic_operations(
            state=context.state,
            unit_instance_id=context.unit_instance_id,
            characteristic=Characteristic.MOVEMENT,
            model_instance_id=context.model_instance_id,
        )
    )
    return tuple(operations)


def _resolve_movement(
    context: MovementBudgetModifierContext,
    *,
    operations: tuple[Modifier, ...],
    ignored_ids: frozenset[str],
) -> tuple[float, tuple[MovementBudgetModifierApplication, ...]]:
    modifiers = tuple(
        modifier for modifier in operations if modifier.modifier_id not in ignored_ids
    )
    profile = resolved_profile_characteristic(context.movement)
    recoverable_source = (
        isinstance(context.movement, RandomProfileValue) or profile.modifier_trace is not None
    )
    source = (
        profile.modifier_trace.source_value
        if profile.modifier_trace is not None
        else context.movement.raw
        if isinstance(context.movement, RandomProfileValue)
        else profile.final
    )
    evaluate_source = recoverable_source or (
        profile.is_numeric and profile.value_kind is not CharacteristicValueKind.REPLACEMENT_ZERO
    )
    resolved = resolve_characteristic_value(
        CharacteristicValue.from_raw(Characteristic.MOVEMENT, source)
        if evaluate_source
        else profile,
        modifiers,
        target_id=context.model_instance_id,
    )
    applications: list[MovementBudgetModifierApplication] = []
    if evaluate_source:
        stack = ModifierStack(
            characteristic=Characteristic.MOVEMENT,
            raw_value=source,
            modifiers=tuple(modifiers),
            target_id=context.model_instance_id,
        )
        if resolved.is_numeric:
            for step in stack.arithmetic_steps():
                if step.before != step.after:
                    applications.append(
                        MovementBudgetModifierApplication(
                            modifier_id=step.modifier.modifier_id,
                            source_id=step.modifier.source_id,
                            before_inches=float(step.before),
                            after_inches=float(step.after),
                        )
                    )
        else:
            replacement = stack.applicable_modifiers()[0]
            applications.append(
                MovementBudgetModifierApplication(
                    modifier_id=replacement.modifier_id,
                    source_id=replacement.source_id,
                    before_inches=float(context.movement.final),
                    after_inches=0.0,
                )
            )
    if not resolved.is_numeric or resolved.value_kind is CharacteristicValueKind.REPLACEMENT_ZERO:
        return float(resolved.final), tuple(applications)
    final, distance_applications = move_distance_modifier_trace(
        state=context.state,
        unit_instance_id=context.unit_instance_id,
        starting_inches=float(resolved.final),
        ignored_ids=ignored_ids,
    )
    return final, (*applications, *distance_applications)


def move_distance_modifier_trace(
    *,
    state: GameState,
    unit_instance_id: str,
    starting_inches: float,
    ignored_ids: frozenset[str] = frozenset(),
) -> tuple[float, tuple[MovementBudgetModifierApplication, ...]]:
    """Apply subsequent move-distance effects without changing a characteristic or roll."""
    rows = move_distance_modifiers(
        state=state, unit_instance_id=unit_instance_id, ignored_ids=ignored_ids
    )
    sources = {row.modifier_id: row.source_id for row in rows}
    final, steps = resolve_distance_deltas(
        starting_inches, tuple((row.modifier_id, row.delta_inches) for row in rows)
    )
    return final, tuple(
        MovementBudgetModifierApplication(
            modifier_id=modifier_id,
            source_id=sources[modifier_id],
            before_inches=before,
            after_inches=after,
        )
        for modifier_id, before, after in steps
    )


@dataclass(frozen=True, slots=True)
class MoveDistanceModifier:
    modifier_id: str
    source_id: str
    delta_inches: float

    def __post_init__(self) -> None:
        _validate_identifier("move-distance modifier_id", self.modifier_id)
        _validate_identifier("move-distance source_id", self.source_id)
        _validate_finite_float("move-distance delta_inches", self.delta_inches)


def move_distance_modifiers(
    *, state: GameState, unit_instance_id: str, ignored_ids: frozenset[str] = frozenset()
) -> tuple[MoveDistanceModifier, ...]:
    from warhammer40k_core.engine.generic_rule_attack_hooks import (
        generic_rule_matching_unit_effects,
        generic_rule_modifier_source_id,
    )

    return tuple(
        MoveDistanceModifier(
            effect.persisting_effect.effect_id,
            generic_rule_modifier_source_id(effect),
            _required_numeric_parameter(effect.parameters, key="delta"),
        )
        for effect in generic_rule_matching_unit_effects(
            state=state,
            unit_instance_id=unit_instance_id,
            effect_kind=RuleEffectKind.MODIFY_MOVE_DISTANCE,
        )
        if effect.persisting_effect.effect_id not in ignored_ids
        and effect.parameters.get("operation") != "set_maximum"
    )


def rule_move_distance_maxima(
    *, state: GameState, unit_instance_id: str, move_kind: str
) -> tuple[float, ...]:
    from warhammer40k_core.engine.catalog_conditional_leader_queries import (
        conditional_leading_source_applies,
    )
    from warhammer40k_core.engine.generic_rule_attack_hooks import (
        generic_rule_matching_unit_effects,
    )

    return tuple(
        _required_numeric_parameter(effect.parameters, key="distance_inches")
        for effect in generic_rule_matching_unit_effects(
            state=state,
            unit_instance_id=unit_instance_id,
            effect_kind=RuleEffectKind.MODIFY_MOVE_DISTANCE,
        )
        if effect.parameters.get("operation") == "set_maximum"
        and effect.parameters.get("move_kind") == move_kind
        and (
            "requires_leading" not in effect.parameters
            or (
                effect.parameters["requires_leading"] is True
                and conditional_leading_source_applies(
                    state=state,
                    effect=effect.persisting_effect,
                    rules_unit_instance_id=unit_instance_id,
                )
            )
        )
        and _move_maximum_applies(state, unit_instance_id, move_kind, effect.parameters)
    )


def _move_maximum_applies(
    state: GameState, uid: str, move_kind: str, parameters: dict[str, JsonValue]
) -> bool:
    if "requires_end_engaged" not in parameters:
        return True
    if parameters["requires_end_engaged"] is not True or move_kind != "consolidate":
        raise GameLifecycleError("End-engaged distance requires a Consolidation move.")
    from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
    from warhammer40k_core.engine.fight_movement_mode_authority import legal_consolidation_modes
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

    # Ongoing and engaging modes require engagement on the validated path's
    # final placement. Objective consolidation expressly prohibits it.
    modes = legal_consolidation_modes(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        unit_instance_id=rules_unit_view_by_id(state=state, unit_instance_id=uid).unit_instance_id,
        objective_markers=(),
        state=state,
    )
    return bool(modes)


def _validate_finite_float(field_name: str, value: object) -> float:
    if type(value) not in {int, float}:
        raise GameLifecycleError(f"{field_name} must be numeric.")
    numeric = float(cast(int | float, value))
    if not isfinite(numeric):
        raise GameLifecycleError(f"{field_name} must be finite.")
    return numeric


def _required_numeric_parameter(parameters: dict[str, JsonValue], *, key: str) -> float:
    value = parameters.get(key)
    if type(value) not in {int, float}:
        raise GameLifecycleError(f"Generic RuleIR parameter {key} must be numeric.")
    return float(cast(int | float, value))


_validate_identifier = IdentifierValidator(GameLifecycleError)


def _validate_optional_identifier(field_name: str, value: object | None) -> str | None:
    return None if value is None else _validate_identifier(field_name, value)
