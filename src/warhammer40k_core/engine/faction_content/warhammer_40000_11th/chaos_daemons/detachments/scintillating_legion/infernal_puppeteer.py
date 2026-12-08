"""The bearer exploits enemies visible to its Tzeentch Daemons allies."""

from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.effects import EffectExpiration, PersistingEffect
from warhammer40k_core.engine.enhancement_bearers import assigned_enhancement_bearer_model_ids
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.ranged_rule_effects import detection_range_bonus_payload
from warhammer40k_core.engine.rules_unit_geometry import placed_alive_geometry_models_for_rules_unit
from warhammer40k_core.engine.rules_units import (
    placed_alive_rules_unit_views,
    rules_unit_view_by_id,
)
from warhammer40k_core.engine.shooting_targets import unit_has_line_of_sight_to_target
from warhammer40k_core.engine.shooting_terrain_visibility import shooting_terrain_areas_for_state
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedEffectGrant,
    ShootingUnitSelectedHookBinding,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_mono_god_2026_09 as source,
)

_SOURCE_ID = source.INFERNAL_PUPPETEER_SOURCE_ID
_HOOK_ID = f"{_SOURCE_ID}:selected-to-shoot"
_EFFECT_KIND = "infernal_puppeteer"


def shooting_hook_binding() -> ShootingUnitSelectedHookBinding:
    return ShootingUnitSelectedHookBinding(
        hook_id=_HOOK_ID, source_id=_SOURCE_ID, handler=_grant_detection_bonus
    )


def _grant_detection_bonus(
    context: ShootingUnitSelectedContext,
) -> tuple[ShootingUnitSelectedEffectGrant, ...]:
    state = context.state
    if (
        state.current_battle_phase is not BattlePhase.SHOOTING
        or state.active_player_id != context.player_id
        or state.out_of_phase_shooting_state is not None
        or state.battlefield_state is None
    ):
        return ()
    army = state.army_definition_for_player(context.player_id)
    if army is None or source.SCINTILLATING_LEGION not in army.detachment_selection.detachment_ids:
        return ()
    selected = rules_unit_view_by_id(state=state, unit_instance_id=context.unit_instance_id)
    if selected.owner_player_id != context.player_id:
        return ()
    assigned_ids = assigned_enhancement_bearer_model_ids(
        army, enhancement_id=source.INFERNAL_PUPPETEER_ENHANCEMENT_ID
    )
    placed_ids = {
        model.model_id
        for model in placed_alive_geometry_models_for_rules_unit(
            state=state, unit_instance_id=context.unit_instance_id
        )
    }
    if not any(
        model.model_instance_id in assigned_ids
        and model.model_instance_id in placed_ids
        and {"TZEENTCH", "MONSTER"}.issubset(model.keywords)
        and source.LEGIONES_DAEMONICA in model.faction_keywords
        for model in selected.own_models
    ):
        return ()

    units = placed_alive_rules_unit_views(state=state)
    scenario = battlefield_scenario_for_state(state=state)
    battlefield = scenario.battlefield_state
    observer_units = tuple(
        component.unit
        for unit in units
        if unit.owner_player_id == context.player_id
        and source.LEGIONES_DAEMONICA in unit.faction_keywords
        and "TZEENTCH" in unit.keywords
        for component in unit.components
        if battlefield.unit_placement_or_none(component.unit.unit_instance_id) is not None
    )
    ruleset = state.runtime_ruleset_descriptor()
    terrain_areas = shooting_terrain_areas_for_state(state)
    targets = tuple(
        sorted(
            target.unit_instance_id
            for target in units
            if target.owner_player_id != context.player_id
            and any(
                unit_has_line_of_sight_to_target(
                    state=state,
                    scenario=scenario,
                    ruleset_descriptor=ruleset,
                    observing_unit=observer,
                    target_unit_id=target.unit_instance_id,
                    placed_alive_models_only=True,
                    terrain_features=battlefield.terrain_features,
                    terrain_areas=terrain_areas,
                )
                for observer in observer_units
            )
        )
    )
    if not targets:
        return ()
    effect = PersistingEffect(
        effect_id=f"{context.result_id}:{_EFFECT_KIND}",
        source_rule_id=_SOURCE_ID,
        owner_player_id=context.player_id,
        target_unit_instance_ids=targets,
        started_battle_round=context.battle_round,
        started_phase=BattlePhase.SHOOTING,
        expiration=EffectExpiration.end_phase(
            battle_round=context.battle_round,
            phase=BattlePhase.SHOOTING,
            player_id=context.player_id,
        ),
        effect_payload=detection_range_bonus_payload(
            bonus_inches=source.INFERNAL_PUPPETEER_DETECTION_BONUS,
            source_rule_kind=_EFFECT_KIND,
            source_unit_instance_id=context.unit_instance_id,
            source_decision_request_id=context.request_id,
            source_decision_result_id=context.result_id,
            expires_when_source_unit_has_shot=True,
        ),
    )
    return (
        ShootingUnitSelectedEffectGrant(
            hook_id=_HOOK_ID,
            source_id=_SOURCE_ID,
            unit_instance_id=context.unit_instance_id,
            persisting_effect=effect,
        ),
    )
