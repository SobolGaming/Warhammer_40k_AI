"""Bind only the selected December parent and its exact reviewed child."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.event_log import validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.weapon_grants_v1008 import (
    WeaponGrant,
    grants,
)


def _record(p: WeaponGrant, detachment_id: str, phase: BattlePhase) -> StratagemCatalogRecord:
    card = p.card
    shooting = phase is BattlePhase.SHOOTING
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
            timing=StratagemTimingDescriptor(
                TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT
                if shooting
                else TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_FIGHT,
                phase,
            ),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=SELECTED_TO_SHOOT_TARGET_POLICY_ID
                if shooting
                else SELECTED_TO_FIGHT_TARGET_POLICY_ID,
                required_keywords=p.required,
                required_keywords_any=p.any_of,
                required_faction_keywords=p.faction,
            ),
            handler_id=GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
            effect_payload=validate_json_value(
                {
                    "rule_ir": p.rule(phase.value).to_payload(),
                    "requires_own_turn": shooting,
                    TARGET_REQUIRES_CHARGE_MOVE_THIS_TURN_KEY: p.charged,
                }
            ),
        ),
    )


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    if not any(card.stratagem_id.startswith("v1008:") for card in catalog.stratagems):
        return ()
    by_id = {p.card.stratagem_id: p for p in grants()}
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
                raise GameLifecycleError("December weapon grant source binding drifted.")
            records.extend(_record(p, owner.detachment_id, BattlePhase(tag)) for tag in p.phases)
    if not records:
        return ()
    return (
        RuntimeContentContribution(
            contribution_id="v1008:weapon-grants", stratagem_records=tuple(records)
        ),
    )
