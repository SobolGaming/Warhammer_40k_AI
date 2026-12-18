"""Cult of Blood's optional Hit reroll in one native Fight activation."""

from dataclasses import replace
from math import isclose
from typing import cast

from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    assert_exact_replay,
    config_for_cult,
)
from tests.factions.world_eaters.gameplay_helpers import events
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.psychic_modifier_helpers import pending_request, submit_fixture_request
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import unit_placement

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.dice import DiceRollState, DiceRollStatePayload
from warhammer40k_core.engine.army_mustering import muster_army
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest, ProposalKind
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

UNIT = "cult-a:goremongers"
FOE = "cult-b:angron"
MONSTER = "cult-a:angron"


def _checkpoint() -> LocalGameSession:
    config = config_for_cult()
    catalog = config.army_catalog
    mission = config.mission_setup
    assert catalog is not None
    assert mission is not None
    attacker, defender = config.army_muster_requests
    attacker = replace(
        attacker,
        unit_selections=tuple(
            u for u in attacker.unit_selections if u.unit_selection_id != "jakhals"
        ),
        unit_points=tuple(u for u in attacker.unit_points if u.unit_selection_id != "jakhals"),
    )
    defender = replace(
        defender,
        unit_selections=tuple(
            u for u in defender.unit_selections if u.unit_selection_id == "angron"
        ),
        unit_points=tuple(u for u in defender.unit_points if u.unit_selection_id == "angron"),
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="cult-fight-fixture",
        deployment_map_id="cult-fight-fixture",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = replace(config, army_muster_requests=(attacker, defender), mission_setup=mission)
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None
    # Only the leading model engages the enemy. The trailing model is
    # 5.9" from the friendly Monster, measuring between 32 and 100 mm bases.
    coords = {
        UNIT: tuple(Pose.at(18 + 1.4 * i, 22) for i in range(8)),
        FOE: (Pose.at(18 - 66 / 25.4 - 0.45, 22),),
        MONSTER: (Pose.at(18 + 7 * 1.4 + 66 / 25.4 + 5.9, 22),),
    }
    placed: list[PlacedArmy] = []
    for req in config.army_muster_requests:
        army = muster_army(catalog=catalog, request=req, model_geometries=config.model_geometries)
        state.record_army_definition(army)
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=army.player_id))
        placed.append(
            PlacedArmy(
                army.army_id,
                army.player_id,
                tuple(
                    unit_placement(army.army_id, army.player_id, u, coords[u.unit_instance_id])
                    for u in army.units
                ),
            )
        )
    state.record_battlefield_state(
        BattlefieldRuntimeState(
            config.game_id,
            mission.battlefield_width_inches,
            mission.battlefield_depth_inches,
            placed_armies=tuple(placed),
            terrain_features=mission.terrain_features,
        )
    )
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.FIGHT)
    state.battle_round = 1
    state.active_player_id = "player-a"
    # Begin directly in Fight with one CP available.
    state.gain_command_points(
        player_id="player-a",
        amount=1,
        source_id="fail:fixture",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return LocalGameSession(GameLifecycle.from_payload(lc.to_payload()))


def _first_hit() -> LocalGameSession:
    game = _checkpoint()
    for _ in range(2):
        step = pending_request(game)
        assert step.decision_type == "submit_movement_proposal"
        move = MovementProposalRequest.from_decision_request_payload(step.payload)
        assert move.proposal_kind == ProposalKind.PILE_IN
        submit_fixture_request(game, step)

    window = pending_request(game)
    assert window.decision_type == "use_stratagem"
    assert window.actor_id == "player-a"
    status = game.submit_option(
        request_id=window.request_id,
        result_id="fail:paid",
        option_id=f"use-stratagem:{cult.FAIL.stratagem_id}:target:{UNIT}",
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
    activation = pending_request(game)
    assert activation.decision_type == "select_fight_activation"
    assert [o.option_id for o in activation.options] == [f"fight:normal:{UNIT}"]
    submit_fixture_request(game, activation)
    declaration = pending_request(game)
    assert declaration.decision_type == "submit_melee_declaration"
    submit_fixture_request(game, declaration)
    return game


def test_fail_near_friendly_monster_can_keep_or_reroll_a_non_one() -> None:
    (page,) = prices.cult_audit().observations
    assert page.app_version == "1008"
    assert page.capture_sha256 == "00f628d03eb7581ab045cbfff94123bc6b1522ef833ec54e5933fb0201c522e3"
    rule = page.operative_text.split("FAIL NOT THE BLOOD GOD")[1].split("BRAZEN IDOL")[0]
    assert 'within 6" of one or more friendly WORLD EATERS MONSTER units' in rule
    assert "you can re-roll the Hit roll instead" in rule

    game = _first_hit()
    hit = pending_request(game)
    state = game.lifecycle.state
    assert state is not None
    assert current_physically_engaged_enemy_rules_unit_ids(state=state, unit_instance_id=UNIT) == (
        FOE,
    )
    (idol,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=MONSTER)
    distances = [
        DistanceMeasurementContext.from_models(idol, m).closest_distance_inches()
        for m in present_geometry_models_for_rules_unit(state=state, unit_instance_id=UNIT)
    ]
    assert isclose(min(distances), 5.9, abs_tol=1e-8)
    assert sum(d <= 6 for d in distances) == 1
    (use,) = state.stratagem_use_records
    assert use.source_id == cult.FAIL.source_id
    assert use.effects_resolved
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id
    assert use.targeted_unit_instance_ids == (UNIT,)
    assert hit.decision_type == "select_dice_reroll"
    assert hit.actor_id == "player-a"
    assert {o.option_id for o in hit.options} == {"decline", "reroll:0"}
    assert isinstance(hit.payload, dict)
    assert hit.payload["roll_type"] == "attack_sequence.hit"
    assert hit.payload["current_values"] in ([2], [3], [4], [5], [6])
    permission = hit.payload["permission"]
    assert isinstance(permission, dict)
    assert permission["source_id"] == cult.FAIL.source_id
    attack = hit.payload["attack_context"]
    assert isinstance(attack, dict)
    assert attack["unit_instance_id"] == UNIT
    # The attack pool can already contain other hits when this choice opens.
    (original,) = (
        roll for roll in events(game, "dice_rolled") if roll["roll_id"] == hit.payload["roll_id"]
    )
    assert original["values"] == hit.payload["current_values"]
    assert original["source"] == "rng"

    saved = game.to_persistence_payload()
    for choice in ("decline", "reroll:0"):
        branch = LocalGameSession.from_persistence_payload(saved)
        assert branch.lifecycle.pending_decision_request() == hit
        result_id = f"fail:{choice}"
        status = branch.submit_option(
            request_id=hit.request_id, result_id=result_id, option_id=choice
        )
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.payload
        after = branch.lifecycle.state
        assert after is not None
        assert after.command_point_total("player-a") == 0
        assert tuple(after.stratagem_use_records) == (use,)
        replacements = [
            roll
            for roll in events(branch, "dice_rolled")
            if isinstance(roll["spec"], dict)
            and roll["spec"]["roll_type"] == "attack_sequence.hit.reroll"
        ]
        if choice == "decline":
            assert not replacements
            assert not events(branch, "dice_reroll_resolved")
            assert events(branch, "dice_reroll_declined") == [
                {
                    "roll_id": original["roll_id"],
                    "request_id": hit.request_id,
                    "decision_id": result_id,
                }
            ]
        else:
            assert not events(branch, "dice_reroll_declined")
            (replacement,) = replacements
            assert replacement["source"] == "rng"
            (record,) = events(branch, "dice_reroll_resolved")
            resolved = DiceRollState.from_payload(cast(DiceRollStatePayload, record))
            assert resolved.original_result.to_payload() == original
            (reroll,) = resolved.rerolls
            assert reroll.request_id == hit.request_id
            assert reroll.decision_id == result_id
            assert reroll.selected_indices == (0,)
            assert reroll.replacement_result.to_payload() == replacement
            assert resolved.current_values == reroll.replacement_result.values
        assert_exact_replay(branch)
