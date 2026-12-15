"""Mechanised Murder follows the attacking physical model through unit changes."""

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.battlefield_state import BattlefieldPlacementKind
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext

SOURCE = "40k-app-v1008:emperors-children:rapid-evisceration:mechanised-murder"
CONTRIBUTION_ID = SOURCE
_ROLL_KEYS = {
    "attack_sequence.hit": "conditional_hit_reroll",
    "attack_sequence.wound": "conditional_wound_reroll",
}


def _reroll(context: AttackRerollPermissionContext) -> SourceBackedRerollPermissionContext | None:
    state = context.state
    model_id = context.attacker_model_instance_id
    army = state.army_definition_for_player(context.player_id)
    if (
        model_id is None
        or context.roll_type not in _ROLL_KEYS
        or context.timing_window != context.roll_type
        or army is None
        or "rapid-evisceration" not in army.detachment_selection.detachment_ids
    ):
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.attacking_unit_instance_id)
    model = unit.model_by_id(model_id)
    if (
        unit.owner_player_id != context.player_id
        or "EMPEROR'S CHILDREN" not in model.faction_keywords
    ):
        return None
    if "TRANSPORT" not in model.keywords and not any(
        row.setup_kind is BattlefieldPlacementKind.DISEMBARK
        and row.turn_player_id == state.active_player_id
        and row.battle_round == state.battle_round
        and model_id in row.model_instance_ids
        for row in state.phase_movement_history
    ):
        return None
    return SourceBackedRerollPermissionContext(
        permission=RerollPermission(
            source_id=SOURCE,
            timing_window=context.timing_window,
            owning_player_id=context.player_id,
            eligible_roll_type=context.roll_type,
            component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
        ),
        source_payload={_ROLL_KEYS[context.roll_type]: {"reroll_unmodified_values": [1]}},
    )


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        attack_reroll_permission_bindings=(
            AttackRerollPermissionBinding(
                modifier_id=SOURCE,
                source_id=SOURCE,
                handler=_reroll,
            ),
        ),
    )
