"""The Master of Possession pays once per phase to empower only his Psychic attacks."""

from warhammer40k_core.engine.ability_presence import active_ability_model_ids_for_unit
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fight_unit_selected_hooks import (
    FightUnitSelectedContext,
    FightUnitSelectedGrant,
    FightUnitSelectedGrantBinding,
    FightUnitSelectedTimedEffect,
)
from warhammer40k_core.engine.mortal_wound_feel_no_pain_hooks import (
    MortalWoundFeelNoPainContinuationHookBinding,
)
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.runtime_modifiers import (
    HitRollModifierBinding,
    HitRollModifierContext,
    WoundRollModifierBinding,
    WoundRollModifierContext,
)
from warhammer40k_core.engine.selected_unit_wound import SELF_WOUND, continue_payment
from warhammer40k_core.engine.shooting_unit_selected_hooks import (
    ShootingUnitSelectedContext,
    ShootingUnitSelectedGrant,
    ShootingUnitSelectedGrantBinding,
)

from .stock_allies import StockAbility

_RULE = StockAbility("master-of-possession", "sacrificial-dagger")
_HOOK = _RULE.ability
_NAME = "Sacrificial Dagger"


def shooting() -> ShootingUnitSelectedGrantBinding:
    return ShootingUnitSelectedGrantBinding(_HOOK, _RULE.source, _shooting)


def fight() -> FightUnitSelectedGrantBinding:
    return FightUnitSelectedGrantBinding(_HOOK, _RULE.source, _fight)


def hit() -> HitRollModifierBinding:
    return HitRollModifierBinding(_HOOK + ":hit", _RULE.source, _bonus)


def wound() -> WoundRollModifierBinding:
    return WoundRollModifierBinding(_HOOK + ":wound", _RULE.source, _bonus)


def continuation() -> MortalWoundFeelNoPainContinuationHookBinding:
    return MortalWoundFeelNoPainContinuationHookBinding(
        hook_id=_HOOK + ":payment",
        source_id=_RULE.source,
        source_kind=_HOOK,
        handler=continue_payment,
    )


def _effect(
    context: ShootingUnitSelectedContext | FightUnitSelectedContext,
) -> dict[str, JsonValue] | None:
    state = context.state
    unit_id = context.unit_instance_id
    component = _RULE.component(state, context.player_id, unit_id)
    if component is None:
        return None
    view = rules_unit_view_by_id(state=state, unit_instance_id=unit_id)
    (unit,) = (
        c.unit for c in view.rules_present_components if c.unit.unit_instance_id == component
    )
    (bearer,) = active_ability_model_ids_for_unit(state=state, unit=unit)
    if any(
        e.source_rule_id == _RULE.source
        and isinstance(e.effect_payload, dict)
        and e.effect_payload.get("ability_id") == _HOOK
        and e.effect_payload.get(SELF_WOUND) == bearer
        for e in state.persisting_effects
    ):
        return None
    return {"ability_id": _HOOK, SELF_WOUND: bearer, "selection_result_id": context.result_id}


def _shooting(context: ShootingUnitSelectedContext) -> ShootingUnitSelectedGrant | None:
    effect = _effect(context)
    if effect is None:
        return None
    return ShootingUnitSelectedGrant(
        _HOOK,
        _RULE.source,
        _NAME,
        replay_payload=effect,
        unit_effect_payload=effect,
        unit_effect_expiration="end_enclosing_phase",
    )


def _fight(context: FightUnitSelectedContext) -> FightUnitSelectedGrant | None:
    effect = _effect(context)
    if effect is None:
        return None
    return FightUnitSelectedGrant(
        _HOOK,
        _RULE.source,
        _NAME,
        replay_payload=effect,
        timed_effects=(
            FightUnitSelectedTimedEffect(effect_payload=effect, expiration="end_phase"),
        ),
    )


def _bonus(context: HitRollModifierContext | WoundRollModifierContext) -> int:
    if "Psychic" not in context.weapon_profile.keywords:
        return 0
    return int(
        any(
            e.source_rule_id == _RULE.source
            and isinstance(e.effect_payload, dict)
            and e.effect_payload.get("ability_id") == _HOOK
            and e.effect_payload.get(SELF_WOUND) == context.attacker_model_instance_id
            for e in context.state.persisting_effects
        )
    )
