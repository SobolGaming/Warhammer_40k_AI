"""Authenticate December Shadow Legion allies independently of native MFM pricing."""

from __future__ import annotations

from functools import cache

from warhammer40k_core.core.army_catalog import ArmyCatalog
from warhammer40k_core.core.datasheet import DatasheetDefinition
from warhammer40k_core.engine.army_mustering import ArmyMusterRequest
from warhammer40k_core.engine.list_validation import (
    shadow_legion_thralls_datasheet_allowed_for_faction,
)
from warhammer40k_core.rules.mfm_source import MfmFactionRecord, MfmSourcePackage, MfmUnitRecord
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    chaos_daemons_thralls_2026_12 as thralls,
)
from warhammer40k_core.rules.source_packages.warhammer_40000_11th import (
    mfm_2026_12,
    shadow_legion_allies_v1008,
)


@cache
def _prices() -> tuple[tuple[DatasheetDefinition, MfmUnitRecord], ...]:
    sorcerer, _, _, price = thralls.component()
    return (
        (sorcerer, price),
        *((a.sheet, a.cost) for a in shadow_legion_allies_v1008.assemblies().allies),
    )


def allied_unit_price(
    *,
    catalog: ArmyCatalog,
    request: ArmyMusterRequest,
    faction: MfmFactionRecord,
    datasheet: DatasheetDefinition,
    source_package: MfmSourcePackage | None,
) -> MfmUnitRecord | None:
    if faction.faction_id != "chaos-daemons":
        return None
    from warhammer40k_core.engine.army_points import ArmyPointsError

    for expected, price in _prices():
        (source_id,) = expected.source_ids
        if (
            datasheet.datasheet_id != expected.datasheet_id
            and source_id not in datasheet.source_ids
        ):
            continue
        if (
            source_id not in catalog.source_ids
            or datasheet != expected
            or (source_package is not None and source_package != mfm_2026_12.source_package())
            or not shadow_legion_thralls_datasheet_allowed_for_faction(
                datasheet=datasheet,
                faction=catalog.faction_by_id(request.detachment_selection.faction_id),
                detachment_selection=request.detachment_selection,
            )
        ):
            raise ArmyPointsError(
                "Shadow Legion ally lacks the reviewed CSM source or eligibility."
            )
        return price
    return None
