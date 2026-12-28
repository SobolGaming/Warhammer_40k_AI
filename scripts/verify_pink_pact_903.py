"""Verify the original Pink, Pact and Hellflayer regressions against immutable #903 inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

BASE = "116aa3de59702819db38375489c2048f1c4425c0"
TREE = "619ba090a2f457078fd0ca943d4631302ab0e478"
BUILD = "9a390703c11bcbe73c38949acae59e39f84e7d5dcdef874298461fa46f4e7396"
LOCK = "99d6a1f6b640e1f75a617937c8d3f97c84c2071290d0365f34db8231eadc3e3b"
HELPER = "df79559fac59ee9fe8bc530274d04132ca3a0b723173c5a882bd7127a9820128"
SELECTION = "faaa5947c3068dd1db47fd21523af43d2dc7b59db81a5385486040c819d25390"
TEST = "tests/factions/chaos_daemons/integration/test_pink_stock_v1008.py"
NODE = TEST + "::test_pink_split_preserves_prior_scoring_checkpoint"
TEST_SHA = "0b038d5c11b8c822562add736110ab8d91286e0935cbb7a4ac30e624f5f59a47"
PACT = "tests/factions/chaos_daemons/integration/test_pact_formation_replay.py"
PACT_SHA = "b2693d7a4f9514e06ed50c5aa3b39f25a2c4df9b7cde4045b81d3ac4ca400d96"
HELL = "tests/factions/chaos_daemons/integration/test_hellflayers_v1008.py"
HELL_SHA = "6fd0e74c1c5a86df5468fec19d544a7e5eb273144e28b29c40426730ceb7f04a"
IDS = (
    NODE,
    *(
        PACT + "::" + case
        for case in (
            "test_terminal",
            "test_pledge[shoot-pending-opening-decline-7-7-False]",
            "test_pledge[fight-pending-fight-window-fight-rolled-2-9-True]",
            "test_pledge[up-before-up-pending-up-after-3-6-True]",
            "test_completed_resume",
            "test_pledge[shoot-pending-opening-down-3-7-3-True]",
            "test_unrelated_and_terminal",
        )
    ),
    HELL + "::test_frenzy_after_crushing_impact_keeps_guard_until_charge_end",
)
GIT = ("git", "--no-replace-objects")
type Rows = dict[str, tuple[str, str, str]]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inventory() -> Rows:
    if subprocess.check_output([*GIT, "rev-parse", BASE + "^{tree}"]).decode().strip() != TREE:
        raise ValueError("Unexpected historical source tree")
    rows: Rows = {}
    for raw in subprocess.check_output([*GIT, "ls-tree", "-rz", BASE]).split(b"\0"):
        if not raw:
            continue
        meta, name = raw.decode().split("\t", 1)
        if (
            "/" not in name
            or name.startswith(
                (
                    "src/",
                    "tests/",
                    "contracts/",
                    "scripts/",
                    "tools/",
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
            mode, kind, oid = meta.split()
            if kind != "blob" or mode not in {"100644", "100755"} or name in rows:
                raise ValueError("Unexpected historical file type or duplicate")
            rows[name] = (BASE, mode, oid)
    if digest(json.dumps(rows, sort_keys=True).encode()) != SELECTION:
        raise ValueError("historical inventory drift")
    return rows


def receive(root: Path, rows: Rows) -> None:
    root.mkdir()
    with subprocess.Popen(
        [*GIT, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as process:
        if process.stdin is None or process.stdout is None:
            raise RuntimeError("No Git object streams")
        for name, (_, mode, oid) in rows.items():
            process.stdin.write(oid.encode() + b"\n")
            process.stdin.flush()
            ref, kind, size = process.stdout.readline().split()
            data = process.stdout.read(int(size))
            if (ref.decode(), kind, len(data), process.stdout.read(1)) != (
                oid,
                b"blob",
                int(size),
                b"\n",
            ):
                raise ValueError("Invalid historical blob")
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(data)
            path.chmod(int(mode, 8) & 0o777)
        process.stdin.close()
        if process.wait():
            raise RuntimeError("Git input stream failed")


def verify_pass(xml: bytes) -> None:
    report = ET.fromstring(xml)
    (suite,) = report.findall("testsuite")
    if [suite.get(x) for x in ("tests", "failures", "errors", "skipped")] != ["9", "0", "0", "0"]:
        raise ValueError("Nine passing regressions required")
    cases = report.findall(".//testcase")
    actual = [f"{c.attrib['classname'].replace('.', '/')}.py::{c.attrib['name']}" for c in cases]
    if sorted(actual) != sorted(IDS) or any(len(case) for case in cases):
        raise ValueError("Substituted, duplicate, skipped or incomplete historical regression")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    out = parser.parse_args().output
    if (
        sys.version_info[:3] != (3, 14, 5)
        or not __debug__
        or not sys.flags.isolated
        or not sys.flags.dont_write_bytecode
    ):
        raise RuntimeError("Use isolated Python 3.14.5 with -I -B")
    if digest(Path("uv.lock").read_bytes()) != LOCK:
        raise ValueError("Incorrect dependency lock")
    helper = Path.cwd() / "scripts/verify_sharp_quills_v1.py"
    if helper.is_symlink() or digest(helper.read_bytes()) != HELPER:
        raise ValueError("Historical verifier changed")
    sys.path.insert(0, str(Path.cwd()))
    from scripts import verify_sharp_quills_v1 as history

    if Path(history.__file__).resolve() != helper:
        raise ValueError("Unexpected historical verifier origin")
    rows = inventory()
    out.mkdir()
    out = out.resolve()
    xml = out / "historical.xml"
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "historical"
        receive(root, rows)
        history.validate(root, rows)
        if (
            digest((root / TEST).read_bytes()) != TEST_SHA
            or digest((root / PACT).read_bytes()) != PACT_SHA
            or digest((root / HELL).read_bytes()) != HELL_SHA
            or digest((root / "uv.lock").read_bytes()) != LOCK
        ):
            raise ValueError("Incorrect original test or lock")
        env = {"PATH": os.environ["PATH"], "HOME": work, "TMPDIR": work, "LANG": "C.UTF-8"}
        command = [
            sys.executable,
            "-I",
            "-B",
            "-c",
            history.CHILD,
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
        history.validate(root, rows)
        result = xml.read_bytes()
        verify_pass(result)
        receipt = {
            "selectors": IDS,
            "test_sha256": {TEST: TEST_SHA, PACT: PACT_SHA, HELL: HELL_SHA},
            "base": BASE,
            "tree": TREE,
            "build": BUILD,
            "lock_sha256": LOCK,
            "helper_sha256": HELPER,
            "script_sha256": digest(Path(__file__).read_bytes()),
            "inventory_sha256": SELECTION,
            "count": len(rows),
            "xml_sha256": digest(result),
            "python": sys.version,
            "context": {
                key: os.environ.get(key)
                for key in (
                    "GITHUB_RUN_ID",
                    "GITHUB_RUN_ATTEMPT",
                    "GITHUB_SHA",
                    "PR_HEAD",
                    "PR_BASE",
                )
            },
        }
        with (out / "receipt.json").open("x") as stream:
            json.dump(receipt, stream, indent=2)


if __name__ == "__main__":
    main()
