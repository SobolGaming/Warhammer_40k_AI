"""Opt-in checks. The only game is a page 9 noncandidate with a synthetic seed."""

from __future__ import annotations

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from scripts import stage4_native_admission as native
from scripts import stage4_native_lineage as lineage
from scripts import stage4_native_preflight as driver

VECTOR = "df166fbb8c1b3c5216dd58ff168335abcfdd72daa9c8cb28951b463069378c79"
SQUARE = (((2.0, 1.0), (4.0, 1.0), (4.0, 2.0), (2.0, 2.0)),)


def test_canonical_footprint_vector_and_reflection() -> None:
    normalized = lineage.absolute_footprints((SQUARE,), 10, 6)
    assert normalized == ((((2.0, 1.0), (2.0, 2.0), (4.0, 2.0), (4.0, 1.0)), ()),)
    assert lineage.digest(normalized) == VECTOR
    reverse_and_reflect = (tuple((10 - x, y) for x, y in reversed(SQUARE[0])),)
    assert lineage.absolute_footprints((reverse_and_reflect,), 10, 6) == normalized


def test_local_geometry_and_approach_ignore_renames_translations_and_side_swaps() -> None:
    target = (SQUARE,)
    surrounding = ((((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)),),)
    positions = ((2.0, 4.0), (4.0, 4.0), (6.0, 0.0))

    def move(x: float, y: float) -> tuple[float, float]:
        return 20 - y, 30 + x

    def moved(shapes):
        return tuple(tuple(tuple(move(x, y) for x, y in ring) for ring in f) for f in shapes)

    first = lineage._local_keys(target, surrounding, positions)
    shifted = lineage._local_keys(
        moved(target), moved(surrounding), tuple(move(x, y) for x, y in reversed(positions))
    )
    assert first == shifted
    assert not first & lineage._local_keys(
        target, surrounding, ((2.0, 4.0), (4.0, 4.0), (6.5, 0.0))
    )


def test_historical_origin_covers_both_directional_lengths() -> None:
    result = lineage._historical_origins(
        {
            "deployment": {"screen": [[10.0, 10.0]], "ally": [[5.0, 5.0]]},
            "round_one_moves": {"ally": [1, 0]},
        }
    )
    assert set(result) == {
        ((10.0, 10.0), (10.25, 5.0)),
        ((10.0, 10.0), (9.5, 5.0)),
    }


def test_missing_archive_fails_before_any_game() -> None:
    missing = Path(__file__).resolve().with_name("missing-archival-inputs")
    with pytest.raises(native.intake.IntakeGap) as caught:
        lineage.read_archive(missing, lineage._manifest())
    assert caught.value.code == "required_evidence_missing"


def _cohort_inputs() -> tuple[list[driver.Row], dict[int, list[driver.Row]]]:
    rows = [
        {
            "source_page": index,
            "proposed_origin": status,
            "force_dispositions_a_b": [f"left-{index}", f"right-{index}"],
        }
        for index, status in zip((1, 2, 3, 4, 5, 6, 22), lineage.STRATA, strict=True)
    ]
    visits = {
        row["source_page"]: [
            {"seed_index": 1, "status": "eligible"},
            {"seed_index": 2, "status": "eligible"},
        ]
        for row in rows
    }
    return rows, visits


def test_failed_attempt_can_quarantine_eligible_prefix_and_hold_reserve_replaces() -> None:
    rows, visits = _cohort_inputs()
    assert driver.select_cohort(rows, visits, frozenset()) == ([1, 2, 3, 5, 22], [])
    visits[1][0]["origin_commitments"] = {"checkpoint_sha256": "collision"}
    visits[6][1] = {
        "seed_index": 2,
        "origin_commitments": {"event_prefix_sha256": "collision"},
        "status": "ineligible",
    }
    assert driver.select_cohort(rows, visits, frozenset()) == ([2, 3, 4, 5, 22], [1, 6])
    visits[22][1]["status"] = "ineligible"
    assert driver.select_cohort(rows, visits, frozenset()) == (None, [1, 6])


def test_supervisor_stops_after_first_contested_seed_failure(monkeypatch) -> None:
    rows, _ = _cohort_inputs()
    called = []

    def synthetic_run(_prepared, _directory, page, seed_index):
        called.append((page, seed_index))
        return {
            "page": page,
            "seed_index": seed_index,
            "status": "ineligible" if page == 22 else "eligible",
        }

    monkeypatch.setattr(driver, "_run_worker", synthetic_run)
    catalog = lineage.Catalog(lineage.warhammer_event_companion_2026_07_mission_pack())
    prepared = driver.Prepared(lineage.Audit({"candidates": rows}, catalog, frozenset()), {}, {})
    result = driver.run_local(prepared, Path())
    assert called[-1] == (22, 1)
    assert len(called) == 13
    assert result["status"] == "intake_shortfall"
    assert result["cohort_pages"] is None
    assert result["review_receipts"][-1]["seeds"][1]["status"] == "not_attempted"


AUDIT_PIN = "a" * 64


def _worker_ready(page: int, seed: int) -> driver.Row:
    return {
        "page": page,
        "seed_index": seed,
        "status": "worker_prepared",
        "audit_sha256": AUDIT_PIN,
    }


def _jsonl(*rows: driver.Row) -> bytes:
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


def _synthetic_worker_result(page: int, seed: int) -> bytes:
    ready = _worker_ready(page, seed)
    binding = {"page": page, "seed_index": seed}
    seals = {
        key: sha256(f"{page}/{seed}/{key}".encode()).hexdigest()
        for key in ("checkpoint_sha256", "event_prefix_sha256", "decision_prefix_sha256")
    }
    origin = {**binding, "status": "origin_verified", "origin_commitments": seals}
    final = {**origin, "status": "eligible", "arms": {"hold": {}, "screen": {}}}
    return _jsonl(ready, origin, final)


@pytest.mark.parametrize(
    ("failure", "reason", "status"),
    [
        ("silent", "worker_exit_without_verified_receipt", "admission_blocked"),
        ("archival", "archival_file_digest_drift", "admission_blocked"),
        ("integrity", "checkpoint_integrity_failed", "admission_blocked"),
        ("authorization", "worker_plan_or_seed_drift", "admission_blocked"),
        ("native", None, "provisional_cohort"),
    ],
)
def test_worker_failure_cannot_silently_substitute_held_reserve(
    monkeypatch, capsys, failure: str, reason: str | None, status: str
) -> None:
    rows, _ = _cohort_inputs()
    catalog = lineage.Catalog(lineage.warhammer_event_companion_2026_07_mission_pack())
    manifest = {"candidates": rows, "caps": {"admission_wall_seconds_per_seed": 180}}
    prepared = driver.Prepared(
        lineage.Audit(manifest, catalog, frozenset()), {}, {"audit_sha256": AUDIT_PIN}
    )
    calls = []
    selected = []
    real_select = driver.select_cohort

    def select(*args):
        selected.append(True)
        return real_select(*args)

    def worker(cmd, *, cwd, capture_output, check, timeout):
        assert timeout == 180
        page = int(cmd[cmd.index("--page") + 1])
        seed = int(cmd[cmd.index("--seed-index") + 1])
        calls.append((page, seed))
        if (page, seed) != (1, 2):
            return subprocess.CompletedProcess(cmd, 0, _synthetic_worker_result(page, seed), b"")
        ready = _worker_ready(page, seed)
        binding = {"page": page, "seed_index": seed}
        if failure == "silent":
            return subprocess.CompletedProcess(cmd, 2, b"", b"")
        if failure == "native":
            final = {**binding, "status": "ineligible", "reason": "prefix_submission_rejected"}
            return subprocess.CompletedProcess(cmd, 0, _jsonl(ready, final), b"")
        blocked = {**binding, "status": "admission_blocked", "reason": reason}
        output = _jsonl(ready, blocked) if failure == "integrity" else _jsonl(blocked)
        return subprocess.CompletedProcess(cmd, 2, output, b"")

    monkeypatch.setattr(driver, "prepare", lambda _: prepared)
    monkeypatch.setattr(driver, "select_cohort", select)
    monkeypatch.setattr(driver.subprocess, "run", worker)
    monkeypatch.setattr(
        sys,
        "argv",
        ["preflight", "run-local", "--archive-dir", ".", "--audit-sha256", AUDIT_PIN],
    )
    code = driver.main()
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == status
    if failure == "native":
        assert code == 0
        assert result["cohort_pages"] == [2, 3, 4, 5, 22]
        assert selected == [True]
    else:
        assert code == 2
        assert result["reason"] == reason
        assert result["cohort_pages"] is None
        assert calls == [(1, 1), (1, 2)]
        assert not selected


def test_child_reports_archival_preparation_drift(monkeypatch, capsys) -> None:
    def drift(_):
        raise native.intake.IntakeGap("archival_file_digest_drift")

    monkeypatch.setattr(driver, "prepare", drift)
    monkeypatch.setattr(
        sys,
        "argv",
        ["preflight", "_seed", "--archive-dir", ".", "--page", "1", "--seed-index", "2"],
    )
    assert driver.main() == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "admission_blocked",
        "reason": "archival_file_digest_drift",
        "page": 1,
        "seed_index": 2,
    }


def test_worker_required_valid_handshake_and_clean_exit() -> None:
    with pytest.raises(native.intake.IntakeGap, match="worker_preparation_wall_cap"):
        driver._read_worker(b"", 1, 1, AUDIT_PIN, returncode=None)
    with pytest.raises(native.intake.IntakeGap, match="worker_preparation_pin_drift"):
        driver._read_worker(_jsonl(_worker_ready(1, 1)), 1, 1, "b" * 64, returncode=None)
    with pytest.raises(native.intake.IntakeGap, match="worker_exit_without_verified_receipt"):
        driver._read_worker(_synthetic_worker_result(1, 1), 1, 1, AUDIT_PIN, returncode=1)
    with pytest.raises(native.intake.IntakeGap, match="worker_receipt_invalid"):
        driver._read_worker(b"not-json\n", 1, 1, AUDIT_PIN, returncode=2)


def test_timeout_retains_verified_origin_without_claiming_success() -> None:
    record = {
        "page": 1,
        "seed_index": 1,
        "status": "origin_verified",
        "origin_commitments": {
            "checkpoint_sha256": "a" * 64,
            "event_prefix_sha256": "b" * 64,
            "decision_prefix_sha256": "c" * 64,
        },
    }
    partial = _jsonl(_worker_ready(1, 1), record) + b'{"partial'
    assert driver._read_worker(partial, 1, 1, AUDIT_PIN, returncode=None) == {
        **record,
        "status": "ineligible",
        "reason": "seed_wall_cap",
    }


def test_secured_but_empty_is_ineligible() -> None:
    with pytest.raises(native.intake.IntakeGap) as caught:
        native.intake.classify_origin({"player-a": 0, "player-b": 0}, "player-a")
    assert caught.value.code == "origin_type_ineligible"


def test_registered_noncandidate_verifies_two_immediate_forks() -> None:
    seed = "a5" * 32
    old = native.intake.load_recipe()
    assert old["source_page"] == 9
    assert old["source_page"] not in lineage.PAGES
    row = {
        "family": "noncandidate-page-nine-a2-control",
        "profiles_s_e_b": ["L"] * 3,
        "force_dispositions_a_b": old["pairing"],
        "deployment_s_e_b": [old["deployment"][unit][0] for unit in native.UNITS],
        "a1_ally": [16.75, 40.5],
        "b1_opponent": [24.75, 19.5],
        "a2_screen": [19.25, 37.0],
        "target_objective_id": old["target"],
        "proposed_origin": "empty",
        "expected_a2_controller": None,
        "expected_a2_contact_oc_a_b": [0, 0],
    }
    game = {
        "profiles": [{"symbol": "L", "native_sheet_profile": "core-character-leader"}],
        "turn_order": [native.bench.A, native.bench.B],
        "fixed_secondaries": old["fixed_secondary_option"],
    }
    setup = native.intake.mission(old["layout"], old["pairing"])
    config = native.make_config(row, game, seed, setup)
    pins = {"prefix_submissions_per_seed": 96, "immediate_submissions_per_fork": 2}
    progress = []
    result = native.run_seed(
        config,
        row,
        game,
        pins,
        seed,
        native.payload_digest(config.to_payload()),
        on_origin=lambda row: progress.append(row["origin_commitments"].copy()),
    )
    assert result["status"] == "eligible", result
    assert progress == [result["origin_commitments"]]
    assert set(result["prefix_witness_sha256"]) == {native.E, native.B}
    arms = result["arms"]
    assert [arms["hold"]["submissions"], arms["screen"]["submissions"]] == [1, 2]
    assert arms["hold"]["witness_sha256"] is None
    assert lineage._hex(arms["screen"]["witness_sha256"])
    assert arms["hold"]["checkpoint_sha256"] != arms["screen"]["checkpoint_sha256"]
    for proof in arms.values():
        assert proof["restored_from_sha256"] == progress[0]["checkpoint_sha256"]
        assert proof["verified_stop"] == [2, "player-a", "movement", "select_movement_unit"]
    assert "victory_point_ledgers" not in json.dumps(result)
