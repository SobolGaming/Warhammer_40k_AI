"""Melee wound thresholds which require both a leading source and a successful roll."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.weapon_profiles import RangeProfileKind
from warhammer40k_core.engine.interpreted_dice import CriticalRollThreshold
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.core.weapon_profiles import WeaponProfile
    from warhammer40k_core.engine.abilities import AbilityCatalogIndex
    from warhammer40k_core.engine.game_state import GameState

CONSUMER_ID = "catalog-ir:leading-successful-melee-critical-wound"


def leading_threshold(clause: RuleClause) -> int | None:
    if (
        not clause.is_supported
        or clause.diagnostics
        or clause.duration is not None
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or parameter_payload(clause.trigger.parameters) != {"roll_type": "wound"}
        or len(clause.conditions) != 1
        or clause.conditions[0].kind is not RuleConditionKind.TARGET_CONSTRAINT
        or parameter_payload(clause.conditions[0].parameters)
        != {"relationship": "this_model_leading_unit"}
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.SET_CONTEXTUAL_STATUS
    ):
        return None
    params = parameter_payload(clause.effects[0].parameters)
    value = params.get("critical_threshold")
    if (
        type(value) is not int
        or not 2 <= value <= 6
        or params
        != {
            "status": "successful_critical_wound_threshold",
            "weapon_scope": "melee",
            "attack_role": "attacker",
            "roll_type": "wound",
            "critical_threshold": value,
        }
    ):
        return None
    return value


def leading_wound_sources(
    *,
    state: GameState,
    attacker_model_id: str,
    profile: WeaponProfile,
    ability_indexes: tuple[tuple[str, AbilityCatalogIndex], ...],
) -> tuple[tuple[str, int], ...]:
    if profile.range_profile.kind is not RangeProfileKind.MELEE or not ability_indexes:
        return ()
    if not any(army.attached_units for army in state.army_definitions):
        return ()
    from warhammer40k_core.core.datasheet import CatalogAbilitySupport
    from warhammer40k_core.engine.abilities import (
        AbilitySourceKind,
        ability_record_is_active_generic_rule_ir,
    )
    from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
    from warhammer40k_core.engine.catalog_attack_context_rule_runtime import (
        CatalogDatasheetClauseSource,
        current_effect_target_model_ids,
    )
    from warhammer40k_core.engine.catalog_conditional_leader_queries import (
        conditional_leading_source_unit_applies,
    )
    from warhammer40k_core.engine.catalog_rule_consumption import (
        catalog_rule_clauses_from_record,
    )
    from warhammer40k_core.engine.phase import GameLifecycleError
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload
    from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
    from warhammer40k_core.engine.runtime_modifier_permissions import permission_index_for_owner
    from warhammer40k_core.engine.timing_windows import TimingTriggerKind

    view = rules_unit_view_by_id(
        state=state,
        unit_instance_id=state.unit_instance_id_for_model(attacker_model_id),
    )
    if not view.is_attached_rules_unit:
        return ()
    index = permission_index_for_owner(ability_indexes, view.owner_player_id)
    records = index.records_for(TimingTriggerKind.ANY_PHASE)
    sources: list[tuple[str, int]] = []
    for component in view.components:
        if component.role != "leader":
            continue
        unit = component.unit
        for record in records:
            if (
                record.source_kind is not AbilitySourceKind.DATASHEET
                or record.datasheet_id != unit.datasheet_id
                or not ability_record_is_active_generic_rule_ir(record)
            ):
                continue
            for clause in catalog_rule_clauses_from_record(record):
                threshold = leading_threshold(clause)
                if threshold is None or not conditional_leading_source_unit_applies(
                    state=state,
                    rules_unit_instance_id=view.unit_instance_id,
                    source_unit_instance_id=unit.unit_instance_id,
                ):
                    continue
                rule = rule_ir_from_execution_payload(record.definition.replay_payload)
                if rule.source_id != record.definition.source_id or not any(
                    ability.ability_id == record.definition.ability_id
                    and ability.source_id == rule.source_id
                    and ability.support is CatalogAbilitySupport.GENERIC_RULE_IR
                    and ability.rule_ir_payload == rule.to_payload()
                    for ability in unit.datasheet_abilities
                ):
                    raise GameLifecycleError("Leading critical wound source drift.")
                source = CatalogDatasheetClauseSource(
                    view.owner_player_id, record, unit, clause, rule
                )
                if attacker_model_id not in current_effect_target_model_ids(
                    state=state, source=source
                ):
                    continue
                for bearer in active_ability_model_ids_for_unit(state=state, unit=unit):
                    sources.append((f"{record.record_id}:{clause.clause_id}:{bearer}", threshold))
    return tuple(sorted(sources))


def effective_threshold(
    current: CriticalRollThreshold,
    successful_only: tuple[int, ...],
    *,
    target: int,
    capped_modifier: int,
) -> CriticalRollThreshold:
    """A lower critical threshold must never turn an ordinary failure into a success."""
    if not successful_only:
        return current
    minimum_face = max(min(successful_only), target - capped_modifier)
    if minimum_face >= current.value:
        return current
    return CriticalRollThreshold(minimum_face, True)
