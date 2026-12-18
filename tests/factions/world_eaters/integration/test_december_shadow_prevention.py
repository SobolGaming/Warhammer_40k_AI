"""Cult of Blood's printed Monster distance in a single native Shooting declaration."""

from dataclasses import replace
from math import isclose
from typing import cast

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import (
    assert_exact_replay,
    config_for_cult,
)
from tests.factions.world_eaters.gameplay_helpers import events, submit_gameplay_request
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import unit_placement
from tests.support.section04_fixtures import declare_shooting, shooting_request, weapon_rows

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.engine.army_mustering import WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.damage_allocation import (
    FeelNoPainResolution,
    FeelNoPainResolutionPayload,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import UnitMusterSelection
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.rules_unit_geometry import present_geometry_models_for_rules_unit
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.measurement import DistanceMeasurementContext
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_cult_of_blood_v1008 as cult,
)

TARGET = "cult-b:goremongers"
SHOOTER = "cult-a:prince"
CANNON = "000002624:infernal-cannon:standard"


def _checkpoint(gap: float) -> LocalGameSession:
    config = config_for_cult()
    catalog = config.army_catalog
    mission = config.mission_setup
    assert catalog is not None
    assert mission is not None
    attacker, defender = config.army_muster_requests
    (prince,) = catalog.datasheet_by_id("000002624").model_profiles
    leader = UnitMusterSelection(
        "prince", "000002624", (ModelProfileSelection(prince.model_profile_id, 1),)
    )
    attacker = replace(
        attacker,
        unit_selections=(leader,),
        warlord_selection=WarlordSelection(prince.model_profile_id, 1, "prince", "fixture:warlord"),
        unit_points=(),
        points_source_package_id=None,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=attacker)
    attacker = replace(
        attacker,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )
    defender = replace(
        defender,
        unit_selections=tuple(
            u for u in defender.unit_selections if u.unit_selection_id != "jakhals"
        ),
        unit_points=tuple(u for u in defender.unit_points if u.unit_selection_id != "jakhals"),
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="shadow-fixture",
        deployment_map_id="shadow-fixture",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = replace(config, army_muster_requests=(attacker, defender), mission_setup=mission)
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None
    # Keep the two Monsters off each other's sight lines. The nearest friendly
    # pair has 100 mm and 32 mm bases, so the centre distance adds 66 mm.
    coords = {
        SHOOTER: (Pose.at(11, 22),),
        TARGET: tuple(Pose.at(18, 17.8 + 1.4 * i) for i in range(8)),
        "cult-b:angron": (Pose.at(18, 27.6 + 66 / 25.4 + gap),),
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
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.battle_round = 1
    state.active_player_id = "player-a"
    # Begin directly in Shooting with one defensive CP available.
    state.gain_command_points(
        player_id="player-b",
        amount=1,
        source_id="shadow:fixture",
        source_kind=CommandPointSourceKind.OTHER,
        cap_exempt=True,
    )
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return LocalGameSession(GameLifecycle.from_payload(lc.to_payload()))


def _declare(game: LocalGameSession) -> None:
    for _ in range(10):
        r = pending_request(game)
        if r.decision_type == "select_shooting_unit":
            declaration = shooting_request(game, SHOOTER)
            (gun,) = (w for w in weapon_rows(declaration) if w["weapon_profile_id"] == CANNON)
            declare_shooting(game, declaration, [gun], [TARGET])
            return
        submit_gameplay_request(game, r)
    pytest.fail("The Prince did not reach shooting selection.")


def _resolve(game: LocalGameSession) -> None:
    for _ in range(24):
        step = pending_request(game)
        if step.decision_type == "select_charging_unit":
            return
        assert all(cult.SHADOW.stratagem_id not in o.option_id for o in step.options)
        if step.decision_type == "select_damage_allocation_model":
            # Allocate to a regular Goremonger before risking the Blood Herald.
            regular = next(
                o.option_id for o in step.options if ":000004076:goremongers:" in o.option_id
            )
            status = game.submit_option(
                request_id=step.request_id,
                result_id=step.request_id + ":regular",
                option_id=regular,
            )
            assert status.status_kind is not LifecycleStatusKind.INVALID
        else:
            submit_gameplay_request(game, step)
    pytest.fail("The cannon did not reach the Charge phase.")


@pytest.mark.parametrize(("gap", "threshold"), [(5.999, 5), (6.001, 6)])
def test_shadow_friendly_monster_range_and_prevention(gap: float, threshold: int) -> None:
    (page,) = prices.cult_audit().observations
    assert page.app_version == "1008"
    assert page.capture_sha256 == "00f628d03eb7581ab045cbfff94123bc6b1522ef833ec54e5933fb0201c522e3"
    shadow = page.operative_text.split("IN THE SHADOW OF BRASS IDOLS")[1].split(
        "BLOODTHIRSTY HORDE"
    )[0]
    assert 'within 6" of one or more friendly WORLD EATERS MONSTER units' in shadow
    assert "Feel No Pain 5+ ability instead" in shadow
    assert "Feel No Pain 6+ ability" in shadow
    game = _checkpoint(gap)
    _declare(game)
    state = game.lifecycle.state
    assert state is not None
    request = pending_request(game)
    assert request.actor_id == "player-b"
    assert request.decision_type == "use_stratagem"
    targets = present_geometry_models_for_rules_unit(state=state, unit_instance_id=TARGET)

    def closest(monster: str) -> float:
        (model,) = present_geometry_models_for_rules_unit(state=state, unit_instance_id=monster)
        return min(
            DistanceMeasurementContext.from_models(model, unit).closest_distance_inches()
            for unit in targets
        )

    assert isclose(closest("cult-b:angron"), gap, abs_tol=1e-8)
    assert closest(SHOOTER) < 6
    (option,) = (o.option_id for o in request.options if cult.SHADOW.stratagem_id in o.option_id)
    assert option.endswith(TARGET)
    assert state.command_point_total("player-b") == 1
    status = game.submit_option(
        request_id=request.request_id, option_id=option, result_id="shadow:paid"
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID
    assert state.command_point_total("player-b") == 0
    (use,) = state.stratagem_use_records
    assert use.source_id == cult.SHADOW.source_id
    assert use.targeted_unit_instance_ids == (TARGET,)
    assert use.effects_resolved
    assert use.command_point_transaction_id
    (effect,) = (e for e in state.persisting_effects if e.source_rule_id == use.source_id)
    payload = effect.effect_payload
    assert isinstance(payload, dict)
    assert payload["occasion_id"] == use.use_id
    assert payload["threshold"] == payload["attack_threshold"] == threshold
    _resolve(game)
    rolls: list[int] = []
    prevented = 0
    for row in events(game, "attack_sequence_step"):
        if row["step"] != "damage":
            continue
        data = row["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == CANNON
        fnp = FeelNoPainResolution.from_payload(
            cast(FeelNoPainResolutionPayload, data["feel_no_pain"])
        )
        assert fnp.to_payload() == data["feel_no_pain"]
        assert fnp.source is not None
        assert fnp.source.source_id == effect.effect_id + ":attack-allocation-feel-no-pain"
        assert fnp.source.threshold == threshold
        assert fnp.requested_wounds == 2
        for roll in fnp.rolls:
            assert roll.roll_state.original_result.source == "rng"
            face = roll.roll_state.current_total
            rolls.append(face)
            assert roll.successful is (face >= threshold)
        prevented += fnp.ignored_wounds
        application = data["damage_application"]
        assert isinstance(application, dict)
        assert application["target_unit_instance_id"] == TARGET
        assert application["requested_damage"] == fnp.remaining_wounds
    assert prevented == 1
    assert 6 in rolls
    if threshold == 6:
        assert 5 in rolls
    assert state.current_battle_phase is BattlePhase.CHARGE
    assert all(e.source_rule_id != use.source_id for e in state.persisting_effects)
    assert_exact_replay(game)
