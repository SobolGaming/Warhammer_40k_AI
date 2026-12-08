from __future__ import annotations

# pyright: reportPrivateUsage=false
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest
from scripts.compare_cavalcade_full_game import gameplay_evidence, require_matching_gameplay
from tools.performance_cavalcade_comparison import require_ordered_registry_extension
from tools.performance_policy import canonical_digest, object_value

from warhammer40k_core.engine.event_log import JsonValue, canonical_json


def test_history_loads_original_policy_blob_without_using_live_validator_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tools import performance_policy
    from tools.performance_paid_fall_back import (
        _RETAINED_POLICY_BLOB,
        paid_fall_back_policy_predecessor,
    )

    root = Path(__file__).resolve().parents[2]
    git = performance_policy.git
    historical = git(root, "cat-file", "blob", _RETAINED_POLICY_BLOB)
    committed = git(root, "show", "HEAD:tools/performance_policy.py")
    retained_after = sha256(historical).hexdigest()
    assert retained_after == "2423f8e097d903b1c0b79561b3ec3b8c1b43759923f1d4f22388e6be1191083d"
    original_predecessor = paid_fall_back_policy_predecessor(historical)
    assert paid_fall_back_policy_predecessor(committed) == original_predecessor
    with pytest.raises(ValueError, match="policy successor drifted"):
        paid_fall_back_policy_predecessor(committed + b"# uncommitted drift\n")

    future_committed = committed + b"# later reviewed policy change\n"

    def retained_input(checkout: Path, *args: str) -> bytes:
        if args == ("show", "HEAD:tools/performance_policy.py"):
            return future_committed
        return git(checkout, *args)

    monkeypatch.setattr(performance_policy, "git", retained_input)
    assert paid_fall_back_policy_predecessor(future_committed) == original_predecessor

    def substituted_blob(checkout: Path, *args: str) -> bytes:
        if args == ("cat-file", "blob", _RETAINED_POLICY_BLOB):
            return historical + b"# substitute must fail authentication\n"
        return retained_input(checkout, *args)

    monkeypatch.setattr(performance_policy, "git", substituted_blob)
    with pytest.raises(ValueError, match="policy successor drifted"):
        paid_fall_back_policy_predecessor(future_committed)


HOOKS = ("move-a", "move-b")


def _arm(audit: dict[str, JsonValue]) -> tuple[dict[str, object], dict[str, object]]:
    lifecycle: dict[str, object] = {
        "runtime_content_audit": audit,
        "decisions": {"event_log": []},
        "state": {"battle_round": 5, "effects": {"runtime_content_audit": ["gameplay-field"]}},
    }
    origin: dict[str, object] = {
        "runtime_content_audit": audit,
        "decisions": {"event_log": []},
        "state": {"battle_round": 0},
    }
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
    checkpoint["event_log_hash"] = sha256(
        canonical_json(
            object_value(object_value(checkpoint["lifecycle"])["decisions"])["event_log"]
        ).encode()
    ).hexdigest()
    checkpoint.pop("content_hash", None)
    checkpoint["content_hash"] = sha256(canonical_json(checkpoint).encode()).hexdigest()


def _audit(package: str, hooks: tuple[str, ...] = HOOKS) -> dict[str, JsonValue]:
    return {"packages": [package], "move_completion_rule_hook_ids": list(hooks)}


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
        gameplay_evidence(*left, expected_audit=canonical_digest(before), hook_ids=HOOKS),
        gameplay_evidence(*right, expected_audit=canonical_digest(after), hook_ids=HOOKS),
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
        gameplay_evidence(
            checkpoint, terminal, expected_audit=canonical_digest(audit), hook_ids=HOOKS
        )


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
    unchanged = gameplay_evidence(
        *_arm(before), expected_audit=canonical_digest(before), hook_ids=HOOKS
    )
    checkpoint, terminal = _arm(after)
    _replace({"checkpoint": checkpoint, "terminal": terminal}, f"{container}.{path}", value)
    _seal(checkpoint)
    changed = gameplay_evidence(
        checkpoint, terminal, expected_audit=canonical_digest(after), hook_ids=HOOKS
    )
    with pytest.raises(ValueError, match=match):
        require_matching_gameplay(unchanged, changed)


def test_registered_gameplay_requires_the_unprojected_checkpoint_hash() -> None:
    audit = _audit("known")
    checkpoint, terminal = _arm(audit)
    _replace(checkpoint, "lifecycle.state.battle_round", 4)
    with pytest.raises(ValueError, match="checkpoint lifecycle_hash drifted"):
        gameplay_evidence(
            checkpoint, terminal, expected_audit=canonical_digest(audit), hook_ids=HOOKS
        )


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
                    "raw_event_log_sha256": "f" * 64,
                    "move_rule_hook_ids": list(HOOKS),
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
        COMPARATOR_POLICY,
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
    comparator.write_bytes(b"# exact comparator\\n")
    policy = tmp_path / COMPARATOR_POLICY
    policy.parent.mkdir()
    policy.write_bytes(b"# exact comparator policy\\n")
    fixture = tmp_path / "scripts/fixtures/cavalcade_full_game_v1.json"
    fixture.parent.mkdir()
    fixture.write_text(json.dumps({"expected": {"event_log_sha256": "f" * 64}}), encoding="utf-8")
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

    before = object_value(object_value(report["base"])["terminal_comparison"])
    object_value(before["verified"])["raw_event_log_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="base event hash differs"):
        budget_report(tmp_path, report, base=base, specification=spec)
    object_value(before["verified"])["raw_event_log_sha256"] = "f" * 64

    policy.write_bytes(b"# changed comparator policy\\n")
    with pytest.raises(ValueError, match="comparator differs"):
        budget_report(tmp_path, report, base=base, specification=spec)
    policy.write_bytes(b"# exact comparator policy\\n")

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
    assert _terminal_proof(proof, tool_digest) == (head, "a" * 64, HOOKS, "f" * 64)
    object_value(proof["verified"])[field] = value
    with pytest.raises(ValueError, match="terminal evidence disagrees"):
        _terminal_proof(proof, tool_digest)


def _observed_arm(
    hooks: tuple[str, ...], *, participants: list[object] | None = None
) -> tuple[dict[str, JsonValue], dict[str, object], dict[str, object]]:
    audit = _audit("known", hooks)
    checkpoint, terminal = _arm(audit)
    entry: dict[str, object] = {
        "event_id": "event-3",
        "event_type": "move_rule_candidates_observed",
        "payload": {
            "game_id": "game-1",
            "trigger_event_id": "event-1",
            "participants": [] if participants is None else participants,
            "hook_ids": list(hooks),
        },
    }
    _replace(checkpoint, "lifecycle.decisions.event_log", [entry])
    _replace(checkpoint, "replay_artifact.event_records", [entry])
    _replace(
        checkpoint,
        "lifecycle.psychic_modifier_history_origin",
        {"runtime_content_audit": audit, "decisions": {"event_log": [entry]}, "state": {"hp": 2}},
    )
    _seal(checkpoint)
    return audit, checkpoint, terminal


def _observed_gameplay(
    arm: tuple[dict[str, JsonValue], dict[str, object], dict[str, object]], hooks: tuple[str, ...]
) -> dict[str, object]:
    audit, checkpoint, terminal = arm
    return gameplay_evidence(
        checkpoint, terminal, expected_audit=canonical_digest(audit), hook_ids=hooks
    )


def test_empty_observations_allow_only_verified_appended_registry_members() -> None:
    new_hooks = ("move-a", "new-hook", "move-b")
    base, head = _observed_arm(HOOKS), _observed_arm(new_hooks)
    require_ordered_registry_extension(HOOKS, new_hooks)
    assert base[1]["event_log_hash"] != head[1]["event_log_hash"]
    unprojected = canonical_digest(head[1])
    assert require_matching_gameplay(
        _observed_gameplay(base, HOOKS), _observed_gameplay(head, new_hooks)
    )
    assert canonical_digest(head[1]) == unprojected


@pytest.mark.parametrize("hooks", [[], ["move-a"], ["move-a", "renamed"], ["move-b", "move-a"]])
def test_empty_observation_rejects_tampered_ordered_registry(hooks: list[str]) -> None:
    arm = _observed_arm(HOOKS)
    _replace(arm[1], "replay_artifact.event_records.0.payload.hook_ids", hooks)
    _seal(arm[1])
    with pytest.raises(ValueError, match="registry"):
        _observed_gameplay(arm, HOOKS)


@pytest.mark.parametrize("hooks", [("move-a",), ("move-a", "renamed"), ("move-b", "move-a")])
def test_matching_revisions_reject_removal_rename_and_reorder(hooks: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="removed, renamed, or reordered"):
        require_ordered_registry_extension(HOOKS, hooks)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("event_id", "event-4"),
        ("payload.trigger_event_id", "event-2"),
        ("payload.game_id", "game-2"),
        ("payload.participants", [{"participant_id": "participant-1"}]),
    ],
)
def test_shared_event_checks_still_require_trigger_payload_and_identity_equality(
    path: str, value: object
) -> None:
    new_hooks = (*HOOKS, "new-hook")
    base, head = _observed_arm(HOOKS), _observed_arm(new_hooks)
    _replace(head[1], f"replay_artifact.event_records.0.{path}", value)
    _seal(head[1])
    with pytest.raises(ValueError, match="terminal gameplay differs"):
        require_matching_gameplay(
            _observed_gameplay(base, HOOKS), _observed_gameplay(head, new_hooks)
        )


def test_equal_nonempty_participants_still_require_matching_hook_fields() -> None:
    new_hooks = (*HOOKS, "new-hook")
    participants: list[object] = [{"participant_id": "real"}]
    base = _observed_arm(HOOKS, participants=participants)
    head = _observed_arm(new_hooks, participants=participants)
    with pytest.raises(ValueError, match=r"payload.hook_ids"):
        require_matching_gameplay(
            _observed_gameplay(base, HOOKS), _observed_gameplay(head, new_hooks)
        )


def test_checkpoint_move_registry_never_comes_from_its_own_audit() -> None:
    with pytest.raises(ValueError, match="audit differs from its native ordered"):
        _observed_gameplay(_observed_arm((*HOOKS, "forged")), HOOKS)


def test_raw_event_log_hash_cannot_be_forged_with_resealed_content() -> None:
    arm = _observed_arm(HOOKS)
    checkpoint = arm[1]
    checkpoint["event_log_hash"] = "0" * 64
    checkpoint.pop("content_hash")
    checkpoint["content_hash"] = sha256(canonical_json(checkpoint).encode()).hexdigest()
    with pytest.raises(ValueError, match="event_log_hash drifted"):
        _observed_gameplay(arm, HOOKS)
