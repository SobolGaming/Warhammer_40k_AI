from __future__ import annotations

from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.engaged_attack_target_restriction import (
    ENGAGED_ATTACK_TARGET_STATUS,
    restrict_compelled_attack_targets,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagem_timing_candidates import FIGHT_START_STRATAGEM_KEY
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.target_restriction_hooks import (
    ShootingTargetRestrictionContext,
    ShootingTargetRestrictionHookBinding,
    TargetRestriction,
)
from warhammer40k_core.rules.parsed_tokens import TextSpan
from warhammer40k_core.rules.rule_ir import (
    RuleDuration,
    RuleDurationKind,
    RuleEffectKind,
    RuleEffectSpec,
    RuleIR,
    RuleIRPayload,
    RuleParameter,
)

from ..activation import stratagem_record

STRATAGEM_ID = "000010015004"
DETACHMENT_ID = "coterie-of-the-conceited"
SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:stratagem:emperors-children:"
    f"{DETACHMENT_ID}:{STRATAGEM_ID}"
)
_SHOOTING_HOOK_ID = f"{SOURCE_ID}:shooting-target-restriction"


def record() -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=STRATAGEM_ID,
        phase=BattlePhase.FIGHT,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict) or definition.source_id != SOURCE_ID:
        raise GameLifecycleError("Embrace the Pain source identity drift.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (binding,) = rule.clauses
    text = (
        "Until the end of the phase, each time an enemy model within Engagement Range of your "
        "unit selects targets, it must select your unit as the target of its attacks."
    )
    start = len(rule.normalized_text) + 1
    span = TextSpan(start=start, end=start + len(text), text=text)
    effect_clause = replace(
        binding,
        clause_id=f"{rule.rule_id}:compelled-attack-target",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.SET_CONTEXTUAL_STATUS,
                source_span=span,
                parameters=(RuleParameter("status", ENGAGED_ATTACK_TARGET_STATUS),),
            ),
        ),
        duration=RuleDuration(
            kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            source_span=span,
            parameters=(RuleParameter("endpoint", "phase"),),
        ),
    )
    rule = replace(
        rule, normalized_text=f"{rule.normalized_text} {text}", clauses=(binding, effect_clause)
    )
    return replace(
        record,
        definition=replace(
            definition,
            effect_payload={
                **payload,
                FIGHT_START_STRATAGEM_KEY: True,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
    )


def shooting_binding() -> ShootingTargetRestrictionHookBinding:
    return ShootingTargetRestrictionHookBinding(
        hook_id=_SHOOTING_HOOK_ID, source_id=SOURCE_ID, handler=_shooting_target_restriction
    )


def _shooting_target_restriction(
    context: ShootingTargetRestrictionContext,
) -> TargetRestriction | None:
    model_id = context.attacker_model_instance_id
    if model_id is None:
        return None
    if restrict_compelled_attack_targets(
        state=context.state,
        attacking_model_instance_id=model_id,
        legal_target_ids=(context.target_unit_instance_id,),
    ):
        return None
    return TargetRestriction(
        hook_id=_SHOOTING_HOOK_ID,
        source_id=SOURCE_ID,
        violation_code="compelled_attack_target_while_engaged",
        message="This model must select the unit compelling its attacks while engaged.",
        replay_payload={"attacking_model_instance_id": model_id},
    )
