from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.engine.battlefield_presence import battlefield_scenario_for_state
from warhammer40k_core.engine.battlefield_state import geometry_model_for_placement
from warhammer40k_core.engine.effects import GENERIC_RULE_EFFECT_KIND
from warhammer40k_core.engine.generic_rule_attack_conditions import (
    generic_rule_parameters_from_effect_payload,
)
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.physical_engagement import (
    geometry_models_are_physically_engaged,
    physical_geometry_models_for_rules_unit,
)
from warhammer40k_core.engine.rules_units import (
    current_rules_unit_views_for_canonical_identity,
    rules_unit_identity_history_contains,
    rules_unit_view_by_id,
)
from warhammer40k_core.rules.rule_ir import RuleEffectKind

if TYPE_CHECKING:
    from warhammer40k_core.engine.game_state import GameState

ENGAGED_ATTACK_TARGET_STATUS = "compelled_attack_target_while_engaged"


def compelled_attack_target_ids(
    *, state: GameState, attacking_model_instance_id: str
) -> tuple[str, ...]:
    """Return the current canonical targets that this model is compelled to attack."""
    if state.current_battle_phase is not BattlePhase.FIGHT:
        return ()
    declared_targets = {
        target_id
        for active in state.persisting_effects
        if isinstance(payload := active.effect_payload, dict)
        and payload.get("effect_kind") == GENERIC_RULE_EFFECT_KIND
        and isinstance(effect := payload.get("effect"), dict)
        and effect.get("kind") == RuleEffectKind.SET_CONTEXTUAL_STATUS.value
        and generic_rule_parameters_from_effect_payload(effect).get("status")
        == ENGAGED_ATTACK_TARGET_STATUS
        for target_id in active.target_unit_instance_ids
    }
    if not declared_targets:
        return ()
    scenario = battlefield_scenario_for_state(state=state)
    placement = scenario.battlefield_state.model_placement_or_none(attacking_model_instance_id)
    if placement is None or not scenario.model_is_present_at_placement(placement):
        return ()
    model = scenario.model_instance_for_placement(placement)
    owner = rules_unit_view_by_id(
        state=state, unit_instance_id=state.unit_instance_id_for_model(attacking_model_instance_id)
    ).owner_player_id
    attacker = geometry_model_for_placement(model=model, placement=placement)
    descriptor = state.runtime_ruleset_descriptor()
    return tuple(
        sorted(
            {
                view.unit_instance_id
                for declared_target in declared_targets
                for view in current_rules_unit_views_for_canonical_identity(
                    state=state, unit_instance_id=declared_target
                )
                if view.owner_player_id != owner
                and view.alive_models()
                and geometry_models_are_physically_engaged(
                    first_models=(attacker,),
                    second_models=physical_geometry_models_for_rules_unit(
                        scenario=scenario, unit_instance_id=view.unit_instance_id
                    ),
                    ruleset_descriptor=descriptor,
                )
            }
        )
    )


def restrict_compelled_attack_targets(
    *,
    state: GameState | None,
    attacking_model_instance_id: str,
    legal_target_ids: tuple[str, ...],
) -> tuple[str, ...]:
    if state is None or not legal_target_ids:
        return legal_target_ids
    compelled = compelled_attack_target_ids(
        state=state, attacking_model_instance_id=attacking_model_instance_id
    )
    if not compelled:
        return legal_target_ids
    return tuple(
        target_id
        for target_id in legal_target_ids
        if rules_unit_identity_history_contains(
            state=state, identity_ids=compelled, unit_instance_id=target_id
        )
    )
