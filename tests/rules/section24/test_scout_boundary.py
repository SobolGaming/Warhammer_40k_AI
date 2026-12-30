"""Native Scouts at the exact pre-battle owner; no prior phase or muster work."""

import math
from dataclasses import replace

import pytest

from tests.support.december_projected_hulls import continuous_subject, projected_roster
from tests.support.section02_fixtures import Section02Definitions
from tests.support.section03_fixtures import native_state
from tests.support.section09_fixtures import movement_mission
from tests.support.section24_fixtures import BODY, LORD
from warhammer40k_core.core.deployment_zones import DeploymentZone
from warhammer40k_core.engine.battlefield_state import geometry_model_at_pose
from warhammer40k_core.engine.decision_result import DecisionResult
from warhammer40k_core.engine.phase import GameLifecycleStage, SetupStep
from warhammer40k_core.engine.prebattle import (
    PreBattleResolution,
    PreBattleViolationCode,
    ScoutMoveProposal,
    prebattle_action_selection_request,
    prebattle_proposal_request_from_selection,
    resolve_prebattle_proposal,
)
from warhammer40k_core.engine.scout_movement import resolve_scout_move
from warhammer40k_core.engine.unit_factory import UnitFactory
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.setup_fit import model_wholly_within_regions


@pytest.mark.parametrize("distance", [0, 6, 6.001])
def test_native_scouts_supply_distance_and_require_full_witnessed_coherent_path(
    section24_definitions: Section02Definitions, distance: float
) -> None:
    d = section24_definitions
    own = d.unit(BODY)
    enemy = d.unit(LORD, army_id="enemy", identity="target")
    poses = tuple(Pose.at(10, 8 + 1.3 * i) for i in range(len(own.own_models)))
    state = native_state(d, own, poses, enemy=enemy, enemy_poses=(Pose.at(35, 8),))
    state.mission_setup = replace(
        movement_mission(),
        deployment_zones=(
            DeploymentZone.rectangle(
                "constructed:s24:own", "owner", min_x=0, max_x=20, min_y=0, max_y=44
            ),
            DeploymentZone.rectangle(
                "constructed:s24:enemy", "opponent", min_x=30, max_x=44, min_y=0, max_y=44
            ),
        ),
    )
    state.stage = GameLifecycleStage.SETUP
    state.setup_step_index = state.setup_sequence.index(SetupStep.RESOLVE_PREBATTLE_ACTIONS)
    state.battle_phase_index = None
    state.active_player_id = None
    selection = prebattle_action_selection_request(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        army_catalog=d.package.army_catalog,
        player_id="owner",
    )
    option = next(
        o
        for o in selection.options
        if isinstance(o.payload, dict) and o.payload.get("action_kind") == "scout_move"
    )
    request = prebattle_proposal_request_from_selection(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        army_catalog=d.package.army_catalog,
        selection_request=selection,
        result=DecisionResult.for_request(
            result_id="s24:scout", request=selection, selected_option_id=option.option_id
        ),
    )
    assert request.scout_distance_inches == 6
    proposal = ScoutMoveProposal(
        request.request_id,
        request.proposal_kind,
        state.game_id,
        state.ruleset_descriptor_hash,
        SetupStep.RESOLVE_PREBATTLE_ACTIONS,
        "owner",
        own.unit_instance_id,
        request.action_kind,
        request.source_rule_id,
        6,
        PathWitness.for_paths(
            tuple(
                (mid, (p, Pose.at(p.position.x + distance, p.position.y)))
                for mid, p in zip(own.own_model_ids(), poses, strict=True)
            )
        ),
        request.context,
    )
    before = state.to_payload()
    result = resolve_scout_move(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        army_catalog=d.package.army_catalog,
        request=request,
        proposal=proposal,
        source_event_id=None,
    )
    assert result.is_valid is (distance <= 6), result.to_payload()
    assert state.to_payload() == before


@pytest.mark.parametrize(
    ("gap", "tilted"),
    [
        pytest.param(7.99, False, id="7.99"),
        pytest.param(8.0, False, id="8.0"),
        pytest.param(8.01, False, id="8.01"),
        pytest.param(7.99998, True, id="tilted-inside"),
        pytest.param(8.00002, True, id="tilted-outside"),
    ],
)
@pytest.mark.parametrize(("faction", "reach_mm"), [("space-marines", 67), ("tyranids", 50)])
def test_scout_endpoint_enemy_footprint(
    section24_definitions: Section02Definitions,
    faction: str,
    reach_mm: int,
    gap: float,
    tilted: bool,
) -> None:
    d = section24_definitions
    own = d.unit(BODY)
    catalog, roster, _ = projected_roster(faction)
    _, choice = roster.unit_selections
    enemy = UnitFactory(catalog, (continuous_subject(faction),)).instantiate_unit(
        army_id="enemy", selection=choice, datasheet=catalog.datasheet_by_id(choice.datasheet_id)
    )
    first = geometry_model_at_pose(model=own.own_models[0], pose=Pose.at(0, 0))
    assert isinstance(first.base, CircularBase)
    start = 19 - first.base.radius
    poses = tuple(Pose.at(start, 8 + 1.3 * i) for i in range(len(own.own_models)))
    if tilted:
        # Face the Scout along a normal between rim samples.
        angle = -math.pi / 256
        span = first.base.radius + gap + reach_mm / 25.4
        facing = Pose.at(
            start + 6 + span * math.cos(angle),
            8 + span * math.sin(angle),
            0,
            180 + math.degrees(angle),
        )
    else:
        facing = Pose.at(25 + gap + reach_mm / 25.4, 8, 0, 180)
    endpoint = replace(first, pose=Pose.at(start + 6, 8))
    blocker = geometry_model_at_pose(model=enemy.own_models[0], pose=facing)
    assert model_wholly_within_regions(
        blocker, (((((30, 0), (44, 0), (44, 44), (30, 44)),), (), ()),)
    )
    if not tilted:
        assert math.isclose(
            endpoint.rules_horizontal_distance_to(blocker), gap, rel_tol=0, abs_tol=1e-12
        )
    if faction == "space-marines":
        assert blocker.measures_every_part
        assert endpoint.base_distance_to(blocker) > 8
    else:
        assert blocker.body_parts
        assert not blocker.measures_every_part

    state = native_state(d, own, poses, enemy=enemy, enemy_poses=(facing,))
    state.mission_setup = replace(
        movement_mission(),
        deployment_zones=(
            DeploymentZone.rectangle(
                "constructed:s24:own", "owner", min_x=0, max_x=20, min_y=0, max_y=44
            ),
            DeploymentZone.rectangle(
                "constructed:s24:enemy", "opponent", min_x=30, max_x=44, min_y=0, max_y=44
            ),
        ),
    )
    state.stage = GameLifecycleStage.SETUP
    state.setup_step_index = state.setup_sequence.index(SetupStep.RESOLVE_PREBATTLE_ACTIONS)
    state.battle_phase_index = None
    state.active_player_id = None
    selection = prebattle_action_selection_request(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        army_catalog=d.package.army_catalog,
        player_id="owner",
    )
    option = next(
        o
        for o in selection.options
        if isinstance(o.payload, dict) and o.payload.get("action_kind") == "scout_move"
    )
    request = prebattle_proposal_request_from_selection(
        state=state,
        ruleset_descriptor=state.runtime_ruleset_descriptor(),
        army_catalog=d.package.army_catalog,
        selection_request=selection,
        result=DecisionResult.for_request(
            result_id="s24:scout:footprint", request=selection, selected_option_id=option.option_id
        ),
    )
    assert request.scout_distance_inches == 6
    proposal = ScoutMoveProposal(
        request.request_id,
        request.proposal_kind,
        state.game_id,
        state.ruleset_descriptor_hash,
        SetupStep.RESOLVE_PREBATTLE_ACTIONS,
        "owner",
        own.unit_instance_id,
        request.action_kind,
        request.source_rule_id,
        6,
        PathWitness.for_paths(
            tuple(
                (mid, (p, Pose.at(start + 3, p.position.y), Pose.at(start + 6, p.position.y)))
                for mid, p in zip(own.own_model_ids(), poses, strict=True)
            )
        ),
        request.context,
    )
    before = state.to_payload()

    def resolve() -> PreBattleResolution:
        return resolve_prebattle_proposal(
            state=state,
            ruleset_descriptor=state.runtime_ruleset_descriptor(),
            army_catalog=d.package.army_catalog,
            request=request,
            proposal=ScoutMoveProposal.from_payload(proposal.to_payload()),
            source_event_id=None,
        )

    result = resolve()
    assert result.to_payload() == resolve().to_payload()
    assert state.to_payload() == before
    assert result.is_valid is (gap > 8), result.to_payload()
    if gap <= 8:
        assert result.transition_batch is None
        assert all(
            v.violation_code is PreBattleViolationCode.SCOUT_ENEMY_DISTANCE
            for v in result.violations
        )
        assert (first.model_id, blocker.model_id) in {
            (v.model_instance_id, v.blocker_id) for v in result.violations
        }
    else:
        assert result.transition_batch is not None
        assert len(result.transition_batch.displacements) == len(poses)

        for move in result.transition_batch.displacements:
            assert move.source_rule_id == request.source_rule_id
            assert move.path_witness is not None
            assert move.path_witness.poses_for_model(
                move.model_instance_id
            ) == proposal.witness.poses_for_model(move.model_instance_id)
