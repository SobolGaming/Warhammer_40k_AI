"""Native A2 admission only. All decisions use the ordinary player facade."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from typing import cast

from scripts import stage4_benchmark_entry as bench
from scripts import stage4_layout_intake as intake
from scripts import stage4_split_objective as split
from scripts.stage4_tactical_features import _linked_objectives, _model_geometry
from warhammer40k_core.adapters.local_session import (
    LocalGameSession,
    LocalGameSessionPersistenceError,
)
from warhammer40k_core.adapters.setup_smoke import (
    _unit_selection,
    canonical_setup_prebattle_smoke_config,
)
from warhammer40k_core.ai.finite_candidates import FiniteCandidateSet
from warhammer40k_core.ai.player_policy import PlayerDecisionContext, PolicyAction, payload_digest
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.objective_geometry import measure_model_to_objective
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.engine.primary_mission_choices import (
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
)
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.pose import Pose

Row = bench.Row
need = intake.need
S, E, B = "army-alpha:screen", "army-alpha:ally", "army-beta:opponent"
UNITS = (S, E, B)
A2 = (2, bench.A, "movement")
CHILD = "submit_movement_proposal"


class AdmissionIntegrityGap(intake.IntakeGap):
    """The supervisor must block the batch rather than replace this seed."""


def _require_integrity(condition: bool, reason: str) -> None:
    if not condition:
        raise AdmissionIntegrityGap(reason)


def _strict_checkpoint(session: LocalGameSession) -> Row:
    try:
        return bench.strict_checkpoint(session)
    except intake.NATIVE_PREFLIGHT_ERRORS as exc:
        raise AdmissionIntegrityGap("checkpoint_integrity_failed") from exc


def make_config(row: Row, game: Row, seed: str, setup: MissionSetup) -> GameConfig:
    config = canonical_setup_prebattle_smoke_config(game_id=row["family"], private_rng_seed=seed)
    sheets = {p["symbol"]: p["native_sheet_profile"] for p in game["profiles"]}
    units = {
        key: _unit_selection(
            unit_selection_id=key.split(":")[1],
            datasheet_id=sheets[symbol],
            model_profile_id=sheets[symbol],
            model_count=1,
        )
        for key, symbol in zip(UNITS, row["profiles_s_e_b"], strict=True)
    }
    rosters = tuple(
        replace(
            army,
            force_disposition_id=disposition,
            unit_selections=tuple(
                unit for key, unit in units.items() if key.startswith(f"{army.army_id}:")
            ),
        )
        for army, disposition in zip(
            config.army_muster_requests, row["force_dispositions_a_b"], strict=True
        )
    )
    return replace(
        config,
        army_muster_requests=rosters,
        reserve_unit_points=(),
        mission_setup=setup,
        turn_order=tuple(game["turn_order"]),
    )


def _own_model(context: PlayerDecisionContext, unit: str) -> Row:
    battlefield = context.observation["battlefield_view"]
    need(battlefield is not None, "missing_actor_battlefield")
    assert battlefield is not None
    placed = [
        model
        for model in battlefield["authoritative"]["models_by_id"].values()
        if model["rules_unit_instance_id"] == unit
        and model["owner_player_id"] == context.route.actor_id
        and model["state"] == "placed"
    ]
    need(len(placed) == 1 and placed[0]["pose"] is not None, "singleton_pose_binding")
    return cast(Row, placed[0])


def _pose(context: PlayerDecisionContext, unit: str) -> tuple[str, Pose]:
    model = _own_model(context, unit)
    position = model["pose"]["position"]
    need(position["z_inches"] == 0, "non_ground_start")
    return model["model_instance_id"], Pose.at(
        position["x_inches"], position["y_inches"], 0, model["pose"]["facing_degrees"]
    )


def exact_move(context: PlayerDecisionContext, unit: str, xy: list[float]) -> PolicyAction:
    issued = MovementProposalRequest.from_decision_request_payload(context.request["payload"])
    need(
        context.route.decision_type == CHILD
        and context.route.battle_phase == "movement"
        and issued.request_id == context.request["request_id"]
        and issued.actor_id == context.route.actor_id
        and issued.unit_instance_id == unit
        and issued.proposal_kind is ProposalKind.NORMAL_MOVE
        and issued.movement_phase_action == bench.NORMAL
        and issued.context is not None
        and issued.context.get("movement_mode") == MovementMode.NORMAL,
        "normal_child_binding",
    )
    model, start = _pose(context, unit)
    end = Pose.at(*xy, 0, start.facing.degrees)
    need(start != end, "zero_length_path")
    proposal = MovementProposalPayload(
        issued.request_id,
        ProposalKind.NORMAL_MOVE,
        unit,
        bench.NORMAL,
        PathWitness.for_straight_line_endpoints(((model, start, end),)),
        movement_mode=MovementMode.NORMAL.value,
    )
    return context.propose(proposal.to_payload())


def _submit(
    session: LocalGameSession,
    context: PlayerDecisionContext,
    action: PolicyAction,
    *,
    immediate: bool,
) -> None:
    before = session.decision_record_count()
    status = bench.submit(
        session, context, action, probe_id=f"stage4-native-a2-admission-v1:{before}"
    )
    need(
        status.status_kind
        in {LifecycleStatusKind.ADVANCED, LifecycleStatusKind.WAITING_FOR_DECISION},
        "immediate_submission_rejected" if immediate else "prefix_submission_rejected",
    )
    after = session.decision_record_count()
    _require_integrity(
        after == before + 1 if immediate else after > before, "decision_record_integrity_failed"
    )
    if not immediate and status.status_kind is LifecycleStatusKind.ADVANCED:
        status = session.advance_until_decision_or_terminal()
        need(
            status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, "prefix_advance_failed"
        )


def _ordinary(context: PlayerDecisionContext) -> PolicyAction:
    kind = context.route.decision_type
    if kind in {"select_deployment_unit", "select_movement_unit"}:
        order = (S, E) if context.route.actor_id == bench.A else (B,)
        prefix = "deploy:" if kind == "select_deployment_unit" else ""
        menu = FiniteCandidateSet.from_context(context)
        selected = next(
            (prefix + unit for unit in order if prefix + unit in menu.candidate_ids), None
        )
        need(selected is not None, "unit_selection_missing")
        assert selected is not None
        return menu.select(context, selected)
    return split.ordinary(context)


def _origin(
    config: GameConfig, row: Row, game: Row, prefix_cap: int, evidence: Row
) -> LocalGameSession:
    mission_choice = row.get("mission_choice")
    declared_choices = (
        [
            {
                "actor_id": mission_choice["actor"],
                "choice_kind": mission_choice["kind"],
                "window": {"phase": "command", "battle_round": battle_round},
                "selected_target_ids": [mission_choice["target"]],
            }
            for battle_round in (1, 2)
        ]
        if mission_choice is not None
        else []
    )
    choices = intake._PrimaryMissionChoices(
        declared_choices, final_setup_step=config.ruleset_descriptor.setup_sequence.steps[-1]
    )
    deployment = {unit: [xy] for unit, xy in zip(UNITS, row["deployment_s_e_b"], strict=True)}
    moves = {
        unit: xy for unit, xy in ((E, row["a1_ally"]), (B, row["b1_opponent"])) if xy is not None
    }
    deployed: set[str] = set()
    moved: set[str] = set()
    session = LocalGameSession()
    status = session.start(config)
    if status.status_kind is LifecycleStatusKind.ADVANCED:
        status = session.advance_until_decision_or_terminal()
    need(status.status_kind is LifecycleStatusKind.WAITING_FOR_DECISION, "startup_failed")
    for step in range(prefix_cap + 1):
        context = bench.actor(session)
        phase = split.coordinates(context)
        kind = context.route.decision_type
        if phase == (*A2, bench.MOVE_ACTION):
            need(
                context.route.actor_id == bench.A
                and context.request["payload"]["unit_instance_id"] == S,
                "wrong_a2_actor_or_unit",
            )
            need(deployed == set(UNITS) and moved == set(moves), "incomplete_native_prefix")
            choices.require_complete()
            return session
        need(step < prefix_cap, "prefix_submission_cap")
        need(
            phase[0] < 2
            or (phase[0] == 2 and phase[1] == bench.A and phase[2] in {"command", "movement"}),
            "missed_a2_origin",
        )
        if kind == "submit_deployment_placement":
            pending = context.observation["pending_proposal"]
            need(pending is not None, "deployment_offer_missing")
            assert pending is not None
            unit = pending["unit_instance_id"]
            need(
                unit in deployment
                and unit not in deployed
                and len(pending["model_instance_ids"]) == 1,
                "deployment_actor_or_model_binding",
            )
            action = bench.placement(context, {"deployment": deployment})
            # The old helper faces a legacy unit ID south. Bind our distinct B ID explicitly.
            assert action.proposal_json is not None
            payload = json.loads(action.proposal_json)
            payload["model_placements"][0]["pose"]["facing"]["degrees"] = (
                180.0 if unit == B else 0.0
            )
            action = context.propose(payload)
            deployed.add(unit)
        elif kind == "select_secondary_missions":
            action = bench.finite(context, game["fixed_secondaries"])
        elif kind == SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE:
            action = choices.select(context)
        elif kind == CHILD:
            unit = context.request["payload"]["proposal_request"]["unit_instance_id"]
            need(phase[0] == 1 and unit in moves and unit not in moved, "unexpected_prefix_move")
            action = exact_move(context, unit, moves[unit])
            assert action.proposal_json is not None
            evidence.setdefault("prefix_witness_sha256", {})[unit] = payload_digest(
                json.loads(action.proposal_json)
            )
            moved.add(unit)
        elif kind == bench.MOVE_ACTION:
            unit = context.request["payload"]["unit_instance_id"]
            need(phase[0] == 1 and unit in UNITS, "unexpected_prefix_action")
            action = bench.finite(context, bench.NORMAL if unit in moves else bench.HOLD)
        else:
            action = _ordinary(context)
        _submit(session, context, action, immediate=False)
        evidence["prefix_submissions"] = step + 1
    raise intake.IntakeGap("prefix_submission_cap")


def _commitments(checkpoint: Row) -> Row:
    return {
        "checkpoint_sha256": checkpoint["content_hash"],
        "event_prefix_sha256": checkpoint["event_log_hash"],
        "decision_prefix_sha256": checkpoint["decision_records_hash"],
    }


def _verify_origin(session: LocalGameSession, context: PlayerDecisionContext, row: Row) -> Row:
    target = row["target_objective_id"]
    origin = intake.origin_type(session, context, target)
    need(
        origin["controller"] == row["expected_a2_controller"]
        and origin["type"] == row["proposed_origin"]
        and [origin["visible_contact_oc"][actor] for actor in (bench.A, bench.B)]
        == row["expected_a2_contact_oc_a_b"],
        "origin_oc_or_controller_mismatch",
    )
    (objective,) = [
        obj for obj in _linked_objectives(context.observation) if obj.objective_id == target
    ]
    battlefield = context.observation["battlefield_view"]
    assert battlefield is not None
    models = battlefield["authoritative"]["models_by_id"]
    s0, e0, b0 = row["deployment_s_e_b"]
    endpoints = {S: s0, E: row["a1_ally"] or e0, B: row["b1_opponent"] or b0}
    expected_poses = {
        unit: [*xy, 0.0, 180.0 if unit == B else 0.0] for unit, xy in endpoints.items()
    }
    visible_poses = {}
    contributors = []
    for entity in models.values():
        if entity["state"] != "placed":
            continue
        model_id = entity["model_instance_id"]
        unit = entity["rules_unit_instance_id"]
        need(unit in expected_poses and unit not in visible_poses, "origin_model_binding")
        pose = entity["pose"]
        need(pose is not None, "origin_pose_not_visible")
        assert pose is not None
        position = pose["position"]
        visible_poses[unit] = [
            position["x_inches"],
            position["y_inches"],
            position["z_inches"],
            pose["facing_degrees"],
        ]
        display = context.observation["model_display_by_id"][model_id]
        model = _model_geometry(entity, display)
        assert model is not None  # origin_type verifies this for every placed model
        if measure_model_to_objective(model=model, objective=objective).within_control_range:
            shown = display["current_characteristics"]["OC"]
            need(not shown["redaction"]["hidden"] and type(shown["final"]) is int, "oc_not_visible")
            if shown["final"] > 0:
                contributors.append((entity["rules_unit_instance_id"], model_id, shown["final"]))
    expected = [E] if origin["type"] == "held" else [E, B] if origin["type"] == "contested" else []
    need({unit for unit, _, _ in contributors} == set(expected), "wrong_origin_contributors")
    _require_integrity(visible_poses == expected_poses, "origin_pose_drift")
    return {**origin, "positive_contacts": sorted(contributors), "visible_poses": visible_poses}


def _edge_forks(
    session: LocalGameSession,
    origin: Row,
    context: PlayerDecisionContext,
    row: Row,
    immediate_cap: int,
    evidence: Row,
) -> None:
    menu = FiniteCandidateSet.from_context(context)
    need(
        {bench.HOLD, bench.NORMAL} <= set(menu.candidate_ids)
        and all(
            candidate.option["payload"]["unit_instance_id"] == S
            for candidate in menu.candidates
            if candidate.option["option_id"] in (bench.HOLD, bench.NORMAL)
        ),
        "issued_hold_or_screen_missing",
    )
    _, start = _pose(context, S)
    for arm, token in (("hold", bench.HOLD), ("screen", bench.NORMAL)):
        branch = LocalGameSession.from_persistence_payload(origin)
        _require_integrity(
            branch.to_persistence_payload() == origin and bench.actor(branch) == context,
            "fork_origin_mismatch",
        )
        _submit(branch, context, menu.select(context, token), immediate=True)
        submissions = 1
        witness_sha256 = None
        if arm == "screen":
            need(submissions < immediate_cap, "immediate_submission_cap")
            child = bench.actor(branch)
            need(
                split.coordinates(child) == (*A2, CHILD) and child.route.actor_id == bench.A,
                "screen_child_binding",
            )
            action = exact_move(child, S, row["a2_screen"])
            assert action.proposal_json is not None
            witness_sha256 = payload_digest(json.loads(action.proposal_json))
            _submit(branch, child, action, immediate=True)
            submissions += 1
        after = bench.actor(branch)
        _require_integrity(
            split.coordinates(after) == (*A2, "select_movement_unit")
            and after.route.actor_id == bench.A,
            "immediate_stop_boundary",
        )
        _, end = _pose(after, S)
        expected = start if arm == "hold" else Pose.at(*row["a2_screen"], 0, start.facing.degrees)
        _require_integrity(end == expected, "immediate_pose_mismatch")
        checkpoint = _strict_checkpoint(branch)
        # Compare opaque ledgers inside authenticated snapshots. Never export their contents.
        _require_integrity(
            checkpoint["lifecycle"]["state"]["victory_point_ledgers"]
            == origin["lifecycle"]["state"]["victory_point_ledgers"],
            "immediate_scoring_drift",
        )
        evidence[arm] = {
            **_commitments(checkpoint),
            "restored_from_sha256": origin["content_hash"],
            "submissions": submissions,
            "witness_sha256": witness_sha256,
            "verified_stop": [*A2, "select_movement_unit"],
        }
    _require_integrity(session.to_persistence_payload() == origin, "parent_isolation")


def run_seed(
    config: GameConfig,
    row: Row,
    game: Row,
    caps: Row,
    seed: str,
    config_sha256: str,
    *,
    on_origin: Callable[[Row], None] | None = None,
) -> Row:
    """Return a small receipt. The session and sealed state never leave this function."""
    _require_integrity(payload_digest(config.to_payload()) == config_sha256, "config_digest_drift")
    proof: Row = {"config_sha256": config_sha256, "prefix_submissions": 0}
    try:
        session = _origin(config, row, game, caps["prefix_submissions_per_seed"], proof)
        context = bench.actor(session)
        checkpoint = _strict_checkpoint(session)
        _require_integrity(checkpoint["rng_state"]["seed"] == seed, "private_seed_drift")
        proof["origin_commitments"] = _commitments(checkpoint)
        proof["origin_request_id"] = context.request["request_id"]
        if on_origin is not None:
            on_origin(proof)
        proof["origin"] = _verify_origin(session, context, row)
        proof["arms"] = {}
        _edge_forks(
            session, checkpoint, context, row, caps["immediate_submissions_per_fork"], proof["arms"]
        )
    except AdmissionIntegrityGap:
        raise
    except LocalGameSessionPersistenceError as exc:
        raise AdmissionIntegrityGap("checkpoint_integrity_failed") from exc
    except intake.IntakeGap as exc:
        return {**proof, "status": "ineligible", "reason": exc.code}
    except intake.NATIVE_PREFLIGHT_ERRORS as exc:
        return {**proof, "status": "ineligible", "reason": type(exc).__name__}
    return {**proof, "status": "eligible"}
