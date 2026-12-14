"""Frantic Focus triggers on unit selection, but grants only to Battleline models."""

from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.advance_hooks import (
    AdvanceMoveContext,
    AdvanceMoveGrant,
    AdvanceMoveHookBinding,
)
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)

SOURCE = "40k-app-v1008:emperors-children:frenzied-host:frantic-focus"

CONTRIBUTION_ID = SOURCE


def frantic_focus(context: AdvanceMoveContext) -> AdvanceMoveGrant | None:
    if context.movement_phase_action not in {"advance", "fall_back"}:
        return None
    state = context.state
    army = state.army_definition_for_player(context.player_id)
    if army is None or "frenzied-host" not in army.detachment_selection.detachment_ids:
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    if (
        unit.owner_player_id != context.player_id
        or "EMPEROR'S CHILDREN" not in unit.faction_keywords
        or "BATTLELINE" not in unit.keywords
    ):
        return None
    return AdvanceMoveGrant(
        hook_id=SOURCE,
        source_id=SOURCE,
        label="Frantic Focus",
        automatic=True,
        granted_ranged_weapon_keywords=(),
        replay_payload={"selection_result_id": context.movement_result_id},
        unit_effect_payload={
            "effect_kind": "model_keyword_weapon_ability",
            "required_model_keyword": "BATTLELINE",
            "movement_action": context.movement_phase_action,
        },
        unit_effect_expiration="end_turn",
    )


def focused_attacks(context: WeaponProfileModifierContext) -> WeaponProfile:
    state = context.state
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.attacking_unit_instance_id)
    profile = context.weapon_profile
    if "BATTLELINE" not in unit.model_by_id(context.attacker_model_instance_id).keywords:
        return profile
    for effect in state.persisting_effects_for_unit(unit.unit_instance_id):
        if effect.source_rule_id == SOURCE and effect.owner_player_id == unit.owner_player_id:
            return grant_weapon_ability(
                profile,
                keyword=WeaponKeyword.SUSTAINED_HITS,
                ability=AbilityDescriptor.sustained_hits(1),
                source_id=SOURCE,
                source_instance_id=effect.effect_id,
            )
    return profile


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        advance_move_hook_bindings=(
            AdvanceMoveHookBinding(hook_id=SOURCE, source_id=SOURCE, handler=frantic_focus),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=SOURCE,
                source_id=SOURCE,
                handler=focused_attacks,
                required_detachment_id="frenzied-host",
            ),
        ),
    )
