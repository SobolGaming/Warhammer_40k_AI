"""Compare the registered Cavalcade trace with exact per-revision provenance."""

# pyright: reportPrivateUsage=false
from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tests.support.cavalcade_native_fight import view_evidence
from tools.performance_cavalcade_comparison import (
    COMPARATOR,
    COMPARATOR_POLICY,
    FAMILY,
    REGISTRATION,
    SCHEMA,
    require_ordered_registry_extension,
    workload_hook_ids,
)
from tools.performance_policy import MAP, canonical_digest, digest, git, object_value, read_object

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
from warhammer40k_core.engine.faction_content.unit_move_completed import (
    move_completion_rule_registry,
)
from warhammer40k_core.engine.phase import BattlePhase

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


@dataclass(frozen=True, slots=True)
class NativeMoves:
    """Independent native sources and ordered trigger observations for this game."""

    bindings: tuple[tuple[str, str], ...]
    observations: tuple[str, ...]

    @property
    def hook_ids(self) -> tuple[str, ...]:
        return tuple(hook for hook, _ in self.bindings)


def _native_moves(
    session: LocalGameSession, workload: dict[str, object], checkpoint: dict[str, object]
) -> NativeMoves:
    state = session.lifecycle.state
    if state is None:
        raise ValueError("Cavalcade hook evidence requires game state.")
    registry = move_completion_rule_registry(tuple(state.army_definitions))
    moves = NativeMoves(
        tuple((binding.hook_id, binding.source_rule_id) for binding in registry.bindings),
        tuple(
            event.history_token()
            for event in session.lifecycle.decision_controller.event_log.records
            if event.event_type == "move_rule_candidates_observed"
        ),
    )
    workload_hook_ids(
        list(moves.hook_ids),
        expected=object_value(workload["expected"]),
        raw_event_hash=checkpoint["event_log_hash"],
    )
    return moves


def _payload_hash(value: object) -> str:
    return digest(canonical_json(value).encode("utf-8"))


def _gameplay_events(value: object, moves: NativeMoves, *, prefix: bool = False) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("Cavalcade checkpoint event records must be a list.")
    events = cast(list[object], value)
    observed: list[str] = []
    for entry in events:
        event = object_value(entry)
        if event.get("event_type") != "move_rule_candidates_observed":
            continue
        payload = object_value(event["payload"])
        participants = payload.get("participants")
        if payload.keys() != {
            "game_id",
            "trigger_event_id",
            "hook_ids",
            "participants",
        } or not isinstance(participants, list):
            raise ValueError("Cavalcade move-rule observation schema differs.")
        # Purge the Foe has no contextual marker providers. Match the production
        # registry in binding order, never participant order or a supplied subset.
        sources: set[str] = set()
        for participant in cast(list[object], participants):
            source = object_value(participant).get("source_rule_id")
            if not isinstance(source, str) or source not in {s for _, s in moves.bindings}:
                raise ValueError("Cavalcade move participant has no native source.")
            sources.add(source)
        _require(
            payload["hook_ids"] == [hook for hook, s in moves.bindings if s in sources],
            "Cavalcade move-rule observation differs from its native participating registry.",
        )
        observed.append(canonical_json(entry))
    expected = moves.observations[: len(observed)] if prefix else moves.observations
    _require(tuple(observed) == expected, "Cavalcade move observations differ from native replay.")
    return events


def _gameplay_lifecycle(
    value: object, expected_audit: str, moves: NativeMoves, *, prefix: bool = False
) -> dict[str, object]:
    lifecycle = dict(object_value(value))
    audit = object_value(lifecycle.pop(AUDIT_FIELD, None))
    _require(
        canonical_digest(audit) == expected_audit,
        "Cavalcade runtime_content_audit differs from the exact revision's expected content.",
    )
    _require(
        audit["move_completion_rule_hook_ids"] == list(moves.hook_ids),
        "Cavalcade runtime audit differs from its native ordered move-rule registry.",
    )
    decisions = object_value(lifecycle["decisions"])
    lifecycle["decisions"] = {
        **decisions,
        "event_log": _gameplay_events(decisions["event_log"], moves, prefix=prefix),
    }
    return lifecycle


def gameplay_evidence(
    checkpoint: dict[str, object],
    terminal: dict[str, object],
    *,
    expected_audit: str,
    moves: NativeMoves,
) -> dict[str, object]:
    """Authenticate raw checkpoint hashes and project only approved provenance."""
    _sha256(expected_audit)
    lifecycle = object_value(checkpoint["lifecycle"])
    event_log = object_value(lifecycle["decisions"])["event_log"]
    without_content_hash = {
        key: value for key, value in checkpoint.items() if key != "content_hash"
    }
    for field, payload in (
        ("lifecycle_hash", lifecycle),
        ("content_hash", without_content_hash),
        ("event_log_hash", event_log),
    ):
        _require(
            checkpoint[field] == _payload_hash(payload), f"Cavalcade checkpoint {field} drifted."
        )
    initial = object_value(checkpoint["initial_replay_lifecycle"])
    replay = object_value(checkpoint["replay_artifact"])
    _require(
        canonical_digest(initial) == canonical_digest(replay["initial_lifecycle"]),
        "Cavalcade replay origin differs from the checkpoint origin.",
    )
    # Native replay retains the independently checked raw hashes and events.
    # Cross-revision equality includes the exact event records, including empty observations.
    gameplay = {
        key: value
        for key, value in checkpoint.items()
        if key not in {"content_hash", "lifecycle_hash", "event_log_hash"}
    }
    current = _gameplay_lifecycle(lifecycle, expected_audit, moves)
    if "psychic_modifier_history_origin" in current:
        current["psychic_modifier_history_origin"] = _gameplay_lifecycle(
            current["psychic_modifier_history_origin"], expected_audit, moves, prefix=True
        )
    initial_gameplay = _gameplay_lifecycle(initial, expected_audit, moves, prefix=True)
    gameplay["lifecycle"] = current
    gameplay["initial_replay_lifecycle"] = initial_gameplay
    gameplay["replay_artifact"] = {
        **replay,
        "initial_lifecycle": initial_gameplay,
        "event_records": _gameplay_events(replay["event_records"], moves),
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
    workload: dict[str, object],
    checkpoint: dict[str, object],
    terminal: dict[str, object],
    *,
    side: str,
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
    # Anchor the comparison in the immutable fixture's full raw base history.
    # The head's raw event hash is enforced by its checkpoint and native replay.
    names = (
        ("decision_records", "rng_state", "event_log")
        if side == "base"
        else ("decision_records", "rng_state")
    )
    for name in names:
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
    moves = _native_moves(session, workload, checkpoint)
    gameplay = gameplay_evidence(checkpoint, terminal, expected_audit=expected_audit, moves=moves)
    cpu, memory = _host_inventory()
    _write(
        output / "sample.json",
        {
            "revision": revision,
            "runtime_build_id": verified_engine_build_identity().build_id,
            "fixture_sha256": digest((ROOT / fixture).read_bytes()),
            "workload_sha256": digest((ROOT / DRIVER).read_bytes()),
            "comparator_sha256": digest(Path(__file__).read_bytes()),
            "gameplay_sha256": canonical_digest(gameplay),
            "move_rule_hook_ids": list(moves.hook_ids),
            "lock_sha256": digest((ROOT / "uv.lock").read_bytes()),
            "raw_event_log_sha256": checkpoint["event_log_hash"],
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


def verify_checkpoint(
    checkpoint: dict[str, object],
    terminal: dict[str, object],
    workload: dict[str, object],
    *,
    expected_audit: str,
    side: str,
) -> dict[str, object]:
    """Verify saved evidence with the exact revision's native session and registry."""
    restored = LocalGameSession.from_persistence_payload(validate_json_value(checkpoint))
    moves = _native_moves(restored, workload, checkpoint)
    gameplay = gameplay_evidence(checkpoint, terminal, expected_audit=expected_audit, moves=moves)
    _require_registered_terminal(workload, checkpoint, terminal, side=side)
    _require(
        canonical_digest(restored.to_persistence_payload()) == canonical_digest(checkpoint)
        and canonical_digest(_terminal(restored)) == canonical_digest(terminal),
        "Cavalcade native restore/replay or the terminal viewer evidence drifted.",
    )
    return {
        "gameplay_sha256": canonical_digest(gameplay),
        "move_rule_hook_ids": list(moves.hook_ids),
        "raw_event_log_sha256": checkpoint["event_log_hash"],
        "native_restore_and_replay_exact": True,
    }


def _verify(output: Path, revision: str, expected_audit: str, side: str) -> None:
    _require(_revision(ROOT) == revision, "Cavalcade verification revision drifted.")
    fixture, workload = _load_workload()
    sample = read_object(output / "sample.json")
    _require(
        sample["revision"] == revision
        and sample["runtime_build_id"] == verified_engine_build_identity().build_id
        and sample["comparator_sha256"] == digest(Path(__file__).read_bytes())
        and sample["fixture_sha256"] == digest((ROOT / fixture).read_bytes())
        and sample["workload_sha256"] == digest((ROOT / DRIVER).read_bytes())
        and sample["lock_sha256"] == digest((ROOT / "uv.lock").read_bytes()),
        "Cavalcade verification inputs differ from capture inputs.",
    )
    checkpoint_path = output / "checkpoint.json"
    checkpoint = read_object(checkpoint_path)
    terminal = read_object(output / "terminal.json")
    verified = verify_checkpoint(
        checkpoint, terminal, workload, expected_audit=expected_audit, side=side
    )
    _require(
        all(
            verified[key] == sample[key]
            for key in ("gameplay_sha256", "move_rule_hook_ids", "raw_event_log_sha256")
        ),
        "Cavalcade verified gameplay or registry differs from the capture.",
    )
    _require(_revision(ROOT) == revision, "Cavalcade revision changed during verification.")
    _write(
        output / "verification.json",
        {
            "schema": SCHEMA,
            "revision": revision,
            "runtime_content_audit_sha256": expected_audit,
            "full_checkpoint_sha256": digest(checkpoint_path.read_bytes()),
            "lifecycle_sha256": checkpoint["lifecycle_hash"],
            **verified,
        },
    )


def _run_arm(root: Path, mode: str, output: Path, revision: str, audit: str, *, side: str) -> None:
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
                *(("--side", side) if mode == "verify" else ()),
            ],
            cwd=root,
            env={**os.environ, "PYTHONPATH": os.pathsep.join((str(root / "src"), str(root)))},
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=TIMEOUT_SECONDS,
            check=True,
        )


def require_matching_arms(
    before: dict[str, object], after: dict[str, object], expected: dict[str, object]
) -> str:
    require_ordered_registry_extension(
        workload_hook_ids(
            before["move_rule_hook_ids"],
            expected=expected,
            raw_event_hash=before["raw_event_log_sha256"],
        ),
        workload_hook_ids(
            after["move_rule_hook_ids"],
            expected=expected,
            raw_event_hash=after["raw_event_log_sha256"],
        ),
    )
    gameplay_digest = _sha256(before["gameplay_sha256"])
    _require(
        gameplay_digest == after["gameplay_sha256"],
        "Cavalcade terminal gameplay differs outside approved registry and audit provenance.",
    )
    return gameplay_digest


def _measure(roots: dict[str, Path], pins: dict[str, str], output: Path) -> None:
    revisions = {side: _revision(root) for side, root in roots.items()}
    _require(revisions["base"] != revisions["head"], "Cavalcade comparison needs two revisions.")
    git(roots["head"], "merge-base", "--is-ancestor", revisions["base"], revisions["head"])
    fixture, workload = _load_workload()
    comparator = Path(__file__).read_bytes()
    for root in roots.values():
        families = object_value(read_object(root / MAP)["families"])
        _require(
            object_value(families[FAMILY]).get("terminal_comparison") == REGISTRATION
            and (root / COMPARATOR).read_bytes() == comparator,
            "Both Cavalcade revisions must register these exact comparator bytes.",
        )
    for name in (DRIVER, COMPARATOR_POLICY, fixture, "uv.lock"):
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
    for side in ARM_NAMES:
        destination = output / side
        destination.mkdir()
        print(f"Capturing Cavalcade {side} at {revisions[side]}", flush=True)
        _run_arm(roots[side], "capture", destination, revisions[side], pins[side], side=side)
    before, after = (read_object(output / side / "sample.json") for side in ARM_NAMES)
    expected = object_value(workload["expected"])
    require_matching_arms(before, after, expected)
    verified: dict[str, dict[str, object]] = {}
    for side in ARM_NAMES:
        print(f"Verifying exact Cavalcade restore/replay for {side}", flush=True)
        _run_arm(roots[side], "verify", output / side, revisions[side], pins[side], side=side)
        verified[side] = read_object(output / side / "verification.json")
    gameplay_digest = require_matching_arms(verified["base"], verified["head"], expected)
    _write(
        output / "terminal-comparison.json",
        {"schema": SCHEMA, "gameplay_sha256": gameplay_digest, **verified},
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
        if mode == "verify":
            arm.add_argument("--side", choices=ARM_NAMES, required=True)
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
        _verify(args.output, args.revision, args.audit, args.side)


if __name__ == "__main__":
    main()
