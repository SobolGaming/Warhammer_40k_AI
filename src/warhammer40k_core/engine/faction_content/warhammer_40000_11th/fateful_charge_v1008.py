"""Bind the December enhancement to the generic living-bearer charge consumer."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.abilities import (
    GENERIC_RULE_IR_ABILITY_HANDLER_ID,
    AbilityCatalogRecord,
    AbilityDefinition,
    AbilitySourceKind,
    AbilityTimingDescriptor,
)
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.fateful_charge import charge_rule

_DET = "fateful-performance"
_ID = "a-foot-in-the-future"
_MFM = "gw-11e-mfm-2026-12:faction:aeldari:detachment:fateful-performance"


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    result: list[RuntimeContentContribution] = []
    for d in catalog.detachments:
        if (
            d.detachment_id not in selected
            or _ID not in d.enhancement_ids
            or _MFM not in d.source_ids
        ):
            continue
        entries = tuple(x for x in catalog.enhancements if x.enhancement_id == _ID)
        if len(entries) != 1:
            raise GameLifecycleError("Expected one charge enhancement definition.")
        item = entries[0]
        if (
            d.faction_id != "aeldari"
            or d.canonical_detachment_id != _DET
            or d.force_disposition_ids != ("disruption",)
            or d.detachment_point_cost != 1
            or item.source_id != f"{_MFM}:enhancement:{_ID}"
            or item.points != 15
            or item.target_required_keywords != ("TROUPE MASTER",)
        ):
            raise GameLifecycleError("December charge enhancement source binding drifted.")
        ir = charge_rule()
        record = AbilityCatalogRecord(
            record_id=ir.rule_id,
            definition=AbilityDefinition(
                ability_id=_ID,
                name=item.name,
                source_id=ir.source_id,
                when_descriptor="After the charging unit rolls.",
                effect_descriptor="May reroll the whole charge roll.",
                restrictions_descriptor="Living assigned Troupe Master in the charging unit.",
                timing=AbilityTimingDescriptor(trigger_kind=TimingTriggerKind.AFTER_DICE_ROLL),
                handler_id=GENERIC_RULE_IR_ABILITY_HANDLER_ID,
                replay_payload=validate_json_value(
                    {
                        "rule_ir": ir.to_payload(),
                        "runtime_clause_id": ir.clauses[0].clause_id,
                    }
                ),
            ),
            source_kind=AbilitySourceKind.ENHANCEMENT,
            faction_id=d.faction_id,
            detachment_id=d.detachment_id,
        )
        result.append(
            RuntimeContentContribution(contribution_id=ir.rule_id, ability_records=(record,))
        )
    return tuple(result)
