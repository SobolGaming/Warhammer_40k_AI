from __future__ import annotations

from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.attack_allocation_reaction import ATTACK_ALLOCATED_TARGET_IDS_KEY
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.mortal_wound_stratagems import TARGET_IDS_KEY
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    StratagemCatalogRecord,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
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
from . import embrace_the_pain, unbound_arrogance

DETACHMENT_ID = unbound_arrogance.DETACHMENT_ID
PROTECTION_OF_THE_DARK_PRINCE_ID = "000010015002"
UNSHAKEABLE_OPPONENTS_ID = "000010015003"
MARTIAL_PERFECTION_ID = "000010015005"
ARMOUR_OF_ABHORRENCE_ID = "000010015007"


CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:coterie_of_the_conceited:stratagems:scaffold"
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        unit_destroyed_hook_bindings=(unbound_arrogance.binding(),),
        shooting_target_restriction_hook_bindings=(embrace_the_pain.shooting_binding(),),
        stratagem_records=(
            *unbound_arrogance.records(),
            embrace_the_pain.record(),
            *(
                _protection_record(trigger, target_key)
                for trigger, target_key in (
                    (TimingTriggerKind.MORTAL_WOUND_ALLOCATED, TARGET_IDS_KEY),
                    (TimingTriggerKind.ATTACK_ALLOCATED, ATTACK_ALLOCATED_TARGET_IDS_KEY),
                )
            ),
            _unshakeable_opponents_record(),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=MARTIAL_PERFECTION_ID,
                phase=BattlePhase.FIGHT,
                trigger=TimingTriggerKind.DURING_PHASE,
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=ARMOUR_OF_ABHORRENCE_ID,
                phase=BattlePhase.SHOOTING,
                opponent_turn=True,
            ),
            stratagem_record(
                detachment_id=DETACHMENT_ID,
                stratagem_id=ARMOUR_OF_ABHORRENCE_ID,
                phase=BattlePhase.FIGHT,
            ),
        ),
    )


def _unshakeable_opponents_record() -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=UNSHAKEABLE_OPPONENTS_ID,
        phase=BattlePhase.COMMAND,
        trigger=TimingTriggerKind.DURING_PHASE,
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Unshakeable Opponents requires a source rule.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (binding,) = rule.clauses
    effect_text = (
        "Until the end of the turn, each time a model in your unit makes an attack, "
        "you can ignore any or all modifiers to the following: that attack's Ballistic "
        "Skill or Weapon Skill characteristic; the Hit roll; the Wound roll."
    )
    span_start = len(rule.normalized_text) + 1
    span = TextSpan(start=span_start, end=span_start + len(effect_text), text=effect_text)
    effect = replace(
        binding,
        clause_id=f"{rule.rule_id}:modifier-ignore",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.GRANT_ABILITY,
                source_span=span,
                parameters=(
                    RuleParameter("ability", "modifier_ignore_permission"),
                    RuleParameter("attack_role", "attacker"),
                    RuleParameter("selection", "any_or_all"),
                    RuleParameter(
                        "modifier_kinds",
                        (
                            "ballistic_skill_characteristic",
                            "weapon_skill_characteristic",
                            "hit_roll",
                            "wound_roll",
                        ),
                    ),
                ),
            ),
        ),
        duration=RuleDuration(
            kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            source_span=span,
            parameters=(RuleParameter("endpoint", "turn"),),
        ),
    )
    rule = replace(
        rule,
        normalized_text=f"{rule.normalized_text} {effect_text}",
        clauses=(binding, effect),
    )
    return replace(
        record,
        definition=replace(
            definition,
            effect_payload={
                **payload,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
    )


def _protection_record(trigger: TimingTriggerKind, target_key: str) -> StratagemCatalogRecord:
    record = stratagem_record(
        detachment_id=DETACHMENT_ID,
        stratagem_id=PROTECTION_OF_THE_DARK_PRINCE_ID,
        phase=None,
        trigger=trigger,
        target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    )
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError("Protection of the Dark Prince requires a source rule.")
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload["rule_ir"]))
    (target,) = rule.clauses
    text = (
        "Until the end of the phase, models in your unit have the Feel No Pain 6+ ability, "
        "and the Feel No Pain 4+ ability against mortal wounds."
    )
    start = len(rule.normalized_text) + 1
    span = TextSpan(start=start, end=start + len(text), text=text)
    grant = replace(
        target,
        clause_id=f"{rule.rule_id}:feel-no-pain",
        source_span=span,
        effects=(
            RuleEffectSpec(
                kind=RuleEffectKind.GRANT_ABILITY,
                source_span=span,
                parameters=(
                    RuleParameter("ability", "mortal_feel_no_pain"),
                    RuleParameter("threshold", 4),
                    RuleParameter("attack_threshold", 6),
                ),
            ),
        ),
        duration=RuleDuration(
            kind=RuleDurationKind.UNTIL_TIMING_ENDPOINT,
            source_span=span,
            parameters=(RuleParameter("endpoint", "phase"),),
        ),
    )
    rule = replace(
        rule,
        normalized_text=f"{rule.normalized_text} {text}",
        clauses=(target, grant),
    )
    return replace(
        record,
        record_id=f"{record.record_id}:{trigger.value}",
        definition=replace(
            definition,
            effect_payload={
                **payload,
                TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: target_key,
                "rule_ir": validate_json_value(rule.to_payload()),
            },
        ),
    )
