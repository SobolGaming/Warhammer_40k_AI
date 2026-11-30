"""Opt-in checks for Stage 4 pickup sources using excluded controls."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from os import environ
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import stage4_matched_scoring as matched
from scripts import stage4_pickup_preflight as preflight
from scripts import stage4_pickup_protocol as protocol
from scripts.stage4_native_admission_checks import _noncandidate_inputs
from warhammer40k_core.core.missions import (
    BattlefieldLayoutDefinition,
    MissionPackError,
)
from warhammer40k_core.core.ruleset_descriptor import RulesetDescriptor
from warhammer40k_core.engine.lifecycle import GameLifecycle
from warhammer40k_core.engine.mission_action_policies import (
    primary_mission_choice_rules_for_mission,
)
from warhammer40k_core.engine.mission_setup import MissionSetup, MissionSetupError
from warhammer40k_core.engine.mission_state_validation import (
    runtime_ruleset_descriptor_for_mission_setup,
)
from warhammer40k_core.engine.missions import (
    mission_pack_for_id,
    primary_mission_uses_source_package,
)
from warhammer40k_core.engine.phase import GameLifecycleError
from warhammer40k_core.engine.primary_mission_choice_policy import (
    resolve_locate_and_deny_choice_policy,
)
from warhammer40k_core.engine.primary_mission_state import primary_mission_marker_id
from warhammer40k_core.engine.replay import ReplaySourceIdentity
from warhammer40k_core.rules import stage4_pickup_layouts as pickup
from warhammer40k_core.rules.mission_pack_import import (
    stage4_pickup_mission_packs,
    warhammer_event_companion_2026_07_mission_pack,
)

CONTROL_RELEASE = "excluded-control"
CONTROL_RECORD = "page-nine-control"
CONTROL_ID = f"{pickup.PICKUP_LAYOUT_PACK_PREFIX}{CONTROL_RELEASE}:{CONTROL_RECORD}"


def _control_layout(
    layout_id: str = "take-and-hold-vs-take-and-hold-layout-1",
) -> BattlefieldLayoutDefinition:
    board = warhammer_event_companion_2026_07_mission_pack().battlefield_layout(layout_id)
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


def _control_release(
    layout_id: str = "take-and-hold-vs-take-and-hold-layout-1",
    dispositions: tuple[str, str] = ("take-and-hold", "take-and-hold"),
    prefix_control: bool = False,
) -> dict:
    pack = warhammer_event_companion_2026_07_mission_pack()
    release = {
        "schema": pickup.PICKUP_LAYOUT_SOURCE_SCHEMA,
        "release_id": CONTROL_RELEASE,
        "author": "Excluded historical control",
        "source_reference": f"Published control {layout_id}. Excluded from prospective intake.",
        "ruleset_profile": pickup.LINKED_RULESET_PROFILE,
        "scoring_source_sha256": pack.source_package.source_commit_or_import_hash,
        "records": [
            {
                "record_id": CONTROL_RECORD,
                "dispositions": list(dispositions),
                "primary_missions": [
                    pack.primary_mission_matrix_cell(
                        player_force_disposition_id=own, opponent_force_disposition_id=other
                    ).primary_mission_id
                    for own, other in (dispositions, dispositions[::-1])
                ],
                "layout": _control_layout(layout_id).to_payload(),
            }
        ],
    }
    if prefix_control:
        record = release["records"][0]
        layout = record["layout"]
        # Preserve the linked objective areas and leave the route clear of Solid terrain.
        layout["terrain_feature_placements"] = layout["terrain_feature_placements"][:1]
    return release


def _payload(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True).encode("utf-8")


@pytest.fixture
def registered_control(tmp_path: Path, monkeypatch, request):
    body = _payload(_control_release(*getattr(request, "param", ())))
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


def _setup(
    dispositions: tuple[str, str] = ("take-and-hold", "take-and-hold"),
) -> MissionSetup:
    return MissionSetup.from_mission_pack(
        mission_pack=mission_pack_for_id(f"{pickup.PICKUP_LAYOUT_PACK_PREFIX}{CONTROL_RELEASE}"),
        mission_pool_entry_id=f"{CONTROL_ID}:pool",
        terrain_layout_id=CONTROL_ID,
        attacker_player_id=matched.native.bench.A,
        attacker_force_disposition_id=dispositions[0],
        defender_player_id=matched.native.bench.B,
        defender_force_disposition_id=dispositions[1],
    )


def _excluded_control_worker(*args) -> None:
    # The spawned worker has its own source caches and registry.
    pickup.REGISTRY = Path(environ["STAGE4_EXCLUDED_CONTROL_REGISTRY"])
    preflight._native_attempt(*args)


def test_registered_linked_movement_and_replay(
    registered_control, tmp_path: Path, monkeypatch
) -> None:
    original, _, _, _ = _noncandidate_inputs()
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
    (release,) = pickup.load_pickup_releases()
    source = release.records[0]
    recipe = _native_recipe(source)
    private = tmp_path / "operator"
    private.mkdir()
    seed, other_seed = protocol.SEEDS
    monkeypatch.setenv("STAGE4_EXCLUDED_CONTROL_REGISTRY", str(pickup.REGISTRY))
    monkeypatch.setattr(preflight, "_native_attempt", _excluded_control_worker)
    attempt = preflight._run_seed(
        release,
        source,
        recipe,
        seed,
        {**matched.CAPS, "wall_seconds_per_seed": 180},
        private,
    )
    assert attempt["status"] == "eligible", attempt
    assert attempt["origin"] == "empty"
    commitments = attempt["commitments"]
    assert commitments is not None
    paths = list(private.iterdir())
    assert [path.name for path in paths] == [f"{commitments['checkpoint']}.json"]
    assert set(attempt) == {"seed", "status", "origin", "commitments", "reason"}
    checkpoint = json.loads(paths[0].read_bytes())
    protocol._verify_private_origin(
        checkpoint, release=release, source=source, seed=seed, commitments=commitments
    )
    with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="private native startup seed"):
        protocol._verify_private_origin(
            checkpoint, release=release, source=source, seed=other_seed, commitments=commitments
        )


_LOCATE_CONTROL = ("disruption-vs-priority-assets-layout-1", ("disruption", "priority-assets"))


@pytest.mark.parametrize("registered_control", [_LOCATE_CONTROL], indirect=True)
def test_imported_primary_choice_marker_survives_turn_end_and_restore(registered_control) -> None:
    _, row, game, seed = _noncandidate_inputs()
    setup = _setup(_LOCATE_CONTROL[1])
    player = setup.attacker_player_id
    mission_id = setup.primary_mission_id_for_player(player)
    (descriptor,) = primary_mission_choice_rules_for_mission(mission_id)
    assert setup.source_id != descriptor.source_package_id
    policy = resolve_locate_and_deny_choice_policy(
        mission_setup=setup, player_id=player, maximum_selections=descriptor.maximum_selections
    )
    row.update(
        family="excluded-imported-primary-choice",
        force_dispositions_a_b=list(_LOCATE_CONTROL[1]),
        deployment_s_e_b=[[4, 8], [4, 14], [40, 8]],
        a1_ally=None,
        b1_opponent=None,
        primary_mission_choices=[
            {
                "actor_id": player,
                "choice_kind": "locate_and_deny_setup",
                "window": {"phase": "start_battle"},
                "selected_target_ids": list(
                    policy.eligible_terrain_area_ids[: policy.selection_count]
                ),
            }
        ],
    )
    config = matched.native.make_config(row, game, seed, setup)
    session = matched.native._origin(config, row, game, 100, {}, {})
    lifecycle = session.lifecycle
    assert lifecycle.state is not None
    assert lifecycle.state.battle_round == 2
    assert any(
        evidence.battle_round == 1 and evidence.active_player_id == player
        for evidence in lifecycle.state.primary_scoring_state_evidence_records
    )
    markers = lifecycle.state.primary_mission_progress_state.markers
    assert markers
    assert all(marker.source_rule_id == descriptor.source_id for marker in markers)

    payload = lifecycle.to_payload()
    restored = GameLifecycle.from_payload(payload)
    assert restored.state is not None
    assert restored.state.primary_mission_progress_state.markers == markers

    original_marker = markers[0]
    for field, wrong, error in (
        (
            "source_rule_id",
            f"{setup.source_id}:primary-choice-rule:{descriptor.choice_rule_id}",
            "Primary mission choice source identity drift",
        ),
        (
            "source_rule_id",
            f"{descriptor.source_package_id}:stale:primary-choice-rule:{descriptor.choice_rule_id}",
            "Primary mission choice source identity drift",
        ),
        (
            "mission_id",
            setup.primary_mission_id_for_player(setup.defender_player_id),
            "mission drifted from its owner's Primary",
        ),
    ):
        forged = deepcopy(payload)
        marker = forged["state"]["primary_mission_progress_state"]["markers"][0]
        marker[field] = wrong
        identity = {
            name: value
            for name, value in marker.items()
            if not name.startswith(("remov", "status")) and name != "marker_id"
        }
        identity["anchor_kind"] = original_marker.anchor_kind
        marker["marker_id"] = primary_mission_marker_id(**identity)
        with pytest.raises(GameLifecycleError, match=error):
            GameLifecycle.from_payload(forged)


@pytest.mark.parametrize("registered_control", [_LOCATE_CONTROL], indirect=True)
def test_pickup_import_binds_each_primary_choice_to_its_definition(registered_control) -> None:
    pack = mission_pack_for_id(_setup(_LOCATE_CONTROL[1]).mission_pack_id)
    choices = {
        descriptor.choice_rule_id: descriptor
        for primary in pack.primary_missions
        for descriptor in primary_mission_choice_rules_for_mission(primary.primary_mission_id)
    }
    assert set(choices) == {
        "locate-and-deny-operation-marker-setup",
        "punishment-condemn-enemy-units",
        "consecrate-objective-at-turn-end",
    }
    for descriptor in choices.values():
        mission_id = descriptor.primary_mission_id
        package_id = descriptor.source_package_id
        assert primary_mission_uses_source_package(
            pack, primary_mission_id=mission_id, source_package_id=package_id
        )
        assert not primary_mission_uses_source_package(
            pack, primary_mission_id=mission_id, source_package_id=pack.source_id
        )
        assert not primary_mission_uses_source_package(
            pack, primary_mission_id=mission_id, source_package_id=f"{package_id}:stale-revision"
        )
        assert not primary_mission_uses_source_package(
            pack, primary_mission_id="primary-unknown", source_package_id=package_id
        )


def _native_recipe(source: pickup.PickupLayout, *, reject_prefix: bool = False) -> dict:
    _, row, game, _ = _noncandidate_inputs()
    row.pop("a2_screen")
    row.update(
        family=source.layout.battlefield_layout_id,
        attacker_player_id=matched.native.bench.A,
        primary_mission_choices=[],
        screen_filter={"direction": [0, -1], "route_cosine_min": 0.999, "native_probe_cap": 2},
    )
    if reject_prefix:
        # Each vehicle moves less than 10 inches. B ends 1.60 inches from E base to base.
        row.update(
            profiles_s_e_b=["L", "V", "V"],
            deployment_s_e_b=[[13, 43], [19.25, 42.5], [24.75, 17.5]],
            a1_ally=[20.25, 33],
            b1_opponent=[22.25, 27],
        )
        game["profiles"].append({"symbol": "V", "native_sheet_profile": "core-vehicle-monster"})
    return {
        "schema": preflight.RECIPE,
        "record_id": source.record_id,
        "row": row,
        "game": game,
        "config_sha256": {
            seed: _digest(matched.native.make_config(row, game, seed, _setup()).to_payload())
            for seed in protocol.SEEDS
        },
    }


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


@pytest.mark.parametrize("reason", ["native_path_rejected", "screen_filter_empty"])
def test_ordinary_ineligibility_returns_shortfall(synthetic_intake, reason) -> None:
    release, plan, receipt, private = synthetic_intake
    receipt["records"][0]["attempts"][0].update(status="ineligible", reason=reason, origin=None)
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


@pytest.mark.parametrize(
    ("drift", "registered_control"),
    [
        (None, ()),
        ("prefix-route", ("take-and-hold-vs-take-and-hold-layout-1", ("take-and-hold",) * 2, True)),
        ("recipe", ()),
        ("challenger", ()),
        ("response-rules", ()),
        ("runner", ()),
        ("config", ()),
        ("probe-cap", ()),
        ("tactical", ()),
        ("other-fixed", ()),
    ],
    indirect=["registered_control"],
)
def test_preflight_hashes_actual_frozen_inputs(
    registered_control, tmp_path: Path, monkeypatch, drift
) -> None:
    (release,) = pickup.load_pickup_releases()
    (source,) = release.records
    recipe_dir = tmp_path / "recipes"
    recipe_dir.mkdir()
    private = tmp_path / "operator"
    private.mkdir()

    def write(path: Path, value: object) -> tuple[Path, str]:
        raw = _payload(value)
        path.write_bytes(raw)
        return path, sha256(raw).hexdigest()

    challenger, challenger_sha = write(tmp_path / "challenger", {"control": "challenger"})
    history, history_sha = write(tmp_path / "history", _HISTORY)
    rules, rules_sha = write(tmp_path / "responses", {"control": "response rules"})
    recipe = _native_recipe(source)
    if drift == "prefix-route":
        # Run the real worker on the excluded control, leaving the later record statically excluded.
        first = replace(source, record_id="first-rejected-control")
        release = replace(release, records=(first, source))
        recipe_key = protocol._recipe_keys
        monkeypatch.setattr(
            protocol,
            "_recipe_keys",
            lambda planned, *args: (
                frozenset({("lineage", first.record_id)})
                if planned["record_id"] == first.record_id
                else recipe_key(planned, *args)
            ),
        )
        monkeypatch.setenv("STAGE4_EXCLUDED_CONTROL_REGISTRY", str(pickup.REGISTRY))
        monkeypatch.setattr(preflight, "_native_attempt", _excluded_control_worker)
        rejecting_recipe = _native_recipe(first, reject_prefix=True)
        seed = protocol.SEEDS[0]
        config = preflight._config(release.pack_id, first, rejecting_recipe, seed)
        _, _, proof = matched.native.admit_seed(
            config,
            rejecting_recipe["row"],
            rejecting_recipe["game"],
            matched.CAPS,
            seed,
            rejecting_recipe["config_sha256"][seed],
            on_origin=lambda _: pytest.fail("Rejected control reached an origin"),
            strict_errors=True,
        )
        assert proof["reason"] == "prefix_submission_rejected", proof
        diagnostics = proof["diagnostics"]
        for key in ("stage", "rejection_status", "rejection_kind", "rejection_code"):
            assert diagnostics[key] == _PREFIX_REJECTION[key], proof
        assert diagnostics["failing_request"]["actor_id"] == matched.native.bench.B
    if drift == "config":
        recipe["config_sha256"][protocol.SEEDS[1]] = "1" * 64
    if drift == "probe-cap":
        recipe["row"]["screen_filter"]["native_probe_cap"] = 3
    elif drift in {"tactical", "other-fixed"}:
        recipe["game"]["fixed_secondaries"] = (
            "tactical" if drift == "tactical" else "fixed:assassination:cleanse"
        )
    if drift in {"probe-cap", "tactical", "other-fixed"}:
        monkeypatch.setattr(preflight, "_config", lambda *args: pytest.fail("Native setup started"))
        monkeypatch.setattr(
            preflight, "_run_seed", lambda *args: pytest.fail("Seed worker launched")
        )
    recipe_path, recipe_sha = write(recipe_dir / f"{source.record_id}.json", recipe)
    planned = [{**_recipe(source), "recipe_sha256": recipe_sha}]
    if drift == "prefix-route":
        _, rejected_sha = write(recipe_dir / f"{first.record_id}.json", rejecting_recipe)
        planned.insert(0, {**_recipe(first), "recipe_sha256": rejected_sha})
    plan, plan_sha = write(
        tmp_path / "plan",
        {
            **_plan(release, planned),
            "challenger_sha256": challenger_sha,
            "historical_sha256": history_sha,
        },
    )
    freeze, freeze_sha = write(
        tmp_path / "freeze",
        {
            "schema": preflight.FREEZE,
            "plan_sha256": plan_sha,
            "engine_build_id": preflight.current_engine_build_id(),
            "uv_lock_sha256": preflight._hash(preflight.ROOT / "uv.lock"),
            "runner_sha256": "1" * 64 if drift == "runner" else preflight._runner_digest(),
            "response_rules_sha256": rules_sha,
            "seeds": protocol.SEEDS,
            "responses": protocol.RESPONSES,
            "horizon": protocol.HORIZON,
            "caps": {
                **matched.CAPS,
                "wall_seconds_per_seed": 180,
            },
        },
    )

    def run():
        return preflight.preflight(
            release,
            freeze_path=freeze,
            freeze_sha256=freeze_sha,
            plan_path=plan,
            plan_sha256=plan_sha,
            historical=history,
            historical_sha256=history_sha,
            challenger=challenger,
            response_rules=rules,
            recipes=recipe_dir,
            private_origins=private,
        )

    if drift is None:
        receipt, lock = run()
        assert lock["status"] == "intake_shortfall"
        assert lock["quarantined"] == [source.record_id]
        assert all(
            attempt["reason"] == "static_overlap" for attempt in receipt["records"][0]["attempts"]
        )
    elif drift == "prefix-route":
        receipt, lock = run()
        assert lock["status"] == "intake_shortfall"
        assert lock["canonical_receipt_sha256"] == _digest(receipt)
        assert lock["quarantined"] == [source.record_id]
        rejected, later = receipt["records"]
        assert rejected["record_id"] == first.record_id
        assert rejected["attempts"] == [
            {
                "seed": seed,
                "status": "ineligible",
                "origin": None,
                "reason": "native_path_rejected",
                "commitments": None,
            }
            for seed in protocol.SEEDS
        ]
        assert later["record_id"] == source.record_id
        assert [attempt["reason"] for attempt in later["attempts"]] == ["static_overlap"] * 2
    elif drift in {"probe-cap", "tactical", "other-fixed"}:
        message = (
            "Frozen Screen probe cap must be one or two"
            if drift == "probe-cap"
            else "Frozen Secondaries must use fixed:assassination:bring_it_down"
        )
        with pytest.raises(protocol.frozen.bench.BenchmarkGap, match=message):
            run()
    else:
        target = {"recipe": recipe_path, "challenger": challenger, "response-rules": rules}.get(
            drift
        )
        if target is not None:
            target.write_bytes(target.read_bytes() + b" ")
        with pytest.raises(
            protocol.frozen.bench.BenchmarkGap,
            match=r"drifted|differs from the frozen recipe configuration",
        ):
            run()
    assert not list(private.iterdir())


_PREFIX_REJECTION = {
    "stage": "prefix",
    "rejection_status": "invalid",
    "failing_request": {"decision_type": "submit_movement_proposal"},
    "rejection_kind": "movement_proposal_invalid",
    "rejection_code": "enemy_engagement_range_end_forbidden",
}


@pytest.mark.parametrize(
    ("reason", "diagnostics", "expected"),
    [
        ("origin_type_ineligible", {}, "origin_type_ineligible"),
        ("prefix_submission_cap", {}, "prefix_submission_cap"),
        ("screen_filter_empty", {}, "screen_filter_empty"),
        (
            "prefix_submission_rejected",
            {**_PREFIX_REJECTION, "rejection_code": "terrain_collision"},
            "native_path_rejected",
        ),
        (
            "prefix_submission_rejected",
            {**_PREFIX_REJECTION, "rejection_code": "group_mismatch"},
            None,
        ),
        ("prefix_submission_rejected", _PREFIX_REJECTION, "native_path_rejected"),
        ("prefix_submission_rejected", {**_PREFIX_REJECTION, "rejection_code": "unknown"}, None),
        ("prefix_submission_rejected", {**_PREFIX_REJECTION, "rejection_status": "blocked"}, None),
        ("prefix_submission_rejected", {**_PREFIX_REJECTION, "stage": "immediate"}, None),
        (
            "prefix_submission_rejected",
            {**_PREFIX_REJECTION, "failing_request": {"decision_type": "select_movement_unit"}},
            None,
        ),
        (
            "prefix_submission_rejected",
            {**_PREFIX_REJECTION, "rejection_kind": "stale_decision"},
            None,
        ),
        ("immediate_submission_rejected", _PREFIX_REJECTION, None),
        ("prefix_advance_failed", _PREFIX_REJECTION, None),
        ("GameLifecycleError", {}, None),
    ],
)
def test_native_dispositions_allow_only_ordinary_reason_codes(
    reason, diagnostics, expected
) -> None:
    proof = {"status": "ineligible", "reason": reason, "diagnostics": diagnostics}
    if expected is None:
        with pytest.raises(protocol.frozen.bench.BenchmarkGap, match="Unexpected native"):
            preflight._disposition(proof)
    else:
        assert preflight._disposition(proof) == {
            "status": "ineligible",
            "origin": None,
            "reason": expected,
        }


@pytest.mark.parametrize(
    ("direction", "violation", "reason", "expected_probes"),
    [
        ([1, 0], "terrain_collision", "native_path_rejected", ["a-first", "b-second"]),
        ([-1, 0], "terrain_collision", "screen_filter_empty", []),
        (
            [1, 0],
            "enemy_engagement_range_end_forbidden",
            "unexpected_screen_probe_rejection",
            ["a-first"],
        ),
    ],
)
def test_generated_screen_probes_only_the_bounded_filtered_paths(
    monkeypatch, direction, violation, reason, expected_probes
) -> None:
    native = matched.native
    moves = {
        key: (
            None,
            {
                "witness": {
                    "model_paths": [
                        {"poses": [native.Pose.at(x, 0).to_payload() for x in (0, distance)]}
                    ]
                }
            },
        )
        for key, distance in (("a-first", 1), ("b-second", 2), ("c-legal-third", 3))
    }
    probes = []

    def trial(session, context, raw, key):
        assert raw is moves
        probes.append(key)
        return None if key == "c-legal-third" else violation

    monkeypatch.setattr(native.bench, "raw_moves", lambda context: moves)
    monkeypatch.setattr(native.bench, "trial", trial)
    screen_filter = {"direction": direction, "route_cosine_min": 0.999, "native_probe_cap": 2}
    with pytest.raises(native.intake.IntakeGap, match=reason):
        native._generated_screen(None, None, screen_filter)
    assert probes == expected_probes


@pytest.mark.parametrize(
    ("controller", "positive_roles", "eligible"),
    [
        pytest.param("player-b", ("B",), True, id="b-held"),
        ("player-a", ("E",), True),
        ("player-a", ("S",), False),
        ("player-a", ("E", "B"), True),
        ("player-a", ("S", "B"), False),
        (None, (), True),
    ],
)
def test_origin_requires_the_exact_contributors_for_each_stratum(
    monkeypatch, controller, positive_roles, eligible
) -> None:
    native = matched.native
    units = {"S": native.S, "E": native.E, "B": native.B}
    positive_units = {units[role] for role in positive_roles}
    oc = {
        native.bench.A: 2 * sum(role in positive_roles for role in ("S", "E")),
        native.bench.B: 2 * ("B" in positive_roles),
    }
    stratum = native.intake.classify_origin(oc, controller)
    deployments = [[10.0, 40.0], [15.0, 40.0], [10.0, 20.0]]
    models = {
        unit: {
            "state": "placed",
            "model_instance_id": unit,
            "rules_unit_instance_id": unit,
            "pose": {
                "position": {"x_inches": x, "y_inches": y, "z_inches": 0.0},
                "facing_degrees": 180.0 if unit == native.B else 0.0,
            },
        }
        for unit, (x, y) in zip(units.values(), deployments, strict=True)
    }
    context = SimpleNamespace(
        observation={
            "battlefield_view": {"authoritative": {"models_by_id": models}},
            "model_display_by_id": {
                unit: {
                    "current_characteristics": {"OC": {"redaction": {"hidden": False}, "final": 2}}
                }
                for unit in units.values()
            },
        }
    )
    monkeypatch.setattr(
        native.intake,
        "origin_type",
        lambda *args: {"controller": controller, "type": stratum, "visible_contact_oc": oc},
    )
    monkeypatch.setattr(
        native, "_linked_objectives", lambda _: [SimpleNamespace(objective_id="control-target")]
    )
    monkeypatch.setattr(
        native, "_model_geometry", lambda entity, _: entity["rules_unit_instance_id"]
    )
    monkeypatch.setattr(
        native,
        "measure_model_to_objective",
        lambda *, model, objective: SimpleNamespace(within_control_range=model in positive_units),
    )
    row = {
        "target_objective_id": "control-target",
        "proposed_origin": stratum,
        "expected_a2_controller": controller,
        "expected_a2_contact_oc_a_b": list(oc.values()),
        "deployment_s_e_b": deployments,
        "a1_ally": None,
        "b1_opponent": None,
    }
    if eligible:
        proof = native._verify_origin(None, context, row)
        assert proof["type"] == stratum
        assert {unit for unit, _, _ in proof["positive_contacts"]} == positive_units
    else:
        with pytest.raises(native.intake.IntakeGap, match="wrong_origin_contributors"):
            native._verify_origin(None, context, row)


def test_reached_private_origin_survives_ordinary_ineligibility(
    registered_control, tmp_path: Path, monkeypatch
) -> None:
    (release,) = pickup.load_pickup_releases()
    (source,) = release.records
    seed = protocol.SEEDS[0]
    private = tmp_path / "operator"
    private.mkdir()
    scratch = private / "scratch"
    scratch.mkdir()
    checkpoint = {
        "content_hash": "1" * 64,
        "decision_records_hash": "2" * 64,
        "event_log_hash": "3" * 64,
        "private_control_payload": "sealed",
    }

    def admit(*args, on_origin, strict_errors):
        assert strict_errors
        on_origin(checkpoint)
        return (
            None,
            {},
            {
                "status": "ineligible",
                "reason": "wrong_origin_contributors",
                "diagnostics": {},
            },
        )

    monkeypatch.setattr(preflight, "_config", lambda *args: None)
    monkeypatch.setattr(matched.native, "admit_seed", admit)
    recipe = {"row": {}, "game": {}, "config_sha256": {seed: "4" * 64}}
    preflight._native_attempt(release.pack_id, source, recipe, seed, {}, scratch)
    assert preflight._read_json(scratch / "disposition.json") == {
        "status": "ineligible",
        "reason": "wrong_origin_contributors",
        "origin": None,
    }
    assert preflight._retain_origin(scratch, private) == {
        "checkpoint": "1" * 64,
        "decision_prefix": "2" * 64,
        "event_prefix": "3" * 64,
    }
    assert preflight._read_json(private / ("1" * 64 + ".json")) == checkpoint


def test_wall_capped_worker_retains_published_origin(
    registered_control, tmp_path: Path, monkeypatch
) -> None:
    (release,) = pickup.load_pickup_releases()
    (source,) = release.records
    checkpoint = {
        "content_hash": "1" * 64,
        "decision_records_hash": "2" * 64,
        "event_log_hash": "3" * 64,
    }
    killed = []

    def process(*, target, args):
        return SimpleNamespace(
            start=lambda: preflight._write_origin(checkpoint, args[-1] / "checkpoint.json"),
            join=lambda timeout=None: None,
            exitcode=None,
            is_alive=lambda: True,
            kill=lambda: killed.append(True),
            close=lambda: None,
        )

    monkeypatch.setattr(preflight, "get_context", lambda _: SimpleNamespace(Process=process))
    seed = protocol.SEEDS[1]
    assert preflight._run_seed(
        release, source, {}, seed, {"wall_seconds_per_seed": 1}, tmp_path
    ) == {
        "seed": seed,
        "status": "ineligible",
        "origin": None,
        "reason": "seed_wall_cap",
        "commitments": {
            "checkpoint": "1" * 64,
            "decision_prefix": "2" * 64,
            "event_prefix": "3" * 64,
        },
    }
    assert killed == [True]
    assert [path.name for path in tmp_path.glob("*.json") if path.name.startswith("111")] == [
        "1" * 64 + ".json"
    ]
