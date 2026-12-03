from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.core.dice import RerollPermission
from warhammer40k_core.engine.abilities import (
    AbilityCatalogIndex,
    AbilitySourceKind,
    ability_record_is_active_generic_rule_ir,
)
from warhammer40k_core.engine.catalog_conditional_leader_queries import (
    conditional_leading_roll_reroll_permissions,
)
from warhammer40k_core.engine.catalog_rule_consumption import (
    catalog_roll_reroll_permissions,
    catalog_unit_roll_reroll_permissions,
)
from warhammer40k_core.engine.catalog_selected_target_charge_effects import (
    catalog_selected_target_charge_reroll_permission_for_unit,
)
from warhammer40k_core.engine.charge_declaration import CHARGE_ROLL_EXPRESSION, CHARGE_ROLL_TYPE
from warhammer40k_core.engine.enhancement_bearers import living_rules_unit_enhancement_ids
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.source_backed_rerolls import (
    source_backed_reroll_permission_contexts_for_unit,
    unique_source_backed_reroll_permission_contexts,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.unit_factory import UnitInstance

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState


def charge_reroll_permission_for_unit(
    *,
    state: GameState,
    player_id: str,
    unit_instance_id: str,
    ability_index: AbilityCatalogIndex,
) -> RerollPermission | None:
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_instance_id)
    if player_id != view.owner_player_id:
        raise GameLifecycleError("Charge reroll player differs from rules-unit owner.")
    source_backed = unique_source_backed_reroll_permission_contexts(
        source_backed_reroll_permission_contexts_for_unit(
            state=state,
            player_id=player_id,
            unit_instance_id=unit_instance_id,
            roll_type=CHARGE_ROLL_TYPE,
            timing_window="after_charge_roll",
        )
    )
    permissions = tuple(
        permission
        for permission in (
            *(
                permission
                for component in view.living_components
                for permission in catalog_unit_roll_reroll_permissions(
                    ability_index=ability_index,
                    unit=component.unit,
                    current_model_instance_ids=current_model_instance_ids_for_charge_unit(
                        state=state, unit=component.unit
                    ),
                    player_id=player_id,
                    roll_type=CHARGE_ROLL_TYPE,
                    timing_window="after_charge_roll",
                )
            ),
            *_catalog_enhancement_charge_roll_reroll_permissions(
                ability_index=ability_index,
                living_enhancement_ids=living_rules_unit_enhancement_ids(state=state, unit=view),
                player_id=player_id,
            ),
            catalog_selected_target_charge_reroll_permission_for_unit(
                state=state,
                player_id=player_id,
                unit_instance_id=unit_instance_id,
            ),
            *(context.permission for context in source_backed),
            *conditional_leading_roll_reroll_permissions(
                state=state,
                rules_unit_instance_id=unit_instance_id,
                player_id=player_id,
                rule_roll_type="charge_roll",
                eligible_roll_type="charge_roll",
                timing_window="after_charge_roll",
            ),
        )
        if permission is not None
    )
    if any(
        permission.owning_player_id != player_id
        or permission.timing_window != "after_charge_roll"
        or permission.eligible_roll_type != CHARGE_ROLL_TYPE
        for permission in permissions
    ):
        raise GameLifecycleError("Charge reroll permission owner, timing or roll type drifted.")
    if len(permissions) < 2:
        return permissions[0] if permissions else None

    full_selection = (tuple(range(CHARGE_ROLL_EXPRESSION.quantity)),)
    dice_choices = {
        full_selection
        if permission.allowed_component_selections is None
        else permission.allowed_component_selections
        for permission in permissions
    }
    if len(dice_choices) != 1:
        raise GameLifecycleError("Charge reroll permissions must offer the same dice choices.")
    # Equivalent permissions open one window for the same dice. A mandatory
    # permission takes precedence, otherwise use a stable source for replay.
    return min(
        permissions,
        key=lambda permission: (not permission.mandatory, permission.source_id),
    )


def _catalog_enhancement_charge_roll_reroll_permissions(
    *,
    ability_index: AbilityCatalogIndex,
    living_enhancement_ids: frozenset[str],
    player_id: str,
) -> tuple[RerollPermission, ...]:
    records = tuple(
        record
        for record in ability_index.records_for(TimingTriggerKind.AFTER_DICE_ROLL)
        if record.source_kind is AbilitySourceKind.ENHANCEMENT
        and record.definition.ability_id in living_enhancement_ids
        and ability_record_is_active_generic_rule_ir(record)
    )
    return catalog_roll_reroll_permissions(
        records=records,
        player_id=player_id,
        roll_type=CHARGE_ROLL_TYPE,
        timing_window="after_charge_roll",
    )


def current_model_instance_ids_for_charge_unit(
    *,
    state: GameState,
    unit: UnitInstance,
) -> tuple[str, ...]:
    if type(unit) is not UnitInstance:
        raise GameLifecycleError("Charge roll current model evidence requires a UnitInstance.")
    battlefield_state = state.battlefield_state
    if battlefield_state is None:
        raise GameLifecycleError("Charge roll current model evidence requires battlefield_state.")
    placement = battlefield_state.unit_placement_by_id(unit.unit_instance_id)
    known_model_ids = {model.model_instance_id for model in unit.own_models}
    current_ids: list[str] = []
    for model_placement in placement.model_placements:
        if model_placement.model_instance_id not in known_model_ids:
            raise GameLifecycleError("Charge roll unit placement contains unknown models.")
        if unit.own_model_by_id(model_placement.model_instance_id).is_alive:
            current_ids.append(model_placement.model_instance_id)
    if not current_ids:
        raise GameLifecycleError("Charge roll current model evidence must not be empty.")
    return tuple(sorted(current_ids))
