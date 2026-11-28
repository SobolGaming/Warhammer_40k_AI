"""Consume attack rerolls gated by a surviving leader or nearest eligible target."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
    CatalogDatasheetClauseSource,
    current_effect_target_model_ids,
    source_applies_to_rules_unit,
    source_currently_leading_rules_unit,
)
from warhammer40k_core.engine.catalog_nested_attack_reroll_runtime import (
    target_is_closest_eligible,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    closest_attack_target_distance_inches,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.target_restriction_hooks import ShootingTargetRestrictionHookRegistry
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleTargetKind,
    parameter_payload,
)
from warhammer40k_core.rules.rule_template_ids import REROLL_PERMISSION_TEMPLATE_ID


@dataclass(frozen=True, slots=True)
class ScopedAttackReroll:
    roll_type: str
    unmodified_value: int | None = None
    closest_range_inches: float | None = None
    mandatory: bool = False


def scoped_attack_reroll(clause: RuleClause) -> ScopedAttackReroll | None:
    if (
        not clause.is_supported
        or clause.template_id != REROLL_PERMISSION_TEMPLATE_ID
        or clause.trigger is not None
        or clause.duration is not None
        or clause.target is None
        or clause.target.parameters
        or len(clause.effects) != 1
        or len(clause.conditions) != 1
    ):
        return None
    condition = clause.conditions[0]
    effect = clause.effects[0]
    if (
        condition.kind is not RuleConditionKind.TARGET_CONSTRAINT
        or effect.kind is not RuleEffectKind.REROLL_PERMISSION
    ):
        return None
    gate = parameter_payload(condition.parameters)
    params = parameter_payload(effect.parameters)
    mandatory = params.pop("mandatory", False)
    roll = params.get("roll_type")
    value = params.get("reroll_unmodified_value")
    if (
        clause.target.kind is RuleTargetKind.THIS_UNIT
        and gate == {"relationship": "this_model_leading_unit"}
        and type(roll) is str
        and roll in {"hit", "wound"}
        and type(value) is int
        and 1 <= value <= 6
        and type(mandatory) is bool
        and params == {"attack_kind": "melee", "roll_type": roll, "reroll_unmodified_value": value}
    ):
        return ScopedAttackReroll(roll_type=roll, unmodified_value=value, mandatory=mandatory)

    distance = gate.get("maximum_distance_inches")
    if (
        clause.target.kind is RuleTargetKind.THIS_MODEL
        and type(distance) in {int, float}
        and isinstance(distance, int | float)
        and distance > 0
        and gate
        == {
            "gate_subject": "attack_target",
            "target_constraint": "closest_eligible",
            "maximum_distance_inches": distance,
        }
        and mandatory is False
        and params == {"attack_kind": "ranged", "roll_type": "hit"}
    ):
        return ScopedAttackReroll(roll_type="hit", closest_range_inches=float(distance))
    return None


def is_melee_attack_reroll(context: AttackRerollPermissionContext) -> bool:
    if context.source_phase is not BattlePhase.FIGHT:
        return False
    weapon = context.weapon_profile
    if weapon is None:
        # The native Wound continuation authenticates the attack from its
        # Fight sequence and passes no profile in the permission context.
        return context.roll_type == "attack_sequence.wound"
    return weapon.range_profile.kind is RangeProfileKind.MELEE


def scoped_attack_reroll_handler(
    source: CatalogDatasheetClauseSource,
    descriptor: ScopedAttackReroll,
    restrictions: ShootingTargetRestrictionHookRegistry | None,
    army_catalog: ArmyCatalog | None,
) -> Callable[[AttackRerollPermissionContext], SourceBackedRerollPermissionContext | None]:
    def handler(
        context: AttackRerollPermissionContext,
    ) -> SourceBackedRerollPermissionContext | None:
        if (
            context.player_id != source.player_id
            or context.roll_type != f"attack_sequence.{descriptor.roll_type}"
            or context.timing_window != context.roll_type
            or not source_applies_to_rules_unit(
                source=source,
                context_unit_id=context.attacking_unit_instance_id,
                state=context.state,
            )
            or context.attacker_model_instance_id
            not in current_effect_target_model_ids(state=context.state, source=source)
        ):
            return None
        if descriptor.closest_range_inches is not None:
            if (
                context.weapon_profile is None
                or context.weapon_profile.range_profile.kind is not RangeProfileKind.DISTANCE
                or context.shooting_type is None
                or army_catalog is None
                or closest_attack_target_distance_inches(
                    state=context.state,
                    attacking_unit_instance_id=context.attacking_unit_instance_id,
                    attacker_model_instance_id=context.attacker_model_instance_id,
                    target_unit_instance_id=context.target_unit_instance_id,
                )
                > descriptor.closest_range_inches
                or not target_is_closest_eligible(context, restrictions, army_catalog)
            ):
                return None
        else:
            view = rules_unit_view_by_id(
                state=context.state, unit_instance_id=context.attacking_unit_instance_id
            )
            if (
                not is_melee_attack_reroll(context)
                or not source_currently_leading_rules_unit(
                    source=source, context_unit_id=view.unit_instance_id, state=context.state
                )
                or not any(component.role == "bodyguard" for component in view.living_components)
            ):
                return None

        payload: dict[str, JsonValue] = {
            "catalog_record_id": source.record.record_id,
            "source_rule_id": source.rule_ir.source_id,
            "source_unit_instance_id": source.unit.unit_instance_id,
        }
        if descriptor.unmodified_value is not None:
            payload[f"conditional_{descriptor.roll_type}_reroll"] = {
                "reroll_unmodified_values": [descriptor.unmodified_value],
            }
        return SourceBackedRerollPermissionContext(
            permission=RerollPermission(
                source_id=source.binding_id,
                timing_window=context.timing_window,
                owning_player_id=context.player_id,
                eligible_roll_type=context.roll_type,
                component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                mandatory=descriptor.mandatory,
            ),
            source_payload=payload,
        )

    return handler


def scoped_attack_reroll_bindings(
    sources: tuple[tuple[CatalogDatasheetClauseSource, ScopedAttackReroll], ...],
    shooting_target_restriction_hooks: ShootingTargetRestrictionHookRegistry | None,
    army_catalog: ArmyCatalog | None,
) -> tuple[AttackRerollPermissionBinding, ...]:
    return tuple(
        AttackRerollPermissionBinding(
            modifier_id=source.binding_id,
            source_id=source.rule_ir.source_id,
            handler=scoped_attack_reroll_handler(
                source, descriptor, shooting_target_restriction_hooks, army_catalog
            ),
        )
        for source, descriptor in sources
    )
