"""Contract generation may reuse validated Tacoma facts only within one invocation."""

from __future__ import annotations

import ast
import json
import os
import runpy
import shutil
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import FunctionType
from typing import cast

import pytest
from scripts.tacoma_2026_source_audit import (
    Tacoma2026SourceAuditError,
    Tacoma2026SourceAuditResult,
    TacomaSourceAudit,
    audit_tacoma_2026_sources,
)
from tools.performance_tool_inputs import AUDIT_INPUTS

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import tacoma_open_2026

_ROOT = Path(__file__).resolve().parents[2]
(_ROWS,) = {Path(name).parent for name in AUDIT_INPUTS if name.startswith("data/")}
_MANIFEST = "tacoma-open-2026-source-package.json"


def _sources(root: Path) -> tuple[Path, ...]:
    docs = root / "docs/source_rules"
    docs.mkdir(parents=True)
    for name in (_MANIFEST, tacoma_open_2026.SOURCE_PDF_FILENAME):
        shutil.copyfile(_ROOT / "docs/source_rules" / name, docs / name)
    (root / _ROWS).mkdir(parents=True)
    inputs = {
        "Datasheets": [{"id": unit, "faction_id": "GC"} for unit in ("unit", "lead", "peer")],
        "Abilities": [{"id": "rule", "faction_id": "GC", "name": "Cult Ambush"}],
        "Datasheets_abilities": [{"ability_id": "rule", "datasheet_id": "unit"}],
        "Datasheets_leader": [{"attached_id": "unit", "leader_id": "lead"}],
        "Datasheets_keywords": [
            {"datasheet_id": lead, "keyword": "CHARACTER"} for lead in ("lead", "peer")
        ],
    }
    paths: list[Path] = []
    for key, fields in inputs.items():
        path = root / _ROWS / f"{key}.json"
        path.write_text(json.dumps({"rows": [{"fields": row} for row in fields]}), encoding="utf-8")
        paths.append(path)
    return tuple(paths)


def _replace_preserving_stat(path: Path, before: bytes, after: bytes) -> None:
    data = path.read_bytes()
    assert before in data
    assert before != after
    stamp = path.stat()
    path.write_bytes(data.replace(before, after, 1))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size
    assert path.stat().st_mtime_ns == stamp.st_mtime_ns


def test_unchanged_facts_are_local_to_verified_bytes_and_root(tmp_path: Path) -> None:
    rows = _sources(tmp_path)
    alternate = tmp_path / "second"
    _sources(alternate)
    audit = TacomaSourceAudit()
    initial = audit.check(tmp_path)
    assert initial is audit.check(tmp_path)
    assert initial is not audit_tacoma_2026_sources(tmp_path)
    with pytest.raises(FrozenInstanceError):
        initial.__setattr__("source_pdf_sha256", "drift")
    for path in rows:
        before = audit.check(tmp_path)
        _replace_preserving_stat(path, b": ", b":\t")
        changed = audit.check(tmp_path)
        assert changed == before
        assert changed is not before
        assert audit.check(tmp_path) is changed
        _replace_preserving_stat(path, b":\t", b": ")
        assert audit.check(tmp_path) is not changed
    prior = audit.check(tmp_path)
    assert audit.check(alternate) == prior
    assert audit.check(alternate) is not prior
    assert audit.check(tmp_path).eligible_attaching_datasheet_ids == ("lead",)
    _replace_preserving_stat(rows[3], b'"lead"', b'"peer"')
    assert audit.check(tmp_path).eligible_attaching_datasheet_ids == ("peer",)
    _replace_preserving_stat(rows[4], b'"peer"', b'"gone"')
    with pytest.raises(Tacoma2026SourceAuditError, match=r"non-CHARACTER.*peer"):
        audit.check(tmp_path)
    _replace_preserving_stat(rows[4], b'"gone"', b'"peer"')
    assert audit.check(tmp_path) == audit_tacoma_2026_sources(tmp_path)


def test_reuse_preserves_first_failure_and_validates_every_input(tmp_path: Path) -> None:
    rows = _sources(tmp_path)
    audit = TacomaSourceAudit()
    expected = audit.check(tmp_path)
    for i, first in enumerate(rows):
        original = first.read_bytes()
        for later in rows[i + 1 :]:
            saved = later.read_bytes()
            later.unlink()
            for bad, reason in ((b"{", "malformed JSON"), (b'{"rows":0}', "rows must be a list")):
                first.write_bytes(bad)
                for validate in (audit.check, audit_tacoma_2026_sources):
                    with pytest.raises(Tacoma2026SourceAuditError, match=reason) as err:
                        validate(tmp_path)
                    assert str(first) in str(err.value)
            first.write_bytes(original)
            later.write_bytes(saved)
            assert audit.check(tmp_path) == expected
        first.write_bytes(b"{")
        with pytest.raises(Tacoma2026SourceAuditError, match="malformed JSON"):
            audit.check(tmp_path)
        first.unlink()
        with pytest.raises(Tacoma2026SourceAuditError, match="source is missing"):
            audit.check(tmp_path)
        first.write_bytes(original)
        assert audit.check(tmp_path) == expected
    manifest = tmp_path / "docs/source_rules" / _MANIFEST
    pdf = manifest.with_name(tacoma_open_2026.SOURCE_PDF_FILENAME)
    _replace_preserving_stat(manifest, b"2026_only", b"2026_fake")
    _replace_preserving_stat(pdf, b"%PDF", b"%PDX")
    with pytest.raises(Tacoma2026SourceAuditError, match="scope drifted"):
        audit.check(tmp_path)
    _replace_preserving_stat(manifest, b"2026_fake", b"2026_only")
    with pytest.raises(Tacoma2026SourceAuditError, match="PDF SHA-256 drifted"):
        audit.check(tmp_path)
    _replace_preserving_stat(pdf, b"%PDX", b"%PDF")
    assert audit.check(tmp_path) == expected


def test_builder_entries_do_not_share_ambient_audits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = _ROOT / "scripts"
    monkeypatch.setattr(sys, "path", [str(scripts), *sys.path])
    monkeypatch.setenv("_WARHAMMER40K_EXTERNAL_CONTRACT_OUTPUT_ROOT", str(tmp_path / "outputs"))
    path = scripts / "build_external_contract.py"
    namespace = runpy.run_path(str(path))
    main = cast(FunctionType, namespace["main"])
    assert namespace["CONTRACT_ROOT"] == (tmp_path / "outputs/contracts").resolve()
    monkeypatch.setitem(main.__globals__, "ROOT", tmp_path / "missing")
    monkeypatch.setattr(sys, "argv", [str(path)])
    seen: list[TacomaSourceAudit] = []

    class RecordingAudit(TacomaSourceAudit):
        def check(self, repository_root: Path) -> Tacoma2026SourceAuditResult:
            seen.append(self)
            return super().check(repository_root)

    monkeypatch.setitem(main.__globals__, "TacomaSourceAudit", RecordingAudit)
    for entry in ("main", "main", "write_contract_examples", "verify_contract_bundle"):
        with pytest.raises(Tacoma2026SourceAuditError, match="source is missing"):
            cast(FunctionType, namespace[entry])()
    assert len(seen) == 4
    assert len({id(x) for x in seen}) == 4
    # The CLI must pass its own audit to the writer and both verifier branches.
    module = ast.parse(path.read_bytes())
    (body,) = (x for x in module.body if isinstance(x, ast.FunctionDef) and x.name == "main")
    calls = [
        c
        for c in ast.walk(body)
        if isinstance(c, ast.Call)
        and isinstance(c.func, ast.Name)
        and c.func.id in {"write_contract_examples", "verify_contract_bundle"}
    ]
    assert len(calls) == 3
    assert sorted(c.func.id for c in calls if isinstance(c.func, ast.Name)) == [
        "verify_contract_bundle",
        "verify_contract_bundle",
        "write_contract_examples",
    ]
    (local,) = [
        node
        for node in body.body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "TacomaSourceAudit"
    ]
    (variable,) = local.targets
    assert isinstance(variable, ast.Name)
    assert variable.id == "source_audit"
    for call in calls:
        assert local.lineno < call.lineno
        (audit,) = (kw.value for kw in call.keywords if kw.arg == "source_audit")
        assert isinstance(audit, ast.Name)
        assert audit.id == "source_audit"
