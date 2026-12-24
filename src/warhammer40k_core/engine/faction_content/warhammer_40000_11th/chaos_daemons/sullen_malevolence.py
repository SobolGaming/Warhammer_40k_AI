"""December Blue Horrors Leadership aura and historical Battle-shock authority."""

from collections.abc import Callable

from warhammer40k_core.core.attributes import Characteristic
from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
)
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    RulesUnitView,
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.runtime_modifiers import (
    UnitCharacteristicModifierBinding,
    UnitCharacteristicModifierContext,
)
from warhammer40k_core.engine.shooting_selection_range import target_in_range_model_ids
from warhammer40k_core.engine.unit_factory import ModelInstance
from warhammer40k_core.geometry.volume import Model as GeometryModel

DATASHEET = "000002583"
ABILITY = DATASHEET + ":sullen-malevolence"
SOURCE = f"40k-app:v1008:chaos-daemons:blue-horrors:{ABILITY}"
_PENALTY = (ModifierTerm(ModifierOperation.ADD, 1),)


def is_living_blue(model: ModelInstance) -> bool:
    # Split uses the same profile for a Brimstone as for a mustered Blue.
    return (
        model.is_alive
        and model.model_profile_id == DATASHEET + ":blue-horrors"
        and "horror-materialization:brimstone-horror" not in model.source_ids
    )


def _enemy_source(view: RulesUnitView, target: RulesUnitView) -> bool:
    if view.owner_player_id == target.owner_player_id:
        return False
    return any(
        component.unit.datasheet_id == DATASHEET
        and any(
            ability.ability_id == ABILITY and ability.source_id == SOURCE
            for ability in component.unit.datasheet_abilities
        )
        and any(is_living_blue(model) for model in component.unit.own_models)
        for component in view.components
    )


def _current(context: UnitCharacteristicModifierContext) -> tuple[ModifierTerm, ...]:
    if (
        context.characteristic is not Characteristic.LEADERSHIP
        or context.state.battlefield_state is None
    ):
        return ()
    state = context.state
    target = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    return _aura(
        target,
        placed_alive_rules_unit_views(state=state),
        lambda unit_id: present_geometry_models_for_rules_unit(
            state=state, unit_instance_id=unit_id
        ),
    )


def _historical(
    context: HistoricalBattleShockAuthorityContext, _current_value: int
) -> tuple[ModifierTerm, ...]:
    return _aura(
        context.rules_unit(context.request.unit_instance_id),
        context.all_rules_units(),
        lambda unit_id: context.geometry_models(unit_id, include_retained=True),
    )


def _aura(
    target: RulesUnitView,
    views: tuple[RulesUnitView, ...],
    geometry: Callable[[str], tuple[GeometryModel, ...]],
) -> tuple[ModifierTerm, ...]:
    for view in views:
        if _enemy_source(view, target) and target_in_range_model_ids(
            attacker_models=geometry(view.unit_instance_id),
            target_models=geometry(target.unit_instance_id),
            range_inches=6,
        ):
            return _PENALTY
    return ()


def binding() -> UnitCharacteristicModifierBinding:
    return UnitCharacteristicModifierBinding(
        modifier_id=ABILITY,
        source_id=SOURCE,
        handler=_current,
        historical_leadership_handler=_historical,
    )
