from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState
    from warhammer40k_core.engine.stratagem_cost_modifiers import (
        StratagemCostModifierContext,
        StratagemCostModifierRegistry,
    )
    from warhammer40k_core.engine.stratagems import (
        StratagemDefinition,
        StratagemEligibilityContext,
        StratagemTargetBinding,
        StratagemUseRecord,
    )


PHASE_USE_EXCEPTION_PAYLOAD_KEY = "stratagem_phase_use_exception"
PHASE_PER_UNIT_FREQUENCY_SCOPE = "phase_per_unit"
PHASE_USE_EXCEPTION_FREQUENCY_VIOLATION = "source_ability_once_per_phase_per_unit"


@dataclass(frozen=True, slots=True)
class StratagemPhaseUseException:
    source_ability_id: str
    source_id: str
    eligible_datasheet_ids: tuple[str, ...]
    frequency_scope: str = PHASE_PER_UNIT_FREQUENCY_SCOPE
    bypass_same_stratagem_per_phase: bool = True
    does_not_block_other_units: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "source_ability_id",
            _validate_identifier("source_ability_id", self.source_ability_id),
        )
        object.__setattr__(self, "source_id", _validate_identifier("source_id", self.source_id))
        object.__setattr__(
            self,
            "eligible_datasheet_ids",
            _validate_identifier_tuple("eligible_datasheet_ids", self.eligible_datasheet_ids),
        )
        if not self.eligible_datasheet_ids:
            raise GameLifecycleError(
                "Stratagem phase-use exception requires eligible datasheet IDs."
            )
        if self.frequency_scope != PHASE_PER_UNIT_FREQUENCY_SCOPE:
            raise GameLifecycleError(
                "Stratagem phase-use exception frequency scope is unsupported."
            )
        if self.bypass_same_stratagem_per_phase is not True:
            raise GameLifecycleError(
                "Stratagem phase-use exception must bypass the same-phase restriction."
            )
        if self.does_not_block_other_units is not True:
            raise GameLifecycleError(
                "Stratagem phase-use exception must not block uses on other units."
            )

    def to_payload(self) -> JsonValue:
        return validate_json_value(
            {
                "source_ability_id": self.source_ability_id,
                "source_id": self.source_id,
                "eligible_datasheet_ids": list(self.eligible_datasheet_ids),
                "frequency_scope": self.frequency_scope,
                "bypass_same_stratagem_per_phase": self.bypass_same_stratagem_per_phase,
                "does_not_block_other_units": self.does_not_block_other_units,
            }
        )

    @classmethod
    def from_payload(cls, payload: JsonValue) -> StratagemPhaseUseException:
        if not isinstance(payload, dict):
            raise GameLifecycleError("Stratagem phase-use exception payload must be an object.")
        source_ability_id = payload.get("source_ability_id")
        source_id = payload.get("source_id")
        eligible_datasheet_ids = payload.get("eligible_datasheet_ids")
        frequency_scope = payload.get("frequency_scope")
        bypass_same_phase = payload.get("bypass_same_stratagem_per_phase")
        does_not_block = payload.get("does_not_block_other_units")
        if (
            type(source_ability_id) is not str
            or type(source_id) is not str
            or not isinstance(eligible_datasheet_ids, list)
            or type(frequency_scope) is not str
            or type(bypass_same_phase) is not bool
            or type(does_not_block) is not bool
        ):
            raise GameLifecycleError("Stratagem phase-use exception payload is malformed.")
        return cls(
            source_ability_id=source_ability_id,
            source_id=source_id,
            eligible_datasheet_ids=tuple(
                _validate_identifier("eligible_datasheet_ids entry", value)
                for value in cast(list[object], eligible_datasheet_ids)
            ),
            frequency_scope=frequency_scope,
            bypass_same_stratagem_per_phase=bypass_same_phase,
            does_not_block_other_units=does_not_block,
        )


def phase_use_exception_effect_payload(
    *,
    source_ability_id: str,
    source_id: str,
    eligible_datasheet_ids: tuple[str, ...],
) -> JsonValue:
    descriptor = StratagemPhaseUseException(
        source_ability_id=source_ability_id,
        source_id=source_id,
        eligible_datasheet_ids=eligible_datasheet_ids,
    )
    return validate_json_value({PHASE_USE_EXCEPTION_PAYLOAD_KEY: descriptor.to_payload()})


def stratagem_phase_use_exception(
    definition: StratagemDefinition,
) -> StratagemPhaseUseException | None:
    payload = definition.effect_payload
    if not isinstance(payload, dict) or PHASE_USE_EXCEPTION_PAYLOAD_KEY not in payload:
        return None
    return StratagemPhaseUseException.from_payload(payload[PHASE_USE_EXCEPTION_PAYLOAD_KEY])


BEARER_PHASE_DISCOUNT_KEY = "bearer_phase_use_discount"


@dataclass(frozen=True, slots=True)
class BearerStratagemDiscount:
    """A discount tied to a living bearer in the current rules unit."""

    detachment_id: str
    enhancement_id: str
    source_id: str
    stratagem_id: str

    def applies(self, state: GameState, player_id: str, unit_id: str | None) -> bool:
        from warhammer40k_core.engine.enhancement_bearers import living_rules_unit_enhancement_ids
        from warhammer40k_core.engine.rules_units import rules_unit_views_from_armies

        army = state.army_definition_for_player(player_id)
        if army is None or self.detachment_id not in army.detachment_selection.detachment_ids:
            return False
        return any(
            (
                unit_id is None
                or unit_id == unit.unit_instance_id
                or unit_id in unit.component_unit_instance_ids
            )
            and self.enhancement_id in living_rules_unit_enhancement_ids(state=state, unit=unit)
            for unit in rules_unit_views_from_armies(armies=(army,))
        )

    def cost(self, context: StratagemCostModifierContext) -> ModifierTerm | None:
        if context.definition.stratagem_id != self.stratagem_id:
            return None
        unit_id = _target_unit_id(context.target_binding)
        if unit_id is None or not self.applies(
            context.state, context.eligibility_context.player_id, unit_id
        ):
            return None
        return ModifierTerm(ModifierOperation.SUBTRACT, 1)

    def with_phase_exception(self, payload: JsonValue) -> JsonValue:
        if not isinstance(payload, dict) or BEARER_PHASE_DISCOUNT_KEY in payload:
            raise GameLifecycleError("Bearer phase exception requires a unique metadata object.")
        return {
            **payload,
            BEARER_PHASE_DISCOUNT_KEY: {
                "source_id": self.source_id,
                "enhancement_id": self.enhancement_id,
                "detachment_id": self.detachment_id,
                "stratagem_id": self.stratagem_id,
            },
        }


def _bearer_discount(definition: StratagemDefinition) -> BearerStratagemDiscount | None:
    payload = definition.effect_payload
    if not isinstance(payload, dict) or BEARER_PHASE_DISCOUNT_KEY not in payload:
        return None
    row = payload[BEARER_PHASE_DISCOUNT_KEY]
    if (
        not isinstance(row, dict)
        or set(row) != {"detachment_id", "enhancement_id", "source_id", "stratagem_id"}
        or row.get("stratagem_id") != definition.stratagem_id
    ):
        raise GameLifecycleError("Bearer phase exception identity drift.")
    return BearerStratagemDiscount(
        detachment_id=_validate_identifier("detachment_id", row["detachment_id"]),
        enhancement_id=_validate_identifier("enhancement_id", row["enhancement_id"]),
        source_id=_validate_identifier("source_id", row["source_id"]),
        stratagem_id=definition.stratagem_id,
    )


def phase_use_exception_restriction_violation(
    *,
    state: GameState,
    player_id: str,
    definition: StratagemDefinition,
    context: StratagemEligibilityContext,
    target_binding: StratagemTargetBinding | None,
    previous_uses: tuple[StratagemUseRecord, ...],
    cost_registry: StratagemCostModifierRegistry | None = None,
) -> str | None:
    same_phase_uses = tuple(
        use
        for use in previous_uses
        if use.stratagem_id == definition.stratagem_id
        and use.battle_round == context.battle_round
        and use.phase is context.phase
        and use.active_player_id == context.active_player_id
    )
    if not same_phase_uses:
        return None
    if cost_registry is not None and any(
        binding.repeat_target is not None
        and binding.repeat_target(state, definition, context, target_binding)
        for binding in cost_registry.all_bindings()
    ):
        return None
    discount = _bearer_discount(definition)
    if discount is not None:
        # A use by the bearer does not consume an ordinary use, even if the bearer
        # subsequently dies or detaches. Keep the original modifier provenance.
        discounted_uses = tuple(
            use
            for use in same_phase_uses
            if discount.source_id in use.command_point_modifier_source_ids
        )
        current_id = _target_unit_id(target_binding)
        if current_id is not None and discount.applies(state, player_id, current_id):
            if discounted_uses or any(
                use.target_binding.target_unit_instance_id == current_id for use in same_phase_uses
            ):
                return PHASE_USE_EXCEPTION_FREQUENCY_VIOLATION
            return None
        if (
            target_binding is None
            and not discounted_uses
            and discount.applies(state, player_id, None)
        ):
            return None
        same_phase_uses = tuple(use for use in same_phase_uses if use not in discounted_uses)
        if not same_phase_uses:
            return None
    exception = stratagem_phase_use_exception(definition)
    if exception is None:
        return "same_stratagem_per_phase"
    if target_binding is None and _player_has_exception_unit(
        state=state,
        player_id=player_id,
        exception=exception,
    ):
        # A parameterized request may still contain an eligible exception target.
        # Defer the restriction to target-specific proposal validation.
        return None
    current_target_id = _target_unit_id(target_binding)
    current_is_exception = _unit_uses_exception(
        state=state,
        unit_instance_id=current_target_id,
        exception=exception,
    )
    if current_is_exception:
        if any(
            use.target_binding.target_unit_instance_id == current_target_id
            for use in same_phase_uses
        ):
            return PHASE_USE_EXCEPTION_FREQUENCY_VIOLATION
        return None
    if any(
        not _unit_uses_exception(
            state=state,
            unit_instance_id=use.target_binding.target_unit_instance_id,
            exception=exception,
        )
        for use in same_phase_uses
    ):
        return "same_stratagem_per_phase"
    return None


def _player_has_exception_unit(
    *,
    state: GameState,
    player_id: str,
    exception: StratagemPhaseUseException,
) -> bool:
    return any(
        unit.datasheet_id in exception.eligible_datasheet_ids
        for army in state.army_definitions
        if army.player_id == player_id
        for unit in army.units
    )


def _unit_uses_exception(
    *,
    state: GameState,
    unit_instance_id: str | None,
    exception: StratagemPhaseUseException,
) -> bool:
    if unit_instance_id is None:
        return False
    for army in state.army_definitions:
        for unit in army.units:
            if unit.unit_instance_id == unit_instance_id:
                return unit.datasheet_id in exception.eligible_datasheet_ids
    return False


def _target_unit_id(target_binding: StratagemTargetBinding | None) -> str | None:
    if target_binding is None:
        return None
    return target_binding.target_unit_instance_id


def _validate_identifier_tuple(field_name: str, value: object) -> tuple[str, ...]:
    if type(value) is not tuple:
        raise GameLifecycleError(f"Stratagem phase-use exception {field_name} must be a tuple.")
    identifiers: list[str] = []
    seen: set[str] = set()
    for item in cast(tuple[object, ...], value):
        identifier = _validate_identifier(f"{field_name} entry", item)
        if identifier in seen:
            raise GameLifecycleError(f"Stratagem phase-use exception {field_name} must be unique.")
        seen.add(identifier)
        identifiers.append(identifier)
    return tuple(identifiers)


_validate_identifier = IdentifierValidator(GameLifecycleError)
