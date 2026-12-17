"""Finite reviewed admission controls; synthetic documents are never measurements."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any

import pytest
from tools import performance_tool_inputs as inputs
from tools import performance_tool_inputs_v4 as scopes
from tools import source_scope_provenance as provenance
from tools.performance_policy import validate_comparison

from tests.code_quality.tool_input_history import projection_input, source_scope_projection_input
from tests.support.source_provenance import (
    historical_snapshot_inputs,
    historical_source_report,
    retired_identity_tokens,
)

ROOT = Path(__file__).resolve().parents[2]
SCOPE = scopes.registered_scope(scopes.EC_BASE)


def _inventories() -> tuple[dict[str, str], dict[str, str]]:
    common = dict.fromkeys(
        SCOPE.required | SCOPE.harness | {"src/real.py", "contracts/README.md"}, "a" * 64
    )
    return (
        common | dict.fromkeys(SCOPE.derived | (SCOPE.treatment - SCOPE.new_treatment), "b" * 64),
        common | dict.fromkeys(SCOPE.derived | SCOPE.treatment | SCOPE.control, "c" * 64),
    )


def _binding(before: dict[str, str], after: dict[str, str]) -> dict[str, Any]:
    return scopes.classify_inputs(
        spec=scopes.read_role_spec(ROOT, scope_base=SCOPE.base),
        base=before,
        head=after,
        base_revision=SCOPE.base,
        head_revision="d" * 40,
        head_input_digest="e" * 64,
        harness_base={p: after[p] for p in SCOPE.harness},
        harness_head={p: after[p] for p in SCOPE.harness},
    )


def _report() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    binding = _binding(*_inventories())
    specification = json.loads((ROOT / inputs.MAP_PATH).read_bytes())["families"][inputs.FAMILY]
    # Historical scope controls use their original detached declaration.
    specification["input_binding"] = {
        "schema": scopes.SCHEMA,
        "role_specification": SCOPE.spec_path,
    }
    side = {
        "runtime_build_id": "warhammer40k-core-v2:runtime-tree-sha256-v1:" + "a" * 64,
        "host": {
            "cpu": "synthetic",
            "memory_bytes": 1024,
            "logical_cpus": 4,
            "platform": "test",
            "python": "3.14.5",
            "role": "provisional",
        },
        "lock_sha256": "lock",
        "workload_sha256": "workload",
        "fixture_sha256": binding["common_sha256"],
        "samples": {"orphan-write-independent-check": [1.0, 1.0, 1.0]},
        "completed": True,
        "concurrency": 1,
        "coverage": False,
    }
    generated = {}
    for arm in ("base", "head"):
        tree = {
            path.removeprefix("contracts/"): digest
            for path, digest in binding["sides"][arm]["inventory"].items()
            if path.startswith("contracts/")
        }
        generated[arm] = [dict(tree) for _ in range(3)]
    report: dict[str, Any] = {
        "policy": "rules-engine-performance-v3",
        "family": inputs.FAMILY,
        "workload_id": inputs.WORKLOAD_ID,
        "base_revision": SCOPE.base,
        "head_runtime_build_id": side["runtime_build_id"],
        "head_input_digest": "e" * 64,
        "budget_profile": "current-change-relative-v1",
        "base": copy.deepcopy(side),
        "head": copy.deepcopy(side),
        "historical_failures": [],
        "input_binding": binding,
        "generated_output_binding": generated,
    }
    return report, specification, binding


def _validate(
    report: dict[str, Any], specification: dict[str, Any], binding: dict[str, Any]
) -> None:
    scopes.validate_scope_binding(str(report["base_revision"]), binding)
    validate_comparison(
        report,
        base=SCOPE.base,
        runtime_id=report["head_runtime_build_id"],
        input_digest="e" * 64,
        family=inputs.FAMILY,
        specification=specification,
        base_runtime_id=report["base"]["runtime_build_id"],
        expected_inputs={
            "lock_sha256": "lock",
            "workload_sha256": "workload",
            "fixture_sha256": binding["common_sha256"],
        },
        expected_binding=binding,
    )


def test_registered_scopes_preserve_original_spec_and_admit_closed_ec_scope() -> None:
    for base in (scopes.BASE, scopes.EC_BASE):
        scope = scopes.registered_scope(base)
        assert scopes.scope_for_specification(scope.spec_path) == scope
        assert (
            hashlib.sha256((ROOT / scope.spec_path).read_bytes()).hexdigest()
            == scope.spec_raw_sha256
        )
        assert (
            inputs.digest(scopes.read_role_spec(ROOT, scope_base=base))
            == scope.spec_canonical_sha256
        )
    assert scopes.registered_scope().base == scopes.BASE
    _validate(*_report())


@pytest.mark.parametrize("drift", ["base", "path", "raw", "role", "digest", "report_scope"])
def test_registered_scope_authentication_rejects_unknown_or_mutated_inputs(
    tmp_path: Path, drift: str
) -> None:
    def attempt() -> None:
        if drift == "base":
            scopes.registered_scope("f" * 40)
        elif drift == "path":
            scopes.scope_for_specification("docs/performance/policy-v3/unreviewed.json")
        elif drift == "raw":
            target = tmp_path / SCOPE.spec_path
            target.parent.mkdir(parents=True)
            target.write_bytes((ROOT / SCOPE.spec_path).read_bytes() + b"\n")
            scopes.read_role_spec(tmp_path, scope_base=SCOPE.base)
        elif drift == "role":
            spec: dict[str, Any] = scopes.read_role_spec(ROOT, scope_base=SCOPE.base)
            spec["control_plane"]["src/real.py"] = "Caller cannot reclassify runtime as a control."
            scopes.validate_spec(spec, scope_base=SCOPE.base)
        else:
            binding = _binding(*_inventories())
            if drift == "digest":
                binding["role_spec_sha256"] = "f" * 64
            scopes.validate_scope_binding(
                scopes.BASE if drift == "report_scope" else SCOPE.base, binding
            )

    with pytest.raises(ValueError, match=r"V4|v4"):
        attempt()


@pytest.mark.parametrize("drift", ["common", "missing", "new_treatment", "unknown", "harness"])
def test_registered_ec_scope_keeps_full_input_boundaries(drift: str) -> None:
    before, after = _inventories()
    if drift == "common":
        after["src/real.py"] = "f" * 64
    elif drift == "missing":
        del after["uv.lock"]
    elif drift == "new_treatment":
        before[next(iter(SCOPE.new_treatment))] = "f" * 64
    elif drift == "unknown":
        after["data/new-unreviewed.json"] = "f" * 64
    else:
        after["tests/timing_plugin.py"] = "f" * 64
    with pytest.raises(ValueError, match=r"V4|True common"):
        _binding(before, after)


@pytest.mark.parametrize(("side", "index"), [(s, n) for s in ("base", "head") for n in range(3)])
@pytest.mark.parametrize("missing", ["tree", "sample"])
def test_registered_scope_requires_every_real_sample_and_complete_tree(
    side: str, index: int, missing: str
) -> None:
    report, specification, binding = _report()
    if missing == "tree":
        report["generated_output_binding"][side][index].popitem()
    else:
        report[side]["samples"]["orphan-write-independent-check"].pop(index)
    with pytest.raises(ValueError, match=r"samples missing|complete exact generated trees"):
        _validate(report, specification, binding)


def test_registered_inventory_scans_ignored_source_and_rejects_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "src/warhammer40k_core"
    package.mkdir(parents=True)
    (package / "ignored.json").write_text("source bytes")

    def empty_git(command: list[str], *, cwd: Path) -> bytes:
        assert command[:2] == ["git", "ls-files"]
        assert cwd == tmp_path
        return b""

    monkeypatch.setattr("tools.performance_tool_inputs_v4.subprocess.check_output", empty_git)
    inventory, blobs = scopes.current_inventory(tmp_path, scope_base=SCOPE.base)
    assert inventory.keys() == blobs.keys() == {"src/warhammer40k_core/ignored.json"}
    (package / "alias.json").symlink_to("ignored.json")
    with pytest.raises(ValueError, match="regular files"):
        scopes.current_inventory(tmp_path, scope_base=SCOPE.base)


def _provenance_report() -> dict[str, Any]:
    """Complete binding fixture models the future six-tree document before measurement."""
    report, _, _ = _report()
    binding = report["input_binding"]
    historical = historical_snapshot_inputs()
    binding["common"].update(historical)
    for side in ("base", "head"):
        binding["sides"][side]["inventory"].update(historical)
    return report


@pytest.mark.parametrize("kind", ["overlay", "spec", "report"])
def test_registered_provenance_projects_only_exact_historical_context(kind: str) -> None:
    path = (
        ROOT
        / {"overlay": provenance.EC_OVERLAY, "spec": SCOPE.spec_path, "report": SCOPE.report_path}[
            kind
        ]
    )
    raw = json.dumps(_provenance_report()).encode() if kind == "report" else path.read_bytes()
    original = bytes(raw)
    text = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
    assert text is not None
    assert not any(token in text for token in retired_identity_tokens())
    assert raw == original
    assert (
        provenance.registered_provenance_text(
            ROOT, ROOT / "docs/unregistered.json", raw, historical_snapshot_inputs
        )
        is None
    )


@pytest.mark.parametrize("drift", ["base", "binding", "historical_hash", "omission", "adjacent"])
def test_registered_report_provenance_rejects_drift_and_retains_adjacent_identity(
    drift: str,
) -> None:
    report = _provenance_report()
    if drift == "base":
        report["base_revision"] = scopes.BASE
    elif drift == "binding":
        report["input_binding"]["role_spec_sha256"] = "f" * 64
    elif drift in {"historical_hash", "omission"}:
        inventory = report["input_binding"]["common"]
        path = next(iter(historical_snapshot_inputs()))
        if drift == "omission":
            del inventory[path]
        else:
            inventory[path] = "f" * 64
    else:
        report["unreviewed_active_identity"] = retired_identity_tokens()[0]
    raw = json.dumps(report).encode()
    if drift == "adjacent":
        text = provenance.registered_provenance_text(
            ROOT, ROOT / SCOPE.report_path, raw, historical_snapshot_inputs
        )
        assert text is not None
        assert retired_identity_tokens()[0] in text
    else:
        with pytest.raises(ValueError, match=r"V4|Registered"):
            provenance.registered_provenance_text(
                ROOT, ROOT / SCOPE.report_path, raw, historical_snapshot_inputs
            )


@pytest.mark.parametrize("relative", [provenance.EC_OVERLAY, SCOPE.spec_path])
def test_registered_exact_artifacts_reject_any_byte_drift(relative: str) -> None:
    path = ROOT / relative
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        provenance.registered_provenance_text(
            ROOT, path, path.read_bytes() + b"\n", historical_snapshot_inputs
        )


def test_old_scope_binding_is_retained_but_cannot_qualify_new_scope() -> None:
    report = historical_source_report()
    binding = report["input_binding"]
    specification = json.loads((ROOT / inputs.MAP_PATH).read_bytes())["families"][inputs.FAMILY]
    specification["input_binding"] = {
        "schema": scopes.SCHEMA,
        "role_specification": scopes.SPEC_PATH,
    }
    scopes.validate_scope_binding(scopes.BASE, binding)
    validate_comparison(
        report,
        base=scopes.BASE,
        runtime_id=report["head_runtime_build_id"],
        input_digest=report["head_input_digest"],
        family=inputs.FAMILY,
        specification=specification,
        base_runtime_id=report["base"]["runtime_build_id"],
        expected_inputs={
            key: report["head"][key] for key in ("lock_sha256", "workload_sha256", "fixture_sha256")
        },
        expected_binding=binding,
    )
    with pytest.raises(ValueError, match="exact registered scope"):
        scopes.validate_scope_binding(SCOPE.base, binding)


def test_provenance_registration_is_immutable_and_resolves_all_closed_contexts() -> None:
    record = provenance.PROVENANCE_RECORDS[0]
    for path in (record.overlay_path, SCOPE.spec_path, SCOPE.report_path):
        assert provenance.registered_provenance_context(path) == (record, SCOPE)
    assert provenance.registered_provenance_context("docs/unregistered.json") is None
    with pytest.raises(FrozenInstanceError):
        object.__getattribute__(record, "__setattr__")("scope_base", scopes.BASE)


@pytest.mark.parametrize("collision", ["overlay", "spec", "report", "duplicate"])
def test_provenance_registration_rejects_ambiguous_contexts(
    monkeypatch: pytest.MonkeyPatch, collision: str
) -> None:
    record = provenance.PROVENANCE_RECORDS[0]
    if collision == "duplicate":
        records = (record, record)
    else:
        other = scopes.registered_scope(scopes.BASE)
        path = {
            "overlay": record.overlay_path,
            "spec": SCOPE.spec_path,
            "report": SCOPE.report_path,
        }[collision]
        records = (record, replace(record, scope_base=other.base, overlay_path=path))
    monkeypatch.setattr(provenance, "PROVENANCE_RECORDS", records)
    with pytest.raises(ValueError, match="contexts must be unique"):
        provenance.registered_provenance_context(record.overlay_path)


def test_provenance_registration_rejects_unknown_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    record = provenance.PROVENANCE_RECORDS[0]
    monkeypatch.setattr(provenance, "PROVENANCE_RECORDS", (replace(record, scope_base="f" * 40),))
    with pytest.raises(ValueError, match="registered"):
        provenance.registered_provenance_context(record.overlay_path)


def _acts_scope(monkeypatch: pytest.MonkeyPatch) -> scopes.ReviewedScope:
    import sys

    scope = scopes.registered_scope(scopes.ACTS_BASE)
    monkeypatch.setattr(sys.modules[__name__], "SCOPE", scope)
    return scope


def test_acts_registered_scope_preserves_real_six_sample_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = _acts_scope(monkeypatch)
    assert scope.base == "2490faab2c41915c54eb26aed04902165fbfc042"
    assert scopes.scope_for_specification(scope.spec_path) == scope
    assert (
        inputs.digest(scopes.read_role_spec(ROOT, scope_base=scope.base))
        == scope.spec_canonical_sha256
    )
    assert scope.harness == scopes.registered_scope(scopes.EC_BASE).harness
    assert scope.required == scopes.registered_scope(scopes.EC_BASE).required
    _validate(*_report())
    for kind in ("spec", "report"):
        path = ROOT / (scope.spec_path if kind == "spec" else scope.report_path)
        raw = path.read_bytes() if kind == "spec" else json.dumps(_provenance_report()).encode()
        text = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
        assert text is not None
        assert not any(token in text for token in retired_identity_tokens())
    resolved = provenance.registered_provenance_context(scope.spec_path)
    assert resolved is not None
    assert resolved[0].overlay_path == ""
    assert resolved[1] == scope


@pytest.mark.parametrize(
    "drift", ["common", "missing", "new_treatment", "unknown", "harness", "role", "base", "hash"]
)
def test_acts_scope_rejects_input_and_role_drift(
    monkeypatch: pytest.MonkeyPatch, drift: str
) -> None:
    scope = _acts_scope(monkeypatch)
    before, after = _inventories()

    def attempt() -> None:
        if drift == "role":
            spec: dict[str, Any] = scopes.read_role_spec(ROOT, scope_base=scope.base)
            spec["control_plane"]["src/unreviewed.py"] = (
                "Unreviewed runtime cannot become control plane."
            )
            scopes.validate_spec(spec, scope_base=scope.base)
        elif drift in {"base", "hash"}:
            binding = _binding(before, after)
            if drift == "hash":
                binding["role_spec_sha256"] = "f" * 64
            scopes.validate_scope_binding(
                scopes.EC_BASE if drift == "base" else scope.base, binding
            )
        else:
            if drift == "common":
                after["src/real.py"] = "f" * 64
            elif drift == "missing":
                del after["uv.lock"]
            elif drift == "new_treatment":
                before[next(iter(scope.new_treatment))] = "f" * 64
            elif drift == "unknown":
                after["src/unreviewed.py"] = "f" * 64
            else:
                after["tests/timing_plugin.py"] = "f" * 64
            _binding(before, after)

    with pytest.raises(ValueError, match=r"V4|v4|True common"):
        attempt()


@pytest.mark.parametrize(
    ("side", "index"), [(side, index) for side in ("base", "head") for index in range(3)]
)
@pytest.mark.parametrize("missing", ["tree", "sample"])
def test_acts_scope_requires_all_six_samples_and_output_trees(
    monkeypatch: pytest.MonkeyPatch,
    side: str,
    index: int,
    missing: str,
) -> None:
    _acts_scope(monkeypatch)
    report, specification, binding = _report()
    if missing == "tree":
        report["generated_output_binding"][side][index].popitem()
    else:
        report[side]["samples"]["orphan-write-independent-check"].pop(index)
    with pytest.raises(ValueError, match=r"samples missing|complete exact generated trees"):
        _validate(report, specification, binding)


@pytest.mark.parametrize(
    "drift", ["raw", "binding", "historical_hash", "omission", "adjacent", "duplicate"]
)
def test_acts_comparison_only_provenance_is_exact_and_closed(
    monkeypatch: pytest.MonkeyPatch,
    drift: str,
) -> None:
    scope = _acts_scope(monkeypatch)
    if drift == "duplicate":
        monkeypatch.setattr(provenance, "COMPARISON_ONLY_SCOPE_BASES", (scope.base, scope.base))
        with pytest.raises(ValueError, match="contexts must be unique"):
            provenance.registered_provenance_context(scope.spec_path)
        return
    if drift == "raw":
        path = ROOT / scope.spec_path
        with pytest.raises(ValueError, match="exact reviewed bytes"):
            provenance.registered_provenance_text(
                ROOT, path, path.read_bytes() + b"\n", historical_snapshot_inputs
            )
        return
    report = _provenance_report()
    if drift == "binding":
        report["input_binding"]["role_spec_sha256"] = "f" * 64
    elif drift in {"historical_hash", "omission"}:
        inventory = report["input_binding"]["common"]
        reference = next(iter(historical_snapshot_inputs()))
        if drift == "omission":
            del inventory[reference]
        else:
            inventory[reference] = "f" * 64
    else:
        report["unreviewed_active_identity"] = retired_identity_tokens()[0]
    raw = json.dumps(report).encode()
    if drift == "adjacent":
        text = provenance.registered_provenance_text(
            ROOT, ROOT / scope.report_path, raw, historical_snapshot_inputs
        )
        assert text is not None
        assert retired_identity_tokens()[0] in text
    else:
        with pytest.raises(ValueError, match=r"V4|Registered"):
            provenance.registered_provenance_text(
                ROOT, ROOT / scope.report_path, raw, historical_snapshot_inputs
            )


def test_defiler_scope_preserves_closed_inputs_provenance_and_six_real_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    scope = scopes.registered_scope(scopes.DEFILER_BASE)
    monkeypatch.setattr(sys.modules[__name__], "SCOPE", scope)
    assert scope.base == "c15bd1564bd62a7c1ba9069a5ee6bbc7a6b94ce8"
    assert scope.new_treatment == frozenset()
    assert scope.harness == scopes.registered_scope(scopes.ACTS_BASE).harness
    assert scope.required == scopes.registered_scope(scopes.ACTS_BASE).required
    assert scopes.scope_for_specification(scope.spec_path) == scope
    assert (
        inputs.digest(scopes.read_role_spec(ROOT, scope_base=scope.base))
        == scope.spec_canonical_sha256
    )
    _validate(*_report())
    for side in ("base", "head"):
        for index in range(3):
            report, specification, binding = _report()
            report[side]["samples"]["orphan-write-independent-check"].pop(index)
            with pytest.raises(ValueError, match="samples missing"):
                _validate(report, specification, binding)
    before, after = _inventories()
    after["src/real.py"] = "f" * 64
    with pytest.raises(ValueError, match=r"True common|V4"):
        _binding(before, after)
    for kind in ("spec", "report"):
        path = ROOT / (scope.spec_path if kind == "spec" else scope.report_path)
        raw = path.read_bytes() if kind == "spec" else json.dumps(_provenance_report()).encode()
        text = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
        assert text is not None
        assert not any(token in text for token in retired_identity_tokens())
    context = provenance.registered_provenance_context(scope.spec_path)
    assert context is not None
    assert context[0].overlay_path == ""
    assert context[1] == scope


def test_current_ec_overlay_projects_only_exact_historical_base(tmp_path: Path) -> None:
    path = ROOT / provenance.CURRENT_EC_OVERLAY
    raw = path.read_bytes()
    projected = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
    assert projected is not None
    payload = json.loads(projected)
    assert "version" not in payload["base_source_package_id"]
    assert payload["target_edition"] == "warhammer-40000-11th"
    assert path.read_bytes() == raw
    assert (
        provenance.registered_provenance_text(
            ROOT, ROOT / "other-overlay.json", raw, historical_snapshot_inputs
        )
        is None
    )
    for mutation in ("base_source_package_id", "target_edition", "adjacent_identity"):
        changed = json.loads(raw)
        changed[mutation] = retired_identity_tokens()[0]
        with pytest.raises(ValueError, match="exact reviewed bytes"):
            provenance.registered_provenance_text(
                ROOT, path, json.dumps(changed).encode(), historical_snapshot_inputs
            )
    linked = tmp_path / provenance.CURRENT_EC_OVERLAY
    linked.parent.mkdir(parents=True)
    linked.symlink_to(path)
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        provenance.registered_provenance_text(tmp_path, linked, raw, historical_snapshot_inputs)


def test_sorcerer_overlay_projects_only_exact_historical_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.support.acts_preservation import defiler_provenance_predecessor

    path = ROOT / provenance.SORCERER_OVERLAY
    raw = path.read_bytes()
    projected = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
    assert projected is not None
    expected = json.loads(raw)
    del expected["base_source_package_id"]["version"]
    assert json.loads(projected) == expected
    assert not any(token in projected for token in retired_identity_tokens())
    assert path.read_bytes() == raw
    assert (
        provenance.registered_provenance_text(
            ROOT, ROOT / "unregistered-sorcerer-overlay.json", raw, historical_snapshot_inputs
        )
        is None
    )
    for mutation in ("base_source_package_id", "target_edition", "adjacent_identity"):
        changed = json.loads(raw)
        changed[mutation] = retired_identity_tokens()[0]
        with pytest.raises(ValueError, match="exact reviewed bytes"):
            provenance.registered_provenance_text(
                ROOT, path, json.dumps(changed).encode(), historical_snapshot_inputs
            )
    linked = tmp_path / provenance.SORCERER_OVERLAY
    linked.parent.mkdir(parents=True)
    linked.symlink_to(path)
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        provenance.registered_provenance_text(tmp_path, linked, raw, historical_snapshot_inputs)
    # Even a newly reviewed hash cannot hide an operative retired-edition token.
    operative = json.loads(raw)
    operative["operations"][0]["reason"] = retired_identity_tokens()[0]
    operative_raw = json.dumps(operative).encode()
    with monkeypatch.context() as scoped:
        scoped.setattr(
            provenance, "SORCERER_OVERLAY_SHA256", hashlib.sha256(operative_raw).hexdigest()
        )
        text = provenance.registered_provenance_text(
            ROOT, path, operative_raw, historical_snapshot_inputs
        )
        assert text is not None
        assert retired_identity_tokens()[0] in text
    helper = source_scope_projection_input(ROOT)
    assert hashlib.sha256(defiler_provenance_predecessor(helper)).hexdigest() == (
        "40ef539dc75aa669df54a099d7788b74ca68453c7ae18a1e009194c48a42f64a"
    )
    with pytest.raises(ValueError, match="registered edition provenance inputs changed"):
        defiler_provenance_predecessor(
            helper.replace(b"SORCERER_OVERLAY_SHA256", b"ALTERED_SORCERER_OVERLAY_SHA256")
        )


def test_aeldari_overlay_projects_only_exact_historical_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.support.acts_preservation import defiler_provenance_predecessor

    path = ROOT / provenance.AELDARI_OVERLAY
    raw = path.read_bytes()
    projected = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
    assert projected is not None
    expected = json.loads(raw)
    del expected["base_source_package_id"]["version"]
    assert json.loads(projected) == expected
    assert not any(token in projected for token in retired_identity_tokens())
    assert path.read_bytes() == raw
    assert (
        provenance.registered_provenance_text(
            ROOT, ROOT / "unregistered-aeldari-overlay.json", raw, historical_snapshot_inputs
        )
        is None
    )
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        provenance.registered_provenance_text(ROOT, path, raw + b"\n", historical_snapshot_inputs)
    for mutation in ("base_source_package_id", "target_edition", "schema_version"):
        changed = json.loads(raw)
        changed[mutation] = retired_identity_tokens()[0]
        changed_raw = json.dumps(changed).encode()
        with pytest.raises(ValueError, match="exact reviewed bytes"):
            provenance.registered_provenance_text(
                ROOT, path, changed_raw, historical_snapshot_inputs
            )
        # Review of new bytes cannot bypass the unchanged semantic identity checks.
        with monkeypatch.context() as scoped:
            scoped.setattr(
                provenance, "AELDARI_OVERLAY_SHA256", hashlib.sha256(changed_raw).hexdigest()
            )
            with pytest.raises(ValueError, match="historical base identity changed"):
                provenance.registered_provenance_text(
                    ROOT, path, changed_raw, historical_snapshot_inputs
                )
    linked = tmp_path / provenance.AELDARI_OVERLAY
    linked.parent.mkdir(parents=True)
    linked.symlink_to(path)
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        provenance.registered_provenance_text(tmp_path, linked, raw, historical_snapshot_inputs)
    operative = json.loads(raw)
    operative["operations"][0]["reason"] = retired_identity_tokens()[0]
    operative_raw = json.dumps(operative).encode()
    with monkeypatch.context() as scoped:
        scoped.setattr(
            provenance, "AELDARI_OVERLAY_SHA256", hashlib.sha256(operative_raw).hexdigest()
        )
        text = provenance.registered_provenance_text(
            ROOT, path, operative_raw, historical_snapshot_inputs
        )
        assert text is not None
        assert retired_identity_tokens()[0] in text
    helper = source_scope_projection_input(ROOT)
    assert hashlib.sha256(defiler_provenance_predecessor(helper)).hexdigest() == (
        "40ef539dc75aa669df54a099d7788b74ca68453c7ae18a1e009194c48a42f64a"
    )
    binding = b"        root / AELDARI_OVERLAY: AELDARI_OVERLAY_SHA256,\n"
    for changed_helper in (
        helper.replace(b"AELDARI_OVERLAY_SHA256", b"ALTERED_AELDARI_OVERLAY_SHA256"),
        helper.replace(binding, b""),
        helper.replace(binding, binding + binding),
    ):
        with pytest.raises(ValueError, match="registered edition provenance inputs changed"):
            defiler_provenance_predecessor(changed_helper)


def test_banshee_eldrad_provenance_successor_preserves_exact_base_and_original_chain() -> None:
    import subprocess

    from tests.support.acts_preservation import (
        defiler_provenance_predecessor,
        starfang_provenance_predecessor,
    )

    current = starfang_provenance_predecessor(source_scope_projection_input(ROOT))
    prior = subprocess.check_output(
        [
            "git",
            "show",
            "675c3b2274c85e7b1926882648f717bd9ab09feb:tools/source_scope_provenance.py",
        ],
        cwd=ROOT,
    )
    assert hashlib.sha256(current).hexdigest() == (
        "0fb60a40d260ffb8cf901facf5dacdb1c91562cb382131b3fd795be66d683b9e"
    )
    assert hashlib.sha256(prior).hexdigest() == (
        "6fff3740e89ac5f3215a08be7001dde5892405e17d5b0d9ae9f8a739914c586d"
    )
    expected = defiler_provenance_predecessor(prior)
    assert defiler_provenance_predecessor(current) == expected
    assert hashlib.sha256(expected).hexdigest() == (
        "40ef539dc75aa669df54a099d7788b74ca68453c7ae18a1e009194c48a42f64a"
    )


def test_banshee_eldrad_provenance_successor_rechecks_complete_bytes_after_success() -> None:
    from tests.support.acts_preservation import defiler_provenance_predecessor

    current = source_scope_projection_input(ROOT)
    block_start = current.index(b"BANSHEE_ELDRAD_OVERLAY = (")
    block_end = current.index(b"def current_ec_overlay_provenance(")
    block = current[block_start:block_end]
    entry = b"        root / BANSHEE_ELDRAD_OVERLAY: BANSHEE_ELDRAD_OVERLAY_SHA256,\n"
    assert current.count(block) == current.count(entry) == 1
    expected = defiler_provenance_predecessor(current)
    for changed in (
        b"",
        current + b"\n",
        current.replace(b"aeldari_banshee_eldrad_2026_11", b"unreviewed_source"),
        current.replace(b"cd9d05b05d32dfd29", b"0000000000000000"),
        current.replace(block, b"", 1),
        current.replace(entry, b"", 1),
        current.replace(block, block + block, 1),
        current.replace(entry, entry + entry, 1),
        current + b"UNREVIEWED = True\n",
        current.replace(b"return contexts.get(relative)", b"return None"),
    ):
        assert changed != current
        # A prior success cannot authorize changed bytes or a partial registration.
        assert defiler_provenance_predecessor(current) == expected
        with pytest.raises(ValueError, match="Exact registered edition provenance inputs changed"):
            defiler_provenance_predecessor(changed)
        assert defiler_provenance_predecessor(current) == expected


def _pr2_scope(monkeypatch: pytest.MonkeyPatch) -> scopes.ReviewedScope:
    import sys

    scope = scopes.registered_scope(scopes.PR2_BASE)
    monkeypatch.setattr(sys.modules[__name__], "SCOPE", scope)
    return scope


def test_pr2_scope_preserves_native_workload_roles_and_comparison_only_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = _pr2_scope(monkeypatch)
    assert scope.base == "2b640ffca912f72d74e3b08cec0c0c4b12ce776a"
    assert scopes.scope_for_specification(scope.spec_path) == scope
    assert scope.harness == scopes.registered_scope(scopes.DEFILER_BASE).harness
    assert scope.required == scopes.registered_scope(scopes.DEFILER_BASE).required
    assert {
        "scripts/export_ui_contract_fixtures.py",
        "tests/phase15a_charge_config_helpers.py",
        "tests/phase15a_charge_declaration_helpers.py",
        "tests/support/private_randomness.py",
        "contracts/schemas/session-persistence.schema.json",
    } <= scope.treatment
    assert {
        "contracts/compatibility/46.0.0-shape.json",
        "contracts/migrations/45-to-46.md",
    } <= scope.new_treatment
    assert not any(path.startswith("src/") for path in scope.control)
    assert all(
        path.startswith("contracts/examples/")
        or path in {"contracts/manifest.json", "src/warhammer40k_core/_engine_build_manifest.json"}
        for path in scope.derived
    )
    spec = scopes.read_role_spec(ROOT, scope_base=scope.base)
    assert inputs.digest(spec) == scope.spec_canonical_sha256
    report, specification, binding = _report()
    assert specification["input_binding"] == {
        "schema": scopes.SCHEMA,
        "role_specification": scope.spec_path,
    }
    _validate(report, specification, binding)
    for kind in ("spec", "report"):
        path = ROOT / (scope.spec_path if kind == "spec" else scope.report_path)
        raw = path.read_bytes() if kind == "spec" else json.dumps(_provenance_report()).encode()
        text = provenance.registered_provenance_text(ROOT, path, raw, historical_snapshot_inputs)
        assert text is not None
        assert not any(token in text for token in retired_identity_tokens())
    context = provenance.registered_provenance_context(scope.spec_path)
    assert context is not None
    assert context[0].overlay_path == ""
    assert context[1] == scope


@pytest.mark.parametrize(
    "drift",
    ["common", "missing", "new_treatment", "unknown", "harness", "role", "base", "hash", "raw"],
)
def test_pr2_scope_rejects_unreviewed_roles_and_input_drift(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, drift: str
) -> None:
    scope = _pr2_scope(monkeypatch)
    before, after = _inventories()

    def attempt() -> None:
        if drift == "raw":
            path = tmp_path / scope.spec_path
            path.parent.mkdir(parents=True)
            path.write_bytes((ROOT / scope.spec_path).read_bytes() + b"\n")
            scopes.read_role_spec(tmp_path, scope_base=scope.base)
        elif drift == "role":
            spec: dict[str, Any] = scopes.read_role_spec(ROOT, scope_base=scope.base)
            fixture_path_name = "tests/support/private_randomness.py"
            spec["treatment"].remove(fixture_path_name)
            spec["control_plane"][fixture_path_name] = (
                "A used fixture cannot be declared untimed control."
            )
            scopes.validate_spec(spec, scope_base=scope.base)
        elif drift in {"base", "hash"}:
            binding = _binding(before, after)
            if drift == "hash":
                binding["role_spec_sha256"] = "f" * 64
            scopes.validate_scope_binding(
                scopes.DEFILER_BASE if drift == "base" else scope.base, binding
            )
        else:
            if drift == "common":
                after["src/real.py"] = "f" * 64
            elif drift == "missing":
                del after["uv.lock"]
            elif drift == "new_treatment":
                before[next(iter(scope.new_treatment))] = "f" * 64
            elif drift == "unknown":
                after["data/unreviewed.json"] = "f" * 64
            else:
                after["tests/timing_plugin.py"] = "f" * 64
            _binding(before, after)

    with pytest.raises(ValueError, match=r"V4|v4|True common"):
        attempt()


@pytest.mark.parametrize(
    ("side", "index"), [(side, index) for side in ("base", "head") for index in range(3)]
)
@pytest.mark.parametrize("missing", ["tree", "sample"])
def test_pr2_scope_requires_every_native_sample_and_exact_output_tree(
    monkeypatch: pytest.MonkeyPatch, side: str, index: int, missing: str
) -> None:
    _pr2_scope(monkeypatch)
    report, specification, binding = _report()
    if missing == "tree":
        report["generated_output_binding"][side][index].popitem()
    else:
        report[side]["samples"]["orphan-write-independent-check"].pop(index)
    with pytest.raises(ValueError, match=r"samples missing|complete exact generated trees"):
        _validate(report, specification, binding)


@pytest.mark.parametrize("metric", ["mean", "maximum"])
def test_pr2_scope_retains_original_relative_budgets(
    monkeypatch: pytest.MonkeyPatch, metric: str
) -> None:
    _pr2_scope(monkeypatch)
    report, specification, binding = _report()
    report["head"]["samples"]["orphan-write-independent-check"] = (
        [1.31] * 3 if metric == "mean" else [1.0, 1.0, 1.61]
    )
    with pytest.raises(ValueError, match="relative budget exceeded"):
        _validate(report, specification, binding)


def test_pr2_provenance_addition_preserves_exact_prior_bytes_and_rejects_drift() -> None:
    from tests.daemons_native_source_preservation import before_pr2_comparison_provenance

    raw = projection_input(ROOT, "tools/source_scope_provenance.py")
    prior = before_pr2_comparison_provenance(raw)
    assert hashlib.sha256(prior).hexdigest() == (
        "95244250ad88ac287f6bcef1c89eea29fe4f70318d9383e9a92b7c103240670d"
    )
    assert before_pr2_comparison_provenance(prior) == prior
    for changed in (
        raw + b"\n",
        raw.replace(b"scopes.PR2_BASE", b"scopes.PR2_BASE, scopes.PR2_BASE"),
        raw.replace(b"return contexts.get(relative)", b"return None"),
    ):
        with pytest.raises(ValueError, match="Exact registered edition provenance inputs changed"):
            before_pr2_comparison_provenance(changed)
    assert before_pr2_comparison_provenance(raw) == prior


def test_numerical_identity_scope_routes_current_base_without_replacing_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    scope = scopes.registered_scope(scopes.NUMERICAL_IDENTITY_MAIN692_BASE)
    assert scope.base == "b231d7cedea54e123a9211fd775e2910c87d2f18"
    historical = scopes.registered_scope(scopes.NUMERICAL_IDENTITY_BASE)
    assert historical.base == "9747b9b0873b4f442d3cd81f72280b24810d952c"
    assert scopes.read_role_spec(ROOT, scope_base=historical.base)["base"] == historical.base
    active = scopes.registered_scope(scopes.GAMEPLAY_MOVEMENT_BUDGET_BASE)
    terrain_cover = scopes.registered_scope(scopes.TERRAIN_COVER_BASE)
    forgefiend = scopes.registered_scope(scopes.FORGEFIEND_LOS_BASE)
    current = json.loads((ROOT / inputs.MAP_PATH).read_bytes())["families"][inputs.FAMILY]
    exalted = scopes.registered_scope(scopes.EXALTED_FLAMER_BASE)
    scorn = scopes.registered_scope(scopes.SCORN_THE_WITCH_BASE)
    vessels = scopes.registered_scope(scopes.VESSELS_ENHANCEMENTS_BASE)
    relentless_rage = scopes.registered_scope(scopes.RELENTLESS_RAGE_BASE)
    goaded_to_fury = scopes.registered_scope(scopes.GOADED_TO_FURY_BASE)
    wrath = scopes.registered_scope(scopes.BERZERKERS_WRATH_BASE)
    fight = scopes.registered_scope(scopes.WORLD_EATERS_FIGHT_BASE)
    glaive = scopes.registered_scope(scopes.BERZERKER_GLAIVE_BASE)
    blood_offering = scopes.registered_scope(scopes.BLOOD_OFFERING_BASE)
    helm = scopes.registered_scope(scopes.HELM_OF_BRAZEN_IRE_BASE)
    favoured = scopes.registered_scope(scopes.FAVOURED_OF_KHORNE_BASE)
    hack_and_slash = scopes.registered_scope(scopes.HACK_AND_SLASH_BASE)
    frenzy = scopes.registered_scope(scopes.APOPLECTIC_FRENZY_BASE)
    assert scopes.read_role_spec(ROOT, scope_base=frenzy.base)["base"] == frenzy.base
    assert frenzy.harness == hack_and_slash.harness
    assert frenzy.required == hack_and_slash.required
    assert frenzy.derived == hack_and_slash.derived
    assert not frenzy.new_treatment
    assert provenance.registered_provenance_context(frenzy.spec_path) is not None
    assert provenance.registered_provenance_context(frenzy.report_path) is not None
    battle_lust = scopes.registered_scope(scopes.BATTLE_LUST_BASE)
    assert scopes.read_role_spec(ROOT, scope_base=battle_lust.base)["base"] == battle_lust.base
    assert battle_lust.harness == frenzy.harness
    assert battle_lust.required == frenzy.required
    assert battle_lust.derived == frenzy.derived
    assert not battle_lust.new_treatment
    assert provenance.registered_provenance_context(battle_lust.spec_path) is not None
    assert provenance.registered_provenance_context(battle_lust.report_path) is not None
    skulls = scopes.registered_scope(scopes.SKULLS_BASE)
    assert scopes.read_role_spec(ROOT, scope_base=skulls.base)["base"] == skulls.base
    assert skulls.harness == battle_lust.harness
    assert skulls.required == battle_lust.required
    assert skulls.derived == battle_lust.derived | {
        "contracts/examples/decisions/family-coverage.json",
        "contracts/examples/decisions/interaction-conformance.json",
    }
    assert skulls.new_treatment == {
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/skulls_for_the_skull_throne.py",
    }
    assert provenance.registered_provenance_context(skulls.spec_path) is not None
    assert provenance.registered_provenance_context(skulls.report_path) is not None
    avalanche = scopes.registered_scope(scopes.FAVOURED_AVALANCHE_BASE)
    assert scopes.read_role_spec(ROOT, scope_base=avalanche.base)["base"] == avalanche.base
    assert avalanche.harness == skulls.harness
    assert avalanche.required == skulls.required
    assert avalanche.derived == skulls.derived
    assert avalanche.new_treatment == {
        "data/source_audits/berzerkers_v995/lord-of-skulls-geometry.json",
        "src/warhammer40k_core/engine/structured_wargear_allocation.py",
    }
    assert provenance.registered_provenance_context(avalanche.spec_path) is not None
    assert provenance.registered_provenance_context(avalanche.report_path) is not None
    assert current["input_binding"] == {
        "schema": scopes.SCHEMA,
        "role_specification": avalanche.spec_path,
    }
    assert (
        scopes.read_role_spec(ROOT, scope_base=hack_and_slash.base)["base"] == hack_and_slash.base
    )
    assert hack_and_slash.harness == favoured.harness
    assert hack_and_slash.required == favoured.required
    assert hack_and_slash.derived == favoured.derived
    assert not hack_and_slash.new_treatment
    assert provenance.registered_provenance_context(hack_and_slash.spec_path) is not None
    assert provenance.registered_provenance_context(hack_and_slash.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=favoured.base)["base"] == favoured.base
    assert favoured.harness == helm.harness
    assert favoured.required == helm.required
    assert favoured.derived == helm.derived
    assert favoured.new_treatment == {scopes.PACKAGE + "world_eaters_favoured_of_khorne_v995.py"}
    assert provenance.registered_provenance_context(favoured.spec_path) is not None
    assert provenance.registered_provenance_context(favoured.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=helm.base)["base"] == helm.base
    assert helm.harness == blood_offering.harness
    assert helm.required == blood_offering.required
    assert helm.derived == blood_offering.derived
    assert not helm.new_treatment
    assert provenance.registered_provenance_context(helm.spec_path) is not None
    assert provenance.registered_provenance_context(helm.report_path) is not None
    assert (
        scopes.read_role_spec(ROOT, scope_base=blood_offering.base)["base"] == blood_offering.base
    )
    assert blood_offering.harness == glaive.harness
    assert blood_offering.required == glaive.required
    assert blood_offering.derived == glaive.derived
    assert blood_offering.new_treatment == {
        "data/source_audits/berzerkers_v995/blood-offering.json",
        "src/warhammer40k_core/engine/destroyed_unit_objective_evidence.py",
        "src/warhammer40k_core/engine/faction_content/warhammer_40000_11th/world_eaters/detachments/berzerker_warband/blood_offering.py",
    }
    assert provenance.registered_provenance_context(blood_offering.spec_path) is not None
    assert provenance.registered_provenance_context(blood_offering.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=glaive.base)["base"] == glaive.base
    assert glaive.harness == fight.harness
    assert glaive.required == fight.required
    assert glaive.derived == fight.derived
    assert glaive.new_treatment == {
        "src/warhammer40k_core/engine/enhancement_weapon_characteristic.py",
        "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th/"
        "world_eaters_berzerker_warband_enhancements_v995.py",
    }
    assert provenance.registered_provenance_context(glaive.spec_path) is not None
    assert provenance.registered_provenance_context(glaive.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=fight.base)["base"] == fight.base
    assert fight.harness == wrath.harness
    assert fight.required == wrath.required
    assert fight.derived == wrath.derived
    assert not fight.new_treatment
    assert provenance.registered_provenance_context(fight.spec_path) is not None
    assert provenance.registered_provenance_context(fight.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=wrath.base)["base"] == wrath.base
    assert wrath.harness == goaded_to_fury.harness
    assert wrath.required == goaded_to_fury.required
    assert wrath.derived == goaded_to_fury.derived
    assert wrath.new_treatment == {"src/warhammer40k_core/engine/shooting_surge_distance.py"}
    assert provenance.registered_provenance_context(wrath.spec_path) is not None
    assert provenance.registered_provenance_context(wrath.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=goaded_to_fury.base)["base"] == (
        goaded_to_fury.base
    )
    assert goaded_to_fury.harness == relentless_rage.harness
    assert goaded_to_fury.required == relentless_rage.required
    assert goaded_to_fury.derived == relentless_rage.derived
    assert "tools/generate_berzerkers_development_catalog.py" in goaded_to_fury.treatment
    assert provenance.registered_provenance_context(goaded_to_fury.spec_path) is not None
    assert provenance.registered_provenance_context(goaded_to_fury.report_path) is not None
    role_spec = scopes.read_role_spec(ROOT, scope_base=relentless_rage.base)
    assert role_spec["base"] == relentless_rage.base
    assert relentless_rage.harness == vessels.harness
    assert relentless_rage.required == vessels.required
    assert relentless_rage.derived == vessels.derived
    assert "tools/generate_berzerkers_development_catalog.py" in relentless_rage.treatment
    assert provenance.registered_provenance_context(relentless_rage.spec_path) is not None
    assert provenance.registered_provenance_context(relentless_rage.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=vessels.base)["base"] == vessels.base
    assert vessels.harness == scorn.harness
    assert vessels.required == scorn.required
    assert "tools/generate_berzerkers_development_catalog.py" in vessels.treatment
    assert provenance.registered_provenance_context(vessels.spec_path) is not None
    assert provenance.registered_provenance_context(vessels.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=scorn.base)["base"] == scorn.base
    assert scorn.harness == exalted.harness
    assert scorn.required == exalted.required
    assert "src/warhammer40k_core/engine/mortal_wound_stratagems.py" in scorn.new_treatment
    assert provenance.registered_provenance_context(scorn.spec_path) is not None
    assert provenance.registered_provenance_context(scorn.report_path) is not None
    assert exalted.harness == active.harness
    assert scopes.read_role_spec(ROOT, scope_base=exalted.base)["base"] == exalted.base
    assert "tools/generate_ability_support_matrix.py" in exalted.treatment
    assert "scripts/exalted_flamer_test_admission.py" in exalted.control
    assert "contracts/manifest.json" in exalted.derived
    assert provenance.registered_provenance_context(exalted.report_path) is not None
    assert scopes.read_role_spec(ROOT, scope_base=active.base)["base"] == active.base
    assert active.required == scope.required
    assert active.harness == scope.harness
    assert "contracts/compatibility/48.0.0-shape.json" in active.new_treatment
    assert provenance.registered_provenance_context(active.spec_path) is not None
    assert terrain_cover.base == "c61269d843e6fce49afb6ed3618e988e03d8baff"
    assert scopes.read_role_spec(ROOT, scope_base=terrain_cover.base)["base"] == terrain_cover.base
    assert terrain_cover.required == active.required
    assert terrain_cover.harness == active.harness
    assert not terrain_cover.new_treatment
    assert terrain_cover.treatment == {
        "src/warhammer40k_core/core/visibility.py",
        "src/warhammer40k_core/geometry/visibility_occlusion.py",
    }
    assert provenance.registered_provenance_context(terrain_cover.spec_path) is not None
    assert provenance.registered_provenance_context(terrain_cover.report_path) is not None
    assert forgefiend.base == "bdfca2271f4bf0b179fa6ad2fb5113d385b67f99"
    assert scopes.read_role_spec(ROOT, scope_base=forgefiend.base)["base"] == forgefiend.base
    assert forgefiend.required == terrain_cover.required
    assert forgefiend.harness == terrain_cover.harness
    assert forgefiend.derived == terrain_cover.derived
    assert not forgefiend.new_treatment
    assert forgefiend.treatment == {
        "src/warhammer40k_core/geometry/continuous_visibility.py",
        "src/warhammer40k_core/geometry/visibility_witnesses.py",
    }
    assert provenance.registered_provenance_context(forgefiend.spec_path) is not None
    assert provenance.registered_provenance_context(forgefiend.report_path) is not None
    assert scope.harness == scopes.registered_scope(scopes.PR2_BASE).harness
    assert scope.required == scopes.registered_scope(scopes.PR2_BASE).required
    assert (
        "src/warhammer40k_core/adapters/numerical_checkpoint_reconstruction.py"
        in scope.new_treatment
    )
    assert "contracts/compatibility/47.0.0-shape.json" in scope.new_treatment
    assert "src/warhammer40k_core/adapters/server_sync.py" in scope.treatment
    assert "tests/code_quality/test_qualification40_measurements.py" in scope.control
    assert not any(name.startswith("src/") for name in scope.control)
    assert scopes.read_role_spec(ROOT, scope_base=scope.base)["base"] == scope.base
    monkeypatch.setattr(sys.modules[__name__], "SCOPE", scope)
    report, specification, binding = _report()
    _validate(report, specification, binding)
    assert provenance.registered_provenance_context(scope.spec_path) is not None


def test_berzerkers_scope_authenticates_treatment_and_rejects_common_input_drift() -> None:
    scope = scopes.registered_scope(scopes.BERZERKERS_BASE)
    assert scope.base == "a258f5f80684a3423eccc00ed01e9efc19ff54a1"
    spec = scopes.read_role_spec(ROOT, scope_base=scope.base)
    assert scopes.scope_for_specification(scope.spec_path) is scope
    assert (len(scope.treatment), len(scope.derived), len(scope.control)) == (90, 14, 20)
    assert "tests/code_quality/test_ci_performance_gates.py" in scope.control
    assert len(scope.new_treatment) == 20
    decision_catalog = "docs/DECISION_SUBMISSION_CATALOG.md"
    assert decision_catalog in scope.required & scope.treatment
    assert scopes.selected(decision_catalog, scope_base=scope.base)
    operations = json.loads((ROOT / inputs.MAP_PATH).read_bytes())["operations"]
    command_start = operations["berzerkers-v995-rage-eternal-command-start-registration"]
    assert command_start["owners"] == ["command_start"]
    assert command_start["families"] == []
    movement = operations["berzerkers-v995-leading-formation-permissions"]
    assert {"_leader_effects", "while_leading_effect_kind"} <= set(movement["owners"])
    assert movement["families"] == ["movement"]
    restoration = operations["berzerkers-v995-reborn-in-blood-persisted-restoration-authentication"]
    assert {"_roll_from_request", "_selection_payload", "_target_ids"} <= set(restoration["owners"])
    assert restoration["families"] == ["reconstruction"]
    assert {
        "data/source_audits/berzerkers_v995/geometry-development.json",
        "tools/generate_berzerkers_development_catalog.py",
    } <= scope.new_treatment
    assert provenance.registered_provenance_context(scope.spec_path) is not None
    assert provenance.registered_provenance_context(scope.report_path) is not None

    common = dict.fromkeys(scope.required | scope.harness, "a" * 64)
    before = common | dict.fromkeys(
        scope.derived | (scope.treatment - scope.new_treatment), "b" * 64
    )
    after = common | dict.fromkeys(scope.derived | scope.treatment | scope.control, "c" * 64)
    harness = {name: common[name] for name in scope.harness}
    arguments: dict[str, Any] = {
        "spec": spec,
        "base": before,
        "head": after,
        "base_revision": scope.base,
        "head_revision": "d" * 40,
        "head_input_digest": "e" * 64,
        "harness_base": harness,
        "harness_head": harness,
    }
    binding = scopes.classify_inputs(**arguments)
    assert scopes.validate_scope_binding(scope.base, binding) is scope
    arguments["head"] = after | {"data/scope-drift.json": "f" * 64}
    with pytest.raises(ValueError, match="True common"):
        scopes.classify_inputs(**arguments)


def test_numerical_comparison_context_inverse_rejects_partial_and_duplicate_source() -> None:
    from tests.daemons_native_source_preservation import before_pr2_comparison_provenance

    raw = projection_input(ROOT, "tools/source_scope_provenance.py")
    assert before_pr2_comparison_provenance(raw) != raw
    for changed in (
        raw + b"\n",
        raw.replace(
            b"    scopes.FAVOURED_AVALANCHE_BASE,\n",
            b"    scopes.FAVOURED_AVALANCHE_BASE,\n" * 2,
        ),
        raw.replace(b"scopes.NUMERICAL_IDENTITY_BASE", b"scopes.PR2_BASE"),
        raw.replace(b"    scopes.TERRAIN_COVER_BASE,\n", b"    scopes.TERRAIN_COVER_BASE,\n" * 2),
        raw.replace(b"    scopes.FORGEFIEND_LOS_BASE,\n", b"    scopes.FORGEFIEND_LOS_BASE,\n" * 2),
        raw.replace(b"    scopes.BERZERKERS_BASE,\n", b"    scopes.BERZERKERS_BASE,\n" * 2),
        raw.replace(b"    scopes.EXALTED_FLAMER_BASE,\n", b"    scopes.EXALTED_FLAMER_BASE,\n" * 2),
        raw.replace(b"    scopes.GOADED_TO_FURY_BASE,\n", b"    scopes.GOADED_TO_FURY_BASE,\n" * 2),
        raw.replace(
            b"    scopes.RELENTLESS_RAGE_BASE,\n", b"    scopes.RELENTLESS_RAGE_BASE,\n" * 2
        ),
        raw.replace(
            b"    scopes.VESSELS_ENHANCEMENTS_BASE,\n",
            b"    scopes.VESSELS_ENHANCEMENTS_BASE,\n" * 2,
        ),
        raw.replace(
            b"    scopes.SCORN_THE_WITCH_BASE,\n", b"    scopes.SCORN_THE_WITCH_BASE,\n" * 2
        ),
        raw.replace(
            b"    scopes.NUMERICAL_IDENTITY_BASE,\n", b"    scopes.NUMERICAL_IDENTITY_BASE,\n" * 2
        ),
    ):
        with pytest.raises(ValueError, match="Exact registered edition provenance"):
            before_pr2_comparison_provenance(changed)


def test_daemons_comparison_projects_only_reviewed_snapshot_keys(tmp_path: Path) -> None:
    relative = "docs/performance/current/daemons-v1008-a55a2870/external_contract_source_reuse.json"
    source = ROOT / relative
    raw = source.read_bytes()
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    pin_relative = "docs/performance/daemons-v1008-external-contract.sha256"
    pin = tmp_path / pin_relative

    def project(data: bytes) -> str:
        result = provenance.registered_provenance_text(
            tmp_path, path, data, historical_snapshot_inputs
        )
        assert result is not None
        return result

    with pytest.raises(ValueError, match="exact reviewed bytes"):
        project(raw)
    pin.write_bytes((ROOT / pin_relative).read_bytes())
    expected = json.loads(raw)
    common = expected["input_binding"]["common"]
    historical = historical_snapshot_inputs()
    keys = sorted(historical.keys() & common.keys())
    assert [Path(key).name for key in keys] == [
        "Abilities.json",
        "Datasheets.json",
        "Datasheets_abilities.json",
        "Datasheets_keywords.json",
        "Datasheets_leader.json",
    ]
    for key in keys:
        assert common.pop(key) == historical[key]
    assert json.loads(project(raw)) == expected
    assert (
        provenance.registered_provenance_text(
            tmp_path, tmp_path / "other.json", raw, historical_snapshot_inputs
        )
        is None
    )
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        project(raw + b"\n")

    def repin(value: dict[str, Any]) -> bytes:
        data = json.dumps(value).encode()
        pin.write_text(hashlib.sha256(data).hexdigest() + "\n", encoding="ascii", newline="\n")
        return data

    changed = json.loads(raw)
    binding = changed["input_binding"]
    binding["common"][keys[0]] = "0" * 64
    binding["common_sha256"] = inputs.digest(binding["common"])
    with pytest.raises(ValueError, match="historical inventory path/hash changed"):
        project(repin(changed))
    pin.write_bytes((ROOT / pin_relative).read_bytes())
    adjacent = json.loads(raw)
    adjacent["active_identity"] = keys[0]
    with pytest.raises(ValueError, match="exact reviewed bytes"):
        project(json.dumps(adjacent).encode())
    assert json.loads(project(repin(adjacent))) == dict(expected, active_identity=keys[0])
    assert source.read_bytes() == raw
