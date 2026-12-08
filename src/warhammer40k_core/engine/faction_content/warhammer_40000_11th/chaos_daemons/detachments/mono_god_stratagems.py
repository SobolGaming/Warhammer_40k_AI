"""Load reviewed mono-god Stratagems through the existing generic RuleIR handler."""

from dataclasses import replace

from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.stratagems_requests import POST_ROLL_MOVEMENT_OPPORTUNITY_KEY
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)


def terrain_transit_records(
    rule: source.TimedStratagemRule,
) -> tuple[StratagemCatalogRecord, ...]:
    return tuple(
        bind_record(
            record,
            rule,
            trigger=TimingTriggerKind.DURING_PHASE,
            target_policy=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
            metadata={"requires_own_turn": True, POST_ROLL_MOVEMENT_OPPORTUNITY_KEY: True},
        )
        for record in retained_records(rule, (BattlePhase.MOVEMENT, BattlePhase.CHARGE))
    )


def retained_records(
    rule: source.TimedStratagemRule,
    phases: tuple[BattlePhase, ...],
) -> tuple[StratagemCatalogRecord, ...]:
    records = tuple(
        record
        for record in source_backed_detachment_stratagem_activation_records()
        if record.detachment_id == rule.detachment_id
        and record.definition.stratagem_id == rule.stratagem_id
    )
    if tuple(record.definition.timing.phase for record in records) != phases or any(
        record.definition.name != rule.retained_name or record.definition.command_point_cost != 1
        for record in records
    ):
        raise GameLifecycleError(
            f"Mono-god Stratagem source identity drifted for {rule.stratagem_id}."
        )
    return records


def bind_record(
    record: StratagemCatalogRecord,
    rule: source.TimedStratagemRule,
    *,
    trigger: TimingTriggerKind,
    target_policy: str | None = None,
    metadata: dict[str, JsonValue] | None = None,
) -> StratagemCatalogRecord:
    definition = record.definition
    target = definition.target_spec
    rule_ir = rule.rule_ir(definition.target_descriptor)
    return replace(
        record,
        definition=replace(
            definition,
            source_id=rule_ir.source_id,
            timing=replace(definition.timing, trigger_kind=trigger),
            target_spec=replace(
                target,
                target_policy_id=target.target_policy_id
                if target_policy is None
                else target_policy,
                required_keywords=(rule.legion_keyword,),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            effect_payload=validate_json_value(
                {"rule_ir": rule_ir.to_payload(), **({} if metadata is None else metadata)}
            ),
        ),
    )
