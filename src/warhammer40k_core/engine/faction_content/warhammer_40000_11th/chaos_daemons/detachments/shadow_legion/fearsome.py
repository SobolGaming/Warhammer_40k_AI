"""Enemy test penalties from the exact December Raptor formation."""

from collections.abc import Callable

from warhammer40k_core.core.faction_aliases import CHAOS_DAEMONS_FACTION_ID
from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.engine.ability_presence import (
    AbilitySpatialRelationship,
    ability_spatial_relationship,
    active_ability_model_ids_for_unit,
)
from warhammer40k_core.engine.army_mustering import ArmyDefinition
from warhammer40k_core.engine.battle_shock_historical_authority import (
    HistoricalBattleShockAuthorityContext,
)
from warhammer40k_core.engine.battle_shock_hooks import (
    BattleShockHookBinding,
    BattleShockModifierApplicationAuthorityContext,
    BattleShockModifierContext,
    HistoricalBattleShockContribution,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import RulesUnitView, rules_unit_view_by_id
from warhammer40k_core.engine.unit_factory import UnitInstance
from warhammer40k_core.geometry.volume import Model

from .rule import DETACHMENT_ID
from .stock_allies import StockAbility

_RULE = StockAbility("raptors", "fearsome")
_HOOK = _RULE.ability + ":test-result"


def _within(sources: tuple[Model, ...], targets: tuple[Model, ...]) -> bool:
    return any(source.range_to(target) <= 6.0 for source in sources for target in targets)


def _modifiers(
    armies: tuple[ArmyDefinition, ...],
    target: RulesUnitView,
    occurrence: str,
    applies: Callable[[UnitInstance], bool],
) -> tuple[RollModifier, ...]:
    # A repeated copy of the same aura does not compound the penalty.
    result: list[RollModifier] = []
    for army in armies:
        if (
            army.player_id == target.owner_player_id
            or army.detachment_selection.faction_id != CHAOS_DAEMONS_FACTION_ID
            or DETACHMENT_ID not in army.detachment_selection.detachment_ids
        ):
            continue
        for unit in army.units:
            if unit.datasheet_id != _RULE.sheet:
                continue
            if tuple(a for a in unit.datasheet_abilities if a.ability_id == _RULE.ability) != (
                _RULE.descriptor(),
            ):
                raise GameLifecycleError("Raptors Fearsome source changed.")
            if applies(unit):
                result.append(
                    RollModifier(
                        modifier_id=f"{_HOOK}:{occurrence}:{army.player_id}",
                        source_id=_RULE.ability,
                        operand=-1,
                    )
                )
                break
    return tuple(sorted(result, key=lambda mod: mod.modifier_id))


def enemy_test_modifiers(
    state: GameState, unit_instance_id: str, occurrence: str
) -> tuple[RollModifier, ...]:
    target = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)

    def applies(unit: UnitInstance) -> bool:
        if not active_ability_model_ids_for_unit(state=state, unit=unit):
            return False
        source = rules_unit_view_by_id(state=state, unit_instance_id=unit.unit_instance_id)
        if (
            ability_spatial_relationship(state=state, source=source, target=target)
            is not AbilitySpatialRelationship.BATTLEFIELD
        ):
            return False
        return _within(
            present_geometry_models_for_rules_unit(
                state=state, unit_instance_id=source.unit_instance_id
            ),
            present_geometry_models_for_rules_unit(
                state=state, unit_instance_id=target.unit_instance_id
            ),
        )

    return _modifiers(tuple(state.army_definitions), target, occurrence, applies)


def _live(context: BattleShockModifierContext) -> tuple[RollModifier, ...]:
    return enemy_test_modifiers(
        state=context.state,
        unit_instance_id=context.request.unit_instance_id,
        occurrence=context.request.request_id,
    )


def _historical(
    context: HistoricalBattleShockAuthorityContext,
) -> HistoricalBattleShockContribution:
    target = context.rules_unit(context.request.unit_instance_id)

    def applies(unit: UnitInstance) -> bool:
        uid = unit.unit_instance_id
        if (
            not context.component_active_ability_model_ids(uid)
            or context.ability_spatial_relationship(uid, target.unit_instance_id)
            is not AbilitySpatialRelationship.BATTLEFIELD
        ):
            return False
        source = context.rules_unit_containing_unit(uid)
        return _within(
            context.geometry_models(source.unit_instance_id, include_retained=True),
            context.geometry_models(target.unit_instance_id, include_retained=True),
        )

    return HistoricalBattleShockContribution(
        modifiers=_modifiers(context.armies, target, context.request.request_id, applies)
    )


def _validate(context: BattleShockModifierApplicationAuthorityContext) -> None:
    app = context.application
    if app.hook_id != _HOOK or app.source_id != _RULE.ability or len(app.modifiers) != 1:
        raise GameLifecycleError("Fearsome Battle-shock grant drifted.")
    (mod,) = app.modifiers
    if not any(
        mod
        == RollModifier(
            modifier_id=f"{_HOOK}:{context.request.request_id}:{army.player_id}",
            source_id=_RULE.ability,
            operand=-1,
        )
        for army in context.state.army_definitions
        if army.player_id != context.request.player_id
        and army.detachment_selection.faction_id == CHAOS_DAEMONS_FACTION_ID
        and DETACHMENT_ID in army.detachment_selection.detachment_ids
        and any(unit.datasheet_id == _RULE.sheet for unit in army.units)
    ):
        raise GameLifecycleError("Fearsome Battle-shock result modifier drifted.")


def binding() -> BattleShockHookBinding:
    return BattleShockHookBinding(
        hook_id=_HOOK,
        source_id=_RULE.ability,
        modifier_handler=_live,
        leadership_roll_handler=enemy_test_modifiers,
        modifier_application_validator=_validate,
        historical_contribution_handler=_historical,
    )
