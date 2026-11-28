"""Project one source-owned optional weapon modifier per selected-fight choice."""

from functools import partial

from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedContext,
    FightUnitSelectedGrant,
    FightUnitSelectedGrantBinding,
    FightUnitSelectedTimedEffect,
)
from warhammer40k_core.engine.rule_execution import (
    RuleExecutionContext,
    generic_rule_effect_payload,
)
from warhammer40k_core.engine.rule_target_resolution import unit_has_required_keywords
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.rules.rule_ir import RuleClause, RuleIR


def fight_activation_weapon_choice_binding(
    *,
    faction_id: str,
    detachment_id: str,
    rule_ir: RuleIR,
    clause: RuleClause,
    label: str,
    required_datasheet_source_id: str,
    requires: tuple[str, ...],
    excludes: tuple[str, ...],
) -> FightUnitSelectedGrantBinding:
    hook_id = f"{rule_ir.rule_id}:{clause.clause_id}"
    return FightUnitSelectedGrantBinding(
        hook_id=hook_id,
        source_id=rule_ir.source_id,
        handler=partial(
            _fight_activation_grant,
            faction_id=faction_id,
            detachment_id=detachment_id,
            rule_ir=rule_ir,
            clause=clause,
            label=label,
            required_datasheet_source_id=required_datasheet_source_id,
            requires=requires,
            excludes=excludes,
            hook_id=hook_id,
        ),
    )


def _fight_activation_grant(
    context: FightUnitSelectedContext,
    *,
    faction_id: str,
    detachment_id: str,
    rule_ir: RuleIR,
    clause: RuleClause,
    label: str,
    required_datasheet_source_id: str,
    requires: tuple[str, ...],
    excludes: tuple[str, ...],
    hook_id: str,
) -> FightUnitSelectedGrant | None:
    state = context.state
    army = state.army_definition_for_player(context.player_id)
    if (
        army is None
        or army.detachment_selection.faction_id != faction_id
        or detachment_id not in army.detachment_selection.detachment_ids
    ):
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    if unit.owner_player_id != context.player_id or not any(
        required_datasheet_source_id in component.unit.datasheet_source_ids
        for component in unit.rules_present_components
    ):
        return None
    keywords = {
        "unit_keywords": unit.keywords,
        "faction_keywords": unit.faction_keywords,
        "name_keywords": unit.datasheet_name_keywords,
    }
    if not unit_has_required_keywords(required_keywords=requires, **keywords) or any(
        unit_has_required_keywords(required_keywords=(keyword,), **keywords) for keyword in excludes
    ):
        return None
    execution_context = RuleExecutionContext(
        game_id=state.game_id,
        player_id=context.player_id,
        battle_round=context.battle_round,
        phase=context.source_phase,
        active_player_id=state.active_player_id,
        timing_window_id="selected_to_fight",
        source_unit_instance_id=unit.unit_instance_id,
        target_unit_instance_ids=(unit.unit_instance_id,),
        target_player_id=context.player_id,
        record_persisting_effects=False,
    )
    return FightUnitSelectedGrant(
        hook_id=hook_id,
        source_id=rule_ir.source_id,
        label=label,
        timed_effects=tuple(
            FightUnitSelectedTimedEffect(
                effect_payload={
                    **generic_rule_effect_payload(
                        rule_ir=rule_ir,
                        clause=clause,
                        effect=effect,
                        context=execution_context,
                    ),
                    "fight_activation": {
                        "request_id": context.request_id,
                        "result_id": context.result_id,
                    },
                },
                expiration="end_phase",
            )
            for effect in clause.effects
        ),
    )
