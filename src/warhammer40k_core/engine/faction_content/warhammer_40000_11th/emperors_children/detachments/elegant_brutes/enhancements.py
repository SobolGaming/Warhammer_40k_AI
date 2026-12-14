"""Cacophonic Accompaniment and the Terminator Squad upgrade."""

from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.enhancement_bearers import (
    enhancement_bearer_unit,
    living_rules_unit_enhancement_ids,
)
from warhammer40k_core.engine.enhancement_effects import (
    EnhancementEffectBinding,
    EnhancementEffectContext,
    EnhancementUnitKeywordGrant,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)

PREFIX = "40k-app-v1008:emperors-children:elegant-brutes"
ACCOMPANIMENT = f"{PREFIX}:cacophonic-accompaniment"
FEROCITY = f"{PREFIX}:frenzied-ferocity"

CONTRIBUTION_ID = f"{PREFIX}:enhancements"


def deep_strike(context: EnhancementEffectContext) -> tuple[EnhancementUnitKeywordGrant, ...]:
    # The Kakophonist is a singleton. Do not confer Deep Strike on its bodyguard.
    return (
        EnhancementUnitKeywordGrant(
            effect_id=ACCOMPANIMENT,
            source_id=ACCOMPANIMENT,
            enhancement_id="cacophonic-accompaniment",
            target_unit_instance_id=context.target_unit.unit_instance_id,
            keyword="DEEP STRIKE",
            for_current_rules_unit=False,
            replay_payload={"assignment_source_id": context.assignment.source_id},
        ),
    )


def accompaniment(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if profile.range_profile.kind is not RangeProfileKind.DISTANCE:
        return profile
    unit = rules_unit_view_by_id(
        state=context.state, unit_instance_id=context.attacking_unit_instance_id
    )
    if "cacophonic-accompaniment" not in living_rules_unit_enhancement_ids(
        state=context.state, unit=unit
    ):
        return profile
    return grant_weapon_ability(
        profile,
        keyword=WeaponKeyword.IGNORES_COVER,
        ability=None,
        source_id=ACCOMPANIMENT,
        source_instance_id=f"{ACCOMPANIMENT}:{unit.unit_instance_id}",
    )


def ferocity(context: WeaponProfileModifierContext) -> WeaponProfile:
    state = context.state
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.attacking_unit_instance_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    profile = context.weapon_profile
    if army is None:
        return profile
    for assignment in army.enhancement_assignments:
        if assignment.enhancement_id != "frenzied-ferocity":
            continue
        squad = enhancement_bearer_unit(army, assignment=assignment)
        if squad.unit_instance_id in unit.component_unit_instance_ids and any(
            unit.component_unit_id_for_model(m.model_instance_id) == squad.unit_instance_id
            for m in unit.alive_models()
        ):
            return grant_weapon_ability(
                profile,
                keyword=WeaponKeyword.SUSTAINED_HITS,
                ability=AbilityDescriptor.sustained_hits(1),
                source_id=FEROCITY,
                source_instance_id=f"{FEROCITY}:{squad.unit_instance_id}",
            )
    return profile


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        enhancement_effect_bindings=(
            EnhancementEffectBinding(
                effect_id=ACCOMPANIMENT,
                source_id=ACCOMPANIMENT,
                enhancement_id="cacophonic-accompaniment",
                handler=deep_strike,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=ACCOMPANIMENT, source_id=ACCOMPANIMENT, handler=accompaniment
            ),
            WeaponProfileModifierBinding(
                modifier_id=FEROCITY, source_id=FEROCITY, handler=ferocity
            ),
        ),
    )
