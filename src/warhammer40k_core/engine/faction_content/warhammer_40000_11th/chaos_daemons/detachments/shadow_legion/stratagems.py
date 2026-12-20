from __future__ import annotations

from dataclasses import replace

from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.stratagems import (
    TARGET_BINDING_UNIT_CONTEXT_KEY,
    VISIBLE_ENEMY_RANGE_INCHES_KEY,
    VISIBLE_ENEMY_SOURCE_UNIT_CONTEXT_KEY,
    VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND,
    StratagemCatalogRecord,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    COMPANION_CANONICAL_RULES_UNIT_KEY,
    COMPANION_FACTION_PAIR_KEY,
    COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY,
    COMPANION_IS_STRATAGEM_TARGET_KEY,
    COMPANION_MATCHES_TARGET_POLICY_KEY,
    COMPANION_OPTIONAL_KEY,
    COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY,
    COMPANION_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY,
    DECLARE_FIGHT_END_STRATAGEM_WINDOW,
    EFFECT_SELECTION_KIND_KEY,
    REQUIRED_NON_EMPTY_TRIGGER_CONTEXT_KEYS_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
    TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    faction_shadow_legion_ir_support_2026_27 as shadow_legion_ir,
)

CONTRIBUTION_ID = "warhammer_40000_11th:chaos_daemons:detachment:shadow_legion:stratagems"
SHADOW_LEGION_DETACHMENT_ID = "shadow-legion"
SHADOW_LEGION_PROFILE_PREFIX = "phase17s:stratagem:chaos-daemons:shadow-legion"
TARGET_REQUIRED_NOT_IN_ENGAGEMENT_RANGE = "target_forbidden_if_within_engagement_range"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=_shadow_legion_stratagem_records(),
    )


def _shadow_legion_stratagem_records(
    *, december: bool = False
) -> tuple[StratagemCatalogRecord, ...]:
    records: list[StratagemCatalogRecord] = []
    for record in source_backed_detachment_stratagem_activation_records():
        if record.detachment_id != SHADOW_LEGION_DETACHMENT_ID:
            continue
        records.append(_record_with_static_rule_ir(record, december=december))
    return tuple(sorted(records, key=lambda record: record.record_id))


def _record_with_static_rule_ir(
    record: StratagemCatalogRecord, *, december: bool = False
) -> StratagemCatalogRecord:
    if type(record) is not StratagemCatalogRecord:
        raise GameLifecycleError("Shadow Legion Stratagem override requires catalog record.")
    profile_id = f"{SHADOW_LEGION_PROFILE_PREFIX}:{record.definition.stratagem_id}"
    rule_ir_payload = shadow_legion_ir.stratagem_activation_rule_ir_payload_by_profile_id(
        profile_id
    )
    if rule_ir_payload is None:
        raise GameLifecycleError("Shadow Legion Stratagem RuleIR payload is missing.")
    return replace(
        record,
        definition=replace(
            record.definition,
            timing=_shadow_legion_timing(record, december=december),
            target_spec=_shadow_legion_target_spec(record, december=december),
            effect_payload=validate_json_value(
                {
                    "rule_ir": rule_ir_payload,
                    **_shadow_legion_effect_metadata(
                        record.definition.stratagem_id, december=december
                    ),
                }
            ),
        ),
    )


def _shadow_legion_timing(
    record: StratagemCatalogRecord, *, december: bool = False
) -> StratagemTimingDescriptor:
    stratagem_id = record.definition.stratagem_id
    if stratagem_id == shadow_legion_ir.SPITEFUL_DEMISE_STRATAGEM_ID:
        return StratagemTimingDescriptor(trigger_kind=TimingTriggerKind.AFTER_UNIT_DESTROYED)
    if stratagem_id in {
        shadow_legion_ir.CHANNELLED_WRATH_STRATAGEM_ID,
        shadow_legion_ir.ENCROACHING_DARKNESS_STRATAGEM_ID,
    } or (december and stratagem_id == shadow_legion_ir.DEATH_DENIED_STRATAGEM_ID):
        return replace(record.definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE)
    return record.definition.timing


def _shadow_legion_target_spec(
    record: StratagemCatalogRecord, *, december: bool = False
) -> StratagemTargetSpec:
    target_spec = record.definition.target_spec
    required_keywords = target_spec.required_keywords
    if shadow_legion_ir.SHADOW_LEGION_KEYWORD not in required_keywords:
        required_keywords = tuple(
            sorted((*required_keywords, shadow_legion_ir.SHADOW_LEGION_KEYWORD))
        )
    if not december and record.definition.stratagem_id in {
        shadow_legion_ir.ENCROACHING_DARKNESS_STRATAGEM_ID,
        shadow_legion_ir.BINDING_SHADOW_STRATAGEM_ID,
    }:
        return replace(
            target_spec,
            required_keywords=required_keywords,
            required_keywords_any=(
                shadow_legion_ir.HERETIC_ASTARTES_KEYWORD,
                shadow_legion_ir.LEGIONES_DAEMONICA_KEYWORD,
            ),
        )
    return replace(target_spec, required_keywords=required_keywords)


def _shadow_legion_effect_metadata(
    stratagem_id: str, *, december: bool = False
) -> dict[str, object]:
    if stratagem_id == shadow_legion_ir.SPITEFUL_DEMISE_STRATAGEM_ID:
        return {
            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                shadow_legion_ir.SHADOW_LEGION_DESTROYED_LAST_MODEL_CONTEXT_KEY,
            ],
            REQUIRED_NON_EMPTY_TRIGGER_CONTEXT_KEYS_KEY: [
                shadow_legion_ir.SHADOW_LEGION_ENGAGED_ENEMY_UNITS_CONTEXT_KEY,
            ],
        }
    if stratagem_id == shadow_legion_ir.DEATH_DENIED_STRATAGEM_ID:
        return {"requires_own_turn": True}
    if stratagem_id == shadow_legion_ir.ENCROACHING_DARKNESS_STRATAGEM_ID:
        return {
            "requires_own_turn": True,
            TARGET_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY: True,
            EFFECT_SELECTION_KIND_KEY: SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
            COMPANION_OPTIONAL_KEY: True,
            COMPANION_REQUIRED_REINFORCEMENT_ARRIVAL_THIS_TURN_KEY: True,
            **_companion_policy(december=december, fight_end=False),
        }
    if stratagem_id == shadow_legion_ir.SHADE_PATH_STRATAGEM_ID:
        return {
            "requires_opponent_turn": True,
            EFFECT_SELECTION_KIND_KEY: VISIBLE_ENEMY_UNIT_EFFECT_SELECTION_KIND,
            VISIBLE_ENEMY_SOURCE_UNIT_CONTEXT_KEY: TARGET_BINDING_UNIT_CONTEXT_KEY,
            VISIBLE_ENEMY_RANGE_INCHES_KEY: 12,
        }
    if stratagem_id == shadow_legion_ir.BINDING_SHADOW_STRATAGEM_ID:
        return {
            "requires_opponent_turn": True,
            TARGET_REQUIRED_NOT_IN_ENGAGEMENT_RANGE: True,
            EFFECT_SELECTION_KIND_KEY: SELECTED_FRIENDLY_COMPANION_UNIT_EFFECT_SELECTION_KIND,
            COMPANION_OPTIONAL_KEY: True,
            **_companion_policy(december=december, fight_end=True),
        }
    return {}


def _companion_policy(*, december: bool, fight_end: bool) -> dict[str, object]:
    marines = shadow_legion_ir.HERETIC_ASTARTES_KEYWORD
    daemons = shadow_legion_ir.LEGIONES_DAEMONICA_KEYWORD
    if not december:
        return {
            COMPANION_REQUIRED_KEYWORDS_BY_TARGET_KEYWORD_KEY: {
                marines: [daemons],
                daemons: [marines],
            }
        }
    policy: dict[str, object] = {
        COMPANION_CANONICAL_RULES_UNIT_KEY: True,
        COMPANION_IS_STRATAGEM_TARGET_KEY: True,
        COMPANION_MATCHES_TARGET_POLICY_KEY: True,
        COMPANION_FACTION_PAIR_KEY: [marines, daemons],
    }
    if fight_end:
        policy[DECLARE_FIGHT_END_STRATAGEM_WINDOW] = True
        policy[COMPANION_FORBIDDEN_IF_WITHIN_ENGAGEMENT_RANGE_KEY] = True
    return policy


def december_records() -> tuple[StratagemCatalogRecord, ...]:
    return _shadow_legion_stratagem_records(december=True)
