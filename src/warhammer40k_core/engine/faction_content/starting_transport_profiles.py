"""Source-bound capacity for predeclared, non-Dedicated Transport cargo."""

from __future__ import annotations

from typing import TYPE_CHECKING

from warhammer40k_core.rules.source_packages.warhammer_40000_11th import mfm_2026_12

if TYPE_CHECKING:
    from warhammer40k_core.core.army_catalog import ArmyCatalog
    from warhammer40k_core.engine.army_mustering import DedicatedTransportCapacityProfile

_RAIDER = "000002634"
_SOURCE = "faction-app:world-eaters:datasheet:chaos-land-raider"
_CAPTURE = "c4105c4d299e7136137f65d4543c2d0a78a95e457dc04b70ae32a33861193b91"


def optional_starting_transport_profile(
    catalog: ArmyCatalog, datasheet_id: str
) -> DedicatedTransportCapacityProfile | None:
    """Resolve authority from the admitted source, never the supplied roster."""
    from warhammer40k_core.engine.army_mustering import DedicatedTransportCapacityProfile

    if datasheet_id != _RAIDER:
        return None
    admitted, _ = mfm_2026_12.roster_catalog("vehicle-zerkers")
    if catalog != admitted:
        return None
    pages = tuple(
        page for page in mfm_2026_12.vehicle_audit().observations if page.source_id == _SOURCE
    )
    if (
        len(pages) != 1
        or pages[0].app_version != "1008"
        or pages[0].capture_sha256 != _CAPTURE
        or _SOURCE not in admitted.datasheet_by_id(_RAIDER).source_ids
    ):
        return None
    # POSSESSED and TERMINATOR each occupy two places. No such models are
    # admitted here. Fail closed if the roster grows beyond the one-slot subset.
    weighted = {"POSSESSED", "TERMINATOR"}
    if any(
        not weighted.isdisjoint(sheet.effective_keywords) for sheet in admitted.datasheets
    ) or any(
        not weighted.isdisjoint(row.effective_keywords)
        for row in admitted.model_keyword_assignments
    ):
        return None
    return DedicatedTransportCapacityProfile(
        transport_datasheet_id=_RAIDER,
        max_model_count=14,
        required_keywords=("WORLD EATERS", "INFANTRY"),
        source_id=_SOURCE,
    )
