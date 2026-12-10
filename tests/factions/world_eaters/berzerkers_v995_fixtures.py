"""Module-scoped native setup for the submitted Berzerkers v995 roster."""

from collections.abc import Callable
from dataclasses import replace
from typing import cast

import pytest
from tests.setup_completion_helpers import record_primary_turn_start_evidence_for_fixture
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
from warhammer40k_core.engine.decision_request import DecisionRequest
from warhammer40k_core.engine.event_log import JsonValue
from warhammer40k_core.engine.fight_resolution import MeleeDeclarationProposalRequest
from warhammer40k_core.engine.game_state import (
    GameConfig,
    SecondaryMissionChoice,
    SecondaryMissionMode,
)
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.phase import BattlePhase, GameLifecycleStage, LifecycleStatusKind
from warhammer40k_core.engine.player_army_list import (
    army_muster_request_from_player_army_list,
    load_player_army_list,
)
from warhammer40k_core.engine.reserve_arrival_requirements import reposition_destruction_policy
from warhammer40k_core.engine.reserves import ReserveState
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition
from warhammer40k_core.rules.mission_pack_import import (
    warhammer_event_companion_2026_07_mission_pack,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_10


@pytest.fixture(scope="module")
def development_session() -> LocalGameSession:
    roster = load_player_army_list(ROSTER_PATH)
    package = build_catalog_package(roster, retained_source_rows(roster))
    layout_id = "purge-the-foe-vs-purge-the-foe-layout-1"
    config = GameConfig(
        game_id="berzerkers-development-purge-the-foe",
        private_rng_seed="b4" * 32,  # Deterministic local test only.
        ruleset_descriptor=(
            RulesetDescriptor.warhammer_40000_eleventh_chapter_approved_2026_27(
                descriptor_version="berzerkers-development"
            )
        ),
        army_catalog=package.army_catalog,
        army_muster_requests=tuple(
            army_muster_request_from_player_army_list(
                catalog=package.army_catalog,
                army_list=roster,
                points_source_package=mfm_2026_10.source_package(),
                army_id=f"berzerkers-{suffix}",
                player_id=f"player-{suffix}",
            )
            for suffix in ("a", "b")
        ),
        player_ids=("player-a", "player-b"),
        turn_order=("player-a", "player-b"),
        fixed_secondary_mission_ids=("assassination", "bring_it_down", "cleanse"),
        model_geometries=package.model_geometries,
        mission_setup=MissionSetup.from_mission_pack(
            mission_pack=warhammer_event_companion_2026_07_mission_pack(),
            mission_pool_entry_id=f"mission-{layout_id}",
            terrain_layout_id=layout_id,
            attacker_player_id="player-a",
            attacker_force_disposition_id=roster.force_disposition_id,
            defender_player_id="player-b",
            defender_force_disposition_id=roster.force_disposition_id,
        ),
    )
    session = LocalGameSession()
    session.start(config)
    status = session.advance_until_decision_or_terminal()
    assert status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION
    return session


def staged_mirror_fight(
    opening: LocalGameSession,
    *,
    fixture_id: str,
    positions: dict[str, tuple[tuple[float, float], ...]],
    command_points: dict[str, int],
    reserves: tuple[ReserveState, ...] = (),
    terrain_features: tuple[TerrainFeatureDefinition, ...] = (),
    elevation_by_unit: dict[str, float] | None = None,
    phase: BattlePhase = BattlePhase.FIGHT,
    active_player: str = "player-a",
) -> LocalGameSession:
    """Start a focused battle phase with strict roster and placement evidence."""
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
        terrain_features=terrain_features,
        objective_terrain_areas=(),
        deployment_map_id=f"constructed:{fixture_id}-deployment",
        terrain_layout_id=f"constructed:{fixture_id}-terrain",
    )
    board = replace(
        state.battlefield_state, battlefield_width_inches=120.0, terrain_features=terrain_features
    )
    elevations = elevation_by_unit or {}
    embarked = set(state.embarked_model_ids())
    reserve_ids = {record.unit_instance_id for record in reserves}
    for army in state.army_definitions:
        offset = 7.0 if army.player_id == "player-a" else 80.0
        for index, unit in enumerate(army.units):
            if unit.unit_instance_id in reserve_ids or set(unit.own_model_ids()) <= embarked:
                continue
            x, y = offset + 9 * (index % 4), 5.0 + 14 * (index // 4)
            fixed = positions.get(unit.unit_instance_id)
            locations = fixed or tuple(
                (x - 1.6 * (i // 2), y + 1.6 * (i % 2)) for i in range(len(unit.own_models))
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
                            Pose.at(*location, elevations.get(unit.unit_instance_id, 0.0)),
                        )
                        for model, location in zip(unit.own_models, locations, strict=True)
                    ),
                )
            )

    state.mission_setup = mission
    state.replace_battlefield_state(board)
    state.stage = GameLifecycleStage.BATTLE
    state.setup_step_index = None
    state.battle_round = 1
    state.active_player_id = active_player
    state.battle_phase_index = state.battle_phase_sequence.index(phase)
    decisions = DecisionController()
    for event in lifecycle.decision_controller.event_log.records:
        if event.event_type == "enhancement_effects_applied":
            decisions.event_log.append(event.event_type, event.payload)
    for row in reserves:
        reserve = replace(
            row,
            destruction_deadline_policy=reposition_destruction_policy(
                mission_setup=mission, destruction_deadline_policy=None
            ),
        )
        state.record_reserve_state(reserve)
        decisions.event_log.append(
            "reserve_unit_declared",
            {
                "game_id": state.game_id,
                "player_id": reserve.player_id,
                "unit_instance_id": reserve.unit_instance_id,
                "reserve_state": reserve.to_payload(),
            },
        )
    for player in state.player_ids:
        state.record_secondary_mission_choice(
            SecondaryMissionChoice(
                player_id=player,
                mode=SecondaryMissionMode.FIXED,
                fixed_mission_ids=("assassination", "bring_it_down"),
            )
        )
    placed = sorted(
        (
            ModelPlacementRecord(
                model.model_instance_id,
                BattlefieldPlacementKind.DEPLOYMENT,
                model.pose,
                "setup",
                "deploy_armies",
            )
            for army in board.placed_armies
            for unit in army.unit_placements
            for model in unit.model_placements
        ),
        key=lambda row: row.model_instance_id,
    )
    decisions.event_log.append(
        "battlefield_models_placed",
        {
            "game_id": state.game_id,
            "setup_step": "deploy_armies",
            "battlefield_id": board.battlefield_id,
            "placement_kind": "deployment",
            "placed_model_count": len(placed),
            "transition_batch": BattlefieldTransitionBatch(placements=tuple(placed)).to_payload(),
        },
    )
    record_primary_turn_start_evidence_for_fixture(state, decisions=decisions)
    for player, amount in command_points.items():
        gained = state.gain_command_points(
            player_id=player,
            amount=amount,
            source_id=f"fixture:{fixture_id}-cp",
            source_kind=CommandPointSourceKind.OTHER,
            cap_exempt=True,
        )
        decisions.event_log.append("command_points_gained", gained.to_payload())
    initial = lifecycle.to_payload()
    config = initial["config"]
    assert config is not None
    config["mission_setup"] = mission.to_payload()
    initial["decisions"] = decisions.to_payload()
    return LocalGameSession(GameLifecycle.from_payload(initial))


def declare_mirror_melee(
    session: LocalGameSession,
    request: DecisionRequest,
    melee: MeleeDeclarationProposalRequest,
    target_for_model: Callable[[str, list[str]], str],
    *,
    result_id: str,
) -> None:
    """Declare one primary melee profile per eligible model using issued choices."""
    attacks: list[JsonValue] = []
    models: set[str] = set()
    for raw in melee.available_weapons:
        row = cast(dict[str, JsonValue], raw)
        model = cast(str, row["model_instance_id"])
        targets = cast(list[str], row["engaged_target_unit_instance_ids"])
        if not targets or model in models or row["is_extra_attacks"]:
            continue
        target = target_for_model(model, targets)
        assert target in targets
        models.add(model)
        attacks.append(
            {
                "attacker_model_instance_id": model,
                "weapon_instance_id": row["weapon_instance_id"],
                "wargear_id": row["wargear_id"],
                "weapon_profile_id": row["weapon_profile_id"],
                "target_allocations": [{"target_unit_instance_id": target}],
                "selected_weapon_ability_ids": [
                    family["options"][0]["option_id"]
                    for family in cast(
                        list[dict[str, list[dict[str, JsonValue]]]],
                        row.get("required_weapon_ability_selections", []),
                    )
                ],
            }
        )
    status = session.submit_parameterized_payload(
        request_id=request.request_id,
        result_id=result_id,
        payload={
            "proposal_request_id": melee.request_id,
            "proposal_kind": melee.proposal_kind,
            "player_id": melee.actor_id,
            "battle_round": melee.battle_round,
            "unit_instance_id": melee.unit_instance_id,
            "source_decision_request_id": melee.source_decision_request_id,
            "source_decision_result_id": melee.source_decision_result_id,
            "declarations": attacks,
        },
    )
    assert status.status_kind is not LifecycleStatusKind.INVALID, status
