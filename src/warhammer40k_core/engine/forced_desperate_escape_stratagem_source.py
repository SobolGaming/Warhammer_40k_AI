"""Source parameters shared by live and restored paid Fall Back reactions."""

from typing import cast

from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.rules.rule_ir import (
    RuleEffectKind,
    RuleEffectSpec,
    RuleEffectSpecPayload,
    parameter_payload,
)

BATTLE_SHOCK_TIMING = "battle_shock_timing"
AFTER_MOVE = "after_move"
HAZARD_MODIFIER = "desperate_escape_roll_modifier"


def stratagem_escape_source_parameters(
    generic_effect: JsonValue, *, battle_shocked: bool
) -> dict[str, JsonValue]:
    """Bind modern forced-mode options at the Fall Back proposal boundary."""
    if generic_effect is None:
        return {}
    if not isinstance(generic_effect, dict) or not isinstance(generic_effect.get("effect"), dict):
        raise GameLifecycleError("Forced Desperate Escape RuleIR effect is malformed.")
    effect = RuleEffectSpec.from_payload(cast(RuleEffectSpecPayload, generic_effect["effect"]))
    if effect.kind is not RuleEffectKind.FORCE_DESPERATE_ESCAPE_TESTS:
        raise GameLifecycleError("Expected a force Desperate Escape RuleIR effect.")
    params = parameter_payload(effect.parameters)
    timing = params.get(BATTLE_SHOCK_TIMING)
    modifier = params.get("battle_shocked_hazard_roll_modifier")
    bound: dict[str, JsonValue] = {}
    if timing is not None:
        if timing != AFTER_MOVE:
            raise GameLifecycleError("Forced Desperate Escape Battle-shock timing is invalid.")
        bound[BATTLE_SHOCK_TIMING] = AFTER_MOVE
    if modifier is not None:
        if type(modifier) is not int:
            raise GameLifecycleError("Forced Desperate Escape hazard modifier is invalid.")
        bound[HAZARD_MODIFIER] = modifier if battle_shocked else 0
    return bound
