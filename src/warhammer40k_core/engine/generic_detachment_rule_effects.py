from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from warhammer40k_core.core.keyword_membership import keyword_inventory_contains
from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.core.validation import IdentifierValidator
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_formation_hooks import (
    BattleFormationHookBinding,
    BattleFormationRequestContext,
    BattleFormationRequestHandler,
)
from warhammer40k_core.engine.effects import (
    EffectExpiration,
    PersistingEffect,
    generic_rule_persisting_effect,
)
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.faction_content.activation import RuntimeContentActivation
from warhammer40k_core.engine.faction_rule_execution import (
    FactionRuleIrResolver,
    default_faction_rule_ir_resolver,
)
from warhammer40k_core.engine.fight_order import FIGHTS_FIRST_EFFECT_KIND
from warhammer40k_core.engine.generic_rule_ability_registry_defaults import (
    DEFAULT_GENERIC_RULE_ABILITY_REGISTRY,
)
from warhammer40k_core.engine.generic_rule_effect_payloads import (
    generic_rule_effect_payload_grants_ability,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    default_rule_execution_registry,
    generic_rule_effect_payload,
)
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.engine.unit_keyword_queries import unit_datasheet_name_keywords
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDurationKind,
    RuleEffectKind,
    RuleIR,
    RuleParameterValue,
    RuleTargetKind,
    RuleTriggerKind,
    parameter_payload,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_blood_legion_ir_support_2026_27 as blood_legion_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_court_of_the_phoenician_ir_support_2026_27 as court_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_coverage_2026_27,
    faction_execution_2026_27,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_more_dakka_ir_support_2026_27 as more_dakka_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_shadow_legion_ir_support_2026_27 as shadow_legion_ir,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_spectacle_of_slaughter_ir_support_2026_27 as spectacle_ir,
)

_Phase17FExecutionRecord = faction_execution_2026_27.Phase17FExecutionRecord

MORE_DAKKA_DETACHMENT_ID = "more-dakka"
MORE_DAKKA_FACTION_KEYWORD = "ORKS"
MORE_DAKKA_DETACHMENT_RULE_DESCRIPTOR_ID = more_dakka_ir.MORE_DAKKA_DETACHMENT_RULE_DESCRIPTOR_ID
SPECTACLE_OF_SLAUGHTER_DETACHMENT_RULE_DESCRIPTOR_ID = (
    spectacle_ir.SPECTACLE_OF_SLAUGHTER_DETACHMENT_RULE_DESCRIPTOR_ID
)
SPECTACLE_OF_SLAUGHTER_UNIT_KEYWORD = spectacle_ir.FLAWLESS_BLADES_KEYWORD
COURT_OF_THE_PHOENICIAN_DETACHMENT_RULE_DESCRIPTOR_ID = (
    court_ir.COURT_OF_THE_PHOENICIAN_DETACHMENT_RULE_DESCRIPTOR_ID
)
COURT_OF_THE_PHOENICIAN_FACTION_KEYWORD = court_ir.EMPERORS_CHILDREN_KEYWORD
SHADOW_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID = (
    shadow_legion_ir.SHADOW_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID
)
SHADOW_LEGION_KEYWORD = shadow_legion_ir.SHADOW_LEGION_KEYWORD
BLOOD_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID = (
    blood_legion_ir.BLOOD_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID
)
BLOOD_LEGION_FACTION_KEYWORD = blood_legion_ir.LEGIONES_DAEMONICA_KEYWORD
BLOOD_LEGION_KEYWORD = blood_legion_ir.KHORNE_KEYWORD
_ADVANCE_ROLL_REROLL_CONSUMER_ID = "catalog-ir:advance-roll-reroll"
_REROLL_PERMISSION_TEMPLATE_ID = "phase17c:reroll-permission"
_ADVANCE_REROLL_KEYWORD_PARAMETER_KEYS = frozenset(
    {
        "excluded_keyword",
        "excluded_keyword_sequence",
        "required_faction_keyword",
        "required_faction_keyword_sequence",
        "required_keyword",
        "required_keyword_any",
        "required_keyword_sequence",
    }
)


def _registered_battle_formation_descriptor_ids() -> frozenset[str]:
    descriptor_ids = {
        descriptor.coverage_descriptor_id
        for descriptor in DEFAULT_GENERIC_RULE_ABILITY_REGISTRY.advance_move_abilities
    }
    descriptor_ids.update(
        descriptor.coverage_descriptor_id
        for descriptor in DEFAULT_GENERIC_RULE_ABILITY_REGISTRY.advance_eligibility_abilities
    )
    return frozenset(descriptor_ids)


_BATTLE_FORMATION_DETACHMENT_RULE_DESCRIPTOR_IDS = frozenset(
    {
        MORE_DAKKA_DETACHMENT_RULE_DESCRIPTOR_ID,
        SPECTACLE_OF_SLAUGHTER_DETACHMENT_RULE_DESCRIPTOR_ID,
        COURT_OF_THE_PHOENICIAN_DETACHMENT_RULE_DESCRIPTOR_ID,
        SHADOW_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID,
        BLOOD_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID,
    }
).union(_registered_battle_formation_descriptor_ids())


@dataclass(frozen=True, slots=True)
class _UnitKeywordRequirement:
    required_keywords: tuple[str, ...]
    required_faction_keywords: tuple[str, ...]
    required_keyword_any: tuple[str, ...] | None
    excluded_keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _GenericDetachmentRuleBindingSource:
    record: _Phase17FExecutionRecord
    rule_ir: RuleIR

    def __post_init__(self) -> None:
        if type(self.record) is not _Phase17FExecutionRecord:
            raise GameLifecycleError("Generic detachment binding requires execution record.")
        if type(self.rule_ir) is not RuleIR:
            raise GameLifecycleError("Generic detachment binding requires RuleIR.")
        if self.record.rule_ir_hash is None:
            raise GameLifecycleError("Generic detachment record requires rule_ir_hash.")
        if self.rule_ir.ir_hash() != self.record.rule_ir_hash:
            raise GameLifecycleError("Generic detachment execution record has stale RuleIR hash.")


def generic_detachment_rule_battle_formation_hook_bindings(
    *,
    activation: RuntimeContentActivation,
    execution_records: tuple[_Phase17FExecutionRecord, ...],
    rule_ir_resolver: FactionRuleIrResolver = default_faction_rule_ir_resolver,
) -> tuple[BattleFormationHookBinding, ...]:
    if type(activation) is not RuntimeContentActivation:
        raise GameLifecycleError("Generic detachment bindings require activation.")
    if type(execution_records) is not tuple:
        raise GameLifecycleError("Generic detachment bindings require execution records.")
    selected_detachment_ids = set(activation.selected_detachment_ids)
    bindings: list[BattleFormationHookBinding] = []
    for record in execution_records:
        if type(record) is not _Phase17FExecutionRecord:
            raise GameLifecycleError("Generic detachment bindings require execution records.")
        if not _record_is_generic_detachment_rule(record):
            continue
        if record.detachment_id not in selected_detachment_ids:
            continue
        rule_ir = rule_ir_resolver(record.coverage_descriptor_id)
        if (
            record.coverage_descriptor_id not in _BATTLE_FORMATION_DETACHMENT_RULE_DESCRIPTOR_IDS
            and not _record_has_keyword_scoped_advance_reroll(record=record, rule_ir=rule_ir)
        ):
            continue
        source = _GenericDetachmentRuleBindingSource(record=record, rule_ir=rule_ir)
        bindings.append(
            BattleFormationHookBinding(
                hook_id=f"{record.execution_id}:battle-formation",
                source_id=rule_ir.source_id,
                request_handler=_handler_for_source(source),
            )
        )
    return tuple(sorted(bindings, key=lambda binding: binding.hook_id))


def battle_formation_hook_bindings(
    activation: RuntimeContentActivation,
    execution_records: tuple[_Phase17FExecutionRecord, ...],
    *,
    rule_ir_resolver: FactionRuleIrResolver = default_faction_rule_ir_resolver,
) -> tuple[BattleFormationHookBinding, ...]:
    return generic_detachment_rule_battle_formation_hook_bindings(
        activation=activation,
        execution_records=execution_records,
        rule_ir_resolver=rule_ir_resolver,
    )


def _handler_for_source(
    binding_source: _GenericDetachmentRuleBindingSource,
) -> BattleFormationRequestHandler:
    def handler(context: BattleFormationRequestContext) -> None:
        _apply_generic_detachment_rule_effects(
            context=context,
            binding_source=binding_source,
        )
        return

    return handler


def _apply_generic_detachment_rule_effects(
    *,
    context: BattleFormationRequestContext,
    binding_source: _GenericDetachmentRuleBindingSource,
) -> None:
    if type(context) is not BattleFormationRequestContext:
        raise GameLifecycleError("Generic detachment effects require request context.")
    if type(binding_source) is not _GenericDetachmentRuleBindingSource:
        raise GameLifecycleError("Generic detachment effects require binding source.")
    applied_payloads: list[JsonValue] = []
    for army in context.state.army_definitions:
        if not _army_uses_record(army=army, record=binding_source.record):
            continue
        target_unit_ids = _target_unit_ids_for_record(
            record=binding_source.record,
            rule_ir=binding_source.rule_ir,
            army=army,
        )
        if not target_unit_ids:
            continue
        expected_ids = _expected_effect_ids(
            record=binding_source.record,
            rule_ir=binding_source.rule_ir,
            player_id=army.player_id,
        )
        existing_ids = {effect.effect_id for effect in context.state.persisting_effects}
        already_installed = tuple(
            effect_id for effect_id in expected_ids if effect_id in existing_ids
        )
        if len(already_installed) == len(expected_ids):
            continue
        if already_installed:
            raise GameLifecycleError("Generic detachment effects are partially installed.")
        effect_payloads = _materialized_detachment_effect_payloads(
            context=context,
            binding_source=binding_source,
            army=army,
            target_unit_ids=target_unit_ids,
        )
        if len(effect_payloads) != len(expected_ids):
            raise GameLifecycleError("Generic detachment RuleIR produced unexpected effects.")
        for effect_payload in effect_payloads:
            clause_id = _payload_string(effect_payload, "clause_id")
            effect_id = _detachment_effect_id(
                record=binding_source.record,
                rule_ir=binding_source.rule_ir,
                player_id=army.player_id,
                clause_id=clause_id,
            )
            effect = _persisting_effect_for_detachment_payload(
                effect_id=effect_id,
                source_rule_id=binding_source.rule_ir.source_id,
                owner_player_id=army.player_id,
                target_unit_instance_ids=target_unit_ids,
                started_battle_round=max(1, context.state.battle_round),
                started_phase=context.state.current_battle_phase,
                expiration=EffectExpiration.end_of_battle(),
                effect_payload=validate_json_value(
                    {
                        **effect_payload,
                        "coverage_descriptor_id": binding_source.record.coverage_descriptor_id,
                        "execution_id": binding_source.record.execution_id,
                        "detachment_id": binding_source.record.detachment_id,
                        "generic_detachment_effect_id": effect_id,
                    }
                ),
            )
            context.state.record_persisting_effect(effect)
            applied_payloads.append(validate_json_value(effect.to_payload()))
    if applied_payloads:
        context.decisions.event_log.append(
            "generic_detachment_rule_effects_applied",
            {
                "game_id": context.state.game_id,
                "coverage_descriptor_id": binding_source.record.coverage_descriptor_id,
                "execution_id": binding_source.record.execution_id,
                "persisting_effects": applied_payloads,
            },
        )


def _materialized_detachment_effect_payloads(
    *,
    context: BattleFormationRequestContext,
    binding_source: _GenericDetachmentRuleBindingSource,
    army: ArmyDefinition,
    target_unit_ids: tuple[str, ...],
) -> tuple[dict[str, JsonValue], ...]:
    """Materialize static detachment definitions without executing their later timing windows."""
    if not binding_source.rule_ir.is_supported:
        raise GameLifecycleError("Generic detachment RuleIR must be supported.")
    rule_context = RuleExecutionContext(
        game_id=context.state.game_id,
        player_id=army.player_id,
        battle_round=max(1, context.state.battle_round),
        phase=context.state.current_battle_phase,
        active_player_id=context.state.active_player_id,
        source_unit_instance_id=target_unit_ids[0],
        target_unit_instance_ids=target_unit_ids,
        target_player_id=army.player_id,
        trigger_payload={
            "event": "detachment_rule_setup",
            "detachment_id": binding_source.record.detachment_id,
            "coverage_descriptor_id": binding_source.record.coverage_descriptor_id,
        },
        state=context.state,
        record_persisting_effects=False,
    )
    registry = default_rule_execution_registry()
    payloads: list[dict[str, JsonValue]] = []
    for clause in binding_source.rule_ir.clauses:
        if clause.unsupported_reason is not None or clause.diagnostics:
            raise GameLifecycleError("Generic detachment RuleIR contains unsupported clauses.")
        for effect_index, effect in enumerate(clause.effects):
            if registry.binding_for_effect(clause=clause, effect=effect) is None:
                raise GameLifecycleError(
                    f"Generic detachment RuleIR has no handler for {effect.kind.value}."
                )
            payloads.append(
                generic_rule_effect_payload(
                    rule_ir=binding_source.rule_ir,
                    clause=clause,
                    effect=effect,
                    context=rule_context,
                    effect_index=effect_index,
                )
            )
    return tuple(payloads)


def _persisting_effect_for_detachment_payload(
    *,
    effect_id: str,
    source_rule_id: str,
    owner_player_id: str,
    target_unit_instance_ids: tuple[str, ...],
    started_battle_round: int,
    expiration: EffectExpiration,
    effect_payload: JsonValue,
    started_phase: BattlePhaseKind | None = None,
) -> PersistingEffect:
    payload = validate_json_value(effect_payload)
    if not isinstance(payload, dict):
        raise GameLifecycleError("Generic detachment effect payload must be an object.")
    if generic_rule_effect_payload_grants_ability(payload, ability=FIGHTS_FIRST_EFFECT_KIND):
        return PersistingEffect(
            effect_id=effect_id,
            source_rule_id=source_rule_id,
            owner_player_id=owner_player_id,
            target_unit_instance_ids=target_unit_instance_ids,
            started_battle_round=started_battle_round,
            started_phase=started_phase,
            expiration=expiration,
            effect_payload=validate_json_value(
                {**payload, "effect_kind": FIGHTS_FIRST_EFFECT_KIND}
            ),
        )
    return generic_rule_persisting_effect(
        effect_id=effect_id,
        source_rule_id=source_rule_id,
        owner_player_id=owner_player_id,
        target_unit_instance_ids=target_unit_instance_ids,
        started_battle_round=started_battle_round,
        started_phase=started_phase,
        expiration=expiration,
        effect_payload=payload,
    )


def formation_grant_effect_id(
    *, record: _Phase17FExecutionRecord, rule_ir: RuleIR, player_id: str, clause_id: str
) -> str:
    return _detachment_effect_id(
        record=record, rule_ir=rule_ir, player_id=player_id, clause_id=clause_id
    )


def formation_grant_matches(
    *,
    game_id: str,
    army: ArmyDefinition,
    component_ids: tuple[str, ...],
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
    effect: PersistingEffect,
) -> bool:
    """Compare an installed army-wide grant to its exact formation-time source.

    Only the immutable component IDs are targets here. The nested THIS_UNIT
    payload uses the setup context's first unit, not the selected logical unit.
    """
    if (
        not _record_is_generic_detachment_rule(record)
        or not _army_uses_record(army=army, record=record)
        or effect.source_rule_id != rule_ir.source_id
        or effect.owner_player_id != army.player_id
        or len(set(component_ids)) < 2
        or not set(component_ids).issubset(effect.target_unit_instance_ids)
    ):
        return False
    targets = _target_unit_ids_for_record(record=record, rule_ir=rule_ir, army=army)
    if targets != effect.target_unit_instance_ids:
        return False
    payload = effect.effect_payload
    if not isinstance(payload, dict):
        return False
    index = payload.get("effect_index")
    if type(index) is not int:
        return False
    for clause in rule_ir.clauses:
        if clause.clause_id != payload.get("clause_id") or not 0 <= index < len(clause.effects):
            continue
        reference = _formation_reference(game_id, army, record, rule_ir, targets, clause, index)
        return canonical_json(effect.to_payload()) == canonical_json(reference.to_payload())
    return False


def formation_inventory(
    *,
    game_id: str,
    armies: tuple[ArmyDefinition, ...],
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
) -> tuple[PersistingEffect, ...]:
    """Derive the installation from configured muster, before later unit replacements."""
    if not _record_is_generic_detachment_rule(record) or record.rule_ir_hash != rule_ir.ir_hash():
        raise GameLifecycleError("Formation execution authority drift.")
    expected: list[PersistingEffect] = []
    for army in armies:
        if not _army_uses_record(army=army, record=record):
            continue
        targets = _target_unit_ids_for_record(record=record, rule_ir=rule_ir, army=army)
        if targets:
            expected.extend(
                _formation_reference(game_id, army, record, rule_ir, targets, c, i)
                for c in rule_ir.clauses
                for i in range(len(c.effects))
            )
    return tuple(expected)


def _formation_reference(
    game_id: str,
    army: ArmyDefinition,
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
    targets: tuple[str, ...],
    clause: RuleClause,
    index: int,
) -> PersistingEffect:
    expected_id = _detachment_effect_id(
        record=record, rule_ir=rule_ir, player_id=army.player_id, clause_id=clause.clause_id
    )
    context = RuleExecutionContext(
        game_id=game_id,
        player_id=army.player_id,
        battle_round=1,
        phase=None,
        active_player_id=None,
        source_unit_instance_id=targets[0],
        target_unit_instance_ids=targets,
        target_player_id=army.player_id,
        trigger_payload={
            "event": "detachment_rule_setup",
            "detachment_id": record.detachment_id,
            "coverage_descriptor_id": record.coverage_descriptor_id,
        },
        record_persisting_effects=False,
    )
    expected = generic_rule_effect_payload(
        rule_ir=rule_ir,
        clause=clause,
        effect=clause.effects[index],
        context=context,
        effect_index=index,
    )
    return _persisting_effect_for_detachment_payload(
        effect_id=expected_id,
        source_rule_id=rule_ir.source_id,
        owner_player_id=army.player_id,
        target_unit_instance_ids=targets,
        started_battle_round=1,
        expiration=EffectExpiration.end_of_battle(),
        effect_payload=validate_json_value(
            {
                **expected,
                "coverage_descriptor_id": record.coverage_descriptor_id,
                "execution_id": record.execution_id,
                "detachment_id": record.detachment_id,
                "generic_detachment_effect_id": expected_id,
            }
        ),
    )


def _record_is_generic_detachment_rule(record: _Phase17FExecutionRecord) -> bool:
    return (
        record.coverage_kind is faction_coverage_2026_27.Phase17ECoverageKind.DETACHMENT_RULE
        and record.execution_status
        is faction_execution_2026_27.Phase17FExecutionStatus.EXECUTABLE_GENERIC_IR
    )


def _army_uses_record(
    *,
    army: ArmyDefinition,
    record: _Phase17FExecutionRecord,
) -> bool:
    if type(army) is not ArmyDefinition:
        raise GameLifecycleError("Generic detachment effects require ArmyDefinition.")
    if record.detachment_id is None:
        raise GameLifecycleError("Generic detachment record requires detachment_id.")
    return (
        army.detachment_selection.faction_id == record.faction_id
        and record.detachment_id in army.detachment_selection.detachment_ids
    )


def _target_unit_ids_for_record(
    *,
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
    army: ArmyDefinition,
) -> tuple[str, ...]:
    if record.coverage_descriptor_id == MORE_DAKKA_DETACHMENT_RULE_DESCRIPTOR_ID:
        target_ids = tuple(
            unit.unit_instance_id
            for unit in army.units
            if _unit_is_more_dakka_detachment_target(unit)
        )
        return tuple(sorted(target_ids))
    if record.coverage_descriptor_id == SPECTACLE_OF_SLAUGHTER_DETACHMENT_RULE_DESCRIPTOR_ID:
        target_ids = tuple(
            unit.unit_instance_id
            for unit in army.units
            if _unit_is_spectacle_of_slaughter_detachment_target(unit)
        )
        return tuple(sorted(target_ids))
    if record.coverage_descriptor_id == COURT_OF_THE_PHOENICIAN_DETACHMENT_RULE_DESCRIPTOR_ID:
        target_ids = tuple(
            unit.unit_instance_id
            for unit in army.units
            if _unit_is_court_of_the_phoenician_detachment_target(unit)
        )
        return tuple(sorted(target_ids))
    if record.coverage_descriptor_id == SHADOW_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID:
        target_ids = tuple(
            unit.unit_instance_id
            for unit in army.units
            if _unit_is_shadow_legion_detachment_target(unit)
        )
        return tuple(sorted(target_ids))
    if record.coverage_descriptor_id == BLOOD_LEGION_DETACHMENT_RULE_DESCRIPTOR_ID:
        target_ids = tuple(
            unit.unit_instance_id
            for unit in army.units
            if _unit_is_blood_legion_detachment_target(unit)
        )
        return tuple(sorted(target_ids))
    target_ids = _target_unit_ids_from_rule_ir_keyword_requirements(
        rule_ir=rule_ir,
        army=army,
    )
    if target_ids:
        return target_ids
    raise GameLifecycleError("Generic detachment record is not supported by runtime.")


def _unit_is_spectacle_of_slaughter_detachment_target(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    return SPECTACLE_OF_SLAUGHTER_UNIT_KEYWORD in (*unit.keywords, *unit.faction_keywords)


def _unit_is_more_dakka_detachment_target(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    if MORE_DAKKA_FACTION_KEYWORD not in unit.faction_keywords:
        return False
    return bool({"INFANTRY", "WALKER"}.intersection(unit.keywords))


def _unit_is_court_of_the_phoenician_detachment_target(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    return COURT_OF_THE_PHOENICIAN_FACTION_KEYWORD in (
        *unit.keywords,
        *unit.faction_keywords,
    )


def _unit_is_shadow_legion_detachment_target(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    return _canonical_keyword(SHADOW_LEGION_KEYWORD) in {
        _canonical_keyword(keyword) for keyword in (*unit.keywords, *unit.faction_keywords)
    }


def _unit_is_blood_legion_detachment_target(unit: UnitInstance) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    faction_keywords = {_canonical_keyword(keyword) for keyword in unit.faction_keywords}
    keywords = {_canonical_keyword(keyword) for keyword in unit.keywords}
    return (
        _canonical_keyword(BLOOD_LEGION_FACTION_KEYWORD) in faction_keywords
        and _canonical_keyword(BLOOD_LEGION_KEYWORD) in keywords
    )


def _target_unit_ids_from_rule_ir_keyword_requirements(
    *,
    rule_ir: RuleIR,
    army: ArmyDefinition,
) -> tuple[str, ...]:
    if type(rule_ir) is not RuleIR:
        raise GameLifecycleError("Generic detachment keyword target lookup requires RuleIR.")
    if type(army) is not ArmyDefinition:
        raise GameLifecycleError("Generic detachment keyword target lookup requires army.")
    requirements = _unit_keyword_requirements_from_rule_ir(rule_ir)
    target_ids = {
        unit.unit_instance_id
        for unit in army.units
        if any(_unit_matches_keyword_requirement(unit, requirement) for requirement in requirements)
    }
    return tuple(sorted(target_ids))


def _record_has_keyword_scoped_advance_reroll(
    *,
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
) -> bool:
    if type(record) is not _Phase17FExecutionRecord:
        raise GameLifecycleError("Generic detachment binding shape requires execution record.")
    if type(rule_ir) is not RuleIR:
        raise GameLifecycleError("Generic detachment binding shape requires RuleIR.")
    if _ADVANCE_ROLL_REROLL_CONSUMER_ID not in record.runtime_consumer_ids:
        return False
    if not rule_ir.is_supported or len(rule_ir.clauses) != 1:
        return False
    clause = rule_ir.clauses[0]
    if (
        clause.template_id != _REROLL_PERMISSION_TEMPLATE_ID
        or clause.trigger is None
        or clause.trigger.kind is not RuleTriggerKind.DICE_ROLL
        or clause.conditions
        or clause.target is None
        or clause.target.kind is not RuleTargetKind.THIS_UNIT
        or clause.target.parameters
        or clause.duration is None
        or clause.duration.kind is not RuleDurationKind.PERMANENT
        or len(clause.effects) != 1
        or clause.effects[0].kind is not RuleEffectKind.REROLL_PERMISSION
    ):
        return False
    trigger_parameters = parameter_payload(clause.trigger.parameters)
    if set(trigger_parameters) != {"roll_type"}:
        return False
    if trigger_parameters["roll_type"] not in {"advance", "advance_roll"}:
        return False
    effect_parameters = parameter_payload(clause.effects[0].parameters)
    if set(effect_parameters) - {
        "roll_type",
        "timing_window",
        *_ADVANCE_REROLL_KEYWORD_PARAMETER_KEYS,
    }:
        return False
    if effect_parameters.get("roll_type") not in {"advance", "advance_roll"}:
        return False
    if effect_parameters.get("timing_window") != "after_advance_roll":
        return False
    return _unit_keyword_requirement_from_parameters(effect_parameters) is not None


def _unit_keyword_requirements_from_rule_ir(
    rule_ir: RuleIR,
) -> tuple[_UnitKeywordRequirement, ...]:
    requirements: list[_UnitKeywordRequirement] = []
    seen: set[_UnitKeywordRequirement] = set()
    for clause in rule_ir.clauses:
        if clause.target is None or clause.target.kind is not RuleTargetKind.THIS_UNIT:
            continue
        for effect in clause.effects:
            requirement = _unit_keyword_requirement_from_parameters(
                parameter_payload(effect.parameters)
            )
            if requirement is None or requirement in seen:
                continue
            seen.add(requirement)
            requirements.append(requirement)
    return tuple(requirements)


def _unit_keyword_requirement_from_parameters(
    parameters: Mapping[str, RuleParameterValue],
) -> _UnitKeywordRequirement | None:
    required_keywords = _keyword_values_from_parameters(
        parameters=parameters,
        singular_key="required_keyword",
        sequence_key="required_keyword_sequence",
    )
    required_faction_keywords = _keyword_values_from_parameters(
        parameters=parameters,
        singular_key="required_faction_keyword",
        sequence_key="required_faction_keyword_sequence",
    )
    required_keyword_any = _required_keyword_any_values(parameters)
    excluded_keywords = _keyword_values_from_parameters(
        parameters=parameters,
        singular_key="excluded_keyword",
        sequence_key="excluded_keyword_sequence",
    )
    if (
        not required_keywords
        and not required_faction_keywords
        and required_keyword_any is None
        and not excluded_keywords
    ):
        return None
    return _UnitKeywordRequirement(
        required_keywords=required_keywords,
        required_faction_keywords=required_faction_keywords,
        required_keyword_any=required_keyword_any,
        excluded_keywords=excluded_keywords,
    )


def _keyword_values_from_parameters(
    *,
    parameters: Mapping[str, RuleParameterValue],
    singular_key: str,
    sequence_key: str,
) -> tuple[str, ...]:
    values: list[str] = []
    singular = parameters.get(singular_key)
    if singular is not None:
        if type(singular) is not str:
            raise GameLifecycleError(f"Generic detachment {singular_key} must be a string.")
        values.append(singular)
    sequence = parameters.get(sequence_key)
    if sequence is not None:
        if type(sequence) is not tuple:
            raise GameLifecycleError(f"Generic detachment {sequence_key} must be a tuple.")
        for item in sequence:
            if type(item) is not str:
                raise GameLifecycleError(f"Generic detachment {sequence_key} must contain strings.")
            values.append(item)
    return tuple(values)


def _required_keyword_any_values(
    parameters: Mapping[str, RuleParameterValue],
) -> tuple[str, ...] | None:
    raw_value = parameters.get("required_keyword_any")
    if raw_value is None:
        return None
    if type(raw_value) is not tuple:
        raise GameLifecycleError("Generic detachment required_keyword_any must be a tuple.")
    if not raw_value:
        raise GameLifecycleError("Generic detachment required_keyword_any must not be empty.")
    values: list[str] = []
    for item in raw_value:
        if type(item) is not str:
            raise GameLifecycleError("Generic detachment required_keyword_any item is invalid.")
        values.append(item)
    return tuple(values)


def _unit_matches_keyword_requirement(
    unit: UnitInstance,
    requirement: _UnitKeywordRequirement,
) -> bool:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Generic detachment target requires UnitInstance.")
    faction_keywords = {_canonical_keyword(keyword) for keyword in unit.faction_keywords}

    def matches(keyword: str) -> bool:
        return keyword_inventory_contains(
            keywords=unit.keywords,
            keyword=keyword,
            name_keywords=unit_datasheet_name_keywords(unit),
            normalizer=_canonical_keyword,
        )

    if not all(matches(keyword) for keyword in requirement.required_keywords):
        return False
    if not all(
        _canonical_keyword(keyword) in faction_keywords
        for keyword in requirement.required_faction_keywords
    ):
        return False
    if requirement.required_keyword_any is not None and not any(
        matches(keyword) for keyword in requirement.required_keyword_any
    ):
        return False
    return not any(
        matches(keyword) or _canonical_keyword(keyword) in faction_keywords
        for keyword in requirement.excluded_keywords
    )


def _expected_effect_ids(
    *,
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
    player_id: str,
) -> tuple[str, ...]:
    return tuple(
        sorted(
            _detachment_effect_id(
                record=record,
                rule_ir=rule_ir,
                player_id=player_id,
                clause_id=clause.clause_id,
            )
            for clause in rule_ir.clauses
            if clause.effects
        )
    )


def _detachment_effect_id(
    *,
    record: _Phase17FExecutionRecord,
    rule_ir: RuleIR,
    player_id: str,
    clause_id: str,
) -> str:
    player = _validate_identifier("player_id", player_id)
    suffix = _validate_identifier("clause_suffix", clause_id.rsplit(":", 1)[-1])
    descriptor = _validate_identifier("coverage_descriptor_id", record.coverage_descriptor_id)
    return _validate_identifier(
        "generic_detachment_effect_id",
        f"rule-effect:{rule_ir.ir_hash()[:16]}:{descriptor}:{player}:{suffix}",
    )


def _payload_string(payload: dict[str, JsonValue], key: str) -> str:
    value = payload.get(key)
    if type(value) is not str:
        raise GameLifecycleError(f"Generic detachment effect payload requires {key}.")
    return _validate_identifier(key, value)


def _canonical_keyword(value: str) -> str:
    return value.strip().upper().replace("_", " ").replace("-", " ")


_validate_identifier = IdentifierValidator(GameLifecycleError)
