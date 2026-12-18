"""A Master leading Berzerkers attacks a solo enemy Master in the Fight phase."""

from dataclasses import replace

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.december_master import MASTER, WAR, roster
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase15c_fight_order_helpers import fight_lifecycle
from tests.psychic_modifier_helpers import pending_request
from tests.support.faction_batch01 import events

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase
from warhammer40k_core.engine.player_army_list import army_muster_request_from_player_army_list
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

A = "player-a"
B = "player-b"
SOLO = "army-alpha:solo"
LEADER = "army-beta:master"
SQUAD = "khorne-berzerkers-1"


def duel() -> LocalGameSession:
    catalog, geo = prices.roster_catalog("berzerkers", detachment_id=WAR)
    attached = roster("berzerkers")
    original = attached.units[0]
    attacker = replace(original, selection=replace(original.selection, unit_selection_id="solo"))
    assert attached.warlord_selection is not None
    solo = replace(
        attached,
        army_list_id="solo-master",
        units=(attacker,),
        declared_total_points=60,
        warlord_selection=replace(attached.warlord_selection, unit_selection_id="solo"),
        attachment_declarations=(),
    )
    requests = tuple(
        army_muster_request_from_player_army_list(
            catalog=catalog, army_list=army, army_id=aid, player_id=pid
        )
        for army, aid, pid in ((solo, "army-alpha", A), (attached, "army-beta", B))
    )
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
        terrain_layout_id="master-open",
        deployment_map_id="master-open",
        terrain_features=(),
        terrain_areas=(),
        objective_terrain_areas=(),
    )
    config = GameConfig(
        game_id="master-precision",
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
        alpha_unit_ids=("solo",),
        enemy_unit_ids=("master", SQUAD),
        origins={},
        poses_by_unit_key={
            "solo": (Pose.at(10, 12),),
            "master": (Pose.at(11.8, 12),),
            SQUAD: tuple(Pose.at(x, 12 + 1.5 * i) for x in (13.5, 15) for i in range(-2, 3)),
        },
        config=config,
        battle_phase=BattlePhase.FIGHT,
        record_deployment=True,
        turn_player_id=B,
    )
    assert lifecycle.state is not None
    assert all(a.roster_legality_report.is_legal for a in lifecycle.state.army_definitions)
    return session_from_casualty_checkpoint(lifecycle)


def test_attached_master_axe_against_solo_character() -> None:
    game = duel()
    state = game.lifecycle.state
    assert state is not None
    owner = state.army_definition_for_player(B)
    foe = state.army_definition_for_player(A)
    assert owner is not None
    assert foe is not None
    (formation,) = owner.attached_units
    assert formation.leader_unit_instance_ids == (LEADER,)
    (master,) = owner.source_unit_by_id(LEADER).own_models
    (target,) = foe.source_unit_by_id(SOLO).own_models
    assert not foe.attached_units
    assert master.is_alive
    assert target.is_alive
    assert "CHARACTER" in target.keywords
    for _ in range(10):
        request = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        assert request.decision_type != "select_precision_allocation"
        submit_gameplay_request(game, request)
    else:
        raise AssertionError("Expected a single melee activation")
    (receipt,) = events(game, "attack_sequence_completion_state_recorded")
    sequence_id = receipt["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records, sequence_id=sequence_id
    )
    assert sequence.attacking_unit_instance_id == formation.attached_unit_instance_id
    assert sequence.source_phase == BattlePhase.FIGHT
    (pool,) = sequence.attack_pools
    assert pool.attacker_model_instance_id == master.model_instance_id
    assert pool.target_unit_instance_id == SOLO
    assert pool.weapon_profile_id == MASTER + ":axe-of-dismemberment:standard"
    assert set(pool.weapon_profile.keywords) == {
        WeaponKeyword.PRECISION,
        WeaponKeyword.DEVASTATING_WOUNDS,
    }
    assert pool.weapon_profile.abilities == (AbilityDescriptor.devastating_wounds(),)
    attacks = pool.weapon_profile.attack_profile
    assert attacks.source_fixed_value == 5
    (modifier,) = attacks.modifiers
    assert modifier.source_id == "gw-11e-world-eaters-faction-pack-2026-09-v1.3:p7:relentless-rage"
    assert modifier.operand == 1
    assert attacks.fixed_attacks == pool.attacks == 6
    steps = events(game, "attack_sequence_step")
    assert sum(x["step"] == "hit" for x in steps) == 6
    assert sum(x["step"] == "critical_wound" for x in steps) == 2
    mortals: list[str] = []
    for step in steps:
        payload = step["payload"]
        assert isinstance(payload, dict)
        deferred = payload.get("deferred_mortal_wounds")
        if deferred is None:
            continue
        assert isinstance(deferred, dict)
        assert payload["saving_throw"] is None
        assert deferred["source_rule_id"] == "weapon-ability:devastating-wounds"
        assert deferred["source_model_instance_id"] == master.model_instance_id
        assert deferred["target_unit_instance_id"] == SOLO
        assert deferred["mortal_wounds"] == 2
        context = deferred["attack_context_id"]
        assert isinstance(context, str)
        mortals.append(context)
    assert len(mortals) == 2
    assert mortals[0] != mortals[1]
    applied = events(game, "devastating_wounds_mortal_wounds_applied")
    assert [row["attack_context_ids"] for row in applied] == [[x] for x in mortals]
    for row, lost in zip(applied, (0, 2), strict=True):
        application = row["mortal_wound_application"]
        assert isinstance(application, dict)
        assert application["spill_over"] is False
        assert application["remaining_mortal_wounds_lost"] == lost
    (death,) = events(game, "model_destroyed")
    assert death["destroying_player_id"] == B
    assert death["source_rules_unit_instance_id"] == formation.attached_unit_instance_id
    assert death["source_model_instance_id"] == master.model_instance_id
    assert death["model_instance_id"] == target.model_instance_id
    assert death["source_rule_id"] == "weapon-ability:devastating-wounds"
    assert death["sequence_id"] == sequence_id
    assert not any(
        rec.request.decision_type == "select_precision_allocation"
        for rec in game.lifecycle.decision_controller.records
    )
    checkpoint = game.to_persistence_payload()
    assert isinstance(checkpoint, dict)
    print("Master axe", checkpoint["event_log_hash"])
    assert_exact_replay(game)
