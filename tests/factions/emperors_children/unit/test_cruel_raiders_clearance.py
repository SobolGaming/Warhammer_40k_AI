"""Cruel Raiders checks the nearest enemy rim at the end of the opponent's Fight phase."""

import math
from functools import partial

import pytest

from tests.factions.emperors_children.mercurial_coterie_v995 import (
    mercurial_coterie_config,
    phase_fixture,
)
from tests.shared.category_migration.ws14_generic_ir_lifecycle_shared_lifecycle import (
    _grant_cp,
    _replace_unit_poses,
)
from warhammer40k_core.core.ruleset_descriptor import FightPhaseStepKind
from warhammer40k_core.engine.boundary_sequencing import resolve_boundary_candidates
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.fight_order import FightPhaseState, FightsFirstRegistry
from warhammer40k_core.engine.game_state import GameState
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatus
from warhammer40k_core.engine.timing_windows import TimingTriggerKind
from warhammer40k_core.engine.turn_end_hooks import TurnEndRequestContext
from warhammer40k_core.geometry.pose import Pose


@pytest.mark.parametrize("gap", [2.99998, 3.00002])
def test_cruel_raiders_oval_enemy_clearance(gap: float) -> None:
    config = mercurial_coterie_config()
    state, runtime, descriptor = phase_fixture(
        config, phase=BattlePhase.FIGHT, player_id="player-b"
    )
    _grant_cp(state, player_id="player-a", amount=1)
    state.fight_phase_state = FightPhaseState.start(
        battle_round=1,
        active_player_id="player-b",
        policy=descriptor.fight_policy,
        engaged_at_fight_step_start_unit_ids=(),
        fights_first_registry=FightsFirstRegistry(),
    ).with_current_step(current_step=FightPhaseStepKind.END, policy=descriptor.fight_policy)
    target = "wave2-a:daemon-prince-of-slaanesh"
    # The Prince faces the outward normal through a point between adjacent
    # samples of the Maulerfiend's 120 x 92 mm ellipse.
    angle = math.pi / 256
    a, b, radius = 60 / 25.4, 46 / 25.4, 30 / 25.4
    nx, ny = math.cos(angle) / a, math.sin(angle) / b
    offset = (radius + gap) / math.hypot(nx, ny)
    for unit_id, pose in (
        (target, Pose.at(5, 20)),
        ("wave2-a:fulgrim", Pose.at(5, 38)),
        ("wave2-a:maulerfiend", Pose.at(24, 30)),
        ("wave2-b:fulgrim", Pose.at(11, 38)),
        (
            "wave2-b:maulerfiend",
            Pose.at(5 + a * math.cos(angle) + offset * nx, 20 + b * math.sin(angle) + offset * ny),
        ),
    ):
        _replace_unit_poses(state, unit_instance_id=unit_id, poses=(pose,))

    def offers(game: GameState) -> tuple[str, ...]:
        decisions = DecisionController()
        context = TurnEndRequestContext(
            state=game,
            decisions=decisions,
            completed_phase=BattlePhase.FIGHT,
            trigger_kind=TimingTriggerKind.END_PHASE,
            ruleset_descriptor=descriptor,
            army_catalog=config.army_catalog,
        )
        status = resolve_boundary_candidates(
            state=game,
            decisions=decisions,
            trigger_kind=TimingTriggerKind.END_PHASE,
            discover=partial(runtime.turn_end_hook_registry.candidates_for, context),
        )
        if status is None:
            return ()
        assert isinstance(status, LifecycleStatus)
        assert status.decision_request is not None
        return tuple(option.option_id for option in status.decision_request.options)

    saved = state.to_payload()
    actual = offers(state)
    assert actual == offers(GameState.from_payload(saved))
    assert (f"use-stratagem:000009999007:target:{target}" in actual) is (gap > 3)
