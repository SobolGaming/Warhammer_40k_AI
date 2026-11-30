from warhammer40k_core.core.ruleset_descriptor import BattlePhaseKind
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.catalog_charge_roll_modifiers import (
    enhancement_charge_roll_modifier_binding,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementUnitKeywordGrant,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleIR
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_vessels_enhancements_2026_09 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:vessels_of_wrath:enhancements"
MOBILE_EFFECT_ID = f"{source.GATEWAYS_TO_GLORY_SOURCE_ID}:movement-keyword"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        ability_records=(
            _catalog_record(
                enhancement_id=source.ARCHSLAUGHTERER_ID,
                name="Archslaughterer",
                rule=source.archslaughterer_rule_ir(),
                timing=AbilityTimingDescriptor(
                    trigger_kind=TimingTriggerKind.DURING_PHASE,
                    phase=BattlePhaseKind.COMMAND,
                ),
            ),
        ),
        charge_roll_modifier_bindings=(
            enhancement_charge_roll_modifier_binding(
                enhancement_id=source.GATEWAYS_TO_GLORY_ID,
                rule_ir=source.gateways_to_glory_charge_rule_ir(),
            ),
        ),
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=MOBILE_EFFECT_ID,
                source_id=source.GATEWAYS_TO_GLORY_SOURCE_ID,
                enhancement_id=source.GATEWAYS_TO_GLORY_ID,
                handler=_mobile_grant,
            ),
        ),
    )


def _catalog_record(
    *, enhancement_id: str, name: str, rule: RuleIR, timing: AbilityTimingDescriptor
) -> AbilityCatalogRecord:
    (clause,) = rule.clauses
    return AbilityCatalogRecord(
        record_id=rule.rule_id,
        definition=AbilityDefinition(
            ability_id=enhancement_id,
            name=name,
            source_id=rule.source_id,
            when_descriptor="September Faction Pack timing.",
            effect_descriptor=rule.normalized_text,
            restrictions_descriptor="Assigned Enhancement bearer.",
            timing=timing,
            handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
            replay_payload=validate_json_value(
                {"rule_ir": rule.to_payload(), "runtime_clause_id": clause.clause_id}
            ),
        ),
        source_kind=AbilitySourceKind.ENHANCEMENT,
        faction_id=source.WORLD_EATERS_FACTION_ID,
        detachment_id=source.VESSELS_OF_WRATH_ID,
    )


def _mobile_grant(context: EnhancementEffectContext) -> tuple[EnhancementUnitKeywordGrant, ...]:
    if len(context.target_unit.own_models) != 1:
        raise GameLifecycleError("Gateways to Glory requires a single-model Prince bearer.")
    return (
        EnhancementUnitKeywordGrant(
            effect_id=MOBILE_EFFECT_ID,
            source_id=source.GATEWAYS_TO_GLORY_SOURCE_ID,
            enhancement_id=source.GATEWAYS_TO_GLORY_ID,
            target_unit_instance_id=context.target_unit.unit_instance_id,
            keyword=source.GATEWAYS_MOVEMENT_KEYWORD,
        ),
    )
