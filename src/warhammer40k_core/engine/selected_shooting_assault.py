"""Core 10.02 selects a unit before 10.05 checks for an Assault weapon."""

from warhammer40k_core.core.weapon_profiles import WeaponKeyword, WeaponProfile
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.generic_rule_attack_hooks import (
    generic_rule_matching_unit_effects,
    profile_with_weapon_ability_grant,
)
from warhammer40k_core.engine.rule_execution import scoped_rule_ir_from_execution_payload
from warhammer40k_core.engine.stratagem_cost_modifiers import StratagemCostModifierRegistry
from warhammer40k_core.engine.stratagems import (
    GENERIC_RULE_IR_STRATAGEM_HANDLER_ID,
    SELECTED_TO_SHOOT_TARGET_POLICY_ID,
    SELECTED_TO_SHOOT_UNIT_CONTEXT_KEY,
    StratagemCatalogIndex,
    StratagemDefinition,
    StratagemEligibilityContext,
    stratagem_use_options_from_index,
)
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.rules.rule_ir import RuleEffectKind, RuleTargetKind, parameter_payload

# Only unconditional unit-wide grants can be evaluated before a target exists.
_ASSAULT = {
    "attack_role": "attacker",
    "weapon_scope": "ranged",
    "weapon_ability": WeaponKeyword.ASSAULT.value,
}


def _grants_assault(definition: StratagemDefinition) -> bool:
    if (
        definition.handler_id != GENERIC_RULE_IR_STRATAGEM_HANDLER_ID
        or definition.target_spec.target_policy_id != SELECTED_TO_SHOOT_TARGET_POLICY_ID
    ):
        return False
    rule = scoped_rule_ir_from_execution_payload(definition.effect_payload)
    return any(
        not clause.conditions
        and clause.target is not None
        and clause.target.kind is RuleTargetKind.FRIENDLY_UNIT
        and not clause.target.parameters
        and effect.kind is RuleEffectKind.GRANT_WEAPON_ABILITY
        and parameter_payload(effect.parameters) == _ASSAULT
        for clause in rule.clauses
        for effect in clause.effects
    )


def assault_available_on_selection(
    *,
    state: GameState,
    player_id: str,
    unit_id: str,
    index: StratagemCatalogIndex,
    costs: StratagemCostModifierRegistry,
) -> bool:
    """Preview the same finite choices, including target, cost and frequency gates."""
    trigger = TimingTriggerKind.JUST_AFTER_FRIENDLY_UNIT_SELECTED_TO_SHOOT
    candidates = tuple(r for r in index.records_for(trigger) if _grants_assault(r.definition))
    if not candidates:
        return False
    context = StratagemEligibilityContext.from_state(
        state=state,
        player_id=player_id,
        trigger_kind=trigger,
        trigger_payload={
            SELECTED_TO_SHOOT_UNIT_CONTEXT_KEY: unit_id,
            "selected_unit_instance_id": unit_id,
        },
    )
    return bool(
        stratagem_use_options_from_index(
            state=state,
            index=StratagemCatalogIndex.from_records(candidates),
            context=context,
            stratagem_cost_modifier_registry=costs,
        )
    )


def with_paid_assault(
    *,
    state: GameState,
    unit_id: str,
    player_id: str,
    profile: WeaponProfile,
) -> WeaponProfile:
    """Use the same source slot as attack gathering, so it cannot stack with itself."""
    for effect in generic_rule_matching_unit_effects(
        state=state,
        unit_instance_id=unit_id,
        effect_kind=RuleEffectKind.GRANT_WEAPON_ABILITY,
    ):
        if (
            effect.target_kind is RuleTargetKind.FRIENDLY_UNIT
            and effect.persisting_effect.owner_player_id == player_id
            and not effect.conditions
            and effect.parameters == _ASSAULT
        ):
            profile = profile_with_weapon_ability_grant(profile=profile, effect=effect)
    return profile
