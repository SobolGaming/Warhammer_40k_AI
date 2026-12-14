"""Eager to Kill reads the authoritative turn/setup history, including attached units."""

from warhammer40k_core.core.modifiers import RollModifier
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    ChargeRollModifierBinding,
    ChargeRollModifierContext,
)

SOURCE = "40k-app-v1008:emperors-children:elegant-brutes:eager-to-kill"

CONTRIBUTION_ID = SOURCE


def eager_to_kill(context: ChargeRollModifierContext) -> tuple[RollModifier, ...]:
    state = context.state
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    army = state.army_definition_for_player(unit.owner_player_id)
    if (
        army is None
        or "elegant-brutes" not in army.detachment_selection.detachment_ids
        or "EMPEROR'S CHILDREN" not in unit.faction_keywords
        or "TERMINATOR" not in unit.keywords
    ):
        return ()
    models = {m.model_instance_id for m in unit.alive_models()}
    if not any(
        row.setup_kind is not None
        and row.battle_round == state.battle_round
        and row.turn_player_id == state.active_player_id
        and not models.isdisjoint(row.model_instance_ids)
        for row in state.phase_movement_history
    ):
        return ()
    return (RollModifier(modifier_id=SOURCE, source_id=SOURCE, operand=1),)


def runtime_contribution() -> RuntimeContentContribution:
    return RuntimeContentContribution(
        contribution_id=CONTRIBUTION_ID,
        charge_roll_modifier_bindings=(
            ChargeRollModifierBinding(modifier_id=SOURCE, source_id=SOURCE, handler=eager_to_kill),
        ),
    )
