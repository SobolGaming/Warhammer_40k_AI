"""Generate the bounded Daemons v995 roster Stratagem metadata correction."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path

import msgspec

from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.cavalcade_of_chaos import (  # noqa: E501
    stratagems as cavalcade,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.daemonic_incursion import (  # noqa: E501
    stratagems as incursion,
)
from warhammer40k_core.engine.faction_content.warhammer_40000_11th.chaos_daemons.detachments.shadow_legion import (  # noqa: E501
    stratagems as shadow,
)
from warhammer40k_core.engine.stratagems import StratagemCatalogRecord
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_monster_mash_2026_11 as retained,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_v995_catalog_correction_2026_12 as correction,
)

_ROOT = Path(__file__).resolve().parents[1]
_OUTPUT = (
    _ROOT
    / "src/warhammer40k_core/rules/source_packages/warhammer_40000_11th"
    / correction.ARTIFACT_NAME
)
# Official September Daemons Faction Pack pp. 6, 11, 12 and 120.
_ROW_IDS = frozenset(
    {
        cavalcade.FROM_BEYOND_THE_VEIL_STRATAGEM_ID,
        "000008437003",  # Warp Surge
        "000008437004",  # Draught of Terror
        "000008437005",  # Denizens of the Warp
        "000009979003",  # Channelled Wrath
        "000009979005",  # Encroaching Darkness
    }
)


def _runtime_metadata(records: Sequence[StratagemCatalogRecord]) -> correction.StratagemMetadata:
    costs = {record.definition.command_point_cost for record in records}
    if len(costs) != 1:
        raise ValueError("Daemons v995 source row has divergent CP costs.")
    (cost,) = costs
    tags: set[str] = set()
    for record in records:
        timing = record.definition.timing
        if timing.phase is None or timing.timing_window_id is not None:
            raise ValueError("Daemons v995 source row has unexpected timing dimensions.")
        tags.add(f"{timing.trigger_kind.value}:{timing.phase.value}")
    return correction.StratagemMetadata(cost, (" | ".join(sorted(tags)),))


def build_artifact() -> correction.CorrectionArtifact:
    catalog = retained.catalog_package().army_catalog
    original = {row.stratagem_id: row for row in catalog.stratagems if row.stratagem_id in _ROW_IDS}
    records: defaultdict[str, list[StratagemCatalogRecord]] = defaultdict(list)
    for contribution in (
        cavalcade.runtime_contribution(),
        incursion.runtime_contribution(),
        shadow.runtime_contribution(),
    ):
        for record in contribution.stratagem_records:
            if record.definition.stratagem_id in _ROW_IDS:
                records[record.definition.stratagem_id].append(record)
    if original.keys() != _ROW_IDS or records.keys() != _ROW_IDS:
        raise ValueError("Daemons v995 Stratagem source row closure drifted.")

    corrections: list[correction.StratagemCorrection] = []
    for stratagem_id, row in sorted(original.items()):
        runtime_records = records[stratagem_id]
        (detachment_id,) = {record.detachment_id for record in runtime_records}
        if detachment_id is None:
            raise ValueError("Daemons v995 corrected source row requires a detachment.")
        before = correction.StratagemMetadata(row.command_point_cost, row.timing_tags)
        after = _runtime_metadata(runtime_records)
        if before == after:
            raise ValueError(
                f"Daemons v995 source row already carries its correction: {stratagem_id}"
            )
        corrections.append(
            correction.StratagemCorrection(
                detachment_id, stratagem_id, row.source_id, before, after
            )
        )
    return correction.CorrectionArtifact(
        correction.SCHEMA_VERSION,
        correction.OFFICIAL_PACK_SOURCE_ID,
        correction.OFFICIAL_PACK_SHA256,
        tuple(corrections),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = msgspec.to_builtins(build_artifact())
    raw = (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode()
    digest = sha256(raw).hexdigest()
    if args.check:
        if _OUTPUT.read_bytes() != raw or digest != correction.ARTIFACT_SHA256:
            raise SystemExit("Daemons v995 Stratagem correction is stale.")
    else:
        _OUTPUT.write_bytes(raw)
    print(f"Daemons v995 Stratagem correction SHA-256 {digest}")


if __name__ == "__main__":
    main()
