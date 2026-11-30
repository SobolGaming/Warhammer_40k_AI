"""Run the frozen Stage 4 v2 intake through native immediate actions and the v2 lock."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from math import isfinite
from multiprocessing import get_context
from os import link
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal, TypedDict

from scripts import stage4_native_admission as native
from scripts import stage4_pickup_protocol as protocol
from scripts.stage4_benchmark_entry import ISSUED_CHOICES, A, B, Row, require
from warhammer40k_core.ai.player_policy import payload_digest
from warhammer40k_core.build_identity import current_engine_build_id
from warhammer40k_core.engine.game_state import GameConfig
from warhammer40k_core.engine.mission_setup import MissionSetup
from warhammer40k_core.engine.missions import mission_pack_for_id
from warhammer40k_core.engine.phase import LifecycleStatusKind
from warhammer40k_core.rules.stage4_pickup_layouts import (
    PickupLayout,
    PickupLayoutRelease,
    load_pickup_releases,
)

FREEZE = "stage4-pickup-preflight-freeze-v2"
RECIPE = "stage4-pickup-native-recipe-v2"
ROOT = Path(__file__).resolve().parents[1]
RUNNER_INPUTS = (
    "stage2_preservation_timing.py",
    "stage4_benchmark_entry.py",
    "stage4_evaluation.py",
    "stage4_layout_intake.py",
    "stage4_native_admission.py",
    "stage4_pickup_preflight.py",
    "stage4_pickup_protocol.py",
    "stage4_policy_target.py",
    "stage4_split_objective.py",
    "stage4_split_objective_replay.py",
    "stage4_tactical_features.py",
)


class Disposition(TypedDict):
    status: Literal["eligible", "ineligible", "static_excluded"]
    origin: str | None
    reason: str | None


class Attempt(Disposition):
    seed: str
    commitments: dict[str, str] | None


def _hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _runner_digest() -> str:
    return payload_digest({name: _hash(ROOT / "scripts" / name) for name in RUNNER_INPUTS})


def _freeze(path: Path, expected: str, plan_sha256: str, response_rules: Path) -> Row:
    freeze = protocol._record(
        protocol._pinned_json(path, expected),
        {
            "schema",
            "plan_sha256",
            "engine_build_id",
            "uv_lock_sha256",
            "runner_sha256",
            "response_rules_sha256",
            "seeds",
            "responses",
            "horizon",
            "caps",
        },
        "Pickup preflight freeze",
    )
    require(
        freeze["schema"] == FREEZE
        and freeze["plan_sha256"] == plan_sha256
        and freeze["seeds"] == list(protocol.SEEDS)
        and freeze["responses"] == list(protocol.RESPONSES)
        and freeze["horizon"] == list(protocol.HORIZON),
        "Frozen plan or protocol constants drifted.",
    )
    require(freeze["engine_build_id"] == current_engine_build_id(), "Engine build drifted.")
    require(freeze["uv_lock_sha256"] == _hash(ROOT / "uv.lock"), "Dependency lock bytes drifted.")
    require(freeze["runner_sha256"] == _runner_digest(), "Native runner bytes drifted.")
    require(
        freeze["response_rules_sha256"] == _hash(response_rules), "Response rules bytes drifted."
    )
    caps = protocol._record(
        freeze["caps"],
        {
            "prefix_submissions_per_seed",
            "immediate_submissions_per_fork",
            "wall_seconds_per_seed",
            "continuation_submissions_per_arm",
            "wall_seconds_per_pair",
        },
        "Frozen caps",
    )
    require(
        all(type(value) is int and value > 0 for value in caps.values())
        and caps["immediate_submissions_per_fork"] == 2,
        "Malformed frozen caps.",
    )
    return caps


def _point(value: object) -> bool:
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(coordinate) in (int, float) and isfinite(coordinate) for coordinate in value)
    )


def _config(pack_id: str, source: PickupLayout, recipe: Row, seed: str) -> GameConfig:
    row, game = recipe["row"], recipe["game"]
    attacker = row["attacker_player_id"]
    defender = B if attacker == A else A
    layout = source.layout
    setup = MissionSetup.from_mission_pack(
        mission_pack=mission_pack_for_id(pack_id),
        mission_pool_entry_id=f"{layout.battlefield_layout_id}:pool",
        terrain_layout_id=layout.terrain_layout_id,
        attacker_player_id=attacker,
        attacker_force_disposition_id=source.dispositions[0],
        defender_player_id=defender,
        defender_force_disposition_id=source.dispositions[1],
    )
    config = native.make_config(row, game, seed, setup)
    native._primary_mission_choices(config, row)
    require(
        payload_digest(config.to_payload()) == recipe["config_sha256"][seed],
        "Native setup differs from the frozen recipe configuration.",
    )
    return config


def _recipe(raw: object, source: PickupLayout, planned: Row) -> Row:
    recipe = protocol._record(
        raw, {"schema", "record_id", "row", "game", "config_sha256"}, "Frozen native recipe"
    )
    require(
        recipe["schema"] == RECIPE and recipe["record_id"] == source.record_id,
        "Native recipe differs from the frozen source record.",
    )
    bindings = protocol._record(recipe["config_sha256"], set(protocol.SEEDS), "Seed config digests")
    for value in bindings.values():
        protocol._sha256(value, "native config digest")
    row = protocol._record(
        recipe["row"],
        {
            "family",
            "attacker_player_id",
            "profiles_s_e_b",
            "force_dispositions_a_b",
            "deployment_s_e_b",
            "a1_ally",
            "b1_opponent",
            "target_objective_id",
            "proposed_origin",
            "expected_a2_controller",
            "expected_a2_contact_oc_a_b",
            "primary_mission_choices",
            "screen_filter",
        },
        "Native recipe choices",
    )
    players = (A, B)
    attacker = row["attacker_player_id"]
    require(attacker in players, "Frozen attacker must be a native player.")
    dispositions = source.dispositions if attacker == players[0] else source.dispositions[::-1]
    require(
        row["family"] == source.layout.battlefield_layout_id
        and row["force_dispositions_a_b"] == list(dispositions)
        and row["target_objective_id"] == planned["target_objective_id"],
        "Native recipe setup or target differs from its frozen plan.",
    )
    deployments = protocol._nonempty_list(row["deployment_s_e_b"], "deployments")
    contact_oc = protocol._nonempty_list(row["expected_a2_contact_oc_a_b"], "contact OC")
    require(
        len(deployments) == len(native.UNITS)
        and all(_point(point) for point in deployments)
        and all(row[key] is None or _point(row[key]) for key in ("a1_ally", "b1_opponent"))
        and row["proposed_origin"] in protocol.ORIGINS
        and row["expected_a2_controller"] in (*players, None)
        and len(contact_oc) == len(players)
        and all(type(value) is int and value >= 0 for value in contact_oc),
        "Malformed frozen native origins or endpoints.",
    )
    require(isinstance(row["primary_mission_choices"], list), "Malformed frozen mission choices.")
    screen = protocol._record(
        row["screen_filter"], {"direction", "route_cosine_min", "native_probe_cap"}, "Screen filter"
    )
    require(
        _point(screen["direction"])
        and any(screen["direction"])
        and type(screen["route_cosine_min"]) in (int, float)
        and 0 <= screen["route_cosine_min"] <= 1,
        "Malformed frozen Screen filter.",
    )
    cap = screen["native_probe_cap"]
    require(
        type(cap) is int and 1 <= cap <= native.MAX_SCREEN_PROBES,
        "Frozen Screen probe cap must be one or two.",
    )
    game = protocol._record(
        recipe["game"], {"profiles", "turn_order", "fixed_secondaries"}, "Native recipe game"
    )
    symbols = set()
    for value in protocol._nonempty_list(game["profiles"], "profiles"):
        profile = protocol._record(value, {"symbol", "native_sheet_profile"}, "Unit profile")
        symbol = protocol._identifier(profile["symbol"], "unit symbol")
        require(symbol not in symbols, "Duplicate frozen profile symbol.")
        symbols.add(symbol)
        protocol._identifier(profile["native_sheet_profile"], "native profile")
    roster = protocol._nonempty_list(row["profiles_s_e_b"], "roster")
    require(
        len(roster) == len(native.UNITS)
        and set(roster) == symbols
        and game["turn_order"] == list(players),
        "Malformed frozen roster or turn order.",
    )
    fixed_secondaries = ISSUED_CHOICES["select_secondary_missions"]
    require(
        game["fixed_secondaries"] == fixed_secondaries,
        f"Frozen Secondaries must use {fixed_secondaries}.",
    )
    return recipe


def _disposition(proof: Row) -> Disposition:
    if proof["status"] == "eligible":
        origin = proof["origin"]["type"]
        require(origin in protocol.ORIGINS, "Unknown native origin classification.")
        return {"status": "eligible", "origin": origin, "reason": None}
    require(proof["status"] == "ineligible", "Unknown native admission status.")
    reason = proof["reason"]
    diagnostics = proof["diagnostics"]
    failing_request = diagnostics.get("failing_request")
    if (
        reason == "prefix_submission_rejected"
        and diagnostics.get("stage") == "prefix"
        and diagnostics.get("rejection_status") == LifecycleStatusKind.INVALID.value
        and isinstance(failing_request, dict)
        and failing_request.get("decision_type") == native.CHILD
        and diagnostics.get("rejection_kind") == "movement_proposal_invalid"
        and diagnostics.get("rejection_code") in native.PREFIX_PATH_REJECTIONS
    ):
        reason = "native_path_rejected"
    require(
        reason in protocol.ORDINARY_INELIGIBILITY - {"seed_wall_cap"},
        f"Unexpected native admission failure ({reason}).",
    )
    return {"status": "ineligible", "origin": None, "reason": reason}


def _write_origin(checkpoint: Row, path: Path) -> None:
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(checkpoint, allow_nan=False), encoding="utf-8")
    pending.replace(path)


def _native_attempt(
    pack_id: str, source: PickupLayout, recipe: Row, seed: str, caps: Row, scratch: Path
) -> None:
    config = _config(pack_id, source, recipe, seed)
    _, _, proof = native.admit_seed(
        config,
        recipe["row"],
        recipe["game"],
        caps,
        seed,
        recipe["config_sha256"][seed],
        on_origin=lambda checkpoint: _write_origin(checkpoint, scratch / "checkpoint.json"),
        strict_errors=True,
    )
    (scratch / "disposition.json").write_text(
        json.dumps(_disposition(proof), allow_nan=False), encoding="utf-8"
    )


def _read_json(path: Path) -> object:
    return json.loads(path.read_bytes(), object_pairs_hook=protocol._unique_object)


def _retain_origin(scratch: Path, private_origins: Path) -> dict[str, str] | None:
    source = scratch / "checkpoint.json"
    if not source.is_file():
        return None
    checkpoint = protocol._private_origin_object(_read_json(source))
    digest = protocol._sha256(checkpoint["content_hash"], "checkpoint")
    path = private_origins / f"{digest}.json"
    # Publish atomically without replacing an existing private origin.
    try:
        link(source, path)
    except FileExistsError:
        require(path.read_bytes() == source.read_bytes(), "Conflicting private origin bytes.")
    return {
        "checkpoint": digest,
        "decision_prefix": protocol._sha256(checkpoint["decision_records_hash"], "decision prefix"),
        "event_prefix": protocol._sha256(checkpoint["event_log_hash"], "event prefix"),
    }


def _run_seed(
    release: PickupLayoutRelease,
    source: PickupLayout,
    recipe: Row,
    seed: str,
    caps: Row,
    private_origins: Path,
) -> Attempt:
    with TemporaryDirectory(dir=private_origins) as directory:
        scratch = Path(directory)
        worker = get_context("spawn").Process(
            target=_native_attempt, args=(release.pack_id, source, recipe, seed, caps, scratch)
        )
        deadline = monotonic() + caps["wall_seconds_per_seed"]
        worker.start()
        try:
            worker.join(max(0, deadline - monotonic()))
            exitcode = worker.exitcode
        finally:
            if worker.is_alive():
                worker.kill()
                worker.join()
            worker.close()
        commitments = _retain_origin(scratch, private_origins)
        if exitcode is None:
            disposition: Row = {"status": "ineligible", "origin": None, "reason": "seed_wall_cap"}
        else:
            require(
                exitcode == 0,
                f"Native preflight failed for {source.record_id} (exit {exitcode}).",
            )
            disposition = protocol._record(
                _read_json(scratch / "disposition.json"),
                {"status", "origin", "reason"},
                "Native worker disposition",
            )
        return {
            "seed": seed,
            "status": disposition["status"],
            "origin": disposition["origin"],
            "reason": disposition["reason"],
            "commitments": commitments,
        }


def preflight(
    release: PickupLayoutRelease,
    *,
    freeze_path: Path,
    freeze_sha256: str,
    plan_path: Path,
    plan_sha256: str,
    historical: Path,
    historical_sha256: str,
    challenger: Path,
    response_rules: Path,
    recipes: Path,
    private_origins: Path,
) -> tuple[Row, Row]:
    caps = _freeze(freeze_path, freeze_sha256, plan_sha256, response_rules)
    plan = protocol._pinned_json(plan_path, plan_sha256)
    history = protocol._pinned_json(historical, historical_sha256)
    digests, _, excluded = protocol._audit_plan(release, plan, history, historical_sha256)
    assert isinstance(plan, dict)
    require(plan["challenger_sha256"] == _hash(challenger), "Frozen challenger bytes drifted.")
    prepared = {
        source.record_id: _recipe(
            protocol._pinned_json(recipes / f"{source.record_id}.json", digests[source.record_id]),
            source,
            planned,
        )
        for source, planned in zip(release.records, plan["recipes"], strict=True)
    }
    for source in release.records:
        for seed in protocol.SEEDS:
            _config(release.pack_id, source, prepared[source.record_id], seed)
    private_origins = private_origins.resolve()
    require(
        private_origins.is_dir() and not private_origins.is_relative_to(ROOT),
        "Use an existing operator-only private origin directory outside the checkout.",
    )
    receipt = {
        "schema": protocol.RECEIPT,
        "plan_sha256": plan_sha256,
        "records": [
            {
                "record_id": source.record_id,
                "recipe_sha256": digests[source.record_id],
                "attempts": [
                    {
                        "seed": seed,
                        "status": "static_excluded",
                        "origin": None,
                        "commitments": None,
                        "reason": "static_overlap",
                    }
                    if source.record_id in excluded
                    else _run_seed(
                        release, source, prepared[source.record_id], seed, caps, private_origins
                    )
                    for seed in protocol.SEEDS
                ],
            }
            for source in release.records
        ],
    }
    lock = protocol.validate_intake(
        release,
        plan,
        receipt,
        history,
        plan_sha256=plan_sha256,
        historical_sha256=historical_sha256,
        read_private_origin=lambda digest: _read_json(private_origins / f"{digest}.json"),
    )
    return receipt, lock


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-sha256", required=True)
    parser.add_argument("--freeze", dest="freeze_path", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--plan", dest="plan_path", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--historical", type=Path, required=True)
    parser.add_argument("--historical-sha256", required=True)
    parser.add_argument("--challenger", type=Path, required=True)
    parser.add_argument("--response-rules", type=Path, required=True)
    parser.add_argument("--recipes", type=Path, required=True)
    parser.add_argument("--private-origins", type=Path, required=True)
    args = vars(parser.parse_args())
    release_sha256 = args.pop("release_sha256")
    (release,) = [entry for entry in load_pickup_releases() if entry.sha256 == release_sha256]
    receipt, lock = preflight(release, **args)
    print(
        json.dumps(
            {"freeze_sha256": args["freeze_sha256"], "receipt": receipt, "lock": lock},
            sort_keys=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
