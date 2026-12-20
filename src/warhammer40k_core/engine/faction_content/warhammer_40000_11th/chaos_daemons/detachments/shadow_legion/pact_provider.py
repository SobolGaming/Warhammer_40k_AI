"""Shadow Legion Leadership permissions, evaluated before the original test is modified."""

from warhammer40k_core.core.dice import (
    RerollComponentSelectionPolicy,
    RerollPermission,
)
from warhammer40k_core.core.weapon_ability_sources import grant_weapon_ability
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_source_unit_applies,
)
from warhammer40k_core.engine.catalog_selected_target_test_modifiers import (
    LEADERSHIP_TEST_ROLL_TYPE,
)
from warhammer40k_core.engine.effects import EffectExpirationKind
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_space_marines import (
    army_rule as pacts,
)
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import WeaponProfileModifierContext
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext
from warhammer40k_core.engine.unit_grant_preparation import (
    CommitmentBonus,
    LeadershipRerollSource,
    UnitGrantPreparation,
)

from .stock_allies import StockAbility

_COMMUNE = StockAbility("dark-commune", "chaos-icon:ability")
_POSSESSED = StockAbility("possessed", "chaos-icon:ability")
_FIREBRAND = StockAbility("cultist-firebrand", "fiery-faith")
_BEARERS = {
    _COMMUNE: "iconarch",
    _POSSESSED: "possessed-champion",
    _FIREBRAND: "cultist-firebrand",
}


def leadership_permissions(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
    roll_type: str,
    preparation: UnitGrantPreparation | None,
) -> tuple[SourceBackedRerollPermissionContext, ...]:
    """The caller owns the committed test, timing, roll and continuation.

    The unrestricted Leadership case is distinct from both a Pact and Battle-shock.
    Never infer a Pact from a unit keyword, phase or an old effect.
    """
    pact = roll_type == pacts.DARK_PACT_LEADERSHIP_ROLL_TYPE
    if pact:
        if (
            preparation
            != pacts.dark_pact_preparation(source_rule_id=pacts.SHADOW_LEGION_SOURCE_RULE_ID)
            or state.current_battle_phase not in (BattlePhase.SHOOTING, BattlePhase.FIGHT)
            or (
                state.current_battle_phase is BattlePhase.SHOOTING
                and state.active_player_id != player_id
            )
        ):
            return ()
    elif roll_type != LEADERSHIP_TEST_ROLL_TYPE or preparation is not None:
        return ()
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if view.unit_instance_id != unit_instance_id or view.owner_player_id != player_id:
        return ()
    if pact and not {"SHADOW LEGION", "UNDIVIDED"}.issubset(view.keywords):
        return ()
    result: list[SourceBackedRerollPermissionContext] = []
    for component in view.rules_present_components:
        unit = component.unit
        for row, profile in _BEARERS.items():
            if unit.datasheet_id != row.sheet or (not pact and row != _FIREBRAND):
                continue
            origin = row.component(state, player_id, unit_instance_id)
            if origin is None:
                continue
            if row == _FIREBRAND and (
                component.role != "leader"
                or not conditional_leading_source_unit_applies(
                    state=state,
                    rules_unit_instance_id=unit_instance_id,
                    source_unit_instance_id=origin,
                )
            ):
                continue
            gear = row.descriptor().source_wargear_id
            if row != _FIREBRAND and gear != row.sheet + ":chaos-icon":
                raise GameLifecycleError("Dark Pact icon differs from its physical source.")
            active = active_ability_model_ids_for_unit(state=state, unit=unit)
            bearers = tuple(
                model.model_instance_id
                for model in unit.own_models
                if model.model_instance_id in active
                and model.model_profile_id == row.sheet + ":" + profile
                and (gear is None or gear in model.wargear_ids)
            )
            if not bearers:
                continue
            if len(bearers) != 1 or origin != unit.unit_instance_id:
                raise GameLifecycleError(
                    "Leadership test requires one identified bearer per grant."
                )
            result.append(
                SourceBackedRerollPermissionContext(
                    permission=RerollPermission(
                        source_id=row.ability,
                        timing_window=roll_type,
                        owning_player_id=player_id,
                        eligible_roll_type=roll_type,
                        component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                    ),
                    source_payload={
                        "source_id": row.source,
                        "source_ability_id": row.ability,
                        "source_unit_instance_id": origin,
                        "source_model_instance_id": bearers[0],
                        "source_wargear_id": gear,
                        "rules_unit_instance_id": unit_instance_id,
                    },
                )
            )
    return tuple(result)


def pact_leadership_permissions(
    state: GameState, player: str, unit: str, preparation: UnitGrantPreparation
) -> tuple[SourceBackedRerollPermissionContext, ...]:
    rows = leadership_permissions(
        state=state,
        player_id=player,
        unit_instance_id=unit,
        roll_type=preparation.leadership_roll_type,
        preparation=preparation,
    )
    if len(rows) > 1:
        raise GameLifecycleError("Competing Leadership permissions need an explicit decision.")
    return rows


def historical_leadership_source(ability_id: str) -> LeadershipRerollSource | None:
    """Use the same printed ability, model and gear as the live grant."""
    for row, profile in _BEARERS.items():
        if row.ability == ability_id:
            return LeadershipRerollSource(
                preparation=pacts.dark_pact_preparation(
                    source_rule_id=pacts.SHADOW_LEGION_SOURCE_RULE_ID
                ),
                source_id=row.source,
                datasheet_id=row.sheet,
                model_profile_id=row.sheet + ":" + profile,
                wargear_id=row.descriptor().source_wargear_id,
                requires_leading=row == _FIREBRAND,
            )
    return None


_BLOODSHED = StockAbility("possessed", "unholy-bloodshed")


def bloodshed_choice(
    state: GameState, player: str, unit: str, request_id: str
) -> CommitmentBonus | None:
    """The physical Possessed unit owns the use even if its leader later separates."""
    component = _BLOODSHED.component(state, player, unit)
    if component is None:
        return None
    for effect in state.persisting_effects_for_unit(component):
        if effect.effect_id != f"{_BLOODSHED.ability}:{component}":
            continue
        # The current selection must still be reproducible while a Pact roll is pending.
        data = effect.effect_payload
        if not isinstance(data, dict) or data.get("commitment_request_id") != request_id:
            return None
    return CommitmentBonus(_BLOODSHED.ability, _BLOODSHED.source, component, "Unholy Bloodshed")


def bloodshed_profile(
    context: WeaponProfileModifierContext, profile: WeaponProfile
) -> WeaponProfile:
    for effect in context.state.persisting_effects_for_unit(context.attacking_unit_instance_id):
        if (
            effect.source_rule_id == _BLOODSHED.ability
            and effect.expiration.expiration_kind is EffectExpirationKind.END_PHASE
            and effect.started_phase is context.source_phase
        ):
            return grant_weapon_ability(
                profile,
                keyword=WeaponKeyword.DEVASTATING_WOUNDS,
                ability=AbilityDescriptor.devastating_wounds(),
                source_id=_BLOODSHED.ability,
                source_instance_id=effect.effect_id,
            )
    return profile
