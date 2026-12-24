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
from warhammer40k_core.engine.stratagems_generic_metadata import REQUIRED_TRIGGER_CONTEXT_KEYS_KEY
from warhammer40k_core.engine.stratagems_model import (
    SELECTED_TARGET_UNIT_CONTEXT_KEY,
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.target_profile_v1008 import (
    TargetProfile,
    profiles,
)


def _record(p: TargetProfile, detachment_id: str, phase: BattlePhase) -> StratagemCatalogRecord:
    card = p.card
    return StratagemCatalogRecord(
        record_id=f"{card.source_id}:{detachment_id}:{phase.value}",
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=detachment_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=StratagemCategory.EPIC_DEED
            if p.epic_deed
            else StratagemCategory.BATTLE_TACTIC,
            when_descriptor=p.when,
            target_descriptor=p.target,
            effect_descriptor=p.effect,
            restrictions_descriptor="Core 15.01",
            timing=StratagemTimingDescriptor(
                TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET, phase
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
                required_keywords=p.required,
                required_keywords_any=p.any_of,
                required_faction_keywords=(p.faction_keyword,),
                excluded_keywords=p.excluded,
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": p.rule().to_payload(),
                    "requires_opponent_turn_in_phase": BattlePhase.SHOOTING.value,
                    "target_requires_objective_range": p.objective,
                    "target_requires_every_model_in_terrain": p.terrain,
                    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: [
                        SELECTED_TARGET_UNIT_CONTEXT_KEY,
                        "attacking_unit_instance_id",
                        "attack_sequence_id",
                    ],
                }
            ),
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
                raise GameLifecycleError("December target defence source binding drifted.")
            records.extend(
                _record(p, owner.detachment_id, BattlePhase(tag)) for tag in p.card.timing_tags
            )
    if not records:
        return ()
    return (
        RuntimeContentContribution(
            contribution_id="v1008:target-profile", stratagem_records=tuple(records)
        ),
    )
