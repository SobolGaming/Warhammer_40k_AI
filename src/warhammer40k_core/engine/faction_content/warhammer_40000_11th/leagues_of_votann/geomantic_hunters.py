"""December shooting selection and phase-limited profile permission."""

from __future__ import annotations

from warhammer40k_core.core.dice import RerollComponentSelectionPolicy, RerollPermission
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    AttackRerollPermissionBinding,
    AttackRerollPermissionContext,
)
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedGrant,
    ShootingUnitSelectedGrantBinding,
    next_shooting_battle_use,
)
from warhammer40k_core.engine.source_backed_rerolls import SourceBackedRerollPermissionContext

_SOURCE = "40k-app:v1008:5c012224b6d07c01bda5d9f2b99aa4e72df83c281f557e3d70e8f1159bcb9cc6"
_WEAPON = "40k-app:v1008:ab56f2bbbbd8a8dae2b0e50b60ec1fd183cb3f3c28505a8dec019d7d3f1bdc05"


def _select(context: ShootingUnitSelectedContext) -> ShootingUnitSelectedGrant | None:
    state = context.state
    if (
        state.active_player_id != context.player_id
        or state.current_battle_phase is not BattlePhase.SHOOTING
        or state.out_of_phase_shooting_state is not None
    ):
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    if unit.owner_player_id != context.player_id or not any(
        ability.source_id == _SOURCE
        for component in unit.components
        if component.unit.alive_own_models()
        for ability in component.unit.datasheet_abilities
    ):
        return None
    use = next_shooting_battle_use(context, source_id=_SOURCE, limit=2)
    if use is None:
        return None
    return ShootingUnitSelectedGrant(
        hook_id=SELECTION.hook_id,
        source_id=_SOURCE,
        label="Geomantic Hunters",
        decision_effect_payload=use,
        unit_effect_payload={"effect_kind": "weapon_wound_reroll", "weapon_source_id": _WEAPON},
        unit_effect_expiration="end_phase",
    )


def _wound(context: AttackRerollPermissionContext) -> SourceBackedRerollPermissionContext | None:
    profile = context.weapon_profile
    state = context.state
    if (
        context.roll_type != "attack_sequence.wound"
        or context.timing_window != context.roll_type
        or context.source_phase is not BattlePhase.SHOOTING
        or state.current_battle_phase is not BattlePhase.SHOOTING
        or state.active_player_id != context.player_id
        or state.out_of_phase_shooting_state is not None
        or profile is None
        or _WEAPON not in profile.source_ids
        or context.attacker_model_instance_id is None
    ):
        return None
    unit = rules_unit_view_by_id(state=state, unit_instance_id=context.attacking_unit_instance_id)
    if unit.owner_player_id != context.player_id or not any(
        m.model_instance_id == context.attacker_model_instance_id for m in unit.alive_models()
    ):
        return None
    for effect in state.persisting_effects_for_unit(unit.unit_instance_id):
        if (
            effect.source_rule_id == _SOURCE
            and effect.owner_player_id == context.player_id
            and effect.effect_payload
            == {"effect_kind": "weapon_wound_reroll", "weapon_source_id": _WEAPON}
        ):
            return SourceBackedRerollPermissionContext(
                permission=RerollPermission(
                    source_id=_SOURCE,
                    timing_window=context.timing_window,
                    owning_player_id=context.player_id,
                    eligible_roll_type=context.roll_type,
                    component_selection_policy=RerollComponentSelectionPolicy.WHOLE_ROLL,
                ),
                source_payload={
                    "source_rule_id": _SOURCE,
                    "source_unit_instance_id": unit.unit_instance_id,
                    "attacker_model_instance_id": context.attacker_model_instance_id,
                    "weapon_profile_id": profile.profile_id,
                    "effect_id": effect.effect_id,
                },
            )
    return None


SELECTION = ShootingUnitSelectedGrantBinding(
    hook_id=_SOURCE + ":select", source_id=_SOURCE, handler=_select
)
WOUND = AttackRerollPermissionBinding(
    modifier_id=_SOURCE + ":wound", source_id=_SOURCE, handler=_wound
)
