from __future__ import annotations

from dataclasses import replace
from typing import cast

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleIR, RuleIRPayload, RuleParameter

_FACTION_KEYWORD = "EMPEROR'S CHILDREN"


def stratagem_record(
    *,
    detachment_id: str,
    stratagem_id: str,
    phase: BattlePhase | None,
    trigger: TimingTriggerKind | None = None,
    target_policy_id: str | None = None,
    own_turn: bool = False,
    opponent_turn: bool = False,
    incoming_roll_modifier: bool = False,
) -> StratagemCatalogRecord:
    """Bind a retained activation profile to its native timing and faction."""
    matches = tuple(
        record
        for record in source_backed_detachment_stratagem_activation_records()
        if record.detachment_id == detachment_id
        and record.definition.stratagem_id == stratagem_id
        and record.definition.timing.phase is phase
    )
    if len(matches) != 1:
        raise GameLifecycleError(f"Expected one activation profile for {stratagem_id}/{phase}.")
    (record,) = matches
    definition = record.definition
    payload = definition.effect_payload
    if not isinstance(payload, dict):
        raise GameLifecycleError(f"Stratagem {stratagem_id} lacks its RuleIR payload.")
    effects: dict[str, JsonValue] = dict(payload)
    if own_turn:
        effects["requires_own_turn"] = True
    if opponent_turn:
        effects["requires_opponent_turn"] = True
    if incoming_roll_modifier:
        effects["rule_ir"] = _incoming_roll_modifier(payload["rule_ir"])
    return replace(
        record,
        definition=replace(
            definition,
            timing=replace(
                definition.timing, trigger_kind=trigger or definition.timing.trigger_kind
            ),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=target_policy_id or definition.target_spec.target_policy_id,
                required_faction_keywords=(_FACTION_KEYWORD,),
            ),
            effect_payload=effects,
        ),
    )


def _incoming_roll_modifier(payload: JsonValue) -> JsonValue:
    rule = RuleIR.from_payload(cast(RuleIRPayload, payload))
    binding, modifier = rule.clauses
    (effect,) = modifier.effects
    modifier = replace(
        modifier,
        effects=(
            replace(
                effect,
                parameters=(*effect.parameters, RuleParameter(key="attack_role", value="target")),
            ),
        ),
    )
    return validate_json_value(replace(rule, clauses=(binding, modifier)).to_payload())
