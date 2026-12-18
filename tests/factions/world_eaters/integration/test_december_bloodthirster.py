"""Native December World Eaters Bloodthirster hit penalty in Lash and Torrent attacks."""

from dataclasses import replace

import pytest
from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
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
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.core.weapon_profiles import AbilityDescriptor, WeaponKeyword
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleError, GameLifecycleStage
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection, WargearSelection
from warhammer40k_core.engine.weapon_declaration import RangedAttackPool
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)

SHEET = "000004105"
BREATH = SHEET + ":hellfire-breath:standard"
LASH = SHEET + ":lash-of-khorne"
FLAIL = SHEET + ":bloodflail"
PROFILE = LASH + ":standard"
SOURCE = "faction-app:blood-legions:datasheet:bloodthirster"
SHOOTER = "foe:shooter"
TARGET = "own:angron"


def _request(
    catalog: ArmyCatalog, army: str, player: str, units: dict[str, str], *, sidearm: str = LASH
) -> ArmyMusterRequest:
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
    if choices[-1].datasheet_id == SHEET:
        (option,) = (
            option
            for option in catalog.datasheet_by_id(SHEET).wargear_options
            if sidearm in option.allowed_wargear_ids
        )
        swap = WargearSelection(
            option.option_id, option.model_profile_id, option.allowed_wargear_ids
        )
        choices = (*choices[:-1], replace(choices[-1], wargear_selections=(swap,)))
    request = ArmyMusterRequest(
        army_id=army,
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


def _checkpoint(hp: int, *, sidearm: str = LASH) -> LocalGameSession:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    requests = (
        _request(catalog, "own", "owner", {"angron": "000002621"}),
        _request(
            catalog, "foe", "opponent", {"warlord": "000004103", "shooter": SHEET}, sidearm=sidearm
        ),
    )
    layout = "reconnaissance-vs-reconnaissance-layout-3"
    mission = MissionSetup.from_mission_pack(
        mission_pack=current_tournament_mission_pack(),
        mission_pool_entry_id="mission-" + layout,
        terrain_layout_id=layout,
        attacker_player_id="opponent",
        defender_player_id="owner",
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
        game_id="bloodthirster-damage",
        private_rng_seed="b4" * 32,
        ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
            descriptor_version="world-eaters-v1008"
        ),
        army_catalog=catalog,
        model_geometries=geometry,
        army_muster_requests=requests,
        player_ids=("owner", "opponent"),
        turn_order=("opponent", "owner"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        mission_setup=mission,
    )
    lc = GameLifecycle()
    lc.start(config)
    state = lc.state
    assert state is not None

    coords = {TARGET: (16, 22), "foe:warlord": (37, 43), SHOOTER: (26, 22)}
    placed: list[PlacedArmy] = []
    for req in requests:
        army = muster_army(catalog=catalog, request=req, model_geometries=geometry)
        if army.player_id == "opponent":
            warlord, shooter = army.units
            assert shooter.unit_instance_id == SHOOTER
            assert shooter.faction_keywords == ("BLOOD LEGIONS",)
            (model,) = shooter.own_models
            assert model.current_wounds == 18
            assert {
                SHEET + ":axe-of-khorne",
                sidearm,
                SHEET + ":hellfire-breath",
            } == set(model.wargear_ids)
            # Start from a wounded model, leaving the stock profile and its maximum unchanged.
            wounded = replace(shooter, own_models=(replace(model, wounds_remaining=hp),))
            army = replace(army, units=(warlord, wounded))
        state.record_army_definition(army)
        state.record_secondary_mission_choice(_fixed_secondary_choice(player_id=army.player_id))
        placed.append(
            PlacedArmy(
                army.army_id,
                army.player_id,
                tuple(
                    unit_placement(
                        army.army_id, army.player_id, u, (Pose.at(*coords[u.unit_instance_id]),)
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
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.battle_round = 1
    state.active_player_id = "opponent"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return LocalGameSession(GameLifecycle.from_payload(lc.to_payload()))


def _shoot(session: LocalGameSession, profile: str = PROFILE) -> None:
    declared = False
    for _ in range(16):
        request = pending_request(session)
        if events(session, "attack_sequence_completion_state_recorded"):
            return
        if request.decision_type == "select_shooting_unit":
            assert not declared
            declaration = shooting_request(session, SHOOTER)
            rows = weapon_rows(declaration)
            equipped = FLAIL + ":standard" if profile == FLAIL + ":standard" else PROFILE
            assert sorted(str(row["weapon_profile_id"]) for row in rows) == sorted(
                (BREATH, equipped)
            )
            (shot,) = (row for row in rows if row["weapon_profile_id"] == profile)
            declare_shooting(session, declaration, [shot], [TARGET])
            declared = True
        else:
            submit_gameplay_request(session, request)
    raise AssertionError("The Bloodthirster did not complete its shot.")


def _completed_pool(session: LocalGameSession, profile: str) -> tuple[str, RangedAttackPool]:
    (completion,) = events(session, "attack_sequence_completion_state_recorded")
    sequence_id = completion["sequence_id"]
    assert isinstance(sequence_id, str)
    sequence = completed_attack_sequence(
        event_records=session.lifecycle.decision_controller.event_log.records,
        sequence_id=sequence_id,
    )
    assert sequence.source_phase == BattlePhase.SHOOTING
    assert sequence.attacking_unit_instance_id == SHOOTER
    (pool,) = sequence.attack_pools
    assert pool.weapon_profile_id == profile
    assert pool.target_unit_instance_id == TARGET
    return sequence_id, pool


@pytest.mark.parametrize(("hp", "modifier"), [(6, -1), (7, 0)])
def test_bloodthirster_damage_threshold(hp: int, modifier: int) -> None:
    (card,) = (c for c in pact.source_audit().observations if c.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "d3b2e7263ce6c637062c7976906b0fb6f52a513bb18fa8058855fa035e50e37a"
    assert "DAMAGED: 1-6 WOUNDS REMAINING" in card.operative_text
    assert "subtract 1 from the Hit roll." in card.operative_text
    assert 'Lash of Khorne\n12"\n9\n2+\n8\n-1\n2' in card.operative_text
    session = _checkpoint(hp)
    state = session.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("opponent")
    assert army is not None
    (model,) = army.source_unit_by_id(SHOOTER).own_models
    assert model.current_wounds == hp
    assert [row.points for row in army.unit_points if row.unit_selection_id == "shooter"] == [310]
    _shoot(session)
    sequence_id, pool = _completed_pool(session, PROFILE)
    assert pool.attacks == 9
    hits = [r for r in events(session, "attack_sequence_step") if r["step"] == "hit"]
    assert len(hits) == pool.attacks
    rolls: list[int] = []
    for row in hits:
        assert row["sequence_id"] == sequence_id
        data = row["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == PROFILE
        assert data["modifier"] == data["capped_modifier"] == modifier, str(data)[:600]
        raw = data["unmodified_roll"]
        assert isinstance(raw, int)
        assert data["final_roll"] == max(1, raw + modifier)
        assert data["target_number"] == 2
        assert data["successful"] is (raw + modifier >= 2)
        rolls.append(raw)
    # Same genuine rolls on both sides of the threshold. The natural 2 changes the result.
    assert rolls == [4, 5, 6, 2, 3, 4, 6, 5, 4]
    assert_exact_replay(session)


def test_damaged_bloodthirster_torrent_skips_hit_rolls() -> None:
    (card,) = (c for c in pact.source_audit().observations if c.source_id == SOURCE)
    assert 'Hellfire breath\nIGNORES COVER\nTORRENT\n12"\nD6\n-\n5\n-1\n1' in card.operative_text
    session = _checkpoint(6)
    _shoot(session, BREATH)
    sequence_id, pool = _completed_pool(session, BREATH)
    steps = events(session, "attack_sequence_step")
    hits = [r for r in steps if r["step"] == "hit"]
    assert 1 <= pool.attacks <= 6
    assert len(hits) == pool.attacks
    assert len([r for r in steps if r["step"] == "wound"]) == pool.attacks
    for hit in hits:
        assert hit["sequence_id"] == sequence_id
        data = hit["payload"]
        assert isinstance(data, dict)
        assert data["weapon_profile_id"] == BREATH
        assert data["skipped"] is True
        assert data["successful"] is True
        assert data["critical"] is False
        assert data["roll_state"] is data["unmodified_roll"] is data["final_roll"] is None
        assert data["modifier"] == data["capped_modifier"] == 0
    assert not events(session, "devastating_wounds_deferred")
    assert_exact_replay(session)


def test_bloodflail_critical_wound_and_missing_descriptor_rejection() -> None:
    (card,) = (c for c in pact.source_audit().observations if c.source_id == SOURCE)
    assert card.app_version == "1008"
    assert 'Bloodflail\nDEVASTATING WOUNDS\n12"\n1\n2+\n16\n-3\nD6+1' in card.operative_text
    profile = FLAIL + ":standard"
    session = _checkpoint(7, sidearm=FLAIL)
    state = session.lifecycle.state
    assert state is not None
    defender = state.army_definition_for_player("owner")
    assert defender is not None
    (before,) = defender.source_unit_by_id(TARGET).own_models
    _shoot(session, profile)
    sequence_id, pool = _completed_pool(session, profile)
    assert pool.attacks == 1
    weapon = pool.weapon_profile
    assert weapon.keywords == (WeaponKeyword.DEVASTATING_WOUNDS,)
    assert weapon.abilities == (AbilityDescriptor.devastating_wounds(),)
    # Replacing the executed profile with a keyword-only copy must fail closed.
    with pytest.raises(GameLifecycleError, match="selected weapon ability inventory drift"):
        replace(pool, weapon_profile=replace(weapon, abilities=()))
    steps = events(session, "attack_sequence_step")
    (wound,) = (r["payload"] for r in steps if r["step"] == "wound")
    assert isinstance(wound, dict)
    assert wound["unmodified_roll"] == 6
    assert wound["critical"] is True
    (damage,) = (r["payload"] for r in steps if r["step"] == "damage")
    assert isinstance(damage, dict)
    assert damage["saving_throw"] is None
    assert damage["damage_application"] is None
    (deferred,) = events(session, "devastating_wounds_deferred")
    (applied,) = events(session, "devastating_wounds_mortal_wounds_applied")
    assert applied["sequence_id"] == deferred["sequence_id"] == sequence_id
    assert (
        applied["source_rule_id"]
        == deferred["source_rule_id"]
        == "weapon-ability:devastating-wounds"
    )
    assert applied["attack_context_ids"] == [deferred["attack_context_id"]]
    assert applied["attacking_unit_instance_id"] == SHOOTER
    assert applied["target_unit_instance_id"] == deferred["target_unit_instance_id"] == TARGET
    amount = applied["mortal_wounds"]
    assert isinstance(amount, int)
    assert 2 <= amount <= 7
    assert amount == deferred["mortal_wounds"]
    current = session.lifecycle.state
    assert current is not None
    target = current.army_definition_for_player("owner")
    assert target is not None
    (after,) = target.source_unit_by_id(TARGET).own_models
    assert before.current_wounds - after.current_wounds == amount
    assert_exact_replay(session)
