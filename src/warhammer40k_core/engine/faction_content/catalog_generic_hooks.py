from __future__ import annotations

from collections.abc import Mapping

from warhammer40k_core.engine.abilities import AbilityCatalogIndex
from warhammer40k_core.engine.advance_hooks import AdvanceMoveHookBinding
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.catalog_command_restoration_runtime import (
    catalog_command_restoration_bindings,
)
from warhammer40k_core.engine.catalog_conditional_leading_runtime import (
    catalog_conditional_leading_advance_move_bindings,
    catalog_conditional_leading_weapon_profile_bindings,
)
from warhammer40k_core.engine.catalog_poisoned_status_runtime import (
    catalog_poisoned_command_start_bindings,
    catalog_poisoned_mortal_wound_feel_no_pain_bindings,
)
from warhammer40k_core.engine.catalog_selectable_ability_mode_runtime import (
    catalog_selectable_ability_mode_bindings,
    catalog_selectable_ability_mode_hit_roll_bindings,
)
from warhammer40k_core.engine.catalog_selected_target_mortal_wounds import (
    catalog_selected_target_mortal_wound_feel_no_pain_bindings,
)
from warhammer40k_core.engine.command_phase_start_hooks import CommandPhaseStartHookBinding
from warhammer40k_core.engine.core_stratagem_mortal_wound_continuation import (
    core_stratagem_mortal_wound_bindings,
)
from warhammer40k_core.engine.desperate_escape_mortal_wounds import (
    desperate_escape_mortal_wound_binding,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    WeaponProfileModifierBinding,
)
from warhammer40k_core.engine.unit_move_completed_hooks import (
    unit_move_completed_mortal_wound_binding,
)


def command_start(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[CommandPhaseStartHookBinding, ...]:
    from .warhammer_40000_11th.world_eaters import rage_eternal

    return (
        *rage_eternal.bindings(armies),
        *catalog_poisoned_command_start_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
        ),
        *catalog_command_restoration_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            armies=armies,
        ),
        *catalog_selectable_ability_mode_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            armies=armies,
        ),
    )


def mortal_wound_feel_no_pain(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> tuple[MortalWoundFeelNoPainContinuationHookBinding, ...]:
    return (
        *core_stratagem_mortal_wound_bindings(),
        desperate_escape_mortal_wound_binding(),
        unit_move_completed_mortal_wound_binding(),
        *catalog_poisoned_mortal_wound_feel_no_pain_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
        ),
        *catalog_selected_target_mortal_wound_feel_no_pain_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
        ),
    )


def hit_roll_modifiers(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
) -> tuple[HitRollModifierBinding, ...]:
    return catalog_selectable_ability_mode_hit_roll_bindings(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
    )


def advance(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[AdvanceMoveHookBinding, ...]:
    return catalog_conditional_leading_advance_move_bindings(
        ability_indexes_by_player_id=ability_indexes_by_player_id,
        armies=armies,
    )


def weapon_modifiers(
    ability_indexes_by_player_id: Mapping[str, AbilityCatalogIndex],
    armies: tuple[ArmyDefinition, ...],
) -> tuple[WeaponProfileModifierBinding, ...]:
    from .warhammer_40000_11th.world_eaters import devoted

    return (
        *catalog_conditional_leading_weapon_profile_bindings(
            ability_indexes_by_player_id=ability_indexes_by_player_id,
            armies=armies,
        ),
        *devoted.bindings(armies),
    )


__all__ = (
    "advance",
    "command_start",
    "hit_roll_modifiers",
    "mortal_wound_feel_no_pain",
    "weapon_modifiers",
)
