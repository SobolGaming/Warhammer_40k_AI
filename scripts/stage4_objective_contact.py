"""Opt-in Stage 4 ordering for ordinary movement toward a linked objective."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, replace
from math import hypot
from pathlib import Path
from typing import Literal, cast

from scripts import stage4_benchmark_entry as bench
from scripts.stage4_tactical_features import _linked_objectives, _model_geometry
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.ai.player_policy import PlayerDecisionContext
from warhammer40k_core.engine.movement_proposals import (
    MOVEMENT_PROPOSAL_DECISION_TYPE,
    ProposalKind,
)
from warhammer40k_core.engine.objective_geometry import measure_model_to_objective
from warhammer40k_core.geometry.model_body import ModelBodyPart, ModelBodyPartPayload
from warhammer40k_core.geometry.model_geometry import ModelGeometryPayload
from warhammer40k_core.geometry.pathing import PathWitness
from warhammer40k_core.geometry.terrain import TerrainFeatureDefinition
from warhammer40k_core.geometry.terrain_solid import solid_endpoint_intersection
from warhammer40k_core.geometry.volume import Model


@dataclass(frozen=True, slots=True)
class ContactOrdering:
    candidate_ids: tuple[str, ...]
    mode: Literal["visible_clearance", "contact_only", "original_order"]


def order_objective_contacts(
    context: PlayerDecisionContext, raw: bench.Raw, *, objective_id: str
) -> ContactOrdering:
    """Order one generated Normal Move menu using its detached actor view.

    Positive contacts come first. Within each Solid clearance class, prefer
    higher projected acting-unit OC, then shorter displacement, then generator
    order. Candidates with no projected OC retain their original relative order
    at the end. All IDs remain available to the caller and require native checks.

    If the target or acting unit's geometry or OC is unavailable, return the
    original order. If the terrain inventory or any mover's body geometry is
    unavailable, rank contacts by OC and distance without a clearance preference.
    """
    route = context.route
    bench.require(
        route.stage == "battle"
        and route.battle_phase == "movement"
        and route.decision_type == MOVEMENT_PROPOSAL_DECISION_TYPE
        and route.proposal_kind == ProposalKind.NORMAL_MOVE,
        "Objective contact ordering requires an ordinary Normal Move proposal.",
    )
    proposal_request = context.request["payload"]
    bench.require(isinstance(proposal_request, dict), "Movement offer lacks a proposal request.")
    assert isinstance(proposal_request, dict)
    issued = proposal_request.get("proposal_request")
    bench.require(
        isinstance(issued, dict) and isinstance(issued.get("unit_instance_id"), str),
        "Movement offer lacks its acting unit.",
    )
    assert isinstance(issued, dict)
    unit_id = issued["unit_instance_id"]

    view = context.observation
    board = view["battlefield_view"]
    objective = next(
        (obj for obj in _linked_objectives(view) if obj.objective_id == objective_id), None
    )
    fallback = ContactOrdering(tuple(raw), "original_order")
    if board is None or objective is None:
        return fallback

    movers: dict[str, tuple[Model, int]] = {}
    complete_bodies = True
    for model_id, entity in board["authoritative"]["models_by_id"].items():
        if (
            entity["state"] != "placed"
            or entity["rules_unit_instance_id"] != unit_id
            or entity["owner_player_id"] != route.actor_id
        ):
            continue
        display = view["model_display_by_id"].get(model_id)
        if display is None:
            return fallback
        model = _model_geometry(entity, display)
        oc = display["current_characteristics"].get("OC")
        if model is None or oc is None or oc["redaction"]["hidden"] or oc["final"] is None:
            return fallback
        physical = display.get("geometry")
        if isinstance(physical, dict) and isinstance(parts := physical.get("body_parts"), list):
            model = replace(
                model,
                body_parts=tuple(
                    ModelBodyPart.from_payload(cast(ModelBodyPartPayload, part)) for part in parts
                ),
            )
        elif not (
            isinstance(physical, dict)
            and "body_parts" not in physical
            and (ModelGeometryPayload.__annotations__.keys() - {"body_parts"}) <= physical.keys()
        ):
            complete_bodies = False
        movers[model_id] = (model, oc["final"])
    if not movers:
        return fallback

    state = view.get("battlefield_state")
    terrain = state.get("terrain_features") if isinstance(state, dict) else None
    features = (
        tuple(TerrainFeatureDefinition.from_payload(feature) for feature in terrain)
        if complete_bodies and isinstance(terrain, list)
        else None
    )
    rank: dict[str, tuple[bool, bool, int, float]] = {}
    for key, (_, proposal) in raw.items():
        witness = PathWitness.from_payload(proposal["witness"])
        bench.require(
            set(witness.model_ids()) == movers.keys(), "Generated mover inventory drifted."
        )
        endpoints = [
            (replace(movers[model_id][0], pose=poses[-1]), movers[model_id][1])
            for model_id, poses in witness.model_paths
        ]
        contact_oc = sum(
            oc
            for model, oc in endpoints
            if measure_model_to_objective(model=model, objective=objective).within_control_range
        )
        if contact_oc <= 0:
            rank[key] = (True, False, 0, 0.0)
            continue
        intersects_solid = any(
            solid_endpoint_intersection(model, feature) is not None
            for model, _ in endpoints
            for feature in features or ()
        )
        distance = round(hypot(*bench.delta(proposal)), 10)
        rank[key] = (False, intersects_solid, -contact_oc, distance)
    return ContactOrdering(
        tuple(sorted(raw, key=rank.__getitem__)),
        "visible_clearance" if features is not None else "contact_only",
    )


def probe_objective_contacts(session: LocalGameSession, *, objective_id: str) -> bench.Row:
    """Run the opt-in probe on the pending actor request with the existing native cap."""
    context = bench.actor(session)
    raw = bench.raw_moves(context)
    order = order_objective_contacts(context, raw, objective_id=objective_id)
    verdicts = bench.capped(session, context, raw, list(order.candidate_ids), bench.WEST_LIVE_CAP)
    return {
        "objective_id": objective_id,
        "actor_id": context.route.actor_id,
        "request_id": context.request["request_id"],
        "actor_view_sha256": context.observation_hash,
        "raw_ids": list(raw),
        "ordered_ids": list(order.candidate_ids),
        "order_mode": order.mode,
        "native_attempt_cap": bench.WEST_LIVE_CAP,
        "native_probes": [{"id": key, "violation_code": code} for key, code in verdicts],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True, type=Path, help="Native session checkpoint.")
    parser.add_argument("--objective-id", required=True, help="Actor-visible linked objective ID.")
    args = parser.parse_args(argv)
    payload = json.loads(args.checkpoint.read_bytes())
    session = LocalGameSession.from_persistence_payload(payload)
    print(json.dumps(probe_objective_contacts(session, objective_id=args.objective_id), indent=2))


if __name__ == "__main__":
    main()
