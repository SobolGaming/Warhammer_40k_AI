"""Dark Ritual uses the owner's Command window and the ordinary per-unit effect ledger."""

from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.advance_eligibility_hooks import (
    AdvanceEligibilityContext,
    AdvanceEligibilityGrant,
    AdvanceEligibilityHookBinding,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.generic_rule_attack_hooks import generic_rule_matching_unit_effects
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleCondition,
    RuleConditionKind,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleTargetKind,
    RuleTargetSpec,
    RuleTrigger,
    RuleTriggerKind,
    parameters_from_pairs,
)

from .stock_allies import StockAbility

_RULE = StockAbility("dark-commune", "dark-ritual")
_SOURCE = _RULE.source + ":dark-ritual"
_ADVANCE = _RULE.ability + ":advance"


def record() -> AbilityCatalogRecord:
    descriptor = _RULE.descriptor()
    text = descriptor.effect_description
    if text != (
        "Once per battle, in your Command phase, if this unit contains a CULT DEMAGOGUE model, "
        "it can use this ability. If it does, until the end of the turn, this unit can declare "
        "a charge in a turn in which it Advanced and each time a model in this unit makes an "
        "attack, add 1 to the Hit roll and add 1 to the Wound roll."
    ):
        raise GameLifecycleError("Dark Ritual differs from the enrolled December text.")
    span = TextSpan(text, 0, len(text))
    clause = RuleClause(
        clause_id=_SOURCE + ":command",
        source_span=span,
        trigger=RuleTrigger(
            RuleTriggerKind.TIMING_WINDOW,
            span,
            parameters_from_pairs(
                (
                    ("phase", "command"),
                    ("edge", "during"),
                    ("owner", "self"),
                    ("optional", True),
                    ("required_source_profile", _RULE.sheet + ":cult-demagogue"),
                )
            ),
        ),
        conditions=(
            RuleCondition(
                RuleConditionKind.FREQUENCY_LIMIT,
                span,
                parameters_from_pairs(
                    (
                        ("activation_kind", "optional_ability_use"),
                        ("usage_subject", "this_unit"),
                        ("scope", "battle"),
                        ("max_uses", 1),
                    )
                ),
            ),
        ),
        target=RuleTargetSpec(RuleTargetKind.THIS_UNIT, span),
        effects=(
            RuleEffectSpec(
                RuleEffectKind.GRANT_ABILITY,
                span,
                parameters_from_pairs((("ability", "can_advance_and_charge"),)),
            ),
            *(
                RuleEffectSpec(
                    RuleEffectKind.MODIFY_DICE_ROLL,
                    span,
                    parameters_from_pairs((("roll_type", kind), ("delta", 1))),
                )
                for kind in ("hit", "wound")
            ),
        ),
        duration=RuleDuration(
            RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            span,
            parameters_from_pairs((("endpoint", "turn"), ("boundary", "end"))),
        ),
    )
    ir = RuleIR(
        rule_id=_SOURCE + ":rule",
        source_id=_SOURCE,
        normalized_text=text,
        parser_version="shadow-legion-stock-v1008-v1",
        clauses=(clause,),
    )
    return AbilityCatalogRecord(
        record_id=_RULE.ability + ":command",
        source_kind=AbilitySourceKind.DATASHEET,
        datasheet_id=_RULE.sheet,
        definition=AbilityDefinition(
            ability_id=descriptor.ability_id,
            name=descriptor.name,
            source_id=_SOURCE,
            when_descriptor="In your Command phase",
            effect_descriptor=text,
            restrictions_descriptor="Once per battle per unit containing its Cult Demagogue",
            timing=AbilityTimingDescriptor(
                trigger_kind=TimingTriggerKind.DURING_PHASE, phase=BattlePhase.COMMAND
            ),
            handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
            replay_payload=validate_json_value({"rule_ir": ir.to_payload()}),
        ),
    )


def _advance(context: AdvanceEligibilityContext) -> AdvanceEligibilityGrant | None:
    state = context.state
    if (
        state.current_battle_phase != BattlePhase.MOVEMENT
        or state.active_player_id != context.player_id
        or state.battle_round != context.battle_round
        or not any(e.source_rule_id == _SOURCE for e in state.persisting_effects)
    ):
        return None
    for item in generic_rule_matching_unit_effects(
        state=state,
        unit_instance_id=context.unit_instance_id,
        effect_kind=RuleEffectKind.GRANT_ABILITY,
    ):
        if (
            item.source_id == _SOURCE
            and item.persisting_effect.owner_player_id == context.player_id
            and item.parameters.get("ability") == "can_advance_and_charge"
        ):
            return AdvanceEligibilityGrant(
                hook_id=_ADVANCE,
                source_id=_SOURCE,
                can_shoot=False,
                can_declare_charge=True,
                replay_payload={
                    "effect_id": item.persisting_effect.effect_id,
                    "source_ability_id": _RULE.ability,
                },
            )
    return None


def advance_binding() -> AdvanceEligibilityHookBinding:
    return AdvanceEligibilityHookBinding(_ADVANCE, _SOURCE, _advance)
