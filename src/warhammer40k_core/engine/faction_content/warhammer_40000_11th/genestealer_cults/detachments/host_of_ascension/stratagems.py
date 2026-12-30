from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
)
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleClause,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRPayload,
    RuleParameter,
)

CONTRIBUTION_ID = "40k-app-v1008:genestealer-cults:host-of-ascension:stratagems"
_SOURCE = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:"
    "genestealer-cults:host-of-ascension:000009068006"
)


def runtime_contribution() -> RuntimeContentContribution:
    (record,) = (
        r
        for r in source_backed_detachment_stratagem_activation_records()
        if r.definition.source_id == _SOURCE
    )
    d = record.definition
    payload = d.effect_payload
    if not isinstance(payload, dict):
        raise TypeError("Missing activation profile")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (target,) = rule.clauses
    text = d.effect_descriptor
    pos = len(rule.normalized_text) + 1
    span = TextSpan(start=pos, end=pos + len(text), text=text)
    move = RuleClause(
        clause_id=f"{rule.rule_id}:leave-battlefield",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.PLACEMENT_PERMISSION,
                source_span=span,
                parameters=(
                    RuleParameter("placement_kind", "strategic_reserves"),
                    RuleParameter("operation", "remove_to_reserves"),
                    RuleParameter("reserve_origin", "during_battle_stratagem"),
                ),
            ),
        ),
    )
    ir = replace(rule, clauses=(target, move), normalized_text=rule.normalized_text + " " + text)
    updated = replace(
        d,
        target_spec=replace(
            d.target_spec,
            required_faction_keywords=("GENESTEALER CULTS",),
            target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
        ),
        effect_payload={
            **payload,
            "declare_fight_end_stratagem_window": True,
            "requires_opponent_turn": True,
            "target_forbidden_if_within_engagement_range": True,
            "rule_ir": validate_json_value(ir.to_payload()),
        },
    )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID, stratagem_records=(replace(record, definition=updated),)
    )
