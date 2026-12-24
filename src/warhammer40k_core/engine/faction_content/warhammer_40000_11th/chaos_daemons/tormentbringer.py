"""December solo Tormentbringer aura on equipped melee weapons."""

from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import (
    AbilityDescriptor,
    RangeProfileKind,
    WeaponKeyword,
    WeaponProfile,
)
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.attack_weapon_inventory import EquippedWeaponGrant
from warhammer40k_core.engine.catalog_attack_context_rule_runtime import rules_units_within
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierBinding

DATASHEET = "000004100"
ABILITY = DATASHEET + ":tormentbringer"
SHEET = "40k-app:v1008:chaos-daemons:tormentbringer"
SOURCE = f"{SHEET}:{ABILITY}"


def _grant(state: GameState, unit_id: str, profile: WeaponProfile) -> WeaponProfile:
    if profile.range_profile.kind is not RangeProfileKind.MELEE:
        return profile
    attacker = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    if "SLAANESH" not in attacker.keywords or "LEGIONES DAEMONICA" not in attacker.faction_keywords:
        return profile
    for army in state.army_definitions:
        if army.player_id != attacker.owner_player_id:
            continue
        for unit in army.units:
            if (
                unit.datasheet_id != DATASHEET
                or SHEET not in unit.datasheet_source_ids
                or not any(
                    a.source_id == SOURCE and a.ability_id == ABILITY
                    for a in unit.datasheet_abilities
                )
            ):
                continue
            for bearer in active_ability_model_ids_for_unit(state=state, unit=unit):
                if rules_units_within(
                    state,
                    unit.unit_instance_id,
                    attacker.unit_instance_id,
                    6.0,
                    attacker_model_instance_id=bearer,
                ):
                    return grant_weapon_ability(
                        profile,
                        keyword=WeaponKeyword.SUSTAINED_HITS,
                        ability=AbilityDescriptor.sustained_hits(1),
                        source_id=SOURCE,
                        source_instance_id=bearer,
                    )
    return profile


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=SOURCE,
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=SOURCE, source_id=SOURCE, handler=EquippedWeaponGrant(_grant)
            ),
        ),
    )
