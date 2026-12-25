"""Native movement decisions for paid December Normal moves."""

from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.sequential_translation_helpers import leading_first_translation_paths
from tests.support.cavalcade_detachment_fixtures import grant_cp
from tests.support.section04_fixtures import body, choose
from tests.support.section09_fixtures import events
from tests.support.section12_fixtures import begin
from tests.support.section21_fixtures import submit_surge
from tests.support.selected_target_defence import A, B

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.battle_shock_state import apply_direct_battle_shock_state
from warhammer40k_core.engine.phase import BattlePhase, LifecycleStatusKind
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th.reactive_move_v1008 import (
    ReactiveMove,
)

TARGET = "army-alpha:target"
MOVE = "generic_stratagem_triggered_normal_move_requested"


def game_for(
    detachment: str,
    gap: float,
    *,
    second_enemy: bool = False,
    enemy2_at_warlord: bool = False,
    cp: int = 1,
    shocked: bool = False,
    phase: BattlePhase = BattlePhase.MOVEMENT,
) -> LocalGameSession:
    from tests.support.reactive_stock import config, poses

    cfg = config(detachment, detachment, second_enemy=second_enemy)
    assert all(a.roster_legality_required for a in cfg.army_muster_requests)
    positions = poses(
        detachment, gap, second_enemy=second_enemy, enemy2_at_warlord=enemy2_at_warlord
    )
    enemies = ("enemy", "enemy2") if second_enemy else ("enemy",)
    life, _ = fight_lifecycle(
        game_id=cfg.game_id,
        alpha_unit_ids=tuple(k for k in positions if k not in enemies),
        enemy_unit_ids=enemies,
        origins={k: v[0] for k, v in positions.items()},
        poses_by_unit_key=positions,
        config=cfg,
        battle_phase=phase,
        turn_player_id=B,
        record_deployment=True,
    )
    assert life.state is not None
    if cp:
        grant_cp(life.state, player_id=A, amount=cp)
    if shocked:
        apply_direct_battle_shock_state(
            state=life.state,
            player_id=A,
            unit_instance_id=TARGET,
            source_result_id="fixture:prior-shock",
            battle_round=life.state.battle_round,
        )
    return LocalGameSession(life)


def _poses(game: LocalGameSession) -> dict[str, Pose]:
    state = game.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    return {
        m.model_instance_id: m.pose
        for m in state.battlefield_state.unit_placement_by_id(TARGET).model_placements
    }


def accept_move(game: LocalGameSession, p: ReactiveMove) -> LocalGameSession:
    offer = begin(game)
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    assert begin(game) == offer
    choose(game, offer, f"use-stratagem:{p.card.stratagem_id}:target:{TARGET}")
    selection = begin(game)
    assert body(selection)["source_rule_id"] == p.card.source_id
    (move,) = events(game, MOVE)
    assert move["unit_instance_id"] == TARGET
    roll = move["distance_roll"]
    limit = move["max_distance_inches"]
    if p.distance == "fixed6":
        assert roll is None
        assert limit == 6
    elif p.distance == "d6":
        assert isinstance(roll, dict)
        assert limit == roll["current_total"]
        assert limit in range(1, 7)
    else:
        assert isinstance(roll, dict)
        value = roll["value"]
        assert isinstance(value, int)
        assert value in range(1, 4)
        assert limit == value + 3
    choose(game, selection, f"triggered:{TARGET}")
    proposal = begin(game)
    game = LocalGameSession.from_persistence_payload(game.to_persistence_payload())
    assert begin(game) == proposal
    starts = _poses(game)
    ends = {
        key: Pose.at(
            pose.position.x - 0.125,
            pose.position.y,
            pose.position.z,
            facing_degrees=pose.facing.degrees,
        )
        for key, pose in starts.items()
    }
    path = PathWitness.for_paths(
        leading_first_translation_paths(
            tuple((key, (pose, ends[key])) for key, pose in starts.items()), dx=-0.125
        )
    )
    result = submit_surge(game, proposal, path)
    assert result.status_kind is not LifecycleStatusKind.INVALID, result
    assert _poses(game) == ends
    (spend,) = events(game, "command_points_spent")
    assert spend["applied_amount"] == 1
    assert len(events(game, "triggered_movement_resolved")) == 1
    assert (
        ReplayRunner.from_payload(game.replay_artifact(artifact_id=p.detachment))
        .run()
        .reproduced_exactly
    )
    return game
