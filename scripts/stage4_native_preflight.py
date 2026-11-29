"""Run or audit the frozen native A2 admission. There is no continuation entry point."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from pathlib import Path

from scripts import stage4_native_admission as native
from scripts import stage4_native_lineage as lineage
from warhammer40k_core.ai.player_policy import payload_digest
from warhammer40k_core.build_identity import (
    EngineBuildIdentityError,
    verified_engine_build_identity,
)
from warhammer40k_core.engine.game_state import GameConfig

Row = lineage.Row
need = lineage.need


@dataclass(frozen=True, slots=True)
class Prepared:
    inputs: lineage.Audit
    configs: dict[tuple[int, int], GameConfig]
    certificate: Row


def prepare(directory: Path) -> Prepared:
    inputs = lineage.audit(directory)
    manifest = inputs.manifest
    live_build = verified_engine_build_identity().build_id
    # Git's checkout may have CRLF. The dependency lock pin uses LF bytes.
    lock_bytes = (lineage.ROOT / "uv.lock").read_bytes().replace(b"\r\n", b"\n")
    lock_digest = sha256(lock_bytes).hexdigest()
    need(
        live_build == manifest["runtime"]["engine_build_id"]
        and lock_digest == manifest["runtime"]["dependency_lock_lf_sha256"],
        "runtime_pin_drift",
    )
    configs = {}
    for row in manifest["candidates"]:
        setup = inputs.catalog.setup(row)
        for index, seed in enumerate(manifest["seeds"]["hex_in_order"], 1):
            cfg = native.make_config(row, manifest["game"], seed, setup)
            need(
                payload_digest(cfg.to_payload()) == row["native_config_sha256_by_seed"][index - 1],
                "native_config_pin_drift",
            )
            configs[row["source_page"], index] = cfg
    code = (
        "stage4_native_admission.py",
        "stage4_native_lineage.py",
        "stage4_native_preflight.py",
        "stage4_benchmark_entry.py",
        "stage4_layout_intake.py",
        "stage4_split_objective.py",
        "stage4_tactical_features.py",
        "stage4_evaluation.py",
        "stage2_preservation_timing.py",
    )
    certificate = {
        "plan_sha256": payload_digest(manifest),
        "engine_build_id": live_build,
        "dependency_lock_lf_sha256": lock_digest,
        "driver_sha256": {
            p: sha256(
                (lineage.ROOT / "scripts" / p).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            for p in code
        },
        "historical_commitment_count": len(inputs.historical_commitments),
        "static_config_count": len(configs),
    }
    certificate["audit_sha256"] = payload_digest(certificate)
    return Prepared(inputs, configs, certificate)


def _commitments_for(visits: list[Row]) -> set[str]:
    return {digest for visit in visits for digest in visit.get("origin_commitments", {}).values()}


def select_cohort(
    candidates: list[Row], visits: dict[int, list[Row]], historical: frozenset[str]
) -> tuple[list[int] | None, list[int]]:
    """Preserve all prefix owners, even if their admission result failed."""
    seals = {row["source_page"]: _commitments_for(visits[row["source_page"]]) for row in candidates}
    collisions = {
        page
        for page, keys in seals.items()
        if keys & historical or any(keys & other for p, other in seals.items() if p != page)
    }
    eligible = [
        row
        for row in candidates
        if row["source_page"] not in collisions
        and [trial["seed_index"] for trial in visits[row["source_page"]]] == [1, 2]
        and all(trial["status"] == "eligible" for trial in visits[row["source_page"]])
    ]
    for subset in combinations(eligible, 5):
        held_rows = [row for row in subset if row["proposed_origin"] == "held"]
        held_pairs = {tuple(sorted(row["force_dispositions_a_b"])) for row in held_rows}
        if (
            len(held_rows) == len(held_pairs) == 3
            and sum(row["proposed_origin"] == "empty" for row in subset) == 1
            and sum(row["proposed_origin"] == "contested" for row in subset) == 1
        ):
            return [row["source_page"] for row in subset], sorted(collisions)
    return None, sorted(collisions)


def _emit(row: Row) -> None:
    print(json.dumps(row, sort_keys=True), flush=True)


def _seed_worker(prepared: Prepared, page: int, seed_index: int, audit_sha256: str) -> None:
    need(
        prepared.certificate["audit_sha256"] == audit_sha256
        and (page, seed_index) in prepared.configs,
        "worker_plan_or_seed_drift",
    )
    manifest = prepared.inputs.manifest
    row = next(r for r in manifest["candidates"] if r["source_page"] == page)
    progress = {"page": page, "seed_index": seed_index}
    _emit({**progress, "status": "worker_prepared", "audit_sha256": audit_sha256})
    result = native.run_seed(
        prepared.configs[page, seed_index],
        row,
        manifest["game"],
        manifest["caps"],
        manifest["seeds"]["hex_in_order"][seed_index - 1],
        row["native_config_sha256_by_seed"][seed_index - 1],
        on_origin=lambda proof: _emit({**proof, **progress, "status": "origin_verified"}),
    )
    _emit({**result, **progress})


def _read_worker(
    stdout: bytes, page: int, seed_index: int, audit_sha256: str, *, returncode: int | None
) -> Row:
    """Treat only a clean native receipt or a post-preparation timeout as seed-local."""
    binding = {"page": page, "seed_index": seed_index}

    def check(condition: bool, reason: str) -> None:
        if not condition:
            raise native.intake.IntakeGap(reason, **binding)

    timed_out = returncode is None
    lines = stdout.split(b"\n")
    check(timed_out or lines[-1] == b"", "worker_receipt_truncated")
    try:
        rows = [json.loads(line) for line in lines[:-1]]
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise native.intake.IntakeGap("worker_receipt_invalid", **binding) from exc

    check(
        all(
            isinstance(row, dict)
            and isinstance(row.get("status"), str)
            and type(row.get("page")) is int
            and row["page"] == page
            and type(row.get("seed_index")) is int
            and row["seed_index"] == seed_index
            for row in rows
        ),
        "worker_receipt_binding",
    )
    prepared = bool(rows and rows[0].get("status") == "worker_prepared")
    if prepared:
        check(rows.pop(0).get("audit_sha256") == audit_sha256, "worker_preparation_pin_drift")

    origin = {}
    if prepared and rows and rows[0].get("status") == "origin_verified":
        seals = rows.pop(0).get("origin_commitments")
        check(
            isinstance(seals, dict)
            and set(seals) == {"checkpoint_sha256", "event_prefix_sha256", "decision_prefix_sha256"}
            and all(map(lineage._hex, seals.values())),
            "worker_origin_commitments_invalid",
        )
        origin["origin_commitments"] = seals

    if len(rows) == 1 and rows[0].get("status") == "admission_blocked":
        reason = rows[0].get("reason")
        check(
            (returncode == 2 or timed_out) and isinstance(reason, str) and bool(reason),
            "worker_blocked_receipt_invalid",
        )
        raise native.intake.IntakeGap(reason, **binding)

    check(returncode in (0, None), "worker_exit_without_verified_receipt")
    check(prepared, "worker_preparation_wall_cap" if timed_out else "worker_preparation_missing")
    if rows:
        check(
            len(rows) == 1 and rows[0].get("status") in {"eligible", "ineligible"},
            "worker_final_receipt_invalid",
        )
        final = rows[0]
        check(
            origin.get("origin_commitments") == final.get("origin_commitments"),
            "worker_origin_receipt_drift",
        )
        if final["status"] == "eligible":
            arms = final.get("arms")
            check(
                bool(origin) and isinstance(arms, dict) and set(arms) == {"hold", "screen"},
                "worker_eligibility_receipt_invalid",
            )
        else:
            reason = final.get("reason")
            check(isinstance(reason, str) and bool(reason), "worker_ineligibility_reason_missing")
        if not timed_out:
            return final

    check(timed_out, "worker_final_receipt_missing")
    return {**binding, **origin, "status": "ineligible", "reason": "seed_wall_cap"}


def _run_worker(prepared: Prepared, directory: Path, page: int, index: int) -> Row:
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "scripts.stage4_native_preflight",
        "_seed",
        "--archive-dir",
        str(directory),
        "--page",
        str(page),
        "--seed-index",
        str(index),
        "--audit-sha256",
        prepared.certificate["audit_sha256"],
    ]
    cap = prepared.inputs.manifest["caps"]["admission_wall_seconds_per_seed"]
    try:
        result = subprocess.run(
            cmd, cwd=lineage.ROOT, capture_output=True, check=False, timeout=cap
        )
    except subprocess.TimeoutExpired as exc:
        return _read_worker(
            exc.stdout or b"", page, index, prepared.certificate["audit_sha256"], returncode=None
        )
    except OSError as exc:
        raise native.intake.IntakeGap("worker_launch_failed", page=page, seed_index=index) from exc
    return _read_worker(
        result.stdout,
        page,
        index,
        prepared.certificate["audit_sha256"],
        returncode=result.returncode,
    )


def run_local(prepared: Prepared, directory: Path) -> Row:
    rows = prepared.inputs.manifest["candidates"]
    visits: dict[int, list[Row]] = {row["source_page"]: [] for row in rows}
    for row in rows:
        page = row["source_page"]
        for index in (1, 2):
            trial = _run_worker(prepared, directory, page, index)
            visits[page].append(trial)
            if page == 22 and trial["status"] != "eligible":
                if index == 1:
                    visits[page].append(
                        {
                            "page": 22,
                            "seed_index": 2,
                            "status": "not_attempted",
                            "reason": "contested_first_seed_failed",
                        }
                    )
                break
    cohort, quarantine = select_cohort(rows, visits, prepared.inputs.historical_commitments)
    return {
        "schema": "stage4-native-a2-admission-v1",
        "status": "provisional_cohort" if cohort is not None else "intake_shortfall",
        "cohort_pages": cohort,
        "quarantined_pages": quarantine,
        "review_receipts": [
            {"page": r["source_page"], "seeds": visits[r["source_page"]]} for r in rows
        ],
        **prepared.certificate,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("audit", "run-local", "_seed"))
    parser.add_argument("--archive-dir", type=Path, required=True)
    parser.add_argument("--page", type=int)
    parser.add_argument("--seed-index", type=int)
    parser.add_argument("--audit-sha256")
    args = parser.parse_args()
    try:
        try:
            directory = args.archive_dir.resolve()
            prepared = prepare(directory)
        except native.intake.IntakeGap:
            raise
        except (
            OSError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            EngineBuildIdentityError,
            *native.intake.NATIVE_PREFLIGHT_ERRORS,
        ) as exc:
            raise native.intake.IntakeGap("batch_preparation_failed") from exc
        if args.command == "audit":
            _emit({"status": "static_audit_pass", **prepared.certificate})
        elif args.command == "_seed":
            _seed_worker(prepared, args.page, args.seed_index, args.audit_sha256)
        else:
            need(
                args.audit_sha256 == prepared.certificate["audit_sha256"],
                "reviewed_audit_pin_required",
            )
            result = run_local(prepared, directory)
            _emit(result)
            return 0 if result["status"] == "provisional_cohort" else 2
    except native.intake.IntakeGap as exc:
        if args.command == "_seed":
            _emit(
                {
                    "status": "admission_blocked",
                    "reason": exc.code,
                    "page": args.page,
                    "seed_index": args.seed_index,
                }
            )
        else:
            _emit(
                {
                    "status": "admission_blocked",
                    "reason": exc.code,
                    "cohort_pages": None,
                    **exc.details,
                }
            )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
