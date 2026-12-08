"""Compare the registered Cavalcade trace with exact per-revision provenance."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import cast

from tests.support.cavalcade_native_fight import view_evidence
from tools.performance_policy import canonical_digest, digest, git, object_value, read_object

from scripts.measure_cavalcade_full_game import (
    DRIVER,
    PLAYERS,
    ROOT,
    _completed_phases,
    _load_workload,
    _play,
    _require,
    _write,
)
from scripts.measure_order65 import _host_inventory
from warhammer40k_core.adapters.local_session import LocalGameSession
from warhammer40k_core.build_identity import verified_engine_build_identity
from warhammer40k_core.engine.event_log import JsonValue, canonical_json, validate_json_value
from warhammer40k_core.engine.phase import BattlePhase

SCHEMA = "cavalcade-exact-provenance-comparison-v1"
COMPARATOR = "scripts/compare_cavalcade_full_game.py"
AUDIT_FIELD = "runtime_content_audit"
ARM_NAMES = ("base", "head")
TIMEOUT_SECONDS = 3600


def _sha256(value: object) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError("Expected a lowercase SHA-256 pin.")
    return value


def _gameplay_lifecycle(value: object, expected_audit: str) -> dict[str, object]:
    lifecycle = dict(object_value(value))
    audit = object_value(lifecycle.pop(AUDIT_FIELD, None))
    _require(
        bool(audit) and canonical_digest(audit) == expected_audit,
        "Cavalcade runtime_content_audit differs from the exact revision's expected content.",
    )
    return lifecycle


def gameplay_evidence(
    checkpoint: dict[str, object],
    terminal: dict[str, object],
    *,
    expected_audit: str,
) -> dict[str, object]:
    """Authenticate the three explicit lifecycle copies; keep all other gameplay fields."""
    _sha256(expected_audit)
    lifecycle = object_value(checkpoint["lifecycle"])
    without_content_hash = {
        key: value for key, value in checkpoint.items() if key != "content_hash"
    }
    for field, payload in (
        ("lifecycle_hash", lifecycle),
        ("content_hash", without_content_hash),
    ):
        actual = digest(canonical_json(validate_json_value(payload)).encode("utf-8"))
        _require(checkpoint[field] == actual, f"Cavalcade checkpoint {field} drifted.")
    initial = object_value(checkpoint["initial_replay_lifecycle"])
    replay = object_value(checkpoint["replay_artifact"])
    _require(
        canonical_digest(initial) == canonical_digest(replay["initial_lifecycle"]),
        "Cavalcade replay origin differs from the checkpoint origin.",
    )
    # Integrity hashes above bind the full checkpoint, including provenance.
    # Only their two derived values are omitted from cross-revision equality.
    gameplay = {
        key: value
        for key, value in checkpoint.items()
        if key not in {"content_hash", "lifecycle_hash"}
    }
    gameplay["lifecycle"] = _gameplay_lifecycle(lifecycle, expected_audit)
    gameplay["initial_replay_lifecycle"] = _gameplay_lifecycle(initial, expected_audit)
    gameplay["replay_artifact"] = {
        **replay,
        "initial_lifecycle": _gameplay_lifecycle(replay["initial_lifecycle"], expected_audit),
    }
    return {"checkpoint": gameplay, "terminal": terminal}


def _first_difference(left: JsonValue, right: JsonValue, path: str) -> str | None:
    if type(left) is not type(right):
        return path
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            child_path = f"{path}.{key}"
            if key not in left or key not in right:
                return child_path
            difference = _first_difference(left[key], right[key], child_path)
            if difference is not None:
                return difference
        return None
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return f"{path}.length"
        for index, (before, after) in enumerate(zip(left, right, strict=True)):
            difference = _first_difference(before, after, f"{path}[{index}]")
            if difference is not None:
                return difference
        return None
    return None if canonical_digest(left) == canonical_digest(right) else path


def require_matching_gameplay(base: dict[str, object], head: dict[str, object]) -> str:
    left, right = canonical_digest(base), canonical_digest(head)
    if left != right:
        path = _first_difference(cast(JsonValue, base), cast(JsonValue, head), "gameplay")
        raise ValueError(f"Cavalcade terminal gameplay differs at {path}.")
    return left


def _terminal(session: LocalGameSession) -> dict[str, object]:
    state = session.lifecycle.state
    if state is None:
        raise ValueError("Cavalcade terminal evidence requires game state.")
    events = session.lifecycle.decision_controller.event_log.records
    return {
        "result": state.game_result_payload(),
        "decisions": session.decision_record_count(),
        "events": len(events),
        "last_event_type": events[-1].event_type,
        "last_event_payload": events[-1].payload,
        "phases": [list(phase) for phase in _completed_phases(events)],
        "viewers": {player: view_evidence(session, player) for player in PLAYERS},
    }


def _require_registered_terminal(
    workload: dict[str, object], checkpoint: dict[str, object], terminal: dict[str, object]
) -> None:
    expected = object_value(workload["expected"])
    rounds = expected["battle_rounds"]
    if type(rounds) is not int:
        raise ValueError("Cavalcade workload must specify an integer round count.")
    result = object_value(terminal["result"])
    _require(
        terminal["phases"]
        == [
            [round_id, player, phase.value]
            for round_id in range(1, rounds + 1)
            for player in PLAYERS
            for phase in BattlePhase
        ]
        and terminal["last_event_type"] == "game_completed"
        and canonical_digest(terminal["last_event_payload"]) == canonical_digest(result)
        and terminal["decisions"] == expected["decision_count"]
        and terminal["events"] == expected["event_count"]
        and result["final_scores"] == expected["final_scores"]
        and canonical_digest(result) == expected["game_result_sha256"],
        "Cavalcade terminal trace drifted from the registered workload.",
    )
    for name in ("decision_records", "event_log", "rng_state"):
        _require(checkpoint[f"{name}_hash"] == expected[f"{name}_sha256"], f"{name} drifted.")
    _require(
        canonical_digest(checkpoint["source_identity"])
        == object_value(workload["setup"])["source_identity_sha256"],
        "Cavalcade source identity drifted.",
    )
    viewers, pinned = object_value(terminal["viewers"]), object_value(expected["viewer_sha256"])
    _require(
        viewers.keys() == pinned.keys()
        and all(canonical_digest(viewers[player]) == pinned[player] for player in PLAYERS),
        "Cavalcade terminal viewer projection or event stream drifted.",
    )


def _revision(root: Path) -> str:
    _require(
        not git(root, "status", "--porcelain"), "Cavalcade requires a clean revision checkout."
    )
    return git(root, "rev-parse", "HEAD").decode().strip()


def _capture(output: Path, revision: str, expected_audit: str) -> None:
    _require(_revision(ROOT) == revision, "Cavalcade capture revision drifted.")
    fixture, workload = _load_workload()
    started = time.monotonic()
    session = _play(workload)
    elapsed = time.monotonic() - started
    checkpoint = object_value(session.to_persistence_payload())
    terminal = _terminal(session)
    _write(output / "checkpoint.json", checkpoint)
    _write(output / "terminal.json", terminal)
    _require(_revision(ROOT) == revision, "Cavalcade revision changed during capture.")
    # Retain raw evidence even if a later provenance, equality or replay check rejects it.
    gameplay_evidence(checkpoint, terminal, expected_audit=expected_audit)
    cpu, memory = _host_inventory()
    _write(
        output / "sample.json",
        {
            "revision": revision,
            "runtime_build_id": verified_engine_build_identity().build_id,
            "fixture_sha256": digest((ROOT / fixture).read_bytes()),
            "workload_sha256": digest((ROOT / DRIVER).read_bytes()),
            "comparator_sha256": digest(Path(__file__).read_bytes()),
            "lock_sha256": digest((ROOT / "uv.lock").read_bytes()),
            "seconds": elapsed,
            "host": {
                "cpu": cpu,
                "logical_cpus": os.cpu_count(),
                "memory_bytes": memory,
                "platform": platform.platform(),
                "python": platform.python_version(),
                "role": "provisional",
            },
        },
    )


def _verify(output: Path, revision: str, expected_audit: str) -> None:
    _require(_revision(ROOT) == revision, "Cavalcade verification revision drifted.")
    _, workload = _load_workload()
    sample = read_object(output / "sample.json")
    _require(
        sample["revision"] == revision
        and sample["runtime_build_id"] == verified_engine_build_identity().build_id
        and sample["comparator_sha256"] == digest(Path(__file__).read_bytes()),
        "Cavalcade verification inputs differ from capture inputs.",
    )
    checkpoint = read_object(output / "checkpoint.json")
    terminal = read_object(output / "terminal.json")
    gameplay = gameplay_evidence(checkpoint, terminal, expected_audit=expected_audit)
    _require_registered_terminal(workload, checkpoint, terminal)
    # The public persistence owner verifies the full integrity envelope and
    # natively replays every decision to the exact, unprojected lifecycle.
    restored = LocalGameSession.from_persistence_payload(validate_json_value(checkpoint))
    _require(
        canonical_digest(restored.to_persistence_payload()) == canonical_digest(checkpoint)
        and canonical_digest(_terminal(restored)) == canonical_digest(terminal),
        "Cavalcade native restore/replay or the terminal viewer evidence drifted.",
    )
    _require(_revision(ROOT) == revision, "Cavalcade revision changed during verification.")
    _write(
        output / "verification.json",
        {
            "schema": SCHEMA,
            "revision": revision,
            "runtime_content_audit_sha256": expected_audit,
            "full_checkpoint_sha256": digest((output / "checkpoint.json").read_bytes()),
            "lifecycle_sha256": checkpoint["lifecycle_hash"],
            "gameplay_sha256": canonical_digest(gameplay),
            "native_restore_and_replay_exact": True,
        },
    )


def _run_arm(root: Path, mode: str, output: Path, revision: str, audit: str) -> None:
    with (output / f"{mode}.log").open("xb") as log:
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                mode,
                str(output),
                revision,
                audit,
            ],
            cwd=root,
            env={**os.environ, "PYTHONPATH": os.pathsep.join((str(root / "src"), str(root)))},
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )


def _measure(roots: dict[str, Path], pins: dict[str, str], output: Path) -> None:
    revisions = {side: _revision(root) for side, root in roots.items()}
    _require(revisions["base"] != revisions["head"], "Cavalcade comparison needs two revisions.")
    git(roots["head"], "merge-base", "--is-ancestor", revisions["base"], revisions["head"])
    fixture, _ = _load_workload()
    for name in (DRIVER, fixture, "uv.lock"):
        _require(
            (roots["base"] / name).read_bytes() == (roots["head"] / name).read_bytes(),
            f"Cavalcade comparison input differs at {name}.",
        )
    output.mkdir()
    _write(
        output / "expected-arms.json",
        {
            side: {"revision": revisions[side], "runtime_content_audit_sha256": pins[side]}
            for side in ARM_NAMES
        },
    )
    gameplay: dict[str, dict[str, object]] = {}
    for side in ARM_NAMES:
        destination = output / side
        destination.mkdir()
        print(f"Capturing Cavalcade {side} at {revisions[side]}", flush=True)
        _run_arm(roots[side], "capture", destination, revisions[side], pins[side])
        gameplay[side] = gameplay_evidence(
            read_object(destination / "checkpoint.json"),
            read_object(destination / "terminal.json"),
            expected_audit=pins[side],
        )
    gameplay_digest = require_matching_gameplay(gameplay["base"], gameplay["head"])
    for side in ARM_NAMES:
        print(f"Verifying exact Cavalcade restore/replay for {side}", flush=True)
        _run_arm(roots[side], "verify", output / side, revisions[side], pins[side])
    _write(
        output / "terminal-comparison.json",
        {
            "schema": SCHEMA,
            "gameplay_sha256": gameplay_digest,
            **{side: read_object(output / side / "verification.json") for side in ARM_NAMES},
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    measure = commands.add_parser("measure", help="Capture and compare two clean revisions.")
    for side in ARM_NAMES:
        measure.add_argument(f"--{side}-root", required=True, type=Path)
        measure.add_argument(f"--{side}-audit-sha256", required=True, type=_sha256)
    measure.add_argument("--output", required=True, type=Path)
    for mode in ("capture", "verify"):
        arm = commands.add_parser(mode, help="Run the corresponding native per-revision process.")
        arm.add_argument("output", type=Path)
        arm.add_argument("revision")
        arm.add_argument("audit", type=_sha256)
    args = parser.parse_args()
    if args.mode == "measure":
        _measure(
            {"base": args.base_root.resolve(), "head": args.head_root.resolve()},
            {"base": args.base_audit_sha256, "head": args.head_audit_sha256},
            args.output.resolve(),
        )
    elif args.mode == "capture":
        _capture(args.output, args.revision, args.audit)
    else:
        _verify(args.output, args.revision, args.audit)


if __name__ == "__main__":
    main()
