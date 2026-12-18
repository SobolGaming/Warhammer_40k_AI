"""Burning Roar belongs to the Gore Hound in the ordinary December squad."""

from dataclasses import replace

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.factions.world_eaters.world_eaters_helpers import _fixed_secondary_choice
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.phase13b_shooting_declaration_helpers import (
    _proposal_from_declarations,
    _proposal_from_request,
)
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import events, unit_placement
from tests.support.section04_fixtures import shooting_request, weapon_rows

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.attack_completion_authority import completed_attack_sequence
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.event_log import validate_json_value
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
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_daemonkin_v1008 as pact,
)

SHEET = "000004108"
SOURCE = "faction-app:blood-legions:datasheet:flesh-hounds"
ATTACKER = "owner:hounds"
TARGET = "opponent:warlord"


def _request(catalog: ArmyCatalog, player: str, *, ally: bool) -> ArmyMusterRequest:
    units = {"warlord": "000002621"}
    if ally:
        units["hounds"] = SHEET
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


def _shooting() -> LocalGameSession:
    catalog, geometry = prices.roster_catalog("berzerkers", detachment_id="khorne-daemonkin")
    requests = (_request(catalog, "owner", ally=True), _request(catalog, "opponent", ally=False))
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
        game_id="hounds-roar",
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

    coords = {TARGET: (27, 22), "owner:warlord": (37, 43)}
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
                        tuple(Pose.at(16, y) for y in (18, 20, 22, 24, 26))
                        if u.unit_instance_id == ATTACKER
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
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    state.battle_round = 1
    state.active_player_id = "owner"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)
    return session_from_casualty_checkpoint(GameLifecycle.from_payload(lc.to_payload()))


def test_burning_roar_requires_gore_hound() -> None:
    (card,) = (c for c in pact.source_audit().observations if c.source_id == SOURCE)
    assert card.app_version == "1008"
    assert card.capture_sha256 == "633fe03446772c0ebf159da87d2965f22289f22351845e956c37dacc212e2f7f"
    assert 'Burning roar\nIGNORES COVER\nTORRENT\n12"\nD6\n-\n4\n0\n1' in card.operative_text
    assert "The Gore Hound is equipped with: burning roar" in card.operative_text
    game = _shooting()
    state = game.lifecycle.state
    assert state is not None
    army = state.army_definition_for_player("owner")
    assert army is not None
    assert army.roster_legality_report.is_legal
    assert [p.points for p in army.unit_points if p.unit_selection_id == "hounds"] == [75]
    models = army.source_unit_by_id(ATTACKER).own_models
    assert len(models) == 5
    (gore,) = [m for m in models if m.model_profile_id == SHEET + ":gore-hound"]
    ordinary = next(m for m in models if m.model_instance_id != gore.model_instance_id)
    assert pending_request(game).decision_type == "select_shooting_unit"
    q = shooting_request(game, ATTACKER)
    (weapon,) = weapon_rows(q)
    profile = SHEET + ":burning-roar:standard"
    assert weapon["weapon_profile_id"] == profile
    assert weapon["model_instance_id"] == gore.model_instance_id
    proposal = _proposal_from_request(request=q, target_unit_id=TARGET, weapon_profile_id=profile)
    (decl,) = proposal.declarations
    wrong = _proposal_from_declarations(
        request=q,
        declarations=(replace(decl, attacker_model_instance_id=ordinary.model_instance_id),),
    )
    fork = game.fork()
    invalid = fork.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="wrong-hound",
        payload=validate_json_value(wrong.to_payload()),
    )
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    assert isinstance(invalid.payload, dict)
    report = invalid.payload["proposal_validation"]
    assert isinstance(report, dict)
    violations = report["violations"]
    assert isinstance(violations, list)
    (failure,) = violations
    assert isinstance(failure, dict)
    assert failure["violation_code"] == "weapon_declaration_unavailable"
    assert not events(fork, "shooting_declaration_accepted")
    assert not events(fork, "dice_rolled")
    status = game.submit_parameterized_payload(
        request_id=q.request_id,
        result_id="gore-hound",
        payload=validate_json_value(proposal.to_payload()),
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
    for _ in range(20):
        request = pending_request(game)
        if events(game, "attack_sequence_completion_state_recorded"):
            break
        submit_gameplay_request(game, request)
    (completion,) = events(game, "attack_sequence_completion_state_recorded")
    sequence = completed_attack_sequence(
        event_records=game.lifecycle.decision_controller.event_log.records,
        sequence_id=str(completion["sequence_id"]),
    )
    (pool,) = sequence.attack_pools
    assert pool.attacker_model_instance_id == gore.model_instance_id
    assert pool.weapon_instance_id == decl.weapon_instance_id
    assert pool.weapon_profile_id == profile
    assert pool.target_unit_instance_id == TARGET
    steps = events(game, "attack_sequence_step")
    hits = [r["payload"] for r in steps if r["step"] == "hit"]
    assert 1 <= pool.attacks <= 6
    assert len(hits) == pool.attacks == sum(r["step"] == "wound" for r in steps)
    for hit in hits:
        assert isinstance(hit, dict)
        assert hit["skipped"] is True
        assert hit["successful"] is True
        assert hit["critical"] is False
        assert hit["roll_state"] is None
    assert_exact_replay(game)
    payload = game.to_persistence_payload()
    assert isinstance(payload, dict)
    print(pool.attacks, payload["event_log_hash"])
