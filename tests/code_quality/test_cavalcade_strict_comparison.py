from __future__ import annotations

# pyright: reportPrivateUsage=false
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest
from scripts.compare_cavalcade_full_game import gameplay_evidence, require_matching_gameplay
from tools.performance_policy import canonical_digest, object_value

from warhammer40k_core.engine.event_log import JsonValue, canonical_json


def test_strict_policy_preserves_the_retained_predecessor_and_rejects_drift() -> None:
    from tools.performance_cavalcade_comparison import strict_comparison_policy_predecessor

    root = Path(__file__).resolve().parents[2]
    raw = (root / "tools/performance_policy.py").read_bytes()
    retained = strict_comparison_policy_predecessor(raw)
    assert sha256(retained).hexdigest() == (
        "2423f8e097d903b1c0b79561b3ec3b8c1b43759923f1d4f22388e6be1191083d"
    )
    assert strict_comparison_policy_predecessor(retained) == retained
    with pytest.raises(ValueError, match="policy successor drifted"):
        strict_comparison_policy_predecessor(raw + b"# unreviewed policy change\\n")


def _arm(audit: dict[str, JsonValue]) -> tuple[dict[str, object], dict[str, object]]:
    lifecycle: dict[str, object] = {
        "runtime_content_audit": audit,
        "state": {"battle_round": 5, "effects": {"runtime_content_audit": ["gameplay-field"]}},
    }
    origin: dict[str, object] = {"runtime_content_audit": audit, "state": {"battle_round": 0}}
    checkpoint: dict[str, object] = {
        "lifecycle": lifecycle,
        "initial_replay_lifecycle": origin,
        "replay_artifact": {
            "initial_lifecycle": dict(origin),
            "decision_records": [{"id": "decision-1", "result": "accept"}],
            "event_records": [{"id": "event-1", "damage": 1}],
        },
        "rng_state": {"state": 0},
    }
    terminal: dict[str, object] = {
        "result": {"score": [0, 8]},
        "viewers": {
            "player-a": {"view": {"units": ["unit-a"]}, "events": [{"id": "event-1"}]},
            "player-b": {"view": {"units": ["unit-b"]}, "events": [{"id": "event-1"}]},
        },
    }
    _seal(checkpoint)
    return checkpoint, terminal


def _seal(checkpoint: dict[str, object]) -> None:
    checkpoint["lifecycle_hash"] = sha256(
        canonical_json(checkpoint["lifecycle"]).encode()
    ).hexdigest()
    checkpoint.pop("content_hash", None)
    checkpoint["content_hash"] = sha256(canonical_json(checkpoint).encode()).hexdigest()


def _audit(package: str) -> dict[str, JsonValue]:
    return {"packages": [package]}


def _replace(root: dict[str, object], path: str, value: object) -> None:
    owner: object = root
    *parts, field = path.split(".")
    for part in parts:
        owner = (
            cast(list[object], owner)[int(part)] if part.isdecimal() else object_value(owner)[part]
        )
    object_value(owner)[field] = value


def test_registered_gameplay_allows_exact_per_arm_provenance() -> None:
    before, after = _audit("old"), _audit("new")
    left, right = _arm(before), _arm(after)
    assert left[0]["content_hash"] != right[0]["content_hash"]
    assert require_matching_gameplay(
        gameplay_evidence(*left, expected_audit=canonical_digest(before)),
        gameplay_evidence(*right, expected_audit=canonical_digest(after)),
    )


@pytest.mark.parametrize(
    "path",
    [
        "lifecycle.runtime_content_audit",
        "initial_replay_lifecycle.runtime_content_audit",
        "replay_artifact.initial_lifecycle.runtime_content_audit",
    ],
)
def test_registered_gameplay_rejects_unexpected_provenance(path: str) -> None:
    audit = _audit("known")
    checkpoint, terminal = _arm(audit)
    _replace(checkpoint, path, {"packages": ["unknown"]})
    _seal(checkpoint)
    with pytest.raises(ValueError, match=r"runtime_content_audit differs|replay origin differs"):
        gameplay_evidence(checkpoint, terminal, expected_audit=canonical_digest(audit))


@pytest.mark.parametrize(
    ("container", "path", "value", "match"),
    [
        ("checkpoint", "lifecycle.state.battle_round", 4, r"lifecycle.state.battle_round"),
        (
            "checkpoint",
            "lifecycle.state.effects.runtime_content_audit",
            ["substantive"],
            r"state.effects.runtime_content_audit",
        ),
        (
            "checkpoint",
            "replay_artifact.decision_records.0.result",
            "decline",
            r"decision_records\[0\].result",
        ),
        ("checkpoint", "replay_artifact.event_records.0.damage", 2, r"event_records\[0\].damage"),
        ("checkpoint", "rng_state.state", 1, r"rng_state.state"),
        ("terminal", "result.score", [8, 0], r"terminal.result.score"),
        ("terminal", "viewers.player-a.view.units", ["other"], r"player-a.view.units"),
        ("terminal", "viewers.player-b.events.0.id", "event-2", r"player-b.events\[0\].id"),
    ],
)
def test_registered_gameplay_rejects_nonprovenance_drift(
    container: str, path: str, value: object, match: str
) -> None:
    before, after = _audit("old"), _audit("new")
    unchanged = gameplay_evidence(*_arm(before), expected_audit=canonical_digest(before))
    checkpoint, terminal = _arm(after)
    _replace({"checkpoint": checkpoint, "terminal": terminal}, f"{container}.{path}", value)
    _seal(checkpoint)
    changed = gameplay_evidence(checkpoint, terminal, expected_audit=canonical_digest(after))
    with pytest.raises(ValueError, match=match):
        require_matching_gameplay(unchanged, changed)


def test_registered_gameplay_requires_the_unprojected_checkpoint_hash() -> None:
    audit = _audit("known")
    checkpoint, terminal = _arm(audit)
    _replace(checkpoint, "lifecycle.state.battle_round", 4)
    with pytest.raises(ValueError, match="checkpoint lifecycle_hash drifted"):
        gameplay_evidence(checkpoint, terminal, expected_audit=canonical_digest(audit))


def _receipt(base: str, head: str, comparator: str) -> dict[str, object]:
    from tools.performance_cavalcade_comparison import SCHEMA

    report: dict[str, object] = {}
    for side, revision, audit in (("base", base, "b" * 64), ("head", head, "c" * 64)):
        pin = {"revision": revision, "runtime_content_audit_sha256": audit}
        report[side] = {
            "terminal_comparison": {
                "comparator_sha256": comparator,
                "expected": pin,
                "verified": {
                    **pin,
                    "schema": SCHEMA,
                    "full_checkpoint_sha256": "d" * 64,
                    "lifecycle_sha256": "e" * 64,
                    "gameplay_sha256": "a" * 64,
                    "native_restore_and_replay_exact": True,
                },
            },
            "completed": True,
        }
    return report


def test_policy_reuses_legacy_budget_only_after_registered_proof(tmp_path: Path) -> None:
    import json

    from tools.performance_cavalcade_comparison import (
        COMPARATOR,
        FAMILY,
        REGISTRATION,
        budget_report,
    )
    from tools.performance_policy import MAP, digest, git

    def commit(label: str) -> str:
        git(tmp_path, "add", ".")
        git(
            tmp_path,
            "-c",
            "user.name=Cavalcade Test",
            "-c",
            "user.email=fixture@example.test",
            "commit",
            "--quiet",
            "-m",
            label,
        )
        return git(tmp_path, "rev-parse", "HEAD").decode().strip()

    git(tmp_path, "init", "--quiet")
    map_path = tmp_path / MAP
    map_path.parent.mkdir(parents=True)
    map_path.write_text(json.dumps({"families": {}}), encoding="utf-8")
    legacy_base = commit("Legacy registration")
    comparator = tmp_path / COMPARATOR
    comparator.parent.mkdir()
    comparator.write_bytes(b"# exact comparator\n")
    spec: dict[str, object] = {
        "terminal_comparison": REGISTRATION,
        "registered_full_game_fixture": "scripts/fixtures/cavalcade_full_game_v1.json",
        "driver": "scripts/measure_cavalcade_full_game.py",
        "workload_id": "cavalcade-v995-setup-to-complete-v1",
    }
    map_path.write_text(json.dumps({"families": {FAMILY: spec}}), encoding="utf-8")
    base = commit("Register comparator")
    runtime = tmp_path / "src" / "runtime.py"
    runtime.parent.mkdir()
    runtime.write_bytes(b"# measured runtime\n")
    head = commit("Measured runtime")

    report = _receipt(base, head, digest(comparator.read_bytes()))
    legacy: dict[str, object] = {"base": {"completed": True}, "head": {"completed": True}}
    assert budget_report(tmp_path, legacy, base=legacy_base, specification=spec) == legacy
    assert budget_report(tmp_path, report, base=base, specification=spec) == legacy
    with pytest.raises(ValueError, match="registered on the comparison base"):
        budget_report(tmp_path, report, base=legacy_base, specification=spec)
    with pytest.raises(ValueError, match="terminal proof is required"):
        budget_report(tmp_path, legacy, base=base, specification=spec)

    with pytest.raises(ValueError, match="registered Cavalcade workload changed"):
        budget_report(tmp_path, report, base=base, specification={**spec, "driver": None})

    drifted = _receipt(base, head, digest(comparator.read_bytes()))
    arm = object_value(object_value(drifted["head"])["terminal_comparison"])
    object_value(arm["verified"])["gameplay_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="matching gameplay on exact revisions"):
        budget_report(tmp_path, drifted, base=base, specification=spec)

    (runtime.parent / "unexpected.py").write_bytes(b"# unmeasured input\n")
    with pytest.raises(ValueError, match="predates measurement input changes"):
        budget_report(tmp_path, report, base=base, specification=spec)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("runtime_content_audit_sha256", "f" * 64),
        ("native_restore_and_replay_exact", False),
        ("revision", "f" * 40),
    ],
)
def test_policy_rejects_invalid_terminal_proof(field: str, value: object) -> None:
    from tools.performance_cavalcade_comparison import _terminal_proof

    base, head, tool_digest = "1" * 40, "2" * 40, "3" * 64
    report = _receipt(base, head, tool_digest)
    proof = object_value(object_value(report["head"])["terminal_comparison"])
    assert _terminal_proof(proof, tool_digest) == (head, "a" * 64)
    object_value(proof["verified"])[field] = value
    with pytest.raises(ValueError, match="terminal evidence disagrees"):
        _terminal_proof(proof, tool_digest)
