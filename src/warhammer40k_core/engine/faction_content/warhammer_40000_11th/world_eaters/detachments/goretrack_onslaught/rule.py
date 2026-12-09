"""Rush to the Fray binds to the authenticated disembark state for the turn."""

from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import RangeProfileKind, WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    ChargeRollModifierBinding,
    ChargeRollModifierContext,
    WeaponProfileModifierBinding,
    WeaponProfileModifierContext,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as faction,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_goretrack_v995 as source,
)

CONTRIBUTION_ID = "warhammer_40000_11th:world_eaters:detachment:goretrack_onslaught:rule"
CHARGE_MODIFIER_ID = f"{source.RUSH_TO_THE_FRAY_SOURCE_ID}:charge"
LANCE_MODIFIER_ID = f"{source.RUSH_TO_THE_FRAY_SOURCE_ID}:lance"


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        charge_roll_modifier_bindings=(
            ChargeRollModifierBinding(
                modifier_id=CHARGE_MODIFIER_ID,
                source_id=source.RUSH_TO_THE_FRAY_SOURCE_ID,
                handler=_grant_charge_bonus,
            ),
        ),
        weapon_profile_modifier_bindings=(
            WeaponProfileModifierBinding(
                modifier_id=LANCE_MODIFIER_ID,
                source_id=source.RUSH_TO_THE_FRAY_SOURCE_ID,
                handler=_grant_lance,
                required_detachment_id=source.DETACHMENT_ID,
            ),
        ),
    )


def _disembarked_goretrack_unit(state: GameState, unit_id: str) -> bool:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    if (
        army is None
        or army.detachment_selection.faction_id != faction.WORLD_EATERS_FACTION_ID
        or source.DETACHMENT_ID not in army.detachment_selection.detachment_ids
        or faction.WORLD_EATERS_FACTION_KEYWORD not in unit.faction_keywords
    ):
        return False
    disembark = state.disembarked_unit_state_for_unit(
        player_id=unit.owner_player_id,
        battle_round=state.battle_round,
        unit_instance_id=unit.unit_instance_id,
    )
    return disembark is not None and disembark.turn_player_id == state.active_player_id


def _grant_charge_bonus(context: ChargeRollModifierContext) -> tuple[RollModifier, ...]:
    if not _disembarked_goretrack_unit(context.state, context.unit_instance_id):
        return context.current_roll_modifiers
    return (
        *context.current_roll_modifiers,
        RollModifier(
            modifier_id=CHARGE_MODIFIER_ID,
            source_id=source.RUSH_TO_THE_FRAY_SOURCE_ID,
            operand=source.RUSH_TO_THE_FRAY_CHARGE_BONUS,
        ),
    )


def _grant_lance(context: WeaponProfileModifierContext) -> WeaponProfile:
    profile = context.weapon_profile
    if profile.range_profile.kind is not RangeProfileKind.MELEE or not _disembarked_goretrack_unit(
        context.state, context.attacking_unit_instance_id
    ):
        return profile
    return grant_weapon_ability(
        profile,
        keyword=WeaponKeyword.LANCE,
        ability=None,
        source_id=source.RUSH_TO_THE_FRAY_SOURCE_ID,
        source_instance_id=LANCE_MODIFIER_ID,
    )
