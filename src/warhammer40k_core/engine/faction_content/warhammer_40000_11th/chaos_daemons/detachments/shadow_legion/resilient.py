"""December model-bound allocation defences. Keep the physical bearer distinct."""

from warhammer40k_core.core.modifiers import RollModifierOperation
from warhammer40k_core.engine.allocated_attack_damage_modifiers import (
    AllocatedAttackDamageModifierBinding,
    AllocatedAttackDamageModifierContext,
)
from warhammer40k_core.engine.attack_gathering_dependencies import AttackGatheringDependency
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id

from .stock_allies import FORMIDABLY_RESILIENT as _RESILIENT

_DIVISOR = 2


def _divisor(context: AllocatedAttackDamageModifierContext) -> int:
    state = context.state
    target = rules_unit_view_by_id(state=state, unit_instance_id=context.target_unit_instance_id)
    model = context.allocated_model_instance_id
    # Do not confer a character's defence on a bodyguard or a retained casualty.
    if not any(
        m.model_instance_id == model and m.is_alive and m.datasheet_id == _RESILIENT.sheet
        for m in target.own_models
    ):
        return 0
    source = _RESILIENT.component(state, target.owner_player_id, target.unit_instance_id, model)
    if source is None or target.component_unit_id_for_model(model) != source:
        return 0
    return _DIVISOR


def binding() -> AllocatedAttackDamageModifierBinding:
    return AllocatedAttackDamageModifierBinding(
        _RESILIENT.ability,
        _RESILIENT.source,
        _divisor,
        gathering_dependency=AttackGatheringDependency.TARGET_ONLY,
        operation=RollModifierOperation.DIVIDE,
        fixed_divisor=_DIVISOR,
    )
