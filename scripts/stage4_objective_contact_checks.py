"""Deterministic checks for the opt-in Stage 4 contact order."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import cast

import pytest

from scripts import stage4_benchmark_entry as bench
from scripts.stage4_objective_contact import (
    order_objective_contacts,
    probe_objective_contacts,
    west_policy_follow,
)
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.adapters.projection import PROJECTION_SCHEMA_VERSION, GameViewPayload
from warhammer40k_core.ai.player_policy import PlayerDecisionContext
from warhammer40k_core.ai.screen_movement_candidates import (
    ScreenMovementGap,
    ScreenMovementGapReason,
)
from warhammer40k_core.core.army_catalog import BaseSizeDefinition
from warhammer40k_core.core.ruleset_descriptor import TerrainFeatureKind
from warhammer40k_core.core.terrain_display import TerrainDisplayGeometry
from warhammer40k_core.engine.movement_proposals import MOVEMENT_PROPOSAL_DECISION_TYPE
from warhammer40k_core.geometry.base import CircularBase
from warhammer40k_core.geometry.model_body import ModelBodyPart
from warhammer40k_core.geometry.model_geometry import ModelGeometry
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition, TerrainWallDefinition
from warhammer40k_core.geometry.terrain_classification import TerrainAreaClassification

TARGET = "linked-objective"
UNIT = "acting-unit"
STARTS = {"first": Pose.at(10, 10), "second": Pose.at(10, 12)}


def _context(view: bench.Row) -> PlayerDecisionContext:
    return PlayerDecisionContext.from_view(cast(GameViewPayload, view), choice_seed=0)


@pytest.fixture
def visible_offer() -> bench.Row:
    display = TerrainDisplayGeometry.axis_aligned_rectangle(
        center_x_inches=13,
        center_y_inches=10,
        width_inches=0.2,
        depth_inches=1,
        display_template_id=None,
    )
    solid = TerrainFeatureDefinition(
        "clearance-wall",
        TerrainFeatureKind.SEALED_BUILDINGS,
        13,
        10,
        0.2,
        1,
        display.footprint_polygon,
        display,
        walls=(TerrainWallDefinition("wall", 13, 10, 0, 0.2, 1, 3),),
        classification=TerrainAreaClassification.DENSE,
    )
    model_geometry = ModelGeometry.from_base_size(
        BaseSizeDefinition.circular(20.32), geometry_source_id="test-base"
    )
    return {
        "projection_schema": PROJECTION_SCHEMA_VERSION,
        "viewer_role": "player",
        "viewer_player_id": bench.A,
        "player_ids": [bench.A, bench.B],
        "stage": "battle",
        "current_setup_step": None,
        "current_battle_phase": "movement",
        "pending_decision": {
            "request_id": "child-request",
            "decision_type": MOVEMENT_PROPOSAL_DECISION_TYPE,
            "actor_id": bench.A,
            "is_parameterized": True,
            "interaction": {"proposal_kind": "normal_move"},
            "payload": {"proposal_request": {"unit_instance_id": UNIT}},
            "options": [],
        },
        "mission_setup": {
            "objective_terrain_areas": [
                {"objective_marker_id": TARGET, "terrain_area_ids": ["target-area"]},
            ]
        },
        "battlefield_state": {"terrain_features": [solid.to_payload()]},
        "battlefield_view": {
            "authoritative": {
                "models_by_id": {
                    key: {
                        "model_instance_id": key,
                        "rules_unit_instance_id": UNIT,
                        "owner_player_id": bench.A,
                        "state": "placed",
                        "pose": {
                            "position": {
                                "x_inches": pose.position.x,
                                "y_inches": pose.position.y,
                                "z_inches": 0,
                            },
                            "facing_degrees": 0,
                        },
                        "geometry": {
                            "measurement_shapes": [
                                {
                                    "kind": "circle",
                                    "center": {"x_inches": 0, "y_inches": 0},
                                    "radius_inches": 0.4,
                                }
                            ],
                            "height_inches": 2,
                        },
                    }
                    for key, pose in STARTS.items()
                },
                "terrain_areas_by_id": {
                    "target-area": {
                        "footprint": {
                            "vertices": [
                                {"x_inches": x, "y_inches": y}
                                for x, y in ((12, 9), (18, 9), (18, 13), (12, 13))
                            ]
                        }
                    }
                },
            }
        },
        "model_display_by_id": {
            key: {
                "visible_status": "visible",
                "keywords": [],
                "geometry": model_geometry.to_payload(),
                "current_characteristics": {"OC": {"final": 1, "redaction": {"hidden": False}}},
            }
            for key in STARTS
        },
    }


def _menu(context: PlayerDecisionContext) -> bench.Raw:
    vectors = {
        "noncontact": (-1.0, 0.0),
        "blocked": (3.0, 0.0),
        "tie-first": (4.0, -0.5),
        "one-contact": (2.0, -2.0),
        "tie-second": (4.0, 0.5),
        "short": (2.25, 0.0),
    }
    raw: bench.Raw = {}
    for key, (dx, dy) in vectors.items():
        witness = PathWitness.for_straight_line_endpoints(
            tuple(
                (model, pose, Pose.at(pose.position.x + dx, pose.position.y + dy))
                for model, pose in STARTS.items()
            )
        )
        proposal = {"witness": witness.to_payload()}
        raw[key] = (context.propose(proposal), proposal)
    return raw


@pytest.mark.stubbed
def test_contact_rank_uses_clearance_oc_distance_and_stable_ties(visible_offer: bench.Row) -> None:
    context = _context(visible_offer)
    raw = _menu(context)
    before = deepcopy(raw)

    order = order_objective_contacts(context, raw, objective_id=TARGET)

    assert order.mode == "visible_clearance"
    assert order.candidate_ids == (
        "short",
        "tie-first",
        "tie-second",
        "one-contact",
        "blocked",
        "noncontact",
    )
    assert raw == before
    assert list(raw) == list(before)


@pytest.mark.stubbed
def test_missing_terrain_uses_contact_only_order(visible_offer: bench.Row) -> None:
    visible_offer.pop("battlefield_state")
    context = _context(visible_offer)
    order = order_objective_contacts(context, _menu(context), objective_id=TARGET)
    assert order.mode == "contact_only"
    assert order.candidate_ids == (
        "short",
        "blocked",
        "tie-first",
        "tie-second",
        "one-contact",
        "noncontact",
    )


@pytest.mark.stubbed
@pytest.mark.parametrize("unavailable", ["objective", "shape", "oc"])
def test_unavailable_contact_inputs_retain_original_order(
    visible_offer: bench.Row, unavailable: str
) -> None:
    if unavailable == "objective":
        visible_offer["mission_setup"] = None
    elif unavailable == "shape":
        visible_offer["battlefield_view"]["authoritative"]["models_by_id"]["first"]["geometry"][
            "measurement_shapes"
        ] = []
    else:
        visible_offer["model_display_by_id"]["first"]["current_characteristics"]["OC"]["redaction"][
            "hidden"
        ] = True

    context = _context(visible_offer)
    raw = _menu(context)
    order = order_objective_contacts(context, raw, objective_id=TARGET)
    assert order.mode == "original_order"
    assert order.candidate_ids == tuple(raw)


@pytest.mark.stubbed
def test_visible_body_overhang_downranks_a_clear_measurement_shape(
    visible_offer: bench.Row,
) -> None:
    context = _context(visible_offer)
    assert (
        order_objective_contacts(context, _menu(context), objective_id=TARGET).candidate_ids[0]
        == "short"
    )

    display = visible_offer["model_display_by_id"]["first"]
    display["geometry"]["body_parts"] = [
        ModelBodyPart(
            "overhang", CircularBase(0.25), 0.8, 0, 0.5, 1.0, "visible-test-body"
        ).to_payload()
    ]
    context = _context(visible_offer)
    order = order_objective_contacts(context, _menu(context), objective_id=TARGET)
    assert order.mode == "visible_clearance"
    assert order.candidate_ids == (
        "tie-first",
        "tie-second",
        "one-contact",
        "short",
        "blocked",
        "noncontact",
    )


@pytest.mark.stubbed
def test_missing_body_geometry_disables_clearance_for_the_whole_offer(
    visible_offer: bench.Row,
) -> None:
    visible_offer["model_display_by_id"]["first"].pop("geometry")
    context = _context(visible_offer)
    order = order_objective_contacts(context, _menu(context), objective_id=TARGET)
    assert order.mode == "contact_only"
    assert order.candidate_ids == (
        "short",
        "blocked",
        "tie-first",
        "tie-second",
        "one-contact",
        "noncontact",
    )


@pytest.fixture(scope="module")
def west_e_action() -> tuple[LocalGameSession, str]:
    fixture = json.loads(bench.RECEIPT.read_bytes())["fixtures"]["west"]
    session, _, _ = bench.start_fixture(fixture)
    screen = bench.actor(session)
    bench.commit(session, screen, bench.finite(screen, bench.HOLD))
    selection = bench.actor(session)
    bench.commit(session, selection, bench.finite(selection, bench.ALLY))
    config = session.lifecycle.config
    assert config is not None
    assert config.mission_setup is not None
    mission = config.mission_setup
    (target,) = fixture["targets"]
    (objective_id,) = (
        link.objective_marker_id
        for link in mission.objective_terrain_areas
        if link.objective_marker_id.endswith(target)
    )
    return session, objective_id


@pytest.mark.integration
def test_opt_in_caller_probes_and_commits_first_native_acceptance(
    west_e_action: tuple[LocalGameSession, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    origin, objective_id = west_e_action
    session = origin.fork()
    finite = bench.actor(session)
    bench.commit(session, finite, bench.finite(finite, bench.NORMAL))
    context = bench.actor(session)
    raw = bench.raw_moves(context)
    order = order_objective_contacts(context, raw, objective_id=objective_id)
    assert order.candidate_ids[:2] != tuple(raw)[:2]
    observed: list[tuple[str, str | None]] = []
    native_trial = bench.trial

    def record_trial(
        parent: LocalGameSession,
        offer: PlayerDecisionContext,
        candidates: bench.Raw,
        key: str,
    ) -> str | None:
        verdict = native_trial(parent, offer, candidates, key)
        observed.append((key, verdict))
        return verdict

    before = session.lifecycle.to_payload()
    monkeypatch.setattr(bench, "trial", record_trial)
    receipt = probe_objective_contacts(session, objective_id=objective_id)
    expected_ids = list(order.candidate_ids[:2])
    assert receipt["raw_ids"] == list(raw)
    assert receipt["ordered_ids"] == list(order.candidate_ids)
    assert receipt["native_attempt_cap"] == 2
    assert [key for key, _ in observed] == expected_ids
    assert receipt["native_probes"] == [
        {"id": key, "violation_code": code} for key, code in observed
    ]
    assert session.lifecycle.to_payload() == before
    assert "candidate_generation_seconds" not in receipt
    assert "candidate_ranking_seconds" not in receipt

    first = next(index for index, (_, code) in enumerate(observed) if code is None)
    expected = observed[: first + 1]
    observed.clear()
    live = origin.fork()
    action_offer = bench.actor(live)
    count = live.decision_record_count()
    chosen = west_policy_follow(live, action_offer, objective_id)
    assert observed == expected
    assert chosen["selected_id"] == expected[-1][0]
    assert chosen["actor_id"] == bench.A
    assert chosen["unit_id"] == bench.ALLY
    assert chosen["action_request_id"] == action_offer.request["request_id"]
    assert chosen["request_id"] == context.request["request_id"]
    assert chosen["actor_view_sha256"] == context.observation_hash
    assert chosen["candidate_count"] == len(raw)
    assert chosen["candidate_generation_seconds"] >= 0
    assert chosen["candidate_ranking_seconds"] >= 0
    assert chosen["native_validation_seconds"] >= 0
    assert chosen["native_commit_seconds"] >= 0

    finite_record, move_record = live.lifecycle.decision_controller.records[count:]
    assert finite_record.result.selected_option_id == bench.NORMAL
    assert move_record.request.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
    assert move_record.request.actor_id == move_record.result.actor_id == bench.A
    actual = move_record.result.payload
    expected_proposal = raw[chosen["selected_id"]][1]
    assert isinstance(actual, dict)
    assert actual["witness"] == expected_proposal["witness"]
    assert bench.battlefield(live) != bench.battlefield(origin)


@pytest.mark.integration
def test_west_policy_uses_issued_hold_without_a_candidate(
    west_e_action: tuple[LocalGameSession, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    origin, objective_id = west_e_action
    live = origin.fork()
    action_offer = bench.actor(live)
    before = bench.battlefield(live)
    count = live.decision_record_count()

    def no_translation(context: PlayerDecisionContext) -> bench.Raw:
        assert context.route.actor_id == bench.A
        raise ScreenMovementGap(ScreenMovementGapReason.NO_TRANSLATION)

    monkeypatch.setattr(bench, "raw_moves", no_translation)

    chosen = west_policy_follow(live, action_offer, objective_id)

    assert chosen["generation_gap"] == ScreenMovementGapReason.NO_TRANSLATION.value
    assert chosen["candidate_count"] == 0
    assert chosen["native_probes"] == []
    assert chosen["selected_id"] is None
    assert chosen["native_commit_seconds"] is None
    (record,) = live.lifecycle.decision_controller.records[count:]
    assert record.result.actor_id == bench.A
    assert record.result.selected_option_id == bench.HOLD
    assert bench.battlefield(live) == before
