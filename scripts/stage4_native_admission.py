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
from warhammer40k_core.core.mission_matrix import PICKUP_LAYOUT_PACK_PREFIX
from warhammer40k_core.core.ruleset_descriptor import MovementMode
from warhammer40k_core.engine.army_mustering import ArmyMusteringError, muster_army
from warhammer40k_core.engine.decision_record import DecisionRecord
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_decisions import (
    DECLINE_MISSION_ACTION_START_OPTION_ID,
    START_MISSION_ACTION_DECISION_TYPE,
)
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.movement_proposals import (
    MovementProposalPayload,
    MovementProposalRequest,
    ProposalKind,
)
from warhammer40k_core.engine.objective_geometry import measure_model_to_objective
from warhammer40k_core.engine.phase import LifecycleStatus, LifecycleStatusKind
from warhammer40k_core.engine.primary_mission_action_decline_integrity import (
    MISSION_ACTION_OPPORTUNITY_DECLINED_EVENT,
)
from warhammer40k_core.engine.primary_mission_choices import (
    PRIMARY_MISSION_CHOICE_RESOLVED_EVENT,
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE,
)
from warhammer40k_core.engine.setup_flow import SECONDARY_MISSION_DECISION_TYPE
from warhammer40k_core.engine.stratagems_model import STRATAGEM_WINDOW_DECLINED_EVENT_TYPE
from warhammer40k_core.geometry.pathing import (
    PathFailureReason,
    PathWitness,
    TerrainEndpointViolationCode,
)
from warhammer40k_core.geometry.pose import Pose

Row = bench.Row
need = intake.need
S, E, B = "army-alpha:screen", "army-alpha:ally", "army-beta:opponent"
UNITS = (S, E, B)
A2 = (2, bench.A, "movement")
CHILD = "submit_movement_proposal"
MAX_SCREEN_PROBES = 2
PROGRESS_STATUSES = {LifecycleStatusKind.ADVANCED, LifecycleStatusKind.WAITING_FOR_DECISION}
PATH_REJECTION_CODES = frozenset(reason.value for reason in PathFailureReason)
ORDINARY_PATH_REJECTIONS = frozenset(
    {
        PathFailureReason.MOVEMENT_DISTANCE_EXCEEDED,
        PathFailureReason.MODEL_COLLISION,
        PathFailureReason.SELF_COLLISION,
        PathFailureReason.TERRAIN_COLLISION,
        PathFailureReason.ENGAGEMENT_RANGE,
        PathFailureReason.COHERENCY,
        TerrainEndpointViolationCode.END_ON_FORBIDDEN_TERRAIN,
        TerrainEndpointViolationCode.UPPER_FLOOR_KEYWORD_FORBIDDEN,
        TerrainEndpointViolationCode.BASE_OVERHANGS_SUPPORT_SURFACE,
        TerrainEndpointViolationCode.MODEL_CANNOT_BE_PLACED_AT_ENDPOINT,
        TerrainEndpointViolationCode.ENDS_MID_CLIMB,
    }
)
PREFIX_PATH_REJECTIONS = ORDINARY_PATH_REJECTIONS | {"enemy_engagement_range_end_forbidden"}

_DECISION_IDS = ("request_id", "result_id")
_SOURCE_IDS = ("source_decision_request_id", "source_decision_result_id")
# Engine events that establish application of this driver's specific choices.
# Actor-only events must still occur inside the matching decision's event window.
_APPLIED_EVENTS = {
    SECONDARY_MISSION_DECISION_TYPE: {"secondary_mission_choice_recorded": ("player_id",)},
    "select_reserve_declaration": {"reserve_declarations_completed": _SOURCE_IDS},
    "select_deployment_unit": {"deployment_unit_selected": _SOURCE_IDS},
    "submit_deployment_placement": {"deployment_unit_placed": ("source_decision_record_id",)},
    "select_redeploy_unit": {"prebattle_redeploys_completed": ("player_id",)},
    "select_prebattle_action": {"prebattle_actions_completed": ("player_id",)},
    SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE: {
        PRIMARY_MISSION_CHOICE_RESOLVED_EVENT: _DECISION_IDS
    },
    "select_movement_unit": {"movement_unit_selected": _DECISION_IDS},
    bench.MOVE_ACTION: {
        "movement_activation_completed": _DECISION_IDS,
        "movement_proposal_requested": _SOURCE_IDS,
    },
    CHILD: {"movement_activation_completed": ("proposal_request_id",)},
    START_MISSION_ACTION_DECISION_TYPE: {MISSION_ACTION_OPPORTUNITY_DECLINED_EVENT: _DECISION_IDS},
    "select_shooting_unit": {"shooting_phase_completion_declared": ("active_player_id",)},
    "select_charging_unit": {"charge_phase_completion_declared": ("active_player_id",)},
    "use_stratagem": {STRATAGEM_WINDOW_DECLINED_EVENT_TYPE: _DECISION_IDS},
    "submit_stratagem_target_proposal": {STRATAGEM_WINDOW_DECLINED_EVENT_TYPE: _DECISION_IDS},
}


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
    ruleset = config.ruleset_descriptor
    if setup.mission_pack_id.startswith(PICKUP_LAYOUT_PACK_PREFIX):
        ruleset = runtime_ruleset_descriptor_for_mission_setup(
            setup, rules_overlay_ids=ruleset.rules_overlay_ids
        )
    return replace(
        config,
        army_muster_requests=rosters,
        ruleset_descriptor=ruleset,
        reserve_unit_points=(),
        mission_setup=setup,
        turn_order=tuple(game["turn_order"]),
    )


def _validate_rosters(config: GameConfig, diagnostics: Row) -> None:
    for request in config.army_muster_requests:
        try:
            muster_army(
                catalog=config.army_catalog,
                request=request,
                model_geometries=config.model_geometries,
            )
        except ArmyMusteringError as exc:
            diagnostics["roster_player_id"] = request.player_id
            raise intake.IntakeGap("roster_mustering_rejected") from exc


def _request_ids(context: PlayerDecisionContext) -> Row:
    return {
        "request_id": context.request["request_id"],
        "decision_type": context.route.decision_type,
        "actor_id": context.route.actor_id,
    }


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


def _submission_applied(
    session: LocalGameSession,
    record: DecisionRecord,
    status: LifecycleStatus | None,
    event_start: int,
) -> bool:
    if status is not None:
        if (
            status.status_kind in PROGRESS_STATUSES
            or status.status_kind is LifecycleStatusKind.TERMINAL
        ):
            return True
        if (
            status.status_kind is LifecycleStatusKind.UNSUPPORTED
            and isinstance(status.payload, dict)
            and status.payload.get("unsupported_reason") == "transition_budget_exhausted"
        ):
            return True

    # A recorded attempt alone does not establish that its choice was applied.
    evidence = _APPLIED_EVENTS.get(record.request.decision_type)
    if evidence is None:
        return False
    bindings = {
        "request_id": record.request.request_id,
        "result_id": record.result.result_id,
        "source_decision_request_id": record.request.request_id,
        "source_decision_result_id": record.result.result_id,
        "source_decision_record_id": record.record_id,
        "proposal_request_id": record.request.request_id,
        "player_id": record.result.actor_id,
        "active_player_id": record.result.actor_id,
    }
    recorded = False
    for event in session.lifecycle.decision_controller.event_log.records_since(event_start):
        payload = event.payload
        if event.event_type == "decision_recorded":
            if not isinstance(payload, dict) or payload.get("record_id") != record.record_id:
                return False
            recorded = True
            continue
        keys = evidence.get(event.event_type)
        if (
            recorded
            and keys
            and isinstance(payload, dict)
            and all(key in payload and payload[key] == bindings[key] for key in keys)
        ):
            return True
    return False


def _submit(
    session: LocalGameSession,
    context: PlayerDecisionContext,
    action: PolicyAction,
    diagnostics: Row,
    *,
    immediate: bool,
) -> LifecycleStatus:
    request_ids = _request_ids(context)
    diagnostics["failing_request"] = request_ids
    pending = session.lifecycle.pending_decision_request()
    before = session.decision_record_count()
    event_start = session.event_record_count()
    result_id = f"stage4-native-a2-admission-v1:{before}"
    status: LifecycleStatus | None = None
    applied = False
    try:
        status = bench.submit(session, context, action, probe_id=result_id)
    finally:
        records = session.lifecycle.decision_controller.records
        if len(records) > before:
            record = records[before]
            _require_integrity(
                record.request == pending and record.result.result_id == result_id,
                "decision_record_binding_failed",
            )
            applied = _submission_applied(session, record, status, event_start)
            if applied:
                diagnostics["last_accepted_decision"] = {
                    **request_ids,
                    "record_id": record.record_id,
                    "result_id": record.result.result_id,
                }
                diagnostics["failing_request"] = None
    if status.status_kind not in PROGRESS_STATUSES:
        diagnostics["rejection_status"] = status.status_kind.value
        if (
            not applied
            and context.route.decision_type == CHILD
            and status.status_kind is LifecycleStatusKind.INVALID
            and isinstance(status.payload, dict)
            and status.payload.get("phase_body_status") == "movement_proposal_invalid"
        ):
            diagnostics["rejection_kind"] = "movement_proposal_invalid"
            code = status.payload.get("violation_code")
            path_rejections = ORDINARY_PATH_REJECTIONS if immediate else PREFIX_PATH_REJECTIONS
            if isinstance(code, str) and (code in PATH_REJECTION_CODES or code in path_rejections):
                diagnostics["rejection_code"] = code
        if applied:
            reason = "immediate_advance_failed" if immediate else "prefix_advance_failed"
        else:
            reason = "immediate_submission_rejected" if immediate else "prefix_submission_rejected"
        raise intake.IntakeGap(reason)
    after = len(records)
    _require_integrity(
        after == before + 1 if immediate else after > before, "decision_record_integrity_failed"
    )
    return status


def _advance_prefix(session: LocalGameSession, status: LifecycleStatus, diagnostics: Row) -> None:
    if status.status_kind is LifecycleStatusKind.ADVANCED:
        diagnostics["stage"] = "prefix_advance"
        status = session.advance_until_decision_or_terminal()
        if status.status_kind is not LifecycleStatusKind.WAITING_FOR_DECISION:
            diagnostics["rejection_status"] = status.status_kind.value
            raise intake.IntakeGap("prefix_advance_failed")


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
    if kind == START_MISSION_ACTION_DECISION_TYPE:
        menu = FiniteCandidateSet.from_context(context)
        need(
            DECLINE_MISSION_ACTION_START_OPTION_ID in menu.candidate_ids,
            "mission_action_decline_not_issued",
        )
        return menu.select(context, DECLINE_MISSION_ACTION_START_OPTION_ID)
    if kind == "submit_stratagem_target_proposal":
        need(context.request["payload"].get("declinable") is True, "mandatory_stratagem_target")
    else:
        need(kind in bench.ISSUED_CHOICES, "unsupported_prefix_route")
    return split.ordinary(context)


def _primary_mission_choices(config: GameConfig, row: Row) -> intake._PrimaryMissionChoices:
    declared_choices = row.get("primary_mission_choices")
    if declared_choices is None:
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
    return intake._PrimaryMissionChoices(
        declared_choices, final_setup_step=config.ruleset_descriptor.setup_sequence.steps[-1]
    )


def _origin(
    config: GameConfig, row: Row, game: Row, prefix_cap: int, evidence: Row, diagnostics: Row
) -> LocalGameSession:
    choices = _primary_mission_choices(config, row)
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
    if status.status_kind is not LifecycleStatusKind.WAITING_FOR_DECISION:
        diagnostics["rejection_status"] = status.status_kind.value
        raise intake.IntakeGap("startup_failed")
    for step in range(prefix_cap + 1):
        diagnostics["stage"] = "prefix"
        context = bench.actor(session)
        diagnostics["failing_request"] = _request_ids(context)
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
        elif kind == SECONDARY_MISSION_DECISION_TYPE:
            action = bench.finite(context, game["fixed_secondaries"])
        elif kind == SELECT_PRIMARY_MISSION_CHOICE_DECISION_TYPE:
            action = choices.select(context)
        elif kind == CHILD:
            unit = context.request["payload"]["proposal_request"]["unit_instance_id"]
            need(phase[0] == 1 and unit in moves and unit not in moved, "unexpected_prefix_move")
            action = exact_move(context, unit, moves[unit])
            assert action.proposal_json is not None
            evidence["constructed_prefix_witness"] = {
                "unit_id": unit,
                "sha256": payload_digest(json.loads(action.proposal_json)),
            }
        elif kind == bench.MOVE_ACTION:
            unit = context.request["payload"]["unit_instance_id"]
            need(phase[0] == 1 and unit in UNITS, "unexpected_prefix_action")
            action = bench.finite(context, bench.NORMAL if unit in moves else bench.HOLD)
        else:
            action = _ordinary(context)
        try:
            status = _submit(session, context, action, diagnostics, immediate=False)
        finally:
            if diagnostics["failing_request"] is None:
                if kind == CHILD:
                    witness = evidence.pop("constructed_prefix_witness")
                    evidence.setdefault("prefix_witness_sha256", {})[witness["unit_id"]] = witness[
                        "sha256"
                    ]
                    moved.add(witness["unit_id"])
                evidence["prefix_submissions"] = step + 1
        _advance_prefix(session, status, diagnostics)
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
    match origin["type"]:
        case "held":
            controlling_unit = {bench.A: E, bench.B: B}[origin["controller"]]
            expected = {controlling_unit}
        case "contested":
            expected = {E, B}
        case "empty":
            expected = set()
        case _:
            raise AdmissionIntegrityGap("unknown_origin_type")
    need({unit for unit, _, _ in contributors} == expected, "wrong_origin_contributors")
    _require_integrity(visible_poses == expected_poses, "origin_pose_drift")
    return {**origin, "positive_contacts": sorted(contributors), "visible_poses": visible_poses}


def _generated_screen(
    session: LocalGameSession, context: PlayerDecisionContext, screen_filter: Row
) -> tuple[PolicyAction, Pose]:
    cap = screen_filter["native_probe_cap"]
    _require_integrity(
        type(cap) is int and 1 <= cap <= MAX_SCREEN_PROBES, "invalid_screen_probe_cap"
    )
    raw = bench.raw_moves(context)
    order = intake.screen_order(raw, screen_filter["direction"], screen_filter["route_cosine_min"])
    need(bool(order), "screen_filter_empty")
    for key in order[:cap]:
        violation = bench.trial(session, context, raw, key)
        if violation is None:
            action, proposal = raw[key]
            (path,) = proposal["witness"]["model_paths"]
            return action, Pose.from_payload(path["poses"][-1])
        _require_integrity(
            violation in ORDINARY_PATH_REJECTIONS, "unexpected_screen_probe_rejection"
        )
    raise intake.IntakeGap("native_path_rejected")


def _edge_forks(
    session: LocalGameSession,
    origin: Row,
    context: PlayerDecisionContext,
    row: Row,
    immediate_cap: int,
    evidence: Row,
    diagnostics: Row,
) -> dict[str, LocalGameSession]:
    menu = FiniteCandidateSet.from_context(context)
    need({bench.HOLD, bench.NORMAL} <= set(menu.candidate_ids), "issued_hold_or_screen_missing")
    comparative_payloads = (
        candidate.option["payload"]
        for candidate in menu.candidates
        if candidate.option["option_id"] in (bench.HOLD, bench.NORMAL)
    )
    _require_integrity(
        all(
            isinstance(payload, dict) and payload.get("unit_instance_id") == S
            for payload in comparative_payloads
        ),
        "comparative_menu_unit_binding",
    )
    _, start = _pose(context, S)
    branches = {}
    prefix_decision = diagnostics["last_accepted_decision"]
    for arm, token in (("hold", bench.HOLD), ("screen", bench.NORMAL)):
        diagnostics["stage"] = f"immediate_{arm}"
        diagnostics["last_accepted_decision"] = prefix_decision
        diagnostics["failing_request"] = _request_ids(context)
        branch = LocalGameSession.from_persistence_payload(origin)
        _require_integrity(
            branch.to_persistence_payload() == origin and bench.actor(branch) == context,
            "fork_origin_mismatch",
        )
        _submit(branch, context, menu.select(context, token), diagnostics, immediate=True)
        submissions = 1
        witness_sha256 = None
        expected = start
        if arm == "screen":
            need(submissions < immediate_cap, "immediate_submission_cap")
            child = bench.actor(branch)
            diagnostics["failing_request"] = _request_ids(child)
            need(
                split.coordinates(child) == (*A2, CHILD) and child.route.actor_id == bench.A,
                "screen_child_binding",
            )
            if "screen_filter" in row:
                action, expected = _generated_screen(branch, child, row["screen_filter"])
            else:
                action = exact_move(child, S, row["a2_screen"])
                x, y = row["a2_screen"]
                expected = Pose.at(x, y, 0, start.facing.degrees)
            assert action.proposal_json is not None
            witness_sha256 = payload_digest(json.loads(action.proposal_json))
            _submit(branch, child, action, diagnostics, immediate=True)
            submissions += 1
        after = bench.actor(branch)
        diagnostics["failing_request"] = _request_ids(after)
        _require_integrity(
            split.coordinates(after) == (*A2, "select_movement_unit")
            and after.route.actor_id == bench.A,
            "immediate_stop_boundary",
        )
        _, end = _pose(after, S)
        _require_integrity(end == expected, "immediate_pose_mismatch")
        diagnostics["failing_request"] = None
        checkpoint = _strict_checkpoint(branch)
        # Compare opaque ledgers inside authenticated snapshots. Never export their contents.
        _require_integrity(
            checkpoint["lifecycle"]["state"]["victory_point_ledgers"]
            == origin["lifecycle"]["state"]["victory_point_ledgers"],
            "immediate_scoring_drift",
        )
        branches[arm] = branch
        evidence[arm] = {
            **_commitments(checkpoint),
            "restored_from_sha256": origin["content_hash"],
            "submissions": submissions,
            "witness_sha256": witness_sha256,
            "verified_stop": [*A2, "select_movement_unit"],
        }
    _require_integrity(session.to_persistence_payload() == origin, "parent_isolation")
    return branches


def _verified_seed_forks(
    config: GameConfig,
    row: Row,
    game: Row,
    caps: Row,
    seed: str,
    config_sha256: str,
    proof: Row,
    diagnostics: Row,
    *,
    on_origin: Callable[[Row], None] | None = None,
) -> tuple[Row, dict[str, LocalGameSession]]:
    """Return an authenticated origin and its verified immediate forks for local tools."""
    _require_integrity(payload_digest(config.to_payload()) == config_sha256, "config_digest_drift")
    _require_integrity(row["family"] == config.game_id, "config_family_drift")
    diagnostics["stage"] = "roster_validation"
    _validate_rosters(config, diagnostics)
    diagnostics["stage"] = "startup"
    session = _origin(config, row, game, caps["prefix_submissions_per_seed"], proof, diagnostics)
    diagnostics["stage"] = "origin_verification"
    context = bench.actor(session)
    checkpoint = _strict_checkpoint(session)
    _require_integrity(checkpoint["rng_state"]["seed"] == seed, "private_seed_drift")
    if on_origin is not None:
        on_origin(checkpoint)
    proof["origin_commitments"] = _commitments(checkpoint)
    proof["origin_request_id"] = context.request["request_id"]
    proof["origin"] = _verify_origin(session, context, row)
    proof["arms"] = {}
    branches = _edge_forks(
        session,
        checkpoint,
        context,
        row,
        caps["immediate_submissions_per_fork"],
        proof["arms"],
        diagnostics,
    )
    return checkpoint, branches


def admit_seed(
    config: GameConfig,
    row: Row,
    game: Row,
    caps: Row,
    seed: str,
    config_sha256: str,
    *,
    on_origin: Callable[[Row], None] | None = None,
    strict_errors: bool = False,
) -> tuple[Row | None, dict[str, LocalGameSession], Row]:
    """Return the origin, ordered forks and an outcome-free receipt."""
    diagnostics: Row = {
        "stage": "config_binding",
        "last_accepted_decision": None,
        "failing_request": None,
    }
    proof: Row = {
        "config_sha256": config_sha256,
        "prefix_submissions": 0,
        "diagnostics": diagnostics,
    }
    try:
        origin, forks = _verified_seed_forks(
            config, row, game, caps, seed, config_sha256, proof, diagnostics, on_origin=on_origin
        )
    except AdmissionIntegrityGap as exc:
        raise AdmissionIntegrityGap(exc.code, diagnostics=diagnostics) from exc
    except LocalGameSessionPersistenceError as exc:
        raise AdmissionIntegrityGap("checkpoint_integrity_failed", diagnostics=diagnostics) from exc
    except intake.IntakeGap as exc:
        return None, {}, {**proof, "status": "ineligible", "reason": exc.code}
    except intake.NATIVE_PREFLIGHT_ERRORS as exc:
        if strict_errors:
            raise
        return None, {}, {**proof, "status": "ineligible", "reason": type(exc).__name__}
    diagnostics["stage"] = "complete"
    return origin, forks, {**proof, "status": "eligible"}
