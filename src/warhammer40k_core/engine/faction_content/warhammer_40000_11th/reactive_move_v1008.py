"""Opt in only through an exact December parent and reviewed child in the selected catalog."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    ENEMY_MOVE_REACTION_RANGE_KEY,
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
    UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID,
    CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
    TARGETED_UNIT_CONTEXT_KEY,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    ReactiveMove,
    profiles,
)


def _record(p: ReactiveMove, detachment_id: str, phase: BattlePhase) -> StratagemCatalogRecord:
    card = p.card
    trigger = TimingTriggerKind.AFTER_ENEMY_UNIT_ENDS_MOVE
    policy = CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
    metadata: dict[str, object] = {
        "rule_ir": p.rule().to_payload(),
        "requires_opponent_turn": True,
        "target_forbidden_if_within_engagement_range": True,
        "target_forbidden_if_battle_shocked": True,
        "target_requires_normal_move_eligibility": True,
    }
    required = [p.event_key]
    if p.trigger == "nearby":
        metadata[ENEMY_MOVE_REACTION_RANGE_KEY] = 8
        metadata[TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY] = UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY
        required.extend(["triggering_unit_instance_id", UNITS_WITHIN_ENEMY_MOVE_RANGE_KEY])
    elif p.trigger == "fall_back":
        policy = CANONICAL_ENGAGED_WITH_FALL_BACK_UNIT_TARGET_POLICY_ID
    elif p.trigger == "shot":
        trigger = TimingTriggerKind.JUST_AFTER_ENEMY_UNIT_HAS_SHOT
        metadata[TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY] = TARGETED_UNIT_CONTEXT_KEY
        required.append(TARGETED_UNIT_CONTEXT_KEY)
    elif p.trigger == "phase_end":
        from warhammer40k_core.engine.movement_phase_engagement_history import (
            ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY,
            MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY,
        )

        trigger = TimingTriggerKind.END_PHASE
        metadata[TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY] = ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY
        required.extend(
            [ENGAGED_AT_MOVEMENT_START_UNIT_IDS_KEY, MOVEMENT_PHASE_START_EVENT_ID_CONTEXT_KEY]
        )
    metadata[REQUIRED_TRIGGER_CONTEXT_KEYS_KEY] = required
    return StratagemCatalogRecord(
        record_id=f"{card.source_id}:{detachment_id}:{phase.value}",
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=detachment_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.BATTLE_TACTIC,
            when_descriptor=p.when,
            target_descriptor=p.target,
            effect_descriptor=p.effect,
            restrictions_descriptor="Core 15.01",
            timing=StratagemTimingDescriptor(trigger, phase),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=policy,
                required_keywords=p.required,
                required_keywords_any=p.any_of,
                required_faction_keywords=p.faction,
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(metadata),
        ),
    )


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    if not any(card.stratagem_id.startswith("v1008:") for card in catalog.stratagems):
        return ()
    by_id = {p.card.stratagem_id: p for p in profiles()}
    cards = {c.stratagem_id: c for c in catalog.stratagems}
    records: list[StratagemCatalogRecord] = []
    for owner in catalog.detachments:
        if owner.detachment_id not in selected:
            continue
        for key in owner.stratagem_ids:
            if key not in by_id:
                continue
            p = by_id[key]
            if (
                owner.canonical_detachment_id != p.detachment
                or owner.faction_id not in p.views
                or p.parent not in owner.source_ids
                or cards[key] != p.card
            ):
                raise GameLifecycleError("December reactive movement source binding drifted.")
            records.extend(
                _record(p, owner.detachment_id, BattlePhase(tag)) for tag in p.card.timing_tags
            )
    if not records:
        return ()
    return (
        RuntimeContentContribution(
            contribution_id="v1008:reactive-move", stratagem_records=tuple(records)
        ),
    )
