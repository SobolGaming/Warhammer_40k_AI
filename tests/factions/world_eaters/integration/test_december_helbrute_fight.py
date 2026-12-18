"""Ordinary December Warband walkers in Fight and Shooting."""

from dataclasses import replace

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

A = "player-a"
B = "player-b"
WAR = "berzerker-warband"
SHEET = "000002632"
WALKER_A = "army-alpha:walker-a"
WALKER_B = "army-beta:walker-b"


def _request(catalog: ArmyCatalog, side: str, army_id: str) -> ArmyMusterRequest:
    warlord = "000002622:kharn-the-betrayer-epic-hero"
    units = (
        UnitMusterSelection("kharn-" + side, "000002622", (ModelProfileSelection(warlord, 1),)),
        UnitMusterSelection(
            "walker-" + side, SHEET, (ModelProfileSelection(SHEET + ":helbrute", 1),)
        ),
    )
    req = ArmyMusterRequest(
        army_id=army_id,
        player_id="player-" + side,
        catalog_id=catalog.catalog_id,
        source_package_id=catalog.source_package_id,
        ruleset_id=catalog.ruleset_id,
        detachment_selection=DetachmentSelection("world-eaters", (WAR,)),
        force_disposition_id="purge-the-foe",
        unit_selections=units,
        warlord_selection=WarlordSelection(warlord, 1, "kharn-" + side, "fixture:warlord"),
        battle_size=BattleSize.STRIKE_FORCE,
        roster_legality_required=True,
    )
    cost = calculate_mfm_army_points(catalog=catalog, request=req)
    return replace(
        req,
        unit_points=cost.roster_unit_point_values(),
        points_source_package_id=prices.source_package().source_package_id,
    )


def _duel(*, shooting: bool = False) -> LocalGameSession:
    catalog, geo = prices.roster_catalog("berzerkers", detachment_id=WAR)
    requests = (_request(catalog, "a", "army-alpha"), _request(catalog, "b", "army-beta"))
    layout = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id=A,
        defender_player_id=B,
        attacker_force_disposition_id="purge-the-foe",
        defender_force_disposition_id="purge-the-foe",
    )
    mission = replace(
        mission,
        battlefield_layout_id=None,
        terrain_layout_id="walker-open",
        deployment_map_id="walker-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="stock-helbrutes",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        mission_setup=mission,
        army_catalog=catalog,
        model_geometries=geo,
        army_muster_requests=requests,
        player_ids=(A, B),
        turn_order=(B, A),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
    )
    lifecycle, _ = fight_lifecycle(
        game_id=config.game_id,
        alpha_unit_ids=("kharn-a", "walker-a"),
        enemy_unit_ids=("kharn-b", "walker-b"),
        origins={},
        poses_by_unit_key={
            "kharn-a": (Pose.at(4, 6),),
            "walker-a": (Pose.at(10, 12),),
            "walker-b": (Pose.at(19 if shooting else 12.4, 12),),
            "kharn-b": (Pose.at(23, 18),),
        },
        config=config,
        battle_phase=BattlePhase.SHOOTING if shooting else BattlePhase.FIGHT,
        record_deployment=True,
        turn_player_id=B,
    )
    assert lifecycle.state is not None
    assert all(a.roster_legality_report.is_legal for a in lifecycle.state.army_definitions)
    return session_from_casualty_checkpoint(lifecycle)


def test_stock_walkers_exchange_close_combat_attacks() -> None:
    game = _duel()
    for _ in range(10):
        request = pending_request(game)
        if len(events(game, "attack_sequence_completion_state_recorded")) == 2:
            break
        submit_gameplay_request(game, request)
    else:
        raise AssertionError("Expected two ordinary attacks by the engaged Helbrutes")

    state = game.lifecycle.state
    assert state is not None
    records = game.lifecycle.decision_controller.event_log.records
    first, second = events(game, "attack_sequence_completion_state_recorded")
    for receipt, player, source, target in (
        (first, B, WALKER_B, WALKER_A),
        (second, A, WALKER_A, WALKER_B),
    ):
        owner = state.army_definition_for_player(player)
        assert owner is not None
        (model,) = owner.source_unit_by_id(source).own_models
        assert model.is_alive
        assert model.model_profile_id == SHEET + ":helbrute"
        assert set(model.wargear_ids) == {
            SHEET + ":" + key for key in ("close-combat-weapon", "missile-launcher", "multi-melta")
        }
        sequence_id = receipt["sequence_id"]
        assert isinstance(sequence_id, str)
        sequence = completed_attack_sequence(event_records=records, sequence_id=sequence_id)
        assert sequence.source_phase == BattlePhase.FIGHT
        assert sequence.attacking_unit_instance_id == source
        (pool,) = sequence.attack_pools
        assert pool.attacker_model_instance_id == model.model_instance_id
        assert pool.target_unit_instance_id == target
        assert pool.weapon_profile_id == SHEET + ":close-combat-weapon:standard"
        attacks = pool.weapon_profile.attack_profile
        assert attacks.source_fixed_value == 6
        (bonus,) = attacks.modifiers
        assert bonus.source_id == "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p7:relentless-rage"
        assert bonus.operand == 1
        assert attacks.fixed_attacks == pool.attacks == 7
    assert sum(step["step"] == "hit" for step in events(game, "attack_sequence_step")) == 14
    checkpoint = game.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    print("Helbrute exchange", checkpoint["event_log_hash"])
    assert_exact_replay(game)


def test_stock_multi_melta_half_range() -> None:
    from tests.support.section04_fixtures import declare_shooting, shooting_request, weapon_rows

    from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
        world_eaters_helbrute_v1008 as source,
    )

    (card,) = source.source_audit().observations
    assert card.app_version == "1008"
    assert card.capture_sha256 == "dc69aa46b789ff92ebd41d0320ac6bde13ac1cd7f42ecd35c256b19c7880e112"
    assert 'Multi-melta\nMELTA 2\nRAPID FIRE 1\n18"\n2\n4+\n9\n-4\nD6' in card.operative_text
    game = _duel(shooting=True)
    assert pending_request(game).decision_type == "select_shooting_unit"
    q = shooting_request(game, WALKER_B)
    profile = SHEET + ":multi-melta:standard"
    (weapon,) = [row for row in weapon_rows(q) if row["weapon_profile_id"] == profile]
    # Walkers are 9 inches centre to centre. Kharn is over 16 inches away
    # centre to centre and still within the full 18-inch weapon range.
    for branch, target, count in ((game.fork(), WALKER_A, 3), (game, "army-alpha:kharn-a", 2)):
        declare_shooting(branch, q, [weapon], [target])
        for _ in range(24):
            request = pending_request(branch)
            if events(branch, "attack_sequence_completion_state_recorded"):
                break
            submit_gameplay_request(branch, request)
        (done,) = events(branch, "attack_sequence_completion_state_recorded")
        sequence = completed_attack_sequence(
            event_records=branch.lifecycle.decision_controller.event_log.records,
            sequence_id=str(done["sequence_id"]),
        )
        assert sequence.source_phase == BattlePhase.SHOOTING
        assert sequence.attacking_unit_instance_id == WALKER_B
        (pool,) = sequence.attack_pools
        assert pool.target_unit_instance_id == target
        assert pool.weapon_profile_id == profile
        assert pool.weapon_instance_id == weapon["weapon_instance_id"]
        assert pool.attacker_model_instance_id == weapon["model_instance_id"]
        assert pool.attacks == count
        assert ("weapon-ability:rapid-fire:1" in pool.targeting_rule_ids) == (count == 3)
        assert ("weapon-ability:melta:2" in pool.targeting_rule_ids) == (count == 3)
        (accepted,) = events(branch, "shooting_declaration_accepted")
        assert accepted["attack_pools"] == [pool.to_payload()]
        steps = events(branch, "attack_sequence_step")
        assert sum(step["step"] == "hit" for step in steps) == count
        damages: list[int] = []
        for step in steps:
            if step["step"] != "damage":
                continue
            data = step["payload"]
            assert isinstance(data, dict)
            application = data["damage_application"]
            if isinstance(application, dict):
                amount = application["requested_damage"]
                assert type(amount) is int
                damages.append(amount)
        rolls: list[tuple[str, list[int]]] = []
        for roll in events(branch, "dice_rolled"):
            spec = roll["spec"]
            assert isinstance(spec, dict)
            kind, values = spec["roll_type"], roll["values"]
            assert isinstance(kind, str)
            assert isinstance(values, list)
            faces: list[int] = []
            for value in values:
                assert type(value) is int
                faces.append(value)
            rolls.append((kind, faces))
        print(target, count, pool.targeting_rule_ids, rolls, damages)
        assert_exact_replay(branch)
        saved = branch.to_persistence_payload()
        assert isinstance(saved, dict)
        print(saved["event_log_hash"])
