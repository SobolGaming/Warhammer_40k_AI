from __future__ import annotations

from collections.abc import Callable

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
)
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.enhancement_dice_overrides import EnhancementDiceOverrideBinding
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    ObjectiveControlModifierBinding,
    ObjectiveControlModifierContext,
    UnitCharacteristicModifierBinding,
    UnitCharacteristicModifierContext,
)

from . import eternal_servitude, mortal_pain
from .stratagems import DETACHMENT_ID

CONTRIBUTION_ID = (
    "warhammer_40000_11th:emperors_children:detachment:"
    "coterie_of_the_conceited:enhancements:scaffold"
)
PLEDGE_OF_DARK_GLORY_ID = "000010014003"
PLEDGE_OF_UNHOLY_FORTUNE_ID = "000010014005"
PLEDGE_OF_UNHOLY_FORTUNE_SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:"
    f"enhancement:emperors-children:{DETACHMENT_ID}:{PLEDGE_OF_UNHOLY_FORTUNE_ID}"
)
PLEDGE_OF_DARK_GLORY_SOURCE_ID = (
    "gw-11e-phase17e-exact-faction-subrules-2026-27:"
    f"enhancement:emperors-children:{DETACHMENT_ID}:{PLEDGE_OF_DARK_GLORY_ID}"
)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        shooting_phase_start_hook_bindings=(mortal_pain.shooting_start_binding(),),
        turn_end_hook_bindings=(eternal_servitude.phase_end_binding(),),
        enhancement_dice_override_bindings=(
            EnhancementDiceOverrideBinding(
                enhancement_id=PLEDGE_OF_UNHOLY_FORTUNE_ID,
                source_rule_id=PLEDGE_OF_UNHOLY_FORTUNE_SOURCE_ID,
                label="Pledge of Unholy Fortune",
                roll_types=("hit", "wound", "save"),
                replacement_value=6,
            ),
        ),
        mortal_wound_feel_no_pain_hook_bindings=(mortal_pain.mortal_wound_binding(),),
        unit_characteristic_modifier_bindings=(
            UnitCharacteristicModifierBinding(
                modifier_id=f"{PLEDGE_OF_DARK_GLORY_SOURCE_ID}:leadership",
                source_id=PLEDGE_OF_DARK_GLORY_SOURCE_ID,
                handler=_leadership,
                historical_leadership_handler=_historical_leadership,
            ),
        ),
        objective_control_modifier_bindings=(
            ObjectiveControlModifierBinding(
                modifier_id=f"{PLEDGE_OF_DARK_GLORY_SOURCE_ID}:objective-control",
                source_id=PLEDGE_OF_DARK_GLORY_SOURCE_ID,
                handler=_objective_control,
            ),
        ),
    )


def _living_bearer_is_leading(
    army: ArmyDefinition,
    unit: RulesUnitView,
    started_as_leader: Callable[[str], bool],
) -> bool:
    if DETACHMENT_ID not in army.detachment_selection.detachment_ids:
        return False
    bearer_ids = assigned_enhancement_bearer_model_ids(army, enhancement_id=PLEDGE_OF_DARK_GLORY_ID)
    return any(
        model.is_alive
        and model.model_instance_id in bearer_ids
        and started_as_leader(component.unit.unit_instance_id)
        for component in unit.living_components
        for model in component.unit.own_models
    )


def _dark_glory_applies(state: GameState, unit_id: str) -> bool:
    unit = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    return army is not None and _living_bearer_is_leading(
        army, unit, state.unit_started_battle_as_attached_leader_or_support
    )


def _objective_control(context: ObjectiveControlModifierContext) -> tuple[ModifierTerm, ...]:
    if _dark_glory_applies(context.state, context.unit_instance_id):
        return (ModifierTerm(ModifierOperation.ADD, 1),)
    return ()


def _leadership(context: UnitCharacteristicModifierContext) -> tuple[ModifierTerm, ...]:
    if context.characteristic is Characteristic.LEADERSHIP and _dark_glory_applies(
        context.state, context.unit_instance_id
    ):
        return (ModifierTerm(ModifierOperation.ADD, -1),)
    return ()


def _historical_leadership(
    context: HistoricalBattleShockAuthorityContext, _current: int
) -> tuple[ModifierTerm, ...]:
    unit = context.rules_unit(context.request.unit_instance_id)
    started_leader_ids = {
        unit_id
        for record in context.starting_attached_unit_records
        for unit_id in record.leader_or_support_unit_instance_ids()
    }
    if _living_bearer_is_leading(
        context.army_for_player(unit.owner_player_id), unit, started_leader_ids.__contains__
    ):
        return (ModifierTerm(ModifierOperation.ADD, -1),)
    return ()
