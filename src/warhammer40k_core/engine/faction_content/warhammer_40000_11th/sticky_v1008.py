"""Bind Secured to the selected December parent and its exact Stratagem card."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems_generic_metadata import (
    CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    EFFECT_SELECTION_KIND_KEY,
    TARGET_PASSENGER_KEYWORDS,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.sticky_v1008 import (
    StickyProfile,
    profiles,
)


def _record(
    p: StickyProfile, detachment_id: str, trigger: TimingTriggerKind
) -> StratagemCatalogRecord:
    card = p.card
    metadata: dict[str, object] = {
        "rule_ir": p.rule().to_payload(),
        "requires_own_turn": True,
        EFFECT_SELECTION_KIND_KEY: CONTROLLED_OBJECTIVE_MARKER_EFFECT_SELECTION_KIND,
    }
    if p.cargo:
        (faction,) = p.faction
        metadata[TARGET_PASSENGER_KEYWORDS] = {"faction": faction, "keyword": "BATTLELINE"}
    return StratagemCatalogRecord(
        record_id=f"{card.source_id}:{detachment_id}:{trigger.value}",
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=detachment_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.STRATEGIC_PLOY,
            when_descriptor=p.when,
            target_descriptor=p.target,
            effect_descriptor=p.effect,
            restrictions_descriptor="Core 15.01",
            timing=StratagemTimingDescriptor(trigger, BattlePhase.MOVEMENT),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
                required_keywords=p.required,
                required_keywords_any=p.any_of,
                required_faction_keywords=p.faction,
                excluded_keywords=p.excluded,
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
                raise GameLifecycleError("December Secured source binding drifted.")
            if p.start:
                records.append(_record(p, owner.detachment_id, TimingTriggerKind.START_PHASE))
            records.append(_record(p, owner.detachment_id, TimingTriggerKind.END_PHASE))
    if not records:
        return ()
    return (
        RuntimeContentContribution(
            contribution_id="v1008:secured", stratagem_records=tuple(records)
        ),
    )
