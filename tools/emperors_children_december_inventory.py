"""Cross-check December EC card inventory. Accessibility evidence confers no runtime authority."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import msgspec

from warhammer40k_core.rules.faction_source_governance import faction_source_url_identity
from warhammer40k_core.rules.mfm_source import MfmDetachmentRecord
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    ec_additional_v1008,
    mfm_2026_12,
)

CAPTURE = "data/source_audits/maintained_app_mirrors/ec_detachments_v1008_2026_12_14.ax.json"
_DIGEST = "0fa27d3a2edff4e59c8b3d28cff962d451c253b6471ec82bce15d1e9dc757892"
_OWNERS = {
    "carnival-of-excess": "legions-of-excess",
    "peerless-bladesmen": "emperors-children",
    "rapid-evisceration": "emperors-children",
    "slaaneshs-chosen": "emperors-children",
}


class Observation(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    owning_faction_source_id: str
    source_id: str
    source_url: str
    mfm_source_id: str
    capture_sha256: str
    captured_text: str
    operative_start: str
    transcription_sha256: str


class _Bundle(msgspec.Struct, frozen=True):
    app_version: str
    locale: str
    observations: tuple[Observation, ...]


@dataclass(frozen=True, slots=True)
class Inventory:
    label: str
    source_url: str
    enhancement_names: tuple[str, ...]
    stratagem_costs: tuple[tuple[str, int], ...]


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def compare_card(page: Observation, row: MfmDetachmentRecord) -> Inventory:
    key = row.detachment_id
    owner = f"faction-app:{_OWNERS[key]}"
    if (
        page.mfm_source_id != row.source_id
        or page.owning_faction_source_id != owner
        or page.source_id != f"{owner}:detachment:{key}"
        or faction_source_url_identity(page.source_url, app_version="1008")
        != ("detachment", owner, page.source_id)
    ):
        raise ValueError(f"December owner or identity mismatch for {key}.")
    text, name = page.captured_text, page.operative_start
    if (
        _hash(text) != page.capture_sha256
        or text.count(name) != 1
        or name.replace("\u2019", "'").upper() != row.name
        or _hash(text[text.index(name) :]) != page.transcription_sha256
    ):
        raise ValueError(f"December transcription mismatch for {key}.")
    header, options = text.split("\nENHANCEMENTS\n")
    prices, cards = options.split("\nSTRATAGEMS\n")
    dp, dispositions = header.split(f"\n{name}\n")[1].splitlines()[0].split("DP \u00b7 ")
    if (
        int(dp) != row.detachment_point_cost
        or tuple(sorted(value.lower().replace(" ", "-") for value in dispositions.split(" / ")))
        != row.allowed_force_disposition_ids
    ):
        raise ValueError(f"December DP or disposition mismatch for {key}.")
    lines = prices.splitlines()
    observed_prices = tuple(
        (lines[i - 1], value) for i, value in enumerate(lines) if i and value.endswith(" pts")
    )
    if observed_prices != tuple((e.name.upper(), f"{e.points} pts") for e in row.enhancements):
        raise ValueError(f"December enhancement mismatch for {key}.")
    costs: list[tuple[str, int]] = []
    for block in cards.removesuffix("\nCP").split("\nCP\n"):
        fields = block.splitlines()
        if not all(field in fields for field in ("TARGET:", "WHEN:", "EFFECT:")):
            raise ValueError(f"Incomplete December Stratagem for {key}.")
        costs.append((fields[0], int(fields[-1])))
    if len(costs) != 6 or len(dict(costs)) != len(costs) or not cards.endswith("\nCP"):
        raise ValueError(f"December Stratagem inventory mismatch for {key}.")
    return Inventory(
        name.replace("\u2019", "'"),
        page.source_url,
        tuple(e.name for e in row.enhancements),
        tuple(costs),
    )


@cache
def observed_cards() -> dict[str, Inventory]:
    raw = (Path(__file__).resolve().parents[1] / CAPTURE).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != _DIGEST:
        raise ValueError("December EC accessibility observations drifted.")
    bundle = msgspec.json.decode(raw, type=_Bundle)
    package = mfm_2026_12.source_package()
    faction = package.faction_by_id("emperors-children")
    rows = {row.source_id: row for row in faction.detachments if row.detachment_id in _OWNERS}
    pages = {p.mfm_source_id: p for p in bundle.observations}
    if (
        (bundle.app_version, bundle.locale, package.source_version) != ("1008", "en", "v1.7")
        or rows.keys() != pages.keys()
        or len(bundle.observations) != len(rows)
        or len(rows) != len(_OWNERS)
    ):
        raise ValueError("December EC inventory mismatch.")
    rendered = {page.source_url: page for page in ec_additional_v1008.source_audit().observations}
    if set(rendered) != {page.source_url for page in pages.values()}:
        raise ValueError("December rendered and accessibility source URLs differ.")
    for observation in pages.values():
        # Chrome exposes CSS colons and CP labels. Compare text only, never rewrite either audit.
        lines = observation.captured_text.splitlines()
        visible = "".join(
            line.removesuffix(":")
            if line in {"TARGET:", "WHEN:", "EFFECT:", "RESTRICTION:"}
            else line
            for line in lines
            if line != "CP"
        )
        if "".join(visible.split()) != "".join(
            rendered[observation.source_url].captured_text.split()
        ):
            raise ValueError("December rendered and accessibility rule text differs.")
    return {row.detachment_id: compare_card(pages[key], row) for key, row in rows.items()}
