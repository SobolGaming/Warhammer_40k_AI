"""Bind Sanctic activation and attack-target restrictions to the generic gates."""

from dataclasses import replace

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import (
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleParameter

CONTRIBUTION_ID = ":".join(
    (
        "warhammer_40000_11th",
        "grey_knights",
        "detachment",
        "sanctic_spearhead",
        "stratagems",
        "scaffold",
    )
)
_ORIGINAL_IR = "0b11ed5ac922ee00f5564446882999dbe60239d29879090508806c3b6fc5a3ca"


def runtime_contribution() -> RuntimeContentContribution:
    records = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == "sanctic-spearhead"
        and row.definition.stratagem_id == "000010361003"
    )
    if len(records) != 2 or {r.definition.timing.phase for r in records} != {
        BattlePhase.SHOOTING,
        BattlePhase.FIGHT,
    }:
        raise GameLifecycleError("Sanctic Wound modifier phase inventory drift.")
    bound: list[StratagemCatalogRecord] = []
    for record in records:
        definition = record.definition
        payload = definition.effect_payload
        rule = rule_ir_from_execution_payload(payload)
        if (
            not isinstance(payload, dict)
            or rule.ir_hash() != _ORIGINAL_IR
            or rule.source_id != definition.source_id
        ):
            raise GameLifecycleError("Sanctic Wound modifier source drift.")
        recipient, attack = rule.clauses
        (effect,) = attack.effects
        if effect.kind is not RuleEffectKind.MODIFY_DICE_ROLL or effect.parameters != (
            RuleParameter("delta", 1),
            RuleParameter("roll_type", "wound"),
        ):
            raise GameLifecycleError("Sanctic Wound modifier effect drift.")
        # The disjunction applies to the enemy of each attack, independently
        # of the friendly recipient selected when the Stratagem was paid.
        gated = replace(
            effect,
            parameters=(
                *effect.parameters,
                RuleParameter("target_keywords_any", ("MONSTER", "VEHICLE")),
            ),
        )
        projected = replace(rule, clauses=(recipient, replace(attack, effects=(gated,))))
        # Both Fight turns are legal. Only Shooting requires our turn.
        shooting = definition.timing.phase is BattlePhase.SHOOTING
        target_spec = replace(
            definition.target_spec,
            target_policy_id=NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID
            if shooting
            else NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
            required_faction_keywords=("GREY KNIGHTS",),
        )
        bound.append(
            replace(
                record,
                definition=replace(
                    definition,
                    timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
                    target_spec=target_spec,
                    effect_payload={
                        **payload,
                        "requires_own_turn": shooting,
                        "rule_ir": validate_json_value(projected.to_payload()),
                    },
                ),
            )
        )
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID, stratagem_records=tuple(bound)
    )
