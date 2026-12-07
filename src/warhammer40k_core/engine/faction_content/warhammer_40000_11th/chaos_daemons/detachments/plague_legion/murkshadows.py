"""Murkshadows increases the selected infantry unit's Normal Move characteristic."""

from dataclasses import replace

from warhammer40k_core.core.modifiers import ModifierOperation, ModifierTerm
from warhammer40k_core.engine.advance_hooks import (
    AdvanceMoveContext,
    AdvanceMoveGrant,
    AdvanceMoveHookBinding,
)
from warhammer40k_core.engine.faction_content.stratagem_activation import (
    source_backed_detachment_stratagem_activation_records,
)
from warhammer40k_core.engine.movement_budget_modifiers import MovementBudgetModifierContext
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError
from warhammer40k_core.engine.runtime_modifiers import MovementBudgetModifierBinding
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.engine.stratagems_model import CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.MURKSHADOWS_SOURCE_ID
_NORMAL_MOVE_HOOK_ID = f"{_SOURCE_ID}:normal-move"
_EFFECT_KIND = "murkshadows_normal_move"


def stratagem_record() -> StratagemCatalogRecord:
    (record,) = tuple(
        row
        for row in source_backed_detachment_stratagem_activation_records()
        if row.detachment_id == source.PLAGUE_LEGION
        and row.definition.stratagem_id == source.MURKSHADOWS_STRATAGEM_ID
    )
    definition = record.definition
    if (
        definition.name != "MURKSHADOWS"
        or definition.timing.phase is not BattlePhase.MOVEMENT
        or definition.command_point_cost != 1
    ):
        raise GameLifecycleError("Murkshadows source identity drifted.")
    return replace(
        record,
        definition=replace(
            definition,
            source_id=_SOURCE_ID,
            timing=replace(definition.timing, trigger_kind=TimingTriggerKind.DURING_PHASE),
            target_spec=replace(
                definition.target_spec,
                target_policy_id=CANONICAL_FRIENDLY_RULES_UNIT_TARGET_POLICY_ID,
                required_keywords=("INFANTRY", "NURGLE"),
                required_faction_keywords=(source.LEGIONES_DAEMONICA,),
            ),
            # The accepted use record is the source consulted at Normal Move resolution.
            handler_id="record_only",
            effect_payload={"requires_own_turn": True},
        ),
    )


def movement_modifier_binding() -> MovementBudgetModifierBinding:
    return MovementBudgetModifierBinding(
        modifier_id=f"{_SOURCE_ID}:normal-move-characteristic",
        source_id=_SOURCE_ID,
        handler=_normal_move_modifier,
    )


def normal_move_grant_binding() -> AdvanceMoveHookBinding:
    return AdvanceMoveHookBinding(
        hook_id=_NORMAL_MOVE_HOOK_ID, source_id=_SOURCE_ID, handler=_normal_move_grant
    )


def _normal_move_grant(context: AdvanceMoveContext) -> AdvanceMoveGrant | None:
    if context.movement_phase_action != "normal_move":
        return None
    state = context.state
    movement = state.movement_phase_state
    selection = None if movement is None else movement.active_selection
    if selection is None or selection.unit_instance_id != context.unit_instance_id:
        return None
    use = next(
        (
            row
            for row in state.stratagem_use_records_for_player(context.player_id)
            if row.source_id == _SOURCE_ID
            and row.effects_resolved
            and row.battle_round == context.battle_round
            and row.active_player_id == context.player_id
            and row.phase is BattlePhase.MOVEMENT
            and context.unit_instance_id in row.targeted_unit_instance_ids
        ),
        None,
    )
    if use is None:
        return None
    return AdvanceMoveGrant(
        hook_id=_NORMAL_MOVE_HOOK_ID,
        source_id=_SOURCE_ID,
        label="Murkshadows",
        granted_ranged_weapon_keywords=(),
        automatic=True,
        unit_effect_payload={
            "effect_kind": _EFFECT_KIND,
            "activation_result_id": selection.result_id,
            "stratagem_use_id": use.use_id,
        },
        unit_effect_expiration="end_phase",
    )


def _normal_move_modifier(context: MovementBudgetModifierContext) -> tuple[ModifierTerm, ...]:
    state = context.state
    movement = state.movement_phase_state
    selection = None if movement is None else movement.active_selection
    if (
        state.current_battle_phase is not BattlePhase.MOVEMENT
        or selection is None
        or selection.unit_instance_id != context.unit_instance_id
    ):
        return ()
    if any(
        effect.source_rule_id == _SOURCE_ID
        and isinstance(effect.effect_payload, dict)
        and effect.effect_payload.get("effect_kind") == _EFFECT_KIND
        and effect.effect_payload.get("activation_result_id") == selection.result_id
        for effect in state.persisting_effects_for_unit(context.unit_instance_id)
    ):
        return (ModifierTerm(ModifierOperation.ADD, source.MURKSHADOWS_NORMAL_MOVE_BONUS),)
    return ()
