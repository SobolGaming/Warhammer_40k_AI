"""Regressions for independent behavioral PRs and current content validation."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
from scripts import live_behavioral_shards as planner
from scripts.build_test_shards import SERIAL_BEHAVIORAL_CASE, covered_native_checkpoint_cohort
from scripts.live_behavioral_shards import (
    COURT_SPECTACLE_SMOKE_CASE,
    ISOLATED_TIMED_SMOKE_CASES,
    ISOLATED_TIMED_SMOKE_MODULES,
    assign_nodes,
    case_weights,
    refresh_hints,
    timing_hints,
)
from scripts.performance_scope import skip_receipt
from scripts.quality_evidence import EvidenceError, validate_performance
from tools import performance_tool_inputs_content as content
from tools.performance_policy import object_value


def _git(root: Path, *args: str) -> str:
    return (
        subprocess.check_output(
            (
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ),
            cwd=root,
        )
        .decode()
        .strip()
    )


def _commit(root: Path) -> str:
    _git(root, "add", "--all")
    _git(root, "commit", "-qm", "fixture")
    return _git(root, "rev-parse", "HEAD")


def _write(root: Path, name: str, text: str = "# fixture\n") -> None:
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def test_current_shard_partition_is_exact_deterministic_and_accepts_optional_hints(
    tmp_path: Path,
) -> None:
    cohort = covered_native_checkpoint_cohort()
    native_nodes = tuple(
        f"{selector}::test_checkpoint" for selector in cohort if selector != SERIAL_BEHAVIORAL_CASE
    )
    allies = "tests/factions/chaos_daemons/unit/test_shadow_legion_allies.py"
    allies_nodes = tuple(f"{allies}::test_permission[{i}]" for i in range(3))
    canonical_module = "tests/infrastructure/adapters/test_canonical_deployment_coverage.py"
    geometry_selector = (
        f"{canonical_module}::test_reference_case_ordinary_prefixes_geometry_and_feasible_gaps"
    )
    retained_canonical_nodes = (
        f"{canonical_module}::"
        "test_complete_canonical_coverage_reconciles_reproduces_and_rejects_false_denominator",
        f"{canonical_module}::test_reference_suite_definition_is_pinned_and_closed",
    )
    canonical_nodes = (
        *retained_canonical_nodes,
        *(
            f"{geometry_selector}[{case_id}]"
            for case_id in ("deep-scout-vehicle", "vehicle-scout-deep", "scout-deep-vehicle")
        ),
    )
    timed_and_peer_nodes = (
        *sorted(ISOLATED_TIMED_SMOKE_CASES),
        *(f"{module}::test_setup_control" for module in sorted(ISOLATED_TIMED_SMOKE_MODULES)),
    )
    nodes = (
        SERIAL_BEHAVIORAL_CASE,
        *native_nodes,
        *canonical_nodes,
        *allies_nodes,
        *timed_and_peer_nodes,
        "tests/infrastructure/adapters/test_training_admission.py"
        "::test_target_rejects_unverified_value_evidence_producer_and_horizon[evidence]",
        "tests/infrastructure/adapters/test_normal_move_scenario.py"
        "::test_normal_move_json_restore_exact_replay_and_closed_receipt",
        *(f"tests/factions/test_{i:02d}.py::test_game" for i in range(30)),
    )
    training_admission_case = (
        "tests/infrastructure/adapters/test_training_admission.py"
        "::test_target_rejects_unverified_value_evidence_producer_and_horizon[evidence]"
    )
    normal_move_replay_case = (
        "tests/infrastructure/adapters/test_normal_move_scenario.py"
        "::test_normal_move_json_restore_exact_replay_and_closed_receipt"
    )
    complete_canonical_case = retained_canonical_nodes[0]
    hint = tmp_path / "durations.json"
    assert timing_hints(hint) == {}
    assert set(case_weights(nodes, {}).values()) == {2.5}
    # Unseen inventories still use fresh packing, including on the expanded matrix.
    expanded = assign_nodes(nodes, {}, 16)
    assert len(expanded) == 16
    assert expanded == assign_nodes(tuple(reversed(nodes)), {}, 16)
    assert sorted(n for _, members in expanded for n in members) == sorted(nodes)
    with pytest.raises(ValueError, match="grouping changed"):
        planner._capacity_assignments({"wrong": list(nodes)}, {}, {})
    missing = assign_nodes(nodes, {}, 12)
    assert missing == assign_nodes(tuple(reversed(nodes)), {"absent.py::test_old": 999.0}, 12)
    hint.write_text(json.dumps({"case_seconds": {nodes[1]: 0.0}}), encoding="utf-8")
    hints = timing_hints(hint)
    assert case_weights(nodes, hints)[nodes[1]] == 0.0
    measured = assign_nodes(nodes, hints, 12)
    assert sorted(node for _, batch in measured for node in batch) == sorted(nodes)
    assert sum(cohort <= set(selectors) for selectors, _ in measured) == 1
    selectors = tuple(selector for batch, _ in measured for selector in batch)
    assert allies not in selectors
    assert all(selectors.count(node) == 1 for node in allies_nodes)
    assert canonical_module not in selectors
    assert all(selectors.count(node) == 1 for node in (*canonical_nodes, *timed_and_peer_nodes))
    assert ISOLATED_TIMED_SMOKE_MODULES.isdisjoint(selectors)
    # Full-module splits keep every retained canonical case independently placeable.
    assert all(selectors.count(node) == 1 for node in retained_canonical_nodes)
    assert len(measured) == 12
    serial_cases = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
    for batch, _ in measured:
        assert len(serial_cases.intersection(batch)) <= 1
        if COURT_SPECTACLE_SMOKE_CASE in batch:
            assert training_admission_case not in batch
        if complete_canonical_case in batch:
            assert normal_move_replay_case not in batch
    with pytest.raises(ValueError, match="unique nodes"):
        assign_nodes((*nodes, nodes[0]), hints, 12)
    hint.write_text('{"case_seconds":{"test.py::test":true}}', encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid behavioral scheduling weight"):
        timing_hints(hint)

    _check_final_planner_constraints(nodes)
    _check_rapid_distribution(native_nodes)
    _check_shard_11_distribution(native_nodes)
    _check_court_distribution()
    _check_peerless_distribution()
    _check_completed_transfers()


def _check_completed_transfers() -> None:
    initial = [[str(i)] for i in range(12)]
    initial[6].extend(("a", "b", "c"))
    transfers = {3: ("a",), 11: ("b", "c")}
    for eligible, load in ((False, 1000.0), (True, 2700.0), (True, 2600.0)):
        batches = [row.copy() for row in initial]

        def allowed(bundle: tuple[str, ...], index: int, ok: bool = eligible) -> bool:
            assert bundle == transfers[index + 1]
            return index == 2 or ok

        def score(
            bundle: tuple[str, ...], index: int, wall: float = load
        ) -> tuple[float, float, int]:
            assert bundle == transfers[index + 1]
            return (wall if index == 10 else 1100.0, 0.0, index)

        planner.transfer_completed_selectors(batches, transfers, allowed, score)
        expected = [row.copy() for row in initial]
        if eligible and load == 2600.0:
            expected[6] = ["6"]
            expected[2].append("a")
            expected[10].extend(("b", "c"))
        assert batches == expected

    # A shard may receive and donate, but every move refers to the original layout.
    weights = {name: 1.0 for batch in initial for name in batch}
    moves = [(7, 3, "a"), (3, 4, "2")]
    shifted = planner.reassign_completed_selectors(initial, moves, weights, weights)
    assert shifted[2:4] == [["a"], ["3", "2"]]
    assert shifted[6] == ["6", "b", "c"]
    for invalid in (
        [(1, 2, "0")],
        [(7, 1, "a")],
        [(7, 7, "a")],
        [(7, 3, "a"), (3, 5, "a")],
        [(7, 3, "a"), (7, 4, "a")],
        [(7, 3, "a"), (2, 5, "missing")],
        [(7, 13, "a")],
    ):
        with pytest.raises(ValueError, match="transfer"):
            planner.reassign_completed_selectors(initial, invalid, weights, weights)
    with pytest.raises(ValueError, match="budget"):
        planner.reassign_completed_selectors(initial, moves, weights, {**weights, "a": 2700.0})
    assert initial[2:4] == [["2"], ["3"]]
    assert initial[6] == ["6", "a", "b", "c"]

    # Reconstruct donor membership for the registered layouts below. Neither
    # the new unmeasured Warlock nor either incomplete tail may be moved.
    registered = json.loads(
        (planner.ROOT / "ci/behavioral-selector-transfers-v1.json").read_bytes()
    )
    # The cached 9,649-case plan moves whole completed modules only.
    measured: list[tuple[int, int, str]] = [
        (donor, receiver, name)
        for donor, receiver, name in registered[
            "1575abcc0baa7cbe8aa5fe6a0d1fea5753f43fd1df2f2b5835ca1d6909fc593d"
        ]
    ]
    assert measured == [
        (5, 8, "tests/factions/world_eaters/integration/test_december_maulerfiend.py"),
        (5, 2, "tests/factions/chaos_daemons/integration/test_discordant_disruption_v1008.py"),
        (6, 10, "tests/factions/chaos_daemons/integration/test_beast_handler_v1008.py"),
        (10, 12, "tests/factions/chaos_daemons/integration/test_changeling_v1008.py"),
        (10, 3, "tests/factions/chaos_daemons/integration/test_great_unclean_one_v1008.py"),
        (8, 6, "tests/factions/chaos_daemons/integration/test_epidemius_v1008.py"),
        (8, 9, "tests/factions/emperors_children/integration/test_december_court.py"),
        (3, 2, "tests/factions/chaos_daemons/integration/test_hellflayers_v1008.py"),
        (5, 9, "tests/factions/chaos_daemons/integration/test_attached_movement_v1008.py"),
        (7, 12, "tests/factions/chaos_daemons/integration/test_chariot_ingress_v1008.py"),
    ]
    lanes = [[str(i)] for i in range(1, 13)]
    for donor, _, selector in measured:
        lanes[donor - 1].append(selector)
    costs = {name: 1.0 for batch in lanes for name in batch}
    balanced = planner.reassign_completed_selectors(lanes, measured, costs, costs)
    assert balanced[0] == lanes[0]
    assert sorted(name for batch in balanced for name in batch) == sorted(costs)
    for donor, receiver, selector in measured:
        assert selector in lanes[donor - 1]
        assert selector in balanced[receiver - 1]

    for layout in (
        "118549d3f417c447d4b35cbc7086b3c06bf705e17cf0172467db549b1705933d",
        "a2181a222d182927e934eae1a03108a7c3fb3c0ea963ee24c7b03f1b92717f32",
        "7219d61193353ff652c80a99391afeeb65ca64fa3747f41ee340332c3846449b",
        "b991e835551018ba0fdbb73a69ae2c79f5ba0946ac767e0a8267eda2e41b5fc4",
        # 8,517 cases. Only selectors completed in all five prior timing samples.
        "7c2884fc16988b98603489337e2bb6b7a7d6f76cc7bf22b479347e9cc5e4c89c",
        "40c5ad6ddecbfec362c51eab686f6cd462b8029aed665ed7054fdb0e5d319b65",
        # 8,776 cases. Completed selectors only, both timing-cache paths.
        "a65d4dd4155a82d4058b720ada365b35df86dd0b121615d7a0dc16594926434d",
        "30c7726a860724f13d3e7b69d684c7ebdcea6deecd5776c2beaa35877ac7d486",
        # 8,777 cases. Only selectors completed in run 51551410278.
        "cf7ecbd1e7efff71d65fa4bea96756854032bd99982e4fd8c8c0cce26dde2c82",
        "26a26e2fc7920345ab1ca933e8206e0ec7d30c3ff601aef66c6a84f99ecb0557",
        # 8,929 cases. Completed selectors from PR 51718312816 and main 51789585341.
        "48b18562464c2f86ee413de5e8b227963507bfe465f46a68d8d916686121c813",
        "2e8cfdfd79172f9cb3a3a5cf9d3acf7ed1d185f29f37a2b25308baf48300a886",
        # 8,953 cases. Completed selectors from runs 51803832053 and 51811389941.
        "dc44268040a30b94c456bc6ea451ebdbf43bf00173ac163ee5a5be41c300af14",
        "34fd38934ae51554cf2ad743ecc147087e136bb9a3cec2273b849692aef00ada",
        # 8,996 cases. Completed selectors only. Exclude unmeasured sticky cases.
        "4e57a400c4237e165f98f0d26f73cb5d9b9f56f2a658b0ce16b6784891f37334",
        "6de21b22eb6e989119854b4f18baea68c82dc5fa376d21a14c445e62b0734ebb",
        # 9,075 cases. Completed selectors from main run 51876762064.
        "44001bc60478bc1cdabe17e6e02d02156f1f47feb7764f32b882832989dc9603",
        "03e2038cf6249260681ffc985788278c5e33252a7da4ec484dbfb2312d573412",
        # 9,238 cases. Warm and fallback layouts, completed selectors from four runs.
        "eb4f07e658a3601939ecef26f6e694269ed7f7787b2a9131149795aa74157a6e",
        "4cd71739d14caed058e0f576b10875d93c76c1f5419d0266e863b4eb247110ff",
    ):
        plan_moves: list[tuple[int, int, str]] = registered[layout]
        original = [[str(i)] for i in range(12)]
        for donor, _, name in plan_moves:
            assert name.partition("::")[0] not in {
                "tests/infrastructure/test_foot_warlock_v1008_source_overlay.py",
                "tests/infrastructure/decisions/unit/test_trigger_history_refresh.py",
                "tests/factions/world_eaters/integration/test_cult_prince.py",
                "tests/factions/emperors_children/integration/test_december_lucius.py",
            }
            assert name != (
                "tests/factions/emperors_children/test_selected_consumers.py::"
                "test_sorcerer_native_shooting_cover_wracking_and_exact_replay[witchfire-False-4]"
            )
            original[donor - 1].append(name)
        unit_costs = {name: 1.0 for batch in original for name in batch}
        result = planner.reassign_completed_selectors(original, plan_moves, unit_costs, unit_costs)
        assert result[0] == original[0]
        assert sorted(name for batch in result for name in batch) == sorted(unit_costs)
        assert any(donor == 11 for donor, _, _ in plan_moves)
        for donor, receiver, name in plan_moves:
            assert name in original[donor - 1]
            assert name in result[receiver - 1]

    from scripts.build_test_shards import lead_third_queue

    indices = tuple(reversed(range(8)))
    assert lead_third_queue(indices, 5) == (7, 6, 5, 4, 2, 3, 1, 0)
    for sequence, pos in ((indices[:-1], 5), (indices, 3), (indices, 6)):
        with pytest.raises(ValueError, match="third of four equal queues"):
            lead_third_queue(sequence, pos)


def _check_peerless_distribution() -> None:
    modules = (
        "tests/factions/chaos_daemons/integration/test_epidemius_v1008.py",
        "tests/factions/world_eaters/integration/test_december_maulerfiend.py",
        "tests/factions/chaos_daemons/integration/test_discordant_disruption_v1008.py",
    )
    groups = {
        module: [f"{module}::test_{i}" for i in range(size)]
        for module, size in zip(modules, (15, 11, 10), strict=True)
    }
    groups[modules[0]][0] = f"{modules[0]}::test_fresh_threshold_after_full_reset"
    peerless = f"{planner.EC_MUSTER_MODULE}::test_peerless_two_round_restore_and_replay"
    plague = (
        "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
        "::test_mono_god_legions_play_two_rounds_on_official_layout[plague-vs-excess]"
    )
    batches = [[f"tests/test_{i}.py"] for i in range(12)]
    batches[8].extend([peerless, *sorted(planner.FIXTURE_REUSE_GROUPS[1]), *modules])
    batches[11].append(plague)
    transfer = planner.peerless_transfer
    before = [batch.copy() for batch in batches]
    assert transfer(batches, groups, {}) == modules
    assert batches == before
    assert not transfer(batches[:-1], groups, {})
    for module in modules:
        assert not transfer(batches, groups, {groups[module][-1]: 0.0})
        assert not transfer(batches, groups | {module: groups[module][1:]}, {})
    for eligible, donor, receiver in (
        (False, 1900.0, 1500.0),
        (True, 1900.0, 1900.0),
        (True, 2800.0, 2700.0),
        (True, 1900.0, 1500.0),
    ):
        trial = [batch.copy() for batch in before]

        def allowed(bundle: tuple[str, ...], index: int, ok: bool = eligible) -> bool:
            assert (bundle, index) == (modules, 11)
            return ok

        def score(
            bundle: tuple[str, ...], index: int, loads: tuple[float, float] = (donor, receiver)
        ) -> tuple[float, float, int]:
            assert (bundle, index) in (((), 8), (modules, 11))
            return (loads[index == 11], 0.0, index)

        planner.apply_peerless_transfer(trial, groups, {}, allowed, score)
        expected = [batch.copy() for batch in before]
        if eligible and receiver == 1500.0:
            expected[8] = [name for name in expected[8] if name not in modules]
            expected[11].extend(modules)
        assert trial == expected

    for selector in before[8][1:]:
        batches[8] = [name for name in before[8] if name != selector]
        assert not transfer(batches, groups, {})
    batches[8] = before[8]
    for selector in (planner.EC_COURT_MODULE, planner.EC_RAPID_REPLAY, SERIAL_BEHAVIORAL_CASE):
        batches[11] = [plague, selector]
        assert not transfer(batches, groups, {})
    batches[11] = ["tests/test_other.py"]
    assert not transfer(batches, groups, {})


def _check_court_distribution() -> None:
    from scripts.build_test_shards import duration_worksteal_order

    court = planner.EC_COURT_MODULE
    cult = planner.CULT_MODULE
    replay = planner.EC_COURT_REPLAY
    plague = (
        "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
        "::test_mono_god_legions_play_two_rounds_on_official_layout[plague-vs-excess]"
    )
    groups = {court: sorted(planner.EC_COURT_CASES), cult: sorted(planner.CULT_CASES)}
    plan: list[list[str]] = [[] for _ in range(12)]
    plan[6] = [court, cult, planner.PRESERVE_SCENARIO_REPLAY_CASE]
    plan[11] = [plague, "tests/a.py"]
    assert planner.court_collision(plan, groups, {})
    assert not planner.court_collision(plan[:-1], groups, {})
    for index in (6, 11):
        for anchor in plan[index]:
            if anchor == "tests/a.py":
                continue
            changed = plan.copy()
            changed[index] = [s for s in plan[index] if s != anchor]
            assert not planner.court_collision(changed, groups, {})
    for module, cases in groups.items():
        assert not planner.court_collision(plan, groups | {module: cases[:-1]}, {})
        assert not planner.court_collision(plan, groups | {module: [*cases, "extra"]}, {})
        assert not planner.court_collision(plan, groups, {cases[0]: planner.DEFAULT_CASE_SECONDS})
    for conflict in (planner.EC_RAPID_REPLAY, SERIAL_BEHAVIORAL_CASE):
        assert not planner.court_collision([*plan[:-1], [plague, conflict]], groups, {})

    selectors = [court, *sorted(plan[11])]
    peers = tuple(f"tests/a.py::test_{i}" for i in range(19))
    nodes = (*groups[court], plague, *peers)
    hints = dict.fromkeys((*peers, plague), 10.0)
    priority = planner.court_priority(selectors, nodes, hints, 4)
    assert priority == replay
    assert planner.court_priority(sorted(selectors), nodes, hints, 4) is None
    assert planner.court_priority(selectors, nodes, hints, 3) is None
    assert planner.court_priority(selectors, nodes[1:], hints, 4) is None
    assert planner.court_priority(selectors, nodes, hints | {replay: 0.0}, 4) is None
    weights = case_weights(nodes, hints)
    normal = duration_worksteal_order(nodes, workers=4, selector_seconds=weights)
    promoted = duration_worksteal_order(
        nodes, workers=4, selector_seconds=weights, priority=priority
    )
    start = 0
    assert normal != promoted
    for remaining in range(4, 0, -1):
        end = start + (len(nodes) - start) // remaining
        chunk = list(normal[start:end])
        if nodes.index(replay) in chunk:
            chunk.remove(nodes.index(replay))
            chunk.insert(0, nodes.index(replay))
        assert list(promoted[start:end]) == chunk
        start = end


def _check_rapid_distribution(native_nodes: tuple[str, ...]) -> None:
    # Synthetic weights reproduce the four parallel families on lanes 9-12.
    matched, canonical = planner.FIXTURE_REUSE_GROUPS
    mono = "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
    game = f"{mono}::test_mono_god_legions_play_two_rounds_on_official_layout"
    plague = f"{game}[plague-vs-excess]"
    scintillating = f"{game}[scintillating-vs-excess]"
    rapid = f"{planner.EC_MUSTER_MODULE}::test_rapid_two_round_restore_and_replay"
    weights = {
        **dict.fromkeys((*native_nodes, SERIAL_BEHAVIORAL_CASE), 100.0),
        **dict.fromkeys(ISOLATED_TIMED_SMOKE_CASES, 1700.0),
        **dict.fromkeys(canonical, 500.0),
        **dict.fromkeys(matched, 200.0),
        scintillating: 650.0,
        plague: 600.0,
        rapid: 1500.0,
    }
    # An equally weighted independent peer witnesses the ordinary packing.
    peer = f"{planner.EC_MUSTER_MODULE}::test_control"
    control = {peer if node == rapid else node: weight for node, weight in weights.items()}
    before = assign_nodes(tuple(control), control, 12)
    assert set(before[11][1]) == {plague, peer}
    assert set(before[9][1]) == matched
    after = assign_nodes(tuple(weights), weights, 12)
    assert sorted(node for _, members in after for node in members) == sorted(weights)
    assert set(after[11][1]) == {plague}
    assert set(after[9][1]) == matched | {rapid}
    for index in set(range(12)) - {9, 11}:
        assert before[index] == after[index]

    # A different donor family must retain its ordinary assignment.
    swapped = {**weights, plague: 650.0, scintillating: 600.0}
    assert set(assign_nodes(tuple(swapped), swapped, 12)[11][1]) == {scintillating, rapid}
    # Do not stack a second EC replay or overfill the receiver.
    crowded = {
        **weights,
        f"{planner.EC_MUSTER_MODULE}::test_december_ec_second_layout_restore_and_replay": 1400.0,
        f"{planner.EC_MUSTER_MODULE}::test_peerless_two_round_restore_and_replay": 1200.0,
    }
    assert set(assign_nodes(tuple(crowded), crowded, 12)[11][1]) == {plague, rapid}
    oversized = {**weights, rapid: 2800.0}
    assert set(assign_nodes(tuple(oversized), oversized, 12)[11][1]) == {plague, rapid}


def _check_shard_11_distribution(native_nodes: tuple[str, ...]) -> None:
    # Reproduce the run 49501740805 collision with synthetic weights. The three
    # filler modules equalize the parallel lanes before the small selectors land.
    brazen = planner.BRAZEN_BUTCHERS_SMOKE_CASE
    berzerkers = planner.BERZERKERS_MEATGRINDER_SMOKE_CASE
    other_smokes = sorted(ISOLATED_TIMED_SMOKE_CASES - {brazen, berzerkers})
    second = f"{planner.EC_MUSTER_MODULE}::test_december_ec_second_layout_restore_and_replay"
    training = "tests/infrastructure/adapters/test_training_admission.py"
    binding = "tests/factions/chaos_daemons/unit/test_mono_god_legion_bindings.py::test_binding"
    layout = (
        "tests/infrastructure/missions/unit/test_step5g_pairing_certification_layout_c.py::test_c"
    )
    cult = "tests/factions/world_eaters/integration/test_cult_destruction.py"
    paid = {f"{cult}::test_paid_destruction_window[{case}]" for case in ("drawn", "vengeance")}
    to_four = {binding, layout}
    to_eight = {f"{training}::test_a", f"{training}::test_b", *paid}
    mono = "tests/factions/chaos_daemons/integration/test_mono_god_legions_two_rounds.py"
    game = f"{mono}::test_mono_god_legions_play_two_rounds_on_official_layout"
    weights = {
        **dict.fromkeys(native_nodes, 5.0),
        SERIAL_BEHAVIORAL_CASE: 1300.0,
        **dict.fromkeys(other_smokes[:2], 1600.0),
        **dict.fromkeys(other_smokes[2:], 1300.0),
        berzerkers: 1400.0,
        brazen: 1200.0,
        **dict.fromkeys(planner.FIXTURE_REUSE_GROUPS[0] | planner.FIXTURE_REUSE_GROUPS[1], 750.0),
        f"{game}[plague-vs-excess]": 620.0,
        f"{game}[scintillating-vs-excess]": 625.0,
        (
            "tests/factions/chaos_daemons/integration/test_daemons_two_rounds.py"
            "::test_monster_mash_and_cavalcade_play_two_rounds"
        ): 520.0,
        (
            "tests/infrastructure/adapters/test_normal_move_scenario.py"
            "::test_normal_move_json_restore_exact_replay_and_closed_receipt"
        ): 580.0,
        (
            "tests/infrastructure/adapters/test_opposing_shooter_scenario.py"
            "::test_exact_pair_shooter_diagnostics_and_ordinary_opposing_attack_replay"
        ): 580.0,
        second: 700.0,
        **{f"tests/test_fill_{i}.py::test_x": 600.0 for i in range(3)},
        **dict.fromkeys(to_four | to_eight, 1.0),
    }
    before = {**weights, brazen: 1400.0, berzerkers: 1200.0}
    original = assign_nodes(tuple(before), before, 12)
    moved = to_four | to_eight
    assert moved <= set(original[10][1])
    plan = assign_nodes(tuple(weights), weights, 12)
    assert plan == assign_nodes(tuple(reversed(weights)), weights, 12)
    assert sorted(n for _, members in plan for n in members) == sorted(weights)
    assert set(plan[3][1]) == {berzerkers, *to_four}
    assert set(plan[7][1]) == {brazen, *to_eight}
    assert cult in plan[7][0]
    assert paid.isdisjoint(plan[7][0])
    assert set(plan[10][1]) == set(original[10][1]) - moved
    for index in set(range(12)) - {3, 7, 10}:
        assert plan[index] == original[index]

    # A receiver over budget, a changed replay or a changed donor group
    # must leave the entire transfer unapplied.
    for changed in (
        {**weights, **dict.fromkeys(other_smokes[:2], 2800.0), berzerkers: 2700.0},
        {**weights, f"{cult}::test_extra": 1.0},
        {("tests/test_other.py::test_c" if n == layout else n): w for n, w in weights.items()},
        {("tests/test_peer.py::test_game" if n == second else n): w for n, w in weights.items()},
    ):
        assert moved.intersection(changed) <= set(assign_nodes(tuple(changed), changed, 12)[10][1])


def _check_final_planner_constraints(nodes: tuple[str, ...]) -> None:
    # Reproduce the full seven-smoke/four-heavy-lane shape, including both
    # reuse families. The former five- and six-case cliques could not fit it.
    extras = {
        name
        for pair in (*planner.EXPENSIVE_SELECTOR_PAIRS, *planner.CONTENDING_SMOKE_SELECTORS)
        for name in pair
        if "::" in name
    } | {name for reuse in planner.FIXTURE_REUSE_GROUPS for name in reuse}
    muster = planner.EC_MUSTER_REPLAY
    rapid = f"{planner.EC_MUSTER_MODULE}::test_rapid_two_round_restore_and_replay"
    inventory = tuple(sorted(set(nodes) | extras | {muster, rapid}))
    root = Path(__file__).resolve().parents[2]
    observed = timing_hints(root / "ci/test_shards/durations.json") | timing_hints(
        root / "ci/behavioral-hosted-timing-hints.json"
    )
    # The scheduled first layout fits beside the mirror. A larger future
    # observation must still respect the ordinary admission check.
    scheduled = {**observed, muster: 522.575}
    preferred = assign_nodes(inventory, scheduled, 12)
    assert muster in preferred[0][0]
    assert rapid not in preferred[0][1]
    assert planner.EC_MUSTER_MODULE not in {s for selectors, _ in preferred for s in selectors}
    oversized = assign_nodes(inventory, {**observed, muster: 1500.0}, 12)
    assert muster not in oversized[0][1]
    assert sum(muster in members for _, members in oversized) == 1
    for hints in ({}, dict.fromkeys(inventory, 0.0), observed, scheduled):
        plan = assign_nodes(inventory, hints, 12)
        assert plan == assign_nodes(
            tuple(reversed(inventory)), dict(reversed(tuple(hints.items()))), 12
        )
        assert sorted(node for _, members in plan for node in members) == list(inventory)
        assignments = [list(selectors) for selectors, _ in plan]
        expected = {name for batch in assignments for name in batch}
        planner._validate_assignments(assignments, expected)  # pyright: ignore[reportPrivateUsage]
        for left, right in (*planner.EXPENSIVE_SELECTOR_PAIRS, *planner.CONTENDING_SMOKE_SELECTORS):
            assert not any(left in batch and right in batch for batch in assignments)
        for reuse in planner.FIXTURE_REUSE_GROUPS:
            assert any(reuse <= set(batch) for batch in assignments)
        serial = ISOLATED_TIMED_SMOKE_CASES | {SERIAL_BEHAVIORAL_CASE}
        assert all(len(serial.intersection(batch)) <= 1 for batch in assignments)
        cohort = covered_native_checkpoint_cohort()
        assert sum(cohort <= set(batch) for batch in assignments) == 1
        # Deliberately corrupt the completed plan: inventory alone used to
        # accept late pair swaps, smoke collisions and split checkpoint groups.
        for left, right in (
            planner.EXPENSIVE_SELECTOR_PAIRS[2],
            (COURT_SPECTACLE_SMOKE_CASE, planner.EXPENSIVE_SELECTOR_PAIRS[2][0]),
            tuple(sorted(name for name in inventory if "feasible_gaps[" in name))[:2],
            tuple(sorted(ISOLATED_TIMED_SMOKE_CASES))[:2],
            (next(iter(cohort - {SERIAL_BEHAVIORAL_CASE})), SERIAL_BEHAVIORAL_CASE),
        ):
            broken = [batch.copy() for batch in assignments]
            source = next(batch for batch in broken if right in batch)
            destination = next(batch for batch in broken if left in batch)
            if source is destination:
                destination = next(batch for batch in broken if batch is not source)
            source.remove(right)
            destination.append(right)
            with pytest.raises(ValueError, match="Behavioral"):
                planner._validate_assignments(broken, expected)  # pyright: ignore[reportPrivateUsage]
        split = [batch.copy() for batch in assignments]
        consumer = sorted(planner.FIXTURE_REUSE_GROUPS[1])[0]
        next(batch for batch in split if consumer in batch).remove(consumer)
        split.append([consumer])
        with pytest.raises(ValueError, match="split a shared fixture group"):
            planner._validate_assignments(split, expected)  # pyright: ignore[reportPrivateUsage]
        duplicated = [batch.copy() for batch in assignments]
        duplicated[0].append(duplicated[0][0])
        with pytest.raises(ValueError, match="exactly once"):
            planner._validate_assignments(duplicated, expected)  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(ValueError, match="Not enough behavioral shards"):
        assign_nodes(inventory, observed, 11)


@pytest.mark.parametrize(
    ("smoke", "neighbor"),
    [
        (
            "tests/factions/world_eaters/integration/test_berzerkers_two_rounds.py"
            "::test_berzerkers_plays_two_rounds_on_official_meatgrinder_layout",
            "tests/factions/emperors_children/integration/test_court_spectacle_two_rounds.py"
            "::test_court_spectacle_plays_two_rounds_on_official_layout",
        ),
        (
            "tests/factions/aeldari/integration/test_anvanth_two_rounds.py"
            "::test_anvanth_plays_two_rounds_on_official_reconnaissance_layout",
            "tests/infrastructure/adapters/test_preserve_scenario.py"
            "::test_preserve_prefix_persists_replays_and_rejects_changed_closed_evidence",
        ),
    ],
)
def test_full_roster_smokes_are_separated_from_contending_workloads(
    smoke: str, neighbor: str
) -> None:
    cohort = covered_native_checkpoint_cohort()
    checkpoints = (
        SERIAL_BEHAVIORAL_CASE,
        *(f"{owner}::test_checkpoint" for owner in sorted(cohort - {SERIAL_BEHAVIORAL_CASE})),
    )
    durations = {
        **dict.fromkeys(checkpoints, 200.0),
        "tests/factions/test_a.py::test_game": 160.0,
        "tests/factions/test_b.py::test_game": 120.0,
        smoke: 100.0,
        neighbor: 25.0,
    }

    plan = assign_nodes(tuple(durations), durations, 4)

    assert sorted(node for _, members in plan for node in members) == sorted(durations)
    assert sum(cohort <= set(selectors) for selectors, _ in plan) == 1
    assert all(not {smoke, neighbor} <= set(members) for _, members in plan)


def _performance_checkout(checkout: Path) -> Path:
    checkout.mkdir()
    _git(checkout, "init", "-q")
    operation_map = Path("docs/performance/policy-v3/operation-map.json")
    _write(
        checkout,
        operation_map.as_posix(),
        (Path(__file__).resolve().parents[2] / operation_map).read_text(encoding="utf-8"),
    )
    return checkout


def _check_faction_batch_and_offline_generators(checkout: Path) -> None:
    edition = "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th"
    hot_owner = f"{edition}/thousand_sons/army_rule.py"
    catalog_generator = "tools/generate_berzerkers_development_catalog.py"
    matrix_generator = "tools/generate_ability_support_matrix.py"
    generator_changes = (catalog_generator, matrix_generator)
    _write(checkout, hot_owner, "def ritual_targets(targets):\n    return tuple(targets)\n")
    for path in generator_changes:
        _write(checkout, path, "def main():\n    return ()\n")
    base = _commit(checkout)
    faction_changes = (
        f"{edition}/aeldari/detachments/aspect_host/stratagems.py",
        "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
        "aeldari_current_2026_11.py",
        "FACTION_INTEGRATION.md",
        "docs/factions/aeldari.md",
        "data/generated/ability_coverage/aeldari_datasheet_semantic_coverage.json",
        "tools/cross_source_semantic_equivalence.py",
        "tools/generate_faction_content_scaffold.py",
        "tests/factions/aeldari/unit/test_aeldari_army_rule.py",
    )
    for path in faction_changes:
        _write(checkout, path)
    for path in generator_changes:
        _write(
            checkout,
            path,
            "def main():\n    return ()\n\ndef _fixture_metadata():\n    return 'draft'\n",
        )
    faction_head = _commit(checkout)
    receipt = skip_receipt(checkout, base, faction_head)
    assert receipt is not None
    assert receipt["status"] == "skipped"
    assert receipt["changed_paths"] == sorted((*faction_changes, *generator_changes))
    assert not (checkout / "docs/performance/change-assessment.json").exists()

    _write(checkout, hot_owner, "def ritual_targets(targets):\n    return tuple(sorted(targets))\n")
    mixed_head = _commit(checkout)
    assert skip_receipt(checkout, base, mixed_head) is None

    _write(checkout, catalog_generator, "def main():\n    return ('changed',)\n")
    generator_head = _commit(checkout)
    assert skip_receipt(checkout, mixed_head, generator_head) is None

    for path in ("tools/generate_factions.py", "tools/nested/generate_faction_catalog.py"):
        _write(checkout, path)
        head = _commit(checkout)
        assert skip_receipt(checkout, generator_head, head) is None, path
        generator_head = head


def test_performance_scope_checks_all_changes_rename_endpoints_and_removals(tmp_path: Path) -> None:
    checkout = _performance_checkout(tmp_path / "checkout")
    hot = "src/warhammer40k_core/geometry/kernel.py"
    rules = "src/warhammer40k_core/rules/source_packages/pack.json"
    _write(checkout, hot)
    _write(checkout, rules, "{}")
    base = _commit(checkout)
    _write(checkout, "tests/factions/test_pack.py")
    _write(checkout, "src/warhammer40k_core/ai/policy.py")
    (checkout / rules).unlink()
    feature = _commit(checkout)
    receipt = skip_receipt(checkout, base, feature)
    assert receipt is not None
    assert receipt["status"] == "skipped"
    assert receipt["changed_paths"] == [
        "src/warhammer40k_core/ai/policy.py",
        rules,
        "tests/factions/test_pack.py",
    ]
    renamed = "tests/factions/test_moved.py"
    _git(checkout, "mv", hot, renamed)
    _write(checkout, "data/new-faction.json", "{}")
    mixed = _commit(checkout)
    assert skip_receipt(checkout, feature, None) is None
    artifact = tmp_path / "artifact"
    _write(artifact, "performance/performance-smoke.json", json.dumps(receipt))
    with pytest.raises(EvidenceError, match="Incorrect performance scope receipt"):
        validate_performance(
            artifact, {}, {"base": feature, "pr_head": "", "checkout": mixed}, checkout
        )
    added_hot = "src/warhammer40k_core/engine/lifecycle.py"
    _write(checkout, added_hot)
    before_remove = _commit(checkout)
    (checkout / added_hot).unlink()
    after_remove = _commit(checkout)
    assert skip_receipt(checkout, before_remove, None) is None
    _write(checkout, "new-runtime-owner.py")
    with pytest.raises(ValueError, match="clean committed checkout"):
        skip_receipt(checkout, before_remove, None)
    unknown = _commit(checkout)
    assert skip_receipt(checkout, after_remove, None) is None

    shared = "src/warhammer40k_core/engine/faction_content/runtime.py"
    pack = "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/rules.py"
    _write(checkout, pack)
    faction_only = _commit(checkout)
    assert skip_receipt(checkout, unknown, None) is not None
    _write(checkout, shared)
    runtime = _commit(checkout)
    assert skip_receipt(checkout, faction_only, None) is None
    with pytest.raises(ValueError, match="base distinct"):
        skip_receipt(checkout, runtime, None)
    forged: dict[str, object] = {
        **receipt,
        "checkout_head": runtime,
        "base_revision": runtime,
        "changed_paths": [],
    }
    _write(artifact, "performance/performance-smoke.json", json.dumps(forged))
    with pytest.raises(EvidenceError, match="Performance base equals checkout"):
        validate_performance(
            artifact, {}, {"base": runtime, "pr_head": "", "checkout": runtime}, checkout
        )

    registry = "src/warhammer40k_core/rules/source_authority_registry.json"
    loader = registry.removesuffix(".json") + ".py"
    pin_assignment = 'EXPECTED_SOURCE_AUTHORITY_REGISTRY_SHA256 = (\n    "{}"\n)\n'

    def update_registry(payload: str) -> str:
        _write(checkout, registry, payload)
        pin = hashlib.sha256((checkout / registry).read_bytes()).hexdigest()
        _write(checkout, loader, pin_assignment.format(pin))
        return _commit(checkout)

    registry_base = update_registry('{"entries": []}')
    revision = update_registry('{"entries": ["faction"]}')
    assert skip_receipt(checkout, registry_base, None) is not None
    _write(checkout, registry, '{"entries": ["no-matching-pin"]}')
    _write(checkout, loader, pin_assignment.format("0" * 64))
    _commit(checkout)
    assert skip_receipt(checkout, revision, None) is None
    _check_mandatory_scope_precedence(checkout)
    _check_faction_batch_and_offline_generators(_performance_checkout(tmp_path / "faction-batch"))


def _check_mandatory_scope_precedence(checkout: Path) -> None:
    edition = "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th"
    ritual = f"{edition}/thousand_sons/army_rule.py"
    generated = f"{edition}/generated_manifest.py"
    table = '_CURRENT_FACTION_MODULE_PATHS = {"test": f"{_BASE}.test.manifest"}\n'
    index = "def _execution_record_index(records):\n    return tuple(records)\n"
    _write(checkout, ritual, "def ritual_targets(targets):\n    return tuple(targets)\n")
    _write(checkout, generated, table + index)
    base = _commit(checkout)

    _write(checkout, f"{edition}/world_eaters/manifest.py", "CONTENT_ID = 'fixture'\n")
    updated_table = table.replace(".test.manifest", ".updated.manifest")
    _write(checkout, generated, updated_table + index)
    pack = _commit(checkout)
    assert skip_receipt(checkout, base, pack) is not None

    _write(checkout, ritual, "def ritual_targets(targets):\n    return tuple(sorted(targets))\n")
    _write(checkout, "data/ritual.json", "{}")
    mixed = _commit(checkout)
    assert skip_receipt(checkout, pack, mixed) is None

    updated_index = index.replace("tuple(records)", "tuple(sorted(records))")
    _write(checkout, generated, updated_table + updated_index)
    shared_algorithm = _commit(checkout)
    assert skip_receipt(checkout, mixed, shared_algorithm) is None

    _write(
        checkout,
        generated,
        updated_table.replace(".updated.manifest", ".new.manifest") + updated_index,
    )
    output_only = _commit(checkout)
    assert skip_receipt(checkout, shared_algorithm, output_only) is not None


def test_current_comparison_binds_generated_contracts_compactly_without_scope_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git(tmp_path, "init", "-q")
    monkeypatch.setattr(content, "_SHARED", frozenset({"uv.lock"}))
    _write(tmp_path, "uv.lock", "shared")
    _write(tmp_path, ".gitignore", "*.generated\n")
    _write(tmp_path, "contracts/examples/example.json", '{"result":1}')
    base = _commit(tmp_path)
    _write(tmp_path, "contracts/examples/example.json", '{"result":2}')
    _commit(tmp_path)
    binding = content.comparison_inputs(tmp_path, base=base, head_input_digest="current-inputs")
    trees = object_value(binding["contract_trees_sha256"])
    assert trees["base"] != trees["head"]
    assert "sides" not in binding
    inventories = object_value(binding["inventories_sha256"])
    content.validate_physical_inventory(tmp_path, inventories["head"])
    generated = "data/armies/input.generated"
    _write(tmp_path, generated)
    assert not _git(tmp_path, "status", "--porcelain")
    with pytest.raises(ValueError, match="physical input inventory"):
        content.validate_physical_inventory(tmp_path, inventories["head"])
    with pytest.raises(ValueError, match="physical input inventory"):
        content.comparison_inputs(tmp_path, base=base, head_input_digest="current-inputs")
    (tmp_path / generated).unlink()
    content.validate_physical_inventory(tmp_path, inventories["head"])
    observations = {side: [digest] * 3 for side, digest in trees.items()}
    content.validate_generated_evidence(observations, binding)
    expanded, internal_binding = content.budget_evidence(
        tmp_path,
        {"input_binding": binding, "generated_output_binding": observations},
        binding,
        base=base,
    )
    assert expanded["input_binding"] == internal_binding
    assert internal_binding["schema"] == "tool-input-roles-v4"
    observations["head"][0] = trees["base"]
    with pytest.raises(ValueError, match="Three complete matching generated trees"):
        content.validate_generated_evidence(observations, binding)
    _write(tmp_path, "uv.lock", "drift")
    _commit(tmp_path)
    with pytest.raises(ValueError, match="same harness and dependencies"):
        content.comparison_inputs(tmp_path, base=base, head_input_digest="different-inputs")


def test_weekly_timing_refresh_requires_the_complete_collected_nodes(tmp_path: Path) -> None:
    nodes = {}
    timed_shards = dict(enumerate(sorted(ISOLATED_TIMED_SMOKE_CASES), 1))
    for index in range(1, 13):
        node = f"tests/factions/test_rule_{index}.py::test_current"
        planned: list[str] = []
        if index != 2:
            planned.append(node)
            nodes[node] = float(index)
            _write(
                tmp_path,
                f"reports/behavior-shard-{index}.xml",
                f'<testsuite tests="1"><testcase classname="tests.factions.test_rule_{index}" '
                f'name="test_current" time="{index}"/></testsuite>',
            )
        if index in timed_shards:
            timed = timed_shards[index]
            module, _, test = timed.partition("::")
            namespace = module.removesuffix(".py").replace("/", ".")
            planned.append(timed)
            nodes[timed] = float(index + 20)
            _write(
                tmp_path,
                f"reports/behavior-shard-{index}-isolated-smokes.xml",
                f'<testsuite tests="1"><testcase classname="{namespace}" '
                f'name="{test}" time="{index + 20}"/></testsuite>',
            )
        _write(tmp_path, f"plan/shard-{index}.json", json.dumps(planned))
    output = tmp_path / "durations.json"
    refresh_hints(
        tmp_path / "reports", tmp_path / "plan", output, "trusted scheduled fixture", shard_count=12
    )
    assert timing_hints(output) == nodes
    report = tmp_path / "reports/behavior-shard-12.xml"
    report.write_text(
        report.read_text(encoding="utf-8").replace('name="test_current"', 'name="test_drift"'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="differ in behavioral node membership"):
        refresh_hints(
            tmp_path / "reports",
            tmp_path / "plan",
            output,
            "trusted scheduled fixture",
            shard_count=12,
        )
    assert timing_hints(output) == nodes


@pytest.fixture
def weekly_16_nodes(tmp_path: Path) -> dict[str, float]:
    isolated = dict(enumerate(sorted(ISOLATED_TIMED_SMOKE_CASES), 1))
    assert len(isolated) == 7
    isolated[16] = SERIAL_BEHAVIORAL_CASE
    nodes: dict[str, float] = {}
    for index in range(1, 17):
        ordinary = f"tests/factions/test_rule_{index}.py::test_current"
        reports = {"": ordinary}
        if index in isolated:
            lane = "mirror" if index == 16 else "smokes"
            reports[f"-isolated-{lane}"] = isolated[index]
        _write(tmp_path, f"plan/shard-{index}.json", json.dumps(list(reports.values())))
        for suffix, node in reports.items():
            module, _, name = node.partition("::")
            namespace = module.removesuffix(".py").replace("/", ".")
            seconds = float(index + (20 if suffix else 0))
            nodes[node] = seconds
            _write(
                tmp_path,
                f"reports/behavior-shard-{index}{suffix}.xml",
                f'<testsuite tests="1"><testcase classname="{namespace}" '
                f'name="{name}" time="{seconds}"/></testsuite>',
            )
    return nodes


def test_weekly_timing_refresh_includes_all_sixteen_shards_and_isolated_reports(
    tmp_path: Path, weekly_16_nodes: dict[str, float]
) -> None:
    reports = tmp_path / "reports"
    hashes = sorted(hashlib.sha256(path.read_bytes()).hexdigest() for path in reports.glob("*.xml"))
    assert len(hashes) == len(weekly_16_nodes) == 24
    output = tmp_path / "durations.json"
    refresh_hints(reports, tmp_path / "plan", output, "scheduled run", shard_count=16)
    assert json.loads(output.read_bytes()) == {
        "source": "scheduled run",
        "junit_sha256": hashes,
        "case_seconds": weekly_16_nodes,
    }
    assert timing_hints(output) == weekly_16_nodes


@pytest.mark.parametrize(
    ("defect", "error", "message"),
    [
        ("missing-manifest", ValueError, "complete"),
        ("extra-manifest", ValueError, "complete"),
        ("empty-manifest", ValueError, "disjoint nonempty"),
        ("duplicate-node", ValueError, "disjoint nonempty"),
        ("shared-node", ValueError, "disjoint nonempty"),
        ("missing-parallel", SystemExit, "Missing test files"),
        ("missing-smoke", SystemExit, "Missing test files"),
        ("missing-mirror", SystemExit, "Missing test files"),
        ("extra-report", ValueError, "unexpected"),
        ("duplicate-report", ValueError, "duplicated"),
        ("drift", ValueError, "differ in behavioral node membership"),
        ("failure", SystemExit, "unsuccessful cases"),
        ("error", SystemExit, "unsuccessful cases"),
        ("skipped", SystemExit, "unsuccessful cases"),
    ],
)
@pytest.mark.usefixtures("weekly_16_nodes")
def test_weekly_timing_refresh_preserves_cache_on_invalid_sixteen_shard_run(
    tmp_path: Path, defect: str, error: type[ValueError] | type[SystemExit], message: str
) -> None:
    reports = tmp_path / "reports"
    plan = tmp_path / "plan"
    manifest = plan / "shard-16.json"
    mirror = reports / "behavior-shard-16-isolated-mirror.xml"
    output = tmp_path / "durations.json"
    prior = b'{"source":"previous run","case_seconds":{"tests/old.py::test_old":5.0}}\n'
    output.write_bytes(prior)
    if defect == "missing-manifest":
        manifest.unlink()
    elif defect == "extra-manifest":
        (plan / "shard-17.json").write_bytes(manifest.read_bytes())
    elif defect == "empty-manifest":
        manifest.write_bytes(b"[]")
    elif defect == "duplicate-node":
        nodes = json.loads(manifest.read_bytes())
        manifest.write_text(json.dumps([*nodes, nodes[0]]), encoding="utf-8")
    elif defect == "shared-node":
        manifest.write_bytes((plan / "shard-15.json").read_bytes())
    elif defect == "missing-parallel":
        (reports / "behavior-shard-16.xml").unlink()
    elif defect == "missing-smoke":
        (reports / "behavior-shard-7-isolated-smokes.xml").unlink()
    elif defect == "missing-mirror":
        mirror.unlink()
    elif defect == "extra-report":
        (reports / "behavior-shard-17.xml").write_bytes(mirror.read_bytes())
    elif defect == "duplicate-report":
        _write(reports, f"duplicate/{mirror.name}", mirror.read_text(encoding="utf-8"))
    elif defect == "drift":
        mirror.write_bytes(mirror.read_bytes().replace(b'name="test_', b'name="test_drift_'))
    else:
        assert defect in {"failure", "error", "skipped"}
        xml = mirror.read_text(encoding="utf-8")
        mirror.write_text(xml.replace("/>", f"><{defect}/></testcase>"), encoding="utf-8")
    with pytest.raises(error, match=message):
        refresh_hints(reports, plan, output, "invalid run", shard_count=16)
    assert output.read_bytes() == prior
