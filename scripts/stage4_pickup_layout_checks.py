"""Opt-in checks for Stage 4 pickup sources using excluded controls."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import stage4_matched_scoring as matched
from scripts import stage4_pickup_protocol as protocol
from scripts.stage4_native_admission_checks import _noncandidate_inputs
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    MissionPackError,
)
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.mission_setup import MissionSetup, MissionSetupError
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import mission_pack_for_id
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.replay import ReplaySourceIdentity
from warhammer40k_core.rules import stage4_pickup_layouts as pickup
from warhammer40k_core.rules.mission_pack_import import (
    stage4_pickup_mission_packs,
    warhammer_event_companion_2026_07_mission_pack,
)

CONTROL_RELEASE = "excluded-control"
CONTROL_RECORD = "page-nine-control"
CONTROL_ID = f"{pickup.PICKUP_LAYOUT_PACK_PREFIX}{CONTROL_RELEASE}:{CONTROL_RECORD}"


def _control_layout() -> BattlefieldLayoutDefinition:
    board = warhammer_event_companion_2026_07_mission_pack().battlefield_layout(
        "take-and-hold-vs-take-and-hold-layout-1"
    )
    return replace(
        board,
        battlefield_layout_id=CONTROL_ID,
        deployment_map_id=f"{CONTROL_ID}:deployment",
        terrain_layout_id=CONTROL_ID,
        source_id=CONTROL_ID,
        objective_markers=tuple(
            replace(x, source_id=f"{CONTROL_ID}:objective:{i}")
            for i, x in enumerate(board.objective_markers)
        ),
        battlefield_regions=tuple(
            replace(x, source_id=f"{CONTROL_ID}:region:{i}")
            for i, x in enumerate(board.battlefield_regions)
        ),
        terrain_areas=tuple(
            replace(x, source_id=f"{CONTROL_ID}:area:{i}", source_layout_id=CONTROL_ID)
            for i, x in enumerate(board.terrain_areas)
        ),
        terrain_feature_placements=tuple(
            replace(x, source_id=f"{CONTROL_ID}:feature:{i}")
            for i, x in enumerate(board.terrain_feature_placements)
        ),
        objective_terrain_areas=tuple(
            replace(x, source_id=f"{CONTROL_ID}:link:{i}")
            for i, x in enumerate(board.objective_terrain_areas)
        ),
    )


def _control_release() -> dict:
    pack = warhammer_event_companion_2026_07_mission_pack()
    return {
        "schema": pickup.PICKUP_LAYOUT_SOURCE_SCHEMA,
        "release_id": CONTROL_RELEASE,
        "author": "Excluded historical control",
        "source_reference": "Page 9. This geometry is excluded from prospective intake.",
        "ruleset_profile": pickup.LINKED_RULESET_PROFILE,
        "scoring_source_sha256": pack.source_package.source_commit_or_import_hash,
        "records": [
            {
                "record_id": CONTROL_RECORD,
                "dispositions": ["take-and-hold", "take-and-hold"],
                "primary_missions": ["primary-battlefield-dominance"] * 2,
                "layout": _control_layout().to_payload(),
            }
        ],
    }


def _payload(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True).encode("utf-8")


@pytest.fixture
def registered_control(tmp_path: Path, monkeypatch):
    body = _payload(_control_release())
    digest = sha256(body).hexdigest()
    (tmp_path / f"stage4_pickup_layout_{CONTROL_RELEASE}.json").write_bytes(body)
    registry = tmp_path / "registry.json"
    registry.write_bytes(
        _payload(
            {
                "schema": pickup.REGISTRY_SCHEMA,
                "releases": [{"release_id": CONTROL_RELEASE, "sha256": digest}],
            }
        )
    )
    monkeypatch.setattr(pickup, "REGISTRY", registry)
    stage4_pickup_mission_packs.cache_clear()
    yield digest
    stage4_pickup_mission_packs.cache_clear()


@pytest.mark.parametrize("edit", ["coordinate", "link"])
def test_original_release_hash_rejects_changed_geometry_under_same_id(edit) -> None:
    data = _control_release()
    expected = sha256(_payload(data)).hexdigest()
    layout = data["records"][0]["layout"]
    if edit == "coordinate":
        layout["objective_markers"][0]["x_inches"] += 0.01
    else:
        layout["objective_terrain_areas"].pop()
    with pytest.raises(MissionPackError, match="release SHA-256 drifted"):
        pickup.read_pickup_release(_payload(data), expected_sha256=expected)


def _setup() -> MissionSetup:
    return MissionSetup.from_mission_pack(
        mission_pack=mission_pack_for_id(f"{pickup.PICKUP_LAYOUT_PACK_PREFIX}{CONTROL_RELEASE}"),
        mission_pool_entry_id=f"{CONTROL_ID}:pool",
        terrain_layout_id=CONTROL_ID,
        attacker_player_id=matched.native.bench.A,
        attacker_force_disposition_id="take-and-hold",
        defender_player_id=matched.native.bench.B,
        defender_force_disposition_id="take-and-hold",
    )


def test_registered_linked_movement_and_replay(registered_control) -> None:
    original, row, game, seed = _noncandidate_inputs()
    setup = _setup()
    profile = runtime_ruleset_descriptor_for_mission_setup(setup, rules_overlay_ids=())
    assert profile.descriptor_version == pickup.LINKED_RULESET_PROFILE
    config = replace(original, mission_setup=setup, ruleset_descriptor=profile)
    assert (
        ReplaySourceIdentity.from_config(config).mission_source_package_hash == registered_control
    )
    pack = mission_pack_for_id(setup.mission_pack_id)
    assert type(pack).from_payload(pack.to_payload()) == pack
    assert len(pack.primary_mission_matrix_cells) == 1
    assert pack.primary_mission_matrix_cells[0].battlefield_layout_ids == (CONTROL_ID,)
    with pytest.raises(GameLifecycleError, match="registered linked terrain ruleset profile"):
        replace(config, ruleset_descriptor=RulesetDescriptor.warhammer_40000_eleventh())
    marker = setup.objective_markers[0]
    altered = replace(marker, x_inches=marker.x_inches + 0.01)
    with pytest.raises(MissionSetupError, match="battlefield geometry drifted"):
        replace(
            config,
            mission_setup=replace(setup, objective_markers=(altered, *setup.objective_markers[1:])),
        )
    with pytest.raises(MissionSetupError, match="battlefield geometry drifted"):
        replace(
            config,
            mission_setup=replace(
                setup, objective_terrain_areas=setup.objective_terrain_areas[:-1]
            ),
        )
    checkpoint, forks, receipt = matched.native.admit_seed(
        config, row, game, matched.CAPS, seed, matched.native.payload_digest(config.to_payload())
    )
    assert receipt["status"] == "eligible", receipt
    assert checkpoint is not None
    assert tuple(forks) == ("hold", "screen")
    assert receipt["arms"]["screen"]["witness_sha256"]
    (release,) = pickup.load_pickup_releases()
    commitments = {
        "checkpoint": checkpoint["content_hash"],
        "decision_prefix": checkpoint["decision_records_hash"],
        "event_prefix": checkpoint["event_log_hash"],
    }
    protocol._verify_private_origin(
        checkpoint, release=release, source=release.records[0], seed=seed, commitments=commitments
    )
    other_seed = protocol.SEEDS[0]
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="private native startup seed"):
        protocol._verify_private_origin(
            checkpoint,
            release=release,
            source=release.records[0],
            seed=other_seed,
            commitments=commitments,
        )


def test_whole_board_clone_and_stock_parts() -> None:
    from shapely.affinity import scale, translate
    from shapely.geometry import box

    base = _control_layout()
    original = warhammer_event_companion_2026_07_mission_pack().battlefield_layout(
        "take-and-hold-vs-take-and-hold-layout-1"
    )
    assert protocol.board_key(base) == protocol.board_key(original)
    terrain = (box(1.25, 4, 3.25, 10), box(6.1, 10.95, 9.7, 15))
    reflected = tuple(scale(x, -1, 1, origin=(22, 30)) for x in terrain)
    split = (terrain[0], translate(terrain[1], xoff=8))
    assert protocol._footprint_key(44, 60, terrain) == protocol._footprint_key(44, 60, reflected)
    assert protocol._footprint_key(44, 60, terrain) != protocol._footprint_key(44, 60, split)


def test_renamed_historical_board_statically_excluded(registered_control) -> None:
    (release,) = pickup.load_pickup_releases()
    assert release.sha256 == registered_control
    record = release.records[0]
    recipe = _recipe(record)
    plan = _plan(release, [recipe])
    _, _, excluded = protocol._audit_plan(release, plan, _HISTORY, _HISTORY_SHA)
    assert excluded == {CONTROL_RECORD}
    receipt = _receipt([_receipt_row(recipe, "empty", release, record, {})])
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="static exclusions differ"):
        _validate(release, plan, receipt)
    for attempt in receipt["records"][0]["attempts"]:
        attempt.update(
            status="static_excluded", origin=None, reason="static_overlap", commitments=None
        )
    result = _validate(release, plan, receipt)
    assert result["status"] == "intake_shortfall"
    assert result["quarantined"] == [CONTROL_RECORD]


_HISTORY = [{"namespace": "scenario", "value": "historical-synthetic-control"}]
_HISTORY_SHA = "e" * 64
_PLAN_SHA = "d" * 64


def _digest(text: object) -> str:
    return matched.native.payload_digest(text)


def _recipe(record: pickup.PickupLayout) -> dict:
    target = next(
        link.objective_marker_id
        for link in record.layout.objective_terrain_areas
        if link.objective_role.value == "central"
    )
    record_id = record.record_id
    return {
        "record_id": record_id,
        "recipe_sha256": _digest([record_id, "recipe"]),
        "target_objective_id": target,
        "scenario_lineage": [f"{record_id}-scenario"],
        "geometry_families": [f"{record_id}-geometry"],
        "geometry_sha256": [_digest([record_id, "geometry"])],
    }


def _plan(release: pickup.PickupLayoutRelease, recipes: list[dict]) -> dict:
    return {
        "schema": protocol.PLAN,
        "release_sha256": release.sha256,
        "historical_sha256": _HISTORY_SHA,
        "challenger_sha256": "c" * 64,
        "author_brief_sha256": protocol.AUTHOR_BRIEF_SHA256,
        "recipes": recipes,
    }


def _bind_checkpoint(checkpoint: dict, attempt: dict, private: dict[str, dict]) -> None:
    lifecycle = checkpoint["lifecycle"]
    decisions = lifecycle["decisions"]
    checkpoint.update(
        lifecycle_hash=_digest(lifecycle),
        decision_records_hash=_digest(decisions["records"]),
        event_log_hash=_digest(decisions["event_log"]),
        rng_state_hash=_digest(checkpoint["rng_state"]),
    )
    checkpoint.pop("content_hash", None)
    identity = _digest(checkpoint)
    checkpoint["content_hash"] = identity
    private[identity] = checkpoint
    attempt["commitments"] = {
        "checkpoint": identity,
        "decision_prefix": checkpoint["decision_records_hash"],
        "event_prefix": checkpoint["event_log_hash"],
    }


def _receipt_row(
    recipe: dict,
    origin: str,
    release: pickup.PickupLayoutRelease,
    source: pickup.PickupLayout,
    private: dict[str, dict],
) -> dict:
    attempts = []
    for seed in protocol.SEEDS:
        config = {
            "private_rng_seed": seed,
            "mission_setup": {
                "battlefield_layout_id": source.layout.battlefield_layout_id,
                "mission_pack_id": release.pack_id,
            },
        }
        checkpoint = {
            "schema_version": protocol.LOCAL_GAME_SESSION_PERSISTENCE_SCHEMA_VERSION,
            "lifecycle": {
                "config": config,
                "state": {"private_rng_seed": seed},
                "decisions": {
                    "records": [source.record_id, seed, "decisions"],
                    "event_log": [source.record_id, seed, "events"],
                },
            },
            "initial_replay_lifecycle": {"config": config},
            "source_identity": {
                "mission_pack_id": release.pack_id,
                "mission_source_package_hash": release.sha256,
            },
            "rng_state": {"seed": seed},
            "replay_artifact": {},
        }
        attempt = {"seed": seed, "status": "eligible", "origin": origin, "reason": None}
        _bind_checkpoint(checkpoint, attempt, private)
        attempts.append(attempt)
    return {
        "record_id": recipe["record_id"],
        "recipe_sha256": recipe["recipe_sha256"],
        "attempts": attempts,
    }


def _receipt(records: list[dict]) -> dict:
    return {"schema": protocol.RECEIPT, "plan_sha256": _PLAN_SHA, "records": records}


def _validate(
    release: pickup.PickupLayoutRelease, plan: dict, receipt: dict, private: dict | None = None
) -> dict:
    return protocol.validate_intake(
        release,
        plan,
        receipt,
        _HISTORY,
        plan_sha256=_PLAN_SHA,
        historical_sha256=_HISTORY_SHA,
        read_private_origin=private.get if private is not None else None,
    )


@pytest.fixture
def synthetic_intake(monkeypatch):
    # Only receipt logic is under test; these stand-in geometric bindings never enter the registry.
    monkeypatch.setattr(protocol, "board_key", lambda board: board.battlefield_layout_id)
    monkeypatch.setattr(protocol, "target_key", lambda _board, _target: None)
    monkeypatch.setattr(protocol, "_historical_geometry", frozenset)
    monkeypatch.setattr(
        protocol, "_pickup_features", lambda release: {row.record_id: () for row in release.records}
    )
    board = _control_layout()
    records = tuple(
        pickup.PickupLayout(
            f"noncandidate-{number}",
            (f"a-{number}", f"b-{number}"),
            ("synthetic", "synthetic"),
            replace(board, battlefield_layout_id=f"noncandidate-board-{number}"),
        )
        for number in range(8)
    )
    release = pickup.PickupLayoutRelease(
        "synthetic", "b" * 64, "Control", "Control", "a" * 64, records
    )
    origins = ("held", "held", "held", "contested", "contested", "empty", "empty", "empty")
    recipes = [_recipe(record) for record in records]
    private = {}
    receipt = [
        _receipt_row(recipe, origin, release, source, private)
        for recipe, origin, source in zip(recipes, origins, records, strict=True)
    ]
    return release, _plan(release, recipes), _receipt(receipt), private


def test_outcome_free_intake_counts_and_frozen_seeds(synthetic_intake) -> None:
    release, plan, receipt, private = synthetic_intake
    assert (
        sha256(b"stage4-movement-comparison-v1/1").hexdigest(),
        sha256(b"stage4-movement-comparison-v1/2").hexdigest(),
    ) == protocol.SEEDS
    result = _validate(release, plan, receipt, private)
    assert result["status"] == "locked"
    assert result["paired_blocks"] == 32
    assert result["continuations"] == 64
    assert result["canonical_receipt_sha256"] == _digest(receipt)
    assert result["horizon"] == list(protocol.HORIZON)
    receipt["records"][0]["attempts"][0]["future_vp"] = 5
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="Seed attempt requires exactly"):
        _validate(release, plan, receipt, private)


@pytest.mark.parametrize(
    "cause", ["same-pair", "origin-drift", "trajectory", "historical-trajectory"]
)
def test_shortfall_does_not_unlock_continuations(synthetic_intake, cause) -> None:
    release, plan, receipt, private = synthetic_intake
    rows = receipt["records"]
    history = _HISTORY
    if cause == "same-pair":
        records = release.records
        duplicate_pair = replace(records[1], dispositions=records[0].dispositions[::-1])
        release = replace(release, records=(records[0], duplicate_pair, *records[2:]))
    elif cause == "origin-drift":
        rows[0]["attempts"][0]["origin"] = "empty"
    elif cause == "trajectory":
        first, second = (row["attempts"][0] for row in rows[:2])
        source = private[first["commitments"]["checkpoint"]]
        changed = private.pop(second["commitments"]["checkpoint"])
        changed["lifecycle"]["decisions"]["event_log"] = source["lifecycle"]["decisions"]["records"]
        _bind_checkpoint(changed, second, private)
    else:
        history = [
            {
                "namespace": "trajectory",
                "value": rows[0]["attempts"][0]["commitments"]["checkpoint"],
            }
        ]
    result = protocol.validate_intake(
        release,
        plan,
        receipt,
        history,
        plan_sha256=_PLAN_SHA,
        historical_sha256=_HISTORY_SHA,
        read_private_origin=private.get,
    )
    assert result["status"] == "intake_shortfall"
    assert result["selected"] == []
    assert result["paired_blocks"] == result["continuations"] == 0


def test_duplicated_commitment_triple_with_other_seed_label_blocks_lock(synthetic_intake) -> None:
    release, plan, receipt, private = synthetic_intake
    first, second = receipt["records"][0]["attempts"]
    assert first["seed"] != second["seed"]
    second["commitments"] = first["commitments"].copy()
    with pytest.raises(
        protocol.frozen.bench.BenchmarkGap, match="Duplicate eligible native checkpoint"
    ):
        _validate(release, plan, receipt, private)


def test_seed_swap_with_distinct_private_origins_blocks_lock(synthetic_intake) -> None:
    release, plan, receipt, private = synthetic_intake
    first, second = receipt["records"][0]["attempts"]
    first["commitments"], second["commitments"] = second["commitments"], first["commitments"]
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="private native startup seed"):
        _validate(release, plan, receipt, private)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("integrity_failed", "checkpoint_integrity_failed"),
        ("ineligible", "checkpoint_integrity_failed"),
        ("ineligible", "unclassified_native_exception"),
    ],
)
def test_unclassified_or_integrity_failure_blocks_lock(synthetic_intake, status, reason) -> None:
    release, plan, receipt, private = synthetic_intake
    attempt = receipt["records"][0]["attempts"][0]
    attempt.update(status=status, reason=reason, origin=None, commitments=None)
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="blocks the entire sealed intake"):
        _validate(release, plan, receipt, private)


def test_ordinary_ineligibility_returns_shortfall(synthetic_intake) -> None:
    release, plan, receipt, private = synthetic_intake
    receipt["records"][0]["attempts"][0].update(
        status="ineligible", reason="native_path_rejected", origin=None
    )
    result = _validate(release, plan, receipt, private)
    assert result["status"] == "intake_shortfall"
    assert result["paired_blocks"] == result["continuations"] == 0


def test_intake_requires_pinned_author_brief(synthetic_intake) -> None:
    release, plan, receipt, private = synthetic_intake
    plan["author_brief_sha256"] = "0" * 64
    with pytest.raises(
        protocol.frozen.bench.BenchmarkGap, match="board-author brief digest drifted"
    ):
        _validate(release, plan, receipt, private)


def test_near_edge_terrain_area_perturbation_preserves_physical_exclusion(
    registered_control, monkeypatch
) -> None:
    from shapely.geometry import box

    (release,) = pickup.load_pickup_releases()
    assert release.sha256 == registered_control
    (source,) = release.records
    recipe = _recipe(source)
    layout = source.layout
    link = next(
        item
        for item in layout.objective_terrain_areas
        if item.objective_marker_id == recipe["target_objective_id"]
    )
    # The terrain-area edge crosses the 12-inch cutoff. The placed feature stays put.
    target = {
        area_id: box(0, index, 2, index + 1) for index, area_id in enumerate(link.terrain_area_ids)
    }
    original = {**target, "near-edge": box(13.99, 0, 17, 4)}
    moved = {**original, "near-edge": box(14.01, 0, 17.02, 4)}
    features = (box(14.2, 0, 14.3, 1), box(13.5, 0, 13.6, 1))
    monkeypatch.setattr(protocol, "_board_areas", lambda _: original)
    archived_keys = protocol._neighborhood_keys(layout, link.objective_marker_id, features)
    monkeypatch.setattr(protocol, "_board_areas", lambda _: moved)
    pickup_keys = protocol._neighborhood_keys(layout, link.objective_marker_id, features)
    assert {namespace for namespace, _ in archived_keys} == {
        "neighborhood",
        "physical_neighborhood",
    }
    assert pickup_keys == {key for key in archived_keys if key[0] == "physical_neighborhood"}
    monkeypatch.setattr(protocol, "_pickup_features", lambda _: {source.record_id: features})
    monkeypatch.setattr(protocol, "_historical_geometry", lambda: frozenset(archived_keys))
    _, _, excluded = protocol._audit_plan(release, _plan(release, [recipe]), _HISTORY, _HISTORY_SHA)
    assert excluded == {source.record_id}


def test_intake_cli_keeps_private_origins_out_of_output(
    synthetic_intake, tmp_path, monkeypatch, capsys
) -> None:
    release, plan, receipt, private = synthetic_intake
    history_bytes = _payload(_HISTORY)
    plan["historical_sha256"] = sha256(history_bytes).hexdigest()
    plan_bytes = _payload(plan)
    receipt["plan_sha256"] = sha256(plan_bytes).hexdigest()
    (tmp_path / "history.json").write_bytes(history_bytes)
    (tmp_path / "plan.json").write_bytes(plan_bytes)
    (tmp_path / "receipt.json").write_bytes(_payload(receipt))
    private_dir = tmp_path / "operator-only"
    private_dir.mkdir()
    for digest, checkpoint in private.items():
        (private_dir / f"{digest}.json").write_bytes(_payload(checkpoint))
    monkeypatch.setattr(protocol, "load_pickup_releases", lambda: (release,))
    monkeypatch.setattr(
        protocol,
        "stage4_pickup_mission_packs",
        lambda: (
            SimpleNamespace(
                source_package=SimpleNamespace(source_commit_or_import_hash=release.sha256)
            ),
        ),
    )
    argv = [
        "stage4_pickup_protocol",
        "--release-sha256",
        release.sha256,
        "--plan",
        str(tmp_path / "plan.json"),
        "--plan-sha256",
        receipt["plan_sha256"],
        "--historical",
        str(tmp_path / "history.json"),
        "--historical-sha256",
        plan["historical_sha256"],
    ]
    monkeypatch.setattr(sys, "argv", argv)
    protocol.main()
    assert json.loads(capsys.readouterr().out)["status"] == "audited"
    argv += ["--receipt", str(tmp_path / "receipt.json"), "--private-origins", str(private_dir)]
    protocol.main()
    output = capsys.readouterr().out
    assert json.loads(output)["status"] == "locked"
    assert "private_rng_seed" not in output
    assert not any(digest in output for digest in private)
