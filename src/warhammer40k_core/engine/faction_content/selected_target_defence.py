"""Bind selected-target defences used in either Fight phase and opposing Shooting."""

from dataclasses import replace

from warhammer40k_core.engine.faction_content.common import payload_object
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems_model import StratagemCatalogRecord
from warhammer40k_core.engine.timing_windows import TimingTriggerKind


def selected_target_defence_records(
    *,
    detachment_id: str,
    stratagem_id: str,
    keyword: str | None,
    faction_keywords: tuple[str, ...],
    required_keywords_any: tuple[str, ...] = (),
) -> tuple[StratagemCatalogRecord, ...]:
    if keyword is None and not faction_keywords and not required_keywords_any:
        raise GameLifecycleError(f"{stratagem_id} requires a target keyword or faction.")
    retained = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == detachment_id and row.definition.stratagem_id == stratagem_id
    )
    if len(retained) != 2 or {r.definition.timing.phase for r in retained} != {
        BattlePhase.FIGHT,
        BattlePhase.SHOOTING,
    }:
        raise GameLifecycleError(f"{stratagem_id} requires Shooting and Fight records.")
    records: list[StratagemCatalogRecord] = []
    for record in retained:
        definition = record.definition
        target = definition.target_spec
        if (
            definition.timing.trigger_kind is not TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET
            or target.target_policy_id != "selected_target_unit"
        ):
            raise GameLifecycleError(f"{stratagem_id} requires selected-target timing and policy.")
        if required_keywords_any and target.required_keywords_any not in (
            (),
            required_keywords_any,
        ):
            raise GameLifecycleError(
                f"{stratagem_id} has incompatible target keyword alternatives."
            )
        bound = replace(
            definition,
            target_spec=replace(
                target,
                required_keywords=target.required_keywords
                if keyword is None
                else tuple(dict.fromkeys((*target.required_keywords, keyword))),
                required_keywords_any=required_keywords_any or target.required_keywords_any,
                required_faction_keywords=tuple(
                    dict.fromkeys((*target.required_faction_keywords, *faction_keywords))
                ),
            ),
            effect_payload={
                **payload_object(definition.effect_payload),
                "requires_opponent_turn_in_phase": BattlePhase.SHOOTING.value,
            },
        )
        records.append(replace(record, definition=bound))
    return tuple(records)
