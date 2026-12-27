"""Run the immutable V1 pair outside the current test, coverage and engine roots."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

BASE = "e56b8498fa4a4aaa7a0da5c488c8656d07dda15b"
PUBLIC = "d7da2668fa44b6acf61d3df9856f603d2d6c9c84"
HISTORY = "ea59ebc15d47220b4f6342ac68d12d1bfb9b84a4"
ZIP = "14dffc468968da83d392fc50788d3082d40c61bfb1d64e4675f3597003a88c33"
SELECTION = "05467f08e73b60c05431d6c86b7b9f499b91b732284b2c9e00a5868935312dfb"
BUILD = "6cfe37f9f235aae63e019cd5727f7621e62d4679402c73cefe400dca0828e9a2"
TEST = "tests/factions/chaos_daemons/integration/test_chariot_ingress_v1008.py"
NAME = "test_sharp_quills_apply_anti_to_the_target_unit_before_allocation"
IDS = [f"{TEST}::{NAME}[{flag}]" for flag in (True, False)]
type Rows = dict[str, tuple[str, str, str]]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inputs(bundle: zipfile.ZipFile) -> Rows:
    inventory = json.loads(bundle.read("index.json"))
    rows: Rows = {}
    for origin in ("merged-900", "isolated-v1"):
        for name, (mode, oid) in inventory[origin]["files"].items():
            if (
                "/" not in name
                or name.startswith(
                    (
                        "src/",
                        "tests/",
                        "scripts/",
                        "tools/",
                        "contracts/",
                        "data/source_audits/ci64_provenance_v1/",
                        "data/source_audits/chaos_daemons_2026_12/",
                        "data/source_audits/tormentbringer_2026_12/",
                        "data/source_audits/hellflayers_2026_12/",
                    )
                )
                or name
                in {
                    "ci/test_shards/durations.json",
                    "data/source_audits/december_v1008/geometry.json",
                    "data/source_audits/december_v1008/heights.json",
                    "data/source_audits/order135/retained-current-sources.json",
                }
            ):
                rows[name] = (origin, mode, oid)
    if len(rows) != 6260 or sha(json.dumps(rows, sort_keys=True).encode()) != SELECTION:
        raise ValueError("Unexpected historical inventory")
    return rows


def validate(root: Path, rows: Rows) -> None:
    files: set[str] = set()
    for p in root.rglob("*"):
        if p.is_symlink():
            raise ValueError("Unexpected historical link")
        if p.is_dir():
            continue
        name = p.relative_to(root).as_posix()
        _, mode, oid = rows[name]
        data = p.read_bytes()
        actual = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if oid != actual or (p.stat().st_mode & 0o777) != int(mode, 8) & 0o777:
            raise ValueError(f"Historical input drift at {name}")
        files.add(name)
    if files != rows.keys():
        raise ValueError("Incomplete historical source")


def receive(root: Path, bundle: zipfile.ZipFile, rows: Rows, existing: bool) -> None:
    git = ["git", "--no-replace-objects"]
    if subprocess.check_output([*git, "rev-parse", BASE + "^{tree}"]).decode().strip() != PUBLIC:
        raise ValueError("Public source anchor mismatch")
    approved = {
        line.split()[2].decode()
        for line in subprocess.check_output([*git, "ls-tree", "-rz", BASE]).split(b"\0")
        if line
    }
    if not existing:
        root.mkdir()
    with subprocess.Popen(
        [*git, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as process:
        if process.stdin is None or process.stdout is None:
            raise RuntimeError("No Git object streams")
        for name, (origin, mode, oid) in rows.items():
            if (origin == "merged-900") != (oid in approved):
                raise ValueError(f"Incorrect blob provenance for {name}")
            if origin == "merged-900":
                process.stdin.write(oid.encode() + b"\n")
                process.stdin.flush()
                ref, kind, size = process.stdout.readline().split()
                data = process.stdout.read(int(size))
                if ref.decode() != oid or kind != b"blob" or process.stdout.read(1) != b"\n":
                    raise ValueError("Bad public blob")
            else:
                data = bundle.read("blobs/" + oid)
            path = root / name
            if existing:
                if path.read_bytes() != data:
                    raise ValueError(f"Existing input mismatch at {name}")
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(data)
                path.chmod(int(mode, 8) & 0o777)
        process.stdin.close()
        if process.wait():
            raise RuntimeError("Failed to receive historical inputs")
    validate(root, rows)


def verify_passes(xml: Path) -> None:
    report = ET.parse(xml).getroot()
    (suite,) = report.findall("testsuite")
    if [suite.get(x) for x in ("tests", "failures", "errors", "skipped")] != ["2", "0", "0", "0"]:
        raise ValueError("Both historical tests must pass")
    cases = report.findall(".//testcase")
    actual = [f"{c.attrib['classname'].replace('.', '/')}.py::{c.attrib['name']}" for c in cases]
    if sorted(actual) != sorted(IDS) or any(len(c) for c in cases):
        raise ValueError("Missing, substituted, skipped or duplicate selector")


CHILD = """
import sys
from pathlib import Path
root=Path.cwd()
sys.path[:0]=[str(root/'src'),str(root)]
import pytest, tests, warhammer40k_core
from warhammer40k_core.build_identity import verified_engine_build_identity
if sys.version_info[:3]!=(3,14,5) or sys.flags.optimize:
    raise RuntimeError('Wrong Python runtime')
if (Path(tests.__file__).resolve()!=root/'tests/__init__.py' or
    Path(warhammer40k_core.__file__).resolve()!=root/'src/warhammer40k_core/__init__.py'):
    raise RuntimeError('Wrong import root')
prefix='warhammer40k-core-v2:runtime-tree-sha256-v1:'
if verified_engine_build_identity().build_id!=prefix+sys.argv[1]:
    raise RuntimeError('Unexpected V1 engine identity')
sys.exit(pytest.main(sys.argv[2:]))
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--existing", type=Path)
    args = parser.parse_args()
    if sys.version_info[:3] != (3, 14, 5) or sha(args.bundle.read_bytes()) != ZIP:
        raise ValueError("Incorrect interpreter or V1 archive")
    out = args.output.resolve()
    out.mkdir()
    xml = out / "historical.xml"
    with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(args.bundle) as archive:
        rows = inputs(archive)
        pins = json.loads(archive.read("pins.json"))
        if (
            pins["source_tree"] != HISTORY
            or sha(Path("uv.lock").read_bytes()) != pins["inputs"]["uv.lock"]
        ):
            raise ValueError("Incorrect history or dependency lock")
        root = args.existing.resolve() if args.existing else Path(work) / "historical"
        receive(root, archive, rows, args.existing is not None)
        env = {"PATH": os.environ["PATH"], "HOME": work, "TMPDIR": work, "LANG": "C.UTF-8"}
        command = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            CHILD,
            BUILD,
            "-q",
            "--no-cov",
            "--tb=short",
            "-c",
            str(root / "pyproject.toml"),
            "-o",
            f"cache_dir={work}/pytest",
            f"--junitxml={xml}",
            *IDS,
        ]
        subprocess.run(command, cwd=root, env=env, check=True)
        validate(root, rows)
        verify_passes(xml)
        receipt = {
            "selectors": IDS,
            "build": BUILD,
            "archive": ZIP,
            "selection": SELECTION,
            "files": len(rows),
            "history": pins,
            "public_anchor": BASE,
            "xml_sha256": sha(xml.read_bytes()),
            "script": sha(Path(__file__).read_bytes()),
            "python": sys.version,
            "existing": args.existing is not None,
            "context": {
                k: os.environ.get(k)
                for k in ("GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "PR_BASE", "PR_HEAD")
            },
        }
        (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
