"""Single-recipient restoration must preserve the original model through excess healing."""

from dataclasses import replace

import pytest

from warhammer40k_core.engine.healing import HealingEffect, HealingStep, HealingStepKind
from warhammer40k_core.engine.phase import GameLifecycleError


@pytest.mark.parametrize("explicit", [False, True], ids=["selected", "named"])
def test_model_healing_restore_cannot_reassign_later_points(explicit: bool) -> None:
    first = HealingStep(1, HealingStepKind.HEAL_WOUND, "guard", 5, 6)
    second = HealingStep(2, HealingStepKind.HEAL_WOUND, "guard", 6, 7)
    excess = HealingStep(3, HealingStepKind.NO_EFFECT, None, None, None)
    effect = HealingEffect(
        effect_id="single-heal",
        target_unit_instance_id="attached",
        amount=3,
        opposing_player_id="other",
        source_context=(
            {"healing_model_instance_id": "guard"} if explicit else {"single_model_heal": True}
        ),
        resolved_steps=(first, second, excess),
    )
    assert HealingEffect.from_payload(effect.to_payload()) == effect
    for step in (first, second, excess) if explicit else (second, excess):
        changed = effect.to_payload()
        changed["resolved_steps"][step.step_index - 1] = replace(
            first, step_index=step.step_index, model_instance_id="leader"
        ).to_payload()
        with pytest.raises(GameLifecycleError, match="Single-model healing choice drifted"):
            HealingEffect.from_payload(changed)
        changed["source_context"] = {"heal_wounded_models_only": True}
        assert HealingEffect.from_payload(changed).to_payload() == changed
    resumed = effect.to_payload()
    resumed["resolved_steps"][1] = replace(excess, step_index=2).to_payload()
    resumed["resolved_steps"][2] = replace(second, step_index=3).to_payload()
    with pytest.raises(GameLifecycleError, match="Single-model healing choice drifted"):
        HealingEffect.from_payload(resumed)
