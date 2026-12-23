"""An Explosives enumeration owns engagement reuse for just one query."""

import sys
from types import FrameType

import pytest

from tests.core_stratagem_helpers import _replace_unit_poses
from tests.explosives_helpers import explosives_scene
from tests.support.section15_fixtures import binding, context
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.explosives_selection import (
    ExplosivesSelection,
    explosives_effect_selections,
)
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.engine.stratagems_geometry import _explosives_context_error
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("extra_enemy", [False, True])
def test_engagement_is_reused_only_within_one_explosives_enumeration(extra_enemy: bool) -> None:
    life, units = explosives_scene(extra_friendly=True, extra_enemy=extra_enemy)
    state = life.state
    assert state is not None
    source = units["source"].unit_instance_id
    target = units["target"].unit_instance_id
    ctx = context(state, TimingTriggerKind.DURING_PHASE, player="player-a")
    bound = binding(source, player="player-a")
    targets = (target, units["target-z"].unit_instance_id) if extra_enemy else (target,)
    expected = tuple(
        ExplosivesSelection(model, enemy).to_payload()
        for model in sorted(units["source"].own_model_ids())
        for enemy in targets
    )
    assert len(expected) == 2 * len(targets)
    calls: list[str] = []

    def observe(frame: FrameType, event: str, arg: object) -> None:
        if (
            event == "call"
            and frame.f_code is current_physically_engaged_enemy_rules_unit_ids.__code__
        ):
            calls.append(frame.f_locals["unit_instance_id"])

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        choices = explosives_effect_selections(state=state, context=ctx, target_binding=bound)
    finally:
        sys.setprofile(previous)
    assert choices == expected
    assert calls == [source, *targets]
    assert (
        _explosives_context_error(
            state=state, context=ctx, target_binding=bound, effect_selection={}
        )
        == "malformed_explosives_selection: Explosives selection fields are malformed."
    )

    # A different friendly model engages just the target, leaving the source free.
    _replace_unit_poses(
        state, unit_instance_id=units["other"].unit_instance_id, poses=(Pose.at(19, 10),)
    )
    assert explosives_effect_selections(state=state, context=ctx, target_binding=bound) == (
        expected[1::2] if extra_enemy else ()
    )
    assert (
        _explosives_context_error(
            state=state, context=ctx, target_binding=bound, effect_selection=choices[0]
        )
        == "explosives_target_engaged_with_friendly_unit"
    )
    _replace_unit_poses(state, unit_instance_id=target, poses=(Pose.at(12, 10), Pose.at(12, 12)))
    assert explosives_effect_selections(state=state, context=ctx, target_binding=bound) == ()
    assert (
        _explosives_context_error(
            state=state, context=ctx, target_binding=bound, effect_selection={}
        )
        == "explosives_unit_in_engagement_range"
    )


def test_explosives_second_model_submission_restores_and_replays() -> None:
    life, units = explosives_scene()
    session = LocalGameSession(lifecycle=life)
    request = session.advance_until_decision_or_terminal().decision_request
    assert request is not None
    chosen = sorted(units["source"].own_model_ids())[1]
    (option,) = (
        o
        for o in request.options
        if o.option_id.startswith("use-stratagem:explosives:") and chosen in o.option_id
    )
    status = session.submit_option(
        request_id=request.request_id, option_id=option.option_id, result_id="use-second"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    for _ in range(6):
        nested = status.decision_request
        if nested is None or nested.decision_type != "select_mortal_wound_model":
            break
        assert nested.actor_id == "player-b"
        status = session.submit_option(
            request_id=nested.request_id,
            option_id=nested.options[0].option_id,
            result_id=f"allocate-{nested.request_id}",
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID
    (resolved,) = (
        e.payload
        for e in life.decision_controller.event_log.records
        if e.event_type == "explosives_resolved"
    )
    assert isinstance(resolved, dict)
    assert resolved["source_model_instance_id"] == chosen
    assert resolved["target_unit_instance_id"] == units["target"].unit_instance_id
    saved = session.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(saved)
    assert restored.to_persistence_payload() == saved
    assert (
        ReplayRunner.from_payload(restored.replay_artifact(artifact_id="second-model"))
        .run()
        .reproduced_exactly
    )
