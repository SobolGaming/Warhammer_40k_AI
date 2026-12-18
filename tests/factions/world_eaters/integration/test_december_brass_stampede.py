"""Ordinary December rosters in a bounded Charge phase checkpoint."""

from dataclasses import replace

from tests.charge_distance_helpers import select_targets
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import events, unit_placement
from tests.support.section11_fixtures import begin, choose, propose, roll, witness

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

SHEET = "000004107"
SOURCE = "faction-app:blood-legions:datasheet:bloodcrushers"
ATTACKER = "owner:crushers"
TARGET = "opponent:crushers"


def _request(catalog: ArmyCatalog, player: str) -> ArmyMusterRequest:
    units = {"warlord": "000002621", "crushers": SHEET}
    choices = tuple(
        UnitMusterSelection(
            key,
            uid,
            tuple(
                ModelProfileSelection(c.model_profile_id, c.min_models)
                for c in catalog.datasheet_by_id(uid).composition
            ),
        )
        for key, uid in units.items()
    )
    request = ArmyMusterRequest(
        army_id=player,
        player_id=player,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("world-eaters", ("khorne-daemonkin",)),
        force_disposition_id="reconnaissance",
        unit_selections=choices,
        warlord_selection=WarlordSelection(
            choices[0].model_profile_selections[0].model_profile_id,
            1,
            choices[0].unit_selection_id,
            "fixture:warlord",
        ),
        battle_size=BattleSize.STRIKE_FORCE,
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=request)
    return replace(
        request,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )


def _charge() -> LocalGameSession:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    requests = (_request(catalog, "owner"), _request(catalog, "opponent"))
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="owner",
        defender_player_id="opponent",
        attacker_force_disposition_id="reconnaissance",
        defender_force_disposition_id="reconnaissance",
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="pact-fixture",
        deployment_map_id="pact-fixture",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="brass-stampede",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=requests,
        player_ids=("owner", "opponent"),
        turn_order=("owner", "opponent"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None

    coords = {"opponent:warlord": (37, 43), "owner:warlord": (18, 25)}
    placed: list[PlacedArmy] = []
    for req in requests:
        army = muster_army(catalog=catalog, request=req, model_geometries=geometry)
        state.record_army_definition(army)
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=army.player_id))
        placed.append(
            PlacedArmy(
                army.army_id,
                army.player_id,
                tuple(
                    unit_placement(
                        army.army_id,
                        army.player_id,
                        u,
                        tuple(
                            Pose.at(10 if u.unit_instance_id == ATTACKER else 16, 10 + 2.5 * k)
                            for k in range(3)
                        )
                        if u.unit_instance_id in (ATTACKER, TARGET)
                        else (Pose.at(*coords[u.unit_instance_id]),),
                    )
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
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.CHARGE)
    state.battle_round = 1
    state.active_player_id = "owner"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return session_from_casualty_checkpoint(GameLifecycle.from_payload(lc.to_payload()))


def test_brass_stampede_after_completed_charge() -> None:
    game = _charge()
    s = game.lifecycle.state
    assert s is not None
    army = s.army_definition_for_player("owner")
    assert army is not None
    assert all(a.roster_legality_report.is_legal for a in s.army_definitions)
    assert [p.points for p in army.unit_points if p.unit_selection_id == "crushers"] == [95]
    unit = army.source_unit_by_id(ATTACKER)
    assert unit.datasheet_id == SHEET
    assert len(unit.own_models) == 3

    def hp() -> int:
        state = game.lifecycle.state
        assert state is not None
        enemy = state.army_definition_for_player("opponent")
        assert enemy is not None
        return sum(m.current_wounds for m in enemy.source_unit_by_id(TARGET).own_models)

    before = hp()
    q = begin(game)
    assert q.decision_type == "select_charging_unit"
    t = choose(game, ATTACKER)
    assert roll(game).value == 9
    m = select_targets(game, t, (TARGET,), result_id="charge-target")
    assert m.decision_type == "submit_movement_proposal"
    assert not events(game, "charge_move_completed")
    kind = "unit_move_completed_mortal_wounds_"
    prompt = "select_catalog_unit_move_completed_mortal_wounds_target"
    assert not events(game, kind + "rolled")
    status = propose(game, ATTACKER, (TARGET,), witness(s, ATTACKER, 2.0))
    assert status.status_kind is not LifecycleStatusKind.INVALID, (
        status.message,
        str(status.payload)[:700],
    )
    req = status.decision_request
    assert req is not None, status.message
    (ce,) = [
        r
        for r in game.lifecycle.decision_controller.event_log.records
        if r.event_type == "charge_move_completed"
    ]
    assert hp() == before
    assert not events(game, kind + "rolled")
    assert req.decision_type == prompt
    assert req.actor_id == "owner"
    p = req.payload
    assert isinstance(p, dict)
    assert p["source_rule_id"] == SOURCE
    assert p["trigger_event_id"] == ce.event_id
    assert p["ability_id"] == "000004107:brass-stampede"
    assert p["source_unit_instance_id"] == ATTACKER
    assert p["roll_threshold"] == 4
    assert p["roll_expression"] == "D6"
    assert p["mortal_wounds_expression"] == "D3"
    assert p["optional"] is False
    assert len(req.options) == 1
    assert p["available_target_unit_instance_ids"] == [TARGET]
    ids = p["roll_model_instance_ids"]
    assert isinstance(ids, list)
    assert all(isinstance(v, str) for v in ids)
    assert sorted(str(v) for v in ids) == sorted(unit.own_model_ids())
    valid = DecisionResult.for_request(
        result_id="brass:target", request=req, selected_option_id=req.options[0].option_id
    )
    prior = game.lifecycle.to_payload()
    invalid = game.lifecycle.submit_decision(replace(valid, actor_id="opponent"))
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert game.lifecycle.to_payload() == prior
    pending = game.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(pending).to_persistence_payload() == pending
    status = game.submit_option(
        request_id=req.request_id, option_id=req.options[0].option_id, result_id="brass:target"
    )
    for k in range(10):
        assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
        rr = status.decision_request
        if rr is None or rr.decision_type != "select_mortal_wound_model":
            break
        assert rr.actor_id == "opponent"
        status = game.submit_option(
            request_id=rr.request_id,
            option_id=rr.options[0].option_id,
            result_id=f"brass:allocate:{k}",
        )
    else:
        raise AssertionError("allocation did not terminate")
    saved = game.to_persistence_payload()
    assert LocalGameSession.from_persistence_payload(saved).to_persistence_payload() == saved
    rolled = events(game, kind + "rolled")
    resolved = events(game, kind + "resolved")
    (miss,) = events(game, kind + "ignored")
    assert miss["ignored_reason"] == "trigger_roll_failed"
    assert "damage_roll" not in miss
    models: list[str] = []
    for row, expected in zip(rolled, (4, 2, 5), strict=True):
        replay = row["replay_payload"]
        trigger = row["trigger_roll"]
        assert isinstance(replay, dict)
        assert isinstance(trigger, dict)
        model = replay["roll_model_instance_id"]
        assert isinstance(model, str)
        models.append(model)
        assert trigger["current_total"] == expected
        assert row["source_rule_id"] == SOURCE
        assert row["rolling_player_id"] == "owner"
        assert row["target_unit_instance_id"] == TARGET
        assert row["trigger_event_id"] == ce.event_id
    assert set(models) == set(unit.own_model_ids())
    assert miss["effect_key"] == rolled[1]["effect_key"]
    assert [r["mortal_wounds"] for r in resolved] == [3, 3]
    assert before == 12
    assert hp() == 6
    assert len(events(game, "model_destroyed")) == 1
    assert len(events(game, "catalog_unit_move_completed_mortal_wounds_target_selected")) == 1
    assert_exact_replay(game)
