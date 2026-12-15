"""Validate the six live Section 07 fingerprint bindings without history."""

import hashlib
import re
from pathlib import Path

HISTORICAL_INPUTS = frozenset({"AGENTS.md", "README.md"})
LIVE_INPUTS = frozenset(
    {
        "pyproject.toml",
        "data/source_audits/order97/selected-sources.json",
        "data/source_audits/order97/categories/07.json",
        "data/source_audits/order135/retained-current-sources.json",
        "data/source_audits/order135/current-bindings.json",
        "data/source_audits/v963_shock/captures/core-page.js",
    }
)


def verify_live_inputs(root: Path, fingerprints: dict[str, str]) -> None:
    if set(fingerprints) != LIVE_INPUTS | HISTORICAL_INPUTS:
        raise ValueError("Section 07 fingerprint inventory differs")
    for name in sorted(LIVE_INPUTS):
        expected = fingerprints[name]
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError(f"Malformed Section 07 fingerprint: {name}")
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Stale Section 07 fingerprint: {name}")
