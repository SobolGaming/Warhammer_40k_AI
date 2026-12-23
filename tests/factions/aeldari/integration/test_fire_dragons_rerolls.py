"""Exercise the issued Anvanth Fire Dragons through a live ranged activation."""

from typing import cast

from tests.factions.aeldari.anvanth_v995 import component_detachment_definitions
from tests.support.faction_batch01 import anchor, events, locate, request, scene, selection
from tests.support.section03_fixtures import grid
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    pending,
    shooting_request,
    weapon_rows,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload
from warhammer40k_core.engine.faction_content.common import payload_object
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.replay import ReplayRunner
from warhammer40k_core.geometry.pose import Pose


def test_fire_dragons_roll_against_vehicle() -> None:
    definitions = component_detachment_definitions("corsair-coterie")
    battle = scene(
        definitions,
        (selection(definitions, "000000596", "dragons"),),
        (selection(definitions, "000000611", "spinner"),),
        phase=BattlePhase.SHOOTING,
        detachment_id_by_faction={"aeldari": "corsair-coterie"},
        seed="dragons-vehicle",
        rng_seed_label="fire-dragons",
    )
    locate(battle, "own:dragons", grid(battle.units["own:dragons"], 8, 10))
    locate(battle, "foe:spinner", (Pose.at(19, 11),))
    anchor(battle)
    game = battle.session
    opening = request(game.advance_until_decision_or_terminal())
    if opening.decision_type == "use_stratagem":
        choose(game, opening, "decline_stratagem_window")
    shot = shooting_request(game, "own:dragons")
    rows = [row for row in weapon_rows(shot) if row["wargear_id"] == "000000596:dragon-fusion-gun"]
    assert len(rows) >= 4
    declare_shooting(game, shot, rows[:2], ("foe:spinner",) * 2)
    order = pending(game)
    assert order.decision_type == "select_attack_weapon_group"
    assert order.actor_id == "owner"
    assert len(order.options) == 2
    for option in order.options:
        assert payload_object(option.payload)["target_unit_instance_id"] == "foe:spinner"
    choose(game, order, order.options[0].option_id)
    offered: list[str] = []
    for _ in range(16):
        if events(game, "attack_sequence_completed"):
            break
        step = pending(game)
        assert step.decision_type == "select_dice_reroll", step.to_payload()
        assert step.actor_id == "owner"
        assert [o.option_id for o in step.options] == ["decline", "reroll:0"]
        payload = payload_object(step.payload)
        source = payload_object(payload_object(payload["attack_context"])["source_payload"])
        assert source["effect_kind"] == "catalog_conditional_attack_reroll"
        assert source["source_scope"] == "this_unit"
        assert source["required_target_keywords"] == ["MONSTER", "VEHICLE"]
        assert (
            source["source_rule_id"]
            == "gw-11e-aeldari-aspect-warriors-datasheets-2026-06-14:datasheet:000000596:2"
        )
        assert source["attack_kind"] == "ranged"
        roll = source["roll_type"]
        assert isinstance(roll, str)
        assert roll in ("hit_roll", "wound_roll", "damage_roll")
        offered.append(roll)
        choose(game, step, "reroll:0" if roll == "damage_roll" else "decline")
    assert len(events(game, "attack_sequence_completed")) == 1
    assert offered == ["hit_roll", "wound_roll", "damage_roll", "hit_roll"]
    assert len(events(game, "dice_reroll_declined")) == 3
    (resolved,) = events(game, "dice_reroll_resolved")
    damage = DiceRollState.from_payload(cast(DiceRollStatePayload, resolved))
    assert damage.original_result.spec.roll_type.startswith("random_characteristic.damage.")
    assert damage.original_result.values == (6,)
    (reroll,) = damage.rerolls
    assert reroll.selected_indices == (0,)
    assert damage.current_values == reroll.replacement_result.values == (3,)
    checkpoint = game.to_persistence_payload()
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    replay = ReplayRunner.from_payload(restored.replay_artifact(artifact_id="fusion-shot")).run()
    assert replay.reproduced_exactly
