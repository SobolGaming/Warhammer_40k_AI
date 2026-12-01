"""Native post-shooting Stratagem and Surge evidence for Brazen Engines."""

import json
from dataclasses import replace
from typing import cast

import pytest
from tests.psychic_modifier_helpers import pending_request
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
from tests.support.section04_fixtures import (
    choose,
    declare_shooting,
    finish_attacks,
    shooting_request,
    weapon_rows,
)
from tests.support.section21_fixtures import submit_surge
from tools.generate_berzerkers_development_catalog import (
    ROSTER_PATH,
    build_catalog_package,
    retained_source_rows,
)

from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.battlefield_state import (
    BattlefieldPlacementKind,
    BattlefieldTransitionBatch,
    ModelPlacement,
    ModelPlacementRecord,
    UnitPlacement,
)
from warhammer40k_core.engine.command_points import CommandPointSourceKind
from warhammer40k_core.engine.decision_controller import DecisionController
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.lifecycle import GameLifecycle, GameLifecyclePayload
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.replay import ReplayArtifact, ReplayRunner
from warhammer40k_core.engine.rules_units import rules_unit_view_by_id
from warhammer40k_core.engine.stratagems import DECLINE_STRATAGEM_WINDOW_OPTION_ID
from warhammer40k_core.engine.stratagems_model import TARGETED_UNIT_CONTEXT_KEY
from warhammer40k_core.engine.surge_movement import surge_ineligibility
from warhammer40k_core.engine.triggered_movement import SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_10,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    world_eaters_faction_pack_2026_09 as source,
)

FORGEFIEND = "army-a:forgefiend-1"
SPARE = "army-a:forgefiend-2"
SHOOTER = "army-b:chaos-rhino"


@pytest.fixture(scope="module")
def opening(request: pytest.FixtureRequest) -> LocalGameSession:
    original = load_player_army_list(ROSTER_PATH)
    roster = original
    if request.param != "original":
        roster = replace(
            original,
            army_list_id="brazen-engines-development",
            name="Brazen Engines development roster",
            detachment_selection=replace(
                original.detachment_selection,
                detachment_ids=(source.BERZERKER_WARBAND_ID, source.BRAZEN_ENGINES_ID),
            ),
        )
    package = build_catalog_package(roster, retained_source_rows(roster))
    catalog = package.army_catalog
    if request.param == "titanic":
        # Vary keyword eligibility while retaining a real vehicle, model and wargear.
        (forgefiend_datasheet_id,) = (
            row.selection.datasheet_id
            for row in roster.units
            if row.selection.unit_selection_id == "forgefiend-1"
        )
        catalog = replace(
            catalog,
            datasheets=tuple(
                replace(
                    row,
                    keywords=replace(row.keywords, keywords=(*row.keywords.keywords, "TITANIC")),
                )
                if row.datasheet_id == forgefiend_datasheet_id
                else row
                for row in catalog.datasheets
            ),
        )
    selection_ids = {
        "angron",
        "chaos-rhino",
        "forgefiend-1",
        "forgefiend-2",
        "kharn-the-betrayer",
        "khorne-berzerkers-1",
    }
    units = tuple(row for row in roster.units if row.selection.unit_selection_id in selection_ids)
    assert len(units) == len(selection_ids)
    roster = replace(
        roster,
        units=units,
        declared_total_points=sum(row.declared_points for row in units),
        attachment_declarations=tuple(
            attachment
            for attachment in roster.attachment_declarations
            if attachment.source_unit_selection_id in selection_ids
        ),
    )
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    mission = MissionSetup.from_mission_pack(
        mission_pack=warhammer_event_companion_2026_07_mission_pack(),
        mission_pool_entry_id=f"mission-{layout_id}",
        terrain_layout_id=layout_id,
        attacker_player_id="player-a",
        attacker_force_disposition_id=roster.force_disposition_id,
        defender_player_id="player-b",
        defender_force_disposition_id=roster.force_disposition_id,
    )
    session = LocalGameSession()
    session.start(
        GameConfig(
            game_id=f"goaded-to-fury-{request.param}",
            private_rng_seed="b4" * 32,
            ruleset_descriptor=(
                RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                    descriptor_version="goaded-to-fury-development"
                )
            ),
            army_catalog=catalog,
            army_muster_requests=tuple(
                army_muster_request_from_player_army_list(
                    catalog=catalog,
                    army_list=roster,
                    points_source_package=mfm_2026_10.source_package(),
                    army_id=f"army-{suffix}",
                    player_id=f"player-{suffix}",
                )
                for suffix in ("a", "b")
            ),
            player_ids=("player-a", "player-b"),
            turn_order=("player-a", "player-b"),
            fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
            model_geometries=package.model_geometries,
            mission_setup=mission,
        )
    )
    pending_request(session)
    return session


def _shooting_checkpoint(
    opening: LocalGameSession, *, command_points: int = 1, engaged: bool = False
) -> GameLifecyclePayload:
    lifecycle = opening.fork().lifecycle
    state = lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    assert state.mission_setup is not None
    mission = replace(
        state.mission_setup,
        battlefield_layout_id=None,
        battlefield_width_inches=120.0,
        terrain_areas=(),
        terrain_features=(),
        objective_terrain_areas=(),
        deployment_map_id="constructed:goaded-deployment",
        terrain_layout_id="constructed:goaded-terrain",
    )
    state.mission_setup = mission
    board = replace(state.battlefield_state, battlefield_width_inches=120.0, terrain_features=())
    positions = {
        FORGEFIEND: (30.0, 25.0),
        SPARE: (30.0, 40.0),
        SHOOTER: (50.0, 25.0),
        "army-a:chaos-rhino": (42.0, 40.0),
        "army-a:angron": (43.0, 13.0),
    }
    if engaged:
        positions["army-b:forgefiend-1"] = (30.0, 29.0)
    embarked = set(state.embarked_model_ids())
    assert len(embarked) == 22
    for army in state.army_definitions:
        origin = 6.0 if army.player_id == "player-a" else 76.0
        for index, unit in enumerate(army.units):
            if set(unit.own_model_ids()) <= embarked:
                continue
            x, y = positions.get(
                unit.unit_instance_id, (origin + 9 * (index % 4), 6.0 + 14 * (index // 4))
            )
            board = board.with_added_unit_placement(
                UnitPlacement(
                    army.army_id,
                    army.player_id,
                    unit.unit_instance_id,
                    tuple(
                        ModelPlacement(
                            army.army_id,
                            army.player_id,
                            unit.unit_instance_id,
                            model.model_instance_id,
                            Pose.at(x - 1.6 * (i // 2), y + 1.6 * (i % 2)),
                        )
                        for i, model in enumerate(unit.own_models)
                    ),
                )
            )
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = "player-b"
    state.battle_phase_index = state.battle_phase_sequence.index(BattlePhase.SHOOTING)
    decisions = DecisionController()
    transition = BattlefieldTransitionBatch(
        placements=tuple(
            sorted(
                (
                    ModelPlacementRecord(
                        model_instance_id=model.model_instance_id,
                        placement_kind=BattlefieldPlacementKind.DEPLOYMENT,
                        pose=model.pose,
                        source_phase="setup",
                        source_step="deploy_armies",
                    )
                    for army in board.placed_armies
                    for unit in army.unit_placements
                    for model in unit.model_placements
                ),
                key=lambda record: record.model_instance_id,
            )
        )
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": BattlefieldPlacementKind.DEPLOYMENT.value,
            "placed_model_count": len(transition.placements),
            "transition_batch": cast(JsonValue, transition.to_payload()),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    if command_points:
        gained = state.gain_command_points(
            player_id="player-a",
            amount=command_points,
            source_id="fixture:goaded-command-point",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
        decisions.event_log.append("command_points_gained", gained.to_payload())
    initial = lifecycle.to_payload()
    config = initial["config"]
    assert config is not None
    config["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    return initial


def _shoot(session: LocalGameSession, target: str) -> None:
    request = pending_request(session)
    while request.decision_type == "use_stratagem":
        choose(session, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
        request = pending_request(session)
    request = shooting_request(session, SHOOTER)
    (weapon,) = (
        row for row in weapon_rows(request) if str(row["wargear_id"]).endswith(":combi-weapon")
    )
    declare_shooting(session, request, [weapon], [target])
    finish_attacks(session)
    assert any(
        event.event_type == "attack_sequence_completed"
        for event in session.lifecycle.decision_controller.event_log.records
    )


def _restored(session: LocalGameSession) -> LocalGameSession:
    checkpoint = json.loads(json.dumps(session.to_persistence_payload()))
    restored = LocalGameSession.from_persistence_payload(checkpoint)
    assert restored.to_persistence_payload() == checkpoint
    return restored


@pytest.mark.parametrize("opening", ["brazen", "original"], indirect=True)
def test_goaded_to_fury_uses_targeting_even_without_damage_and_replays(
    opening: LocalGameSession,
) -> None:
    initial = _shooting_checkpoint(opening)
    session = LocalGameSession(GameLifecycle.from_payload(initial))
    state = session.lifecycle.state
    assert state is not None
    (before,) = rules_unit_view_by_id(state=state, unit_instance_id=FORGEFIEND).alive_models()
    assert {"DAEMON", "VEHICLE"} <= set(before.keywords)
    _shoot(session, FORGEFIEND)
    (after,) = rules_unit_view_by_id(state=state, unit_instance_id=FORGEFIEND).alive_models()
    assert after.wounds_remaining == before.wounds_remaining
    request = pending_request(session)
    owner = state.army_definition_for_player("player-a")
    assert owner is not None
    if source.BRAZEN_ENGINES_ID not in owner.detachment_selection.detachment_ids:
        assert request.decision_type == "select_shooting_unit"
        assert state.command_point_total("player-a") == 1
        assert not state.stratagem_use_records
        return

    assert request.decision_type == "use_stratagem"
    assert request.actor_id == "player-a"
    (use_option,) = (
        option
        for option in request.options
        if option.option_id != DECLINE_STRATAGEM_WINDOW_OPTION_ID
    )
    assert isinstance(request.payload, dict)
    context = cast(dict[str, JsonValue], request.payload["stratagem_context"])
    trigger = cast(dict[str, JsonValue], context["trigger_payload"])
    assert trigger[TARGETED_UNIT_CONTEXT_KEY] == [FORGEFIEND]
    assert trigger["hit_target_unit_instance_ids"] == []
    assert isinstance(use_option.payload, dict)
    binding = cast(dict[str, JsonValue], use_option.payload["target_binding"])
    assert binding["target_unit_instance_id"] == FORGEFIEND

    session = _restored(session)
    declined = session.fork()
    choose(declined, request, DECLINE_STRATAGEM_WINDOW_OPTION_ID)
    assert pending_request(declined).decision_type == "select_shooting_unit"
    declined_state = declined.lifecycle.state
    assert declined_state is not None
    assert declined_state.command_point_total("player-a") == 1
    assert not declined_state.stratagem_use_records
    assert not any(
        event.event_type == "generic_stratagem_triggered_normal_move_requested"
        for event in declined.lifecycle.decision_controller.event_log.records
    )

    choose(session, request, use_option.option_id)
    state = session.lifecycle.state
    assert state is not None
    (use,) = state.stratagem_use_records
    assert use.source_id == source.GOADED_TO_FURY_SOURCE_ID
    assert use.command_point_cost == 1
    assert use.command_point_transaction_id is not None
    assert use.targeted_unit_instance_ids == (FORGEFIEND,)
    assert state.command_point_total("player-a") == 0
    request = pending_request(session)
    assert request.decision_type == SELECT_TRIGGERED_MOVEMENT_DECISION_TYPE
    assert isinstance(request.payload, dict)
    descriptor = cast(dict[str, JsonValue], request.payload["descriptor"])
    distance = cast(float, descriptor["max_distance_inches"])
    assert distance in range(1, 7)
    assert request.payload["source_rule_id"] == source.GOADED_TO_FURY_SOURCE_ID
    choose(session, request, f"surge:{FORGEFIEND}:target:{SHOOTER}")

    request = pending_request(session)
    session = _restored(session)
    state = session.lifecycle.state
    assert state is not None
    assert state.battlefield_state is not None
    (model,) = state.battlefield_state.unit_placement_by_id(FORGEFIEND).model_placements

    def path(length: float) -> PathWitness:
        return PathWitness.for_paths(
            ((model.model_instance_id, (model.pose, Pose.at(30 + length, 25))),)
        )

    invalid = submit_surge(session, request, path(distance + 0.5), result_id="goaded:too-far")
    assert invalid.status_kind is LifecycleStatusKind.INVALID
    request = pending_request(session)
    assert state.battlefield_state.unit_placement_by_id(FORGEFIEND).model_placements == (model,)
    valid = submit_surge(session, request, path(distance), result_id="goaded:legal")
    assert valid.status_kind is not LifecycleStatusKind.INVALID, valid
    (moved,) = state.battlefield_state.unit_placement_by_id(FORGEFIEND).model_placements
    assert moved.pose == Pose.at(30 + distance, 25)
    assert surge_ineligibility(state, FORGEFIEND) == "surge_prior_move_this_phase"
    assert len(state.stratagem_use_records) == 1
    _restored(session)
    artifact = ReplayArtifact.capture(
        artifact_id="goaded-to-fury-native-shooting",
        initial_lifecycle_payload=initial,
        final_lifecycle=session.lifecycle,
    )
    assert ReplayRunner(artifact).run().reproduced_exactly


@pytest.mark.parametrize(
    ("opening", "target", "command_points", "engaged"),
    [
        pytest.param("brazen", FORGEFIEND, 0, False, id="no-cp"),
        pytest.param("brazen", FORGEFIEND, 1, True, id="engaged"),
        pytest.param("brazen", "army-a:chaos-rhino", 1, False, id="vehicle-without-daemon"),
        pytest.param("brazen", "army-a:angron", 1, False, id="daemon-without-vehicle"),
        pytest.param("titanic", FORGEFIEND, 1, False, id="titanic-daemon-vehicle"),
    ],
    indirect=("opening",),
)
def test_unqualified_shooting_target_cannot_pay_for_goaded_to_fury(
    opening: LocalGameSession, target: str, command_points: int, engaged: bool
) -> None:
    session = LocalGameSession(
        GameLifecycle.from_payload(
            _shooting_checkpoint(opening, command_points=command_points, engaged=engaged)
        )
    )
    state = session.lifecycle.state
    assert state is not None
    if engaged:
        assert surge_ineligibility(state, target) == "engagement_range_surge_forbidden"
    _shoot(session, target)
    assert pending_request(session).decision_type == "select_shooting_unit"
    assert state.command_point_total("player-a") == command_points
    assert not state.stratagem_use_records
