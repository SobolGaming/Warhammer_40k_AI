"""Build ordinary RuleIR activations from reviewed v1008 card fields."""

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleParameter,
    RuleTargetKind,
    RuleTargetSpec,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.ec_detachments_v1008 import (
    CARDS,
    Card,
)


def _rule(
    card: Card, kind: RuleEffectKind, parameters: tuple[RuleParameter, ...], endpoint: str
) -> RuleIR:
    text = f"{card.target}\n{card.when}\n{card.effect}"
    target = TextSpan(start=0, end=len(card.target), text=card.target)
    effect = TextSpan(start=len(text) - len(card.effect), end=len(text), text=card.effect)
    # The phase is the outer expiry boundary. Single-activation effects also
    # retire at completion of the triggering sequence.
    duration = (
        None
        if kind is RuleEffectKind.PLACEMENT_PERMISSION or endpoint == "instant"
        else RuleDuration(
            kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            source_span=effect,
            parameters=(RuleParameter("endpoint", endpoint),),
        )
    )
    return RuleIR(
        rule_id=card.source_id,
        source_id=card.source_id,
        normalized_text=text,
        parser_version="v1008-reviewed",
        clauses=(
            RuleClause(
                clause_id=f"{card.source_id}:target",
                source_span=target,
                target=RuleTargetSpec(kind=RuleTargetKind.FRIENDLY_UNIT, source_span=target),
                template_id="phase17s:stratagem-activation-target-binding",
            ),
            RuleClause(
                clause_id=f"{card.source_id}:effect",
                source_span=effect,
                effects=(RuleEffectSpec(kind=kind, source_span=effect, parameters=parameters),),
                duration=duration,
            ),
        ),
    )


def activation(
    key: str,
    *,
    phase: BattlePhase,
    trigger: TimingTriggerKind,
    policy: str,
    keyword: str | None,
    kind: RuleEffectKind,
    parameters: tuple[RuleParameter, ...],
    metadata: dict[str, JsonValue],
    endpoint: str = "phase",
    cards: tuple[Card, ...] = CARDS,
    category: StratagemCategory = StratagemCategory.STRATEGIC_PLOY,
) -> StratagemCatalogRecord:
    (card,) = (row for row in cards if row.key == key)
    rule = _rule(card, kind, parameters, endpoint)
    return StratagemCatalogRecord(
        record_id=f"{card.source_id}:{phase.value}",
        definition=StratagemDefinition(
            stratagem_id=key,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=category,
            when_descriptor=card.when,
            target_descriptor=card.target,
            effect_descriptor=card.effect,
            restrictions_descriptor=card.target,
            timing=StratagemTimingDescriptor(trigger_kind=trigger, phase=phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=policy,
                required_keywords=() if keyword is None else (keyword,),
                required_faction_keywords=("EMPEROR'S CHILDREN",),
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload={**metadata, "rule_ir": validate_json_value(rule.to_payload())},
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=card.detachment,
    )
