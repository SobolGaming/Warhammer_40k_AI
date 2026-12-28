from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, cast

from warhammer40k_core.core.keyword_membership import keyword_inventory_contains
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogIndex,
    AbilityCatalogRecord,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battlefield_presence import (
    battlefield_scenario_for_state,
    rules_unit_has_present_model,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_rule_clauses_from_record,
    catalog_rule_current_placed_alive_model_instance_ids_for_unit,
    catalog_rule_record_source_matches_unit,
)
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.physical_engagement import (
    scenario_rules_units_are_physically_engaged,
)
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleConditionKind,
    RuleEffectKind,
    RuleParameterValue,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

CATALOG_FORCED_DESPERATE_ESCAPE_SOURCE_KIND = "catalog_rule_ir"

_validate_identifier = IdentifierValidator(GameLifecycleError)


def forced_desperate_escape_rule_ids(
    sources: Iterable[Mapping[str, JsonValue]],
) -> tuple[str, ...]:
    """Project a canonical rule inventory without collapsing source occurrences."""
    rule_ids: set[str] = set()
    for source in sources:
        source_rule_id = source.get("source_rule_id")
        if type(source_rule_id) is not str:
            raise GameLifecycleError("Forced Desperate Escape source rule ID must be a string.")
        rule_ids.add(_validate_identifier("source_rule_id", source_rule_id))
    return tuple(sorted(rule_ids))


def catalog_forced_desperate_escape_sources_for_unit(
    *,
    state: GameState,
    unit_instance_id: str,
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[dict[str, JsonValue], ...]:
    from warhammer40k_core.engine.game_state import GameState as RuntimeGameState

    if type(state) is not RuntimeGameState:
        raise GameLifecycleError("Catalog Desperate Escape requires GameState.")
    requested_unit_id = _validate_identifier("unit_instance_id", unit_instance_id)
    if state.battlefield_state is None:
        return ()
    target_unit = rules_unit_view_by_id(state=state, unit_instance_id=requested_unit_id)
    sources: list[dict[str, JsonValue]] = []
    for army in sorted(armies, key=lambda item: item.player_id):
        if army.player_id == target_unit.owner_player_id:
            continue
        index = ability_indexes_by_player_id.get(army.player_id)
        if index is None:
            raise GameLifecycleError("Catalog Desperate Escape missing ability index.")
        for source_unit in sorted(army.units, key=lambda item: item.unit_instance_id):
            current_model_ids = catalog_rule_current_placed_alive_model_instance_ids_for_unit(
                state=state,
                unit=source_unit,
            )
            if not current_model_ids:
                continue
            for record in matching_desperate_escape_records(
                index=index,
                unit=source_unit,
                current_model_instance_ids=current_model_ids,
            ):
                force_clause = force_desperate_escape_clause(record)
                if force_clause is None:
                    continue
                if not falling_back_unit_allowed(clause=force_clause, unit=target_unit):
                    continue
                if not _target_within_source_engagement(
                    state=state,
                    source_unit=source_unit,
                    target_unit_instance_id=requested_unit_id,
                ):
                    continue
                sources.append(
                    _catalog_desperate_escape_source_payload(
                        state=state,
                        record=record,
                        source_unit=source_unit,
                        fall_back_unit_instance_id=requested_unit_id,
                        roll_modifiers=battle_shocked_roll_modifiers_for_record(
                            record=record,
                            target_unit_instance_id=requested_unit_id,
                            battle_shocked_unit_ids=tuple(state.battle_shocked_unit_ids),
                        ),
                    )
                )
    return tuple(sorted(sources, key=lambda source: str(source["effect_id"])))


def matching_desperate_escape_records(
    *,
    index: AbilityCatalogIndex,
    unit: UnitInstance,
    current_model_instance_ids: tuple[str, ...],
) -> tuple[AbilityCatalogRecord, ...]:
    records: list[AbilityCatalogRecord] = []
    for record in _records_for_timing(
        index,
        TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_SELECTED_TO_FALL_BACK,
    ):
        if record.definition.handler_id != GENERIC_RULE_IR_ABILITY_HANDLER_ID:
            continue
        if not catalog_rule_record_source_matches_unit(
            record=record,
            unit=unit,
            current_model_instance_ids=current_model_instance_ids,
        ):
            continue
        if force_desperate_escape_clause(record) is not None:
            records.append(record)
    return tuple(sorted(records, key=lambda item: item.record_id))


def _records_for_timing(
    ability_index: AbilityCatalogIndex,
    trigger_kind: TimingTriggerKind,
) -> tuple[AbilityCatalogRecord, ...]:
    records_by_id: dict[str, AbilityCatalogRecord] = {}
    for timing_kind in (trigger_kind, TimingTriggerKind.ANY_PHASE):
        for record in ability_index.records_for(timing_kind):
            records_by_id.setdefault(record.record_id, record)
    return tuple(sorted(records_by_id.values(), key=lambda record: record.record_id))


def force_desperate_escape_clause(record: AbilityCatalogRecord) -> RuleClause | None:
    matches: list[RuleClause] = []
    for clause in catalog_rule_clauses_from_record(record):
        if clause.trigger is None or clause.trigger.kind is not RuleTriggerKind.UNIT_SELECTED:
            continue
        if clause.target is None or clause.target.kind is not RuleTargetKind.ENEMY_UNIT:
            continue
        trigger_parameters = parameter_payload(clause.trigger.parameters)
        if (
            trigger_parameters.get("selection") != "fall_back"
            or trigger_parameters.get("selected_unit_allegiance") != "enemy"
        ):
            continue
        if any(
            effect.kind is RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS for effect in clause.effects
        ):
            matches.append(clause)
    if len(matches) > 1:
        raise GameLifecycleError("Catalog Desperate Escape record has multiple force clauses.")
    return matches[0] if matches else None


def falling_back_unit_allowed(*, clause: RuleClause, unit: RulesUnitView) -> bool:
    return all(
        _component_allowed(clause=clause, unit=component.unit) for component in unit.components
    )


def _component_allowed(*, clause: RuleClause, unit: UnitInstance) -> bool:
    from warhammer40k_core.engine.rule_target_resolution import canonical_keyword

    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.KEYWORD_GATE:
            continue
        parameters = parameter_payload(condition.parameters)
        excluded_any = parameters.get("excluded_keyword_any")
        if excluded_any is None:
            continue
        if type(excluded_any) is not tuple:
            raise GameLifecycleError(
                "Catalog Desperate Escape excluded keywords must be structured."
            )
        excluded_keywords = _canonical_keyword_set(excluded_any)
        if any(
            keyword_inventory_contains(
                keywords=(*unit.keywords, *unit.faction_keywords),
                keyword=keyword,
                name_keywords=unit.datasheet_name_keywords,
                ordinary_keywords=unit.faction_keywords,
                normalizer=canonical_keyword,
            )
            for keyword in excluded_keywords
        ):
            return False
    return True


def _canonical_keyword_set(values: tuple[RuleParameterValue, ...]) -> frozenset[str]:
    keywords: set[str] = set()
    for value in values:
        if type(value) is not str:
            raise GameLifecycleError("Catalog Desperate Escape keyword value is invalid.")
        keywords.add(value.strip().upper())
    return frozenset(keywords)


def _target_within_source_engagement(
    *,
    state: GameState,
    source_unit: UnitInstance,
    target_unit_instance_id: str,
) -> bool:
    if state.battlefield_state is None:
        return False
    source_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=source_unit.unit_instance_id,
    )
    target_rules_unit = rules_unit_view_by_id(
        state=state,
        unit_instance_id=target_unit_instance_id,
    )
    if not rules_unit_has_present_model(
        state=state,
        rules_unit=source_rules_unit,
    ) or not rules_unit_has_present_model(
        state=state,
        rules_unit=target_rules_unit,
    ):
        return False
    return scenario_rules_units_are_physically_engaged(
        scenario=battlefield_scenario_for_state(state=state),
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        first_unit_instance_id=source_rules_unit.unit_instance_id,
        second_unit_instance_id=target_rules_unit.unit_instance_id,
    )


def battle_shocked_modifier_for_record(
    *,
    record: AbilityCatalogRecord,
    target_unit_instance_id: str,
    battle_shocked_unit_ids: tuple[str, ...],
) -> int:
    return sum(
        modifier.operand
        for modifier in battle_shocked_roll_modifiers_for_record(
            record=record,
            target_unit_instance_id=target_unit_instance_id,
            battle_shocked_unit_ids=battle_shocked_unit_ids,
        )
    )


def battle_shocked_roll_modifiers_for_record(
    *,
    record: AbilityCatalogRecord,
    target_unit_instance_id: str,
    battle_shocked_unit_ids: tuple[str, ...],
) -> tuple[RollModifier, ...]:
    """Keep sibling modifier clauses from the force rule's complete source IR."""
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload

    if target_unit_instance_id not in battle_shocked_unit_ids:
        return ()
    rule_ir = rule_ir_from_execution_payload(record.definition.replay_payload)
    force_clauses = tuple(
        clause
        for clause in rule_ir.clauses
        if any(
            effect.kind is RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS for effect in clause.effects
        )
    )
    if len(force_clauses) != 1:
        raise GameLifecycleError("Desperate Escape modifier source requires one force clause.")
    modifiers: list[RollModifier] = []
    for clause in rule_ir.clauses:
        if clause.trigger is None or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL:
            continue
        trigger_parameters = parameter_payload(clause.trigger.parameters)
        if trigger_parameters.get("roll_type") != "desperate_escape":
            continue
        if not _clause_requires_battle_shocked_target(clause):
            continue
        for effect_index, effect in enumerate(clause.effects):
            if effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL:
                continue
            effect_parameters = parameter_payload(effect.parameters)
            if effect_parameters.get("roll_type") != "desperate_escape":
                continue
            delta = effect_parameters.get("delta")
            if type(delta) is not int:
                raise GameLifecycleError("Catalog Desperate Escape modifier delta is invalid.")
            modifiers.append(
                RollModifier(
                    modifier_id=(
                        f"{record.record_id}:{clause.clause_id}:effect:{effect_index}:"
                        f"desperate-escape:{target_unit_instance_id}"
                    ),
                    source_id=record.definition.source_id,
                    operand=delta,
                )
            )
    return tuple(modifiers)


def _clause_requires_battle_shocked_target(clause: RuleClause) -> bool:
    for condition in clause.conditions:
        if condition.kind is not RuleConditionKind.TARGET_CONSTRAINT:
            continue
        parameters = parameter_payload(condition.parameters)
        if (
            parameters.get("relationship") == "target_unit_has_status"
            and parameters.get("status") == "battle_shocked"
        ):
            return True
    return False


def _catalog_desperate_escape_source_payload(
    *,
    state: GameState,
    record: AbilityCatalogRecord,
    source_unit: UnitInstance,
    fall_back_unit_instance_id: str,
    roll_modifiers: tuple[RollModifier, ...],
) -> dict[str, JsonValue]:
    from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload

    rule_ir = rule_ir_from_execution_payload(record.definition.replay_payload)
    payload = {
        "effect_id": f"{record.record_id}:force-desperate-escape:{fall_back_unit_instance_id}",
        "source_kind": CATALOG_FORCED_DESPERATE_ESCAPE_SOURCE_KIND,
        "source_rule_id": record.definition.source_id,
        "catalog_record_id": record.record_id,
        "ability_id": record.definition.ability_id,
        "ability_name": record.definition.name,
        "rule_ir_hash": rule_ir.ir_hash(),
        "forcing_unit_instance_id": source_unit.unit_instance_id,
        "fall_back_unit_instance_id": fall_back_unit_instance_id,
        "required_fall_back_mode": "desperate_escape",
        "desperate_escape_roll_modifier": sum(modifier.operand for modifier in roll_modifiers),
        "desperate_escape_roll_modifiers": [modifier.to_payload() for modifier in roll_modifiers],
        "battle_round": state.battle_round,
        "phase": None if state.current_battle_phase is None else state.current_battle_phase.value,
    }
    return cast(dict[str, JsonValue], validate_json_value(payload))
