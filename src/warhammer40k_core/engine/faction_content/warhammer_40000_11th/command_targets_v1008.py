"""Pinned December Command-phase enemy selection rules."""

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.engine.faction_content.bundle import RuntimeContentContribution
from warhammer40k_core.engine.faction_content.command_target_hits import CommandTargetHits
from warhammer40k_core.engine.phase import GameLifecycleError

_BINDINGS = {
    "40k-app:v1008:7475a7a31272d38af742f353e428ad0b51b1ef70849bb0936434424d4f7e707a": (
        "renegade-warband",
        "priority-assets",
    ),
    "40k-app:v1008:3e4d628ecb134fcdb0dfa1757c0690de5f7ed617f5a8e962013f11b7af8c3844": (
        "veterans-of-the-long-war",
        "take-and-hold",
    ),
}


def contributions_for_catalog(
    catalog: ArmyCatalog, selected: tuple[str, ...]
) -> tuple[RuntimeContentContribution, ...]:
    result: list[RuntimeContentContribution] = []
    faction = "chaos-space-marines"
    for d in catalog.detachments:
        if d.detachment_id not in selected:
            continue
        for source, (canonical, disposition) in _BINDINGS.items():
            if source not in d.rule_source_ids:
                continue
            if (
                d.canonical_detachment_id != canonical
                or d.faction_id != faction
                or d.detachment_point_cost != 2
                or d.force_disposition_ids != (disposition,)
                or f"gw-11e-mfm-2026-12:faction:{faction}:detachment:{canonical}"
                not in d.source_ids
            ):
                raise GameLifecycleError("December Command target source binding drifted.")
            result.append(
                CommandTargetHits(
                    faction, d.detachment_id, source, "HERETIC ASTARTES", "DAMNED"
                ).contribution()
            )
    return tuple(result)
