"""Profile-scoped Stabilisation Talons for the enrolled December Havoc assembly."""

from warhammer40k_core.core.range_profiles import RangeProfileKind
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.catalog_modifier_ignore import ModifierIgnoreKind
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    parameters_from_pairs,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_sources_v1008 as sources,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    shadow_legion_allies_v1008 as allies,
)

from .stock_allies import StockAbility

_RULE = StockAbility("havocs", "stabilisation-talons")


def records() -> tuple[AbilityCatalogRecord, ...]:
    """Bind each physical bearer to its equipped ranged profiles, never its melee weapon."""
    (row,) = (a for a in allies.assemblies().allies if a.sheet.datasheet_id == _RULE.sheet)
    descriptor = _RULE.descriptor()
    text = descriptor.effect_description
    (observation,) = (
        o
        for o in sources.source_audit(allies.AUDIT_ID).observations
        if o.source_id == "faction-app:chaos-space-marines:datasheet:havocs"
    )
    if (
        text
        != (
            "Each time a model in this unit makes an attack with a ranged weapon, "
            "you can ignore any or all modifiers to the Hit roll and any or all "
            "modifiers to the Ballistic Skill characteristic of that weapon."
        )
        or observation.operative_text.count(f"{descriptor.name}\n\n{text}\n") != 1
        or row.sheet.attachment_eligibilities
    ):
        raise GameLifecycleError("December Havoc stock ability or formation drifted.")
    source = descriptor.source_id + ":stabilisation-talons"
    span = TextSpan(text, 0, len(text))
    clause = RuleClause(
        clause_id=source + ":clause:001",
        source_span=span,
        target=RuleTargetSpec(RuleTargetKind.THIS_MODEL, span),
        duration=RuleDuration(RuleDurationKind.WHILE_CONDITION_TRUE, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.GRANT_ABILITY,
                span,
                parameters_from_pairs(
                    (
                        ("ability", "modifier_ignore_permission"),
                        ("selection", "any_or_all"),
                        (
                            "modifier_kinds",
                            (
                                ModifierIgnoreKind.HIT_ROLL.value,
                                ModifierIgnoreKind.BALLISTIC_SKILL_CHARACTERISTIC.value,
                            ),
                        ),
                    )
                ),
            ),
        ),
    )
    ir = RuleIR(
        rule_id=source + ":rule",
        source_id=source,
        parser_version="shadow-legion-stock-v1008-v1",
        normalized_text=text,
        clauses=(clause,),
    )
    definition = AbilityDefinition(
        ability_id=descriptor.ability_id,
        name=descriptor.name,
        source_id=source,
        when_descriptor="When this model makes a ranged attack",
        effect_descriptor=text,
        restrictions_descriptor="Equipped ranged profile only",
        timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.PASSIVE_QUERY),
        handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
        replay_payload=validate_json_value({"rule_ir": ir.to_payload()}),
    )
    return tuple(
        AbilityCatalogRecord(
            record_id=descriptor.ability_id + ":" + profile.profile_id,
            definition=definition,
            source_kind=AbilitySourceKind.DATASHEET,
            datasheet_id=row.sheet.datasheet_id,
            wargear_id=gear.wargear_id,
            weapon_profile_id=profile.profile_id,
        )
        for gear in row.wargear
        for profile in gear.weapon_profiles
        if profile.range_profile.kind is RangeProfileKind.DISTANCE
    )
