"""Cult of Blood v1008. The core stratagem pipeline owns options, CP and use history."""

from __future__ import annotations

from warhammer40k_core.core.detachment import StratagemDefinition as Card
from warhammer40k_core.engine.event_log import JsonValue, validate_json_value
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.stratagem_handlers import StratagemHandlerBinding
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.ranged_engagement import TARGET_REQUIRES_ENGAGEMENT_KEY
from warhammer40k_core.engine.runtime_modifiers import AttackRerollPermissionBinding
from warhammer40k_core.engine.stratagem_effect_modes import (
    EFFECT_MODE_SELECTION_KIND,
    StratagemEffectMode,
)
from warhammer40k_core.engine.stratagems_generic_metadata import (
    REQUIRED_TRIGGER_CONTEXT_KEYS_KEY,
    TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY,
)
from warhammer40k_core.engine.stratagems_model import (
    CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID,
    DESTROYED_TARGET_UNIT_CONTEXT_KEY,
    NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID,
    SELECTED_TARGET_UNIT_TARGET_POLICY_ID,
    StratagemAvailabilityKind,
    StratagemCatalogRecord,
    StratagemCategory,
    StratagemDefinition,
    StratagemRestrictionPolicy,
    StratagemTargetKind,
    StratagemTargetSpec,
    StratagemTimingDescriptor,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_destroyed_hooks import UnitDestroyedHookBinding
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as source,
)

from . import reactions

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:cult_of_blood:stratagems"


def record(card: Card) -> StratagemCatalogRecord:
    category = StratagemCategory.STRATEGIC_PLOY
    timing = StratagemTimingDescriptor(TimingTriggerKind.DURING_PHASE, BattlePhase.FIGHT)
    target = CANONICAL_FRIENDLY_ON_BATTLEFIELD_TARGET_POLICY_ID
    any_keywords: tuple[str, ...] = source.CULTISTS
    faction: tuple[str, ...] = ()
    data: dict[str, JsonValue] = {}
    when = "Fight phase"
    if card in (source.VENGEANCE, source.BRAZEN):
        category = StratagemCategory.EPIC_DEED
        any_keywords = ("MONSTER", "TITANIC")
        faction = ("WORLD EATERS",)
    if card in (source.VENGEANCE, source.DRAWN):
        when = "Just after the unit is destroyed"
        target = "destroyed_friendly_component"
        timing = StratagemTimingDescriptor(TimingTriggerKind.AFTER_UNIT_DESTROYED)
        data = {
            "use_target_constraints": True,
            TARGET_REQUIRED_TRIGGER_CONTEXT_LIST_KEY: DESTROYED_TARGET_UNIT_CONTEXT_KEY,
            REQUIRED_TRIGGER_CONTEXT_KEYS_KEY: ["destruction_event_id"],
        }
        if card == source.DRAWN:
            data["replacement_in_strategic_reserves"] = True
            any_keywords = ("JAKHALS",)
            effect = "Create a full-strength Jakhal replacement in Strategic Reserves."
        else:
            data[REQUIRED_TRIGGER_CONTEXT_KEYS_KEY] = [
                "destruction_event_id",
                "killer_unit_instance_id",
            ]
            effect = "Cultists can reroll hits against the killer for the battle."
    elif card == source.SHADOW:
        when = "After an enemy selects targets in its Shooting phase or either Fight phase"
        timing = StratagemTimingDescriptor(TimingTriggerKind.AFTER_UNIT_SELECTED_AS_TARGET)
        target = SELECTED_TARGET_UNIT_TARGET_POLICY_ID
        data = {
            "requires_opponent_turn_in_phase": BattlePhase.SHOOTING.value,
            "allowed_phases": [BattlePhase.SHOOTING.value, BattlePhase.FIGHT.value],
        }
        effect = "Feel No Pain 6+ this phase, improved to 5+ near a qualifying friendly unit."
    elif card == source.HORDE:
        target = NOT_SELECTED_TO_FIGHT_TARGET_POLICY_ID
        category = StratagemCategory.BATTLE_TACTIC
        data = {TARGET_REQUIRES_ENGAGEMENT_KEY: True}
        effect = "This phase models can fight enemies within 3 inches that their unit engages."
    elif card == source.FAIL:
        effect = (
            "This phase reroll hit rolls of one, or any hit roll near a qualifying friendly unit."
        )
    elif card == source.BRAZEN:
        timing = StratagemTimingDescriptor(TimingTriggerKind.DURING_PHASE, BattlePhase.COMMAND)
        when = "Your Command phase"
        data = {
            "requires_own_turn": True,
            "effect_selection_kind": EFFECT_MODE_SELECTION_KIND,
            "effect_modes": [
                StratagemEffectMode(key, label).metadata() for key, label in source.OPTIONS
            ],
        }
        effect = "Replace this unit's Idol until your next Command phase, including a spent Idol."
    else:
        raise ValueError("Unreviewed Cult stratagem.")
    return StratagemCatalogRecord(
        record_id=card.source_id,
        definition=StratagemDefinition(
            stratagem_id=card.stratagem_id,
            name=card.name,
            source_id=card.source_id,
            command_point_cost=card.command_point_cost,
            category=category,
            when_descriptor=when,
            target_descriptor=" or ".join(any_keywords),
            effect_descriptor=effect,
            restrictions_descriptor="Once per battle."
            if card == source.BRAZEN
            else "Cult of Blood.",
            timing=timing,
            restriction_policy=StratagemRestrictionPolicy(once_per_battle=card == source.BRAZEN),
            target_spec=StratagemTargetSpec(
                target_kind=StratagemTargetKind.FRIENDLY_UNIT,
                target_policy_id=target,
                required_keywords_any=any_keywords,
                excluded_keywords=("CHARACTER",) if card == source.DRAWN else (),
                required_faction_keywords=faction,
            ),
            handler_id=card.source_id,
            effect_payload=validate_json_value(data),
        ),
        availability_kind=StratagemAvailabilityKind.DETACHMENT,
        detachment_id=source.DETACHMENT,
    )


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        stratagem_records=tuple(record(card) for card in source.CARDS),
        stratagem_handler_bindings=tuple(
            StratagemHandlerBinding(card.source_id, reactions.apply) for card in source.CARDS
        ),
        unit_destroyed_hook_bindings=tuple(
            UnitDestroyedHookBinding(
                hook_id=card.source_id,
                source_id=card.source_id,
                candidate_handler=reactions.drawn_candidates
                if card == source.DRAWN
                else reactions.vengeance_candidates,
                includes_self_destruction=card == source.DRAWN,
                required_stratagem_id=card.stratagem_id,
            )
            for card in (source.DRAWN, source.VENGEANCE)
        ),
        attack_reroll_permission_bindings=(
            AttackRerollPermissionBinding(
                source.FAIL.source_id, source.FAIL.source_id, reactions.fail_reroll
            ),
            AttackRerollPermissionBinding(
                source.VENGEANCE.source_id, source.VENGEANCE.source_id, reactions.vengeance_reroll
            ),
        ),
    )
