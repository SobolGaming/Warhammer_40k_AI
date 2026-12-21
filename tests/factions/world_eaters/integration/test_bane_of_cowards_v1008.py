"""Native Bane of Cowards for December Blood Legions allied to World Eaters."""

from dataclasses import replace
from typing import cast

from tests.factions.world_eaters.cult_of_blood_battle_smoke import assert_exact_replay
from tests.factions.world_eaters.gameplay_helpers import submit_gameplay_request
from tests.factions.world_eaters.world_eaters_helpers import (
    _fixed_secondary_choice,  # pyright: ignore[reportPrivateUsage]
)
from tests.order130_helpers import session_from_casualty_checkpoint
from tests.setup_completion_helpers import (
    record_current_battlefield_placements_for_fixture,
    record_primary_turn_start_evidence_for_fixture,
)
from tests.support.faction_batch01 import events, unit_placement
from tests.support.section09_fixtures import finish_hazard_choices, propose
from tests.support.section11_fixtures import begin, choose

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest, WarlordSelection, muster_army
from warhammer40k_core.engine.army_points import calculate_mfm_army_points
from warhammer40k_core.engine.battle_shock import BattleShockResult, BattleShockResultPayload
from warhammer40k_core.engine.battlefield_state import BattlefieldRuntimeState, PlacedArmy
from warhammer40k_core.engine.destruction_provenance import DestructionSourceKind
from warhammer40k_core.engine.direct_mortal_wound_application import (
    apply_direct_mortal_wounds_to_unit,
)
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.list_validation import (
    BattleSize,
    DetachmentSelection,
    UnitMusterSelection,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import current_tournament_mission_pack
from warhammer40k_core.engine.mortal_wound_destruction_evidence import (
    MortalWoundDestructionEvidence,
)
from warhammer40k_core.engine.movement_proposals import MovementProposalRequest
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.physical_engagement import (
    current_physically_engaged_enemy_rules_unit_ids,
)
from warhammer40k_core.engine.wargear_selections import ModelProfileSelection
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12 as prices

SHEET = "000004106"
SOURCE = "faction-app:blood-legions:datasheet:bloodletters"
BEARER = "opponent:bloodletters"
TARGET = "owner:kharn"


def _request(catalog: ArmyCatalog, player: str, *, ally: bool) -> ArmyMusterRequest:
    units = {"warlord": "000002621"}
    if ally:
        units["bloodletters"] = SHEET
    else:
        units["kharn"] = "000002622"
        units["engine"] = "000002638"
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


def _checkpoint(phase: BattlePhase, coords: dict[str, tuple[Pose, ...]]) -> GameLifecycle:
    catalog, geometry = prices.roster_catalog("vehicle-zerkers", detachment_id="khorne-daemonkin")
    requests = (_request(catalog, "owner", ally=False), _request(catalog, "opponent", ally=True))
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
        game_id="bloodletters-strike",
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
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    state.battle_round = 1
    state.active_player_id = "owner"
    record_current_battlefield_placements_for_fixture(state, decisions=lc.decision_controller)
    record_primary_turn_start_evidence_for_fixture(state, decisions=lc.decision_controller)

    return lc


def test_native_blood_legions_bane_modifies_a_shocked_world_eaters_retreat() -> None:
    coords = {
        "owner:engine": (Pose.at(23, 17),),
        "owner:warlord": (Pose.at(29.2, 20),),
        TARGET: (Pose.at(18.2, 20),),
        "opponent:warlord": (Pose.at(43, 32),),
        BEARER: tuple(Pose.at(20 + 1.5 * (i % 5), 20 + 1.5 * (i // 5)) for i in range(10)),
    }
    initial = _checkpoint(BattlePhase.COMMAND, coords)
    state = initial.state
    assert state is not None
    assert all(army.roster_legality_report.is_legal for army in state.army_definitions)
    owner = state.army_definition_for_player("owner")
    assert owner is not None
    (model,) = owner.source_unit_by_id(TARGET).own_models
    assert model.current_wounds > 2
    apply_direct_mortal_wounds_to_unit(
        state=state,
        decisions=initial.decision_controller,
        application_id="fixture:prior-damage:kharn",
        source_rule_id="fixture:prior-damage",
        source_context={"source_kind": "fixture_preexisting_casualties"},
        destruction_evidence=MortalWoundDestructionEvidence.for_non_attack_state(
            state=state,
            destroying_player_id="opponent",
            source_rules_unit_instance_id=None,
            source_model_instance_id=None,
            destruction_source_kind=DestructionSourceKind.ABILITY,
            action_phase=BattlePhase.COMMAND,
            source_step="fixture_preexisting_casualties",
        ),
        target_unit_instance_id=TARGET,
        mortal_wounds=model.current_wounds - 1,
    )
    assert not state.battle_shocked_unit_ids
    game = session_from_casualty_checkpoint(GameLifecycle.from_payload(initial.to_payload()))
    q = begin(game)
    assert q.decision_type == "resolve_sequencing_order"
    submit_gameplay_request(game, q)
    q = begin(game)
    assert q.decision_type == "select_faction_rule_battle_round_option"
    q = choose(game, "overwhelming-wrath-aura", result_id="owner:select-aura")
    assert "world_eaters:blessings:none" in [option.option_id for option in q.options]
    q = choose(game, "world_eaters:blessings:none", result_id="owner:select-blessing")
    for _ in range(7):
        if q.decision_type == "select_movement_unit":
            break
        if "world_eaters:blessings:none" in [option.option_id for option in q.options]:
            q = choose(game, "world_eaters:blessings:none", result_id="opponent:no-blessing")
        else:
            submit_gameplay_request(game, q)
            q = begin(game)
    assert q.decision_type == "select_movement_unit"
    current = game.lifecycle.state
    assert current is not None
    assert current.battle_shocked_unit_ids == [TARGET]
    (shock_event,) = events(game, "battle_shock_test_resolved")
    shock = BattleShockResult.from_payload(
        cast(BattleShockResultPayload, shock_event["battle_shock_result"])
    )
    assert shock.request.unit_instance_id == TARGET
    assert shock.leadership_target == 6
    assert shock.roll_state.current_total == 4
    assert not shock.passed
    assert current_physically_engaged_enemy_rules_unit_ids(
        state=current, unit_instance_id=TARGET
    ) == (BEARER,)

    q = choose(game, TARGET, result_id=f"{TARGET}:select")
    q = choose(game, "fall_back:desperate_escape", result_id=f"{TARGET}:withdraw")
    assert q.decision_type == "submit_movement_proposal"
    data = MovementProposalRequest.from_decision_request_payload(q.payload)
    context = data.context
    assert context is not None
    (source,) = cast(list[dict[str, JsonValue]], context["forced_desperate_escape_sources"])
    assert source["source_rule_id"] == SOURCE
    assert source["ability_id"] == f"{SHEET}:bane-of-cowards"
    assert source["forcing_unit_instance_id"] == BEARER
    checkpoint = game.to_persistence_payload()
    game = LocalGameSession.from_persistence_payload(checkpoint)
    assert game.to_persistence_payload() == checkpoint
    q = begin(game)
    current = game.lifecycle.state
    assert current is not None
    owner = current.army_definition_for_player("owner")
    assert owner is not None
    unit = owner.source_unit_by_id(TARGET)
    status = propose(game, q, unit, (Pose.at(14.2, 20),), result_id=f"{TARGET}:path")
    assert status.status_kind is not LifecycleStatusKind.INVALID, status.message
    finish_hazard_choices(game, status)
    (hazard,) = events(game, "desperate_escape_roll_resolved")
    roll = cast(dict[str, JsonValue], hazard["desperate_escape_roll"])
    (modifier,) = cast(list[dict[str, JsonValue]], roll["roll_modifiers"])
    assert modifier["source_id"] == SOURCE
    assert modifier["operand"] == -1
    assert cast(dict[str, JsonValue], roll["roll_state"])["current_total"] == 3
    assert roll["value"] == 2
    assert_exact_replay(game)
