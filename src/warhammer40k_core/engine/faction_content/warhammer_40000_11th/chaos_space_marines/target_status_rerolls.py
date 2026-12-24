"""Project the reviewed v1008 attack-recipient gate on the pinned activation IR."""

from dataclasses import replace

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.generic_rule_strength_constraints import (
    TARGET_CONSTRAINT_TARGET_UNIT_SHOCKED_OR_BELOW_HALF,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rule_execution import rule_ir_from_execution_payload
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import (
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleParameter


def target_status_rerolls(
    *, detachment: str, card: str, phases: tuple[BattlePhase, ...], original_hash: str
) -> tuple[StratagemCatalogRecord, ...]:
    # Overrides replace all phases of the same gameplay key. Admit the exact set.
    records = tuple(
        r
        for r in source_backed_detachment_stratagem_activation_records()
        if r.detachment_id == detachment and r.definition.stratagem_id == card
    )
    if len(records) != len(phases) or {r.definition.timing.phase for r in records} != set(phases):
        raise GameLifecycleError("Attack reroll phase inventory drift.")
    bound: list[StratagemCatalogRecord] = []
    for record in records:
        definition = record.definition
        payload = definition.effect_payload
        rule = rule_ir_from_execution_payload(payload)
        if (
            not isinstance(payload, dict)
            or rule.ir_hash() != original_hash
            or rule.source_id != definition.source_id
        ):
            raise GameLifecycleError("Attack reroll activation source drift.")
        target, attack = rule.clauses
        # Payment targets our Infantry. The status test belongs on each enemy
        # attack target, not on the friendly unit when this effect is recorded.
        effects = tuple(
            replace(
                effect,
                parameters=(
                    *effect.parameters,
                    RuleParameter("target_allegiance", "enemy"),
                    RuleParameter(
                        "target_constraint", TARGET_CONSTRAINT_TARGET_UNIT_SHOCKED_OR_BELOW_HALF
                    ),
                ),
            )
            for effect in attack.effects
        )
        projected = replace(rule, clauses=(target, replace(attack, effects=effects)))
        shooting = definition.timing.phase is BattlePhase.SHOOTING
        spec = replace(
            definition.target_spec,
            target_policy_id=NOT_SELECTED_TO_SHOOT_TARGET_POLICY_ID
            if shooting
            else NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
            required_faction_keywords=("HERETIC ASTARTES",),
        )
        bound.append(
            replace(
                record,
                definition=replace(
                    definition,
                    timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
                    target_spec=spec,
                    effect_payload={
                        **payload,
                        "requires_own_turn": shooting,
                        "rule_ir": validate_json_value(projected.to_payload()),
                    },
                ),
            )
        )
    return tuple(bound)
